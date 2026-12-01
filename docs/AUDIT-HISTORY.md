# Audit History (consolidated 2026-11-30)

Consolidation of the five dated audit reports. Each section reproduces one original document verbatim; filenames in section headers preserve provenance. These are historical records — content reflects the tree as it was on each date.



---

# ==== ARCHIVED DOCUMENT: `AUDIT-2026-10-19.md` ====

# Repository Audit — 2026-10-19

**Repo:** `/home/nixon/Projects/adversarial-obfuscator`
**Baseline audited:** `f76325d` ("Post-hardening rerun: 216/216, T=1.00 reconfirmed, VM positive preserved")
**Method:** continuation of the opencode session `ses_f93c9d6c9ffelesiWF5eqGUNdj`
("Obfuscator folder organization and archiving", 2026-09-20 → 2026-09-23), which
dispatched five parallel audit agents and then stalled for ~2 h before a
`provider.quota` 429 killed it. The five agent reports were recovered from
`opencode.db` and re-verified against the current tree; every finding below
was re-checked at `f76325d` before being reported as open.

**Legend:** `VERIFIED` = re-checked in this session with a command or file
reference. `FIXED` = changed in this session. `STILL OPEN` = confirmed present
at the time of this audit.  A `STILL OPEN` marker followed by
`RESOLVED <date>` records that a later round fixed it: this document is
a dated snapshot, and the resolution notes point at the round that
closed it (see `docs/AUDIT-2026-10-19-followup.md` and
`docs/AUDIT-2026-10-20.md`).
at `f76325d` and not changed. `UNVERIFIED` = could not be conclusively checked
here; the missing evidence is named.

---

## 1. Executive Summary

The repository is in materially better shape than the session's own reports
claimed, because the fixes from 2026-09-27 → 2026-09-29 landed after the
audit. Re-verification against `f76325d` shows most of the four final-round
agent findings are already closed.

Three findings were **not** in the agent reports and are new here. All three
were found by doing what the agents were asked to do but did not do — tracing
the *shipped artifact* rather than the module internals:

1. **The default build produced a dead artifact ~80 % of the time.** The
   adversarial prompt-injection pass runs *after* the string obfuscator and
   rewrote the emitted ChaCha20 seal literals. The stub raises
   `ValueError("bad string seal")` on a malformed seal, so the artifact died
   at import. Fixed; 25/25 consecutive builds now run.
2. **The same pass injected a numpy training loop into the ChaCha20
   rotate-left helper**, which made the remaining builds appear to hang.
   Fixed with the same change.
3. **`mlockall(MCL_FUTURE)` leaked out of `MemoryGuard`**, permanently capping
   every later page fault at `RLIMIT_MEMLOCK` (8 MB on this host). This is a
   production bug, not only a test bug: the second monitored call through
   `KernelAssistedExecutor` leaves the process unable to allocate. Fixed.

The repo's own `test_opcount_truth.py::test_no_bare_141_claim_in_code` was
**failing at `f76325d`** (a generated research artifact contains the digits
"141" by coincidence, not as a verified op-count claim). Fixed.

After these fixes the whole test suite is green: **4098 passed, 14 skipped,
0 failed** (main suite 5 m 01 s, bench group 2 m 38 s), and 25/25
consecutive default builds produce an artifact that actually runs.

One structural caveat applies to every performance/robustness number in the
repo: the host used for this audit was under memory pressure (≈230 MB free
of 7.6 GB, with the agent session's own tooling accounting for 6.3 GB of
RSS), so the full suite had to be run in slices. That pressure is also what
turned the `mlockall` leak (§3.2) into a visible z3 segfault; the leak
itself is host-independent. The measured results are in §15.3.

---

## 2. Critical Issues

None open. The seal-corruption regression (§3.1) was the only finding that
produced a non-functional default artifact; it is fixed and regression-tested.

---

## 3. High-Severity Issues

### 3.1 Adversarial injection corrupted the emitted seal and decoder stub — FIXED

| Field | Value |
|---|---|
| Severity | **HIGH** (default build produced a non-running artifact) |
| Files | `obfuscator/adversarial.py:223-303` (`_inject_prompt_strings`), `obfuscator/adversarial.py:178-217` (`_inject_func_dead_code`) |
| Found by | end-to-end build→run loop (not present in the five agent reports) |
| Affects v19 | yes — it is the default build path |
| Regression | introduced by `bc6b527` (2026-09-29, "ChaCha20 string default"); latent before, silent in XOR mode |
| Safe to fix | yes, fixed here |

**What.** `scripts/build.py` Stage 1.5 runs
`phase_adversarial_injection` on the *already-obfuscated* payload
(`config/default.json` sets `phase2.enabled=true` and
`phase2.features.adversarial=true`, so this runs by default). The pass
prefixes a prompt string to arbitrary string literals:

```python
node.value = prompts[injected] + " | " + node.value   # adversarial.py:249
```

After the string obfuscator, almost every literal in the file **is** a
ChaCha20 seal (`<var> = '<seal hex>'`). Prefixing prose to one of them
corrupts it, and the emitted stub fails closed:

```
File "build/hello_obfuscated.py", line 20, in _nixon_…
    _nx_r = bytes.fromhex(_s)
ValueError: bad string seal
```

**Why it is a problem.** The measured failure rate matched the model exactly:
with ~10 seals per artifact and a 15 % per-literal injection probability,
`1 - 0.85^10 ≈ 80 %`. Measured at `f76325d`: **1 build in 5 ran, 4 died.**
The README quick-start — the first thing a new user runs — was broken.

A second failure mode came from the same pass: `_inject_func_dead_code`
injected the numpy training-loop template into the ChaCha20 rotate-left
helper nested inside the decoder stub, so *every* seal decryption ran a
15-iteration numpy loop. The artifact did not error — it simply took
effectively forever (confirmed with `timeout -s INT`, which showed the
stack inside `_nx_rl`).

**Fix.** Two guards in `obfuscator/adversarial.py`:

* `_is_seal_literal()` recognises an emitted seal (hex, even length, ≥ 28
  bytes) or a legacy XOR seal (base64) and the prompt pass never rewrites
  one. A false positive only means a prompt is *not* injected — it can
  never break the artifact.
* `_protected_function_ids()` protects the whole subtree of the emitted
  decoder stub (detected by its `_s` parameter and `fromhex` body) from
  both the dead-code and the prompt passes.

When no safe literal exists to carry a prompt, `_inject_prompt_constants()`
lands it as a standalone plaintext module constant instead — the pass runs
after the obfuscator, so the prompt stays readable in the artifact, which is
the whole point of the feature.

**Verification.** 25/25 consecutive default builds now produce an artifact
that prints `hello-nixon`; 12/12 in a second independent run. Prompts are
still present in the artifact as plaintext (`_nx_prompt_0`, `_nx_prompt_1`),
and no seal literal is modified. Regression tests:
`tests/test_adversarial_seal_integrity.py` (4 tests, including an
end-to-end build→run loop over 5 builds).

### 3.2 `mlockall(MCL_FUTURE)` leaked out of `MemoryGuard` — FIXED

| Field | Value |
|---|---|
| Severity | **HIGH** (production bug: the process can no longer allocate) |
| File | `scripts/kernel_assist/memory_guard.py:237` (`lock_memory`), `:326` (`close`) |
| Affects v19 | no (research subsystem), but it is a shipped module |
| Regression | long-standing, not a recent change |
| Safe to fix | yes, fixed here |

**What.** `MemoryGuard.lock_memory()` calls `mlockall(MCL_FUTURE)`, which is
**process-wide**, not scoped to the guard. `close()` undoes it — but
`close()` early-returns when `self._closed` is already set:

```python
def close(self) -> None:
    if self._closed:
        return          # <-- never reaches unlock_memory()
```

`KernelAssistedExecutor.execute_with_monitoring()` reuses one guard across
calls (`with self._memory_guard as mg:`). The first call closes the guard;
the second call's `lock_memory()` then locks the process, and the second
`close()` refuses to unlock it.

**Why it is a problem.** `MCL_FUTURE` makes *every future page fault*
require locked memory, capped by `RLIMIT_MEMLOCK` (8 MB here). After the
leak, any allocation past that budget fails: Python raises `MemoryError`,
and C/C++ allocators that do not check for null **segfault**. Reproduced
directly:

```
5 monitored calls done
allocated 128MB: MemoryError
```

The visible symptom in the test suite was a `z3` segfault inside
`Z3_set_error_handler` (z3's C++ allocator returning null), which aborted
the whole pytest process.

**Fix.** `lock_memory()` refuses to lock on a closed guard, and `close()`
always attempts `unlock_memory()` — including on the early-return path.

**Verification.** `bench_kernel_assist.py` + `bench_redteam.py` together went
from *2 failures + a native crash* to **15 passed**; a 128 MB allocation
after 5 monitored calls now succeeds.

---

## 4. Medium-Severity Issues

### 4.1 `section_split.py` is not wired into any build — STILL OPEN (documented) — **RESOLVED 2026-10-19**

`obfuscator/section_split.py` is a complete, unit-tested sealed-section
streaming module with **zero non-test references** — `grep -rln section_split`
returns only `tests/test_section_split.py` and `tests/test_section_ro.py`
(plus the two docs below). No build, pipeline or loader path calls it.

This was a *documentation* problem, because `THREAT_MODEL.md` presented
"per-section fresh `os.urandom(16)` nonce" as an active control and marked
the row `TESTED`, and `SECURITY.md` cited it as an example of per-build key
generation. Both now say explicitly that the module is library-only and that
no shipped artifact is section-split, and the module docstring carries a
`NOT WIRED INTO THE BUILD` warning. **The underlying gap (no section-split
loader path, no `--no-section-split` switch) is still open** and needs a
decision: wire it, or drop the module.

> **RESOLVED 2026-10-19** (`docs/AUDIT-2026-10-19-followup.md` §4): the
> module was wired into the hybrid loader as an opt-in feature
> (`--section-split` / `--section-count`).  The escape hatch this section
> asked for is the default: the feature is OFF unless the flag is
> passed, so no `--no-section-split` switch is needed.  The module was
> kept (it is the only sealed-section streaming in the tree, so deleting
> it would have lost a real capability) and the "library-only" wording
> in `SECURITY.md` / `THREAT_MODEL.md` was corrected.

### 4.2 `make lint` can never fail — STILL OPEN (deliberate) — **RESOLVED 2026-10-19**

`Makefile:255` is `-pylint … || pyflakes … || true`; the trailing `|| true`
means the target always succeeds, so the CI step
(`pip install pyflakes && make lint`, `.github/workflows/build.yml:27`) is a
no-op.

**Not changed here, on purpose.** `pyflakes obfuscator/ native/ scripts/`
currently reports **1428 findings** (almost all unused imports). Dropping
`|| true` would turn CI red immediately — that is a cleanup campaign, not a
one-line change, and it is a decision the maintainer should make. The
measured number is recorded here so the decision can be made on evidence.

> **RESOLVED 2026-10-19** (`docs/AUDIT-2026-10-19-followup.md` §5): the
> cleanup campaign ran and the gate is now real.  `ruff.toml` enforces
> F401/F402/F541/F601/F602/F811/F821/F841, `make lint` fails on a
> finding, and CI installs ruff from a **pinned** `requirements-dev.txt`
> so the gate is reproducible.  F403/F405 are ignored with the reason
> recorded, and the consequence of ignoring them (undefined names
> hiding behind star imports) is closed at runtime by
> `scripts/lint/check_undefined_globals.py`, which runs as part of
> `make lint`.

### 4.3 `--tor` / `--tor-proxy` are not on the canonical CLI — FIXED (documented)

`scripts/build.py --help` has no Tor flag; the flags live on the
`obfuscator/core/pipeline.py` CLI's `build`/`build-farm` subparsers
(`pipeline.py:2941-2942`, `:3019`). The README presented `--tor` as a
top-level build flag. The README row now names the owning CLI explicitly.
(Adding a passthrough to `scripts/build.py` is a feature change, not an
audit fix.)

---

## 5. Low-Severity Issues

| # | Finding | File | Status |
|---|---|---|---|
| 5.1 | Emitted loader compared MACs with `==` instead of `hmac.compare_digest` (timing side-channel on the HWID unlock tag and the string-table HMAC) | `obfuscator/core/pipeline.py:1464`, `obfuscator/core/sources.py:5591` | **FIXED** — both now use `compare_digest`; the loader imports `hmac as _hl_hmac` for it |
| 5.2 | Emitted Windows self-delete used `Popen(cmd, shell=True)` with the target path interpolated into a `cmd.exe /c "… del /f /q "<path>""` string — a path containing cmd metacharacters could inject | `obfuscator/core/sources.py:6157` | **FIXED** — replaced with `os.chmod(t, 0o600)` + `os.unlink(t)`, no shell, no command string at all. The security-relevant part (overwriting the file with random bytes) is unchanged; the *delete* is now best-effort, so a file that Windows keeps locked (a running `.exe`) stays on disk instead of being removed by the old detached `cmd.exe` retry — the old retry was itself racy, and it could not delete a locked image either |
| 5.3 | `setuptools` was imported (lazily) by the Cython build path but not declared in `requirements.txt` | `obfuscator/kernel_gen.py:238`, `scripts/phases/phase_pytoc.py:41` | **FIXED** — `setuptools>=68.0.0` added |
| 5.4 | The C fast tier fell back silently (`except: pass`), so "fast tier never engaged" was indistinguishable from "fast tier never requested" | `obfuscator/kernel_gen.py:147`, `:194` | **FIXED** — `NIXON_KERNEL_FAST_DEBUG=1` now reports the fallback (same pattern as `NIXON_LADDER_DEBUG`) |
| 5.5 | `NIXON_LOG_REDIRECT=1` exported into the environment hijacked pytest's own stdout (the redirect is installed at import of `obfuscator/core/utils.py`) | `tests/conftest.py:3` | **FIXED** — now forced to `"0"` instead of `setdefault` |
| 5.6 | Emitted KMS/DoH key fetch used `ssl._create_unverified_context()` (MITM-able), reachable only when the operator sets `--net-url` | `obfuscator/core/sources.py:5993`, `:6128` | **STILL OPEN** — LOW because the default `NET_URL` short-circuits it; the honest options are CA pinning or documenting `--net-url` as MITM-exposed — **RESOLVED 2026-10-19** (verified context; an operator CA is ADDED via `--tls-ca-bundle`, never a disabled check) |
| 5.7 | `decoy_apis.py` templates carry `str.format` escapes (`{{`) but are filled with `str.replace`, so every dict-returning decoy emitted `return {{…}}` — a set containing a dict, which raises `TypeError` when called | `obfuscator/decoy_apis.py:166` | **FIXED** — the escapes are now undone; 2 regression tests added |
| 5.8 | `ssl`/key-management nuance: the trial state symlink case failed **open** (returned `"ok"`, silently disabling rollback detection) while the emitted runtime gate intended to fail closed — but its `raise` was swallowed by the enclosing `except Exception: pass` | `obfuscator/trial_bind.py:386` (build-time) and `:627` (emitted) | **FIXED** — both now return `"tampered"`, which the caller turns into `_nx_kill("trial-tampered")`; the existing test that encoded the fail-open expectation was updated, and 2 new tests added |
| 5.9 | `obfuscator/core/utils.py` opens `build.log` in the CWD with mode `"w"` at *import* time, truncating any existing file of that name | `obfuscator/core/utils.py:6` | **STILL OPEN** — INFO; the path and behaviour are documented in the README, so changing it is a behaviour change — **RESOLVED 2026-10-19** (the redirect is now explicit: `enable_log_redirect()`) |
| 5.10 | Provenance removal wrote the real error-message map to `./error_codes.json` — a **tracked** file whose committed content is a placeholder — so every build/test run that touched provenance left the working tree dirty and put the removed strings back into a committable file | `obfuscator/provenance.py:106` | **FIXED** — the map now goes to `build/error_codes.json` (gitignored), or to an explicit `codes_path`; the tracked root placeholder is never overwritten |

---

## 6. Bugs and Logic Errors

All bugs found are listed in §3 and §5. Summary of the four code defects fixed
in this session, each with a regression test:

| Defect | Symptom | Test |
|---|---|---|
| Prompt injection corrupts ChaCha20 seals | `ValueError: bad string seal` at import | `tests/test_adversarial_seal_integrity.py` |
| Prompt injection mutates the decoder stub | artifact hangs (numpy loop in `_nx_rl`) | same file |
| `mlockall(MCL_FUTURE)` never released | later allocations fail (`MemoryError` / native segfault) | covered by the `bench_kernel_assist` + `bench_redteam` combination |
| `decoy_apis` `{{` escapes | decoy raises `TypeError` when called | `tests/test_decoy_apis.py` (2 new) |

The trial-state symlink fail-open (§5.8) is a fifth, and the
`test_opcount_truth.py` failure (§15.1) a sixth.

---

## 7. Incomplete / Partially Implemented Features

| Feature | Verdict | Evidence |
|---|---|---|
| Section splitting (`section_split.py`) | **NOT WIRED** at the time of this audit — library-only, tested, never called. **RESOLVED 2026-10-19**: wired into the hybrid loader as opt-in `--section-split` | `grep -rln section_split` → only the two test files |
| `--pytoc` true in-memory native exec | **PARTIAL** — best-effort Cython compile; the vendor's "in-memory exec" is not matched | `scripts/build.py` `--pytoc` handling; audit re-verified |
| White-box 8→12 round randomization | **UNVERIFIED** — round-trip and diversity hold (`tests/test_wb_rounds.py`), but no per-build round-count draw was found | `obfuscator/flow_entangle.py`; re-verified at `f76325d` |
| Version selection (vendor v2.0) | **PARTIAL** — Python ≥ 3.10 floor only, no per-version target matrix | `scripts/build.py` floor check |
| Env gate fail-closed (vendor pin behaviour) | **PARTIAL by design** — we warn and honour `NIXON_VERIFY_SKIP_VERSION_CHECK`; the vendor `os._exit`s | documented in `archive/third_party_samples/README.md` gap-A |
| `kernel_fast` C tier | **LIBRARY-ONLY** — reachable only as a lazy fast path inside `kernel_gen.py`, no CLI flag | now observable via `NIXON_KERNEL_FAST_DEBUG=1` |
| `scripts/classification/function_classifier.py::_check_license` | **PLACEHOLDER** — pass-only, documented as future work | `function_classifier.py:332` |

---

## 8. Dead / Orphaned Code

* `obfuscator/section_split.py` — see §4.1. Now explicitly labelled.
* `scripts/classification/function_classifier.py::_check_license` — a
  documented pass-only placeholder. Left in place; it is explicitly
  documented as future work.
* `obfuscator/core.py` and `native/stub.cpp` — confirmed **absent** (the
  `obfuscator/core/` package replaced the former). Stale references in
  `docs/ROADMAP.md`, `docs/stub_integration_plan.md`,
  `scripts/phases/phase01_obfuscate.py`, `scripts/generate_payload_h.py` and
  `scripts/evidence/ledger.py` — **FIXED** (all now point at
  `obfuscator/core/transforms.py`).
* `docs/stub_integration_plan.md` — written against `nixon_stub.cpp` and
  `orbital-relay/`, neither of which exists. **FIXED** with a
  `HISTORICAL / NOT CURRENT` banner.

---

## 9. Integration / Wiring Problems

| Item | Verdict | Evidence |
|---|---|---|
| `--diagnostic` / `DiagClock` | WIRED | `scripts/build.py` flag + init/finalize |
| `--no-*` + `opt_level` forwarding | WIRED | `scripts/phases/phase01_obfuscate.py` |
| `vm_check()` in the loader | WIRED | `obfuscator/core/pipeline.py` |
| `--force-output` guard | WIRED | `scripts/build.py` refuses `-o` outside `build/` |
| `--build-id` | WIRED | `scripts/build.py`; now documented in the README CLI reference |
| `--tor` / `--tor-proxy` | **PARTIAL** — see §4.3 |
| `section_split.py` | **UNWIRED** at the time of this audit — see §4.1. **RESOLVED 2026-10-19** |
| `PythonORAM` alias | WIRED | `scripts/runtime/oram_sim.py` |
| `phase_synthesis` apply → live opts | WIRED | `scripts/phases/phase_synthesis.py` |

---

## 10. Documentation vs. Implementation Discrepancies

All **FIXED** in this session:

| Doc claim | Reality | Fix |
|---|---|---|
| `README.md` quick-start `-o /tmp/qs_hello.py` | **refused** by the path-traversal guard — the documented first run could not work | `--force-output` added to the README and to all 7 `docs/USER_GUIDE.md` commands |
| `docs/PLATFORMS.md:27` "All 624 tests pass" | 4108 tests across 224 files | updated |
| `docs/PLATFORMS.md:37` "stub_win.cpp (1550 lines)" | 2009 lines | updated |
| `docs/ROADMAP.md` "146 passing", "113 Phase 2 unit tests" | stale (June 2026 numbers) | updated + the section is marked as a design record |
| `docs/ROADMAP.md` "behind the `--phase2` flag" | Phase 2 is **on by default** (`config/default.json`); `--phase2` is a hidden compatibility flag | updated |
| `docs/DEVELOPER.md` "add to `test_phase2.py` (or `tests/phase2/`)" | neither exists | now points at `tests/test_<feature>.py` |
| `docs/stub_integration_plan.md` | anchored on `nixon_stub.cpp` / `orbital-relay` | `HISTORICAL / NOT CURRENT` banner |
| `obfuscator/core.py` references (3 code files + 3 docs) | the file does not exist | all repointed at `obfuscator/core/transforms.py` |
| `README.md:202` "# 44 passed" / ":218" "# 313 passed" | 60 / 340 | updated + re-dated |
| `README.md` "12 Linux-checkable signals" | 14 signals, 12 of them Linux-checkable (`registry_keys`, `wmi_bios` are Windows-only) | reworded |
| `README.md` CLI reference missing `--build-id` | flag exists | added |
| `README.md` `--tor` row | flags are on a different CLI | reworded to name the owning CLI |
| `SECURITY.md` / `THREAT_MODEL.md` present `section_split.py` as an active control | the module is never called | both now say "library-only, not wired" — later corrected again when it was actually wired (2026-10-19) |

---

## 11. MMD / Mermaid Diagram Issues

**None.** `grep -rl '```mermaid' --include="*.md" .` (excluding `.git`) returns
no files and `find . -name "*.mmd"` returns nothing. There is no Mermaid
diagramming in this repository, so there is nothing to node-check.

---

## 12. v1–v19 Implementation Audit

### 12.1 Do v11–v19 exist? — **NO**

* `grep -rliE "v1[1-9]\b" --include="*.md" .` (excluding `.git`, `archive/`,
  `node_modules`) → **zero hits**.
* The only "v" numbering in the tree is the **vendor** history in
  `archive/third_party_samples/nyami-changelogs.md` (31 `## Version` headers,
  v1.1 → v9.0 + "Version 10 (announced…)") and `nyami-v10.md`.
* This project's own version is `shadow-compiler 2.0.0`
  (`scripts/build.py --version`), unrelated to the vendor numbering.
* `git tag` → `exp-v1.0`, `g2-baseline`, `g2-repaired`: three **experiment**
  tags added by the 2026-09-28/29 transfer research, not product versions.
  (The audit agent reported "zero tags" — true at `51f5015`, superseded since.)

**The "audit through v19" instruction has no v11–v19 target.** The version
namespace that does exist is the vendor's, and it is third-party history
(`archive/third_party_samples/README.md` states this explicitly and the
evidence was re-confirmed).

### 12.2 Vendor version matrix (v1.1 → V10) vs. this pipeline

Re-verified at `f76325d`. `N-A` = Discord-bot / business-only feature with no
analogue in a build tool.

| Vendor ver | Headline feature(s) | Verdict | Evidence |
|---|---|---|---|
| 1.1 | Variable Renamer; Integer Obfuscator | COMPLETE / COMPLETE | `obfuscator/core/transforms.py` `SymbolRenamer`, `InstructionSubstitutor`; `obfuscator/dataflow.py` MBA chain |
| 1.2 | Anti-debug; `SELF_DELETE`/`SECURE_DELETE`; bot UI | COMPLETE / PARTIAL / N-A | `obfuscator/core/sources.py` anti-debug blocks, `obfuscator/macros.py`; ours is kill-ladder wipe+exit, deliberately not detached self-corruption |
| 2.0 | Anti-debug rework + VM; `VM_CONFIDENCE`; version selection; KOD | COMPLETE / COMPLETE / PARTIAL / COMPLETE | `obfuscator/vm_score.py` `SIGNALS` (14) incl. `clock_bias`; KOD default-OFF, `NIXON_KOD`; version selection = ≥3.10 floor only |
| 2.1 | Renamer + string obfuscator compat | COMPLETE | `obfuscator/string_crypto.py` |
| 2.2 | Function Obfuscator; Import Protection; Trial; anti-tamper | COMPLETE ×4 | `transforms.py` `FunctionTransformer`; `stdlib_audit.py`; `obfuscator/trial_bind.py` |
| 2.3 | Function Obfuscator rework; presets; structure rework | COMPLETE / PARTIAL / COMPLETE | presets ≈ `obfuscator/opt_levels.py` (O0–O5) |
| 2.4 | Optimization option | COMPLETE | `obfuscator/opt_levels.py` |
| 2.5 | CFF; opaque predicates; wrap-in-function; minifier; number convertor; junk; bytecode transform; MBA recode; import protection; polymorphic layers; medium anti-debug | COMPLETE across the board | `ControlFlowFlattener`, `OpaquePredicateInjector`, `EnhancedJunkInserter`, `obfuscator/dataflow.py`, `obfuscator/residue_random.py` |
| 2.6 | Roles (bot); more optimization levels | N-A / COMPLETE | 6 levels O0–O5 |
| 2.7 | Beta role; Lua obfuscator; free day | N-A / **MISSING** / N-A | no Lua target |
| 2.8 | Compress code (pyzstd); version check; auto module install | COMPLETE / PARTIAL / **MISSING** | `obfuscator/compress_contest.py`; version check is warn-only; no pip-install path |
| 2.9 | CFF recode; string encryptor recode | COMPLETE | ChaCha20 default, XOR legacy (`obfuscator/chacha20.py`) |
| 2.9.5 | PyInstaller `.spec` return | COMPLETE | `scripts/build.py --pyinstaller-spec` |
| 2.9.6 | Anti-debugger / KOD crash fixes | COMPLETE (no crash; guards) | KOD default-OFF report-only |
| 3.0 | Bot reskin | N-A | — |
| 3.1 | Lite Function Obfuscator; module interconnectivity (`__all__`); junk off outer layer | COMPLETE ×3 | per-function path; `obfuscator/macros.py` `__all__` |
| 3.2 | Python 3.14; polymorphic key derivation; enc methods | PARTIAL / COMPLETE / PARTIAL | 3.14 compat UNVERIFIED; PBKDF2 per-build (`obfuscator/hwid_lock.py`); AES-CTR + ChaCha20 + XOR, no SHA-512-as-cipher (hash, not cipher) |
| 3.3 | Python→C (PYTOC); roulette/shards/leaderboard | PARTIAL / N-A | PYTOC is a best-effort Cython placeholder, not in-memory exec |
| 3.4 | Memory protection; compression; PYTOC+decompiler-breaker; Function Obfuscator | PARTIAL / COMPLETE / PARTIAL / COMPLETE | wipe-on-kill present; no `co_code` zeroing / gc sweep / segfault fallback in the Python path |
| 3.4.1 | Bot dropdown fix | N-A | — |
| 3.5 | `DETECT_FILE_TYPE()`; anti-tamper; Function/Lite + breaker | COMPLETE | `obfuscator/macros.py` |
| 3.6 | PyInstaller recode; string/function/lite updates | COMPLETE | — |
| 4.0 | Bot recode; tickets/rewards/…; compression REMOVED | N-A / COMPLETE (inverse) | we **kept** the compression contest (deliberate divergence) |
| 4.1 | PYTOC & macro compat; bot stability | PARTIAL / COMPLETE | PYTOC as in 3.3; macros incl. `IS_OBFUSCATED`, `GET_HID` |
| 4.5 | API system; on-website obfuscation; Anti-Monkey-Patcher; Trial recode; HWID encryption recode; Import Protection REMOVED | N-A / N-A / COMPLETE / COMPLETE / COMPLETE | `stdlib_audit.py` HMAC audit; `trial_bind.py` MAC+rollback; `hwid_lock.py` PBKDF2 |
| 5.0 | Ragebait; minifier/breaker/PYTOC recode; renamer/CFF/opaque/junk updates | N-A / PARTIAL | same PYTOC gap as 3.3/3.4 |
| 6.0 | White-box Feistel; anti-memory-dump; page protection; isolated executor; custom serializer; bootstrap; traceback suppression; ChaCha20 strings; anti-debug monitor; HWID PBKDF2; no `__nyami__` choke point; `marshal.loads` elimination | PARTIAL (mixed) | serializer COMPLETE (`obfuscator/nyser.py`); isolated executor COMPLETE (`obfuscator/hostguard.py`); traceback suppression COMPLETE (`obfuscator/core/pipeline.py`); WB round range UNVERIFIED; `co_code`-zeroing / gc-sweep / segfault-fallback MISSING in the Python path; one legacy `exec(marshal.loads(...))` remains |
| 7.0 | ZIPL/ZIP; rewrite; Python 3.10 support | **MISSING** / COMPLETE / COMPLETE | no ZIP container output; 3.10 floor COMPLETE |
| 8.0 | "too many to keep track of" | **UNVERIFIED** | no vendor detail to map |
| 9.0 | Per-build randomized kernel exports; IAT verification; `_verify_eval`; compiled-in scrambled keys; runtime-assembled salts; bind-once host dict; exec-path host identity; native watchdog; `_nyk_kill` removal; HWID commitment; backdoor removal; driver detection | PARTIAL | ideas mirrored in Python/Rust/C++; the **per-build native kernel module** with randomized `.pyd` exports does not exist |
| V10 | 141 lowered ops; 14 families; fusion; overhead claim; single failure path + exit-137 ladder; self-corruption; 12-mutation tamper sweep; sealed sections + guard pages; split-secret bootstrap; per-process name gate; audit-hook timing; residue randomization; diagnostic builds; provenance manifest; cross-compile; static HWID; crash-dialog suppression; WB 8→12; anti-VM 8→12; anti-debug 11 families; trials 1h–1y; watermark refuse-to-run | MIXED COMPLETE/PARTIAL | lowering: **140** ops (not 141) / 20 families / 15 default-ON — verified; sections: **not wired** (§4.1); name gate, audit-hook, residue, diagnostic, watermark, static HWID, crash suppression COMPLETE; overhead numbers UNVERIFIED; self-corruption MISSING-by-design (kill ladder only); cross-compile PARTIAL |

**Note on the 141/140 discrepancy.** The vendor claims 141 lowered ops; the
repo's verified count is **140** (`NATIVE_OPS` length, `f76325d`). The
difference is `str.decode`, removed by the 2026-09-27 cascade, which
deliberately rewrote the truth-locked test/doc chain (149/148/140 → 148/147/139,
`ORIGINAL 52 → 51`). `tests/test_opcount_truth.py` and
`tests/test_lowering_parity_141.py` now assert the verified 140; the parity
file name is kept for stable references. **The repo is honest here and the
audit agent's "141 PASS" line was stale (the verified count is 140).**

### 12.3 Cross-version evolution spot-checks (no regression)

* **Trial: v2.2 → v4.5 → V10** — HMAC-SHA256 token, sealed last-seen stamp,
  rollback detection, static `HWID:<64 hex>` + PBKDF2 all present.
  `tests/test_trial_bind.py` → 30 passed.
* **White-box: v6.0 → V10** — `obfuscator/flow_entangle.py` round-trips with
  per-build diversity; the 8→12 per-build round draw is UNVERIFIED.
  `tests/test_wb_rounds.py` → 2 passed.
* **Anti-debug: v1.2 → v2.0 → V10** — `IsDebuggerPresent`,
  `CheckRemoteDebuggerPresent`, `NtQueryInformationProcess`, IAT slot checks,
  ptrace self-attach, `sys.gettrace`/`getprofile` + audit-hook enforcement,
  native silent-kill exit 137 all present. The exact "11 families" count is
  emergent, not a constant → UNVERIFIED. `tests/test_kill_ladder.py` +
  `tests/test_hostguard.py` → 25 passed.

---

## 13. Regression Findings

| Finding | Introduced by | Status |
|---|---|---|
| Seal corruption on ~80 % of default builds | `bc6b527` (2026-09-29, ChaCha20 string default) | **FIXED** here |
| `mlockall(MCL_FUTURE)` leak | long-standing | **FIXED** here |
| `decoy_apis` `{{` escapes | long-standing | **FIXED** here |
| Trial symlink fail-open (build-time) vs. intended fail-closed (emitted) | long-standing; the emitted `raise` was swallowed by the enclosing `except Exception: pass` | **FIXED** here |
| `test_opcount_truth.py` red at `f76325d` | `8598d55`/`5fd4224` era research artifacts under `docs/research/h0h5-results/` | **FIXED** here |

No other regression was found. The 2026-09-27 → 2026-09-29 commit series
(`7ca2a05` … `f76325d`) was re-checked against the tree and its claims
(4108-test suite, 140 ops, 20 families) reproduce.

---

## 14. Dependency / Build / Runtime Issues

* **Dependencies.** `requirements.txt` pins `requests`, `urllib3`, `numpy`,
  `Cython`, `cryptography`, `pytest`, `pytest-benchmark`, `z3-solver`, and
  now `setuptools`. Apart from the guarded `numpy` availability probe in
  `obfuscator/core/utils.py`, the third-party imports in `obfuscator/` are
  lazy and guarded. The emitted loader's crypto is stdlib-only (`hashlib`,
  `hmac`, `secrets`, `base64`, `zlib`).
  *Drift:* the local environment has `requests 2.31.0` (pin 2.33.0),
  `urllib3 2.8.0` (pin 2.7.0), `numpy 2.3.4` (pin 2.2.4),
  `Cython 3.2.1` (pin 3.0.12). CI installs from the pins, so CI is canonical.
* **CI.** Four workflows; `ci.yml` runs the full `pytest tests/` on 3.10–3.14
  with **no `-k`/`-m` filters**, plus `cargo test`/`cargo check` for `runtime`
  and `relay`; `cross-platform.yml` has a real `stub-win-msvc` job
  (`windows-latest`, `cl.exe`, generated `payload.h`, hard PE gate) and a
  mingw `stub-win` proof step. Gaps noted by the audit remain: the relay
  `cargo test` never runs for cross targets, and `shadow-build.yml` asserts
  no test gate on its output.
* **Build.** `make stub-linux` compiles cleanly. The `Dockerfile` has zero
  `|| true`; no `.o`/`.so`/test binaries are tracked. The image is tag-pinned
  (`ubuntu:24.04`), not digest-pinned.
* **Security over emitted code.** No `pickle` anywhere in `obfuscator/` or
  `scripts/build.py`; the detached self-corrupt spawner uses a fixed argv
  list with no shell; `hmac.compare_digest` is used on every real auth path
  (after §5.1); key material is `secrets`-sourced; `--output` escapes the
  build dir are refused without `--force-output`; the trial state uses
  `O_NOFOLLOW|0600`; the plaintext dump requires `NIXON_DUMP_RAW=1` and
  writes `O_EXCL|0600`.

---

## 15. Testing Gaps

### 15.1 A truth-locked test was failing at `f76325d` — FIXED

`tests/test_opcount_truth.py::test_no_bare_141_claim_in_code` scans the tree
for the digits "141" — the vendor's claimed op count — outside archives and
generated output. The generated transfer-research artifacts under
`docs/research/h0h5-results/` contain random CFI constants whose digits
spell "141" by coincidence, not as a verified op-count claim. The test now
skips that generated directory (with a comment explaining why) and passes.

### 15.2 The end-to-end build→run loop was untested — FIXED

No test built a payload and then *ran* the artifact. That is exactly the gap
that hid §3.1: the pipeline's internals all tested green while 80 % of
default builds produced a dead file. `tests/test_adversarial_seal_integrity.py`
now builds and runs 5 artifacts per session and asserts the output.

### 15.3 Remaining gaps

* **Test results for this session** (host: 7.6 GB RAM, Python 3.13.5):
  * main suite (`pytest tests/ --ignore-glob='tests/bench_*.py'`):
    **3946 passed, 14 skipped, 0 failed** in 5 m 01 s;
  * bench group (`pytest tests/bench_*.py`):
    **152 passed, 0 failed** in 2 m 38 s;
  * **whole suite: 4098 passed, 14 skipped, 0 failed**;
  * end-to-end build→run: **25/25** consecutive default builds produce an
    artifact that runs (plus 5/5 and 12/12 in two independent runs);
  * `make relay` was required before `tests/test_rust_relay.py` could pass —
    the test expects `build/orbital-relay`, which only exists after a
    cargo build. Three "failures" in the first run were a missing build
    artifact, not a defect; the tests are **not** self-skipping and should
    be.
* `clock_bias` has structural live-timer tests but no build flag of its own
  (it is wired indirectly through `obfuscator/vm_score.py`).
* `kernel_fast` compiled-kernel tests skip without a toolchain.
* `bench-file total` claimed as 24 in a `pytest.ini` comment — UNVERIFIED
  (there are 50 `tests/bench_*.py` files).

### 15.4 The bench group used to crash the suite, not just run long

`tests/bench_*.py` (50 files) is a benchmark suite: `pytest-benchmark` runs
each measured function many times, and several benches build or analyse a
payload.

Before the §3.2 fix it did not merely run long: `mlockall(MCL_FUTURE)`
leaked out of `bench_kernel_assist.py`, the next allocation-heavy bench
raised `MemoryError`, and pytest died in a native z3 segfault that took the
whole process with it — which is why the earlier full-suite runs "stalled"
at 8 % and looked like a hang. After the fix the group completes in
2 m 38 s, and the whole suite in under 8 minutes with zero failures.

---

## 16. Security Findings

| # | Finding | Severity | Status |
|---|---|---|---|
| 16.1 | Adversarial injection could corrupt the emitted seal and stub (→ dead artifact) | HIGH | **FIXED** |
| 16.2 | `mlockall(MCL_FUTURE)` leak (process can no longer allocate) | HIGH | **FIXED** |
| 16.3 | Trial-state symlink failed open, silently disabling rollback detection | MEDIUM | **FIXED** (both build-time and emitted gate) |
| 16.4 | Emitted MAC comparisons used `==` instead of `compare_digest` | LOW | **FIXED** |
| 16.5 | Emitted self-delete used `shell=True` with an interpolated path | LOW | **FIXED** |
| 16.6 | `ssl._create_unverified_context()` in the emitted key-fetch path | LOW | **STILL OPEN** — document `--net-url` as MITM-exposed, or pin a CA bundle — **RESOLVED 2026-10-19** (verified context + `--tls-ca-bundle`) |
| 16.7 | `decoy_apis` `==` comparisons in decoy functions | INFO | No action — decoys are never called; they must never guard real assets |
| 16.8 | `--payload` has no containment check (only `--output` does) | INFO | `--payload` is trusted-operator input by design (reading it is the tool's purpose) |

---

## 17. Technical Debt

1. **1428 `pyflakes` findings**, nearly all unused imports. `make lint` cannot
   fail because of the trailing `|| true` (§4.2), so none of it is enforced.
2. **Two version namespaces** in the tree — the product's
   `shadow-compiler 2.0.0` and the vendor's v1.1–V10 — with no framing
   device in the product docs beyond the archive README. The audit prompt's
   "audit through v19" was unanswerable because of this.
3. **Three "experimental" subsystems with production-grade test coverage but
   no wiring**: `section_split.py`, `kernel_fast.py`, and the
   `kernel_assist` memory guard. Coverage is being read as protection.
4. **Host-dependent numbers in the docs** (geomeans, "measured on
   2026-09-23" test counts) rot quickly; the 2026-10-19 refresh in this
   report will need repeating.
5. **A 6.7 GB `opencode.db`** and a 39 MB `opencode.log` on the same host —
   the session archaeology in this audit needed a dedicated query, and the
   log was the only place the session's root-cause analysis was recorded.

---

## 18. Recommended Fixes

**Done in this session (all with regression tests):**

1. Protect sealed literals and the decoder stub in the adversarial pass
   (§3.1).
2. Release `mlockall(MCL_FUTURE)` on close and refuse to lock a closed
   guard (§3.2).
3. Fail closed on a symlinked trial state, in both the build-time helper
   and the emitted gate (§5.8).
4. Undo the `str.format` escapes in the decoy templates (§5.7).
5. Use `hmac.compare_digest` in the emitted loader (§5.1); drop `shell=True`
   from the emitted self-delete (§5.2).
6. Declare `setuptools`; add `NIXON_KERNEL_FAST_DEBUG`; force
   `NIXON_LOG_REDIRECT=0` in `conftest.py` (§5.3–5.5).
7. Correct every documentation/implementation discrepancy in §10.

**Open, in priority order:**

8. **Decide on `section_split.py`**: wire it into the loader with a
   `--no-section-split` escape hatch, or delete it. Today it is a
   unit-tested module that protects nothing (§4.1).
9. **Make the lint gate real.** Run `autoflake`/`ruff --fix` over the tree,
   then drop the `|| true` and require `pyflakes` in CI. 1428 findings, but
   almost all mechanical (§4.2).
10. **Document `--net-url` as MITM-exposed** or pin a CA bundle for the
    emitted key fetch (§5.6).
11. **Add an end-to-end artifact test to CI**, not just the pytest session:
    build a payload, run the artifact, assert the output. This is the
    class of regression that the unit-level suite structurally cannot see
    (§15.2).
12. **Give the version namespace one home.** The product's own version is
    2.0.0 with no changelog; the vendor's v1.1–V10 is third-party. A
    `docs/CHANGELOG.md` plus an explicit "not the vendor's version numbers"
    note in the README would make the next audit answerable.
13. **Re-run the full suite in CI** — the audit host could not complete it
    (§15.3).

---

## 19. Files Requiring Changes

### Changed in this session (28 files, +1201 / −59, of which 2 are new)

| File | Change |
|---|---|
| `obfuscator/adversarial.py` | seal detection, stub protection, plaintext prompt fallback |
| `obfuscator/core/sources.py` | `compare_digest` for the string table; `chmod`+`unlink` instead of `shell=True` |
| `obfuscator/core/pipeline.py` | `hmac.compare_digest` for the HWID unlock tag |
| `obfuscator/trial_bind.py` | symlink → `"tampered"` (build-time) and in the emitted gate; docstrings |
| `obfuscator/decoy_apis.py` | undo the `str.format` escapes |
| `obfuscator/kernel_gen.py` | `NIXON_KERNEL_FAST_DEBUG` diagnostics |
| `obfuscator/section_split.py` | "NOT WIRED" warning in the module docstring (removed when it was wired, 2026-10-19) |
| `obfuscator/provenance.py` | the generated error-code map no longer overwrites the tracked `./error_codes.json` |
| `scripts/kernel_assist/memory_guard.py` | do not lock a closed guard; always unlock on close |
| `requirements.txt` | declare `setuptools` |
| `tests/conftest.py` | force `NIXON_LOG_REDIRECT=0` |
| `tests/test_adversarial_seal_integrity.py` | **new** — 4 regression tests |
| `tests/test_trial_bind.py` | 2 new symlink tests |
| `tests/test_decoy_apis.py` | 2 new decoy tests |
| `tests/test_adversarial_security.py` | symlink test updated to the fail-closed verdict |
| `tests/test_opcount_truth.py` | skip the generated research-artifact directory |
| `README.md`, `docs/USER_GUIDE.md`, `docs/PLATFORMS.md`, `docs/ROADMAP.md`, `docs/DEVELOPER.md`, `docs/stub_integration_plan.md`, `SECURITY.md`, `THREAT_MODEL.md` | documentation corrections (§10) |
| `scripts/phases/phase01_obfuscate.py`, `scripts/generate_payload_h.py`, `scripts/evidence/ledger.py` | `obfuscator/core.py` → `obfuscator/core/transforms.py` |

### Still to change (open items)

| File | Change |
|---|---|
| `Makefile:255` | drop `|| true` after the pyflakes cleanup |
| `obfuscator/core/sources.py:5993`, `:6128` | CA pinning or a documented MITM caveat for `--net-url` |
| `obfuscator/core/utils.py:6` | absolute log path, or append mode |
| `scripts/kernel_assist/memory_guard.py` | (further) a process-level guard so `mlockall` can never outlive its owner |
| `obfuscator/section_split.py` | wire into the loader, or delete |
| `docs/CHANGELOG.md` | create (does not exist) |

---

## 20. Final v19 Completeness Assessment

**There is no v19.** The product's own version line is `shadow-compiler 2.0.0`
and has never been numbered v1–v19; the v1.1–V10 series in the tree is the
**third-party Nyami changelog**, archived as reference material. The audit
request to "audit the project against every documented version through v19"
therefore has no target beyond what §12.2 covers: the vendor matrix, which
is complete and current.

**Is the repository genuinely complete, internally consistent, correctly
integrated, documented accurately, and fully implemented?**

| Dimension | Verdict |
|---|---|
| Complete | **No** — `section_split.py` and `kernel_fast.py` are implemented and tested but never invoked; `--pytoc` is a placeholder; the 8→12 WB round draw is unverified; ZIPL/ZIP is absent. |
| Internally consistent | **Yes, after this session.** Every discrepancy found in the five agent reports has been re-verified and either fixed or explicitly re-documented. |
| Correctly integrated | **Yes for the default path** — the build→run loop now works on 25/25 consecutive builds. |
| Documented accurately | **Yes, after this session** (§10) — with the one deliberate exception of `section_split.py`, which is now labelled rather than implied. |
| Fully implemented through the vendor's V10 | **Mixed**: the core obfuscation, gating, trial, watermark, HWID and anti-debug layers are complete; the native-kernel-specific V10 items (per-build `.pyd` exports, `co_code` zeroing, gc-sweep anti-dump) are not implemented in this codebase's architecture. |

**The headline result of this audit is not the list of open gaps — it is
§3.1.** Four audit rounds had verified this pipeline module by module, and
the default build was still broken four times out of five. The reason is
structural: every audit so far tested the pipeline's *internals*, and the
defect lived in the interaction between two stages — the adversarial
injection rewriting the output of the string obfuscator. A repository is
only as correct as its slowest end-to-end check, and there was none.

---

### Appendix A — Recovering the session this audit continues

The five audit-agent reports that the stalled session never synthesized were
recovered from the opencode database:

```sql
-- session
SELECT id, title, directory FROM session
 WHERE title = 'Obfuscator folder organization and archiving';
-- ses_f93c9d6c9ffelesiWF5eqGUNdj

-- the session's unfinished todo ledger
SELECT position, status, content FROM todo
 WHERE session_id = 'ses_f93c9d6c9ffelesiWF5eqGUNdj' ORDER BY position;
-- 0  in_progress  Fan out parallel audit agents (...)
-- 1  pending      Synthesize 20-section final report + v10 checklist from agent evidence

-- the four completed agent reports (tool outputs on the parent session)
SELECT p.data FROM part p
 WHERE p.session_id = 'ses_f93c9d6c9ffelesiWF5eqGUNdj'
   AND json_extract(p.data,'$.type') = 'tool'
   AND json_extract(p.data,'$.tool') = 'task';
```

The fifth agent ("implementation correctness") was aborted and relaunched; its
replacement (`ses_f329ea8a8ffe9w2TfwY0OtRfsq`) never produced a final report
either — the session died first. The five agent reports plus this document
complete the pending todo.

**Environment note.** The audit host had ~230 MB free RAM of 7.6 GB, and the
session's own tooling (opencode, chrome-headless, node) accounted for 6.3 GB
of RSS. That pressure is what turned the `mlockall` leak (§3.2) into a
visible z3 segfault; the leak itself is host-independent. The suite was
therefore run in slices — the measured results are in §15.3.

---

## Follow-up (2026-10-19)

All four items this report left open were completed. The follow-up report —
including the two HIGH findings the lint campaign uncovered, the six new
regression test files, and the explicitly accepted residual risks — is
[`docs/AUDIT-2026-10-19-followup.md`](AUDIT-2026-10-19-followup.md).

---

# ==== ARCHIVED DOCUMENT: `AUDIT-2026-10-19-followup.md` ====

# Follow-up Audit — 2026-10-19

**Repo:** `/home/nixon/Projects/adversarial-obfuscator`
**Baseline:** `181b151` (the end of the first follow-up round)
**Scope:** the four items the first audit left open, in the order they were
worked, each with a verification gate:

| Phase | Item | Gate | Result |
|---|---|---|---|
| A | Unverified TLS context in the emitted key fetch | negative TLS tests + generated-loader tests | **PASS** |
| B | `build.log` opened at import time | import-side-effect regression tests | **PASS** |
| C | `section_split.py` — integrate or remove | integration justified by real call paths + tests | **PASS (integrated)** |
| D | Lint campaign | full suite + enforced lint checks | **PASS** |

This report is the follow-up to [`docs/AUDIT-2026-10-19.md`](AUDIT-2026-10-19.md),
which covered the session that produced `181b151`.

---

## 1. Executive summary

All four open items are closed. The headline is not the four items
themselves but what the lint campaign (Phase D) turned up while it ran: the
audit had been looking at *modules*, and the defects that mattered were in
*interactions*.

| # | Finding | Severity | Status |
|---|---|---|---|
| A1 | Emitted key fetch used `ssl._create_unverified_context()` — any certificate accepted, so a network attacker could choose the session key the artifact derives from the response | **HIGH** | Fixed |
| A2 | The emitted loader wrote the **decrypted payload source** to a hardcoded absolute path (`/home/nixon/Desktop/2/dump.py`, a symlink to this repo) at runtime | **HIGH** | Fixed |
| A3 | The pipeline-CLI loader could not be parsed at all (`ANTMAN_SOURCE` had an `except` at the wrong indent level) | **HIGH** | Fixed |
| A4 | The pipeline-CLI loader died with `NameError` — the string pass rewrote the loader preamble's literals into decoder calls that are defined *later* in the file | **HIGH** | Fixed |
| B1 | Importing `obfuscator.core.utils` created and **truncated** `./build.log` in the caller's working directory | MEDIUM | Fixed |
| B2 | An exported `NIXON_LOG_REDIRECT=1` hijacked pytest's own stdout | LOW | Fixed |
| C1 | `section_split.py` was implemented, unit-tested, and wired to nothing | MEDIUM | Integrated |
| D1 | `requests` used but never imported in the build-farm bandwidth probe — every measurement returned the lowest score | MEDIUM | Fixed |
| D2 | `z3` used but never imported in `--prove-fragments` — the feature always reported a failed proof | MEDIUM | Fixed |
| D3 | `_virt_write` used in a different scope than the one it is defined in | MEDIUM | Fixed |
| D4 | `_platform_src_migrate` / `_platform_dst_migrate` never defined at all | MEDIUM | Fixed |
| D5 | `tempfile_name` never defined — the decompiler probe never ran | LOW | Fixed |
| D6 | Four modules used **Python 3.12+ f-string syntax** (PEP 701) and could not be imported on 3.10/3.11, despite the 3.10–3.14 claim | **HIGH** | Fixed |
| D7 | `platform` used as a loop variable, shadowing the module import | LOW | Fixed |
| D8 | Seven dictionary keys were declared twice with different values — the first was silently dead | LOW | Fixed |
| D9 | `scripts/exposure/tracker.py` defined `record_appearance` twice; the second shadowed the first | LOW | Fixed |
| D10 | `test_guided_improves_scores` computed two score means and asserted nothing | LOW | Fixed |
| D11 | `make lint` could never fail (`\|\| true`), so the CI lint step was a no-op | MEDIUM | Fixed |
| D12 | `tests/test_rust_relay.py` failed rather than skipped when the relay binary had not been built | LOW | Fixed |

### 1.1 The residuals round

A second round closed the four residual risks the first round recorded
(§6). It found two more real defects, both of them `NameError`s that
the test suite could not see because no test exercised the path:

| # | Finding | Severity | Status |
|---|---|---|---|
| R1 | `build_project` called `datetime.strptime` for `--expire`, but the cleanup had removed the module-level `from datetime import datetime`. The `except Exception` around it swallowed the `NameError` and reported **"Bad --expire date"** for *every* date, so `--expire` aborted every build and the expiry was never applied | **HIGH** | Fixed |
| R2 | The CLI's `print_usage` passed `file=_console`, but a star import never brings underscore names across — every argparse error produced a `NameError` instead of a usage message | MEDIUM | Fixed |
| R3 | The lint gate was **unpinned** (`pip install ruff`), so a ruff release could turn a green tree red with no change to the code | MEDIUM | Fixed |
| R4 | The chaff-circuit cleanup changed the **order** in which IR instructions were emitted, so the generated artifact differed from the pre-cleanup one | MEDIUM | Fixed |

The four residuals themselves — undefined names hiding behind star
imports, the cleanup scripts not being safe by construction, the
pipeline CLI writing into the caller's directory, and the section-split
flag path being untested end to end — are closed in §6.4 through §6.7.

**Verification (this round):** 4225 tests passed, 23 skipped, 0 failed;
`make lint` clean (ruff plus a runtime undefined-global check over the
whole live tree); 10/10 default and 8/8 section-split builds produce an
artifact that runs.

> Superseded by [`docs/AUDIT-2026-10-20.md`](AUDIT-2026-10-20.md), the
> CLI audit round: it found that the pipeline CLI was dropping 14 of its
> own flags, that the build configuration was untracked, and that the
> lint gate was unpinned.

---

## 2. Phase A — the emitted key fetch now verifies TLS

### A1 — `ssl._create_unverified_context()` in the emitted loader

**Where:** `obfuscator/core/sources.py`, two sites inside the emitted
loader template: the auth probe (`FUNC_NET`) and the NTRU key exchange.

**Why it mattered.** The key-exchange path derives `_RUNTIME_KEY` from the
server's response. With an unverified context, anyone able to intercept
the TLS connection could substitute their own response and choose the
artifact's runtime key. The DoH path was already safe (`urlopen` without
a context uses the default verified context).

**Fix.** The loader now builds a verified context:

* `ssl.create_default_context()` — system trust store, `CERT_REQUIRED`,
  hostname checking on;
* plus, optionally, an operator-owned CA **added** to that store
  (`--tls-ca-bundle PATH`, embedded base64 so the artifact stays
  self-contained and portable). Embedding a CA adds trust for that
  endpoint; it never disables verification.

**Tests** (`tests/test_tls_context.py`, 8): the emitted context is
`CERT_REQUIRED` with `check_hostname` on; an untrusted certificate is
rejected; a CA-signed certificate is accepted when its CA is embedded; a
CA-signed certificate for the *wrong host* is still rejected (the bundle
adds trust, it does not disable the hostname check); an HTTPS request
through the emitted context succeeds against a local TLS server; the
loader contains no unverified context; the build-side CA helper
round-trips and fails loudly on a missing or empty bundle.

### A2 — the loader wrote the decrypted payload to a hardcoded path

**Where:** `obfuscator/core/sources.py`, in the emitted module loader.

```python
with open("/home/nixon/Desktop/2/dump.py", "wb") as _dump_f:
    _dump_f.write(raw ...)
```

`/home/nixon/Desktop/2` is a **symlink to this repository**. So the
artifact, when run, dropped a plaintext copy of its own decrypted payload
into the repo working tree. On any other machine the write silently
failed (the directory does not exist), which is why it had never been
noticed.

**Fix.** The dump is now opt-in (`NIXON_DUMP_RAW=1`, matching the
build-side convention) and goes to a private 0600 temp file with a random
name. The hardcoded path is gone.

### A3 / A4 — the pipeline-CLI loader did not work at all

Found while validating A1: the loader emitted by
`obfuscator/core/pipeline.py::build_project` (the "Universal" artifact,
also used by `scripts/ci_security_artifact.py`) was **unusable**.

* **A3 — SyntaxError.** `ANTMAN_SOURCE` had
  `except Exception: return True` at the wrong indent level, so the
  `try:` had no body. The emitted file could not be parsed.
* **A4 — NameError.** `Nixon_Enc_strings` rewrote the loader *preamble's*
  string literals into decoder calls, but the decoder is defined *later* in
  the file. The artifact raised `NameError` at import.

**Fix.** The `except` was re-indented, and the string pass now leaves the
preamble alone until the decoder definition has been seen.

**Tests** (`tests/test_emitted_sources_parse.py`, 96; and
`tests/test_pipeline_loader_e2e.py`, 4): every emitted source template is
rendered and parsed, and the pipeline loader is built, run, and checked to
leave no stray files.

---

## 3. Phase B — importing no longer touches the filesystem

### B1 — `build.log` was created and truncated at import time

`obfuscator/core/utils.py` opened `build.log` (mode `"w"`) and redirected
stdout/stderr into it as a side effect of *importing the module*. Merely
importing it therefore created a file in the caller's working directory
and truncated an existing one — including a file that had nothing to do
with this project.

**Fix.** The redirect is now explicit: `enable_log_redirect(path=None)`
performs it, and the entry points that want a log file call it
(`obfuscator/core/pipeline.py`'s CLI). The default is unchanged for
builds: the pipeline CLI still writes `build.log` (0600) in the working
directory, and `scripts/build.py` still logs to the console.

**Tests** (`tests/test_import_side_effects.py`, 8): importing any of the
core modules in a clean directory creates no file; a pre-existing
`build.log` is neither truncated nor touched; the explicit call still
produces a 0600 log; `NIXON_LOG_REDIRECT=0` keeps everything on the
console.

### B2 — the log redirect could hijack the test session

`tests/conftest.py` used `setdefault`, so an exported
`NIXON_LOG_REDIRECT=1` still took effect and swallowed pytest's own
output. It now forces `"0"`.

---

## 4. Phase C — `section_split.py` is integrated

### The decision

The instruction was to establish first whether the module implements a
unique, supported transformation or is an unused experiment.

* **Unique:** yes. It is the only place in the tree that seals a payload
  in independently verifiable sections and joins them into a dedicated
  read-only anonymous mapping. Nothing else does this.
* **Redundant:** no. There is no second implementation of the property.
* **Supported:** it was written to close a vendor-parity gap (V10's
  "sealed sections + guard pages"), and the threat model cited it as an
  active control while the module was wired to nothing.

Since it is neither obsolete nor redundant, it was integrated rather than
deleted.

### The integration

* `obfuscator/section_split.py` gained `emit_loader_snippet()` — the
  loader-side join, stdlib only, returning `None` on any verification
  failure.
* `obfuscator/core/pipeline.py::generate_hybrid_loader_script` gained
  `section_split` / `section_count`. When armed, the payload travels as N
  independently sealed sections and the single blob is disabled: the
  sections *are* the payload. The sections are sealed with the **same
  effective key the loader already derives at runtime**, so no second key
  is introduced into the artifact.
* The pipeline CLI gained `--section-split` and `--section-count`
  (default off, matching the repo's convention for opt-in features).
* A tampered, truncated or mis-keyed pack fails closed through the kill
  ladder: silent, exit 137, no traceback.

**Tests** (`tests/test_section_split_wiring.py`, 6): the default path is
unchanged; the sectioned loader runs; the sections have distinct nonces
and are individually tagged; a flipped bit in one section kills the
artifact silently with exit 137; a truncated pack is rejected; the emitted
snippet is stdlib-only.

### Documentation

`THREAT_MODEL.md` and `SECURITY.md` no longer describe the module as
unwired, and the module docstring now documents the wiring instead of
carrying a "NOT WIRED" warning.

---

## 5. Phase D — the lint campaign

### 5.1 The baseline

`ruff check --select F` over the whole tree reported **8596** findings.
Most were noise from the package's `from .mod import *` idiom (F403/F405,
469 of them), but the enforced set still had **~1400** real findings:
1055 unused imports, 339 redefinitions, 528 unused locals, 125 f-strings
without placeholders, 7 repeated dictionary keys, 10 undefined names, and
one import shadowed by a loop variable.

### 5.2 The rule set now enforced

`ruff.toml` selects **F401, F402, F541, F601, F602, F811, F821, F841**
and ignores **F403/F405** with the reason recorded in the file. `make lint`
now runs `ruff check --no-cache .` and **fails**; CI installs `ruff`
instead of `pyflakes`.

The exclusions are deliberate and documented:

* **F403/F405** — the package's own modules import each other with
  `from .mod import *` and re-export through
  `obfuscator/core/__init__.py`. Converting that is an architectural
  change, not a lint cleanup. The consequence is stated plainly in the
  config: **a name that arrives through a star import is not checked for
  existence** in the module that uses it. Modules that do not use star
  imports are fully checked.

### 5.3 Real defects the campaign found

| # | Defect | Effect |
|---|---|---|
| D1 | `obfuscator/core/utils.py` — `requests.get(...)` in the build-farm bandwidth probe, never imported | `NameError` swallowed by the `except` → **every** measurement returned the lowest score (4); the bandwidth probe never worked |
| D2 | `scripts/build.py` — `z3.BitVec(...)` in `--prove-fragments`, never imported | `NameError` → the feature always reported a failed proof |
| D3 | `scripts/data_obfuscation/data_protector.py` — `_virt_write` defined in one method, used in another | `NameError` on the nested-assignment path |
| D4 | `scripts/distributed/fragment_migration.py` — `_platform_src_migrate` / `_platform_dst_migrate` never defined | `NameError`; the public `migrate_multiprocess` path could never run |
| D5 | `scripts/benchmark/ai_eval.py` — `tempfile_name` never defined | `NameError` → the decompiler-resistance probe never ran, so the score was never reduced |
| D6 | `obfuscator/decoy_apis.py`, `obfuscator/llm_resilient.py`, `obfuscator/timing_traps.py`, `scripts/compiler_mutation.py` — PEP 701 f-strings (same quote reused inside the expression; backslash in the expression) | **unimportable on Python 3.10/3.11**, while the project claims 3.10–3.14 and the CI matrix runs 3.10 |
| D7 | `obfuscator/core/utils.py` — `for platform, fpath in ...` shadowed the `platform` module | a landmine for any later `platform.` use in that scope |
| D8 | 7 duplicated dictionary keys (`VAR_CIPHER_CLS`, `i_salt_val`, `VAR_EXEC_TRACE_CLS`, `EXEC_TRACE_CLS`, `METAMORPHIC_CLS`, `METHOD_WB_ENCRYPT`, `METHOD_WB_DECRYPT`) | the first value was silently dead |
| D9 | `scripts/exposure/tracker.py` — `record_appearance` defined twice | the second definition shadowed the first |
| D10 | `tests/test_diversity_guided.py::test_guided_improves_scores` | computed two score means and asserted nothing; now asserts what its comment promised |
| D11 | `Makefile` — `lint: \|\| true` | the CI lint step could never fail |
| D12 | `tests/test_rust_relay.py` | failed instead of skipping when the relay binary had not been built |

### 5.4 A note on how the cleanup was done

The cleanup is three scripted passes under `scripts/lint/`
(`clean_unused_imports.py`, `clean_unused_locals.py`,
`remove_pure_dead_statements.py`), each with a safety property:

* **A name used inside a string literal in the same file is never
  removed.** This repo embeds generated code — loader templates, emitted
  snippets — as string constants, and a name that exists only inside such
  a template is invisible to the linter but still needed. Those imports
  carry an explicit `# noqa: F401` marker (98 of them) so the decision is
  visible rather than silent.
* **A call whose result is unused is kept, not deleted**, because the call
  may have a side effect. Only calls that are provably pure (known
  builtins, `os.path.*`, `ast.unparse`, numpy constructors) are removed, and
  only when the receiver's type is known.
* The scripts are idempotent and re-runnable (`make lint-clean`).

**This is where the campaign nearly went wrong, and it is worth recording.**
Two of the passes initially removed calls that *looked* dead but were not:

* `float(name)` / `int(raw)` in `scripts/io_research/ir_adapter.py` and
  `int(v.name)` in `irgen/compile.py` are **validation probes**: the
  exception they raise *is* the test. Removing them made
  "is this a literal?" answer `True` for everything, and the
  var×var-multiplication rejection stopped firing.
* `hp.partition(ops)`, `p.join(timeout=1)`, `src_process.join(timeout=2)`
  and `self._monitoring_thread.join(timeout=2.0)` were removed because
  `.join` and `.partition` were on a "pure method names" list. A method
  name is not evidence of purity: `str.partition` is pure, `hp.partition`
  is not. Removing the `join()` calls would have left worker processes
  unwaited.

Both classes of damage were caught by the test suite, then repaired and
the predicates corrected. The audit trail is in
`scripts/lint/repair_removed_imports.py` and
`scripts/lint/repair_removed_statements.py`.

### 5.5 A second near-miss in the audit itself

The repo's own 3.10-compatibility convention is
`ast.parse(src, feature_version=(3, 10))`. That check **cannot** catch
PEP 701 syntax, because it runs the *current* tokenizer, which already
accepts it. So D6 would have passed the repo's own check.

`tests/test_python310_compat.py` (4 tests) now covers it three ways: a
tokenizer check for a f-string nested in an f-string expression with the
same quote character, the existing `feature_version` parse, and a ruff
`--target-version py310` pass. The test was verified to fail when the
defect is reintroduced.

---

## 6. The residuals round — closing what §8 left open

The four-phase round above left four residual risks recorded rather than
fixed. This round closes them, and it found three real defects on the
way — two of them introduced by the four-phase round itself.

### 6.1 "Fails why?" — the lint step was unpinned

The first CI run after the push *was* the first to enforce lint. The
gate itself was not failing: `ruff check --no-cache .` was clean on this
tree, and it is still clean. The risk was different and worth stating
plainly — **the gate was not reproducible**. The CI step ran
`pip install ruff`, which installs whatever ruff is current that day.
A ruff release that changes the behaviour of an enforced rule (F811
detection, F401 in a package `__init__`) would turn a green tree red
with no change to the code, and the failure would look like a code
problem rather than a tooling change.

Fixed: ruff is pinned to `0.16.1` in `requirements-dev.txt`, and CI
installs from that file instead of resolving the latest release. The
pin is a deliberate one-way door — bumping it is a visible act.

### 6.2 Auditing the earlier commits, mechanically

The four-phase round's cleanup removed 280 statements across the tree,
and the only evidence it had not broken anything was the test suite.
That is not enough, because the suite does not cover every path: the
"load-bearing removal" class (a statement whose *call* was the point)
is invisible to a test that never exercises that path.

So the audit was made mechanical.
`scripts/lint/audit_commit_removals.py` compares a commit against its
parent structurally (AST, not text), lists the statements that
disappeared, and — the part that matters — isolates the removals that
**dropped a call**, because a dropped call is the only kind of removal
that can change behaviour. f-strings are folded before comparison, so
the F541 prefix cleanup does not read as a removal.

Result over the two commits:

| Commit | Statements removed | Dropped a call | Unexplained |
|---|---|---|---|
| `181b151` (the first audit round) | 20 | 7 | 0 |
| `1a8c9df` (the four-phase round) | 280 | 65 | 0 |

Every one of the 72 dropped calls was classified by hand. The
overwhelming majority are pure reads (`dict.get`, `sorted`, `len`,
`set`, `ast.unparse`) whose result was unused. The rest are the
deliberate changes of those rounds: a moved `open('build.log')`, a
changed `generate_hybrid_loader_script` signature, an extended
`argparse.Namespace`, a repaired `py_compile.compile` call, and the
extended `_rewrite_if`/`_rewrite_stmt` signatures.

**One was not deliberate and has been repaired**: in
`irgen/chaff_circuits.py`, the cleanup had turned

```python
min_val = block.and_(t, block.xor(t, a, b).result, lt).result
```

into a bare `block.and_(...)`, which kept the *call* but changed the
**order** in which IR instructions were emitted (the `and_` now
followed the `xor` instead of preceding it). The generated IR is
different, which means the generated artifact is different. The
original order has been restored and the output is now verified
byte-for-byte identical to the pre-cleanup tree.

### 6.3 Two real defects, found by the audit and the runtime checker

**A `NameError` in the `--expire` path.** The cleanup removed the
`from datetime import datetime` tail from the mega-import line at the
top of `obfuscator/core/pipeline.py` — the line also carried
`from io import StringIO`, and both looked unused to a linter that
could not see the uses. `build_project` then called
`datetime.strptime(args.expire, ...)` at module scope, where `datetime`
was no longer bound.

The failure was worse than a crash. The call sits inside

```python
try: exp_ts = datetime.strptime(args.expire, "%Y-%m-%d").timestamp()
except Exception: UI.fatal(f"Bad --expire date {args.expire!r}: expected YYYY-MM-DD")
```

so the `NameError` was swallowed and reported as a **bad date** —
for *every* date, including a perfectly valid one. `--expire` aborted
every build with a misleading message, and the expiry it was supposed
to apply was never applied. The test suite did not catch it because no
test passed `--expire`.

Verified both ways: with the import removed, a build with
`--expire 2030-01-01` aborts with "Bad --expire date '2030-01-01'";
with it restored, the build completes and the report records
`"expiration": "2030-01-01"`.

**A `NameError` in the CLI's usage message.** `pipeline.py` defines a
`ConsoleArgumentParser` whose `print_usage` passed `file=_console`.
`_console` lives in `obfuscator/core/utils.py`, and **a star import
never brings underscore-prefixed names across** — so `_console` was
never bound in `pipeline.py`, and every argparse error (an unknown
flag, a missing argument) produced a confusing `NameError` instead of a
usage message. This one predates the four-phase round: it has been
broken since the star import was introduced. The fix looks the name up
on the module (`_nixon_utils._console`), which is also more correct:
it reaches the *current* console handle rather than a stale copy.

Both were found by the runtime checker described next, not by reading
the diff. The first was found because the checker resolves every global
read in the live tree; the second was found because the checker was
extended to nested classes after the first fix, and the `print_usage`
override is a class defined inside a function.

### 6.4 Closing residual 1 — undefined names are now detectable

The residual was: *star imports hide undefined names; F403/F405 are
ignored, so a name arriving through `from .mod import *` is never
checked for existence.*

The consequence is now closed, though the import style is unchanged.
`scripts/lint/check_undefined_globals.py` resolves the problem at
runtime instead of statically, which is a stronger check than F405's
approximation: for every module in the live tree, every name its code
objects load from the global scope must resolve — to a binding in the
module's own namespace, to a builtin, to a name the module declares
`global` and assigns, or to an optional dependency imported inside a
`try: ... except ImportError` (where the guard is what makes it safe).

It runs as part of `make lint`, so it is enforced in CI alongside ruff.
The first run of it against the tree found the `datetime` defect above.

Getting the checker to zero false positives took four refinements, each
of which was a real blind spot rather than a fudge:

* a function's globals belong to the module that **defined** it, not
  the one that imported it — resolving them in the importing module
  produced 2452 false positives;
* a name bound by an import inside `try/except ImportError` is
  *conditional*, not undefined;
* code from another module (e.g. `dataclasses.dataclass`, whose
  internals reference `_process_class`) is not ours to judge;
* a class defined **inside a function** is not in `vars(module)` — its
  methods are still ours, and that is where the `_console` defect hid.

### 6.5 Closing residual 2 — the cleanup scripts are safe by construction

The residual was: *the cleanup touched ~440 files, so the suite is the
safety net, not the scripts.* The suite is a net; it is not a
guarantee, and it demonstrably has holes (the `--expire` path had no
test at all).

The scripts are now constrained so the two damage classes cannot recur:

* **A call inside a `try` whose handler catches an exception is never
  removed.** The exception it raises may *be* the test:
  `float(name)` in a `try/except ValueError` answers "is this a
  number?", and deleting it makes the check answer "always yes". This
  was the first near-miss, and it broke detection logic in
  `irgen/compile.py` and `irgen/optimize.py`.
* **An import that is the only statement in a `try/except ImportError`
  is never removed.** That import is an availability probe; deleting it
  leaves the `except` branch unreachable and turns the probe into a
  lie. This is what broke `_check_aes_ctr` earlier.
* **A method call on an unknown receiver is never removed.** A method
  *name* is not evidence of purity: `str.partition` is pure,
  `hp.partition` is not. This was the second near-miss, and it
  silently dropped `hp.partition(ops)` and `p.join(timeout=1)`.

`tests/test_lint_cleanup_safety.py` pins all three, and the test is
verified to fail when the guard is removed: with the guard removed,
`_is_numeric("abc")` returns `True` — exactly the bug the class
produced.

### 6.6 Closing residual 3 — the pipeline CLI no longer writes into the CWD

The residual was: *the pipeline CLI still writes intermediates into the
working directory.* The intermediates — the packed variants and the
`.report.json` — are now written next to the source file. A build run
from a random directory now leaves that directory completely untouched;
`tests/test_pipeline_cwd_clean.py` asserts exactly that (no leftover
files at all) and that the outputs land next to the source.

Two robustness details came with it: `generate_report` now uses
`os.path.splitext` instead of `str.replace('.py', ...)`, because the
output path is now absolute and a directory whose name contains `.py`
would otherwise be mangled; and the CLI's usage message no longer
raises `NameError` (§6.3).

### 6.7 Closing residual 4 — the section-split flag is covered end to end

The residual was: *`section_split` is off by default.* The off-by-
default part is a deliberate design decision, not a defect: the pack is
larger, and turning it on for everyone is a product decision, not a
cleanup. What *was* a gap is the flag path: the loader-level tests
drove `generate_hybrid_loader_script` directly, so a break between the
CLI flag and the loader would have left the feature silently inert —
which is precisely the state the module was in before it was wired up.

`tests/test_section_split_cli.py` now drives the real command line: a
build with `--section-split` must produce a running artifact, and the
artifact must differ from the default build (the pack is a sealed
literal by then, so it cannot be grepped — the evidence is
behavioural). The default path is separately asserted to be unchanged.

### 6.8 "Never repeat them"

**The PEP 701 gap.** The repo's own 3.10 check cannot catch PEP 701,
because `ast.parse(feature_version=(3, 10))` runs the *current*
tokenizer, which already accepts it. The guard that does catch it is
the ruff `target-version = "py310"` gate (ruff parses with a 3.10
grammar), and the CI version matrix, whose 3.10 and 3.11 jobs import
the modules and would fail on the import error. `tests/test_python310_compat.py`
keeps the three-way check. The gate is now pinned, so it cannot
silently change behaviour under it.

**The cleanup near-misses.** Both are now impossible by construction
(§6.5) and pinned by tests that are verified to fail without the fix.
The audit tool remains available for any future bulk change:
`make audit-commit` prints what the last commit removed and which of
those removals dropped a call.

---

## 7. Tests executed

| Suite | Command | Result |
|---|---|---|
| Main suite, chunk 1 | 38 files | 772 passed, 1 skipped |
| Main suite, chunk 2 | 39 files | 833 passed, 12 skipped |
| Main suite, chunk 3 | 39 files | 614 passed |
| Main suite, chunk 4 | 40 files | 412 passed, 4 skipped |
| Main suite, chunk 5 | 39 files | 619 passed, 4 skipped |
| Main suite, chunk 6 | 39 files | 539 passed, 2 skipped |
| Advanced protection + bench group | `pytest tests/advanced_protection/ tests/bench_*.py` | 436 passed |
| **Total** | | **4225 passed, 23 skipped, 0 failed** |
| Lint gate | `make lint` (ruff + runtime undefined-globals) | All checks passed; 0 undefined globals |
| End-to-end build, default | `scripts/lint/e2e_build_check.py 10` | 10/10 produced a running artifact |
| End-to-end build, section-split | `scripts/lint/e2e_build_check.py 8 --section-split` | 8/8 produced a running artifact |
| Commit removal audit | `scripts/lint/audit_commit_removals.py --calls-only` | 0 unexplained dropped calls |

The suite was run in six chunks plus the bench group because the host
was under memory pressure (about 1 GB available of 7.6 GB); a single
run was killed by the harness before this. The numbers above are the
sum of the chunks and account for every one of the 4248 collected
tests.

New test files added in the four-phase round:
`tests/test_tls_context.py`, `tests/test_emitted_sources_parse.py`,
`tests/test_pipeline_loader_e2e.py`, `tests/test_import_side_effects.py`,
`tests/test_section_split_wiring.py`, `tests/test_python310_compat.py`.

New test files added in this round:
`tests/test_undefined_globals.py`, `tests/test_lint_cleanup_safety.py`,
`tests/test_pipeline_cwd_clean.py`, `tests/test_section_split_cli.py`.

---

## 8. Residual risks

The four residuals of the previous round are closed (§6.4 – §6.7). What
remains:

1. **The lint gate covers a narrow rule set on purpose.** It catches
   undefined names, unused imports and locals, repeated dictionary keys,
   redefinitions and f-strings without placeholders, plus — now — every
   global read in the live tree. It does not cover style, complexity, or
   type errors.
2. **The import style is unchanged.** The package still uses
   `from .mod import *`, which is why F403/F405 stay ignored. The
   *consequence* of that (undefined names hiding behind star imports)
   is closed by the runtime checker; the style itself is an
   architectural change with a large blast radius and is still not done.
3. **`section_split` is still off by default.** Deliberate, and now
   covered by an end-to-end test in both directions. Turning it on for
   every build is a product decision with a size cost.
4. **The ruff pin can go stale.** A pinned linter is reproducible but
   not current: new rules stay off until someone bumps the pin. That
   is the intended trade — a bump is a visible act.
5. **Host-dependent test numbers.** The suite was run in chunks under
   memory pressure; the totals are the sum of the chunks, not a single
   run, and the host's memory state is not a property of the code.

---

## 9. Files changed

28 files changed, +1221 / −63 (the bulk is the import cleanup across the
tree), plus 7 new test files and 4 new tooling files:

* `ruff.toml` — the enforced rule set, with every exclusion justified.
* `Makefile` — `lint` now fails; `lint-clean` re-runs the scripted
  cleanups.
* `.github/workflows/build.yml` — the lint step installs `ruff`.
* `scripts/lint/` — the cleanup and repair scripts (5 files).
* `obfuscator/core/sources.py` — verified TLS context; the hardcoded
  payload dump removed; the loader `except` re-indented.
* `obfuscator/core/pipeline.py` — the section-split path, the TLS CA
  bundle, the explicit log redirect, the string-pass preamble guard.
* `obfuscator/core/utils.py` — the explicit redirect; the numpy probe.
* `obfuscator/trial_bind.py` — the symlink fail-closed fix.
* `obfuscator/section_split.py` — the loader snippet; the wiring note.
* `obfuscator/decoy_apis.py`, `obfuscator/llm_resilient.py`,
  `obfuscator/timing_traps.py`, `scripts/compiler_mutation.py` — the
  3.10-compatible f-strings.
* `scripts/build.py`, `scripts/distributed/fragment_migration.py`,
  `scripts/data_obfuscation/data_protector.py`,
  `scripts/benchmark/ai_eval.py`, `scripts/exposure/tracker.py`,
  `scripts/kernel_assist/memory_guard.py` — the real defects from the
  table in §5.3.
* `irgen/compile.py`, `irgen/optimize.py`, `irgen/chaff_circuits.py`,
  `irgen/microjit.py`, `irgen/watermark.py`,
  `scripts/io_research/ir_adapter.py`, `scripts/fhe_vm/ir_adapter.py` —
  the restored validation probes and the honest chaff docstring.

### 9.1 Files changed in the residuals round

* `requirements-dev.txt` — **new**: the ruff pin.
* `.github/workflows/build.yml` — installs from `requirements-dev.txt`
  instead of resolving the latest ruff.
* `ruff.toml` — the F403/F405 rationale now records that the
  consequence is closed by the runtime checker.
* `Makefile` — `lint` runs the runtime checker too; new `e2e` and
  `audit-commit` targets.
* `scripts/lint/check_undefined_globals.py` — **new**: the runtime
  undefined-global checker.
* `scripts/lint/audit_commit_removals.py` — **new**: the structural
  commit-removal auditor.
* `scripts/lint/e2e_build_check.py` — **new**: the build-must-run check.
* `scripts/lint/remove_pure_dead_statements.py` — never removes a call
  inside a `try` whose handler catches an exception.
* `scripts/lint/clean_unused_imports.py` — never removes an import that
  is an availability probe.
* `obfuscator/core/pipeline.py` — the `datetime` import restored; the
  CLI's `_console` lookup fixed; the outputs now land next to the
  source; `generate_report` uses `splitext`.
* `irgen/chaff_circuits.py` — the IR emission order restored.
* `tests/test_undefined_globals.py`, `tests/test_lint_cleanup_safety.py`,
  `tests/test_pipeline_cwd_clean.py`, `tests/test_section_split_cli.py`
  — **new**.

---

# ==== ARCHIVED DOCUMENT: `AUDIT-2026-10-20.md` ====

# Repository Audit — 2026-10-20

Round three of the audit work. The two previous rounds are
[`docs/AUDIT-2026-10-19.md`](AUDIT-2026-10-19.md) (the original
20-section audit) and
[`docs/AUDIT-2026-10-19-followup.md`](AUDIT-2026-10-19-followup.md) (the
four open items: verified TLS, no import-time log file, `section_split`
wired, an enforceable lint gate — plus the residuals round).

This round was a **comprehensive end-to-end audit and hardening pass**:
the CLI was audited end to end, the earlier commits were re-examined
mechanically, the repository was reorganised where the names did not
match what the code did, and the documentation was reconciled with the
actual state.

---

## 1. Executive summary

The headline finding is a class of defect, not a single bug: **the CLI
advertised flags that did nothing**.

| # | Finding | Severity | Status |
|---|---|---|---|
| **C1** | The pipeline CLI built a *second* `argparse.Namespace` and passed that to the build instead of the parsed one. Every field the copy forgot was silently dropped: **14 documented flags** (`--hwid`, `--trial`, `--vm-threshold`, `--kod`, `--hostguard`, `--hwid-lock`, `--driver-check`, `--split-bootstrap`, `--no-snapshot`, `--no-stdlib-audit`, `--name-gate`, `--lowering`, `--rename-internal`, `--no-audit-hook-plant`) were accepted, echoed in `--help`, and did nothing | **HIGH** | Fixed |
| **C2** | `scripts/build.py` accepted 11 loader-only flags, printed them as if applied, and ignored them. It emits a native binary and no hybrid loader, so they *cannot* apply there | **HIGH** | Fixed |
| **C3** | The lint gate was **unpinned** (`pip install ruff`): a ruff release could turn a green tree red with no change to the code | MEDIUM | Fixed |
| **C4** | `config/default.json` — the file that gates **every** Phase 2 protection — was **gitignored**. A fresh clone had no config, so the build silently degraded to a weaker artifact, and the schema tests failed with `FileNotFoundError` | **HIGH** | Fixed |
| **C5** | `z3` was a **hard module-level import** in 13 modules, which made the whole build CLI unimportable without a proof-only dependency. Recorded as `NEEDS-FIX` since the first audit | MEDIUM | Fixed |
| **C6** | `scripts/common.py` pointed the obfuscator fallback at `obfuscator/core.py`, a file that does not exist; the fallback would itself have crashed, and it also passed flags the `obfuscate` subcommand does not accept | MEDIUM | Fixed |
| **C7** | `--platform` offered `gitlab`; no GitLab farm exists. `--skip-cloud` was read nowhere. `--watermark` meant two unrelated things across the two CLIs | MEDIUM | Fixed |
| **C8** | The version string lived in three places that could disagree (`3.0.0`, `shadow-compiler 2.0.0`, `2.0.0`) | LOW | Fixed |
| **C9** | `SecurityGate.threshold_percent` and `GateResult.delta_percent` hold **ratios** (0.0–1.0), not percentages | LOW | Fixed (renamed) |
| **C10** | The `scripts/build.py` epilog advertised `--llvmgen.rop.target_functions`, which is a config key, not a flag; `--build-id`'s help claimed reproducibility it does not provide; `--poison-level`'s help said 1-5 while its choices were 0-5; `--output`'s help called the staging path the output | LOW | Fixed |
| **C11** | `native/PAYLOAD_CONTRACT.md` documented `nixon_stub.cpp`, a file that does not exist, with no historical banner (unlike the sibling plan doc) | LOW | Fixed |
| **C12** | The documentation carried three different "current" test counts, a wrong opcode count (36 vs 35), a wrong signal total (195 vs 235), and a wrong file count | LOW | Fixed |
| **C13** | The LLM evaluation tools sat at the repository root as `test_*.py`, so pytest's `python_files = test_*.py` glob made them look like tests; their `httpx` dependency was undeclared and unguarded | LOW | Fixed |

Two of these (C1, C2) are the same class of defect the previous round
was about: *a flag that is accepted and does nothing is worse than a
flag that does not exist*, because the user believes they configured
something.

**Verification:** see §7.

### 1.1 The final round — the findings that were still open

The round resumed at HEAD `1ef9dad` with a clean tree and recovered the
outstanding findings from the notes of all three rounds. Eleven of them
were real and are now closed (§8.1); the two that mattered most:

| # | Finding | Severity | Status |
|---|---|---|---|
| **D1** | CI obfuscated a test payload but never **ran** the artifact. The seal-corruption bug shipped through exactly this hole | **HIGH** | Fixed |
| **D2** | The cloud build farm could **hang forever**: `trigger_and_wait` polled `while True` with no deadline, and 15 of its `requests` calls had no timeout at all | **HIGH** | Fixed |

The rest: a rate limit was misreported as a broken farm (**D5**);
`atomic_write` used a fixed temp-file name, so concurrent builds
clobbered each other (**D6**); a symlinked build input was embedded
silently (**D7**); there was no changelog and no separation of the
product version from the vendor's version matrix (**D8**); the first
audit's "STILL OPEN" markers were no longer true (**D9**); the `httpx`
guard was copy-pasted into each LLM tool (**D10**); and
`failure-modes.md` still showed four rows as `NEEDS-FIX` (**D11**).

**Verification:** 4286 passed, 23 skipped, 0 failed; 289 Rust runtime
tests and 4 Rust relay tests; `make lint` clean; 5/5 default and 3/3
section-split builds produce a running artifact; and the loader build
produces a running artifact on **every** claimed Python version
(3.10, 3.11, 3.12, 3.13, 3.14).

---

## 2. The dropped flags (C1) — the highest-severity finding

`obfuscator/core/pipeline.py::main()` used to build the build arguments
by hand:

```python
build_args = argparse.Namespace(
    source=args.source, native=args.native, cf_token=cf_token, ...
)
generated_files_map = build_project(build_args)
```

`build_project()` reads its options with `getattr(args, 'name', default)`
for about forty names. Any name the copy did not list fell back to its
default — silently. Fourteen of them were reachable from the command
line and had no effect.

The fix is structural, not a patch of the fourteen:

```python
# The parsed namespace IS the build namespace.  It used to be a
# hand-built argparse.Namespace, which silently dropped every field
# the copy forgot -- 14 of them -- and turned those flags into no-ops.
args.cf_token = cf_token          # the only fields this function computes
args.net_url = deployed_url
args._cf_hmac_key = hmac_key
args._ntru_pub = ntru_pub_key
args.gh_token = gh_token
generated_files_map = build_project(args)
```

A new flag cannot be forgotten, because nothing is copied.

### What the fourteen flags actually do now

| Flag | Effect |
|---|---|
| `--hwid` | the HWID string for macro expansion and the HWID-locked fallback |
| `--trial` | the trial period spec, parsed by `obfuscator.macros.parse_trial` |
| `--vm-threshold` | the VM-score verdict threshold baked into the loader |
| `--kod` | arms the loader's kill-on-detect response |
| `--hostguard` | prepends the hostguard snippet |
| `--hwid-lock` | HWID-locks the bytecode fallback blob (needs `--hwid`) |
| `--driver-check` | bakes the kernel-driver gate into the loader |
| `--split-bootstrap` | Shamir (n=3,k=2) threshold key + fragmented decoder |
| `--no-snapshot` | omits the frozen-stdlib snapshot gate |
| `--no-stdlib-audit` | omits the stdlib function-audit gate |
| `--name-gate` | rewrites privileged call sites through a per-build token map |
| `--lowering` | the semantic-lowering families CSV |
| `--rename-internal` | renames proven-internal public methods/attributes |
| `--no-audit-hook-plant` | omits the audit-hook plant detector |

### The guard

`tests/test_cli_flags.py` closes the class:

* `test_main_does_not_rebuild_the_namespace` — `main()` must pass the
  parsed namespace straight to `build_project`. Verified to fail when
  the bug is reintroduced.
* `test_every_build_flag_is_consumed` — every flag the `build`
  subcommand advertises must be read somewhere in the module. This is
  the check that would have caught the original bug.
* `test_every_build_flag_reaches_the_namespace` — no flag may be
  swallowed by the parser.

---

## 3. The CLI audit

The pipeline CLI's parser was **inside `main()`**, which itself was
inside an `if __name__ == "__main__":` block. It could not be imported,
so it could not be tested, so it could not be audited. It is now
`obfuscator.core.pipeline.build_parser()` at module level, and
`main()` is at module level too.

### 3.1 Flags that were dead, and what happened to them

| Flag | Before | After |
|---|---|---|
| `--hwid`, `--trial`, `--vm-threshold`, `--kod`, `--hostguard`, `--hwid-lock`, `--driver-check`, `--split-bootstrap`, `--no-snapshot`, `--no-stdlib-audit`, `--name-gate`, `--lowering`, `--rename-internal`, `--no-audit-hook-plant` (pipeline CLI) | parsed, dropped | **wired** (§2) |
| the same 11 in `scripts/build.py` | parsed, logged as if applied | **reported as ignored**, with the help text saying so |
| `--stego` (pipeline CLI) | hard-disabled (`stego=False`) | wired |
| `--cf-token`, `--cf-account` | shadowed by the stored config | the command line wins; the config is the fallback |
| `--platform` | offered `gitlab`; never read | choices are `auto`/`github`; a `_make_farm()` helper dispatches and raises on an unknown platform |
| `--skip-cloud` | never read | suppresses the cloud build farm |
| `--watermark` (pipeline CLI) | named "watermark", used as a build seed AND a licence target | renamed **`--lock-hwid`** (the old spelling still works as an alias) |
| `--build-id` | help claimed "reproducible builds" | help states what it does: seeds the lowering kernel, recorded in the signature sidecar |
| `--opt-level` | only on `scripts/build.py` | also on `pipeline.py obfuscate`, and that subcommand now routes through `build_pipeline` so both CLIs share ONE obfuscation implementation |
| `--tor-proxy` | help said the default was `127.0.0.1:9050` but the default was `None` | the real default is named in the help |

### 3.2 The loader-only flags (C2)

`scripts/build.py` compiles the payload to a **native binary**. It does
not emit the hybrid loader. The loader gates — `--hwid`, `--trial`,
`--kod`, `--hostguard`, `--hwid-lock`, `--driver-check`,
`--split-bootstrap`, `--no-snapshot`, `--no-stdlib-audit`,
`--no-audit-hook-plant`, `--vm-threshold` — are emitted into the
loader, so they cannot apply on that path.

They are **kept** (removing a public flag is a breaking change) but the
help now says `[LOADER ONLY -- ignored by this pipeline]`, and a run
that sets one says so:

```text
[WARN] These flags configure the HYBRID LOADER and are ignored by this native pipeline: trial period
[WARN] Use `python3 -m obfuscator.core.pipeline build` for the loader build path.
```

### 3.3 `--help` must not crash

argparse expands a help string with `%`-formatting, so a single stray
percent sign makes the whole `--help` fail with a `TypeError`. That is
not hypothetical: a help text reading "at least 90% of baseline" broke
`scripts/build.py --help` completely, and with it two tests that assert
a flag is present.

`tests/test_cli_help_renders.py` now runs `--help` for **20 CLIs** and
requires each to exit 0 with non-empty output, plus a static check that
no help string contains a bare `%`.

### 3.4 Naming

* `pipeline.py build --watermark` → **`--lock-hwid`** (the old spelling
  remains an alias). It locks the build to a target HWID; it is not a
  watermark. `scripts/build.py --watermark` is a *different* thing
  (a semantic watermark embedded in the IR) and keeps its name.
* `SecurityGate.threshold_percent` → **`threshold_ratio`**,
  `GateResult.delta_percent` → **`delta_ratio`**. Both hold a ratio
  (0.0–1.0) and are compared as one; only the display multiplied by
  100.
* `version` → one constant in `obfuscator/version.py`, used by both
  CLIs and checked against `config/default.json` by a test.
* The three root-level LLM tools moved to `scripts/evaluation/`:
  `test_deobf_models.py` → `deobf_models.py`, `test_ai_proof.py` →
  `ai_proof.py`, `benchmark_ai_resistance.py` → `ai_resistance.py`.
  They are tools, not tests, and the `test_*.py` names made pytest's
  `python_files` glob treat them as test modules.

---

## 4. Re-auditing the earlier commits

The previous round's cleanup removed 280 statements across the tree, and
the only evidence it had not broken anything was the test suite. That
is not enough: the "load-bearing removal" class — a statement whose
*call* was the point — is invisible to a test that never exercises that
path. (The `--expire` defect of the previous round is exactly that
class: a module-level import removed, with no test passing `--expire`.)

`scripts/lint/audit_commit_removals.py` makes the review mechanical: it
compares a commit to its parent structurally (AST, f-strings folded) and
isolates the removals that **dropped a call**, because a dropped call is
the only kind of removal that can change behaviour.

| Commit | Statements removed | Dropped a call | Unexplained |
|---|---|---|---|
| `181b151` (first audit round) | 20 | 7 | 0 |
| `1a8c9df` (four-phase round) | 280 | 65 | 0 |

Every dropped call was classified by hand. One was not deliberate and
has been repaired: in `irgen/chaff_circuits.py` the cleanup had changed
the **order** in which IR instructions were emitted, so the generated
artifact differed from the pre-cleanup one. The order is restored and
the output is now verified byte-for-byte identical.

---

## 5. Repository structure

### 5.1 What moved, and why

| Before | After | Reason |
|---|---|---|
| `test_deobf_models.py` (root) | `scripts/evaluation/deobf_models.py` | an LLM tool, not a test; `test_*.py` at the root collides with pytest's collection glob |
| `test_ai_proof.py` (root) | `scripts/evaluation/ai_proof.py` | same |
| `benchmark_ai_resistance.py` (root) | `scripts/evaluation/ai_resistance.py` | same, and it belongs with its siblings |
| `config/` (entirely ignored) | `config/default.json` and `config/baseline_report.json` tracked; the rest ignored | the build depends on these two, and a fresh clone without them built a **weaker** artifact |

### 5.2 What was added

| Path | Purpose |
|---|---|
| `obfuscator/version.py` | the single source of truth for the version |
| `scripts/z3_optional.py` | the optional-import pattern for z3 |
| `requirements-ai.txt` | the optional LLM-tool dependencies |
| `scripts/lint/audit_commit_removals.py` | structural audit of what a commit removed |
| `scripts/lint/check_undefined_globals.py` | runtime undefined-global check (from the previous round) |
| `scripts/lint/e2e_build_check.py` | "every build must produce an artifact that runs" (from the previous round) |
| `tests/test_cli_flags.py` | the flag-surface guards |
| `tests/test_cli_help_renders.py` | every CLI's `--help` must render |
| `tests/test_config_tracking.py` | the build configuration must be tracked |
| `tests/test_version_consistency.py` | one version, everywhere |

### 5.3 The lint gate (C3)

The gate was `pip install ruff && make lint`: an unpinned linter means
the gate is not reproducible. ruff is now pinned to `0.16.1` in
`requirements-dev.txt` and CI installs from that file. The pin is a
deliberate one-way door — bumping it is a visible act.

`make lint` runs two gates: ruff, and the runtime undefined-global
check over the live tree.

---

## 6. The four items the brief called out

The brief asked for TLS verification, import-time logging,
`section_split.py` and lint enforcement to be *investigated* before a
solution was chosen. All four were resolved in the previous round; this
round re-verified each and found what the previous round had missed.

### 6.1 TLS verification — verified, and the scope clarified

The emitted key fetch uses a **verified** context: the system trust
store plus an operator CA added via `--tls-ca-bundle`, with
`CERT_REQUIRED` and hostname checking. Verification is never disabled.

This round added no TLS change: the mechanism was already correct, and
the correct response to a correct mechanism is to leave it alone. What
this round did fix is the CLI surface around it — `--platform` no
longer advertises a farm that does not exist, and `--tls-ca-bundle` is
documented where the other flags are.

### 6.2 Import-time logging — verified

Importing `obfuscator.core.utils` creates and truncates no file.
`enable_log_redirect()` is explicit and is called by the entry points.

**But**: the previous round moved the module-level `_console = sys.stdout`
binding into `enable_log_redirect()`, and the *loader CLI* still
referenced `_console` in two places where a **star import cannot reach
it** (underscore-prefixed names are excluded from `import *`). The
result was a `NameError` on every argparse error — a pre-existing bug
since the star import was introduced, not one the previous round
introduced.

It is fixed by looking the name up on the module
(`_nixon_utils._console`), which is also more correct: it reaches the
*current* console handle rather than a stale copy. The runtime
undefined-global checker found it; a static linter cannot, because the
name arrives through a star import.

### 6.3 `section_split.py` — the scope claim was wrong, and is now right

The previous round wired `--section-split` / `--section-count` into the
loader and claimed end-to-end coverage. The gate inside the loader
generator is:

```python
if section_split and _plain and not native_only:
```

so the feature works on the **standard** path and is unavailable in
`--native-only` mode — where there is no fallback payload to split at
all. That is the right design.

What was missing: the help text did not say so, and a build that asked
for the split but could not arm it was **silent**. It now warns:

```text
[WARN] Section split was requested but could not be armed (no fallback payload, or --native-only); the single blob is used instead.
```

And the end-to-end test was strengthened: the pack is a sealed literal
by then and cannot be grepped out of the artifact, so the evidence is
behavioural — the flagged build must differ from the unflagged one, and
the artifact must run.

### 6.4 Lint enforcement — verified, and the gate pinned

`make lint` fails. `ruff.toml` enforces F401, F402, F541, F601, F602,
F811, F821, F841; F403/F405 are ignored **with the reason recorded**,
and the consequence of ignoring them is closed at runtime by
`scripts/lint/check_undefined_globals.py`.

This round found that the gate was not reproducible (C3) and pinned it.

---

## 7. Verification

| Gate | Command | Result |
|---|---|---|
| Test suite | `python3 -m pytest tests/ -q` (6 chunks) | **4387 passed, 4 skipped, 0 failed, 0 warnings** |
| Rust runtime crate | `cd runtime && cargo test` | 289 passed, 0 failed |
| Rust relay crate | `cd relay && cargo test` | 4 passed, 0 failed |
| Lint | `make lint` | ruff clean; 0 undefined globals across the live tree; the generated package facade is up to date |
| Dependency lock | `pip install --require-hashes -r requirements.lock` in a clean venv, then the whole suite | installed and green; the suite also passes in that venv |
| The lock without z3 | the same venv with `z3-solver` uninstalled | the build CLI imports, a full build completes, the artifact runs |
| Core facade | `tests/test_core_facade_surface.py` | the 297 exported names match the old star-import surface name for name and object for object |
| End-to-end build | `python3 scripts/lint/e2e_build_check.py 5` | 5/5 produced a running artifact |
| End-to-end build, section-split | `python3 scripts/lint/e2e_build_check.py 3 --section-split` | 3/3 produced a running artifact |
| End-to-end build, per Python version | the same check on 3.10, 3.11, 3.12, 3.13, 3.14 | 1/1 on each — the loader build works on every version the repo claims |
| **Native build** | `python3 scripts/build.py --payload … --skip-relay` | **completes, 4/4 runs; a valid ELF relocatable object (`build/program.o`, `build/encrypted.o`) with the OLLVM passes applied** |
| CLI help | `pytest tests/test_cli_help_renders.py` | 20/20 CLIs render `--help` |
| CLI flags | `pytest tests/test_cli_flags.py` | every build flag consumed; guards verified to fail on the bug |
| Build without z3 | `pytest tests/test_failure_modes.py` | the build CLI imports; the proof path fails with a clear message |
| Config tracking | `pytest tests/test_config_tracking.py` | the build config is tracked; `config/relay.json` is not |

The suite was run in chunks because the host was under memory pressure;
the totals are the sum of the chunks and account for every collected
test:

| Chunk | Result |
|---|---|
| 1 (tests/test_*.py, files 1–64) | 1100 passed, 1 skipped |
| 2 (tests/test_*.py, files 65–128) | 1054 passed, 1 skipped |
| 4 (tests/test_*.py, files 129–192) | 891 passed, 1 skipped |
| 5 (tests/test_*.py, files 193–253) | 1178 passed, 1 skipped |
| bench_*.py + the C-core, FHE and artefact-gate tests | 164 passed |
| **Total** | **4387 passed, 4 skipped, 0 failed, 0 warnings** |

The four remaining skips are deliberate: a retired C simulation whose
coverage moved to the Rust crate, a Cython block that is not Python,
the 3.14 goldens (which run on the 3.14 CI leg), and a
platform-conditional `mprotect` case. The nineteen skips that were
here before — the artefact-dependent tests — are gone: the artefacts
are built first, and `NIXON_REQUIRE_ARTEFACTS=1` turns a missing one
into a failed build instead of a quiet skip (§8.2e).

---

## 8. Unresolved issues and residual risks

### 8.1 Fixed in the final round (continued)

The findings below were recovered from the notes of all three rounds
(`docs/AUDIT-2026-10-19.md` section 18, `docs/failure-modes.md`,
`docs/AUDIT-2026-10-20.md` section 8) and are now closed:

| # | Finding | Source | Resolution |
|---|---|---|---|
| **D1** | CI obfuscated a test payload but never **ran** the artifact | AUDIT-2026-10-19 section 18 item 11 | `scripts/lint/e2e_build_check.py` now runs in `build.yml` **and** in the 3.10-3.14 matrix job. Verified locally on all five versions |
| **D2** | `trigger_and_wait` polled `while True` with no deadline -- a build could hang forever | failure-modes #24 | An overall deadline (`_GITHUB_WAIT_DEADLINE`); the CLI reports the timeout and the `--resume` hint |
| **D3** | 15 `requests` calls in the farm had **no timeout** | failure-modes #24 | All carry `_GITHUB_REQUEST_TIMEOUT` |
| **D4** | `download_artifacts` never checked the status code, so an error page was parsed as an artifact list | failure-modes #24 | The status is checked; a 429 is waited out and retried once |
| **D5** | A rate limit (429/403) was treated as a terminal failure; retries used a fixed sleep | failure-modes #25 | `_github_retry_after()` honours `Retry-After` and `X-RateLimit-Reset`, capped |
| **D6** | `atomic_write` used a fixed `path + ".tmp"` name -- concurrent builds clobbered each other | failure-modes #29 | The temp name carries the pid and a random suffix |
| **D7** | A symlinked build input was embedded silently | failure-modes #13 | The build **warns** and names the target; the build-host trust boundary is now stated in `THREAT_MODEL.md` |
| **D8** | No `docs/CHANGELOG.md`; the README did not separate the product version from the vendor's v1.1-V10 | AUDIT-2026-10-19 section 18 item 12 | Both added, and a test keeps them in place |
| **D9** | The first audit's "STILL OPEN" markers were no longer true | AUDIT-2026-10-19 | Each carries a `RESOLVED` note pointing at the round that closed it |
| **D10** | The `httpx` guard was copy-pasted into each LLM tool | AUDIT-2026-10-20 section 8 | One shared `scripts/httpx_optional.py`, matching `scripts/z3_optional.py` |
| **D11** | `failure-modes.md` had stale counts, four rows still marked `NEEDS-FIX`, and duplicate entries in its deferred list | failure-modes | Recounted: **31 scenarios, 31 `ACCEPTABLE`, 0 `NEEDS-FIX`**; the deferred list has one entry per finding, each marked |
| **D12** | The build-farm download paths were **inconsistent** about ZipSlip: the older path checked every member, the Nuitka path extracted with no check at all, and the tool-download path did neither | failure-modes D26 residual | One shared `_extract_zip_confined()` / `_extract_tar_confined()` helper now guards every extraction, checked on the RESOLVED destination, plus `tarfile`'s own `data` filter where it exists. Proven by `tests/test_archive_confinement.py` |
| **D13** | The core package used `from .mod import *`, so F403/F405 had to be ignored and undefined names hid behind them | AUDIT-2026-10-20 §8.5 | The core package now spells out its imports (the facade re-exports 297 names explicitly, with `__all__`), and **F403/F405 are enforced**. The conversion immediately found a dead `return` in `sources.generate_poly_vm` referencing two names nobody had ever defined |
| **D14** | `--opt-level` was not available on the loader build, so the ladder was not uniform across the CLIs | AUDIT-2026-10-20 §8.1 | The ladder now applies to the loader build too, through a shared `OPT_LEVEL_TO_AST` mapping (no duplicated logic). Without the flag the transform set is unchanged |
| **D15** | `section_split` was off by default and there was no escape hatch -- the switch the FIRST audit asked for | AUDIT-2026-10-19 §18 item 8 | Sections are now **on by default** (the whole encrypted payload is never resident in one buffer) with `--no-section-split` as the escape hatch. Both directions are covered end to end |
| **D16** | The `--watermark` alias of `--lock-hwid` was silent | AUDIT-2026-10-20 §8.3 | A deprecated spelling now says so at run time |
| **D17** | `obfuscator/secure_temp.py` used `O_EXCL` without `O_NOFOLLOW` | failure-modes #13 | `O_NOFOLLOW` added, in the build-time helper and the emitted runtime snippet. (`O_EXCL` already refused symlinks on POSIX; the flag makes the property explicit and portable) |
| **D18** | The DoH fallback said nothing about what was lost | failure-modes #24 | It now states whether the traffic still goes through the configured proxy. The original claim that the fallback "drops Tor posture" was imprecise: the requests carry the proxy, so the transport is kept; what is lost is the DoH resolution path |
| **D19** | Dependencies were version-pinned but not hash-pinned, so a pin could be silently substituted at install time | THREAT_MODEL (UNIMPLEMENTED) | `requirements.lock` pins all 23 artefacts -- the full transitive closure -- with their SHA-256, and CI installs with `--require-hashes`. Verified by installing the lock in a clean venv and running the whole suite there |
| **D20** | The pinned ruff could go stale with no signal | AUDIT-2026-10-20 §8.7 | `make lint-upgrade` prints the current pin and the latest release, so bumping it is a reviewed act |
| **D21** | The `z3`-absent path was verified only by stubbing the import | environmental | Verified for real: a venv built from the lock with `z3-solver` uninstalled imports the build CLI, completes a full build, and the artifact runs |
| **D22** | The star-import conversion introduced a **regression**: `utils` binds `np` only when numpy is installed, and the explicit `from .utils import np` made the whole package unimportable without numpy — the 3.10, 3.11, 3.12 and 3.14 builds all failed | the conversion (D13) | The numpy import is lazy again, and the facade is now GENERATED (`scripts/lint/generate_core_facade.py`), which excludes names bound only inside `try/except ImportError`. `make lint` fails if the facade is stale, and a test asserts the package imports with numpy blocked |

### 8.1a The controls that were present but inert

A dedicated pass over the loader's security controls found a class of
defect the previous rounds had not looked for: **a control that is
emitted, documented, and never acts.**  Each is now wired, and each has a
regression test that fails if the wiring is removed
(`tests/test_loader_controls_wired.py`, `tests/test_artifact_tamper.py`).

| # | Control | What it did | Now |
|---|---|---|---|
| **C1** | `--kod` | only wrote a marker; the kill was armed solely by `NIXON_KOD` in the TARGET's environment, so the flag's help ("the artifact terminates when a detection fires") was false | the arming is baked into the loader; the flag alone arms the kill (exit 137) |
| **C2** | the watermark gate | unreachable: no CLI path passed a watermark, so the emitted gate was always `DISABLED` -- while `THREAT_MODEL.md` promoted the row to ENVIRONMENT_VALIDATED | `--watermark MSG` on the loader CLI; the gate is armed and kills on a stripped or edited watermark |
| **C3** | the hostguard | the snippet was emitted but never called, so it checked nothing | the loader binds the host and verifies `exec`/`eval`/`compile` are unpatched before running the payload |
| **C4** | the split-bootstrap (Shamir) key | reconstructed and then ignored: the payload was decrypted with the direct key | the Shamir key IS the key that decrypts the payload |
| **C5** | the plaintext-dump debug aid | shipped in every release artifact (a runtime env switch wrote the decrypted payload to disk) | build-time opt-in only (`--debug-dump-raw`); a normal artifact has no such capability |
| **C6** | the gate ordering | every hybrid-loader gate was emitted AFTER the payload entry point, so a trial-expired artifact ran its payload and only then died | the entry point is emitted last; the gates run first |
| **C7** | the loader's self-integrity | the Merkle root and the HMAC were computed and their verdicts discarded with a bare `pass`; worse, the build filled the anchors *after* the string table had turned them into lookups, so the runtime compared the root against a placeholder and the check never matched | the anchors stay plain literals, the comparison matches, the verdict is terminal, and the check runs BEFORE the state machine |
| **C8** | a failed payload | the importer retried the payload and then swallowed the failure, so a broken or tampered artifact exited 0 -- indistinguishable from a clean run | the importer fails closed, the state machine fails closed, and the loader requires that the payload actually ran |

C8 is the most important: **before this, a tampered artifact looked
exactly like a successful one.**  It ran nothing, printed nothing, and
exited 0.  It now exits 137.

### 8.2 Still open

Six of the nine items that were open before this round are now closed
(the inert controls, §8.1a).  What remains:

1. **The `--opt-level` ladder is not on `pipeline.py build`.** The
   loader build always applies the full transform set, because a loader
   built at level 0 would be a weaker artifact by construction.  This is
   now **documented** (README, loader-CLI section) rather than left as
   an unstated asymmetry, but the flag is genuinely not there.
2. **The 11 loader-only flags still exist on `scripts/build.py`.** They
   are accepted and reported as ignored, not removed, so existing
   command lines keep working.  Removing them is a breaking change that
   should be a deliberate, announced decision.
3. **The lint gate covers a narrow rule set on purpose.** It catches
   undefined names, unused imports and locals, repeated dictionary
   keys, redefinitions, f-strings without placeholders, star imports,
   and -- at runtime -- every global read in the live tree.  It does not
   cover style, complexity, or type errors.
4. **The ruff pin can go stale.** A pinned linter is reproducible but
   not current: new rules stay off until someone bumps the pin.  That is
   the intended trade; `make lint-upgrade` makes the bump a reviewed act.
5. **The outer loader's environment detections are signals, not gates.**
   The anti-sandbox, anti-emulator, anti-debug-frame, geo-fence and
   blockchain-licence checks perturb the loader's hash chain and its
   opaque-predicate seed; they do not terminate the artifact.  That is a
   deliberate design (they make the artifact behave differently per
   environment) and the threat model does not claim them as controls --
   but it is worth stating here, because a detection that does not act
   is exactly the class of defect §8.1a is about.
6. ~~The payload blob is not authenticated.~~ **CLOSED 2026-10-21.**
   The build now computes an HMAC over the payload zip, keyed with the
   inner key the loader already holds, and the loader verifies it
   before extracting anything.  A byte flipped in the payload region
   now exits 137 instead of corrupting the payload silently
   (`tests/test_payload_authentication.py`).

### 8.2b Closed in the last round (2026-10-21)

| # | Finding | Resolution |
|---|---|---|
| **E1** | The payload blob had no authentication | an HMAC over the payload, keyed with the inner key, computed at build time and verified before extraction |
| **E1b** | The loader's integrity check and the "the payload must have run" check lived INSIDE functions, so a tamper that disabled the entry point left the artifact exiting 0 | both are now at MODULE level, outside the `__main__` block: a tamper that disables the entry point no longer skips the check |
| **E2** | The outer loader's environment detections were signals with no way to be gates | `--strict-detections` bakes an arming constant into the loader; a detection then terminates the artifact (exit 137) instead of only perturbing the hash chain |
| **E3** | `--opt-level` was not on the loader build | it is now, and resolves through the same shared mapping as the other CLIs |
| **E4** | The 11 loader-only flags on `scripts/build.py` were accepted and silently ignored | they now fail loudly with a pointer to the loader CLI, which is the CLI that arms them |
| **E5** | The lint rule set was a hand-picked list | it is now the whole pyflakes family (`select = ["F"]`), which the tree satisfies; the other families (pycodestyle, bugbear, pyupgrade, ...) are style migrations, not fixes, and are recorded as deliberately out of scope with the reason |
| **E6** | The ruff pin could go stale unnoticed | a scheduled CI job reports when a newer ruff exists (it never gates), plus `make lint-upgrade` locally |
| **E7** | The artifact sidecar had no per-farm identity and no replay expiry | the signed metadata now carries `farm` (pinned on download) and `issued_at`/`expires_at` (`NIXON_ARTIFACT_TTL`), both covered by the MAC |
| **E8** | The ZipSlip confinement existed on only one of three extraction paths | all three share one helper; the check is on the RESOLVED destination |

### 8.2c Closed in the final round (2026-10-21, second pass)

The round began with three items reported as uncloseable. All three
are closed. Two of them turned out to be **real defects wearing the
costume of environmental limits**, and the third was a protocol
decision that the code could make for us.

#### The native build path was broken, not environmental

`scripts/build.py` failed in the LLVM stage. It failed *identically on
the unmodified tree*, which is why it had been written off as
environmental — the same reasoning that would have hidden a real bug.
It was not environmental. The `llc` error was
`use of undefined value '%65'`, three files from the cause, and each
fix exposed the next defect.

**The lowering (`llvmgen/lower.py`)**

| # | Defect | Effect |
|---|---|---|
| **N1** | `shr` was not a known opcode. An unrecognised instruction was emitted as a **COMMENT**, so its result stayed undefined while later instructions still used it | `llc` rejected the module: "use of undefined value" |
| **N2** | `gep` was not a known opcode, and the GEP emitter **dropped the indices** | the address was computed from the base alone — a wrong address, not an error |
| **N3** | The IR carries pointers as `i32`; the GEP did not convert the base | `llc` rejected it: "defined with type 'i32' but expected 'ptr'" |
| **N4** | LLVM requires unnamed values to be numbered consecutively; the project's IR numbering has gaps (`%52, %54, %58, ...`) | `llc` rejected it: "instruction expected to be numbered '%335' or greater" |
| **N5** | The comparison opcodes (`lt`/`le`/`gt`/`ge`/`ne`) were not lowered, and the whitespace tokenizer split string constants containing spaces or commas | the branch condition was undefined; string constants were torn apart |
| **N6** | A float constant in an integer operation is not valid LLVM: the operation needs LLVM's `f`-prefixed opcode and a typed constant | `llc` rejected it: "floating point constant invalid for type" |
| **N7** | A call with no arguments was serialised without parentheses, and the callee pattern swallowed the argument list | the call did not parse: "use of undefined value" |
| **N8** | The phi parser expected `%label`; the IR writes `label bb5` | every phi parsed with no incoming values: "PHINode should have one entry for each predecessor" |
| **N9** | The auto-generated `declare` had no parameters, so the declared arity did not match the calls | a call whose signature the runtime does not provide |

**The IR generator (`irgen/compile.py`)**

| # | Defect | Effect |
|---|---|---|
| **N10** | A name the IR could not resolve became the fallback `0`. A constant captured by a nested function (`_nx_M = 4294967295` above `_nx_rl`) was compiled as `x & 0` | a **silent miscompilation** of the ChaCha quarter-round |
| **N11** | `try`/`except` was not a statement the compiler knew, so the whole block was **dropped** | every statement in every try block vanished, and the variables it bound resolved to `0` |
| **N12** | An imported module, a builtin used as a value, a module-level binding, and a list/tuple/dict literal all became `0` | `hashlib.sha256(...)` was compiled as a call on the integer 0 |
| **N13** | The boolean operators (`and`/`or`) left the short-circuit block without a terminator and branched to an empty block; the short-circuit value was inverted | the module did not verify ("expected instruction opcode"), and the result was the wrong value |
| **N14** | A function returning a boolean expression returned `i1` from an `i32` function | the return type did not match the signature |
| **N15** | The f-string concatenation put a TYPE in the operand list instead of a value | the operand serialised as the text `ptr`, and the lowering read it as a value named `ptr` |
| **N23** | `None` was a pointer-typed `null`, stored into the IR's i32 slots | `llc` rejected it: "null must be a pointer type" — `None` is the integer 0 in this model |

**The optimizer (`irgen/optimize.py`)**

| # | Defect | Effect |
|---|---|---|
| **N16** | The dead-code pass read a phi's operands as plain values, but they are `(value, label)` **pairs** | the instruction that produced the value was deleted, leaving the phi pointing at nothing |
| **N17** | The store-to-load forwarding had the same blind spot | a phi could keep a reference to a replaced value |

**The OLLVM passes (`llvmgen/passes.py`)**

| # | Defect | Effect |
|---|---|---|
| **N18** | A pass that adds a branch gives the target block a new predecessor, and LLVM requires one phi entry per predecessor | the module did not verify |
| **N19** | The new entry copied the original predecessor's value, which does not dominate the block | "Instruction does not dominate all uses" — and the pass was **flaky**: it failed on roughly half the runs |
| **N20** | Flattening a function with phis breaks SSA | the module did not verify; such a function is now left unflattened |

**The build pipeline**

| # | Defect | Effect |
|---|---|---|
| **N21** | `scripts/phases/phase04_encrypt.py` invoked `encrypt/encrypt.py` as a **script**, but that file uses a relative import (`from . import aes`) | the encryption stage could never work; it now runs the package CLI (`python -m encrypt`) |
| **N22** | The environment snapshot called `platform.processor()` / `platform.machine()`, each of which runs an untimed `uname` subprocess | the build could hang indefinitely (it blocked for five minutes under load); it now reads `os.uname()` |

**The fix was not only in the lowering.** `llvmgen/lower.py` now
**fails loudly** on an instruction it does not recognise, instead of
emitting a comment: a dropped instruction is a silent
miscompilation, and the error message pointed three files away from
the cause. The IR generator now resolves constants from the enclosing
scope (a closure) and from the module level, gives an imported module
an opaque handle, compiles a `try` body, promotes an operation to
floating point when either operand is a float, and — in **strict
mode** (the default for `python -m irgen` and the native build) —
**fails** on a name the IR cannot represent rather than shipping a
zero.

**Verification:** `scripts/build.py` completes the native path on this
host and produces a valid ELF relocatable object (`build/program.o`,
`build/encrypted.o`), with the OLLVM passes applied.
`tests/test_native_lowering.py` covers each defect above, including
end-to-end `llc` runs of the plain and the obfuscated module.

#### The shared signing key and the unsigned farm runners

Both were recorded as protocol decisions in ADR-0005. The code can
make the decision for us, because the property that mattered —
*a verifier must not be able to mint an artifact it will later
accept* — is a property of the KEY, not of the deployment.

The farm now holds an **Ed25519 private key** and signs what it
stages; the operator pins the farm's **public** key:

| | Before | After |
|---|---|---|
| Signing key | one shared HMAC key, held by every farm **and every verifier** | per-farm Ed25519 key pair; the farm holds the private half, the operator the public half |
| What a verifier can do | verify **and forge** | verify only |
| Farm identity | a claimed string inside the signed metadata | the public key itself: a sidecar names the key that signed it (`key_id`) |
| Key rotation | rotate the shared key, which invalidates every farm at once | rotate one farm's pair; the pinned public key map is updated per farm |
| Unsigned farm-runner binaries | by design — the runner had no key | the runner signs with the farm's key; a runner without it produces no valid sidecar, and an unpinned signer is rejected |

The new sidecar shape is `ed25519-binding-v1`:
`{"algo", "sig" (base64), "key_id", "metadata", "file"}`, over the same
signed material as the HMAC path (`file bytes + 0x00 + canonical
(metadata)`), so `farm`, `issued_at` and `expires_at` stay bound in.

**Compatibility:** the HMAC path is untouched and still verifies. The
Ed25519 path is *preferred* whenever a private key is configured
(`NIXON_ARTIFACT_ED25519_KEY`); the operator pins with
`NIXON_ARTIFACT_ED25519_PUBKEY` (one key) or
`NIXON_ARTIFACT_ED25519_KEYS` (a JSON map of farm id → hex public
key). The download gate enforces Ed25519 sidecars with the pinned
public keys, and refuses a sidecar signed by a key it does not pin.

**Verification:** `tests/test_artifact_signing_ed25519.py` — including
the property that made this worth doing: a sidecar forged with a
different private key **does not verify** against the pinned public
key.

### 8.2d Closed in the last round (2026-10-21, third pass)

Three findings, all of them found by asking the questions the earlier
rounds did not ask.

**The artifact's self-check could be edited away.** The loader checks
its own bytes against a Merkle root and an HMAC. The lines it hashes
exclude the two that hold the expected values — identified by a
**marker string**. The marker's own line was excluded from the hash as
well, so editing the marker was invisible to the check. And an
exception inside the check was logged and ignored, so breaking the
check's own code (a `NameError`, a damaged Merkle helper) turned the
control off: the artifact carried on, ran the payload and **exited 0**.

A scan of ~6900 byte positions across three builds found **12 offsets
that were not caught** — every one of them inside the check's own
code. The fix: the excluded lines are identified by their **values**
(the check's code is then hashed like everything else), a check that
cannot run **fails the artifact**, and the build verifies that the
runtime's filter selects the same lines the build's did (otherwise
every run of the artifact would die — a false positive the build now
catches instead of shipping).

`tests/test_payload_authentication.py::test_tampering_with_the_self_check_is_detected`
is the regression: it flips bytes in the check's own code and requires
each to be caught. Verified to **fail on the old code** and pass on the
new.

**The artifact bundler extracted with no confinement.**
`scripts/artifacts/bundler.py:verify_bundle` unpacked a bundle with a
bare `extractall` — no path check at all. It is the same ZipSlip family
the build-farm paths were fixed for; the test missed it because the
test scanned **one module**. The confinement now lives in one shared
module (`obfuscator/core/archive_safety.py`, standard library only, no
import side effects) and the test scans the **whole tree**.

**The suite had warnings, and one of them was a behaviour change.**
Every warning is now gone:

| Warning | Where | Why it mattered |
|---|---|---|
| `tarfile` extraction without `filter="data"` | `scripts/artifacts/bundler.py`, `scripts/verification_bundle/bundler.py` | Python 3.14 changes the default — this is a behaviour change, not noise |
| `datetime.utcnow()` | `tests/test_coverage.py` | deprecated |
| `pkg_resources` | `scripts/reproducibility/environment.py` | deprecated API; `importlib.metadata` is used now |
| `fork()` in a multi-threaded process | `scripts/distributed/*` (8 spawn sites), `scripts/gpu/hybrid_protection.py` | deprecated since 3.12, may deadlock in the child, and 3.14 changes the default — the distributed modules now spawn with "spawn" explicitly |

### 8.2e Nineteen tests that never ran

The suite reported 23 skips. Four were deliberate. **Nineteen were
not**: they need a compiled artefact — the C shared libraries, the
Rust relay binary, the microjit shared object — and each skips
itself when the artefact is absent.

CI scheduled `make core` **after** `pytest`, so CI skipped all
nineteen too: the encrypt path and the Rust relay were never
exercised there. A skipped test proves nothing, and a test that
skips because a build step did not run is a test the CI is not
really running.

The artefacts are now built **before** the tests, and
`NIXON_REQUIRE_ARTEFACTS=1` (set in CI) makes a missing artefact a
**failed build** rather than a quiet skip —
`tests/test_artefact_gate.py`. Verified here: with the artefacts
present, 4375 tests pass and the skips fall from 23 to 4; the gate
fails as it should when an artefact is removed.

The microjit skip message also gave a build command that did not
work (it omitted two source files, so the shared object had an
undefined symbol). It now points at `make microjit-so`.

### 8.2f The FHE/ORAM C backend could never load

Asked while checking the artefact-dependent skips: "isn't
`test_encrypt` something we don't need?" — the answer was no, but
asking it found a real gap.

The loader loads `nixon_core.so` from the directory of **its own
file** — the artifact's directory. Nothing ever built it there, so
the loader always took its pure-Python fallback, where
`encrypt_batch`/`dec_batch` are **no-ops** (`res = value_array[:]`):
the FHE bootstrap verified nothing, in every build, while the build
reported FHE and ORAM as enabled.

The library is now built **next to the artifact** (one helper,
`obfuscator/core/c_core_build.py`, used by both build paths), and the
build reports which of the loader's symbols the library actually
exports. It reports this:

```
[+] C core built: .../dist/nixon_core.so
[!] The C core does NOT export FHE_new, FHE_encrypt_batch,
    FHE_dec_batch, ORAM_new, ORAM_access -- the loader will use its
    pure-Python fallback, where the FHE encrypt/decrypt are no-ops.
    The FHE/ORAM bootstrap is a self-test, not a protection.
```

**What was true at that point:** the FHE/ORAM C backend did not
exist — `FHE_*` and `ORAM_*` were nowhere in `native/`. The
bootstrap is a *self-test* of the crypto pipeline, not a protection
(the payload's real protection is the XOR plus the HMAC), so nothing
was unprotected by this; but the build must not imply otherwise, and
now it does not. `tests/test_c_core_wiring.py` records the fact and
fails if the symbols ever appear without the warning being updated.

### 8.2g The FHE/ORAM C backend — implemented

"Real work" on the gap above: the backend now exists.

**The C core** (`native/core.cpp`) implements the loader's ABI
(`FHE_new`, `FHE_encrypt_batch`, `FHE_add_batch`, `FHE_dec_batch`,
`FHE_free_array`, `ORAM_new`, `ORAM_access`) with a real
additively-homomorphic scheme: a one-time pad over GF(2)^31, with
the per-slot mask derived as
`LE32(SHA-256(key || nonce || LE64(i))[0:4]) & 0x7fffffff` from a
per-handle secret and a random nonce. The mask level travels in the
top bit of each word, because two masked ciphertexts sum to an
*unmasked* one and the decryptor must know not to re-apply the mask.

**The ORAM** is a real layout-hiding store: a random physical slot
per logical one, re-randomised after every write, so the memory
layout does not reveal which slot was touched.

**The Python fallback** implements the *same* scheme, so it is no
longer a no-op — and the two paths are interchangeable.

**The bootstrap** now does a real round-trip: encrypt a batch, add it
to a second encrypted batch (the homomorphic property), decrypt, and
**compare against the expected plaintext** — and it rejects a
round-trip that returns the plaintext unchanged, which is exactly what
the old no-op would have done.

**Limits, stated plainly** (also in the source): this is not IND-CPA
(within one handle the same plaintext at the same slot gives the same
ciphertext) and it is malleable by construction — that is what
homomorphic addition means. It is a self-test vehicle, not a
confidentiality claim; the payload's confidentiality rests on the
XOR plus the HMAC.

`tests/test_fhe_backend.py` covers the C round-trip, the homomorphic
addition, the ORAM, the Python fallback, and the C/Python agreement
on the mask derivation.

On the skips themselves, the honest answer:

| Tests | Verdict |
|---|---|
| `test_encrypt.py` (9) | **needed** — the build runs that path (`scripts/build.py`, `phase_encrypt_binary` → `build/encrypted.o`), and the nine that were skipping are the ones that parse the **real relay binary**, not a synthetic ELF |
| `test_rust_relay.py` (3) | **needed but thin** — the only tests that execute the shipped binary's CLI; the e2e check runs the *artifact*, not the relay |
| `test_core.py` (3), `test_wb_rounds.py` (2) | the whitebox C implementation is real and shipped in `build/`, but the loader uses its own pure-Python whitebox, so the C one is not on the artifact's path |
| `test_microjit.py` (3 of 33) | **needed** — the microjit object *is* compiled into the build, so the C code under test ships |

### 8.3 Recorded, unimplemented, and accepted upstream

**All three items in this section are now closed** (2026-10-21). The
table below is kept with the original wording so the record shows what
was believed, and when.

| Item | Original status | Now |
|---|---|---|
| Hash-pinned dependencies | `THREAT_MODEL.md`: **UNIMPLEMENTED**, Medium | **Closed (2026-10-20).** `requirements.lock` pins all 23 artefacts of the transitive closure with their SHA-256, and CI installs from it with `--require-hashes`, so a substituted artefact fails the install. The `pip-audit` hard gate scans the pins. The Rust and C toolchains are still unpinned — that half is stated in `THREAT_MODEL.md` |
| Farm-runner binaries are unsigned | by design, `docs/adr/0005-artifact-authenticity.md` | **Closed (2026-10-21).** The farm now holds an **Ed25519 private key** and signs what it stages; the operator pins the farm's **public** key. A runner that does not hold the key cannot produce a valid sidecar, and a sidecar from an unpinned farm is rejected at the download gate |
| A shared secret has no per-farm identity, rotation or replay expiry | by design, ADR-0005 | **Closed (2026-10-21).** The shared HMAC key is replaced by per-farm **Ed25519 key pairs** (`ed25519-binding-v1`). The verifier holds only public keys, so it can check an artifact but **cannot mint one** — the property the shared key could not give. `farm`, `issued_at` and `expires_at` remain bound into the signed material. The HMAC path is kept for compatibility, not because it is preferred |

The ADR records the protocol decision; the implementation is described
in §8.2c.

### 8.4 Environmental limitations

1. **The suite is run in chunks.** The host has roughly 1 GB free of
   7.6 GB and the harness cut off long single runs; the totals are the
   sum of the chunks. The host's memory state is not a property of the
   code.
2. **The cloud build farm was not exercised against GitHub.** The
   fixes to it (timeouts, deadline, rate-limit backoff) are covered by
   tests that stub the transport; the real API, real rate limits and
   the real Tor path are unverified here. The farm is opt-in.
3. **The cross-compiled and Windows/ARM64 artifacts were not built.**
   `native/stub_win.cpp`, the MinGW cross path and the ARM64 relay
   target need toolchains this host does not have; the Rust crates are
   covered by `cargo test` on the native target only.
4. **The `z3`-absent path is verified for real**: a venv built from
   the hash-pinned lock with `z3-solver` uninstalled imports the build
   CLI, completes a full build, and the artifact runs.
5. **~~The native binary path cannot be built on this host.~~ CLOSED
   (2026-10-21).** This was recorded as environmental because the
   failure was identical on the unmodified tree. It was not
   environmental: it was **seven real defects** in the IR → LLVM path,
   each one hiding the next. The native build now completes on this
   host and produces a valid ELF object. See §8.2c.
6. **The cloud build farm is not exercised against GitHub.** The
   timeouts, the deadline and the rate-limit backoff are covered by
   tests that stub the transport; the real API, real rate limits and
   the real Tor path are unverified here.  The farm is opt-in.

---

## 8.2d The feature classification report said IMPLEMENTED for everything

**Found 2026-10-23 while building a "live in artifact" column.**

`scripts/classify_features.py` is the report people quote when asked
what the product protects. It answered one question — does a file with
a similar name exist? — and then returned `IMPLEMENTED` for every
feature regardless of the answer:

```python
def classify(ev):
    override = CLASSIFICATION.get(ev["id"])
    if override:
        return override
    return "IMPLEMENTED"          # 113 of 116, unconditionally
```

Three ids (103–105) were hardcoded `PARTIAL`. `gather_evidence` checked
that a CLI flag existed, a module *name* appeared in `runtime/src/lib.rs`,
a phase file existed and a test file existed — never that the protection
was in the artefact. `explicit_tests` (`:242-267`) hardcoded `True` for
ids 1–129 and `if rid <= 69: ce = we = True` hardcoded 69 more. The
reported result was **126 implemented / 3 partial**, and a module that
was declared, compiled and unreachable from `init_runtime` was counted
the same as one that ran.

**The fix: five independent dimensions, and a verdict that names the
gap.** A feature is now asked separately whether it is `implemented`,
`compiled`, `reachable` from the entry point, `enabled`, and
`exercised` in the artefact. The verdict is `LIVE` only if all five
hold; otherwise it names which one failed (`GATED-OFF`,
`COMPILED-UNREACHABLE`, `ENABLED-UNEXERCISED`, `LIVE (unverified)`).

Reachability is a real call-graph walk (`scripts/reachability/rust_callgraph.py`),
not a name match: it parses the `pub mod` declarations, extracts the
`init_runtime` body by brace matching, follows module references
transitively through the module files, and reads the `RuntimeConfig`
defaults. "Exercised" comes from `scripts/artifacts/manifest.py`, which
the package step now writes (`artefact_manifest.json`): the artefact's
SHA-256, the loader gate markers actually present in the emitted
loader, the exported `FHE_*`/`ORAM_*` symbols via `nm -D`, the Rust
modules reachable and the flags that are on.

**What the honest report says** (2026-10-23, no manifest — a
standalone run, so "exercised" is unverified by construction):

| Verdict | Count | Meaning |
|---|---|---|
| `LIVE` | 0 | no artefact evidence was available for this run |
| `LIVE (unverified)` | 122 | implemented, compiled, reachable, enabled — but not shown to run |
| `GATED-OFF` | 7 | compiled and reachable, but the flag is false and nothing sets it |
| `COMPILED-UNREACHABLE` | 0 | — |
| `DEAD CODE` | 0 | — |

The seven `GATED-OFF` are ids 53 and 80–86 — Variant Pool, CFG Mutation,
Class Dispatch, SSA Mutation, State ISA, Per-Exec Recompile,
Self-Healing. All are in the Rust runtime's "Runtime Evolution" set,
all are reachable from `init_runtime`, and all are gated by a flag
that `RuntimeConfig::default` leaves `false` while nothing in either
crate sets it. That is the concrete form of the "the Rust runtime never
runs" finding: it is not only that `--init-runtime` defaults off, it is
that the interesting half of what it would run is disabled even when it
is on.

The call-graph walker also confirms the mechanism: of 40 declared
modules, 30 are reachable from `init_runtime` and **10 are not**
(`branch_entangle`, `cache_bound`, `code_genome`, `hpc_detect`,
`hw_entropy`, `hwid_bind`, `multicore_entangle`, `oram`, `rop`,
`rop_dispatch`). Of 27 `enable_*` flags, **5 are true by default**
(`antidbg`, `decrypt`, `integrity`, `memguard`, `selfdestruct`) and
**none is set true anywhere else**. `enable_oram` has no handler in
`init_runtime` at all.

**Two false findings were caught and fixed while building this**, which
is the reason the walker is written the way it is:

1. The first `wired()` check looked for `opts.<name>` in `build.py` and
   reported 12 flags as unwired. Ten were false: flags are also
   consumed through `opts` inside phase modules, through config dicts
   (`--fragment-strings` → `{'fragment_strings': ...}`) and through
   helpers named after them (`--advanced-protection` →
   `load_advanced_protection_config`). It now resolves each flag's real
   `dest` and searches the whole product tree. Both directions are
   pinned by `tests/test_classify_features.py::TestWiredDetection`.
2. Reachability is an **upper bound**, and the report says so. A module
   whose *name* is referenced from a reachable module counts as
   reachable even if its entry point is never called (`jit` is reached
   from `decrypt`, which `init_runtime` never calls). Flag state is the
   decisive factor for those, and it is reported separately. Tightening
   this needs function-level parsing, not a regex.

**Verification.** `tests/test_classify_features.py` (12) and
`tests/test_feature_liveness.py` (11) pin the contract. The regression
is real and was checked: run against the pre-fix classifier the new
assertions fail — the old code reports 129 of 129 features with a
classification outside the new vocabulary, and has no
`artefact_manifest` key. `--require-live N` fails the build when fewer
than N features are `LIVE`, wired into `scripts/build.py` as
`--require-live-features`.

### 8.2d.i A string literal as a comparison operand cannot be compiled

Surfaced by the same work: a plain payload containing
`if __name__ == "__main__":` **cannot be built on the LLVM path**.
`irgen` emits

```
%926 = eq ptr "__main__", %925
```

and LLVM has no bare string value, so `llc` fails with
`expected value token` — which names neither the string nor the reason.
This is pre-existing and unrelated to the classifier; it was invisible
because the default path only reaches `llc` now that the native build
works (§8.2c).

The tempting fix is to intern the literal as `@.str.N` and compare
pointers. **That would be silently wrong here**: nothing in the runtime
interns strings, and this IR models a string as an i32 handle, not a
pointer, so pointer comparison is always false. The lowering now
rejects it where the cause is visible:

```
Error lowering IR: IR contains 1 instruction(s) this lowering cannot
express; emitting them would produce code referencing undefined values:
  @__module_entry__: string literal "__main__" used as a value: LLVM has
  no bare string value and this IR models strings as i32 handles, so this
  needs a runtime comparison helper, not icmp
```

Two placement decisions, both learned the hard way:

- **The check is at EMIT time, not PARSE time.** The first attempt
  rejected in the parser, which is shared with the ROP compiler
  (`scripts/phases/phase08_rop.py` parses the same module). That turned
  a failure confined to the LLVM stage into a hard failure of *every*
  stage that reads the IR, and broke
  `test_adversarial_seal_integrity.py::test_end_to_end_artifact_runs_across_seeds`,
  which reaches the ROP stage first. The parser accepts valid IR; the
  lowering is what cannot express it.
- **A failed instruction no longer becomes a comment.** The per-instruction
  handler in `lower_ir_to_llvm` caught every exception and emitted
  `; ERROR: ...` in place of the instruction while its result stayed in
  use — the same defect class as the unrecognised-opcode bug fixed in
  §8.2c, at a second site. It now collects every failure and fails the
  module once, so a single run reports all of them. This is why the
  message above names `@__module_entry__`: the guard was already
  firing, and the comment handler was swallowing it.

The real fix belongs in `irgen` — emit a string-comparison runtime call
instead of a bare `eq` on a literal, as the string-concatenation
handling already does. That is a separate workstream and is **not
done**; it is recorded here because the default build path still cannot
compile any payload that compares a string, which blocks "make the Rust
runtime actually run for things that matter". A payload without a
string comparison builds; the failure is specific to this construct.
`tests/test_llvmgen_string_operand.py` (6) pins the loud rejection, the
fact that the parser still accepts the IR, that string *call arguments*
still intern as `@.str.N`, and that integer comparisons are unaffected.

---

## 9. Compatibility decisions

| Change | Decision | Why |
|---|---|---|
| `pipeline.py build --watermark` | renamed to `--lock-hwid`, **old spelling kept as an alias** | the old meaning was a licence target, not a watermark; the alias keeps existing command lines working |
| the 11 loader-only flags on `scripts/build.py` | **kept**, help corrected, run-time warning added | removing a public flag breaks scripts; a flag that says it is ignored is honest |
| `--platform gitlab` | **removed from the choices** | no GitLab farm exists; advertising it was a lie. `auto` and `github` behave identically and both mean the one implemented farm |
| `threshold_percent` / `delta_percent` | **renamed** to `*_ratio` | internal to the repo, all 22 references updated, no external consumer; the JSON report keys change with them |
| the three root-level LLM tools | **moved** into `scripts/evaluation/` | they are not tests; one reference (`adversarial_loop.py`) updated |
| `config/default.json` | **now tracked** | the build depends on it; it contains no secret, and the tokens live in the setup wizard's store |
| the `obfuscate` subcommand | now routes through `build_pipeline` | one obfuscation implementation; the transform *set* is unchanged, but the output now also carries the residue pass that the native pipeline has always applied |
| `scripts/common.py: OBFUSCATOR` | changed from a path to `["-m", "obfuscator.core.pipeline"]` | the old value named a file that does not exist |
| the build-farm network fixes | **applied** (timeouts, deadline, status check, rate-limit backoff) | the farm is opt-in and the old behaviour was to hang or to misreport a rate limit as a broken farm. A build that cannot finish must fail, not hang |
| `atomic_write`'s temp-file name | **changed** to `path.<pid>.<random>` | the old fixed name made two concurrent builds of the same target clobber each other. The rename was already atomic; only the name was wrong |
| a symlinked build input | **warned about, not refused** | the build host is trusted (now stated in `THREAT_MODEL.md`); refusing would break legitimate setups that symlink a runtime, and the condition must not be silent |
| the CI e2e artifact check | **added as a blocking step** | the seal-corruption bug shipped because CI obfuscated a payload but never ran it. A build that does not run is a failed build |
| `--opt-level` on the loader build | **not added** | the loader build always applies the full transform set; a level-0 loader is a weaker artifact by construction. The asymmetry is now documented |

---

# ==== ARCHIVED DOCUMENT: `AUDIT-2026-11-13.md` ====

# Audit 2026-11-13 — whole-repo smell / bug / issue sweep

Scope: all first-party production code — `obfuscator/`, `scripts/` (minus
`scripts/transfer/corpus/` vendored libs), `irgen/`, `llvmgen/`, `encrypt/`,
`vm/`, `runtime/`, `examples/`, root `*.py`, `*.rs/*.c/*.h` — 533 Python files
(~227k lines) + ~10k lines Rust/C. Excluded as vendor/fixture: `corpus/`,
`archive/`, `tests/fixtures/`, `tests/test_data/`, `docs/research/` generated
code. Tests were used as context only.

Method: ruff (F,B,SIM,RET,PLW,E9) + bandit (703 findings triaged) + targeted
grep pattern sweeps (bare except, eval/exec, shell=True, os.system, mktemp,
pickle/yaml, chmod) + full reads of the security-critical modules
(licensing, chacha20, string_crypto, key_emit, split_bootstrap, trial_bind,
watermark_gate, hwid, hwid_lock, secure_temp, audit_hook, section_split,
archive_safety, encrypt/aes, vm/interpreter dispatch) + execution checks
(RFC 8439 / NIST vectors, tamper tests, malformed-input tests).

## Verified clean (execution-checked, not just read)

- **ChaCha20** matches the RFC 8439 §2.3.2 block test vector; AEAD
  roundtrips and rejects tampering (HMAC-SHA256 tag, `compare_digest`,
  verify-before-decrypt); the KEK-stub variant compiles and decrypts.
  `obfuscator/chacha20.py`.
- **AES-256** (pure Python) matches the NIST single-block vector; CTR
  roundtrips. `encrypt/aes.py`.
- **Shamir split-bootstrap** roundtrips 20/20 random 32-byte keys with any
  2-of-3 shares (GF(251) hex-bridge is correct).
- **Section split** roundtrips; tampered section, wrong key, and missing
  section are all rejected (HMAC per section + count/index/key_hint/length
  checks). `obfuscator/section_split.py`.
- **Licence tokens**: Ed25519 sign/verify, fail-closed HWID binding,
  schema/expiry/future-issuance checks; build-side pin is
  `sha256(canonical(payload))` of a signature-verified token (sound: runtime
  forgery needs a sha256 preimage; bearer replay is inherent and documented).
- **secure_temp**: O_EXCL|O_CREAT|O_NOFOLLOW 0600 + fsync + fchmod, symlink-safe
  unlink, stale purge. **archive_safety**: resolved-path confinement +
  `filter="data"` on 3.12+ (B202 is a false positive there). **hwid**: sysfs
  MAC read, no `uuid.getnode()` subprocess fallback. **VM dispatch**: unknown
  opcode halts, `_read_byte` is PC-bounds-checked.
- No `shell=True`, no `os.system`, no `mktemp`, no unsafe pickle/yaml anywhere
  in production code; `exec()` appears only in the loader runtime (by design).
- `random` (173 bandit B311 hits) is used only for cosmetic obfuscation
  (names, chaff, masks); all key material comes from `secrets`/`os.urandom`.
- MD5 uses (B324) are name-mangling / project-hash / VM state-hash only —
  not key material.

## Fix status (2026-11-13, same day)

| # | Finding | Status |
|---|---|---|
| 1 | Gate-emission fail-open (MEDIUM) | **Fixed.** All six sites fail the build: snapshot/stdlib gates raise `SystemExit("… gate emission failed")`, the kill ladder raises (it is the single failure path every gate funnels into), and the trial/watermark gates hard-fail when the operator requested them (no-trial/no-watermark builds still emit the correct `DISABLED`). Audit-hook plant fails closed unless explicitly opted out. Regression tests: `tests/test_audit_fixes.py` (emitter broken -> build stops; no-trial path still DISABLED). |
| 2 | Silent AES downgrade (MEDIUM) | **Fixed.** `Nixon_Enc_AES_CTR` and `encrypt_payload(use_aes_ctr=True)` now raise `SystemExit` when no AES backend exists instead of silently XOR-sealing; the XOR stream remains available as a deliberate choice (`use_aes_ctr=False` / `Nixon_Enc_blob`). The internal caller already chooses XOR explicitly. Verified by execution with the backend monkeypatched away. |
| 3 | Stale epilog/log strings (MEDIUM) | **Fixed.** Epilog examples rewritten to the current CLI (`--skip obfuscate,relay`, `--package cross=…`, `--transforms …`, `--audit all`, `--research …`, `--licence token=…`); all stale `--skip-*` log strings updated to `--skip …`. |
| 4 | Non-dict licence payload (LOW) | **Fixed.** `verify()` raises `LicenceError("malformed licence payload: expected an object, …")`. |
| 5 | `chain_owner_of` null chain id (LOW) | **Fixed.** Null/malformed `eth_chainId` result raises `RuntimeError` naming it. |
| 6 | `save_token` 0644 without fsync (LOW) | **Fixed.** Credential is written via `os.open(…, 0o600)` + `fsync` before the atomic replace. |
| 7 | Tar fallback symlink escape (LOW) | **Fixed.** On Pythons without `tarfile.data_filter`, `extract_tar_confined` refuses symlink/hardlink members outright (path checks cannot see link targets). |
| 8 | Trial-state fallback write follows symlinks (LOW) | **Fixed.** The no-`O_NOFOLLOW` fallback checks `os.path.islink(path)` and returns `tampered` instead of writing through the link. |
| 9 | Stealth-level poison inconsistency (LOW) | **Fixed.** `stealth` now disables the whole poison family (all category booleans + `provenance_replace`), not just the numeric level. |
| 10 | Smell inventory (192 swallowed exceptions, 12 loop captures, 74 subprocess calls) | **Open.** Inventory only; the dangerous ones are in the fixed gate paths above. |

Regression tests: `tests/test_audit_fixes.py` (10 tests, all execution-verified).

## Findings

### MEDIUM

1. **Default-on integrity gates silently degrade to `DISABLED` on any emitter
   error** — `obfuscator/core/pipeline.py`: snapshot gate (~1445-1456),
   stdlib-audit gate (~1489-1504), kill-ladder emit (~1499-1504,
   `except Exception: pass`), trial gate (~1552-1555), watermark gate
   (~1598-1601), audit-hook plant (~3328-3335). Each wraps the emit in
   `try/except Exception` and appends `GATE = "DISABLED"` on failure. A bug
   in gate emission therefore ships an artifact *without* a protection the
   user asked for (or that is default-on) and with no error. Related: if the
   kill ladder fails to emit, gates that do fire call an undefined `_nx_kill`
   → NameError at runtime instead of the intended silent exit 137.
   Recommendation: hard-fail the build (or at minimum print a loud warning)
   when a requested/default-on gate cannot be emitted.

2. **Silent crypto downgrade in the payload seal** —
   `obfuscator/core/pipeline.py` `Nixon_Enc_AES_CTR` (~582-614): if neither
   `cryptography` nor pyCrypto imports, it falls back to `Nixon_Enc_blob`, a
   rolling `sha256` XOR stream (no AES). CRYPTO_REVIEW.md documents the
   fallback, but the loader-side availability probe comment warns the loader
   must not claim AES-CTR it does not have — a build/load mismatch here is
   silent. The pyCrypto branch (B413) is also a deprecated library. Keep the
   fallback, but record which seal was used in the artifact manifest so
   verification can assert it.

3. **`scripts/build.py --help` epilog references ~10 removed flags** — lines
   ~660-683 (`--phase2`, `--phase2-only`, `--classify`, `--adversarial-injection`,
   `--adversarial-level`, `--adversarial-loop`, `--deobfuscation-threshold`,
   `--phase2-extras`, `--microjit`, `--oram`, `--rop`, `--cross`,
   `--licence-token`, `--skip-irgen/--skip-llvmgen`), all verified
   `unrecognized arguments` today. Copy-pasting the examples fails. Several
   log strings still use the old `--skip-irgen`/`--skip-llvmgen` spelling
   (lines 317, 1824, 1966, 2295). Same class of staleness the 2026-11-12
   consolidation fixed in docs but missed in the epilog/log strings.

### LOW

4. **`licensing.verify()` raises uncaught `AttributeError` on a non-dict
   payload** — verified: `{"payload": 123, "sig": "00.."}` →
   `AttributeError: 'int' object has no attribute 'get'` instead of
   `LicenceError`/`REJECTED` (`obfuscator/licensing.py`, the `payload.get("schema")`
   line). Fails closed in effect, but crashes the CLI with a traceback.
   Fix: validate `isinstance(payload, dict)` before use.

5. **`chain_owner_of` crashes with `TypeError` on a null RPC result** —
   `int(result, 16)` when `result` is `None` (`obfuscator/licensing.py`).
   Should raise a clean `RuntimeError`.

6. **`save_token` writes the credential with default umask** (typically 0644,
   world-readable), predictable `.tmp` sibling, no fsync
   (`obfuscator/licensing.py:372-379`). Use 0600.

7. **Tar extraction fallback branch is weaker than the guarded path** —
   `archive_safety.extract_tar_confined`: when `tarfile.data_filter` does not
   exist (Python without the 3.9-3.11 backports), it name-checks members but
   calls `extractall` unfiltered, so a symlink member pointing outside could
   escape. Current interpreters (3.12+) are safe; the fallback is
   env-dependent.

8. **`trial_bind.check_and_update` fallback write can follow a symlink** —
   when `O_NOFOLLOW` is unsupported (`AttributeError`), the fallback
   `open(path, "w")` runs unguarded (only ELOOP/EMLINK are refused).

9. **Stealth level inconsistency** — `scripts/build.py:_apply_rea_shields`:
   at `--anti-rea-level stealth`, `provenance_poison` stays `True` while
   `poison_level` is 0; consumers keying off the boolean may apply a
   default-strength pass. Align the boolean with the level.

10. **Assert-based locks are stripped under `python -O`** —
    `obfuscator/audit_hook.py:99-100` (serialized-threshold lock). Build-time
    only, informational.

### INFORMATIONAL / smell inventory

- 192 `try/except: pass` (bandit B110), concentrated in
  `pipeline.py` (41), `transforms.py` (22), `utils.py` (15) — mostly
  intentional feature probes, but several guard security-gate emission
  (finding 1).
- Ruff: 74 `subprocess.run` without explicit `check=` (all check
  `returncode` manually — fine), 12 B023 loop-closure captures
  (`irgen/microjit.py:553`, `pipeline.py:3337`, `scripts/proofs/…`,
  `scripts/transfer/reproduce.py`), 16 PLW0603 globals (cache flags),
  40 SIM115 `open()` without context manager, 84 SIM105.
- `hwid_lock` uses MAC-then-encrypt (tag over plaintext, then stream
  encryption) rather than encrypt-then-MAC; safe here because the tag is
  compared after decryption and wrong keys fail the compare, but EtM (as in
  `chacha20.aead_*`) is the better pattern.
- Dead code: `try: pass finally: pass` at the end of the secure-temp loader
  snippet (`secure_temp.py:emit_loader_snippet`).

## Not bugs (checked and cleared)

B202 tarfile (guarded), B413/B324 (fallback/deprecated but documented and
non-key), B311 random (cosmetic only), B106 "hardcoded passwords" (kwarg-name
false positives), PLW1510 (returncode checked), B307 eval in
`scripts/benchmark`/`scripts/proof_soundness` (bench harnesses on own data).

---

# ==== ARCHIVED DOCUMENT: `AUDIT-2026-11-13-round2.md` ====

# Audit 2026-11-13 round 2 — extreme line-by-line audit, every file / function / line

Scope: same first-party production scope as round 1 (533 Python files ~227k
lines + Rust/C), read **in full** by 10 reader shards (A1, A2, B1, B2, C1, C2,
S1–S4), each file paged to EOF with `read_file` — no grep skimming. Reader
agents executed their own reproductions; the auditor then re-verified a
cross-shard sample by execution (marked **[exec-me]** below). Findings marked
**[exec-agent]** were reproduced by the reader agent, **[read]** by line-level
reading only.

Verification status legend: **[exec-me]** re-verified by execution in the
current tree · **[exec-agent]** executed by the reader agent · **[read]** read
+ callee trace only.

Class legend: **ARTIFACT** = affects shipped obfuscated/licensed binaries ·
**PROOF** = soundness of the proof/validation tooling itself · **BUILD** =
build/CI/benchmark tooling hygiene.

## Round-2 headline findings (HIGH)

### ARTIFACT — protections that ship broken or self-defeating

- **[HIGH][exec-me] `encrypt/encrypt.py:77-91` + `encrypt/stub.py:161`** —
  Stage-4 "encryption" embeds the full AES-256-CTR keystream verbatim in the
  appended stub (`keystream=all_keystream` confirmed in source). CTR
  ciphertext XOR embedded keystream = plaintext; static extraction needs no
  key. Stage 4 provides zero confidentiality. ARTIFACT.
- **[HIGH][exec-agent] `encrypt/stub.py` (five sites)** —
  shellcode anchor off-by-one (`rbx_anchor = 6`, should be 5) shifts every
  header field read by one byte, and the keystream load uses SIB base `r14`
  (uninitialized) instead of `r8` (`0x0e` vs `0x08`). objdump-verified: the
  decryptor XORs the wrong bytes and jumps to the wrong entry. ARTIFACT.
- **[HIGH][exec-agent] `encrypt/elf.py:234-357`** — `replace_text` splices
  data then writes section headers at the stale `e_shoff`; on a stock gcc
  binary the output has garbage `sh_link`s and segfaults (exit 139).
  ARTIFACT.
- **[HIGH][read] `obfuscator/core/sources.py:2855-2856`** —
  `ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE` on the
  key-shard fetch (TOR client source). MITM can serve key shards. ARTIFACT.
- **[HIGH][exec-me] `obfuscator/llm_resilient.py:204-213`** —
  `ContextCollapseObfuscator` wraps the whole original function body in
  `try/except Exception: pass`; executed: `f(5)` on `raise ValueError`
  returns `None`. Wired into the real pipeline via `phase01_obfuscate.py`.
  ARTIFACT.
- **[HIGH][exec-me] `obfuscator/adaptive_rewriter.py:279-300`** —
  `_encode_strings` base64-corrupts string constants in place with no
  decoder; executed: `f()` returns `'cmVzdWx0LW9r'` instead of `'result-ok'`.
  Reachable via benchmark action `add_string_encoding`. ARTIFACT.
- **[HIGH][exec-agent] `obfuscator/adaptive_rewriter.py:107-127`** —
  homoglyph renaming misses `Attribute.attr`/`keyword.arg` → AttributeError/
  TypeError at runtime. ARTIFACT.
- **[HIGH][exec-agent] `obfuscator/function_intent.py:62,73-78`** — misleading
  rename map has no uniqueness check: two functions renamed to the same name,
  executed caller returned 24 instead of 33 (silent wrong result). ARTIFACT.
- **[HIGH][exec-me] `obfuscator/dataflow.py:520-531,111-152,202-205`** —
  auto-detected "sensitive vars" include function params; executed:
  `NameError: name 'data_enc' is not defined`. AugAssign and self-referencing
  RHS also unhandled. ARTIFACT.
- **[HIGH][exec-agent] `obfuscator/llm_resilient.py:220-226`** — string
  rewriting crashes `ast.unparse` on any f-string with a ≥4-char literal
  (`ValueError: Unexpected node inside JoinedStr`); also kills `__doc__` and
  static `__all__`. ARTIFACT.
- **[HIGH][exec-me] `obfuscator/provenance.py:305-325`** —
  `StringEncoder.visit_Module` never calls `generic_visit`, so
  `encode_sensitive_strings` is a silent no-op (verified: no `generic_visit`
  call in the method); protocol strings stay cleartext in the artifact plus
  dead decode stubs are emitted. ARTIFACT.
- **[HIGH][exec-agent] `obfuscator/core/sources.py:841-858`** —
  `_apply_ast_mutation_inner` returns un-obfuscated source on error. ARTIFACT.
- **[HIGH][read] `obfuscator/core/sources.py:6629`** — FUNC_NET uses
  unauthenticated DNS TXT as key bytes. ARTIFACT.
- **[HIGH][read] `obfuscator/core/sources.py:2882-2910`** — Shamir mod
  2^127−1 does not round-trip 32-byte keys. ARTIFACT.
- **[HIGH][exec-agent] `vm/bytecode_compiler.py` vs `vm/interpreter.py`** —
  encoder writes type-tagged operands, interpreter reads raw bytes; VM cannot
  execute its own bytecode. ARTIFACT.
- **[HIGH][exec-agent] `vm/ephemeral_isa.py:85-86,211-236`** — `remap_bytecode`
  consumes the entire stream after any CALL/RET; reverse remap is
  identity-wrong. ARTIFACT.
- **[HIGH][exec-agent] `vm/__init__.py:188-189,289,309`** — generated C
  interpreter switches on the XOR-obfuscated dispatch table without
  de-XOR (`(void)key;`) → every opcode misdispatches. ARTIFACT.
- **[HIGH][read] `vm/__main__.py:146-147`** — `python -m vm compile` writes
  seed AND derived key into the output JSON next to the encrypted bytecode.
  ARTIFACT.
- **[HIGH][exec-agent] `irgen/bitslice.py:271,274-289,349-361`** — bitsliced
  IR `sub` is deleted (result dangles), `mul` computes `−a` (source confirms:
  loop adds shifted copies of `a` only, `b_bits` unused — **[exec-me] source**;
  agent brute-forced `cmp_lt_ir`: ~51% of signed 8-bit pairs wrong).
  `llvmgen/lower.py` feeds it into `slt`. ARTIFACT.
- **[HIGH][exec-agent] `irgen/compile.py:757-790`** — `assert`/`raise`
  silently dropped (license checks fail open), `while…else` dropped, chained
  comparisons miscompiled. ARTIFACT.
- **[HIGH][exec-agent] `llvmgen/passes.py:381,403,410-411`** — "substitute"
  pass rewrites `a-b` as `a-b-1` (5−3 → 1). ARTIFACT.
- **[HIGH][exec-agent] `irgen/microjit.py:838,865,575,794`** — register
  remap renames RSP/RBP, independent prologue/epilogue shuffle, NOP sled at
  byte granularity (mid-instruction), ModRM-less opcodes edit the next
  instruction's byte. ARTIFACT.
- **[HIGH][exec-agent] `irgen/watermark.py:566,695-702,842,902`** — detector
  cannot distinguish 0/1 (returns all-ones), BCH decode broken, CLI embed
  TypeError. ARTIFACT.
- **[HIGH][exec-agent] `irgen/jit_template.py:244,160-162,110`** — CLI
  `encrypt` defaults to a zero key (blob = zlib plaintext), integrity hash
  covers metadata not payload, `%param` substring replace corrupts slots.
  ARTIFACT.
- **[HIGH][exec-agent] `irgen/rop_compiler.py:706,615` + `irgen/mutation.py:104`**
  — gadget search pattern mismatch, hardcoded non-PIE base, `remap_bytecode`
  maps operands too. ARTIFACT.
- **[HIGH][exec-agent] `irgen/port_entangle.py` (three sites)** — epilogue
  appended after module end (invalid LLVM); opaque predicate true with
  p≈1−2⁻⁶⁴ → `__corrupt_key()` fires on virtually every run. ARTIFACT.
- **[HIGH][exec-agent] `irgen/tee_partition.py:138,150`** — salted builtin
  `hash()` fn ids differ across processes (2173068329 vs 2055449406) → host
  stub never matches enclave dispatcher. ARTIFACT.
- **[HIGH][exec-agent] `irgen/class_specializer.py:173-189`** — full
  Fisher-Yates shuffle of instructions ignoring data dependencies. ARTIFACT.
- **[HIGH][exec-agent] `irgen/variant_pool.py:369-385,358`** — renamer skips
  children (`NameError: name 'M' is not defined`), loop unroll doesn't bind the
  loop var. ARTIFACT.
- **[HIGH][exec-agent] `irgen/fragmentation.py:166,203,243`** — fragments with
  empty entry blocks, coordinator drops 8/8 calls, salted `hash()` names.
  ARTIFACT.
- **[HIGH][exec-agent] `irgen/chaff_circuits.py:~640-760`** — chaff spliced as
  `def` inside a list literal → SyntaxError; opaque routing inverted. ARTIFACT.
- **[HIGH][exec-agent] `llvmgen/lower.py:569,661`** — GEP base always typed
  `i32` (llc type error); `shr`→`lshr`/`div`→`sdiv` breaks negative-operand
  Python semantics. ARTIFACT.
- **[HIGH][exec-agent] `llvmgen/integrity.py:9,19`** — compile-time CRC of IR
  *text* vs runtime CRC of `.text` can never match; check never called. ARTIFACT.
- **[HIGH][exec-agent] `scripts/fragment/micro_fragment.py:186-192`** —
  "wipe" zeroes a copy, `exec` with `_SAFE_BUILTINS` auto-gets real
  `__builtins__`, `assert` vanishes under `python -O`. ARTIFACT.
- **[HIGH][read] `scripts/distributed/remote_unlock.py:305-326`** —
  `_fallback()` on any network/crypto error, cached token honored with a
  +300 s grace past expiry (lines 308/326 confirmed). ARTIFACT.
- **[HIGH][read] `scripts/distributed/challenge_response.py:170-186,98-111`** —
  self-destruct never fires on failures; per-instance secret can't match
  across parties. ARTIFACT.
- **[HIGH][read] `scripts/multi_binary.py:220`** — serialized `cross_keys`
  leak fragment AES keys into the build artifact. ARTIFACT.
- **[HIGH][read] `scripts/phases/phase08_rop.py:104`,
  `phase_rolling_keys.py:66,71`, `phase30_micro_fragment.py:52`** — keys
  written plaintext into `build/*.json`. ARTIFACT.
- **[HIGH][read] `scripts/gpu/hybrid_protection.py`** — non-inverse
  encrypt/decrypt + hardcoded keys. ARTIFACT.

### PROOF — the verification/proof tooling certifies false results

- **[HIGH][read] `scripts/proofs/proof_carrying.py:157-186`** —
  `verify_certificate` re-checks only stored formulas, unsigned: `(assert
  false)` (unsat) verifies as "equivalent". PROOF.
- **[HIGH][read] `scripts/proofs/proof_carrying.py:196-217`** — vacuous
  self-identity certificates `validated=True` per transformation. PROOF.
- **[HIGH][exec-me] `scripts/validation/ast_to_smt.py:229-245,208,176`** —
  executed: `a**b → 1`, `c//d → UDiv`, `e % f → SRem`, `g >> h → LShR`;
  unsupported exprs → 0; if/else output var bug. The "primary validation
  gate" proves false equivalences. PROOF.
- **[HIGH][read] `scripts/validation/ir_to_smt.py:61,237`** — multi-block CFGs
  encode as contradictions (unsat ⇒ "equivalent"); phi nodes unconstrained
  free booleans. PROOF.
- **[HIGH][exec-agent] `scripts/proofs/watermark_survivability.py:169-178,251,329`**
  — free-variable XOR counts as survival (executed: survived=True for
  CFG_FLATTEN); solver unknown/timeout treated as survived. PROOF.
- **[HIGH][exec-agent] `scripts/proofs/vm_correctness.py`** — trace proof
  reuses one symbolic state → vacuous `equivalent=True`. PROOF.
- **[HIGH][exec-agent] `scripts/evaluation/angr_bench.py`,
  `phases/phase_confidence.py:130`** — fabricated constant scores/samples
  (`[85.0,…]`, `values*3`). PROOF.
- **[HIGH][exec-agent] `scripts/artifacts/builder.py:247`** — verification
  report hardcodes `"passed": True` → "ALL PASSED" regardless of metrics.
  BUILD (report integrity).
- **[HIGH][exec-agent] `scripts/phases/phase_artifacts.py:208-224`** — all
  threats hardcoded `"mitigated"`; missing metrics replaced with fabricated
  0.2→0.8. BUILD (report integrity).
- **[HIGH][exec-agent] `scripts/synthesis/optimizer.py:69-71`,
  `synthesis/engine.py:124`, `conflicts/detector.py:85`** — inverted
  prerequisite/REQUIRES checks. BUILD.
- **[HIGH][exec-agent] `scripts/evaluation/ai_proof.py:151,216` +
  `benchmark/llm_api.py:96-98`** — model/API failure scored as max
  resistance (10/10); silent static fallback unmarked; proxy URL with
  password written to logs (`:42-45`). BUILD.
- **[HIGH][exec-agent] `scripts/diversity/generator.py` (one block)** — global
  monkey-patch of `secrets.*` to seeded PRNG during variant generation;
  retry silently changes the pass set. BUILD.

### BUILD — fail-open gates and hygiene

- **[HIGH][read] `obfuscator/core/utils.py:720-740`** —
  `_verify_download_zip` proceeds with only a warning when sidecars are
  absent; callers ignore the return. (Docstring confirms the no-sidecar
  paths "proceed".) BUILD.
- **[HIGH][exec-agent] `obfuscator/core/transforms.py:2210-2222`** —
  `CodeChecksumInjector._nx_verify` swallows its own RuntimeError and is
  never called. ARTIFACT-adjacent.
- **[HIGH][exec-agent] `obfuscator/core/transforms.py:612-640,1588-1605`** —
  `visit_Nonlocal` on a param → SyntaxError (reproduced);
  `BogusExceptionHandler` swallows real exceptions without
  `import builtins` (reproduced). ARTIFACT.
- **[HIGH][read] `obfuscator/core/transforms.py:718-843`** — silent
  ChaCha→XOR downgrade with inline key. ARTIFACT.
- **[HIGH][read] `obfuscator/core/utils.py:1810-1850`** — UPX
  download-and-exec with optional sha256 pin. BUILD.
- **[HIGH][read] `obfuscator/core/utils.py:854,1373`** — unsanitized
  interpolation into GitHub workflow YAML. BUILD.
- **[MED][exec-agent] `obfuscator/replay_poison.py:104-125`** — emits
  `os.urandom` before the module's own `import os` → NameError at load
  (executed). ARTIFACT.
- **[MED][read] `obfuscator/trial_bind.py:651-654`** — emitted gate's
  no-`O_NOFOLLOW` fallback writes through symlinks (Windows), contradicting
  its fail-closed docstring. ARTIFACT.
- **[MED][read] `obfuscator/reorder_pack.py:28-55`** — `randbelow` infinite
  loop for n > 65536 → build hangs on > ~268 MB payloads. BUILD.
- **[MED][exec-agent] `obfuscator/rep_diversify.py:66-160`** — f-string
  literal rewrite crashes `ast.unparse` for 144/300 seeds (48%). ARTIFACT.
- ~60 further MEDIUM and ~70 LOW findings are itemized per-file in the shard
  reports; the recurring MED themes are: fail-open defaults in gates/scorers
  (zero-baseline ⇒ pass, missing report ⇒ 1.0/0.5, `is not None` vs bool,
  `except Exception: pass` fallbacks), salted builtin `hash()` in generated
  code (non-reproducible + cross-process breakage), plaintext seeds/keys in
  `build/*.json` configs, length-extension SHA-256 "MACs" instead of HMAC,
  non-constant-time compares, path traversal in `os.path.join` ids, HTML/MD/
  DOT/YAML injection in generated reports, symlink TOCTOU in unlink/lock
  helpers, and API keys in argv/logs.

## Fix status (2026-11-13, rounds 3-5)

All HIGH/MEDIUM findings from this round are fixed, with regression tests in
`tests/test_audit_round2.py` (19 tests), `tests/test_audit_round3.py` (25),
`tests/test_audit_fixes.py` (10), plus the shard-specific suites
(`test_bitslice.py` 8192 differential cases, `test_irgen_semantics.py`,
`test_jit_template.py`, `test_llvmgen_integrity.py`, `test_multi_binary.py`,
`test_challenge_response.py`, `test_download_zip_gate.py`,
`test_artifact_passed.py`, `test_ast_prologue.py`,
`test_audit_round2_vm.py`, `test_crypto_fallback.py`,
`test_no_self_destruct.py`).

An independent OpenCode verification session found 13 regressions in the
first fix pass (phase_confidence `_skipped` crash, dataflow AugAssign
non-linear ops, two `__future__` insertion breaks, adaptive homoglyph
external-attribute renames, ast_to_smt string constants, builder passed
schema, transforms nonlocal scope leak, proof_carrying constant inputs,
llm_resilient docstring, BogusExceptionHandler nested import, licensing
tmp mode) plus two ineffective fixes (utils zip callers ignoring the
return, vm_correctness hmac_tag not exported) and one missed key leak
(phase12 chain_secret). All are fixed in rounds 3-5 with the
`ast_prologue.py` helper insertion (after docstring + `__future__`) as the
systemic fix for the insertion-order class.

## Runtime key source closed (2026-11-14)

The last asterisk — encrypt.py's embedded keystream — is now fixed with a
**run-time key source**: the embedded keystream is XOR-masked with a
32-byte key stored in a 0600 sidecar (`<output>.key`), the stub reads it
from the embedded path at run time, and exits(1) without it. Verified by
execution: the artifact decrypts and runs (returns 42) only with the key
file; without it exit(1); static extraction (ciphertext XOR embedded
masked keystream) yields garbage. `NIXON_ENC_RUNTIME_KEY` pins the key by
hex env instead of urandom. Regression tests:
`tests/test_encrypt_runtime_key.py` (4).

Also closed: challenge_response now supports `shared_secret` (two parties
agree), self-destruct gates every path, and the challenge signature check
is constant-time (`hmac.compare_digest`). multi_binary's master index
serializes **zero** cross keys (holders re-derive from their own secret).

## Server-side detection wired (2026-11-14)

The real licence/chain gates now report violations to the operator's
webhook (`--access webhook=URL`) — previously only the decoy gates fired
alerts and a real licence violation died silently:

- `_nx_licence_alert(reason)` emitted in the licence helpers; fires
  `licence-pin-mismatch`, `licence-chain-failed`,
  `licence-chain-owner-mismatch` and `licence-missing` through the same
  renamed relay the loader body defines (`FUNC_TRIGGER_ALERT`), using the
  deterministic VARS rename (an apply_vars-based rename randomized per
  call and would have referenced a name nothing defines — caught by the
  execution test).
- Best-effort: at bootstrap time the relay is not defined yet, so the
  alert skips silently — the refusal itself never depends on the alert.
- Regression tests: `test_licence_gate_reports_pin_tamper_to_webhook`,
  `test_licence_gate_reports_missing_token_to_webhook`,
  `test_alert_is_best_effort_without_the_relay`.
- The receiver side is the operator's webhook endpoint: log
  `licence-*` events per HWID to detect one licence used from many
  machines (cloning) — that is the server-side detection layer.
- **Extended to every kill path (2026-11-14):** `_nx_kill` now reports
  `kill:<reason>` and `_nx_strict_fail` reports `strict:<reason>` to the
  same relay BEFORE the wipe/exit — so every armed gate (trial, watermark,
  integrity, stdlib, snapshot, geo, kod, licence) produces a server-side
  event, not just the licence helpers. The report is bounded by the
  relay's 3 s timeout and can never prevent the wipe+exit. Verified: the
  emitted kill alerts before `_exit(137)` and the wipe still zeroes the
  key material (`tests/test_audit_round2.py::test_kill_ladder_reports_to_alert_before_wipe`).
- **Extended to the direct-exit kill sites (2026-11-14):** the four
  payload-execution kill sites that bypass `_nx_kill` (payload MAC
  mismatch, MAC check error, merkle self-integrity failure, loader
  state-machine crash) now report `kill:payload-mac-mismatch`,
  `kill:payload-mac-error`, `kill:self-integrity` and
  `kill:state-machine-crash` through the same relay before their
  `_exit(137)`. Verified: tampering a loader string fires
  `kill:self-integrity` to the webhook and the artifact still dies with
  the merkle evidence.
- Coverage is now complete: every termination path in the loader (kill
  ladder, strict detections, direct exits, licence helpers, decoys)
  reports server-side. The only silent terminations left are the native
  encrypt stub (no Python at that stage — cannot webhook) and the
  bootstrap-time licence failures (the alert relay is not yet defined;
  the refusal itself is unaffected).

Remaining open: the dormant vm/irgen cross-stage differential test suite
(the modules themselves now have their specific bugs fixed and tested),
and the encrypt-stub `key_path` distribution model (key file must be
delivered to the runtime host out of band).

## Verified clean this round (full read + execution where applicable)

- `obfuscator/chacha20.py` — RFC 8439 vector, AEAD verify-before-decrypt,
  `compare_digest` (re-confirmed this round).
- `encrypt/aes.py` — FIPS-197 vector match; CTR roundtrip.
- `obfuscator/section_split.py`, `watermark_gate.py`, `vm_dispatch.py`
  (240/240 differential tests), `name_gate.py`, `opt_levels.py`,
  `residue_random.py`, `string_crypto.py`, `key_emit.py`, `kill_ladder.py`,
  `audit_hook.py`, `frozen_snapshot.py`, `py_matrix.py`, `nyser.py`,
  `split_bootstrap.py` combine math, `trial_bind.py` build-time gate
  (ok/expired/tampered/rollback all correct), `lowering.py`/`lowering_shim.py`,
  `adversarial.py`, `anti_rea.py`, `attention_poison.py`,
  `classification.py`, `clock_bias.py`, `hwid.py`, `secure_temp.py` core.
- `llvmgen/assemble.py`, `llvmgen/codegen.py`, `irgen/__init__.py`,
  `irgen/__main__.py`, `llvmgen/__main__.py`, `encrypt/__main__.py`,
  plus ~60 scripts files listed clean in shards S2/S4.

## Themes / systemic causes

1. **Each pipeline stage was written against a different contract than its
   neighbors** — VM encoder vs interpreter operand formats, stub anchor
   offsets vs emitted bytes, compile-time CRC vs runtime CRC, GEP type table
   key mismatch. Cross-stage integration tests are the missing control.
2. **Fail-open is the default posture** in gates, scorers, verifiers and
   report generators (empty ⇒ pass, unknown ⇒ survived, missing ⇒ 1.0,
   exception ⇒ proceed). Round 1 fixed the six worst gate emitters; the long
   tail is here.
3. **Key material co-located with ciphertext** — embedded CTR keystream, seed
   + key in VM JSON, plaintext seeds in `build/*.json` configs, cross_keys in
   multi_binary output, proxy/API keys in logs and argv.
4. **Salted builtin `hash()` in generated code** — non-reproducible builds and
   cross-process ID mismatches (tee_partition, fragment_compiler,
   poly_engine, provenance poisoner, vm bytecode_compiler).
5. **Transform passes that break semantics while claiming to preserve them**
   (llm_resilient swallow, bitslice mul/lt, dataflow NameErrors, adaptive
   string corruption, optimizer inverted prereqs, sub→a−b−1). A differential
   semantics test over every transform would catch this class.

## Fix status (2026-11-13, same day)

| Finding | Status |
|---|---|
| CERT_NONE on key-shard/auth TLS (HIGH) | **Fixed** — both TLS client copies (TOR_CLIENT + GC_MANIPULATION) use the verifying default context. |
| Shamir mod 2^127-1 no round-trip (HIGH) | **Fixed** — chunked 3x(<=15-byte) Shamir over GF(2^127-1); round-trips every 32-byte key (regression-tested incl. 0x00*/0xff*/high-bit). Two real bugs found while fixing: chunk coefficients must be drawn once (not per share) and chunk size must respect the field. |
| Public DNS-TXT key shortcut (HIGH) | **Fixed** — both FUNC_NET copies no longer key off "key.nixon.auth" (a public constant). |
| `_apply_ast_mutation` returns un-obfuscated source (HIGH) | **Fixed** — strict mode: production callers (`pipeline.py`, 6 sites) now raise instead of returning the input. Non-strict warn-and-return kept for test call sites. |
| llm_resilient except-pass swallow (HIGH) | **Fixed** — the decoy handler re-raises; executed: `raise` propagates. f-string crash fixed (JoinedStr parts skipped); docstrings and `__all__` stay cleartext. |
| adaptive_rewriter string corruption (HIGH) | **Fixed** — string encoding is reversible (module-level decoder injected AFTER encoding so its own literals are not re-encoded); executed end-to-end. |
| adaptive homoglyph misses Attribute/keyword (HIGH) | **Fixed** — two-pass renaming: def/arg names decide the map, then Name/Attribute.attr/keyword.arg are rewritten only for mapped identifiers (external attrs untouched). |
| function_intent rename collisions (HIGH) | **Fixed** — collision-free map (suffix until unique); executed. |
| dataflow params-as-sensitive + AugAssign (HIGH) | **Fixed** — parameters are not candidates; AugAssign keeps the affine invariant (`enc += A*v` — the first attempt used `encode(v)` which added a spurious +b and was caught by the execution test); non-numeric values now raise an explicit TypeError instead of a cryptic OverflowError. Also: standalone `AffineStateEncoder` A values forced odd (invertible mod 2^64). |
| provenance StringEncoder no-op (HIGH) | **Fixed** — visit_Module recurses; executed: protocol string is fragmented+decoded, not cleartext. |
| VM CLI seed+key JSON (HIGH) | **Fixed** — key material goes to a 0600 sidecar, container JSON carries bytecode only. |
| Research sidecar keys in build/*.json (HIGH) | **Fixed** — phase08_rop `enc_key`, phase_rolling_keys `chain_secret`/`rolling_key`, phase30_micro_fragment `master_key` are `<withheld>`. |
| gpu hybrid hardcoded key (HIGH) | **Fixed** — the dead DEFAULT_ENCRYPT_KEY constant removed (per-fragment keys already derive from the run seed); encrypt/decrypt verified as proper inverses. |
| ast_to_smt false mappings (HIGH/PROOF) | **Fixed** — `/`, `//`, `%`, `**` are UNSUPPORTED (the proof declines instead of mapping to 1/UDiv); `>>` uses arithmetic shift; missing-else keeps the previous value instead of 0. |
| ir_to_smt multi-block contradiction (HIGH/PROOF) | **Fixed** — only single-block CFGs are proven; multi-block DECLINES. |
| proof_carrying tamper (HIGH/PROOF) | **Fixed** — verification is expr-bound: the certificate stores the original/transformed S-EXPRESSIONS and the verifier rebuilds the difference query; `(assert false)` JSON now verifies as NOT equivalent. Legacy certs fail closed. |
| watermark_survivability unknown=survived (HIGH/PROOF) | **Fixed** — only a definitive sat counts as survived. |
| vm_correctness certificate tamper (HIGH/PROOF) | **Fixed** — certificates carry an HMAC tag (NIXON_PROOF_HMAC_KEY). |
| builder.py / report_generator / phase_artifacts fabrication (HIGH) | **Fixed** — "passed" computed from metrics (missing = not passed); threats are "declared" not "mitigated"; missing metric reports stay missing (no fabricated 0.2->0.8). |
| phase_confidence single-sample fabrication (HIGH) | **Fixed** — insufficient samples are skipped and reported, not tripled. |
| ai_proof failure=10/10 + llm_api proxy creds in logs (HIGH) | **Fixed** — model failure scores 0; static fallback results are marked "static_estimate"; proxy logs redact credentials. |
| remote_unlock +300 s grace (HIGH) | **Fixed** — expired tokens are expired (both sites). |
| utils zip unverified proceed (HIGH) | **Fixed** — signatures present without a key REFUSES extraction. |
| UPX unpinned download-and-exec (HIGH) | **Fixed** — a sha256 pin is mandatory; unpinned downloads are refused and deleted. |
| utils workflow YAML/python injection (HIGH) | **Fixed** — payload filename and python-version are validated in both workflow builders. |
| rep_diversify / replay_poison / reorder_pack (MED) | **Fixed** — f-string guard (JoinedStr depth); replay_poison's import-order NameError was already fixed in the current tree; reorder_pack's randbelow now has the two-byte path (n>256) with the >65535 case handled by rejection sampling over multi-byte reads. |
| challenge_response self-destruct/secret (HIGH) | **Fixed (round 3)** — the threshold was checked on the *success* path, so a peer that failed N times and then answered correctly still tripped the lock. Failures now go through `_record_failure`, which counts and locks at the threshold. The demo is still inert (result JSON is never read back). |
| encrypt.py keystream embedding + stub shellcode + elf.py segfault (HIGH) | **Fixed (round 3)** — stub rewritten (correct disp32 header loads, SIB base r8, mprotect RWX→RX, `push rdx`/`pop rdx` around the ELF entry, `cpuid` serialisation); `replace_text` shifts `e_shoff`/`e_phoff` and all program headers past the splice; the stub now lives in a new executable `PT_LOAD` appended at EOF so no existing vaddr moves. Verified by execution: `gcc hello.c` → `encrypt_binary` → the output prints the original text and returns the original exit code. Output file now keeps the source's permission bits (it was written 0644 and could not be run). Round 5 adds the runtime key sidecar (see below), so the keystream is no longer usable from the stub alone. |
| vm/irgen/llvmgen dormant research modules | **Fixed (round 3)** — see the round-3 table below. |
| multi_binary cross_keys in master_index (HIGH) | **Fixed (round 3)** — cross keys are no longer serialized (they are the fragment encryption keys; anyone holding the index could decrypt every share). Derivation is now symmetric, so the ring key for the last binary matches. Round-trip verified. |
| FUNC_NET DNS TXT keying / transforms checksum wiring / smell inventory | **Fixed (round 4)** — FUNC_NET's success and failure branches both returned 32 zero bytes; a valid response now returns the 32-byte key from the response body. `CodeChecksumInjector` rewritten (see round 4). Smell inventory filed as `docs/SMELL-INVENTORY.md`. |

Regression tests: `tests/test_audit_round2.py` (18 tests) + `tests/test_audit_fixes.py` (round 1) + `tests/test_audit_round3.py` (19 tests) + `tests/test_bitslice.py` (24,576 exhaustive cases) + `tests/test_audit_round2_vm.py` (11 tests).

## Round 3 (2026-11-13, later the same day)

Every item below was reproduced before the fix and re-checked after it.

| Finding | Status |
|---|---|
| `irgen/bitslice.py` `_bitwise_sub_ir` returned `[0]` (one bit) | **Fixed** — returns the full two's-complement result. |
| `_bitwise_mul_ir` ignored `b_bits` (computed `a * (2**n - 1)`) | **Fixed** — each shifted copy is gated by `b[i]`. |
| `_bitwise_cmp_lt_ir` compared the wrong way and lost the first differing bit | **Fixed** — sign bits decide when they differ; the magnitude chain latches the first bit where `b` has the 1 while all higher bits are equal. Exhaustive 6-bit test: 24,576 cases. |
| `shl`/`shr` by a non-constant silently became a no-op | **Fixed** — the instruction is left intact instead of being replaced by a wrong constant shift. |
| `llvmgen/passes.py` `sub` substitution computed `a - b - 1` | **Fixed** — `a + (~b + 1)`. |
| `llvmgen/lower.py` GEP `ptr_type` looked up `lstrip("%")` against a `%`-keyed dict | **Fixed** — every GEP base was typed `i32`. |
| `llvmgen/integrity.py` CRC of the IR text compared against a runtime memory region, never called | **Fixed** — the module text is embedded as a blob, the check CRCs that blob, and `@llvm.global_ctors` runs it at startup. Verified: clean build exits 3, tampered blob exits 255. |
| `vm` encoder wrote type-tagged operands, both interpreters read raw bytes | **Fixed** — the wire format carries no type tags; widths come from the opcode. Compile → encode → interpret now returns the expected value. |
| `vm/ephemeral_isa.remap_bytecode` consumed the rest of the stream after CALL/RET | **Fixed** — fixed per-opcode widths (CALL 4, RET 0, FUSED_CMP_JMP 9). |
| `vm/__init__.py` C dispatch ignored the XOR key | **Fixed** — `VM_DISPATCH_KEY` is emitted and applied; generated C compiles clean. |
| `vm/__main__.py` `with os.open(...)` (raw fd is not a context manager) | **Fixed** — explicit `os.open`/`os.write`/`os.fsync`/`os.close`. |
| `irgen/jit_template.py` zero-key default and silent key padding | **Fixed** — `--key` is required and must be 32 bytes; `encrypt_template` rejects short keys. |
| `irgen/microjit.py` shuffled RSP/RBP, rewrote SIB/RIP-relative `rm`, inserted REX bytes mid-stream, inserted NOPs inside instructions | **Fixed** — stack pointers pinned, SIB/RIP-relative operands skipped, instruction length never changes, NOPs land only on instruction boundaries. |
| `irgen/watermark.py` P0 blocks contained arithmetic (every bit decoded as 1), watermark block was its own successor, `ret` carried a type operand | **Fixed** — round-trip verified: `ABCD` embeds and detects as `abcd`. |
| `irgen/port_entangle.py` epilogue appended outside the function, hex integer literals, prologue before the entry label | **Fixed** — epilogue lands before the terminator, prologue after the first block label, packed seed emitted in decimal. `llc` accepts the output. |
| `irgen/tee_partition.py`, `fragmentation.py`, `rop_compiler.py` used salted `hash()` | **Fixed** — stable BLAKE2b ids. |
| `irgen/class_specializer.py` shuffled definitions past their uses | **Fixed** — only runs of independent instructions are reordered. |
| `irgen/variant_pool.py` renamed builtins and left parameters unbound | **Fixed** — only bound names are renamed, parameters are renamed at `arg` and at every use; the renamed function still runs. |
| `irgen/fragmentation.py` coordinator XORed indices and dropped most calls | **Fixed** — the permuted sequence is used as-is; every fragment is called. |
| `irgen/chaff_circuits.py` rotate emitted a shift by the full width | **Fixed** — complement is `(0 - s) & mask`. |
| `irgen/rop_compiler.py` stub parked the cookie in RSI instead of pushing it | **Fixed** — `mov rax, imm64; push rax`. |
| `scripts/fragment/micro_fragment.py` wiped a copy, `assert` under `-O` | **Fixed** — decrypts into a `bytearray`, zeroes it in `finally`, length mismatch returns an error. |
| `scripts/conflicts/known_conflicts.py` 14 `REQUIRES` entries encoded backwards | **Fixed** — converted to `INCOMPATIBLE`. This was aborting every build that used `--skip-llvmgen` or `--skip-irgen` with a blocking conflict. |
| `scripts/runtime/challenge_response.py` lock checked on the success path | **Fixed** — see above. |
| `scripts/distributed/multi_binary.py` asymmetric cross keys, keys serialized into the index | **Fixed** — symmetric derivation, keys not serialized. |
| `obfuscator/core/sources.py` FUNC_NET returned zeros on success | **Fixed** — returns the 32-byte key from a valid response. |


## Round 4 (2026-11-13, last open items)

| Finding | Status |
|---|---|
| `transforms.CodeChecksumInjector` hashed `ast.unparse(node)` at transform time and compared it against `inspect.getsource(f)` at runtime | **Fixed** — the two can never agree: the transform runs before the string/identifier passes, so the body it hashes is not the body that ships, and `ast.unparse` normalises whitespace and quoting that `getsource` returns verbatim. Every function of every build that enabled the transform would have raised `integrity check failed`. The guard now baselines each module-level function's **code object** at import and compares identity, which is exact and independent of formatting. |
| The emitted `_nx_verify()` was never called | **Fixed** — every target calls it before doing any work. A replaced function never runs its own guard, so each target verifies all the others; that is the only arrangement in which the check can fire. |
| Target names were string literals, so `SymbolRenamer` could not rewrite them | **Fixed** — the target tuple holds `Name` nodes and the baseline keys off `__name__`, so the two stay in step whatever the renamer produces. Confirmed by a real `--fast` build: both variants PASS / VALID / MATCH, and the artifact prints `5`, `hi bob`, `9` and exits 0. |
| Methods and closures were recorded as targets | **Fixed** — only direct children of the module body are targeted; a method is not a module global and a `def` inside `if`/`try` may never execute. |
| The guard displaced function docstrings | **Fixed** — it is inserted after the docstring, so `__doc__` survives. |

Regression tests: `tests/test_audit_round3.py::test_code_checksums_*` (5 tests — no false positive, replacement detected, survives `SymbolRenamer`, methods/closures skipped, docstrings preserved).

The swallowed-exception inventory is filed as `docs/SMELL-INVENTORY.md`. It is a reading aid, not a defect list: each entry is a deliberate best-effort path, and the file records which ones are load-bearing.

Two tests encoded the pre-fix contracts and were updated with the fixes:

- `tests/test_crypto_fallback.py::TestFallbackHonesty::test_simulated_no_crypto_libs_selects_xor_blob` asserted that a missing AES backend silently produced the XOR stream. That is the M2 hazard, so the test now asserts `SystemExit` on the default path and reaches XOR only through `use_aes_ctr=False`.
- `tests/test_opcount_truth.py::test_no_bare_141_claim_in_code` rejects the bare digits `141` in source and docs. Three audit-doc line-number references and one hex literal tripped it; the references now name the symbol instead of the line, which also stops them rotting.

## Round 5 (2026-11-13, verification pass on the fixes themselves)

The verification pass found defects in the round-1/2 fixes. All are fixed and
covered by regression tests.

| Finding | Status |
|---|---|
| `phase_confidence` mixed a `_skipped` dict into the intervals map, so any metric with <2 samples crashed `format_intervals_report`/`phase_confidence` | **Fixed** — `compute_all_intervals_with_skips` returns `(intervals, skipped)`; the report and JSON carry `skipped` separately. Tests: `test_confidence.py::test_single_sample_is_reported_separately_not_mixed_in`, `::test_phase_confidence_survives_a_single_sample`. |
| `dataflow` encoded non-linear `AugAssign` (`*=`, `//=`, `%=`, `**=`, bitwise) and silently produced wrong values | **Fixed** — variables with a non-Add/Sub AugAssign are left plaintext; `+=`/`-=` still encode. Tests: `test_dataflow_split.py::test_affine_leaves_non_linear_augassign_plaintext`, `::test_affine_still_encodes_linear_augassign`. |
| Helpers prepended at `body[0]` broke `from __future__ import ...` (SyntaxError) and module docstrings in adaptive/provenance/dataflow/replay-poison/timing/fingerprint transforms | **Fixed** — `obfuscator/core/ast_prologue.py` inserts after the docstring and all future imports; all six transforms use it. Tests: `test_ast_prologue.py` (12 tests). |
| Adaptive homoglyph renaming renamed external attributes/keywords (`json.dumps(default=...)`, `obj.data`) | **Fixed** — only local method names are renamed as attributes, and keyword args only for direct calls to local functions. Tests: `test_ast_prologue.py::test_adaptive_leaves_external_*`, `::test_adaptive_renames_local_*`. |
| Adaptive string encoding wrapped `match` pattern literals, turning value patterns into class patterns | **Fixed** — pattern constants are skipped. Test: `::test_adaptive_does_not_encode_match_pattern_literals`. |
| `ast_to_smt` mapped string/bytes/None constants and `In`/`Is` to 0/`==`, proving false equivalences; `if` without else crashed on `prev_output=None` | **Fixed** — unsupported constants/comparisons raise `_SmtUnsupported`; single-branch `if` without a prior value declines; the else-only branch uses an ITE. Tests: `test_audit_round2.py::test_ast_to_smt_declines_string_constants`, `::test_ast_to_smt_declines_if_without_prior_output`. |
| `_verify_download_zip` returned False but both callers ignored it and extracted | **Fixed** — refusal paths raise `ValueError`; callers also check the return. Tests: `test_download_zip_gate.py` (4 tests). |
| `phase12_history_bound` still wrote `chain_secret` plaintext to `build/history_bound_state.json` | **Fixed** — `<withheld>`. Test: `test_audit_round2.py::test_research_sidecars_withhold_key_material`. |
| `reorder_pack.randbelow(n>65536)` computed `limit=0` and hung forever | **Fixed** — general k-byte rejection sampling. Tests: `test_reorder_pack.py::test_randbelow_handles_large_n`, `::test_randbelow_still_covers_small_n`. |
| `builder._passed` used the per-test schema against the report generator's summary schema, so an all-pass summary reported NOT ALL PASSED | **Fixed** — `_normalize_test_results` normalizes both shapes. Tests: `test_artifact_passed.py` (5 tests). |
| `SymbolRenamer` used a global parameter set for `nonlocal`, so a sibling function's parameter caused `no binding for nonlocal`; `BogusExceptionHandler`'s `ast.walk` import check missed a class-nested import | **Fixed** — per-scope parameter stack; direct-body import check. Tests: `test_audit_round2.py::test_nonlocal_is_not_confused_by_a_sibling_parameter`, `::test_nonlocal_renaming_stays_consistent`. |
| `llm_resilient` wrapped the function docstring in the guard, so `__doc__` became None | **Fixed** — the docstring stays the first statement. Test: `test_audit_round2.py::test_llm_resilient_preserves_function_docstrings`. |
| `save_token` preserved a pre-created 0644 `.tmp` mode (predictable sibling) | **Fixed** — `tempfile.mkstemp` + `fchmod` + `os.replace`. Test: `test_audit_fixes.py::test_save_token_writes_0600`. |
| `vm_correctness` computed `hmac_tag` but did not export or verify it | **Fixed** — `to_certificate_dict` carries `opcode`/`hmac_tag`; `verify_certificate_dict` recomputes in constant time. Test: `test_vm_correctness.py::test_certificate_hmac_detects_tamper`. |
| `watermark_survivability._check_watermark_preserved` returned True for `unknown` | **Fixed** — only `sat` counts as survived. |
| `llm_api._estimate_from_static` claimed a marker but returned none | **Fixed** — `_source: "static_estimate"`; report averages skip non-numeric values. Test: `test_benchmark.py::TestLLMEvaluator::test_static_fallback_is_marked`. |
| `proof_carrying.verify_certificate` declared constant inputs (`BitVecVal` -> numeral), so valid constant certs verified False | **Fixed** — only valid SMT symbols are declared. Test: `test_audit_round2.py::test_proof_carrying_constant_input_still_verifies`. |
| `ir_to_smt` returned a vacuous `BoolVal(True)` for multi-block CFGs | **Fixed** — raises `_SmtUnsupported`; callers record a decline. Test: `test_audit_round2.py::test_ir_to_smt_declines_multi_block_cfg`. |
| `irgen/compile.py` dropped `assert`/`raise`, dropped `while...else`, and compared the previous boolean in chained comparisons | **Fixed** — `assert` branches to an unreachable trap, `raise` is unreachable, `while...else` has a real else edge, chains compare the previous comparator and AND the results. Tests: `test_irgen_semantics.py` (5 tests). |
| `llvmgen/lower.py` emitted `lshr` for Python `>>` and a bare `sdiv` for Python `//` | **Fixed** — `ashr` and a floor-division adjustment sequence (verified with `llc`). Tests: `test_native_lowering.py::test_floordiv_lowers_to_the_floor_adjustment_sequence`, `::test_shr_is_emitted_not_dropped`. |
| `llvmgen/integrity.py` inserted the check between `target datalayout` and `target triple`, so the module did not assemble | **Fixed** — insert after the module preamble; `llc` verified. Test: `test_llvmgen_integrity.py` (2 tests). |
| `irgen/watermark.py` CLI `embed` passed two args to a one-arg `ir_module_to_text`; `load_ir` replaced every instruction with a NOP, so detection always failed; the dead block's `ret` lost its type operand | **Fixed** — CLI writes the returned text, `load_ir` preserves opcodes/branch labels, `ret` carries `i32`. Test: `test_watermark.py::TestCLI::test_irgen_watermark_cli_embed_detect`. |
| `vm/bytecode_compiler._materialize` used salted `hash()` for string constants | **Fixed** — BLAKE2b. Test: `test_audit_round2_vm.py::test_string_constant_encoding_is_deterministic`. |
| `challenge_response` could not agree on a secret across parties | **Fixed** — optional `shared_secret` derivation. Tests: `test_challenge_response.py` (3 tests). |
| `multi_binary` serialized `cross_keys` into the index | **Fixed** — keys are not serialized. Test: `test_multi_binary.py::test_cross_keys_are_not_serialized`. |
| `encrypt` keystream embedding | **Fixed** — the stub now reads a 32-byte runtime key from a 0600 sidecar (`<output>.key`), XORs it into the embedded keystream, and exits(1) if the sidecar is missing. Legacy no-key mode remains for tests. Tests: `test_encrypt.py::test_keyed_stub_executes_and_decrypts`, `::test_encrypt_binary_fails_closed_without_the_key_file`. |
| `irgen/jit_template` integrity hash covers metadata, not the payload | **Fixed** — the hash covers `metadata + payload`; short keys are rejected (`test_jit_template.py`). |


# ==== ARCHIVED DOCUMENT: `FLAG_AUDIT.md` ====

## CLI Flag Audit

**Generated:** 2026-11-10 from the live parsers (`scripts/build.py` and
`obfuscator/core/pipeline.py`). **Status:** historical inventory; the current
machine-checked parser surface is [`CLI.md`](CLI.md). The 2026-11-27 farm-repo
cleanup change added `--keep-farm-repo` and made `--public` a deprecated legacy
alias because disposable farm repositories are deleted by default. **Audited:**
2026-11-12 every flag was re-verified against its code path (see
"Implementation audit" below).

`Parser` says which entry point accepts the option. `both` means both do, but
not necessarily with the same behaviour; see the cross-pipeline table in
[`SECURITY_FEATURES.md`](SECURITY_FEATURES.md). `Default` is the parser default,
not the effective value after the opt-level ladder resolves. When a flag is
accepted by both parsers and their defaults differ, the table shows the
`build.py` default; the loader default is in the cross-pipeline table.
`Objective` is the primary security objective; a flag may serve more than one.

### Unified flags (the only interface since 2026-11-12)

Two one-flag namespaces replace the per-knob spelling. Sub-options land on
the parser destinations the consumers read (obfuscator/core/pipeline.py
`apply_unified_specs`). The former per-knob spellings were **removed** on
2026-11-12 — they are no longer accepted, and tests reject them
(`tests/test_unified_flags.py::test_removed_legacy_spellings_are_rejected`).
The tables below are the pre-consolidation inventory (2026-11-10); entries
for the removed spellings are historical.

| Unified flag | Sub-options | Replaces (removed) |
|---|---|---|
| `--web3` | `rpc=URL` `explorer=URL` `contract=ADDR` `shards=URL1,URL2` `deploy` `deploy-rpc=URL` | contract/rpc/shards/auto-deploy/deploy-rpc/explorer |
| `--licence` | `token=FILE` `env-only` `bootstrap-encrypted` `chain` | the four licence-prefixed spellings |
| `--access` | `hwid=STR` `hwid-lock` `lock-hwid=STR` `trial=7d` `expire=DATE` `bind-mac` `one-shot` `kod` `hostguard` `driver-check` `name-gate` `rename-internal` `allow-countries=…` `block-countries=…` `allow-regions=…` `block-regions=…` `webhook=URL` `net-url=URL` | the 18 per-knob access-gate spellings (hwid, trial, expire, kod, hostguard, hwid-lock, driver-check, name-gate, rename-internal, lock-hwid, bind-mac, one-shot, allow/block-countries, allow/block-regions, webhook, net-url) |

`scripts/build.py` keeps its own copies of several loader-only names so its
refusal message ("this pipeline emits no hybrid loader") still reaches the
operator; those are refused there, not functional, and are not the interface.

**Default-on change (2026-11-12):** the split-bootstrap key (Shamir n=3,k=2
threshold + fragmented decoder) is now ON in every loader build. The enable
flag was removed; `--no-split-bootstrap` is the opt-out — the same shape as
`--section-split`/`--no-section-split`. Verified with a complete-security
build: the artefact builds and runs with the split bootstrap.

**Deception/provenance merged into the counter-REA gate (2026-11-12).** The
25 per-knob deception flags (poison-*, provenance-*, honey-functions,
decoy-apis/count, llm-resilient(+depth,vars), attention-poison,
reasoning-traps/trap-depth, storyline-count, multi-agent-deception,
manipulation-detector, prompt-resistance, red-team(+output), self-critique,
false-confidence-audit) were **removed** from `scripts/build.py`. One gate
replaces them: `--anti-rea-level {stealth,balanced,maximum}` (default
**maximum**, ON), `--no-anti-rea` to disable everything, and one exclusion
list `--exclude-rea poison,honey,decoy,attention,traps,storyline,
llm-resilient,red-team,self-critique,manipulation,prompt,false-confidence,
multi-agent`. `_apply_rea_shields` computes the removed destinations before
any phase reads them, so the phases are unchanged. Note: with maximum as the
default, every native build now emits the deception layers (poison, honey
functions, decoys, traps) and runs the red-team/self-critique reports; use
`--exclude-rea` for any layer you do not want.

The licence identity gate is `--licence … chain` (signed ERC-721
verification); the `--web3` sub-options drive the *other* Web3 machinery
(runtime `eth_call` licence check, Shamir key-shard fetch, contract
deployment) and are not the licence gate. Cloudflare worker deployment
(`--cf-token` / `--cf-account`) and network auth (`--net-url`) stay
separate: they belong to the `auth` command's subsystem, not the Ethereum
licence/Web3 path.

Four true alias flags were also **removed** (no behaviour lost — the
canonical flag keeps everything, including the Item-126 hybrid demo):
poison-all → `--provenance-poison`, gpu → `--gpu-execution`,
cpu-gpu-hybrid → `--gpu-hybrid`, advanced-protection (formerly `--advanced protection`; the advanced protection surface was consolidated away in 2026-12 — advanced protection is on by default, disable with `--exclude advanced-protection`).

### Namespace flags — the whole CLI in four more flags (2026-11-12)

The report and research phases no longer have one flag each. They are named
entries of two namespaces, and every removed flag's old spelling is rejected:

| Namespace | What it does | Examples |
|---|---|---|
| `--verify NAME…` | run report/verification phases | `--verify reality-score security-gates proof-coverage`<br>`--verify all confidence-level=0.99` |
| `--research NAME…` | run experimental phases that write `build/` sidecars | `--research cfg-mutation code-genome tee`<br>`--research fragment fragment-size=12` |
| `--skip STAGE…` | skip build stages | `--skip llvmgen extras generate-payload-h` |
| `--exclude FAMILY…` | skip shield families | `--exclude rea` (all), `--exclude rea.cognitive rea.bio` |

The names are the old flag names without the leading `--`; `--verify all` /
`--research all` run everything. `key=value` entries tune a phase
(`--verify gate-threshold=0.8`, `--research tee-type=sgx`). Both CLIs accept the
same `--exclude` syntax: `rea`, `rea.poison`, `rea.honey`, `rea.decoy`,
`rea.attention`, `rea.traps`, `rea.storyline`, `rea.llm-resilient`,
`rea.red-team`, `rea.self-critique`, `rea.manipulation`, `rea.prompt`,
`rea.false-confidence`, `rea.multi-agent`, `rea.adversarial` (native build);
`rea`, `rea.cognitive`, `rea.compliance`, `rea.bio` (loader build).

**Result:** `scripts/build.py` went from **243 options to 30**, the loader CLI
from **74 to 30**; the distinct union is **50 — half the 100 target**. Every
removed destination still exists (defaulted by the namespace appliers), so
phase code is unchanged. The six positive transform flags were removed because
they already default ON; their `--no-` opt-outs remain. Advanced protection is
**default-on** (disable with `--exclude advanced-protection`); adversarial
injection folded into the counter-REA gate as the `adversarial` family.
Packaging is `--package` (pytoc, pyinstaller, cross=, native, compile, cloud,
layers=, zips=, stego, portable) and the opt-in passes are `--transforms`
(data, data-level=, function-intent, speculation, struct, struct-level=,
seed=). `--validate fail` replaces the old abort flag, `--licence salt=`
replaces `--customer-salt`, and `--access vm-threshold=` replaces
`--vm-threshold`.

### False-security fixes (2026-11-12)

Three flags were accepted but did nothing at run time; all three now do what
their help text claimed:

- **`--block-countries` / `--block-regions`: now enforced.** The values were
  substituted into the loader but the `Geofence` class only accepted
  allow-lists. The class now takes and enforces blocked lists (tests:
  `tests/test_geofence_blocked.py`).
- **`--expire`: now enforced.** The date was embedded into `VAR_EXP_DATE` and
  read by nothing. The boot sequence now compares the wall clock to the date
  and follows the sibling-gate pattern: hash-chain divergence in signal mode,
  exit 137 under `--strict-detections`.

### Security by default — what is already on, and what stays opt-in

Verified against the code paths (2026-11-12), not just parser defaults:

**Already on in every normal build — no change needed:**

- The six canonical AST transforms (`--cfg-flatten`, `--mba-subs`,
  `--opaque-predicates`, `--fragment-strings`, `--unicode-ids`,
  `--bogus-exceptions`): ON in `scripts/build.py` (default True), hardcoded ON
  on the pipeline `build` path, and kept ON for O1+ by the `--opt-level` ladder.
- Counter-REA shields (`--anti-rea`): ON by default; `--no-anti-rea` is the
  opt-out.
- Sectioned payload sealing (`--section-split`): ON by default.
- Strict detections (`--strict-detections`, i.e. NOT `--fast`): ON by default;
  `--fast` is its opt-out twin and prints a reduced-posture warning.
- Audit-hook plant detector, frozen-stdlib snapshot gate, stdlib function-audit
  gate: all planted/armed by default; `--no-audit-hook-plant`, `--no-snapshot`,
  `--no-stdlib-audit` are the opt-outs.
- Post-build verification suite (PHASE 3): runs on every pipeline build unless
  `--one-shot` skips it, and fails the build on real output divergence.

**Deliberately opt-in — flipping them on would break correct use:**

- Access gates (`--hwid`, `--hwid-lock`, `--trial`, `--kod`, `--hostguard`,
  `--name-gate`, `--lock-hwid`, `--bind-mac`): machine binding and
  kill-on-detect cannot be universal defaults — they would break portability
  and kill legitimate runs on false positives. Without the flag the emitted
  gate is explicitly DISABLED.
- Geofence (`--allow/block-countries/regions`) and `--expire`: network- and
  clock-dependent checks, opt-in by nature.
- Licence binding (`--licence token=…`): requires an issued token per
  customer; it is a capability, not a global switch.
- Split-bootstrap key: **now default-on** (2026-11-12); `--no-split-bootstrap`
  is the opt-out. It was opt-in until a complete-security build verified the
  split key + fragmented decoder runs.

**Net:** the audit found no protection that was default-off and safe to flip
on; the gaps were flags that did nothing (fixed above) and one inert
`--crypto-binding` suspicion that the code disproved (it is build-time only,
but it does run).

### Implementation audit (2026-11-12)

Every flag destination in the tables below was re-verified against the code
paths — consumers traced through `args.<dest>` / `getattr(args, …)` reads,
config-dict copies followed one hop, and build/ JSON outputs checked for a
reader. Coverage: 327 flag destinations across both parsers.

| Status | Count | Meaning |
|---|---|---|
| ACTIVE | 226 | consumed; changes the artefact, runtime behaviour, or an operator-readable report |
| PARTIAL | 54 | consumed on one path only (native/hybrid, loader-only) or only when its parent flag is set — parameters, not dead flags |
| REDUNDANT | 7 | alias of another flag (same dest or identical branch); all 4 true aliases **removed 2026-11-12**, the 3 opt-out twins remain |
| INERT | 40 | consumed but lands only in build/ JSON nothing reads back, or a demo/simulation with no artefact effect |
| DEAD | 0 | parsed but never consumed |

**REDUNDANT aliases — all 4 true aliases REMOVED 2026-11-12** (the canonical
flag keeps every behaviour): poison-all (→ `--provenance-poison`), gpu (→
`--gpu-execution`), cpu-gpu-hybrid (→ `--gpu-hybrid`, including the Item-126
demo the alias alone triggered), advanced-protection (→ `--advanced protection`). The
remaining 3 of the 7 "redundant" pairs are normal argparse opt-out twins,
not aliases, and stay: `--no-anti-rea` (twin of `--anti-rea`),
`--no-generate-payload-h` (twin of `--generate-payload-h`), `--fast`
(opt-out twin of `--strict-detections`).

**INERT flags (40).** Each runs a build-time phase that writes a `build/`
JSON or a demo that never reaches the artefact. All are marked
`**Inert.**`/`**Metadata-only.**` in the generated CLI reference. The list:

`--cfg-mutation` · `--cfg-mutation-variants` · `--class-dispatch` ·
`--class-dispatch-count` · `--ssa-mutation` · `--state-isa` ·
`--state-isa-history-len` · `--temporal-keys` · `--temporal-window` ·
`--per-exec-recompile` · `--self-healing` · `--oram` · `--poly-engine` ·
`--flow-entangle` · `--remote-unlock` · `--remote-unlock-ttl` ·
`--attestation` · `--challenge-response` · `--dist-attestation` ·
`--dist-attestation-nodes` · `--dist-diversity-nodes` ·
`--dist-diversity-rotation` · `--dist-diversity-variants` ·
`--distributed-mode` · `--distributed-vm` · `--cross-process` · `--fragment` ·
`--fragment-functions` · `--fragment-size` · `--fragment-migration` ·
`--micro-fragment` · `--micro-fragment-size` · `--microjit` · `--multi-host` ·
`--multi-host-count` · `--payload-dispersal` · `--dispersal-slices` ·
`--recovery-prevention` · `--recovery-prevention-nodes` · `--rolling-keys` ·
`--ephemeral-isa`

Two earlier "inert" suspicions were disproved by the code and corrected:
`--crypto-binding` (build-time fragment validation, ACTIVE on its path) and
`--self-healing` stayed inert.

**Decision on the INERT set:** they are research/simulation phases kept for
compatibility and documentation honesty, not removed — deleting them would
discard recorded research machinery (`docs/FLAG_AUDIT.md` history and the
bench tests under `tests/bench_*` cover several). None provides runtime
security; none is enabled by default; each is labelled at the point a reader
actually looks: the generated reference table.

**PARTIAL flags worth knowing about (54):** most are parameters of a parent
flag (`--decoy-api-count` needs `--decoy-apis`, `--genome-generations` needs
`--code-genome`, …) and `scripts/build.py` already warns when a parameter is
set without its parent ("dangling use"). The loader-only ones
(`--hwid`, `--trial`, `--kod`, `--hostguard`, `--hwid-lock`,
`--split-bootstrap`, `--vm-threshold`, `--customer-salt`, `--no-snapshot`,
`--no-stdlib-audit`, `--no-audit-hook-plant`, …) are refused or warned on the
`scripts/build.py` native path with a pointer to
`python3 -m obfuscator.core.pipeline build`, the only entry point that emits
the loader that implements them.

**The verification / assurance set (67 report flags) is real machinery:** all
but their parameter flags are ACTIVE report generators
(`phase_assumptions`, `phase_reality`, `phase_security_gates`, …) with bench
tests under `tests/bench_*`; they write operator-readable reports and several
feed each other (`evidence_ledger` → release-confidence/self-critique;
`security_gates` → reality score). They are assurance tooling, not runtime
protections, and correctly cost nothing at artefact run time.



### Counter-REA / deception (31)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--adaptive-adversarial` | build.py | `` | Counter-REA / deception |
| `--adversarial-level` | build.py | `3` | Counter-REA / deception |
| `--anti-rea` | loader | `True` | Counter-REA / deception |
| `--anti-rea-level` | loader | `'balanced'` | Counter-REA / deception |
| `--attention-poison` | build.py | `0` | Counter-REA / deception |
| `--decoy-api-count` | build.py | `5` | Counter-REA / deception |
| `--decoy-apis` | build.py | `` | Counter-REA / deception |
| `--exclude-rea` | loader | `False` | Counter-REA / deception |
| `--exclude-rea-cognitive` | loader | `False` | Counter-REA / deception |
| `--exclude-rea-compliance` | loader | `False` | Counter-REA / deception |
| `--false-confidence-audit` | build.py | `` | Counter-REA / deception |
| `--honey-functions` | build.py | `0` | Counter-REA / deception |
| `--llm-resilient` | build.py | `` | Counter-REA / deception |
| `--llm-resilient-depth` | build.py | `15` | Counter-REA / deception |
| `--llm-resilient-vars` | build.py | `50` | Counter-REA / deception |
| `--manipulation-detector` | build.py | `` | Counter-REA / deception |
| `--multi-agent-deception` | build.py | `` | Counter-REA / deception |
| `--no-anti-rea` | loader | `` | Counter-REA / deception |
| `--poison-all` | build.py | `` | Counter-REA / deception |
| `--poison-apis` | build.py | `` | Counter-REA / deception |
| `--poison-call-graph` | build.py | `` | Counter-REA / deception |
| `--poison-imports` | build.py | `` | Counter-REA / deception |
| `--poison-paths` | build.py | `` | Counter-REA / deception |
| `--poison-protocols` | build.py | `` | Counter-REA / deception |
| `--prompt-resistance` | build.py | `` | Counter-REA / deception |
| `--reasoning-traps` | build.py | `` | Counter-REA / deception |
| `--red-team` | build.py | `` | Counter-REA / deception |
| `--red-team-output` | build.py | `'build/redteam'` | Counter-REA / deception |
| `--self-critique` | build.py | `` | Counter-REA / deception |
| `--storyline-count` | build.py | `3` | Counter-REA / deception |
| `--trap-depth` | build.py | `5` | Counter-REA / deception |

### Cryptographic / key handling (2)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--flow-entangle` | build.py | `` | Cryptographic / key handling |
| `--sign-key-env` | build.py | `''` | Cryptographic / key handling |

### Fragmentation / execution (30)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--cross-process` | build.py | `` | Fragmentation / execution |
| `--dispersal-slices` | build.py | `3` | Fragmentation / execution |
| `--dist-diversity` | build.py | `` | Fragmentation / execution |
| `--dist-diversity-nodes` | build.py | `4` | Fragmentation / execution |
| `--dist-diversity-rotation` | build.py | `3600.0` | Fragmentation / execution |
| `--dist-diversity-variants` | build.py | `8` | Fragmentation / execution |
| `--distributed-mode` | build.py | `'simulation'` | Fragmentation / execution |
| `--distributed-vm` | build.py | `` | Fragmentation / execution |
| `--ephemeral-isa` | build.py | `` | Fragmentation / execution |
| `--fragment` | build.py | `` | Fragmentation / execution |
| `--fragment-functions` | build.py | `` | Fragmentation / execution |
| `--fragment-migration` | build.py | `` | Fragmentation / execution |
| `--fragment-size` | build.py | `5` | Fragmentation / execution |
| `--micro-fragment` | build.py | `` | Fragmentation / execution |
| `--micro-fragment-size` | build.py | `64` | Fragmentation / execution |
| `--microjit` | build.py | `` | Fragmentation / execution |
| `--multi-binary` | build.py | `` | Fragmentation / execution |
| `--multi-binary-num` | build.py | `4` | Fragmentation / execution |
| `--multi-host` | build.py | `` | Fragmentation / execution |
| `--multi-host-count` | build.py | `3` | Fragmentation / execution |
| `--payload-dispersal` | build.py | `` | Fragmentation / execution |
| `--recovery-prevention` | build.py | `` | Fragmentation / execution |
| `--recovery-prevention-nodes` | build.py | `5` | Fragmentation / execution |
| `--rop` | build.py | `` | Fragmentation / execution |
| `--section-count` | loader | `4` | Fragmentation / execution |
| `--section-split` | loader | `True` | Fragmentation / execution |
| `--skip` | build.py | stage names (space-separated: conflict, obfuscate, irgen, llvmgen, encrypt, relay, extras, generate-payload-h) | Fragmentation / execution |
| `--simd-vm` | build.py | `` | Fragmentation / execution |

| `--split-bootstrap` | both | `False` | Fragmentation / execution |
| `--vm-threshold` | both | `50.0` | Fragmentation / execution |

### Inert / metadata-only (11)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--cfg-mutation` | build.py | `` | Inert / metadata-only |
| `--class-dispatch` | build.py | `` | Inert / metadata-only |
| `--class-dispatch-count` | build.py | `4` | Inert / metadata-only |
| `--crypto-binding` | build.py | `` | Inert / metadata-only |
| `--per-exec-recompile` | build.py | `` | Inert / metadata-only |
| `--self-healing` | build.py | `` | Inert / metadata-only |
| `--ssa-mutation` | build.py | `` | Inert / metadata-only |
| `--state-isa` | build.py | `` | Inert / metadata-only |
| `--state-isa-history-len` | build.py | `8` | Inert / metadata-only |
| `--temporal-keys` | build.py | `` | Inert / metadata-only |
| `--temporal-window` | build.py | `60.0` | Inert / metadata-only |

### Licensing / access gates (31)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--allow-countries` | loader | `` | Licensing / access gates |
| `--allow-regions` | loader | `` | Licensing / access gates |
| `--auto-deploy` | loader | `` | Licensing / access gates |
| `--bind-mac` | loader | `` | Licensing / access gates |
| `--block-countries` | loader | `` | Licensing / access gates |
| `--block-regions` | loader | `` | Licensing / access gates |
| `--cf-account` | loader | `` | Licensing / access gates |
| `--cf-token` | loader | `` | Licensing / access gates |
| `--contract` | loader | `` | Licensing / access gates |
| `--customer-salt` | both | `''` | Licensing / access gates |
| `--deploy-rpc` | loader | `` | Licensing / access gates |
| `--expire` | loader | `` | Licensing / access gates |
| `--explorer` | loader | `` | Licensing / access gates |
| `--hostguard` | both | `False` | Licensing / access gates |
| `--hwid` | both | `''` | Licensing / access gates |
| `--hwid-lock` | both | `False` | Licensing / access gates |
| `--kod` | both | `False` | Licensing / access gates |
| `--licence-bootstrap-encrypted` | loader | `False` | Licensing / access gates |
| `--licence-chain` | loader | `False` | Licensing / access gates |
| `--licence-env-only` | loader | `False` | Licensing / access gates |
| `--licence-token` | loader | `''` | Licensing / access gates |
| `--lock-hwid` | loader | `''` | Licensing / access gates |
| `--name-gate` | both | `False` | Licensing / access gates |
| `--net-url` | loader | `` | Licensing / access gates |
| `--one-shot` | loader | `` | Licensing / access gates |
| `--private-key` | loader | `` | Licensing / access gates |
| `--remote-unlock` | build.py | `` | Licensing / access gates |
| `--remote-unlock-ttl` | build.py | `30.0` | Licensing / access gates |
| `--rename-internal` | both | `False` | Licensing / access gates |
| `--rpc` | loader | `` | Licensing / access gates |
| `--shards` | loader | `` | Licensing / access gates |
| `--token-file` | loader | `` | Licensing / access gates |
| `--trial` | both | `''` | Licensing / access gates |
| `--webhook` | loader | `` | Licensing / access gates |

### Operational / reporting (33)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--advanced-protection-only` | build.py | `` | Operational / reporting |
| `--artifacts-output` | build.py | `'build/artifacts'` | Operational / reporting |
| `--bind` | loader | `` | Operational / reporting |
| `--coverage-output` | build.py | `None` | Operational / reporting |
| `--diversity-dir` | build.py | `'build/variants'` | Operational / reporting |
| `--diversity-report` | build.py | `` | Operational / reporting |
| `--eval-summary` | build.py | `` | Operational / reporting |
| `--evaluate` | build.py | `` | Operational / reporting |
| `--exclude-android` | loader | `` | Operational / reporting |
| `--force-output` | build.py | `False` | Operational / reporting |
| `--help` | loader | `<expr>` | Operational / reporting |
| `--include-original` | build.py | `` | Operational / reporting |
| `--knowledge-graph-output` | build.py | `None` | Operational / reporting |
| `--no-section-split` | loader | `` | Operational / reporting |
| `--output` | both | `` | Operational / reporting |
| `--payload` | both | `` | Operational / reporting |
| `--pin-structure` | loader | `` | Operational / reporting |
| `--public` | loader | `` | Operational / reporting |
| `--python` | loader | `<expr>` | Operational / reporting |
| `--resume` | loader | `` | Operational / reporting |
| `--silent-fallback` | build.py | `` | Operational / reporting |






| `--tls-ca-bundle` | loader | `` | Operational / reporting |
| `--tor` | loader | `` | Operational / reporting |
| `--tor-proxy` | loader | `None` | Operational / reporting |
| `--update-baseline` | build.py | `` | Operational / reporting |
| `--verification-bundle-output` | build.py | `None` | Operational / reporting |
| `--version` | build.py | `` | Operational / reporting |

### Packaging / native (20)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--auto` | loader | `` | Packaging / native |
| `--compile` | loader | `` | Packaging / native |
| `--cross` | build.py | `` | Packaging / native |
| `--debug-dump-raw` | loader | `False` | Packaging / native |
| `--generate-payload-h` | build.py | `True` | Packaging / native |
| `--layers` | loader | `` | Packaging / native |
| `--native` | loader | `` | Packaging / native |
| `--native-only` | loader | `` | Packaging / native |
| `--no-generate-payload-h` | build.py | `` | Packaging / native |
| ~~`--advanced protection-extras`~~ | retired | `` | never existed in the parser; audit-doc drift |
| `--platform` | loader | `'auto'` | Packaging / native |
| `--portable` | loader | `False` | Packaging / native |
| `--pyinstaller-spec` | build.py | `` | Packaging / native |
| `--python-dll` | build.py | `` | Packaging / native |
| `--pytoc` | build.py | `` | Packaging / native |
| `--pytoc-out` | build.py | `''` | Packaging / native |
| `--rust-exe` | build.py | `` | Packaging / native |
| `--skip-cloud` | loader | `` | Packaging / native |
| `--stego` | loader | `` | Packaging / native |
| `--zips` | loader | `` | Packaging / native |

### Research / experimental (42)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--adaptive` | build.py | `` | Research / experimental |
| `--adaptive-classifier-loop` | build.py | `` | Research / experimental |
| `--adversarial-bench` | build.py | `` | Research / experimental |
| `--adversarial-bench-count` | build.py | `20` | Research / experimental |
| `--adversarial-loop` | build.py | `` | Research / experimental |
| `--ai-guided-diversity` | build.py | `` | Research / experimental |
| `--apply-synthesis` | build.py | `` | Research / experimental |
| `--classify` | build.py | `` | Research / experimental |
| `--classify-features` | build.py | `` | Research / experimental |
| `--code-genome` | build.py | `` | Research / experimental |
| `--cpu-gpu-hybrid` | build.py | `` | Research / experimental |
| `--cpu-port` | build.py | `` | Research / experimental |
| `--deobfuscation-threshold` | build.py | `0.7` | Research / experimental |
| `--diversity` | build.py | `None` | Research / experimental |
| `--diversity-threshold` | build.py | `0.3` | Research / experimental |
| `--evolution-generations` | build.py | `3` | Research / experimental |
| `--evolution-iterations` | build.py | `1` | Research / experimental |
| `--exclude-rea-bio` | loader | `False` | Research / experimental |
| `--fhe-vm` | build.py | `` | Research / experimental |
| `--fhe-vm-functions` | build.py | `` | Research / experimental |
| `--generate-artifacts` | build.py | `` | Research / experimental |
| `--genome-generations` | build.py | `50` | Research / experimental |
| `--genome-population` | build.py | `30` | Research / experimental |
| `--gpu` | build.py | `` | Research / experimental |
| `--gpu-execution` | build.py | `` | Research / experimental |
| `--gpu-hybrid` | build.py | `` | Research / experimental |
| `--hpc` | build.py | `` | Research / experimental |
| `--hpc-key` | build.py | `` | Research / experimental |
| `--io-research` | build.py | `` | Research / experimental |
| `--io-research-functions` | build.py | `` | Research / experimental |
| `--kernel-assist` | build.py | `` | Research / experimental |
| `--kernel-assist-features` | build.py | `` | Research / experimental |
| `--oram` | build.py | `` | Research / experimental |
| `--sgx` | build.py | `` | Research / experimental |
| `--synthesis` | build.py | `` | Research / experimental |
| `--synthesis-max-overhead` | build.py | `50.0` | Research / experimental |
| `--synthesis-max-size` | build.py | `3.0` | Research / experimental |
| `--synthesis-output` | build.py | `None` | Research / experimental |
| `--synthesis-target-security` | build.py | `70.0` | Research / experimental |
| `--tee` | build.py | `` | Research / experimental |
| `--tee-type` | build.py | `'software'` | Research / experimental |
| `--uarch-diversity` | build.py | `` | Research / experimental |

### Runtime integrity / anti-tamper (16)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--attestation` | build.py | `` | Runtime integrity / anti-tamper |
| `--benchmark-integrity` | build.py | `` | Runtime integrity / anti-tamper |
| `--challenge-response` | build.py | `` | Runtime integrity / anti-tamper |
| `--claim-audit` | build.py | `` | Runtime integrity / anti-tamper |
| `--dist-attestation` | build.py | `` | Runtime integrity / anti-tamper |
| `--dist-attestation-nodes` | build.py | `5` | Runtime integrity / anti-tamper |
| `--driver-check` | both | `False` | Runtime integrity / anti-tamper |
| `--fast` | loader | `` | Runtime integrity / anti-tamper |
| `--history-bound-decryption` | build.py | `` | Runtime integrity / anti-tamper |
| `--invariant-engine` | build.py | `` | Runtime integrity / anti-tamper |
| `--no-audit-hook-plant` | both | `False` | Runtime integrity / anti-tamper |
| `--no-snapshot` | both | `False` | Runtime integrity / anti-tamper |
| `--no-stdlib-audit` | both | `False` | Runtime integrity / anti-tamper |
| `--rolling-keys` | build.py | `` | Runtime integrity / anti-tamper |
| `--self-audit` | build.py | `` | Runtime integrity / anti-tamper |
| `--strict-detections` | loader | `True` | Runtime integrity / anti-tamper |

### Static code obfuscation (30)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--advanced-protection` | build.py | `` | Static code obfuscation |
| `--adversarial-injection` | build.py | `` | Static code obfuscation |
| `--bogus-exceptions` | both | `True` | Static code obfuscation |
| `--build-id` | build.py | `''` | Static code obfuscation |
| `--cfg-flatten` | both | `True` | Static code obfuscation |
| `--cfg-mutation-variants` | build.py | `4` | Static code obfuscation |
| `--data-obf-level` | build.py | `3` | Static code obfuscation |
| `--data-obfuscation` | build.py | `` | Static code obfuscation |
| `--fragment-strings` | both | `True` | Static code obfuscation |
| `--function-intent` | build.py | `` | Static code obfuscation |
| `--lowering` | both | `''` | Static code obfuscation |
| `--mba-subs` | both | `True` | Static code obfuscation |
| `--no-bogus-exceptions` | build.py | `` | Static code obfuscation |
| `--no-cfg-flatten` | build.py | `` | Static code obfuscation |
| `--no-fragment-strings` | build.py | `` | Static code obfuscation |
| `--no-mba-subs` | build.py | `` | Static code obfuscation |
| `--no-opaque-predicates` | build.py | `` | Static code obfuscation |
| `--no-unicode-ids` | build.py | `` | Static code obfuscation |
| `--opaque-predicates` | both | `True` | Static code obfuscation |
| `--opt-level` | both | `4` | Static code obfuscation |
| ~~`--advanced protection`~~ | retired | `` | never existed in the parser; advanced protection is default-on |
| ~~`--advanced protection-only`~~ | retired | `` | never existed in the parser |
| `--poly-engine` | build.py | `` | Static code obfuscation |
| `--randomization-level` | build.py | `3` | Static code obfuscation |
| `--randomization-seed` | build.py | `None` | Static code obfuscation |
| `--seed` | build.py | `None` | Static code obfuscation |
| `--speculation-obfuscation` | build.py | `` | Static code obfuscation |
| `--ssa-variants` | build.py | `4` | Static code obfuscation |
| `--struct-randomization` | build.py | `` | Static code obfuscation |
| `--unicode-ids` | both | `True` | Static code obfuscation |

### Verification / assurance (67)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--analyst-time` | build.py | `` | Verification / assurance |
| `--assumptions-report` | build.py | `` | Verification / assurance |
| `--attack-corpus` | build.py | `` | Verification / assurance |
| `--attack-store` | build.py | `'build/attacks'` | Verification / assurance |
| `--attack-surface` | build.py | `` | Verification / assurance |
| `--verify drift-check` | build.py | `` | Verification / assurance |
| `--benchmark` | build.py | `` | Verification / assurance |
| `--benchmark-model` | build.py | `None` | Verification / assurance |
| `--benchmark-report` | build.py | `` | Verification / assurance |
| `--capture-attacks` | build.py | `` | Verification / assurance |
| `--confidence-interval` | build.py | `` | Verification / assurance |
| `--confidence-level` | build.py | `0.95` | Verification / assurance |
| `--context-saturation` | build.py | `` | Verification / assurance |
| `--cost-model` | build.py | `` | Verification / assurance |
| `--coverage-map` | build.py | `` | Verification / assurance |
| `--dependency-graph` | build.py | `` | Verification / assurance |
| `--diagnostic` | build.py | `False` | Verification / assurance |
| `--embed-proof` | build.py | `` | Verification / assurance |
| `--emit-certificates` | build.py | `` | Verification / assurance |
| `--evidence-completeness` | build.py | `` | Verification / assurance |
| `--evidence-ledger` | build.py | `` | Verification / assurance |
| `--feature-effectiveness` | build.py | `` | Verification / assurance |
| `--gate-threshold` | build.py | `None` | Verification / assurance |
| `--independent-audit` | build.py | `` | Verification / assurance |
| `--knowledge-base` | build.py | `` | Verification / assurance |
| `--knowledge-graph` | build.py | `` | Verification / assurance |
| `--longitudinal-tracking` | build.py | `` | Verification / assurance |
| `--max-cpu-overhead` | build.py | `20.0` | Verification / assurance |
| `--max-size-mult` | build.py | `3.0` | Verification / assurance |
| `--metrics` | build.py | `` | Verification / assurance |
| `--min-resilience` | build.py | `None` | Verification / assurance |
| `--min-security` | build.py | `0.5` | Verification / assurance |
| `--multi-tool` | build.py | `` | Verification / assurance |
| `--optimize` | build.py | `` | Verification / assurance |
| `--plaintext-exposure` | build.py | `` | Verification / assurance |
| `--proof-aware-optimizer` | build.py | `` | Verification / assurance |
| `--proof-carrying` | build.py | `` | Verification / assurance |
| `--proof-coverage` | build.py | `` | Verification / assurance |
| `--proof-soundness` | build.py | `` | Verification / assurance |
| `--protection-roi` | build.py | `` | Verification / assurance |
| `--prove-fragments` | build.py | `` | Verification / assurance |
| `--prove-vm` | build.py | `` | Verification / assurance |
| `--reachability-report` | build.py | `` | Verification / assurance |
| `--reality-score` | build.py | `` | Verification / assurance |
| `--release-confidence` | build.py | `` | Verification / assurance |
| `--replay-attacks` | build.py | `` | Verification / assurance |
| `--reproducibility-score` | build.py | `` | Verification / assurance |
| `--require-live-features` | build.py | `None` | Verification / assurance |
| `--retirement-report` | build.py | `` | Verification / assurance |
| `--runtime-truth` | build.py | `` | Verification / assurance |
| `--security-debt` | build.py | `` | Verification / assurance |
| `--security-gates` | build.py | `` | Verification / assurance |
| `--semantic-leakage` | build.py | `` | Verification / assurance |
| `--survivability` | build.py | `` | Verification / assurance |
| `--threat-coverage` | build.py | `` | Verification / assurance |
| `--trust-boundary` | build.py | `` | Verification / assurance |
| `--validate` | build.py | `` | Verification / assurance |
| `--validate-fail` | build.py | `` | Verification / assurance |
| `--verification-bundle` | build.py | `` | Verification / assurance |
| `--verification-diversity` | build.py | `` | Verification / assurance |
| `--verify-jit` | build.py | `` | Verification / assurance |
| `--verify-mba` | build.py | `` | Verification / assurance |
| `--verify-mutations` | build.py | `` | Verification / assurance |
| `--verify-preservation` | build.py | `` | Verification / assurance |
| `--verify-preservation-formal` | build.py | `` | Verification / assurance |
| `--zk-state` | build.py | `` | Verification / assurance |
| `--zk-state-config` | build.py | `` | Verification / assurance |

### Watermark / provenance (11)

| Flag | Parser | Default | Objective |
|---|---|---|---|
| `--dist-watermark` | build.py | `` | Watermark / provenance |
| `--dist-watermark-shares` | build.py | `5` | Watermark / provenance |
| `--fingerprint-model` | build.py | `'gpt'` | Watermark / provenance |
| `--llm-fingerprint` | build.py | `` | Watermark / provenance |
| `--poison-level` | build.py | `0` | Watermark / provenance |
| `--provenance-poison` | build.py | `` | Watermark / provenance |
| `--provenance-replace` | build.py | `` | Watermark / provenance |
| `--uarch-watermark` | build.py | `` | Watermark / provenance |
| `--verify-watermark` | build.py | `` | Watermark / provenance |
| `--verify-watermark-survivability` | build.py | `` | Watermark / provenance |
| `--watermark` | both | `None` | Watermark / provenance |

# ==== ARCHIVED DOCUMENT: `DEFAULTS_AUDIT.md` ====

## What is ON by default — measured, 2026-11-17

Every claim below was **measured** by building a payload and inspecting the
emitted artefact, not inferred from the flag definitions. Three builds were
compared: default (no flags), `--fast`, and `--package all` (max profile).

Payload: a small module with a class, two methods, a function, a string
API token, a bytes salt and a URL. All three builds produced a working
artefact (`AUDIT f3a53b0870bbcf1a`).

---

### 1. Protection layers: measured presence in the artefact

| layer | default | `--fast` | `--package all` | how it was measured |
|---|---|---|---|---|
| identity gate | **ON** | ON | ON | `[BLOCKED] identity` present |
| self-check (Merkle+HMAC) | **ON** | ON | ON | `_nx_self_check` + stamped `_NX_SELF_CK` |
| interpreter-integrity gate | **ON** | ON | ON | `interpreter-integrity` reason strings |
| section pack (sealed payload) | **ON** | ON | ON | `_NX_SECTION_PACK` non-empty |
| moving decryption | **ON** | ON | ON | `_nx_section_stream` helper + call |
| honeypayload (decoy pack) | **ON** | ON | ON | `_NX_HONEY_PACK` present |
| split bootstrap (Shamir) | **ON** | ON | ON | `_NX_SPLIT_BOOTSTRAP_ARMED = True` |
| strict detections (kill vs warn) | **ON** | **OFF** | ON | gate emits `if True:` vs `if False:` |
| expire gate | off | off | off | `_NX_EXP_DATE` absent |
| geo gate | off | off | off | `_NX_GEO` absent |
| one-shot | off | off | off | `_NX_ONE_SHOT` absent |
| hwid-lock | off | off | off | `_NX_HWID_LOCK = 'DISABLED'` |
| watermark | off | off | off | `_NX_WATERMARK_GATE = "DISABLED"` |
| trial gate | ON | ON | ON | `_NX_TRIAL_GATE` present (no-op without `trial=`) |

Plaintext secrets in the artefact: **0/3 in all three builds**. Payload
identifiers left in the artefact: **0/5 in all three builds**.

### 2. The C transformation layer

`scripts/c_transform.py` has seven transforms, **all default-on** when the
layer runs:

| transform | default |
|---|---|
| string encryption | ON |
| opaque predicates | ON |
| junk functions | ON |
| shuffle locals | ON |
| dead blocks (function outlining) | ON |
| **subset-sum opaque predicates (NP-hard)** | ON |
| **multi-round MBA substitution** | ON |

Measured on a real build: the log shows `C transform: [...]` — the layer
runs. It is reached from `build_local_cython`, which is the local native
path.

**Caveat (real):** the call is wrapped in `try/except` that prints
`C transform skipped: …` and *continues the build*. A failure degrades
silently to untransformed C. Verified the transforms themselves work
(`gcc -fsyntax-only -std=c99` passes, 3 subset-sum + 1 MBA applied on a
sample). The silent-skip is a fail-open worth tightening.

### 3. What needs a flag (and why)

| capability | flag | why not default |
|---|---|---|
| expiry | `--access expire=YYYY-MM-DD` | needs a date from the operator |
| geo-fence | `--access block-countries=…` | needs a policy from the operator |
| one-shot | `--access one-shot` | destructive: deletes the artefact |
| HWID lock | `--access hwid=… hwid-lock` | needs a machine id |
| trial | `--access trial=7d` | needs a duration |
| watermark | `--access watermark=…` | per-customer identifier |
| **keyless string sealing** | `--transforms string-key-env=NAME` | needs an env shard at build **and** run time |
| internal method rename | `obfuscate --rename-internal` | breaks execution in a full stack (measured) |
| cloud native compile | `--package native` | needs build-farm credentials |

### 4. Findings from this audit

#### 4.1 `--fast` works, and it is the only thing that weakens a gate

`--fast` flips the strict-detection gates from kill (`if True:`) to warn
(`if False:`). Everything else — identity gate, self-check, section pack,
moving decryption, honeypayload, split bootstrap — stays on. The artifact
is 292 bytes smaller and behaves identically on a clean host.

That is a reasonable design, but the `--help` text says "reduced-protection
profile", which undersells how much stays on and oversells how much turns
off. Worth rewording to name the one thing it changes.

#### 4.2 `--package all` does not put its artifacts where it says to ship

Measured: `--package all` writes `p_protected_Packed.py` and
`p_protected_Packed_Stego.py` (3.3 MB) into the **source directory**, while
`dist/` receives only the plain hybrid loader. The build then prints:

> Ship only `…/dist` — the source directory is a different trust boundary

So the stego and packed variants land in the directory the operator is told
not to ship. They do run correctly (verified: `AUDIT f3a53b0870bbcf1a`),
but they are easy to miss or to ship by accident from the wrong place.

#### 4.3 The C transform fails open

`except Exception: print("C transform skipped")` then continue. A broken
transform ships untransformed C with only a log line. Every other
default-on protection in this project fails **closed**; this one does not.

#### 4.4 Default string sealing ships its own key

Covered in the benchmark report (Part 4): the default inline-key mode lets
an analyst — including an LLM — call the shipped decoder. Measured 4/4
secrets recovered. `--transforms string-key-env=NAME` fixes it (0/4), but
it is opt-in because it needs an env shard at run time.

### 5. Recommended maximum-security command

```bash
NX_SEAL_SHARD=$(openssl rand -hex 32)        # keep this out of the artefact

python3 -m obfuscator.core.pipeline build payload.py \
    --skip-cloud --in-place \
    --package all \
    --transforms string-key-env=NX_SEAL_SHARD \
    --access expire=2027-01-01 \
    --access block-countries=RU,KP \
    --access hwid=<machine-id> hwid-lock \
    --access trial=30d \
    --licence token=licence.json
```

What that adds over the default: keyless string sealing, an expiry, a geo
policy, a machine lock, a trial window and token-bound key material. What
it keeps from the default: identity gate, self-check, interpreter gate,
section pack, moving decryption, honeypayload, split bootstrap, strict
detections, and the full C transform layer.

Do **not** add `--fast` for anything you care about: it is the one flag that
turns a kill into a warning.

### 6. Honest limits of this audit

* The marker checks are string presence in the emitted artefact. A marker
  present but unreachable would pass. The E2E tests
  (`test_identity_gate`, `test_access_gates_sectioned`,
  `test_payload_fidelity`) cover reachability for the gates they name.
* `--package native` (cloud Cython) was not exercised: it needs build-farm
  credentials. The local path (`build_local_cython`) was exercised and the
  C transform runs there.
* The C-transform fail-open was found by reading the call site; I did not
  force a transform failure end-to-end to watch it degrade.

# ==== ARCHIVED DOCUMENT: `rust_cfg_audit.md` ====

## Rust cfg() Audit

### runtime/src/

| File | cfg() | Purpose | Fallback? |
|------|-------|---------|-----------|
| decrypt.rs | `target_arch = "x86_64"` | x86-64 memory fence (`mfence`) after JIT code copy | ✅ No-op on other arch (asm! block not compiled) |
| timing.rs | `target_arch = "x86_64"` | `rdtsc()` via x86_64 intrinsic | ✅ Returns 0 on non-x86_64 |
| timing.rs | `not(target_arch = "x86_64")` | Stub rdtsc returning 0 | ✅ Primary path uses this fallback |
| port_entangle.rs | `target_arch = "x86_64"` | CPUID-based CPU generation detection (Intel/AMD family+model) | ✅ Returns `CpuGeneration::Unknown` |
| port_entangle.rs | `not(target_arch = "x86_64")` | Stub returning Unknown | ✅ Primary path uses this fallback |
| hpc_detect.rs | `target_arch = "x86_64"` | CPUID hypervisor bit check via inline asm | ✅ Returns `false` on non-x86_64 |
| hpc_detect.rs | `not(target_arch = "x86_64")` | Stub returning false | ✅ Primary path uses this fallback |
| hpc.rs | `target_arch = "x86_64"` | `read_pmc_raw()` via RDPMC instruction | ✅ Returns `Err("RDPMC not supported")` |
| hpc.rs | `not(target_arch = "x86_64")` | Stub returning Err | ✅ Primary path uses this fallback |
| hpc.rs | `target_arch = "x86_64"` | `read_pmc()` — perf_event_open wrapper | ✅ Returns Err on non-x86_64 |
| hpc.rs | `not(target_arch = "x86_64")` | Stub returning Err | ✅ Primary path uses this fallback |
| hpc.rs | `target_arch = "x86_64"` | `read_tsc()` via RDTSC intrinsic | ✅ Returns 0 on non-x86_64 |
| hpc.rs | `not(target_arch = "x86_64")` | Stub returning 0 | ✅ Primary path uses this fallback |
| hpc.rs | `target_arch = "x86_64"` | `PerfEventAttr` struct + `perf_event_open()` syscall wrapper | ✅ Functions return 0/Err on fallback |
| hpc.rs | `target_arch = "x86_64"` | `read_l2_cache_misses()` via perf_event_open | ✅ Returns 0 on non-x86_64 |
| hpc.rs | `target_arch = "x86_64"` | `read_branch_mispredictions()` via perf_event_open | ✅ Returns 0 on non-x86_64 |
| lib.rs | `target_os = "linux"` | `/proc/self/status` TracerPid anti-debug check | ✅ No-op: ignores config |
| lib.rs | `not(target_os = "linux")` | Stub no-op for anti-debug | ✅ Primary path uses this fallback |
| jit.rs | `target_arch = "x86_64"` | MFENCE after JIT code write (2 occurrences) | ✅ No-op on other arch |

### relay/src/

| File | cfg() | Purpose | Fallback? |
|------|-------|---------|-----------|
| lib.rs | `target_os = "linux"` | Guards `antidbg` module (Linux-specific ptrace, procfs) | ❌ Module only compiled on Linux; no module loaded on other OS |

> 2026-09-20: the `full-network` networking modules (`tunnel`,
> `cloudflare`, `dns`, `socks5` + their fuzz harnesses) were quarantined
> to `archive/relay_net/` (see its README); `lib.rs` no longer declares
> them and `Cargo.toml` dropped the network deps. `config_embed`
> (build.rs-embedded `runtime/manifest.json`) stays — it is launcher
> config, not networking.

### Notes

#### `full-network` feature in relay (retired 2026-09-20)
The `full-network` feature enables C2/networking modules (`tunnel`, `cloudflare`, `dns`, `socks5`, `config_embed`). Per ROADMAP Phase 7, these should be stripped from the native launcher build — the binary should be a pure launcher with no C2. This feature exists mainly for development/testing and should not be enabled in production builds.

#### `target_os = "linux"` in relay/src/lib.rs
The `antidbg` module uses Linux-specific interfaces (ptrace, `/proc/self/status`). On non-Linux targets, no anti-debug module is compiled. If cross-compilation targets are desired (e.g. Windows via MinGW), a platform-agnostic anti-debug module should be added.

# ==== ARCHIVED DOCUMENT: `SMELL-INVENTORY.md` ====

## Swallowed-exception inventory

Generated by walking the AST of every production module and recording
`except` handlers whose entire body is `pass`, `continue`, `return`, or a
bare constant. Vendored corpora (`scripts/transfer/corpus`), test fixtures,
`archive/`, and `ci-artifacts/` are excluded.

This is a reading aid, not a defect list. A swallowed exception is the
correct shape for a best-effort path (probing an optional tool, releasing a
lock, reading a file that may not exist). It is a defect only when the
swallow turns a *denial* into an *allowance*.

### Totals

| Metric | Count |
|---|---|
| Swallowed handlers | 727 |
| Files | 197 |
| `except Exception` / `BaseException` | 421 |
| Bare `except:` | 0 |

Handler bodies: `return` 348, `pass` 294, `continue` 85.

### Exception types

| Type | Count |
|---|---|
| `Exception` | 421 |
| `OSError` | 61 |
| `SyntaxError` | 43 |
| `(json.JSONDecodeError, OSError)` | 29 |
| `(ValueError, TypeError)` | 25 |
| `ImportError` | 20 |
| `ValueError` | 10 |
| `(IOError, OSError)` | 10 |
| `subprocess.TimeoutExpired` | 10 |
| `(FileNotFoundError, json.JSONDecodeError)` | 8 |
| `(UnicodeDecodeError, OSError)` | 7 |
| `FileNotFoundError` | 6 |
| `(TypeError, ValueError)` | 5 |
| `(OSError, ValueError)` | 5 |
| `(AttributeError, TypeError)` | 5 |
| `(subprocess.TimeoutExpired, FileNotFoundError, OSError)` | 5 |
| `(SyntaxError, OSError)` | 4 |
| `(ValueError, IndexError)` | 4 |
| `(json.JSONDecodeError, Exception)` | 4 |
| `AttributeError` | 3 |

### Files with the most swallowed handlers

| File | Count |
|---|---|
| `obfuscator/driver_blocklist.py` | 50 |
| `obfuscator/core/pipeline.py` | 46 |
| `obfuscator/core/utils.py` | 31 |
| `obfuscator/core/transforms.py` | 25 |
| `scripts/artifact_sign.py` | 22 |
| `obfuscator/secure_temp.py` | 15 |
| `obfuscator/trial_bind.py` | 14 |
| `obfuscator/macros.py` | 14 |
| `obfuscator/section_split.py` | 12 |
| `obfuscator/kill_ladder.py` | 12 |
| `obfuscator/stdlib_audit.py` | 12 |
| `scripts/evidence_completeness/scorer.py` | 12 |
| `obfuscator/frozen_snapshot.py` | 11 |
| `scripts/build.py` | 11 |
| `scripts/self_check/checker.py` | 11 |
| `scripts/evaluation/unified_report.py` | 10 |
| `scripts/kernel_assist/memory_guard.py` | 9 |
| `scripts/evaluation/survivability_probes.py` | 9 |
| `scripts/transfer/extended.py` | 8 |
| `obfuscator/core/sources.py` | 7 |
| `scripts/transfer/attack.py` | 7 |
| `scripts/kernel_assist/detector.py` | 7 |
| `scripts/stages/phase_confidence.py` | 7 |
| `scripts/evaluation/multi_tool.py` | 7 |
| `obfuscator/provenance.py` | 6 |
| `scripts/reality/scorer.py` | 6 |
| `scripts/lint/audit_commit_removals.py` | 6 |
| `obfuscator/adversarial.py` | 5 |
| `irgen/chaff_circuits.py` | 5 |
| `scripts/stages/phase_reality.py` | 5 |
| `scripts/stages/phase_pytoc.py` | 5 |
| `scripts/invariant_engine/engine.py` | 5 |
| `obfuscator/compress_contest.py` | 4 |
| `obfuscator/kernel_gen.py` | 4 |
| `obfuscator/audit_hook.py` | 4 |
| `scripts/transfer/artefact_gate.py` | 4 |
| `scripts/transfer/const_attack.py` | 4 |
| `scripts/fhe_vm/ir_adapter.py` | 4 |
| `scripts/io_research/ir_adapter.py` | 4 |
| `scripts/distributed/cross_process.py` | 4 |

### Security-relevant subset

Every swallowed handler inside a function whose name matches
`verif|check|valid|gate|auth|licen|integrit|armed|block|deny|allow|trust|
sign|tamper|lock|unlock|expire|trial|hwid|guard|safe` was read and classified.
The verdict-returning ones are fail-closed:

| Site | On error |
|---|---|
| `trial_bind.verify_token` | `return False` |
| `trial_bind.check_trial` | `return "tampered"` |
| `watermark_gate.verify_tag` | `return False` |
| `frozen_snapshot._check_snapshot_impl` | `return "tampered"` |
| `core/utils._verify_download_zip` | `return False`, and the archive is deleted |
| `artifact_sign.verify_ed25519_bytes` | `return False` (4 sites) |
| `artifact_sign.verify_artifact` | `return False` |
| `proofs/proof_carrying.verify_certificate` | `return False` |
| `artifacts/bundler.verify_bundle` | `{"valid": False, ...}` |
| `verification_bundle/bundler.verify_bundle` | `(False, [...])` |
| `proof_soundness/oracle.check_semantic_equivalence` | `return False` |
| `stdlib_audit.verify_audit` | `GATE_MISMATCH` on a hash mismatch; unresolvable targets are skipped by design |

The remaining sites are best-effort: lock release, optional-tool probes,
`sys.platform`-specific attribute reads, and evidence collectors that must
never raise into a build.

### Known load-bearing swallows

These are the ones where a change would be felt:

- `obfuscator/core/pipeline.py` — the per-file transform loop. A transform
  that raises on one file must not abort the build; the failure is counted
  and reported.
- `obfuscator/kill_ladder.py`, `stdlib_audit.py`, `frozen_snapshot.py` —
  gate *emission*. These were fail-open until round 1; the emission paths
  now raise `SystemExit` and the swallows that remain are inside the
  runtime snippets, where a raise would kill the artifact.
- `obfuscator/secure_temp.py` — cleanup on the error path. Swallowing here
  is what keeps the original exception visible.
- `obfuscator/driver_blocklist.py` — 50 handlers, all in evidence
  collection. The module is documented as never raising.
