// Opaque predicates for clang-19 -fpass-plugin.
// Design (correctness-first):
//   - The predicate is ALWAYS TRUE but computationally opaque:
//     (x*x + x) & 1 == 0 for every integer x (x^2+x is always even).
//     x is a live integer value at the injection point, so the proof
//     depends on algebra the decompiler does not perform.
//   - The TRUE edge continues the real code; the FALSE edge reaches a
//     junk block that is never executed but is well-formed IR (it must
//     verify). Junk mimics real computation and rejoins the continuation,
//     so the CFG gains a diamond the decompiler cannot fold.
//   - EH/personality functions skipped; injection density bounded per
//     function to cap size cost.
#include "llvm/IR/Function.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Passes/PassBuilder.h"
#include <vector>
#include <random>

using namespace llvm;

static bool hasEH2(const Function &F) {
    for (const auto &BB : F)
        for (const auto &I : BB)
            if (isa<LandingPadInst>(I) || isa<CatchPadInst>(I) ||
                isa<CleanupPadInst>(I) || isa<CatchSwitchInst>(I))
                return true;
    return false;
}

// find a usable integer operand DEFINED BEFORE the split iterator: the
// algebra reads x at the branch, so the definition must dominate it —
// anything at/after the split point moves into the continuation and
// cannot be used (SSA dominance violation, invalid IR). Falls back to a
// function argument of integer type (arguments always dominate).
static Value *pickIntInput(BasicBlock *BB, BasicBlock::iterator splitPt, Function &F) {
    Value *found = nullptr;
    for (auto it = BB->begin(); it != splitPt; ++it) {
        if (it->getType()->isIntegerTy(32) || it->getType()->isIntegerTy(64))
            found = &*it;
    }
    if (found) return found;
    for (auto &arg : F.args())
        if (arg.getType()->isIntegerTy(32) || arg.getType()->isIntegerTy(64))
            return &arg;
    return nullptr;
}

static bool injectOpaque(Function &F) {
    if (F.size() < 2 || hasEH2(F) || F.hasPersonalityFn()) return false;
    LLVMContext &C = F.getContext();
    std::minstd_rand rng(0x09A + (unsigned)F.size());

    // collect injection points: non-entry blocks with at least 4 non-phi
    // non-terminator instructions
    std::vector<BasicBlock *> sites;
    for (auto &BB : F) {
        if (&BB == &F.getEntryBlock()) continue;
        unsigned count = 0;
        for (auto &I : BB)
            if (!isa<PHINode>(I) && !I.isTerminator()) count++;
        if (count >= 4) sites.push_back(&BB);
    }
    if (sites.empty()) return false;
    // bounded density: at most 4 predicates per function
    unsigned budget = std::min<size_t>(4, sites.size());
    bool changed = false;
    for (unsigned s = 0; s < budget; s++) {
        BasicBlock *BB = sites[(rng() % sites.size())];
        // split point: middle non-phi instruction
        auto it = BB->begin();
        unsigned adv = 0, half = 0;
        for (auto &I : *BB) if (!isa<PHINode>(I) && !I.isTerminator()) half++;
        half /= 2;
        while (it != BB->end() && adv < half) {
            if (!isa<PHINode>(*it) && !it->isTerminator()) adv++;
            ++it;
        }
        if (it == BB->end() || it->isTerminator() || isa<PHINode>(*it)) continue;
        Value *x = pickIntInput(BB, it, F);
        if (!x) continue;
        // widen/narrow x to i32 for the algebra
        BasicBlock *cont = BB->splitBasicBlock(it, "opqcont");
        // BB now ends in unconditional br to cont; replace with opaque diamond
        Instruction *oldTerm = BB->getTerminator();
        IRBuilder<> bB(oldTerm);
        Value *xx = bB.CreateIntCast(x, Type::getInt32Ty(C), false, "opqx");
        // x*x + x is always even: bit 0 is always 0 -> icmp eq (v & 1), 0
        Value *sq = bB.CreateMul(xx, xx, "opqsq");
        Value *sum = bB.CreateAdd(sq, xx, "opqsum");
        Value *bit = bB.CreateAnd(sum, ConstantInt::get(Type::getInt32Ty(C), 1), "opqbit");
        Value *cond = bB.CreateICmpEQ(bit, ConstantInt::get(Type::getInt32Ty(C), 0), "opqcond");
        // junk block: never executed, well-formed, joins cont
        BasicBlock *junk = BasicBlock::Create(C, "opqj", &F, cont);
        IRBuilder<> jB(junk);
        // junk computation, then a VOLATILE scratch store. Measured failure
        // mode (2026-12-04): pure-arithmetic junk is trivially dead — post-
        // pass cleanup deletes it and the diamond folds back to the original
        // unconditional flow, zero residual effect in Ghidra line counts.
        // Volatile memory access is unremovable by construction even when
        // provably dead — volatility is a semantic side effect the optimizer
        // must preserve. The edge never executes at runtime so no volatile
        // access is ever observed — program semantics unchanged — but the
        // diamond survives every cleanup pass.
        Value *j1 = jB.CreateXor(xx, ConstantInt::get(Type::getInt32Ty(C), 0x5bd1e995u), "j1");
        Value *j2 = jB.CreateMul(j1, ConstantInt::get(Type::getInt32Ty(C), 0x27d4eb2fu), "j2");
        Value *j3 = jB.CreateLShr(j2, 15, "j3");
        Value *j4 = jB.CreateXor(j2, j3, "j4");
        AllocaInst *scratch = nullptr;
        {
            IRBuilder<> eB(&*F.getEntryBlock().getFirstInsertionPt());
            scratch = eB.CreateAlloca(Type::getInt32Ty(C), nullptr, "opqsc");
        }
        jB.CreateStore(j4, scratch)->setVolatile(true);
        // volatile reload feeds one more mutation so the block reads as
        // data-dependent computation rather than canned junk
        LoadInst *jr = jB.CreateLoad(Type::getInt32Ty(C), scratch, "jr");
        jr->setVolatile(true);
        Value *j5 = jB.CreateAdd(jr, xx, "j5");
        (void)j5;
        jB.CreateBr(cont);
        // replace BB terminator with the conditional branch
        oldTerm->eraseFromParent();
        IRBuilder<> nB(BB);
        nB.CreateCondBr(cond, cont, junk);
        changed = true;
    }
    return changed;
}

namespace {
struct NxOpqPass : PassInfoMixin<NxOpqPass> {
    PreservedAnalyses run(Function &F, FunctionAnalysisManager &) {
        if (F.isDeclaration()) return PreservedAnalyses::all();
        bool changed = injectOpaque(F);
        return changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }
};
}

extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "nxopq", "0.1",
        [](PassBuilder &PB) {
            PB.registerOptimizerLastEPCallback(
                [](ModulePassManager &MPM, OptimizationLevel, auto &&...) {
                    // variadic tail: llvm-21 EP callbacks pass a
                    // ThinOrFullLTOPhase third argument that earlier
                    // versions do not -- the generic form converts to
                    // either std::function signature, so the pass
                    // builds against both header generations
                    MPM.addPass(createModuleToFunctionPassAdaptor(NxOpqPass()));
                });
        }};
}
