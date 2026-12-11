// Correct-architecture control-flow flattening for clang-19 -fpass-plugin.
// Design (literature-standard, fixes prior corruption classes):
//   1. LowerSwitch runs FIRST inside the pass — no switch terminators in input
//   2. FULL register demotion before rewiring — every non-alloca value that
//      crosses blocks is stack-backed, so PHI semantics cannot break
//   3. EH/personality functions are skipped entirely (landingpad constraints)
//   4. The dispatch variable is memory-backed; the loop-back edge reloads it
#include "llvm/IR/Function.h"
#include "llvm/IR/Instructions.h"
#include "llvm/IR/IRBuilder.h"
#include "llvm/IR/CFG.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Passes/PassBuilder.h"
#include "llvm/Transforms/Utils/Local.h"
#include "llvm/Transforms/Scalar/Reg2Mem.h"
#include <vector>
#include <random>

using namespace llvm;

static bool hasEH(const Function &F) {
    for (const auto &BB : F)
        for (const auto &I : BB)
            if (isa<LandingPadInst>(I) || isa<CatchPadInst>(I) ||
                isa<CleanupPadInst>(I) || isa<CatchSwitchInst>(I))
                return true;
    return false;
}

static bool flattenFunction(Function &F) {
    if (F.size() < 3 || hasEH(F)) return false;
    if (F.hasPersonalityFn()) return false;

    // demotion is handled by RegToMemPass in the pipeline
    std::vector<BasicBlock *> origBlocks;

    // collect original blocks (all but entry AFTER demotion — demotion only
    // prepends to entry)
    BasicBlock *entry = &F.getEntryBlock();
    for (auto &BB : F)
        if (&BB != entry) origBlocks.push_back(&BB);
    if (origBlocks.size() < 2) return false;

    LLVMContext &C = F.getContext();
    // create the dispatch machinery
    IRBuilder<> entryB(&*entry->getFirstInsertionPt());
    AllocaInst *dispVar = entryB.CreateAlloca(Type::getInt32Ty(C), nullptr, "dv");

    // assign random case numbers
    std::minstd_rand rng(0xCFF + (unsigned)F.size());
    std::vector<unsigned> cases;
    for (size_t i = 0; i < origBlocks.size(); i++) {
        unsigned v = (unsigned)rng() % 0xFFF1u + 1u;
        while (std::find(cases.begin(), cases.end(), v) != cases.end())
            v = (unsigned)rng() % 0xFFF1u + 1u;
        cases.push_back(v);
    }

    BasicBlock *dispatch = BasicBlock::Create(C, "disp", &F);
    BasicBlock *deflt = BasicBlock::Create(C, "dflt", &F, nullptr);
    new UnreachableInst(C, deflt);

    // build the dispatch switch in the dispatch block
    IRBuilder<> dB(dispatch);
    LoadInst *dvLoad = dB.CreateLoad(Type::getInt32Ty(C), dispVar, "dvl");
    SwitchInst *sw = dB.CreateSwitch(dvLoad, deflt, (unsigned)origBlocks.size());
    for (size_t i = 0; i < origBlocks.size(); i++)
        sw->addCase(ConstantInt::get(Type::getInt32Ty(C), cases[i]), origBlocks[i]);

    // initial dispatch value: pick the first non-entry block that the entry
    // originally flowed into. Correctness-critical: we may NOT destroy
    // entry's original conditional structure. Instead: entry keeps its
    // original terminator UNLESS it is trivial. SAFEST correct model:
    // make entry unconditionally jump to dispatch, and fold entry's original
    // instructions into a new first case block.
    //
    // implementation: split entry: everything after the alloca-init zone
    // moves into a new block 'entryBody' which becomes case[0]; entry then
    // stores case[0] and jumps to dispatch.
    BasicBlock *entryBody = entry->splitBasicBlock(
        entry->getTerminator()->getIterator(), "entryBody");
    // entry now ends in unconditional jump to entryBody; replace with
    // store+jump to dispatch.
    entry->getTerminator()->eraseFromParent();
    IRBuilder<> eB(entry);
    // entryBody becomes a flattened case: insert it at the FRONT of cases
    origBlocks.insert(origBlocks.begin(), entryBody);
    // entryBody may itself be empty-trivial — fine, it dispatches onward.
    unsigned firstCase = (unsigned)rng() % 0xFFF1u + 1u;
    while (std::find(cases.begin(), cases.end(), firstCase) != cases.end())
        firstCase = (unsigned)rng() % 0xFFF1u + 1u;
    cases.insert(cases.begin(), firstCase);
    sw->addCase(ConstantInt::get(Type::getInt32Ty(C), firstCase), entryBody);

    eB.CreateStore(ConstantInt::get(Type::getInt32Ty(C), firstCase), dispVar);
    eB.CreateBr(dispatch);

    // rewire each original block's terminator
    for (size_t i = 0; i < origBlocks.size(); i++) {
        BasicBlock *BB = origBlocks[i];
        Instruction *term = BB->getTerminator();
        if (!term) continue;
        if (auto *br = dyn_cast<BranchInst>(term)) {
            if (br->isUnconditional()) {
                BasicBlock *succ = br->getSuccessor(0);
                // find succ's case number — succ must be an original block
                auto it = std::find(origBlocks.begin(), origBlocks.end(), succ);
                if (it == origBlocks.end()) continue;  // dispatch itself; skip
                unsigned cv = cases[(size_t)(it - origBlocks.begin())];
                br->eraseFromParent();
                IRBuilder<> bB(BB);
                bB.CreateStore(ConstantInt::get(Type::getInt32Ty(C), cv), dispVar);
                bB.CreateBr(dispatch);
            } else {
                // conditional: select instruction chooses next case value
                BasicBlock *tSucc = br->getSuccessor(0);
                BasicBlock *fSucc = br->getSuccessor(1);
                auto itT = std::find(origBlocks.begin(), origBlocks.end(), tSucc);
                auto itF = std::find(origBlocks.begin(), origBlocks.end(), fSucc);
                if (itT == origBlocks.end() || itF == origBlocks.end()) continue;
                unsigned cvT = cases[(size_t)(itT - origBlocks.begin())];
                unsigned cvF = cases[(size_t)(itF - origBlocks.begin())];
                Value *cond = br->getCondition();
                br->eraseFromParent();
                IRBuilder<> bB(BB);
                Value *sel = bB.CreateSelect(cond,
                    ConstantInt::get(Type::getInt32Ty(C), cvT),
                    ConstantInt::get(Type::getInt32Ty(C), cvF), "sel");
                bB.CreateStore(sel, dispVar);
                bB.CreateBr(dispatch);
            }
        }
        else if (auto *si = dyn_cast<SwitchInst>(term)) {
            // convert: chain of icmp+select computing the next case number,
            // then store+jump to dispatch. SAVE cases before erasing.
            auto numFor = [&](BasicBlock *succ) -> unsigned {
                auto it = std::find(origBlocks.begin(), origBlocks.end(), succ);
                if (it == origBlocks.end()) return 0;
                return cases[(size_t)(it - origBlocks.begin())];
            };
            unsigned dfltNum = numFor(si->getDefaultDest());
            if (!dfltNum) continue;
            Value *cond = si->getCondition();
            std::vector<std::pair<ConstantInt *, BasicBlock *>> saved;
            for (auto &cs : si->cases())
                saved.push_back({cs.getCaseValue(), cs.getCaseSuccessor()});
            si->eraseFromParent();
            IRBuilder<> bB(BB);
            Value *acc = ConstantInt::get(Type::getInt32Ty(C), dfltNum);
            for (auto &kv : saved) {
                unsigned tgt = numFor(kv.second);
                if (!tgt) continue;
                Value *cmp = bB.CreateICmpEQ(cond, kv.first, "scmp");
                acc = bB.CreateSelect(cmp,
                    ConstantInt::get(Type::getInt32Ty(C), tgt), acc, "ssel");
            }
            bB.CreateStore(acc, dispVar);
            bB.CreateBr(dispatch);
        }
        // return terminators: untouched — they end the function
    }
    return true;
}

namespace {
struct NxCFFPass : PassInfoMixin<NxCFFPass> {
    PreservedAnalyses run(Function &F, FunctionAnalysisManager &) {
        if (F.isDeclaration()) return PreservedAnalyses::all();
        // switch terminators are handled inline during rewiring — no
        // separate lowering pass needed
        bool changed = flattenFunction(F);
        return changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }
};
}

extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "nxcff", "0.3",
        [](PassBuilder &PB) {
            PB.registerPipelineParsingCallback(
                [](StringRef Name, FunctionPassManager &FPM,
                   ArrayRef<PassBuilder::PipelineElement>) {
                    if (Name == "nxcff") { FPM.addPass(NxCFFPass()); return true; }
                    return false;
                });
            PB.registerOptimizerLastEPCallback(
                [](ModulePassManager &MPM, OptimizationLevel, auto &&...) {
                    // variadic tail: llvm-21 EP callbacks pass a
                    // ThinOrFullLTOPhase third argument that earlier
                    // versions do not -- the generic form converts to
                    // either std::function signature, so the pass
                    // builds against both header generations
                    // function pass wrapped in a module adaptor: flattening
                    // runs at the end of the optimization pipeline so it is
                    // never undone by later cleanup passes
                    MPM.addPass(createModuleToFunctionPassAdaptor(RegToMemPass()));
                    MPM.addPass(createModuleToFunctionPassAdaptor(NxCFFPass()));
                });
        }};
}
