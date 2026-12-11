// Basic-block splitting for clang-19 -fpass-plugin.
// Splits basic blocks at random interior points with unconditional jumps —
// CFG node-count inflation without semantic change. Cost-raiser primitive;
// primary value is combinational (split-then-flatten multiplies the state
// space the flattening dispatch must encode).
#include "llvm/IR/Function.h"
#include "llvm/IR/Instructions.h"
#include "llvm/Passes/PassPlugin.h"
#include "llvm/Passes/PassBuilder.h"
#include <vector>
#include <random>

using namespace llvm;

static bool hasEH3(const Function &F) {
    for (const auto &BB : F)
        for (const auto &I : BB)
            if (isa<LandingPadInst>(I) || isa<CatchPadInst>(I) ||
                isa<CleanupPadInst>(I) || isa<CatchSwitchInst>(I))
                return true;
    return false;
}

static bool splitBlocks(Function &F) {
    if (F.size() < 2 || hasEH3(F) || F.hasPersonalityFn()) return false;
    std::minstd_rand rng(0x5B17 + (unsigned)F.size());
    // collect candidate (block, offset) before mutating — splitting
    // invalidates iterators but not block pointers; one split per block
    // per invocation keeps dominance trivially correct (unconditional
    // edge preserves every dominance relation).
    std::vector<BasicBlock *> cands;
    for (auto &BB : F) {
        unsigned n = 0;
        for (auto &I : BB)
            if (!isa<PHINode>(I) && !I.isTerminator()) n++;
        if (n >= 6) cands.push_back(&BB);
    }
    if (cands.empty()) return false;
    bool changed = false;
    unsigned budget = std::min<size_t>(6, cands.size());
    for (unsigned s = 0; s < budget; s++) {
        BasicBlock *BB = cands[rng() % cands.size()];
        // split at a random non-phi interior instruction
        std::vector<BasicBlock::iterator> pts;
        for (auto it = BB->begin(); it != BB->end(); ++it)
            if (!isa<PHINode>(*it) && !it->isTerminator())
                pts.push_back(it);
        if (pts.size() < 4) continue;
        auto pt = pts[2 + rng() % (pts.size() - 3)];
        BB->splitBasicBlock(pt, "spl");
        changed = true;
    }
    return changed;
}

namespace {
struct NxSplitPass : PassInfoMixin<NxSplitPass> {
    PreservedAnalyses run(Function &F, FunctionAnalysisManager &) {
        if (F.isDeclaration()) return PreservedAnalyses::all();
        bool changed = splitBlocks(F);
        return changed ? PreservedAnalyses::none() : PreservedAnalyses::all();
    }
};
}

extern "C" LLVM_ATTRIBUTE_WEAK PassPluginLibraryInfo llvmGetPassPluginInfo() {
    return {LLVM_PLUGIN_API_VERSION, "nxsplit", "0.1",
        [](PassBuilder &PB) {
            PB.registerOptimizerLastEPCallback(
                [](ModulePassManager &MPM, OptimizationLevel, auto &&...) {
                    // variadic tail: llvm-21 EP callbacks pass a
                    // ThinOrFullLTOPhase third argument that earlier
                    // versions do not -- the generic form converts to
                    // either std::function signature, so the pass
                    // builds against both header generations
                    MPM.addPass(createModuleToFunctionPassAdaptor(NxSplitPass()));
                });
        }};
}
