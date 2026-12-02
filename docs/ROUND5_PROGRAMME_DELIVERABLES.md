# Migration + round-5 programme — final deliverables

Programme SHAs: baseline `b96d1661` → current HEAD (see git log). All commits pushed to origin/master.
Working tree: clean except pre-existing untracked `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/secret_redaction_scan.json` (scanner output, not authoritative evidence).

## 1. Consolidated benchmarking findings and fixes

`docs/REGRESSION_TRACEABILITY.md` — complete ledger: every defect (F1–F7+), structural finding, and
operational finding across rounds 1–4, mapped to fix commits, regression tests, artifact-level
verification, and residual surface. **Verified.**

## 2. Regression-test coverage matrix

Same document, matrix section. Every fix is classified with the exact test demonstrating it; the one
gap found by this programme (injection-lane reproduction) was closed with
`tests/test_selfcheck_injection_lane.py` (6/6, exploit shapes reproduced against generated artifacts). **Verified.**

## 3. Complete Python/native feature inventory

`docs/NATIVE_PARITY.md` §2–3. Key evidence-based findings:
- artifact is always a Python program; both carriers execute identical payload semantics through CPython;
- the ONLY native-mode exclusions are the `func_transform` and `reflection` AST passes (disabled because
  their dynamic constructs do not compile faithfully under Cython);
- all enforcement is loader-resident and therefore carrier-independent by construction. **Verified.**

## 4. Native architecture and cross-platform packaging explanation

`docs/NATIVE_PARITY.md` §4: per-OS blob matrix (windows/.pyd, linux/.so, darwin/.dylib, android), no
arch/ABI dimension today, per-platform compilation required, single-file ≠ universal portability,
behavior matrix for blob-less platforms across default/native-only/portable modes. **Verified.**

## 5. Native migration implementation

Evidence-based verdict (`docs/NATIVE_PARITY.md` §5): loader-enforcement native migration **rejected with
measured reasons** (circular trust dependency; effort-only security gain against a threat class the
campaign already proved irrelevant to outcomes; measured correctness cost — the F1 hwid bricking defect
was caused exactly by dual-implementation drift; per-platform build-matrix multiplication). Implemented
instead: native-only deployment rigor — emission-contract tests proving no silent fallback
(`tests/test_native_only_no_fallback.py`, 4/4). **Verified as analysed-and-decided; the rejected
migration itself intentionally not implemented.**

## 6. Python runtime components eliminated

None removed — deliberately, per the stage-5 verdict: the bytecode fallback is the portability mechanism,
not debt. Its removal would destroy cross-platform reach or mandate per-platform build matrices while
purchasing zero security (the operator shard is the linchpin in every carrier). **Verified as a
documented negative decision.**

## 7. Python components legitimately retained

Loader bootstrap + enforcement orchestration (inherently pre-native), build pipeline, CLI, provisioning,
tests, benchmark tooling, worker generator. `docs/NATIVE_PARITY.md` §6. **Verified.**

## 8. Evidence no feature was removed or weakened

No product code was deleted in this programme. Commits are additive: regression tests, analysis
documents, emission-contract tests. `git diff b96d1661..HEAD --stat` shows docs+tests only. **Verified.**

## 9. Feature-parity test results

`tests/test_native_only_no_fallback.py` 4/4: native-only emits `FALLBACK_BLOB = "DISABLED"` (no marshalled
payload), default mode embeds the real payload, both modes ship the runtime fail-closed exit in
`_exec_fallback`, sentinel is the literal blob value. **Verified.**

## 10. Subscription live-verification evidence

`docs/REGRESSION_TRACEABILITY.md` §4 — live workerd runtime, exact exploit request before/after,
positive/negative cases, reproducibility, credentials handling. **Verified.**

## 11. Round-5 attacker-lane results

Fresh maximum artifact built from post-fix HEAD (`payload-1796211944`, 1.9MB, hwid-lock ENABLED with
native unwrap, hybrid carrier, dual-control remote split, fresh operator shard). Correct-host execution
verified RC=0. Lanes launched concurrently:

| Lane | Scope | Result |
|---|---|---|
| A | fresh black-box static | IN PROGRESS — see /home/nixon/absmax-tmp/r5build/lanes/RESULT_A_STATIC.md |
| B | white-box integrity/hwid retest | IN PROGRESS — RESULT_B_WHITEBOX.md |
| C | service oracle re-attack post-fix | IN PROGRESS — RESULT_C_SERVICE.md |

## 12. Updated architecture and security documentation

`docs/NATIVE_PARITY.md`, `docs/REGRESSION_TRACEABILITY.md`, `docs/MIGRATION_PROGRAMME_STATUS.md` created;
`docs/MAXIMUM_SECURITY.md` + `docs/RESEARCH.md` cross-reference them. **Verified.**

## 13. Outstanding risks and uncompleted work

- `func_transform`/`reflection` remain bytecode-only passes; Cython-safety investigation not performed
  (documented as the one open carrier-parity gap).
- Round-3 Docker-bridge fingerprint fragility remains an operational caveat (pin `--access hwid=`).
- Lane-generated artifacts lack licence binding in some historical rounds — round-5 artifact includes
  trial+expire+hwid, but licence-gate resistance specifically remains under-measured.
- Per-arch/per-ABI blob matrix dimension absent (one binary per OS) — documented, not implemented.
- Native-only formal deployment documentation (operator-facing) not yet written.
