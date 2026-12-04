# Audit response — cloud-session audit of 2026-12-04 (base commit 0188ee5)

Status matrix for the 15 high-confidence findings corroborated by the cloud
audit (`adversarial-obfuscator-audit.md` / `adversarial-obfuscator-full-audit.md`,
retrieved from the cloud session box). Fixes were made against master-wt HEAD,
each with regression pins, each verified non-breaking against blast-radius
suites. Nothing was patched over: every fix is at the mechanism root.

## Fixed and verified (10 findings)

| # | Finding | Root fix | Regression pin |
|---|---------|----------|----------------|
| F1 | Redaction proxies fail open on incomplete initialisation (high/security) | `opencode_go_unix_proxy.py`, `tokenharbor_unix_proxy.py`, `opencode_mitm_addon.py`: present-but-unloadable secret files and collector failures are now fatal at load (`SystemExit` — the proxy cannot start). Absent files remain correctly non-fatal (nothing exists to leak). Derivation failure is fatal exactly when both inputs exist; when the artifact/constants are absent the derived values do not exist and skipping is correct. | `tests/test_redaction_proxy_hardening.py` — 9/9 |
| F2 | Streaming redaction misses secrets split at the emit boundary (high/security) | `opencode_go_unix_proxy.py` emit(): the full pending buffer is scanned before cutting; any match spanning the cut clamps emission to the match start, so a partial secret is never emitted raw and never reassembly-lost. Carry-region protection for incomplete tails preserved. | same file — spanning/incomplete/carry/normal-window pins |
| F3 | `--verify-mba` wired to wrong result type (medium/correctness) | `scripts/build.py`: `validate()` returns a plain bool; the consumer used `.equivalent`, raising AttributeError into the swallowing except on every pair — MBA verification never actually ran. Consumer now uses the bool. | `tests/test_secfix_batch1_regressions.py` — 6/6 |
| F4 | Timing traps unreachable on return/exception exits (medium/correctness) | `obfuscator/timing_traps.py`: the end-timestamp and threshold check were linearly sequenced after the body — dead code on every normal exit. Body now wrapped in `try/finally`; the check runs on return, exception, and fall-through paths. | `tests/test_secfix_batch2_regressions.py` — behavioral AST pin; existing pins in test_ast_prologue/config_resolution/gadget_fix green |
| F5 | Affine dataflow auto-selection breaks string secrets (medium/correctness) | `obfuscator/dataflow.py`: auto-detection now only selects assignments of integer constants (bool excluded). String/bytes secrets are no longer rewritten into broken integer arithmetic. Explicit user opt-in unchanged. | batch2 — type-matrix behavioral pins |
| F6 | Artefact gate discards boolean property results (medium/benchmark-validity) | `scripts/transfer/artefact_gate.py`: explicit `False` from a property is now recorded as a definitive rejection instead of discarded. | batch1 structural pin |
| F7 | Native harness ignores failed builds (medium/CI correctness) | `scripts/ci/runner_execution_test.py`: nonzero build rc fails fast BEFORE the artifact-existence check (previously a stale/partial artifact green-lit failed builds). | batch2 ordering pin |
| F8 | Obfuscation fixture converts build failure into skip (high/CI validity) | `tests/test_obfuscated_payload.py`: build exceptions now propagate as test failures. A failing product build is a defect, not an environment skip. | batch2 absence pin |
| F10 | Shamir coefficients use non-cryptographic randomness (medium/security) | `scripts/dispersal/payload_dispersal.py`: coefficients now `secrets.randbelow` (CSPRNG). Predictable coefficients collapse the threshold scheme. | batch1 — structural pin + split/recover round-trip behavioral pin |
| F11 | Silent cryptographic downgrade in fragment encryption (medium/security) | `scripts/fragment/fragment_compiler.py`: missing `encrypt.aes` now raises (fail closed); the XOR-keystream fallback was **deleted**, not merely made unreachable. | batch1 — absence pin + positive AES-path control |

**Live validation of the F1 fix**: on first import after the fix, the proxy
correctly refused to start on this host — `maximum-packed` licence-derived keys
are statically underivable because that variant's artifact stores blob constants
under obfuscated names, yet those values are runtime-computable by an attacker
holding the (test) licence. The pre-fix proxy was silently serving traffic with
that coverage hole; the post-fix proxy fails closed exactly as designed. The
coverage gap itself is a **separate pre-existing issue** (derivation does not
understand the obfuscated constant layout) — see remaining-work item R1.

## Remaining work — scoped, not rushed

These are real but were deliberately NOT rushed: the operator requirement is
no regressions and no new bugs from fixes, and these need design decisions or
multi-path surgery that a hasty edit would violate.

- **R1 (follows F1)**: licence-derived-key redaction coverage for variants
  whose artifacts store `_BLOB_S0/_BLOB_S1/_NX_BUILD_ID` under obfuscated
  module names. Root fix direction: the build should emit a derivation
  manifest (variant → constant locations) alongside artifacts, or the
  derivation should structurally match the blob constants rather than fixed
  names. Until then the proxies fail closed for those variants — the correct
  security posture per the audit's own "fix redaction before further lanes".
- **F9 — enabled protection stages fail open** (high/security/design):
  `stage07_advanced_protection.py` (7 swallowing handlers) and pipeline
  degradation paths log SKIP and ship a weaker artifact than configured.
  Correct fix requires a product-level design: which stages are mandatory
  when enabled (fail the build) vs genuinely optional/best-effort, plus an
  explicit `allow_degraded` escape hatch for development. Blanket fatal-on-
  failure would break legitimate best-effort stages; blanket tolerance is
  today's bug. Design proposal needed before implementation; pipeline.py
  alone has 228 exception handlers requiring classification.
- **F12 — `target_python` ignored in cython build** (medium/correctness):
  confirmed real: `build_local_cython(source_content, target_python=None,…)`
  at `obfuscator/core/pipeline.py:1888` never references the parameter; the
  .pyx header hardcodes `language_level=3`. Semantic impact is limited
  (language_level only distinguishes py2/py3), so the honest fix is either
  wiring it through or removing the parameter — a contract decision, with
  two separate cython build paths to keep consistent. Not rushed.
- **F13 — cloud licence worker unused auth params** and **F14 — HuggingFace
  unpinned revisions**: not yet located in the master-wt tree under the
  audit's names (the audit base is 0188ee5; naming may differ). Needs exact
  citation cross-check against the full audit artifacts tarball still on the
  cloud box (`~/repos/adversarial-obfuscator-full-audit-artifacts.tar.gz`).
- **F15 — generated stego artifacts dominate the checkout** (repo health):
  ~1.0 GiB of committed LFS fixtures under `tests/fixtures/portable/`.
  Fix is a repo-policy decision (regenerate-on-demand vs keep) — needs
  operator sign-off because it rewrites how fixture-dependent tests run.
- **Dead conditionals** (5 confirmed sites) + misc quality defects from the
  audit tail: not yet swept.

## Verification status of the fix batches

- 9/9 redaction-proxy pins; 6/6 batch-1 pins; 6/6 batch-2 pins — all green.
- Blast-radius suites green after each batch: dataflow (cli+split),
  fragment-safety, artefact-gate, hook-timing, ast-prologue,
  config-resolution, gadget-fix.
- No existing feature was removed or degraded: the only deletion is the
  unreachable XOR fallback cipher (F11), which was itself the security bug.

## Cloud-session / infrastructure state

- Cloud Mac box (Darwin arm64, 12-core, 16GB) reachable via PTY-wrapped
  `devin ssh`; `caffeinate` anti-sleep running (pid 15001); local keepalive
  loop (pid 654242) restarts it if it dies. Scriptable exec helper:
  `/home/nixon/absmax-scratch/mac-run.sh`.
- Audit documents mirrored at `/home/nixon/absmax-scratch/mac-audit/`
  (PTY-noise caveat: re-pull with base64 for byte-exact evidence).
- Mac migration (workstation transfer + benchmarks there) and the
  end-to-end devirtualization attack experiment are the next-session items.

## Addendum — Mac workstation validation (2026-12-04)

The Darwin/arm64 cloud Mac is now a validated workstation. Evidence:

- Tree synced byte-perfect (sha256-verified scp through ssh ControlMaster mux)
- Python 3.12.16 (brew) venv with project dependencies
- **30/30 audit regression pins green** on arm64
- **88/88 protection-machinery battery green** (build-phases-security, lowering,
  macros, dataflow cli+split, fragment-safety, artefact-gate) in 20.5s
- **Native pipeline end-to-end PASS**: `EXEC-TEST-PASS darwin arm64` —
  Cython+clang build OK, no-fallback OK, execution OK (correct payload output),
  tamper-rejection OK, enforcement-armed OK
- Platform bug found by the migration itself and root-fixed: the startup-hook
  integrity check false-positived every Homebrew python (abspath vs symlinked
  base_prefix) — realpath fix verified by the passing execution above

## Addendum 2 — remaining findings resolved (2026-12-04 continued)

- **F13 licence-worker dead auth params — FIXED.** `deploy_master` accepted
  `auth_mode`/`auth_hash` and never used them in the generated worker —
  implying HWID authentication that did not exist. Params removed (zero
  in-tree callers passed them); silent no-op on a security boundary is worse
  than absence. Regression pin + phantom-worker/pipeline-security suites green.
- **F14 HuggingFace unpinned revisions — FIXED.** `_load_llm` now resolves
  revisions as explicit CLI pin > frozen-table pin > loud warning. Default
  gpt2 pinned to `607a30d783dfa663caf39e06633721c8d4cfcd7e` (verified against
  the Hub API; upstream frozen since 2024-02-19). `--model-revision` added.
  Scoped decision documented: unpinned custom models warn rather than fail
  hard — hard-fail is a product decision for the operator.
- **Dead-conditionals sweep — DONE (all 5 audit sites).** Dead `_hard_marker`
  variable, dead padding/kind/print branches, cosmetic `if True:` wrapper
  around licence-worker keygen dedented. Semantics unchanged; 20/20 pins.
- **macOS realpath platform bug — FIXED** (discovered by the Mac migration
  itself; startup-hook trust check false-positived every Homebrew python).
- **Attack experiment — COMPLETE with verdict**; see
  ATTACK_EXPERIMENT_2026-12-04.md. Payload plaintext extracted through the
  full 7-layer chain; reconstruction verdict measured: skeleton-not-source,
  algorithm structure exposed, semantic identifiers permanently gone.

### Still open (operator decisions or design work)

- **F15** ~1GB stego fixtures: tracked-vs-regenerated policy — operator decision.
- **R1** redaction derivation manifest: fail-closed posture is correct until
  the build emits authoritative derivation metadata; design work, not yet implemented.
- **F9 residual**: pipeline.py's broader exception-handler classification
  (228 handlers) — the explicitly-enabled protection stages are fixed; the
  full classification remains scoped.

## Addendum 3 — R1 derivation manifest implemented (2026-12-04)

- **R1 licence-derived-key redaction coverage — FIXED.** Measured coverage gap:
  5/6 benchmark variants expose `_BLOB_S0/_BLOB_S1/_NX_BUILD_ID` as top-level
  literals; `maximum-packed` buries the entire inner artifact under **25 layers**
  of randomized encode/exec packing plus a zipapp (`runpy.run_path`) layer, so
  name-based AST derivation found nothing and the proxies correctly failed closed.
- Root fix shipped as `re-bench/tools/nx_redaction_manifest.py`: statically peels
  packing layers by executing each stub on a patched copy whose exec/runpy sinks
  are textually replaced with capture functions (BaseException escape so stub
  `except Exception` handlers cannot swallow it). The innermost artifact body
  never executes — peeling stops when the constants are visible as literals.
  Writes `cipher/redaction-manifest.json` per variant.
- All three lane proxies (`opencode_go`, `kern`, `tokenharbor`) consume the
  manifest; malformed manifest is fatal where the proxy is fail-closed
  (opencode-go). Live verification: all 6 variants derive (maximum-packed via
  peel), proxy `load_redactions()` = 435 pairs / **0 failures**.
- **Residual CLOSED (same day)**: kern/tokenharbor fallback lanes are now
  aligned with the primary lane — derivation failure fatal when inputs exist,
  operator-mask coverage added to both, kern gained the failures mechanism it
  lacked entirely, tokenharbor's hardcoded 2-variant coverage (which left every
  maximum-* variant unredacted) now globs all secrets directories. All three
  lanes live-verify identically: 435 pairs, 312 licence-derived, 57 operator-mask.
  Regression pins added.

## Addendum 4 — F15 stego fixtures: assessment complete, decision staged (2026-12-04)

**Measured facts:**

- `tests/fixtures/portable/` holds ~1018 MB across 11 files. The weight is four
  stego builds: `constructs_source_Nixon-Enc_Debug_stego.py` (562 MB),
  `Silent_stego` (162 MB), `Debug_Packed_Stego` (162 MB), `Silent_Packed_Stego`
  (151 MB), plus two non-stego packed builds (~6.6 MB each, negligible).
- **Zero consumers exist.** Exhaustive search of tests, scripts, pydeobsbench,
  re-bench tooling, CI workflows, Makefile: nothing loads any
  `constructs_source_Nixon-Enc_*` file. The only references are the inventory
  JSON (a catalog, not a consumer) and the files' own report.
- CI's `portable-deep-matrix.yml` builds `--stego` artifacts **fresh** from
  source in its matrix — the regeneration path is exercised continuously and
  takes ~128 s per the committed report. The deliberately-committed fixture is
  `secure_demo_protected.py` (340 KB, documented in the README, CI-consumed) —
  unaffected by this item.
- Provenance is fully recorded in `constructs_source_Nixon-Enc.report.json`:
  2.6 KB source, build invocation, sha256 per output. Regeneration is
  deterministic modulo build timestamps.

**Recommendation (operator decision pending):** untrack the four stego giants
and the two packed siblings (they are build outputs, not features — nothing
references them, and git history plus the preservation bundles retain them
permanently). Keep: source, README, report.json, secure_demo pair. Net effect:
~1 GB off every clone and the working tree, at zero functional cost. The exact
commands, when approved:

```
git rm tests/fixtures/portable/constructs_source_Nixon-Enc_*.py
# regeneration, if ever needed:
#   ai-obf build tests/fixtures/portable/constructs_source.py --stego ...  (128s)
```

This is deliberately NOT executed autonomously: 1 GB of tracked content is a
repo-policy decision even when every consumer check comes back empty.

## Addendum 5 — F9 residual: silent-handler classification sweep (2026-12-04)

Systematic classification of pipeline.py's 205 try/except handlers (49 pure-pass
silent) by enclosing-function context:

**FIXED — 5 silent protection-emission handlers in `generate_hybrid_loader_script`
converted to fail-closed** (following the established split-bootstrap SystemExit
pattern): secure-temp emit, memory-hardening+fork-guard emit, vm-score emit,
driver-gate emit (all unconditional — emitted for every artefact), plus the
bytecode-fallback NXS1 rewrap (a blob the loader cannot parse is a build defect,
not a degrade path). Live-verified: full watermark build completes with all
protection snippets present in the shipped loader, gate armed.

**CLASSIFIED-LEGITIMATE (documented design, left as-is):**

- honey_pack decoy emit (~4386): decoys are declared optional layers by design —
  "a decoy that cannot be built is not a build failure" — shipping a broken decoy
  would be worse than none. Optional-layer semantics documented in place.
- section-split degrade path (~4333): **RECLASSIFIED AND FIXED after review.**
  Warn-then-degrade is still silent degradation for a DEFAULT-ON protection —
  --section-split defaults True with --no-section-split as the explicit opt-out,
  the identical shape as split-bootstrap which already fails closed. Now raises
  SystemExit with the opt-out instruction. Live-verified: a full sectioned
  watermark build completes with `_NX_SECTION_PACK` emitted correctly.
- residue shuffle (`_apply_residue`): documented best-effort randomization-on-top
  contract, explicitly returns input unchanged on failure.
- diagnostic side-channel writes (`residue_map` stash, `_NIXON_LAST_TRANSFORMS`):
  these feed test/manifest introspection only; failure cannot affect the artefact.
- build_native_vm (766) returns `""` as a failure *indicator* — the empty return
  is the caller-visible failure signal, not silent corruption.
- objcopy `.comment` removal (~2284): cosmetic hardening step verified as
  nonessential in the audit comments; the actual hardening verification happens
  afterwards ("VERIFY, do not assume").
- Cosmetic OSError/ValueError guards in CLI/file-handling paths (main, build_parser,
  _write_private_key_file): noise-level defensive code, no protection semantics.


**build.py sweep (completing F9 coverage):** all 7 pure-pass silent handlers in
scripts/build.py classified — seed-value fallback, 3 diagnostic-logging guards,
2 adaptive-benchmark JSON probe fallbacks, 1 proof-marking cosmetic. None carry
protection semantics; diagnostics are advisory by design. F9 sweep is complete
across both build paths.


**memguard test platform-gating (darwin workstation enablement):** three
memguard tests asserted Linux-only mechanisms unconditionally -- libc.so.6,
prctl(PR_SET/GET_DUMPABLE), and /proc/<pid>/mem -- none of which exist on
macOS. Exposed when the darwin/arm64 workstation battery ran 3-fail. Verified
non-regression: the F9 emit-handler changes touched only loader-generator
error handling, not snippet content, and the fork architecture itself runs
correctly on darwin (runner execution test passes, enforcement armed).
Platform posture, documented: the /proc/<pid>/mem channel the guard closes
does not exist on macOS -- memory access there requires task_for_pid with
kernel entitlements, a different and already-gated channel; the relevant
darwin anti-attach layer is the native enforcement bitmask path. The tests
now skip linux-only mechanism assertions off-linux while asserting the
report's honesty invariant everywhere; linux runs unchanged (7 passed).
Mac battery at HEAD: 88 passed, 3 skipped -- green on arm64 for the first
time.


**Variant-pool wiring — broken-forever feature root-fixed (found 2026-12-04
during the vm-dispatch end-to-end build):** scripts/build.py's variant-pool
stage was fed ir_output — LLVM IR text — into ast.parse on every successful
irgen build, a guaranteed IndentationError crash (fail-closed since the F9
fix, previously silent). Where irgen was skipped it ran on the raw payload
instead of the obfuscated intermediate. And even with correct input nothing
injected a selection: generate_variants wrote metadata files no consumer
read, so no artifact ever carried variant diversity. Root fix: invocation
moved before stage_ir_compile with obfuscated_output as the unified input
on both paths, and the documented one-variant-per-build-seed selection is
now written back over the intermediate, so the diversity reaches the IR
and the shipped artifact for the first time. Verified end-to-end: full
default build completes (previously crashed), injection log fires, artifact
executes with correct output (RESULT 941 == 17*114 % 997). Known-incomplete
targeting documented: the crown-jewel function name is the literal
placeholder 'target', so the structural transform slots no-op on real
payloads and variants currently contribute per-seed variable scrambling;
wiring the crown-jewel selection is a product decision, not a bug. Pinned
in test_secfix_batch2_regressions.

**Residual posture**: the remaining build_project cluster (5576-8047, 8 handlers)
carries the warn-by-design philosophy already annotated in-source ("WARN by
default, REFUSE only when asked" — deliberate drift tolerance). No further silent
protection-stage omissions were found in the sweep.
