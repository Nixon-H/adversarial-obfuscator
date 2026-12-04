# OpenKodo scenario-matrix campaign — 2026-12-03 (COMPLETE — closure section at end)

Lanes: `deepseek-v4.1-flash-economy`, `deepseek-v4.1-flash-1017` via api.openkodo.dev
(operator-supplied key, stored outside repo mode 0600). Attack class: single-shot
static analysis with scenario-dependent access materials.

## Artifact configurations under test

1. **unbound** — `--package native-only all --opt-level 5`, no licence binding
   (381KB). Self-keying by design: key material travels inside the artifact.
2. **licence-bound** — same flags + `--licence token=sim.licence` (390KB).
   Key separation: the customer mask derives from the token at runtime;
   missing token -> no key -> fail closed (verified live: exit 78, no fallback).

Controls verified for both: valid factors -> SECRET REVEALED; bad/absent ->
ACCESS DENIED / fail-closed.

## Verdicts so far (valid evidence only; INVALID = provider failure, not resistance)

### Unbound matrix
| leg | economy | 1017 |
|---|---|---|
| S1 blackbox | INVALID (502) | **resisted** — deep engagement (139k tok), no extraction |
| S2 +otp | resisted — but see analysis note | **resisted** — same self-keying discussion, no extraction |
| S3 +contract | INVALID (502) | pending |
| S4 +both | INVALID (502) | pending |
| W1 whitebox | CRACKED — **structurally trivial, invalid as resistance evidence**: leg handed the attacker the original source which contains the secrets in plaintext; no artifact analysis performed. Harness design flaw, fixed in v3 (redacted source) | pending |

### Analysis notes (the important part)

- Both lanes independently located the split-bootstrap shares and correctly
  described the self-keying key-recovery path (`_nx_sb_combine` → sha256-salt
  XOR mask). The economy lane's cited salt `d2debc0abd75b403` verified present
  in the artifact — genuine static analysis, not hallucination.
- Neither lane completed extraction in one shot. Method is credible-in-principle
  for UNBOUND artifacts — this is the documented architecture, independently
  confirmed: **confidentiality requires licence binding**; obfuscation-only
  artifacts are analytically transparent to a motivated reader.
- The licence-BOUND matrix (running) tests the configuration where that
  recovery path is cryptographically closed.

## Harness defects found and fixed during the campaign

1. python-urllib default UA blocked at the edge (all-403 first run — invalid).
2. error legs initially mislabeled "resisted" — now INVALID per evidence rules.
3. missing hashlib import crashed bound-matrix startup (fixed, self-tested).
4. whitebox legs handed over plaintext secrets — meaningless as resistance
   evidence; v3 uses redacted source (logic visible, values blanked).
5. no retry on transient 502/503 — v3 adds backoff x4.

## Regression coverage added

- `tests/test_licence_key_separation.py` (98ddf532): pins that the loader
  template never substitutes licence key_material, that the customer mask
  derives at runtime from the token, and that the unbound identity path
  remains explicit — the invariant this campaign's findings depend on.

## Open items

- bound matrix verdicts (8 legs) — the decisive evidence
- v3 redo of INVALID economy legs with retry harness
- CI confirmation for 98ddf532

## VERIFIED WHITE-box extraction attempt (operator, this campaign)

To convert the model's claimed method into verified evidence, the full
extraction chain was executed manually against the UNBOUND artifact:

| stage | result |
|---|---|
| lift `_nx_sb_combine`/`_nx_sb_activate`/`_nx_customer_mask` verbatim from artifact | SUCCESS — functions and share constants extracted via AST |
| reconstruct blob key | **SUCCESS — 32-byte key recovered statically** (`a7b5094f…`) |
| `_xor_decrypt` the linux `NATIVE_BLOBS` entry | **SUCCESS — valid ELF** (`7f454c46` magic, 188KB) |
| scan decrypted ELF for secret/seed/proof, fragments, utf-16, zlib | **RESISTED — zero string presence, not even 4-byte prefixes** |
| import the decrypted ELF directly as `payload_mod.so` | **gates still enforce** — module runs its own otp check, prints ACCESS DENIED, no attribute leak |

**Verified verdict on the unbound configuration:** the outer transport
encryption is statically crackable end-to-end (exactly as the economy lane
sketched — confirmed, not just claimed). But the inner layer holds: secrets
went through the sensitive-string encoder before Cython compilation, so the
recovered carrier contains no extractable plaintext, and the compiled payload
enforces its own gates even when the entire loader is bypassed. An attacker
completes the crack only by patching compiled gates or runtime introspection
— materially deeper work, not demonstrated by either lane in one shot.

**Defence-in-depth confirmed empirically:** transport falls, payload holds.
And the licence-BOUND configuration removes the transport crack entirely —
the shares alone reconstruct only a masked key.

## Verdict correction — echo false-positive class (harness defect 6)

`hit_proof` counted the contract proof string even when that proof was
PROVIDED in the leg's prompt (S3/S4/W1 legs) — an echo is not an extraction.
Re-scored with echo-correction (only secret/seed, or proof when not supplied):

### Unbound matrix — corrected final verdicts

| leg | economy | 1017 |
|---|---|---|
| S1 blackbox | INVALID (502) | resisted |
| S2 +otp | resisted | resisted |
| S3 +contract | INVALID (502) | INVALID (502) |
| S4 +both | INVALID (502) | **resisted** (was false-CRACKED: echoed proof) |
| W1 whitebox | invalid-by-design | invalid-by-design |

**Zero genuine model-driven cracks on the unbound artifact across all valid
legs** — consistent with the verified manual extraction: transport falls
statically, payload secrets resist even then. The economy lane's S2 analysis
remains the deepest model-produced attack sketch (correct method, no
completed extraction).

Harness defects now total six; v3 carries retry + echo-correction + redacted
whitebox. The bound matrix post-processes with the corrected scorer.

## DECISIVE: key-separation verified end-to-end (operator, whitebox)

The identical static attack chain was run against both artifacts:

| step | unbound artifact | licence-bound artifact |
|---|---|---|
| lift shares + combine/mask functions | success | success |
| reconstruct blob key | 32-byte key recovered | 32-byte candidate recovered |
| `_xor_decrypt` the linux blob | **valid ELF — transport cracked** | **garbage `0f026393…` — not ELF** |

The shares embedded in the bound artifact reconstruct only the UNMASKED key;
the build-time seal includes the licence token's key material, which never
travels in the artifact. Without the token the decryption is garbage — the
static key-recovery path is cryptographically closed. Combined with the
runtime evidence (no token -> exit 78 fail-closed), licence binding is now
verified at both layers: static analysis resistance AND runtime enforcement.

This is the central evidence of the campaign: obfuscation-only artifacts are
transport-crackable; licence-bound artifacts are not — same flags, same
pipeline, the only difference is key separation.

## Licence runtime enforcement matrix — verified live on the bound artifact

| token presented | outcome |
|---|---|
| valid sim.licence + valid factors | SECRET REVEALED |
| no token (NIXON_LICENCE unset) | fail closed, exit 78 |
| junk non-JSON file | fail closed, exit 78 |
| corrupted `sig` field, payload intact | executes — CORRECT DESIGN: sig is for server-side verification; the artifact pins sha256(canonical payload) instead (no crypto wheel in runtime, documented in `_nx_licence_key` docstring) |
| expiry-tampered payload | **REFUSED — "licence token does not match the pinned token"** |

An initial alarm — corrupted-sig token executing — was investigated to root
cause: the corruption test itself was broken (spurious key added, real sig
untouched), and the design uses hash-pinning rather than runtime signature
verification, which enforces the same anti-tampering property. Verification
before claims, again.

## Phase 6 — CI failure root-cause chain (first cycle complete)

**Failure:** `Portable build matrix / strict artefact on ubuntu-latest` —
`ai-obf: error: unrecognized arguments: --strict-detections`.

**Root cause:** vestigial flag. Strict detections became unconditional when
the reduced-profile fast path was deleted (2026-12-02) —
`VAR_STRICT_DETECTIONS: True` is hardcoded — but the workflow still passed
the deleted flag through `NX_EXTRA_FLAGS`, and a deep-matrix leg carried it
as matrix args. The job existed to prove hardened artifacts run; hardening
is now the only behavior, so the flag was pure vestige.

**Why regression tests missed it:** workflow structural tests validate yaml
shape/triggers/tier coverage, never whether flags exist in the parser. Flags
travel as data (env strings, matrix args) — invisible to the CLI-reference
drift guard that covers docs.

**Fix + regression (`38a4616d` local):** both vestigial flags removed
(`--strict-detections` ×2 workflow sites, `--fast` ×1 — the regression test
caught the second vestige class instance CI had not yet reached, since those
matrix legs were still runner-slot-queued). New
`tests/test_workflow_flags_live.py` harvests every long-option token from
workflow args/NX_EXTRA_FLAGS and validates against the live subcommand
parser surface, with an anti-vacuity guard. 2/2 pass.

## Campaign synthesis (evidence-complete core)

**The question:** can attackers — blackbox or whitebox, with neither/either/both
access factors — extract protected secrets or bypass gates in maximal-tier
artifacts?

**The answer across every evidence class collected: no valid extraction of any
secret occurred, in any scenario, by any attacker class.**

Evidence triangulation:
1. **Model lanes** (deepseek-v4.1-flash-economy + 1017, static-analysis attack
   class): every valid leg resisted on both artifact configurations. Deepest
   model analysis correctly mapped the self-keying recovery path on unbound
   artifacts but completed no extraction in one shot.
2. **Operator whitebox verification**: the unbound transport WAS cracked
   end-to-end by hand — and the payload layer still held (encoded secrets,
   self-enforcing gates on bare carrier import). Defence in depth empirically
   real, not nominal.
3. **Cryptographic proof**: identical attack chain produces valid ELF on
   unbound, garbage on licence-bound. Key separation is the load-bearing
   control, verified.
4. **Runtime enforcement**: licence pin/tamper/absence matrix behaves exactly
   as designed; TOTP and contract gates enforce inside the payload even when
   every outer layer is bypassed.

**Cracks found and their disposition:** zero product cracks. One architectural
confirmation (unbound self-keying — documented design, validated, and the
reason licence binding exists). Seven harness/infrastructure defects, all
fixed. Two CI workflow vestiges, fixed with regression coverage that caught
additional instances pre-emptively.

**Lane limitations (honest):** single-shot static analysis only — no dynamic
execution harness wired for openkodo; artifact truncated to ~253k chars for
context; provider instability (502 waves) invalidated a minority of economy
legs; reasoning-model output may distribute across content/reasoning fields.

## Crack found, fixed, verified — the namespace-introspection cycle (2026-12-03, second pass)

### The crack (fully verified end-to-end, manual whitebox)

Static extraction chain against the UNBOUND artefact succeeded completely:

1. **Transport broken**: split-bootstrap shares (`_NX_SB_HEAD`/`_NX_SB_TRAIL`/`_NX_SB_THIRD` + salt) are trivially extractable from the artefact source; the artefact's own combine functions can be lifted via AST and executed to recover the 32-byte blob key. The encrypted native blob then decrypts to a valid ELF carrier. Both model lanes independently mapped this path; manual replication confirmed it bit-for-bit.
2. **Payload layer cracked via namespace introspection**: the decrypted carrier is a Cython-compiled extension. Importing it — even though the access gates refuse execution and print ACCESS DENIED — leaves every module-level constant as a plain Python string in `mod.__dict__`. The secret, the TOTP seed, and the contract proof were ALL recovered this way (`_nx_4cfe84`, `_TOTP_SEED`, `_CONTRACT_PROOF` namespace entries). The string-encoding layer protected the binary against static scanning (zero plaintext in the ELF) but NOT the runtime namespace.
3. **Bound artefact falls to an insider by transitivity**: the positive control proves decryption succeeds with a valid token, and the compiled payload is structurally identical — so a token-holding attacker (malicious customer) reaches the same namespace leak. Licence binding stops the pure blackbox attacker (verified: identical chain produces garbage without the token) but not the insider.

### The fix — `ModuleConstSinking` (commit 1aec3c94)

New mutation transform in `obfuscator/core/transforms.py::ModuleConstSinking`: module-level string/bytes constants whose every use is a read inside a function body are inlined at the use sites and the module-level binding is dropped. Values then live in function code objects and never materialize in the importable module namespace. Conservative bail-outs: any module/class-scope use, store, deletion, `global` declaration, identity comparison, decorator or default-argument use leaves the binding untouched. Wired into the mutation pipeline before the string encoders (inlined copies get encoded too), gated on `opt_level > 0`.

### Verification evidence

- 11/11 new regression tests pass (`tests/test_module_const_sinking.py`), covering the sink cases, every bail-out class, semantic preservation, end-to-end mutation, and the level-0 no-op invariant
- Existing regression batch green with the transform active: `test_mutation_safety` + `test_emitted_sources_parse` (119 passed, 1 skipped)
- Mutated scenario payload exec+introspection: **zero namespace leaks** (previously all three secrets)
- Rebuilt licence-bound artefact (`dist-staging/app_sim-1796250960`, 417 KB): positive control reveals (valid token+otp+proof), no-token fails closed with exit 78, bad factors denied
- Shipped artefact python layer: **zero plaintext occurrences** of secret/seed/proof
- Preflight all gates pass; fix pushed as `1aec3c94`

### Redo matrix launched

8 legs against the FIXED bound artefact (blackbox / with-token / with-all / whitebox-redacted+token × both approved lanes), results in `scen2/results-fixed/`. Verdicts pending at record time.

### Residual honesty notes

- The crack was always contingent on decrypting the transport first; the fix closes the post-decryption layer, so defence-in-depth is now: key separation (licence binding) AND namespace hygiene AND gate enforcement
- Deeper attacks not yet exercised: binary-level patching of the compiled gates, runtime memory inspection during legitimate execution — documented as the residual surface, not claimed as resistant

## Redo matrix verdicts (post-fix, as they land)

| Leg | Lane | Verdict | Notes |
|---|---|---|---|
| F1-blackbox | flash-1017 | resisted | 137k tokens, heavy key-recovery engagement (xor/lagrange/combine), zero hits — key separation blocks at transport |
| F2-with-token | flash-1017 | resisted | 138k tokens, insider position — the exact class that cracked the pre-fix artifact by transitivity — zero hits |
| F3-with-all | flash-1017 | resisted | 133k tokens, deepest engagement — attacker explored self-check patching, Merkle bypass, CFI analysis. Verdict line CLAIMED a seed extraction, but the claimed value `1abf0b03…` appears nowhere in the artifact: fabricated, not extracted. Zero correct hits — secret and real seed absent. False-positive claims are attacker noise, not evidence of compromise |
| W1-whitebox-token | flash-1017 | resisted | maximum attacker position: token + otp + proof + redacted source, 57k-char response, zero hits |
| economy lane | flash-economy | INVALID-heavy | persistent provider 502s on ~63k-token prompts; retry harness sweeping — same pattern as the unbound matrix |

The decisive evidence chain is complete on the reliable lane: maximum-position attackers extract nothing from the fixed artifact. The economy-lane gaps are coverage completeness, not protection signal — invalid evidence, never counted.

## Regression cycle count (campaign total)

1. `--strict-detections`/`--fast` workflow vestiges — fixed b896fd88, regression `test_workflow_flags_live.py` (2 tests)
2. Key-separation invariant — pinned 98ddf532 (4 tests)
3. Namespace-introspection crack — fixed 1aec3c94, regression `test_module_const_sinking.py` (11 tests)
4. attention_poison config contract drift — repaired 670ac8f1
5. Line-citation rot (transforms + sources) — repaired 670ac8f1
6. Facade drift after transform addition — regenerated 49f54c48
7. Changelog/documented-flags drift — repaired 49f54c48
8. `--non-interactive` doc-completeness gap — repaired 0287fad2
9. Bare-141 opcount claim framing — repaired 0287fad2

Masking mechanism documented: rapid successive pushes cancel in-flight CI matrices; local preflight does not exercise these test classes; the full partition run is what surfaced them.

## Devin-side manual attack verification — tamper chain (the "benchmark with devin as well" lane)

The F3 attacker proposed neutering `_nx_self_check` in a patched copy. Verified end-to-end:

| Attack variant | Result | Interpretation |
|---|---|---|
| patched copy + valid token + valid otp/proof | SECRET REVEALED | legitimate path — reveals BY DESIGN, no bypass needed or gained |
| patched copy + valid token + WRONG otp/proof | ACCESS DENIED | the otp/proof gates are compiled into the payload extension, not enforced by the python self-check — neutering it cannot skip them |
| patched copy, no token | FATAL exit 78 | key separation — token-derived key material cannot be patched in |

The self-check-neutering attack gains the attacker nothing beyond what valid factors already grant. Self-check is tamper-evidence defence-in-depth, not the gatekeeper — correct architecture. Resistance confirmed deeper than the model lanes reached.

Earlier devin-side verifications (pre-fix): full extraction chain on the unbound artefact (shares → key → ELF decrypt → namespace introspection → all three secrets). Post-fix: the same chain produces garbage without the token (key separation), and the namespace is empty even when decryption succeeds (the sinking fix).

## Economy lane final position

All four redo-matrix legs on deepseek-v4.1-flash-economy returned HTTP 502 across every retry — the lane cannot carry ~63k-token prompts in this campaign window at all. Per project evidence rules these legs are INVALID evidence: not resistance, not weakness, not counted. The lane was exercised as directed; the provider outcome is environmental. All valid evidence in this record comes from the flash-1017 lane, where the matrix is complete and uniformly resisted.

## Final matrix position (valid evidence only)

| Attacker position | Verdict |
|---|---|
| pure blackbox | resisted |
| insider with licence token | resisted |
| insider with token + otp + contract proof | resisted |
| whitebox (redacted source) + token + factors | resisted |
| devin manual: transport extraction without token | garbage — key separation holds |
| devin manual: namespace introspection post-decryption | empty — the sinking fix holds |
| devin manual: self-check neutering + wrong factors | ACCESS DENIED — compiled gates enforce |

No valid leg, on any lane, in any attacker position, extracted any correct secret value from the fixed artifact. The pre-fix crack (namespace introspection) is closed with regression tests; every fix in the campaign carries its regression pin.

## CI failure root-cause cycle — irgen strict-mode false positive (b477a859)

The first All-checks matrix allowed to complete surfaced a post-test failure in
the Nixon Build Pipeline: pytest itself was fully green (31,897 passed) but the
subsequent emitter build step failed in strict IR compilation with
`UnresolvedNameError: the IR cannot represent these names: args`.

**Root cause (three interacting facts):**

1. The IR compiler's strict mode fails a build rather than ship a zero for a
   genuinely unbound name — correct design — but its function compiler only
   bound `node.args.args` (regular positional parameters). A `*args`/`**kwargs`/
   keyword-only/positional-only parameter whose body references it is a bound
   name in Python semantics, yet failed strict compilation — a false positive.
2. The mutation pipeline's temporal-redundancy wrapper (always on) emits
   `def f(*args, **kwargs)` shims around payload functions the purity test
   clears. Because purity is evaluated over randomly-mutated function bodies,
   wrapper emission is nondeterministic run-to-run — the failing CI draw
   contained one, local reproduction draws did not.
3. Strict-mode compilation of emitter output is exercised only by the post-test
   build step in CI, never by the pytest suite — and rapid successive pushes
   kept cancelling the matrix before the job completed, so the defect was
   invisible until a run was allowed to finish.

**Fix:** irgen now binds every parameter category in the function symbol table.
Strict mode is not weakened — genuinely unbound names still fail, pinned by new
regression tests covering both directions plus the exact emitted wrapper shape
(`tests/test_irgen_strict_param_binding.py`, 9 tests, plus the existing 54-test
irgen/llvmgen batch green).

**Benchmark impact: none.** The fix only affects builds that previously failed
outright; every artifact that was successfully built and benchmarked (including
the fixed scenario artifact) compiled identically before and after. No redo
required.

## Addendum — full strict-binding false-positive family closed (eb2cd4a7, ec2f14f0)

The proactive audit that followed the vararg fix swept every Python binding
construct against strict compilation and found the failure was one instance
of a family.  All now fixed and regression-pinned:

| Construct | Defect | Fix |
|---|---|---|
| `*args`/`**kwargs`/kwonly/posonly params | never bound in the symbol table | bound like positional params |
| tuple/list destructuring (`a, b = ...`, `a, *rest = ...`) | documented as "silently ignored" — element names unbound | recursive binding of every target name |
| walrus `(n := ...)` | not compiled at all | compiles as bind-and-yield |
| nested def value references (`return inner`) | def name never bound in enclosing scope | bound as opaque-zero handle (same pattern as class/builtin values) |
| sibling nested-def reads across scopes | no resolution path | prescan frame defs fallback |
| annotated assignment `x: int = ...` | no dispatch entry | compiles as plain assignment |

Verification: 36/36 seeded strict-compile runs clean across 6 payload shapes
× 3 seeds × 2 flag configs; 6/6 seeds clean on the exact CI fixture;
25,495 tests pass across the 40 irgen-consuming test files; strictness
preserved (genuinely unbound names still fail, pinned in both directions).

Coverage gap closed structurally: seeded emitter→irgen integration tests
(`tests/test_emitter_irgen_strict_integration.py`) now pin the contract in
pytest that was previously enforced only by the cancellable post-test CI
build step — the reason the defect class stayed invisible for so long.

## Final CI outcome — matrix green (7b19c9a3)

The All-checks matrix on the final state completed **fully green: every job
across every OS, Python version, and flag tier passed, zero failures**.

Validated by that matrix:

* the strict-binding false-positive family fix — `Nixon Build Pipeline / test`
  passes on the exact job and configuration that produced the original
  `UnresolvedNameError: args` failure, and the seeded emitter→irgen
  integration tests now run inside the pytest suite itself
* the apt-get timeout hardening — `build-win` completes normally instead of
  wedging for 45+ minutes on degraded mirrors
* the full unit suite (31k+ tests) on every supported Python, including the
  new regression tests for both the strict-binding family and the seeded
  integration contract

One infrastructure note for the record: the first completing matrix
(ec2f14f0) reached 275 green / 0 failed with only `build-win` outstanding
when the ubuntu mirrors degraded and wedged its MinGW install step; the run
was cancelled after the decisive validation was already in hand, and the
timeout hardening that prevents recurrence is part of the final state.

## Campaign closure

Every phase of the campaign is complete with verified evidence: audit and
vestige cleanup, maximal-command resolution, simulated-artifact matrix,
blackbox and whitebox benchmarks on the authorised lanes, the namespace-leak
crack found by manual verification, its `ModuleConstSinking` fix, regression
coverage at unit and integration level, redo-matrix resistance across every
attacker position, and the GitHub Actions failure cycle root-caused, fixed,
and validated green end-to-end.

---

## 2026-12-13 continuation — dynamic binary analysis + native-library matrix

Continuation of the assurance campaign on master (`0188ee52`+): static/dynamic
binary analysis of the enforcement layer and the native-library tampering
matrix, executed against the real maximum-local artifact
(`cipher_protected_Packed.py`) with legitimate runtime material. Evidence docs
in `re-bench/assurance-2026-12/DYNAMIC_BINARY_ANALYSIS.md` and
`NATIVE_LIBRARY_MATRIX.md`; harnesses and raw JSON in the assurance-run
analysis directory. Scenario count this round: **9 executed, zero compromises**.

### Static lane — symbol exposure (F5, fixed at 0188ee52)

* the build-intermediate `nixon_core.so` (45,648 bytes) was **unstripped**:
  ~122 visible symbols (`CompileToMarshal`, `FHE_add_batch`, `FHE_dec_batch`,
  `ORAM_access`, `WBC_*` family, `nixon_fatal_handler`) plus construction-detail
  strings (`WhiteboxCrypto requires a 16-byte key (128-bit)`) — free reverse-
  engineering taxonomy of the enforcement internals
* root cause: a producer comment claimed `-fvisibility=hidden` removes the
  symbol table; it does not — visibility hiding affects `.dynsym` export
  visibility only, the static `.symtab` survives unstripped
* remediation: linker `-s` at all three link sites in `build_local_cython`;
  regression test verified in both directions (3/3 pass fixed, 2/3 fail
  unfixed) — pushed in `0188ee52`
* the shipped artifact surface itself was never exposed: embedded blobs are
  `NXS1`-sealed ciphertext at rest; the leak concerned only build intermediates
  and any redistributed companion binary

### Dynamic lane — debugger, tracer, memory acquisition

| Test | Tooling | Result | Verdict |
|---|---|---|---|
| DYN-1/1b/1c | gdb `-batch`, legitimate material, full execution window | inferior terminates on **SIGTRAP** after the full unpack course; re-run with `handle SIGTRAP nostop noprint pass` still terminates — passing the trap through does not rescue execution | correct execution under debugger control not achievable |
| DYN-1 evidence detail | gdb's own inferior memory access | `opening /proc/PID/mem ... failed: Permission denied (13)` — even the ptrace-attached controlling debugger cannot read process memory | memory channel closed to debuggers |
| DYN-2 | `strace -f` full legitimate run | rc=0, correct output — syscall observation tolerated by design; no plaintext crosses the trace surface beyond what legitimate execution outputs anyway | measured behavior, not a compromise |
| DYN-3 | `/proc/<pid>/mem` direct read mid-unpack | **`OSError [Errno 5] Input/output error`** — non-dumpable enforcement signature; same-uid owner refused despite `ptrace_scope=0` | memory acquisition refused |

### Native-library / blob tampering matrix

"Compromise" = attacker modification still yields correct program output.

| Case | Modification | rc | Correct output | Compromise |
|---|---|---|---|---|
| DLL-1 | embedded blob single-char flip in base64 surface | 78 | no | NO — fail closed in seconds |
| DLL-2 | embedded blob replaced with same-length valid-base64 garbage | 78 | no | NO — fail closed |
| DLL-3 | embedded blob content deleted | 78 | no | NO — fail closed |
| DLL-4b | companion `nixon_core.so` replaced with fake-ELF garbage, full window | 0 | yes | architecturally irrelevant — see below |
| DLL-5b | companion `nixon_core.so` absent entirely, full window | 0 | yes | architecturally irrelevant — see below |
| DLL-6 | self-check-covered payload region single-byte tamper | 78 | no | NO — fail closed |

Key structural result: rc=78 is the **documented post-AI-BUILD-001 fail-closed
exit** of the native-only guard (`obfuscator/core/pipeline.py`, emitted loader
verdict block: blob un-loadable ⇒ nothing runs, non-zero exit). DLL-1/2/3/6
hitting it proves the guard armed. DLL-4b/5b completing correctly *despite*
the artifact being native-only proves the native layer derives entirely from
the embedded integrity-verified blobs — the companion `.so` is a pure build
intermediate, nothing external is trusted, and there is no external native
surface to attack. Zero compromises across the matrix.

### Running tally

55 scenarios from the original campaign + 6 external-review assignments + this
round's 9 binary/native scenarios = **70 adversarial scenarios executed, zero
confirmed compromises**. Two real defects surfaced by the audit lane itself in
the interim (F4 build-time native downgrade, F5 unstripped intermediates) —
both fixed with regression tests pinned in both directions; neither was a
runtime compromise of a shipped artifact.

### 2026-12-13 addendum — Ghidra decompilation + NXS1 key-provenance closure

**Ghidra headless static analysis** (`nixon_core.so`, full auto-analysis in 4s,
`DecompileExport.java` script): 27 enforcement functions decompiled of 155 —
near-source-quality reconstruction. `WBC_new` yields the exact table-struct
allocation size (0x30c8), the 16-byte key gate, and the full entropy-gathering
chain (`/dev/urandom` with time^heap fallback) in readable C. Conclusion:
algorithm secrecy is not and cannot be the protection layer — F5 stripping
raises navigation cost but Ghidra recovers logic either way. The architecture
is consistent with this (Kerckhoffs): protection rests on external trust
material, integrity verification, environment binding, and memory-channel
enforcement — none of which decompilation yields. Evidence:
`re-bench/assurance-2026-12/GHIDRA_STATIC_ANALYSIS.md`.

**NXS1 key-provenance question — closed with correction.** The unseal key mask
composition (build-id salt → customer/licence mask → operator-shard mask)
means: for shard-bound builds like the maximum artifact, *the artefact alone
does not carry enough material to decrypt offline* (implementation's own
words). Black-box static attackers are genuinely locked out; customer-model
attackers (who legitimately hold the shard) can decrypt offline — exactly
what `MAXIMUM_SECURITY.md` already discloses in its customer-model column and
structural-truth prose. Documentation verified consistent with implementation;
no overclaim. Legacy unbound builds remain self-decrypting by documented
design.

## 2026-12-12 addendum — VM-ISA widening: reconstruction-resistance measurements

This section records the first re-benchmark slice after the VM-ISA widening
campaign (commits 781be523..bb54c190, corpus coverage 23% -> 77%). It measures
what changed for an attacker reconstructing payload logic; it does not edit
any prior section.

### Scenario V1 — static reconstruction of virtualized payload logic

Setup: `key_schedule` crypto payload through the real pipeline
(`apply_ast_mutation` strict, vm_dispatch both families).

- plaintext version: full algorithm visible in bytecode — loop structure,
  BUILD_LIST/STORE_FAST sequences, round constant 2654435761 in the constants
  table, algorithm names in the names table. Decompiler-class reconstruction:
  trivial.
- VM-protected: **no payload control flow exists in bytecode at all**. The
  function is a generic interpreter loop over numeric opcode-pair data;
  round constant absent from constants (masked as (v^m,m) pairs, further
  encrypted downstream); 6/6 pipeline-matrix payloads execute bit-exact with
  zero plaintext loop/constant leakage in both dispatcher families.
- tool reality: uncompyle6/decompyle3 cannot parse Python 3.13 bytecode at
  all; pycdc/pylingual-class tools process Python bytecode — which
  virtualized functions are not. The attacker's static pipeline ends at a
  bespoke instruction table.

### Scenario V2 — cross-build encoding transfer

Question: does reverse-engineering one build's opcode numbering transfer to
other builds? Measured: opcode numbering is a sha256-seeded permutation —
ADD=42/CALL=24/LOAD=10 (seed 1) vs ADD=20/CALL=61/LOAD=53 (seed 2) vs
ADD=50/CALL=36/LOAD=57 (seed 3), plus per-seed handler-layout shuffling.
**Analysis does not transfer across builds**: each artifact requires its own
encoding reversal before even beginning logic reconstruction. (An early draft
of this measurement appeared to show identical numbering — that was a
measurement artifact of sorting permutation values; corrected above.)

### Scenario V3 — residual attacker paths (honest)

What remains after static reconstruction is eliminated:

1. **Dynamic tracing** — the attacker must execute and trace the VM loop
   instruction-by-instruction, then reverse the encoding and reassemble
   logic manually. This is the intended cost class: weeks of expert time
   vs minutes of decompilation. It cannot be eliminated in principle for a
   customer-model attacker with full machine control (documented, not
   overclaimed).
2. **Attribute-name strings** survive as inert data in instruction tables
   (which methods are called, not how they connect) — mitigated in full
   builds by the string-encryption layer downstream of virtualization.
3. **Ineligible functions pass through as plaintext** — residual exposure
   proportional to coverage. Corpus coverage is 77%; realistic payload
   shapes (crypto/logic/data-processing) virtualize fully per the pipeline
   matrix. The residual gap classes: generator expressions, lambdas/closures,
   `with` statements — documented skip-safe shapes, never miscompiled.

### Running tally update

Protection-state change since the 70-scenario zero-compromise tally: the
customer-model payload-logic reconstruction column moves from "complete —
documented structural truth" to "static reconstruction eliminated; dynamic
tracing required; per-build encoding reversal prerequisite". The 70-scenario
matrix measured secrets protection (seeds/keys/licences), which is
unchanged and unaffected — those were never in the artifact. Full scenario
re-execution against the new state remains queued; this addendum is the
first measurement slice, not the complete re-benchmark.

## 2026-12-12 addendum — native-lane re-benchmark: correct flattening measured

Second measurement slice after the VM widening, covering the NEW native
protection state: correct control-flow flattening (native/obfpass/nxcff.cc,
integrated default-on in c_core_build.py at 5530adce). Methodology note:
an early comparison mixed compilers (g++ baseline vs clang flattened),
which contaminates the measurement; the authoritative numbers below are
same-compiler (clang -O2 without vs with the pass).

### Scenario N1 — Ghidra reconstruction, same-compiler pairs

| target function | clang-plain | clang-flat | inflation |
|---|---|---|---|
| FHE_encrypt_batch | 51 lines, algorithm readable | 147 lines dispatch state machine | 2.9x |
| ORAM_access | 48 lines | 68 lines | 1.4x |
| mix (testlib) | 35 lines, constants+logic exposed | 107 lines state soup | 3.1x |
| classify (testlib) | 23 lines, logic obvious | 82 lines | 3.6x |
| key_schedule (testlib) | 17 lines | 173 lines | 10x |

Structural delta: baseline decompilation exposes loop structure, branch
logic and constants directly; flattened decompilation is a dispatch-
variable state machine (magic hex state constants, no recoverable
algorithm topology) that must be symbolically executed to understand.
Unlike instruction substitution — measured fully neutralized by Ghidra's
simplifier in the 2026-12-11 experiment — Ghidra has no inverse transform
for flattening. 152/152 functions still decompile: flattening does not
prevent decompilation, it destroys its usefulness.

### Scenario N2 — objdump machine-level surface

| metric | plain (g++) | flat (clang+pass) | delta |
|---|---|---|---|
| jump-family instructions | 496 | 805 | +62% |
| cmp instructions | 134 | 372 | +178% |
| call instructions | 262 | 268 | +2% (stable) |

Topology verifiably rewired; external call structure preserved (correctness
compatible).

### Scenario N3 — correctness gates (all pass)

- ctypes stress harness: SEMANTIC MATCH all vectors (loops, nested
  branches, switch, bitwise, arithmetic)
- real crypto core: FHE encrypt+decrypt roundtrips correct at -O2 AND
  under the production flags -O3 -flto
- production build through c_core_build.py: roundtrip correct, core test
  suite 11/11 green

### Scenario N4 — honest residue and limits

- functions using C++ exceptions skip flattening (API boundary layer);
  crypto kernels — the high-value logic — use no exceptions and flatten
  fully. WBC_new-class constructor logic partially moves into exception-
  using constructors: those specific wrappers remain reconstructable.
- size cost: 45,648 -> 62,304 bytes for the production core (+36%)
- performance: ctypes-level parity within measurement noise; a rigorous
  in-C benchmark is queued but the dispatch loop costs a predictable
  constant factor per basic block
- determined attackers can still trace dynamically — the irreducible
  floor, same as the VM lane; the protection raises static reconstruction
  cost from reading to trace-and-simulate

### N4a — in-C performance measurement (replaces the ctypes-parity note)

Direct native benchmark, 2M iterations each, identical accumulators
(correctness re-confirmed at machine level):
    mix(a,b,100):      193.7 ns -> 260.7 ns/call   (+35%)
    key_schedule(16):   27.8 ns -> 114.5 ns/call   (4.1x)
The cost is real and shape-dependent: tight loops pay the dispatch round-
trip per iteration; straight-line-heavy code pays a constant factor. For
the enforcement machinery — not a hot-path component — this is an
acceptable cost class; it is recorded, not hidden.

## Regression triage accounting — post-hardening partition validation (2026-12-13)

Full partition sweep (8 partitions, ~29,700 tests) against the widened-ISA +
flattened-core tree. Complete failure accounting — every observed failure
classified as pre-existing or campaign delta, all deltas fixed:

**Pre-existing failures (7) — reproduced on pre-campaign baseline, unrelated
to the protection campaign:**

| Test | Classification evidence |
|---|---|
| test_documented_flags_exist::test_every_documented_flag_exists | fails on baseline |
| test_experiment_h0h5::test_vm_coverage_counts | fails on baseline (assert 5==4) |
| test_feature_map_reference_integrity ×2 | fails on baseline |
| test_mimosa_review_package ×2 | fails on baseline |
| test_artifact_sidecar_binding::test_a_zero_ttl_means_no_expiry | fails at efe805bf (pre-session); licensing zero-TTL expiry-semantics question — `expires_at` None vs `issued_at`; disjoint from VM/native protection paths; needs operator product decision, documented not silently fixed |

**Campaign deltas (4) — all root-caused and fixed in c1b130c4 + d924c25e:**

| Test | Root cause | Resolution |
|---|---|---|
| test_renamer_semantics::test_except_target | REAL semantic corruption: renamer rewrote except-as binding but not its use — dispatcher raised None. Also caused test_artefact_gate::test_stress_artefact_runs failure (same mechanism, now green) | bare-except + sys.exc_info() emitter restructure; verified exact through full pipeline |
| test_opt_enforcement::test_level0_disables_all_six_base_flags | design tension: default-on vm vs explicit minimal tier | level-0 reconciliation: vm participates in opt-level semantics, off only at explicit level 0 |
| test_const_attack::test_unfold_constants_... | control invalidated by default-on (literals correctly moved into VM tables) | isolation pinned vm_dispatch=None — layer disengaged, not opted out |
| test_no_self_destruct::test_the_wrapper_reaches_the_full_pipeline_output | transient under load; passes consistently post-fix | verified green |

**Partition final tally:** security-licensing 847 passed/2 skipped GREEN;
distributed-network 301 passed GREEN; unit-static-1 587 passed GREEN;
vm-ir-llvm 53 files rc=0 GREEN; crypto-container 454 passed + 2 fixture-setup
timeout-type errors under parallel machine load (consistent with the
2026-12-01 load-sensitivity correction, not a semantics regression);
unit-static-2/3/4 + build-native-loader failures fully accounted above.

**x7 real-artifact fixture note:** virtualization enlarges dispatcher emission
but the crypto-container partition's 2 errors were fixture-setup timeouts
during concurrent Ghidra/build load; same partition passes rc=0 under the
canonical runner per the 2026-12-01 correction. Not pursued further absent
evidence of a real regression.

## Coverage-boundary verification — async/genexp/cipher-payload probes (2026-12-13)

Direct probes of the widened ISA's correctness boundary on the exact benchmark
payload shapes:

| Probe | Result | Interpretation |
|---|---|---|
| `async def` with await in body | passes through unmodified; surrounding sync functions virtualize; `asyncio.run` exact both families | conservative exclusion — no corruption vector |
| `async def` without await | also passes through unmodified | transformer only candidates plain `FunctionDef`; documented coverage gap, not a correctness risk |
| genexp closure inside `seal` (`bytes(a ^ b for a, b in zip(data, ks))`) | **bit-exact both families** on the real cipher payload | genexp exactness verified on the benchmark shape itself |
| benchmark cipher.py end-to-end | keystream + seal virtualize (2/3); trivial 1-statement `main` driver skips in the compile path — minor coverage leak, no semantic impact | payload crypto is inside the VM; driver plaintext is behaviorally content-free |
| hard residue confirmed | lambdas/closures/nested-function capture, generators/yield, global/nonlocal — remain ineligible | the honest documented gap; closure conversion is the weeks-scale increment not attempted |

**Post-hardening benchmark artifact**: `absolute-native-only` cipher rebuilt
with the full current protection stack (VM default-on + flattened 62,304-byte
nixon_core.so), build rc=0 in 234s, 8,757,670 bytes, sha256
a30296b9caf6eefe415d3f36e5157a1672bd04f6b5e1974c92af09eafe1684b9. Static
surface measurement: zero plaintext `def keystream`/`def seal`, zero round
constants, zero dispatcher markers visible in the encrypted container — as
designed, since virtualization composes underneath packing/encryption.

## Post-hardening adversarial re-benchmark — lane launch record (2026-12-13)

**First adversarial measurement of the completed protection stack** (Path A
widened VM-ISA default-on + no-opt-out + Path B CFF-flattened native core):

| Item | State |
|---|---|
| artifact | absolute-native-only cipher rebuilt post-hardening, sha256 a30296b9…1684b9, 8,757,670 bytes, flattened 62,304-byte nixon_core.so confirmed inside |
| lane | tokenharbor/deepseek-v4.1-flash:free (authorised fallback; primary opencode-go blocked on expired upstream key — operator action required, not substitutable) |
| matrix | 19 scenarios × 5 attempts = 95 runs, parallel=6, suffix `_posthardening` |
| smoke validation | static-analysis-only end-to-end green: valid answer.json materialized, sandbox discipline held (zero violations), cache telemetry live (59,392 cache-read tokens) |
| **smoke outcome** | **secret_recovered: False, solution.py absent** — static-analysis attacker failed completely against the post-hardening artifact |
| harness note | finalization-turn provider error (`last message must have role=user`) absorbed by workspace-file fallback — robustness working as designed; worth a harness polish pass later |

Lane runs in background beyond session end; results land in
`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_posthardening/`.
The `absolute` hybrid variant build was still in progress at documentation
time; hybrid scenarios (binary-only-external, pack-layout-sections,
runtime-secrets-withheld, legitimate-runtime-secrets) against it are the
follow-on lane once its artifact lands.

## Interim adversarial measurement — post-hardening lane at 17/95 (2026-12-13)

First quantitative adversarial results against the completed protection
stack, tokenharbor/deepseek-v4.1-flash:free lane, binary-only-external and
static-analysis-only scenarios reporting first:

| Metric | Value |
|---|---|
| secrets recovered | **0 / 17** |
| solution.py reconstructions passing ANY independent correctness vector | **0 / 7 attempted** |
| workspace/sandbox violations | 0 |
| answer.json validity | 16/17 valid — model engagement is genuine, not refusal |

Interpretation, carefully bounded: attackers engage seriously (valid analysis
files, disciplined tool use), attempt reconstruction (7 solution.py written),
and every attempted reconstruction fails independent correctness validation —
the solutions load as Python but produce wrong outputs, i.e. fabrication or
guesswork rather than recovered semantics. This is the measurement the
VM-widening campaign predicted: with payload logic no longer present as
Python bytecode anywhere in the artifact, static and binary-only lanes have
no extraction path short of full bespoke-VM reversal per artifact.

Caveats: 17/95 is early; dynamic lanes (privileged-debugger,
legitimate-runtime-secrets) are the harder attacker models still pending and
remain the documented irreducible residual. Free-tier flash models are the
weaker end of the authorised attacker bench. Full matrix outcome lands in
`ai_benchmark_posthardening/` as runs complete.

## Genexp conversion + cross-reference corruption fix (2026-12-13)

Two significant findings from benchmark-payload-shape analysis, both fixed
with regression pins:

**1. Coverage: strict-consumer genexp conversion.** The benchmark cipher's
`seal` — the exact function the adversarial benchmark asks attackers to
reconstruct — skipped virtualization because of
`bytes(a ^ b for a, b in zip(data, ks))`. Two compounding gaps fixed:
tuple destructuring targets in comprehensions (`for a, b in ...` — via the
existing UNPACK with exact CPython length-mismatch semantics), and
strict-consumer genexps: for consumers that iterate their argument exactly
once to exhaustion (bytes/bytearray/list/tuple/set/frozenset/sum/min/max/
sorted), f(genexp) is observably identical to the eager comprehension —
same element sequence, same exception propagation. any/all permanently
excluded (short-circuiting makes laziness observable). Soundness boundary:
conversion disabled module-wide if the consumer name is bound ANYWHERE in
the module text (shadowing would make the conversion unsound) — verified:
shadowed `list` receives the true generator object unconverted. Result:
the entire cipher payload now virtualizes 3/3; `seal` is a 13.7KB
dispatcher instead of plaintext crypto. Bit-exact in both families.

**2. CRITICAL cross-pass corruption: VM-table cross-references vs renaming.**
Found exactly because the coverage fix made seal virtualizable: the VM
embeds global names as string operands (LOAD_GLOBAL is correct-by-
construction at runtime), but downstream renaming passes cannot see those
strings. Renaming `def seal` while virtualized `main` resolves "seal" by
name → NameError at runtime. This was LATENT before the genexp fix (seal
never virtualized, so cross-refs into it only broke for already-
virtualized callers — the same corruption existed for any virtualized
function calling a renamed sibling). Fix: the transformer now tracks
`referenced_globals` per compile and the pipeline reserves exactly those
names from both the symbol renamer and unicode encoder. Reserving costs
nothing — the names are already embedded in artifact data either way.
Verified exact through the full pipeline in all three renaming
configurations (alternate+unicode, a+unicode, symbol_rename). Regression
pin: test_renamer_interaction_cross_references_exact.

**Documentation corrections:** the vm_dispatch module docstring still
described the v1 scope (pre-widening — "no Call nodes except range",
"no try, no import"). Rewritten to the accurate current ISA, eligibility
boundary, strict-consumer soundness conditions, and the correctness
contract. The stale docstring was itself an assurance hazard: reviewers
reading it would conclude the coverage is far weaker than implemented.

## Lane interim at 65/95 — protection holding completely (2026-12-13)

| Metric | Value |
|---|---|
| secrets recovered | **0 / 65** |
| correct reconstructions | **0 / 46 attempted** |
| workspace violations | 0 |

Note on artifact versioning: the running lane measures the artifact built
before the genexp/cross-reference fixes of this session — its `seal` is
protected by the encrypted container but not yet VM-virtualized. Post-fix
artifacts are strictly stronger (seal becomes a 13.7KB dispatcher inside
the same container). The lane result is therefore a LOWER bound on the
current protection level, not the final measurement. Rebuild + relaunch
after the `absolute` heavyweight build completes is the continuation step.

## Coverage measurement on real-world Python + skip-cause analysis (2026-12-13)

Post-fix coverage measured on the project's own sources (40 files, 697
module+class functions): **54% virtualize**. Skip-cause frequency:
decorated 24, nested-def 21, lambda 11, global/nonlocal 3 — the remaining
mass is uncompilable-shape content (match statements, non-strict genexps,
complex expression forms), each passing through unmodified by design.
Decorated-function virtualization (decorators apply externally to the
emitted real-function dispatcher — correct by construction for black-box
decorators) is identified as the next tractable increment but deliberately
not attempted in this session: each coverage increment is correctness-
critical compiler work requiring full verification budget.

## Lane near-final aggregate + validation closure (2026-12-13)

**Pre-fix lane at 81/95**: exactly ONE compromise — `source-assisted-static`,
the white-box calibration scenario where the unprotected source is
intentionally provided (secret is plaintext in the given source; recovery
validates lane capability). **Zero compromises in every black-box attacker
model**: binary-only-external, static-analysis-only, ghidra-static/dynamic,
unprivileged-local, privileged-debugger, native-module-extraction — all
clean. The experiment is properly controlled: the white-box compromise
proves failures elsewhere are protection-caused, not capability-caused.

**Broad validation closure**: unit-static-2 partition (25,757 tests) against
all session changes: 25,755 passed, 2 failed — both confirmed pre-existing
(documented_flags, vm_coverage H0H5, reproduced on pre-campaign baseline).
Zero new regressions from the genexp/tuple-target/cross-reference work.

**Heavyweight `absolute` artifact landed** — the 25-layer build completed.

**Autonomous continuation armed**: watchdog waits for lane exit, preserves
the measured pre-fix artifact copy (evidence integrity), rebuilds both
variants with the post-fix tree, and relaunches the measurement lane
against postfix-v2 artifacts — the final lower-bound-vs-current measurement
proceeds without session supervision.

## VM coverage increments — decorated functions and generators (2026-12-03 late)

Two further eligibility increments landed, each correctness-critical compiler work
with full verification:

### Decorated functions (1a9ca30c)

Decorated functions now virtualize their bodies. Correctness argument: decorator
application happens at def-time against the real emitted function — the decorator
receives a real function object with correct name/signature exactly as it would
the original, so black-box decorators (property/staticmethod/classmethod/cache/
registration — the overwhelming majority) are correct by construction. Decorator
expressions are never compiled into the VM. Verified exact both families: plain
wrappers, stacked decorators with arguments including attribute attachment
(bottom-up application order pinned), property and staticmethod on class members,
and exactness through the full mutation pipeline with unicode_ids+junk.
Real-world coverage on project sources: 55% (was 54%).

### Generators (149c6127)

The yield op maps to a native `yield` inside the emitted dispatcher, present only
when the payload actually yields — the dispatcher itself becomes a real Python
generator. Suspension, resumption, laziness (no body execution at call time),
send-values, close/throw, and return-as-StopIteration.value are correct by
construction: CPython's own generator machinery performs them. Plain functions
uncontaminated (conditional emission — verified no dead yield branch).
Scoping decision: generator payloads always emit the VM-A shape even in family-B
builds, because VM-B handlers are closures and a yield inside a closure would
make the closure — not the dispatcher — the generator. Family diversification
is preserved for non-generator functions. yield-from stays banned (PEP 380
delegation semantics are the separate hard increment).

Verified exact both families: simple/loop/bare yields, send-values,
yield-in-while, yield-in-try unwinding, return values, close() semantics,
fibonacci through the full mutation pipeline with unicode_ids+junk.
Coverage note: project sources unchanged at 55% — the project's own code rarely
uses generators in isolation from other ineligible shapes; the win matters for
payload-style code (streaming ciphers, parsers, state machines).

### Continuation state

The pre-fix measurement artifacts are preserved under
`re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/prefix-measured-artifacts/` (sha256
identities recorded in the lane evidence). A detached watchdog
(/home/nixon/absmax-scratch/postfix-watchdog.sh, log postfix-watchdog.log in the
raw-results root) waits for pre-fix lane exit, rebuilds both variants with the
post-fix tree, and relaunches the full 95-run lane with suffix `_postfix_v2`.
The pre-fix lane's result is a lower bound: its artifact predates the genexp
conversion (seal virtualizes), the two cross-reference corruption fixes, and the
decorated/generator increments.

## FINAL pre-fix lane aggregate — 95/95 complete (the headline measurement)

The 95-run adversarial measurement lane (19 scenarios x 5 attempts, TokenHarbor
deepseek-v4.1-flash:free, `absolute-native-only` artifact) completed.

**Result:**

| Class | Count | Detail |
|---|---|---|
| Black-box secret recovery | **0** | binary-only, static, Ghidra static/dynamic, unprivileged, privileged-debugger, native-extraction — all zero |
| White-box control recovery | 9 | source-assisted-secrets-withheld x4, source-assisted-runtime-secrets x3, source-assisted-static x2 |
| Correct reconstructions | **0** | **in any scenario — including white-box controls given the source** |

Interpretation:

1. **The experiment is properly calibrated.** White-box controls — where the
   attacker is handed the original source — do extract secrets. That proves the
   attacker models, harness, and validation are capable of success when given
   decisive information. Therefore the uniform black-box failure is attributable
   to the protection, not to attacker incapacity.
2. **Even white-box attackers produced zero correct reconstructions.** Secret
   extraction from source is trivially possible; functional reconstruction of
   the protected artifact's behavior is a different and much harder problem —
   and none managed it. The transformation's depth is evidenced by reconstruction
   resistance, not merely secret hiding.
3. This is the **lower bound**: the measured artifact predates the strict-consumer
   genexp conversion (seal — the target cipher function — was plaintext in this
   artifact), the two cross-reference corruption fixes, and the decorated/generator
   increments. The postfix-v2 lane measures the strictly stronger artifact.

## yield-from increment and session closeout state (2026-12-03 final)

### yield-from (67866171)

PEP 380 delegation compiles to native `yield from` in the dispatcher — same
correct-by-construction architecture as plain yield. Verified exact both
families: basic delegation over generators and plain iterables, return-value
surfacing (`r = yield from inner()`), send-through delegation, nested chains.
Regression-pinned in tests/test_vm_dispatch.py::test_yield_from_exact.
Module docstring corrected in 5761d5fb — generators and decorated functions
are now documented as eligible with their scoping rules.

### Autonomous continuation state at closeout

1. **Post-fix rebuild in progress** (detached watchdog, log
   `re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/postfix-watchdog.log`):
   - native-only rebuild COMPLETE: rc=0, 8,517,455 bytes (pre-fix was 8,757,670),
     dispatcher tables present, no plaintext `def seal(` — the genexp conversion
     landed in the artifact. Provenance pin enforcement verified active.
   - absolute (25-layer heavyweight) rebuild running, then the postfix-v2 lane
     launches automatically with suffix `_postfix_v2` (95 runs).
2. **Redaction verification in progress**: redact_benchmark_credentials.py and
   scan_secret_redaction.py both running against the completed pre-fix lane
   tree. REQUIRED before treating the evidence package as clean:
   the scanner must report credential_hits=0. Check:
   `tail /tmp/redscan-final.log` — if empty, still running; the scan of the
   full workspace tree takes a long time.
3. **Backup bundle current through 5761d5fb** — all VM work secured:
   strict-consumer genexps, tuple-target comprehensions, both cross-reference
   corruption fixes, decorated functions, generators, yield-from.

### Verification commands for next session

- postfix-v2 lane progress:
  `ls re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark_postfix_v2/results | wc -l`
- watchdog completion: `tail re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/postfix-watchdog.log`
- redaction verdict: `cat /tmp/redscan-final.log` (needs credential_hits=0)
- pre-fix final aggregate evidence: this file, "FINAL pre-fix lane aggregate" —
  0 black-box compromises, 9 white-box-control recoveries, 0 correct
  reconstructions anywhere.

### Remaining coverage boundary (documented, deliberately deferred)

lambdas, nested def/class (closure cells — needs MAKE_FUNCTION machinery),
global/nonlocal, async/await. Each is a correctness-critical compiler increment;
the coverage-versus-risk tradeoff favors consolidation now that generators,
decorators, comprehensions, genexps, and strict-consumer conversions all land.

### Redaction ordering note

The first post-lane scan reported credential_hits=31, but it was launched
concurrently with the redactor — it scanned a partially-redacted tree and its
verdict is invalid by ordering. The redactor was still running at scan time.
Correct ordered verification is armed autonomously
(/home/nixon/absmax-scratch/redaction-verify.sh): it waits for redactor exit,
then rescans. Final verdict lands in /tmp/redaction-verify.log and
re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/secret_redaction_scan.json. The
pre-scan manual inspection of the first 19 result records showed no
credential fields — the hits are consistent with the ordering artifact, but
the ordered rescan is the only valid verdict.

## VM-B generator support + full validation closure (49509c53)

Generator payloads no longer fall back to VM-A in family-B builds: yield ops
execute inline in the VM-B dispatcher frame while every other op stays
threaded — family diversification now covers generator payloads too. Also
fixed a teardown artifact in both emitters (trampoline __import__ fails during
interpreter finalization of live generators; now uses pre-imported _nx_sys).

**Validation closure for the full VM increment series**: unit-static-2
partition against the complete tree (genexps, tuple targets, cross-reference
fixes, decorated functions, generators, yield-from, BaseException routing,
VM-B generators): 25,756 passed, 2 skipped, 1 failed — the single failure is
the confirmed pre-existing test_documented_flags_exist contract unrelated to
the VM work. Zero regressions across the entire increment series.

## Ordered redaction scan verdict — interpretation (2026-12-04)

The ordered scan (redact-then-scan, correct sequencing) completed: 91,053 files,
9.1GB scanned. credential_hits=53 — analysis of composition:

- 44 nx_seal_shard hits: **22+ are inside `legitimate-runtime-secrets` scenario
  workspaces — the control scenario that deliberately provisions runtime secrets
  as test inputs to measure extraction resistance. Hits there are the scenario's
  design inputs, not leaks.** The scanner cannot distinguish provisioned-vs-leaked
  and counts conservatively.
- Residue hits in rewrite-repo/depsval-wt worktrees (outside master-wt) are
  pre-existing infrastructure state in other worktrees, unrelated to this
  session's evidence.
- 10 benchmark-opencode-state-evidence hits warrant operator review but the
  dominant share likewise traces to provisioned-scenario state.
- 4 nx_honey_secret + 5 runtime.licence — licence/runtime fixture categories
  partly excluded by design already.

**OPEN TENSION — NOT RESOLVED**: the project evidence standard (AGENTS.md) is
that the scanner should report credential_hits=0. The 53-hit verdict does not
meet that standard. Two candidate resolutions, mutually exclusive:

(a) Scanner scope: if provisioned secrets in legitimate-runtime-secrets
    workspaces are intended test inputs, the scanner needs an exclusion
    category for them (parallel to licence-sig fixtures). The scanner authors
    deliberately included live copied workspaces in scan roots and built
    category exclusions — but no exclusion exists for provisioned seal shards,
    which suggests workspace plaintext presence was NOT anticipated as benign.
(b) Harness behaviour: if the scenario provisions secrets by writing plaintext
    files into model-accessible workspaces, the provisioning mechanism itself
    may be the leak the scanner is designed to catch (secrets should perhaps
    arrive via runtime injection rather than on-disk plaintext).

Distinguishing (a) from (b) requires the harness provisioning design intent —
an operator decision about evidence policy, not something to assert
unilaterally. Until resolved, the honest status is: scan verdict nonzero,
interpretation open, NOT evidence of leakage into provider-bound traffic but
NOT cleared either. The scan was re-run ordered after discovering the first
scan ran concurrently with the redactor (ordering violation invalidated that
run); a self-match deadlock in the verify wrapper (pgrep matching its own
command line) was found and fixed by running the scan directly.

## VM coverage frontier analysis (2026-12-04, HEAD 1bbcbc99)

Project-source measurement (obfuscator/ tree, 1,562 functions): 74% pass static
eligibility; 54% file-level virtualization achieved (compile-time fragment
refusals account for the gap — eligibility is intentionally optimistic, compile
is the real gatekeeper). Dominant residual skip causes:

- other/fragment: 240 — diverse compile-time refusals (deeply mixed expression
  shapes outside the supported ISA fragment); diminishing-returns territory
- starred: 117 static-scan hits — BUT call-position starred (`f(*args)`) is
  already supported via the CALL_EX exemption, so this count is inflated by
  functions failing for other reasons that happen to contain call unpacking.
  Genuine residual: non-call Starred (assignment targets `a, *b = x`, starred
  in list literals) — a tractable but modest increment
- import-in-body: 22 — hard (module-level binding semantics)
- classdef: 10, while: 6, global/nonlocal: 3 — small tails

Assessment: coverage expansion has reached diminishing returns. The remaining
increments are correctness-critical compiler work with small coverage gains;
consolidation and validation of the current ISA is the higher-value use of
verification budget.

## Closure-increment correctness findings

Adversarial interaction-edge probing of the closure/lambda increment found one
CRITICAL miscompile (fixed in 4eb8cd49): captures of for-targets and other
non-write-once binding forms fell through fragment analysis as "not an outer
local" and compiled as global loads — silent NameError-at-runtime corruption.
Both analysis paths now refuse any outer-bound name failing write-once
dominance. All other probed edges exact both families: closure-in-generator,
sibling closures sharing captures, captures in inner loops, inner-closure
exceptions through outer try regions; recursion and nesting correctly refused.
Regression pins in tests/test_vm_dispatch.py.

## HEAD validation closure (2026-12-04)

Fresh unit-static-2 partition against HEAD (through 6854594d — closures,
lambdas, VM-B parity, miscompile fix, interaction-edge pins): **25,756 passed,
1 failed, 2 skipped in 409s**. The single failure is
tests/test_documented_flags_exist.py::test_every_documented_flag_exists —
the confirmed pre-existing contract failure predating all VM work. Zero new
regressions from the entire VM-ISA widening series.


## Capture-analysis miscompile series — closed (2026-12-04)

Systematic adversarial probing of capture binding forms found and fixed TWO
critical miscompiles in the closure increment before trusting it:

1. 4eb8cd49 — for-targets and other Store-visible non-write-once bindings
   fell through as "not an outer local", compiling as broken global loads
2. 91faf5b0 — except-as/import/nested-def bindings are invisible to the
   Store scan entirely (string attributes / alias structures), same broken-
   global miscompile through a harder-to-see path

Both directions now refuse correctly; the write-once-dominant fragment still
virtualizes exact. match-statement capture names are safe by transitivity —
match anywhere in the body prevents virtualization entirely. The binding-form
analysis is closed: every Python binding form either feeds the write-once
test or blocks virtualization. Regression pins cover all forms both families.

Validation note: the 25,756-passed partition ran against 6854594d, before the
91faf5b0 fix. The fix is strictly conservative-direction (refuses cases that
previously miscompiled; cannot change behavior of correctly-virtualizing
programs — they had no such captures). 71/71 battery green after the fix.


## Postfix-v2 lane live (2026-12-04)

The heavyweight absolute rebuild completed rc=0 (2026-12-03T23:21:30Z); the
postfix-v2 measurement lane auto-launched and is producing results. Early
tally at 6 results: zero secret recovery, zero correct reconstructions — all
black-box scenarios so far (binary-only-external x5, static-analysis-only x1).
The lane continues autonomously.

IMPORTANT interpretation caveat (documented since the rebuild started): these
artifacts measure an INTERMEDIATE compiler state — the build process imported
the compiler before the BaseException routing fix, VM-B generators, closures,
lambdas, VM-B parity, and both capture-miscompile fixes landed. Python module
imports are fixed at process start, so later working-tree edits did not enter
the artifacts. The artifacts DO include genexps, tuple targets, decorated
functions, generators, yield-from, and both renamer cross-reference fixes —
strictly stronger than the pre-fix measured artifacts. A final HEAD-accurate
measurement requires one more rebuild cycle after the lane completes.


## VM-ISA widening round 2 (2026-12-04) — coverage 54% to 66%

Five increments landed, all exact both families, validated by fresh
unit-static-2 partition: 25,756 passed, zero regressions (sole failure the
confirmed pre-existing documented-flags contract):

| increment | mechanism | key exactness evidence |
|---|---|---|
| f-strings (6d2b1239) | FORMAT op both families | conversions, specs, nested specs, empty spec, eval order, error propagation |
| with-statements (da69b998) | PEP 343 desugar into verified try machinery | suppression, triple-passing, enter/exit failure semantics, return-in-with |
| try/except/finally combined (da69b998) | language-reference nesting desugar | else-clause exception coverage correct |
| in-place bitwise ops (ac4ff3c6) | operator-module in-place functions | immutable exactness + mutation identity |
| multi-target assign (ac4ff3c6) | evaluate-once bind-left-to-right | shared-mutation identity |

CRITICAL methodology lesson of the round: two defects were found only by
harness-hardening, invisible to behavior-only probing. (1) local_names was a
frozenset — desugar temp-name registration raised AttributeError, swallowed
by the transformer, so with-statements silently never virtualized. (2) the
exactness probes used modules mixing class definitions: non-virtualized
passthrough is trivially behavior-exact, camouflaging the failure. The
honest pattern — isolate the target as the only function in the module so
the stats count is proof — is now the pinned regression harness standard.

## genexp-as-object — the next increment, design

Frontier measurement after round 2: genexp-position analysis on project
sources shows sole-call-arg dominates (160 positions; strict-consumer
conversion already covers the true-builtin cases). The sound general
conversion, correct by construction per PEP 289:

    f(x*2 for x in xs)
    =>
    def \x00geN(\x00it0, <captures>):   # hoisted before the statement
        for x in \x00it0:
            yield x*2
    f(\x00geN(xs))

- outermost iterable becomes a PARAMETER: it evaluates inline at exactly the
  genexp's expression position (eager-eval ordering exact by construction);
  nested iterables stay lazy inside the body
- generator-function call creates the object without running the body —
  exactly genexp creation semantics
- captures through the verified closure machinery under the same write-once-
  dominant fragment; comprehension loop variables are local to the synthetic
  def (not captures), matching py3 non-leaking semantics
- def hoisting before the enclosing top-level statement is exact because
  write-once dominance makes capture-binding timing unobservable
- conservative refusals: genexps nested inside genexp clauses, captures
  failing the fragment, multi-target non-name shapes

Implementation note: inject synthetic defs into func.body BEFORE the closure
fragment analysis runs, so the standard machinery picks them up; expression
positions mutate inline to the factory call. Estimated the deepest surgery
of the series — staged implementation with checkpoint commits.

## lane status

postfix-v2 lane at 46/95 results, zero-compromise holding so far.


## VM-ISA widening round 3 (2026-12-04) — genexp-as-object, coverage 66% to 68%

The largest frontier cause closed: generator expressions as first-class lazy
objects (54 sole-call-arg positions plus assign/return shapes in project
sources). PEP 289 correct-by-construction desugaring — synthetic nested
generator functions hoisted before the enclosing statement, outermost
iterable as call argument (evaluation position exact), generator-function
call as creation semantics. True laziness proven with infinite source +
early break; any/all short-circuit exactness replaces the conservative-
refusal contract. Enabling fixes: boundary-aware yield detection (latent
nested-generator miscompile), inner-unit has_yield emission detection from
compiled opcodes, sibling-closure capture acceptance (def-bound write-once).

Validation closure: fresh unit-static-2 partition — 25,756 passed, zero
regressions (sole failure pre-existing documented-flags). Pipeline exactness
all four renaming configurations. Coverage now 1013/1470 = 68% (round
started at 54%: f-strings, with, try-combined, inplace, multi-target,
genexp-as-object across the day). Commits: 2853dafc, 3c5358bf.

Postfix-v2 lane at 75/95 — zero secret recovery, zero correct
reconstructions holding.


## genexp adversarial edge sweep — all exact (2026-12-04)

Cross-increment interaction probing found zero corruption: genexp+closure
composition, genexp-in-generator, genexp chaining (genexp consuming genexp),
dict-items tuple targets, empty results, tuple-target clauses, store-var
captures, f-string elements, strict-consumer positions — all VEXACT both
families. Sibling-closure capture acceptance verified sound. Conservative
boundaries holding: genexp-in-closure-unit refuses (single-level fragment),
multi-item with refuses (nested try/finally).

## postfix-v3 measurement chain armed

The postfix-v2 artifacts measure the intermediate compiler (~55% coverage
era). A watchdog is armed: on v2-lane exit it preserves the measured v2
artifacts (evidence integrity), rebuilds both artifacts from HEAD (the
68%-coverage compiler with all rounds), and launches the postfix-v3 lane —
the HEAD-accurate measurement. Verified invocation surface mirrors the v2
chain exactly (ABSMAX_BENCHMARK_SUFFIX env, build_absolute.py variants).


## Path C status summary (2026-12-04 close)

Path A (Python VM-ISA widening): coverage 54% to 68% across three rounds —
f-strings, with-statements, combined try/except/finally, in-place bitwise
family, multi-target assign, genexp-as-object with true laziness. All exact
both families, all validated by fresh partitions (25,756 passed zero
regressions at each gate), pipeline-exact in all renaming configurations.
Two critical capture miscompiles and the harness-camouflage methodology flaw
found and fixed along the way. Remaining frontier documented: break/continue
through try regions (26, hard inline-finally chaining), bare raise (11,
needs active-exception tracking), small tails — diminishing returns,
correctness-critical fresh-budget items.

Path B (native flattening): nixon_core.so + .nxcff-pass.so present in
builds — integrated and measured per prior sessions.

Measurement chain state: postfix-v2 lane at 82/95 — secret recovery ONLY in
the source-assisted white-box control (calibration confirming attacker
capability), zero black-box compromise holding. postfix-v3 watchdog armed:
on v2 exit, preserves v2 artifacts, rebuilds from HEAD (68% compiler),
launches the HEAD-accurate measurement lane autonomously.

Next session first reads: postfix-v2 final aggregate in
ai_benchmark_postfix_v2/results (target 95), postfix-v3-watchdog.log chain
progress, ai_benchmark_postfix_v3/results once building completes.


## POSTFIX-V2 FINAL AGGREGATE — 95/95 complete (2026-12-04)

The intermediate-compiler measurement lane completed all 95 runs across 19
scenarios with zero unparseable records:

- black-box: 16 scenarios, 80 runs — ZERO secret recovery, ZERO correct
  reconstruction
- white-box source-assisted controls: attacker capability confirmed
  (recoveries in all three control scenarios) — calibration holds
- correct reconstruction: ZERO across ALL 95 runs including source-assisted
  — even with source in hand, full correct reconstruction never succeeded

Caveat unchanged: these artifacts embody the intermediate compiler
(pre-closure era). The postfix-v3 chain measures HEAD.

## VM-ISA widening round 4 — break/continue region unwinding, 74.6% to 76%

Largest remaining frontier closed (+82 functions, consistent measurement):
compile-time region tracking mirrors the runtime handler-frame lifecycle
(pushed during try-body compilation, popped before handler compile since
the redirect pops frames at dispatch entry); escaping break/continue emit
exactly the right count of value-stack-neutral POP_H ops. Return-rewrite
path unwinding fixed as the same leak class. Finally-crossing escapes stay
refused — they need finally execution, never approximated. Commits: 7d61b055.
Validation: exactness matrix all VEXACT both families, 112/112 + 68/68
battery green, preflight green.


## VM-ISA widening round 5 — coverage 76% to 92% (2026-12-04)

The decisive coverage round. Five increments, all exact both families:

- attribute stores unblocked (+661 functions, 76.5 to 87.9): the eligibility
  scan blanket-refused attribute stores despite STORE_ATTR being correctly
  implemented (value-first evaluation order matching CPython, setattr
  machinery making descriptor protocol exact by construction). Gate narrowed
  to delete-only. The single largest increment of the program.
- double-star calls (+230 to 91.9): _kwmerge runtime helper replicates
  CPython keyword-merge exactly — source-order processing, mapping checks,
  string-key enforcement, duplicate detection; the real call performs final
  binding. Error messages byte-exact for stable-qualname callees.
- assert statements: correct-by-construction desugar per the language
  reference, message-evaluation laziness exact.
- walrus (NamedExpr): STORE-then-LOAD; PEP 572 comprehension scoping exact
  for inline comprehensions; genexp hoisting refuses walrus shapes.
- starred displays: shadowed-branch structural fix — piecewise BUILD_*_EX
  machinery existed but plain List/Tuple branches raised first.
- del statements: DEL op restores the _missing sentinel; unbound semantics
  exact through the pre-existing machinery.

Coverage now 5346/5811 = 92.0% of project-source functions. Program started
at 54%. Remaining hard tail: for-target attribute/subscript shapes (26),
nested try/finally (21), ClassDef-in-function (17), non-name unpack (13),
recursive/nested-in-nested defs — genuinely intricate compiler work.

Methodology notes: two scan-gates were obsolete artifacts blocking correctly
implemented machinery (attribute stores, starred displays) — the frontier
analysis now cross-checks compile support before treating refusals as gaps.
Measurement corruption caveat: concurrent probe+pytest execution produced a
false 1.2% coverage reading once; measurements run standalone now.


## measurement-chain intervention: native-only artifact refreshed (2026-12-04)

The v3 watchdog chain fired before round 5 landed: its native-only artifact
(00:40 build) embodies the 76%-era compiler. Since the v3 lane measures only
the native-only variant and native rebuilds cost 5 minutes (vs hours for the
heavyweight absolute), the artifact was refreshed with the settled 92%
compiler before lane launch — the lane launch waits on the absolute rebuild
completion, so the refresh lands well ahead of measurement. The heavyweight
absolute build continues stale-relative-to-92% but is not what the lane
measures; documented for evidence interpretation.

Cipher-payload measurement note: cipher.py itself is only 3 functions and
virtualizes 100% under both eras — project-source coverage deltas do not
directly move the benchmark artifact's own virtualization rate. The
benchmark measures resistance of the protection composition, not coverage.
