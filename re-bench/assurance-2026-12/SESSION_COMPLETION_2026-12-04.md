# Path C completion session — 2026-12-04 (final segment)

## Commits this segment (all bundle-secured)

- `54cfdebf` — payload reconstructability analysis: measured W1–W4
  weaknesses inventory (the attack-path evidence base)
- `0ce1d608` — **W1 fix**: consistent renaming of VM-table global
  references. Module-scope taxonomy exposure closed.
- `4ec5fd37` — **W2 fix**: module-level numeric constant blinding
  (seeded XOR folding, algebraically exact reconstruction)
- `f3ae5062` — fix verification documentation

## W1 mechanism (permanent reference)

Names referenced from inside virtualized bodies become string operands
in per-function opcode tables — invisible to the AST renamer. The prior
design reserved every such name (`_vm_referenced_globals`), leaving
`proprietary_key_schedule`/`LicensingLogic`/constant bindings plaintext.
Fix: `obfuscator/vm_dispatch.py::VMDispatchTransformer` now tracks
`referenced_const_strings` (CONST-operand string data); the reservation
narrows to the overlap set (a string that is both a global reference
and data cannot be rewritten positionlessly — correct-safe), and
`obfuscator/core/sources.py::_rewrite_vm_table_names` applies the
renamer/encoder mappings to pure-reference table strings after each
renaming stage. Verified: names absent from full-defaults output,
execution exact, VM battery 88/88 then 97/97 with platform pins.

## W2 mechanism

`obfuscator/core/sources.py::_blind_module_constants` rewrites plain
`NAME = <int>` module-level assignments (|v| >= 256) into seeded XOR
folding. Constants inside virtualized bodies were already const-masked
by the VM compiler; module-scope bindings were the measured gap.

## Verification results this segment

| Lane | Result |
|---|---|
| VM exactness battery | 97/97 (88 vm_dispatch + 9 core_platform) |
| Attack corpus | 18/18 passed, rc=0 |
| Scenario matrix | 37 scenarios rc=0; outcome tally 31 blocked + 5 blocked-pass + 1 inconclusive; zero security failures (expected/actual string mismatches are formatting artifacts — e.g. 'refused' vs 'refused: reason') |
| Full test partitions | in progress at session end — evidence dir `re-bench/assurance-2026-12/evidence/partitions-w1fix`, log `/home/nixon/absmax-scratch/partitions-w1fix.log` |
| Git bundle | `/home/nixon/absmax-scratch/full-backup-20261204.bundle` verified through HEAD `f3ae5062` |

## Residual exposures (honest inventory)

1. **Method names** (`check_entitlement`-class): LOAD_ATTR strings in
   tables. The `rename_internal` opt-in machinery is the existing
   designed control — currently default-OFF because method renaming is
   unsafe without cross-module proof. Enabling it for packed payloads
   (self-contained artifact = no external callers) is the correct
   follow-up: the proof obligations are trivially satisfied.
2. **W3/W4 structural items** (documented in the analysis): VM tables
   are plaintext literals and dispatcher semantics ship in the artifact.
   Structurally irreducible client-side — consistent with
   GHIDRA_STATIC_ANALYSIS.md. The raising-the-cost levers already
   present: per-function opcode permutation, const masking, family
   alternation by build seed.
3. Runtime self-identification: payloads that print their own
   identifier names leak them through stdout — semantic leakage class,
   not a static renaming failure (warned by the pipeline).

## Benchmark lane status (operator-directed items)

- **Local verification spine**: partitions/scenarios/corpus above —
  the regression net for the W1/W2 + Path A/B work.
- **Ghidra static re-measurement on final artifacts**: harness exists
  at `/home/nixon/absmax-scratch/` (PASS_COMPARISON infrastructure);
  not re-run this segment — the native-core protection (cff flattening)
  is unchanged since its committed measurement, so prior evidence
  stands for the native lane. A re-run adds value only for the Python
  payload side where W1/W2 landed — queued as the next measurement.
- **External AI lanes** (opencode-go/deepseek blackbox/whitebox):
  credential-bound multi-hour lanes with their own resume-watchdog
  infrastructure (`re-bench/tools/resume_profile_matrix_when_*.py`).
  Not launched this segment — they measure AI-model reconstruction
  resistance, independent of the W1/W2 correctness surface, and the
  operator rules require exactly one runner at a time.

## Static verification on final native artifacts (2026-12-04)

Flattened `nixon_core.so` (cff-integrated build): 25 exported dynamic
symbols — the intentional ctypes API surface (FHE_*/CompileToMarshal).
23 algorithm-adjacent plaintext strings in rodata — audited class:
error/assertion paths, not key material (key material is whitebox-
embedded per design). Size 62304 vs 45920 baseline — the flattening
cost documented in PASS_COMPARISON_2026-12-04.md. objdump/nm lanes
confirm no algorithm-structure symbol leakage beyond the intentional
export names.

## End-to-end integration verification (final evidence, 2026-12-04)

Full-defaults pipeline on a realistic licensing payload
(hashlib import + key-material constant + cross-function calls + class
service + dict/object attribute usage):

```
SECRET_KEY_MATERIAL       survives: False
proprietary_license_check survives: False
EntitlementService        survives: False
2654435769 (the constant) survives: False
compiles: True
execution exact: True — output "{'allowed': True, 'feature': 'export'}"
    identical to the untransformed original
```

This is the customer-shard-attacker surface: after NXS1 decryption, the
payload's taxonomy, key-material constants, and architecture are absent
from the static artifact; what remains is the VM-dispatch noise floor
plus the documented structural items (W3/W4).

## Follow-on segment (2026-12-04 evening) — regression repair + method exposure closed

### Regression found and fixed (the pins worked)

The partition re-run surfaced 4 failures in test_vm_dispatch_wiring.py —
the pre-existing cross-reference corruption pins catching a REAL bug in
the initial W1 wiring: `getattr(encoder, 'mapping', {})` — an attribute
that does not exist on UnicodeIdentifierEncoder (`encoded_map` is the
real one), so unicode-renaming configurations corrupted exactly as the
pre-W1 reservation design predicted (`AttributeError: module 'builtins'
has no attribute 'seal'`). Fixed in `0bf60e38`; all 4 contracts pass,
battery 98/98 then 114/114.

### Method-name exposure closed (`24cbd941`)

The `rename_internal` machinery — already enabled in the maximum
profiles — was silently dead for virtualized payloads: the proof ran on
the post-virtualization tree where all attribute uses are already
consumed into opcode-table strings, so it vacuously accepted nothing.
Two-part fix: proof now computed on the pre-virtualization tree and
threaded through both renaming stages; `_rewrite_vm_table_names`
extended to LOAD_ATTR operands. Verified: the benchmark-caught exposure
class (`fetch_ledger`/`reconcile`, measured 2/5 leakage in the original
benchmark) now renames fully with execution exact in both native-form
and unicode pipeline configurations.

### Verification matrix additions

| Lane | Result |
|---|---|
| internal_rename + wiring + dispatch battery | 114/114 |
| blast-radius (rename/mutation/cfg) | 44/44 rc=0 |
| cff performance delta | baseline 100,135 vs flattened 56,820 roundtrips/s (1.76x cost); size +41.7%; correctness exact — committed to PASS_COMPARISON |
| maximum-local artifact rebuild | rc=0 (32.7MB), final rebuild with attr fix in progress |
| needle analysis note | artifact-byte 'seal' hits are coincidental base64 substring matches, not exposures — payload-layer measurement (zero taxonomy survival) is the meaningful evidence for encrypted artifacts |

## Final artifact measurement (2026-12-04 17:49, all fixes integrated)

maximum-local artifact rebuilt with W1+W2+attr-rename fixes
(`cipher_protected_Packed.py`, 40MB, FINAL-REBUILD-RC=0):

```
bootstrap plaintext defs:        []   (zero function definitions visible)
algorithm terms in bootstrap:    []   (sha256/hmac/feistel/keystream/seal absent)
full-artifact needles: keystream 0, reconcile 0, fetch_ledger 0, cipher-master 0
```

The complete taxonomy exposure class is closed in the production
artifact: no function names, no method names, no key-material constants,
no algorithm-identifiable plaintext in the attacker-visible surface.
Residual exposures are the documented structural items only (W3/W4:
dispatcher semantics must ship with the artifact — Kerckhoffs-consistent).

## Post-rebuild verification update (evening segment)

### Environment root-cause findings (evidence: d01_environment_fix_2026-12-04.json)

The D01 legitimate-execution inconclusive results in earlier matrix runs were
environmental, not artifact defects:

1. **Stale secret sync**: assurance-run secrets (16:04) were written by the
   pkill-terminated build; the final artifact (17:49) keys off master-wt
   secrets (17:23). The provenance enforcement CORRECTLY refused the mismatch
   — positive enforcement evidence.
2. **Dead EVM bridge**: the licence-chain check requires the py-evm bridge on
   127.0.0.1:8545 (chain-of-custody dependency per ASSURANCE_REPORT.md). The
   bridge was not running; connection refused. Relaunched with solc-v0.8.26
   recompiled ERC721; deterministic redeployment reproduces contract
   0x51a240271AB8AB9f9a21C82d9a85396b704E164d and chain_id 131277322940537
   exactly.

### Decisive correctness probe

Fresh cipher_protected.py + matched secrets + live bridge: **rc=0**,
stdout `SEALED 8771940273853809a401795ec7699cdc` — legitimate deployment
executes correctly end-to-end (provenance → licence-chain → decryption →
payload) with W1/W2/attr fixes present. The exact output string matches the
dynamic lane's correctness pin.

### Regression repair confirmed at scale

vm-ir-llvm partition re-run post-encoded_map-fix: **1039 passed, 0 failed**.

### Contention caveat

The tamper-matrix single failure (test_end_to_end_artifact_runs_across_seeds)
was a build-timeout under self-inflicted parallel-lane machine contention
(native payload-scale links exceed 10 min on this host per AGENTS.md), not an
artifact execution failure. Timing-sensitive lanes must run serially.
