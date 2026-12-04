# Per-transformation pass comparison — measured evidence (2026-12-04)

Identical Ghidra headless harness on every variant (analyzeHeadless +
DecompileExport.java, 47 functions, decompile line counts). Correctness gate
first: WBC roundtrips exact on all vectors for every variant. Objects built
with clang-19 -O2, only the pass set varying.

## Measurements

| variant | wb_feistel_block | WBC_decrypt_ex | ALL-FN total | verdict |
|---|---|---|---|---|
| base        | 249 | 81 | 3138 | — |
| opq (pure-arithmetic junk) | 244 | 81 | 3131 | fully neutralized |
| opq2 (volatile junk)       | 248 | 81 | 3157 | still ~zero: see analysis |
| split       | 249 | 81 | 3137 | fully neutralized |
| **cff**     | **506** | **93** | **4793** | **2.03x kernel / 1.53x total** |
| cff+opq2    | 477 | 93 | 4783 | no gain over cff |
| cff+split   | 506 | 93 | 4793 | identical to cff |

## Analysis — honest negative results

**Instruction splitting is trivially neutralized.** Unconditional-edge block
splits are re-merged by simplifycfg in the same pipeline — zero residual
effect. Its only theoretical value was combinational (pre-inflation for
flattening), measured worthless: cffsplit is byte-equivalent in effect to
cff. The flattening pass consumes whole blocks regardless of their size, so
pre-splitting changes nothing the dispatch encodes.

**Opaque predicates are neutralized twice over.** First iteration (pure
arithmetic junk): trivially dead — post-pass dead-code elimination deletes
the junk and the diamond folds flat. Second iteration (volatile junk —
unremovable by construction since volatility is a semantic side effect):
the diamonds survive into machine code, but Ghidra line counts still do not
move. Ghidra's decompiler performs its own dead-code and unreachable-path
simplification; a diamond whose dead arm is short junk that rejoins
immediately is normalized in the pseudocode either way. Residual effect
within measurement noise (+19 lines over 45 functions).

**Control-flow flattening is the sole measured winner** — consistent with
the literature: flattening replaces the algorithm's control structure with
a semantically-different state machine, which no simplifier can invert
because inversion requires solving the dispatch encoding. 2.03x line
inflation on the crypto kernel, algorithm structure destroyed — the
reconstruction task moves from reading to trace-and-simulate.

## Integration decision

Flattening alone ships, default-on, already integrated in
`obfuscator/core/c_core_build.py` (commit 5530adce). opq/split passes are
kept in `native/obfpass/` as measured-negative evidence — retrievable if a
future measurement setup shows them contributing, but not wired into any
build path. No defeat claims: flattening raises reconstruction cost; it
does not make reconstruction impossible (see GHIDRA_STATIC_ANALYSIS.md —
static algorithm secrecy is structurally unattainable for shipped native
code; the protection model never depended on it).

## Performance/size delta — measured (2026-12-04 final)

FHE encrypt+decrypt roundtrip throughput through the real ctypes API
(16 x uint32 batch, 300 iterations, same-process comparison):

| variant | roundtrips/s | size | correct |
|---|---|---|---|
| baseline | 100,135 | 39,304 B | yes |
| cff-flattened | 56,820 | 55,688 B | yes |

Cost of the flattening protection: **1.76x throughput reduction, +41.7%
size** — in exchange for the measured decompilation inflation
(wb_feistel_block 249→506 lines, total 3138→4793). Honest tradeoff
record: protection is real but not free; the crypto hot path cost is
bounded and correctness is exact. No defeat claims — these are the
measurements.

## Python payload-layer cost — measured (2026-12-04)

VM-dispatch virtualization cost on a keystream/XOR crypto hot loop
(200 iterations, execution-only, compile excluded):

| layer | cost | note |
|---|---|---|
| Python VM dispatch | **58.9x** | interpreter-in-interpreter — the documented structural cost of Python-level virtualization |
| native cff flattening | 1.76x | the cheap layer — why key crypto lives in the native core |

Honest cost architecture: the native core carries hot crypto at 1.76x
while Python payload logic pays interpreter cost — acceptable for
licensing/orchestration logic that runs once per operation, never for
bulk data paths. Both measurements are exactness-verified.

## Production-artifact Ghidra validation (2026-12-04, durable harness)

Harness now durable at `re-bench/tools/ghidra_harness/` (DecompileExport.java
+ run script — the /tmp-resident predecessor was lost to host volatility).
Production cff-integrated core measured under the same harness:

| metric | baseline | production cff | ratio |
|---|---|---|---|
| total decompilation lines | 3396 | 4883 | 1.44x |
| wb_feistel_block lines | ~249 | 508 | ~2.04x |
| wb_derive_tables lines | — | 1180 | dominant cost |
| decompile failures | 0 | 0 | inflation is genuine output, not analyzer timeout |

Consistency check: reproduces the committed PASS_COMPARISON matrix within
harness-counting noise (506 vs 508). NOTE: the v1-experiment nxcore_flat.so
in obfax measures SMALLER than baseline — that artifact predates the
production pass design; it is not evidence about the integrated cff.
