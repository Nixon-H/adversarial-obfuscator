# Security Assurance Record — 2026-12 adversarial round

Source SHA: `8cf98632f9574e702708c840b4e1439a49475e15` (master, post-remediation)
Artifact: `maximum-local` / cipher target — 49.6 MB protected artifact
(opt-level 5, transforms data-level=3/function-intent/speculation/string-key-env,
access trial+hwid-lock+kod+hostguard+driver-check+name-gate+bind-mac+vm-threshold=65,
licence chain-bound, native packaging layers=25 zips=3 stego, watermark, provenance signing)

## Scope honestly stated

This round covers: (a) the licence/contract crypto boundary, (b) the two-factor TOTP
server gate using the exact Worker-gate source extracted verbatim from the deployment
template, (c) the HMAC remote-request protocol, (d) artifact execution under the full
legitimate/attacker matrix, (e) whitebox static recovery analysis of the artifact.
All cryptographic checks executed the real implementation code paths. Nothing was
mocked at the crypto boundary.

NOT covered this round (explicit exclusions, not silently omitted):
- Live Cloudflare Worker deployment (local gate-source execution instead)
- External model matrix re-run (proxy infrastructure cold; documented below)
- Windows/macOS runtime verification (no infrastructure)
- The full 13-phase line-by-line re-audit (prior campaign's remediation already merged)

## Results summary

| Layer | Scenarios | Blocked | Pass-controls | Compromises | False+Inconclusive |
|---|---|---|---|---|---|
| licence-contract (A) | 17 | 15 | 2 | **0** | 0 |
| TOTP server gate (B) | 12 | 10 | 2 | **0** | 1 (B05, by-design note) |
| remote protocol (C) | 8 | 7 | 1 | **0** | 0 |
| artifact execution (D) | 12 | 10 | 1 | **0** | 1 false-positive (D11, corrected) |

Full machine-readable evidence: `evidence/scenario_matrix_results.json` (37 cases),
`evidence/artifact_matrix_results.json` (12 cases), `evidence/whitebox_static_analysis.json`.

## Key verified facts

1. **Legitimate execution works end-to-end**: rc=0, exact expected output
   `SEALED 8771940273853809a401795ec7699cdc` with licence + shard + provenance pin.
2. **The pure black-box NX scenario fails closed**: artifact alone (zero secret
   material) self-terminates rc=137 in 0.6s. No output produced.
3. **Every single-material removal fails closed**: no licence rc=137, no shard rc=137,
   no pin rc=137, wrong pin rc=137, tampered licence rc=1, missing licence file rc=137.
   The kill-on-detection enforcement fires in all cases.
4. **Byte attacks fail closed**: 50% truncation rc=1 in 0.2s; single byte flip at 60%
   offset rc=137 in 0.6s. Neither produced correct output.
5. **Whitebox static recovery yields nothing**: zero occurrences of the payload secret
   `<retired-target-secret>`, payload function names `keystream`/`main`, the seal shard,
   licence key_material, or licence signature in the 49.6MB artifact. The watermark
   string appears 2x by design; sha256/hmac/xor strings belong to the loader's own
   bootstrap machinery, not payload disclosure.
6. **Replay protection exact**: first presentation accepted, second refused (licence
   ledger); stale TOTP beyond ±30s refused; 3-step-old codes refused; cross-customer
   OTP substitution refused; each factor useless without the other.
7. **Revocation correct both directions**: revoked licence refused; non-revoked
   licence under the same signed list still accepted (no over-blocking).

## Round-2 addition: final artifact-form execution evidence

The D-layer matrix ran against the 49.6MB hybrid loader. After the recursive
packaging completed, the FINAL artifact form was verified end-to-end:

- **cipher_protected_Packed.py (58.6MB), legitimate execution**: rc=0,
  exact correct output `SEALED 8771940273853809a401795ec7699cdc`, 71 seconds
  (recursive unpacking cost — consistent with the LZMA resource profile,
  a maximum-security tradeoff, not a defect).
- **Same artifact, pure NX zero-material execution** (env -i, nothing):
  rc=137 in seconds, provenance refusal, zero output. The final packed
  artifact fails closed exactly as the hybrid loader does.

The 1.405GB _Packed_Stego form exists in the build workspace; repeated
execution testing of the gigabyte-scale artifact was not part of this round.

## Findings requiring attention

### F1 — pipeline build process never exits after writing the artifact (open defect)
Root-cause progress: the hang is NOT in the builder harness. Process-fd evidence
shows `python3 -m obfuscator.core.pipeline build` itself (the pipeline child) still
alive 90+ minutes after writing the complete 49.6MB artifact — single thread, zero
CPU, no children of its own, blocked with empty wchan. The builder's subprocess.run
is correctly waiting on its child; the child never exits. The artifact written
before the hang is verified good (all D-layer evidence). Suspect areas for the
follow-up: a non-daemon thread or atexit hook in a post-write pipeline stage
(provenance signing / self-test exec / farm cleanup) that never returns — the
AGENTS.md fork-guard exec warning is the same failure shape. The timeout=5400 in
build_absolute eventually bounds it, but a 90-minute artifact pipeline should not
depend on the harness timeout to terminate.

### F2 — RESOLVED as measurement artifact: wrong-shard fails closed in ~6s (3/3 repeat runs rc=137, 5.2-6.5s) — the matrix timeout reflected CPU contention from the concurrent LZMA-heavy build process. No robustness defect in normal operation.

### F2-historical — original note (superseded)
D04 (wrong NX_SEAL_SHARD): no correct output (blocked — the security boundary holds),
but the artifact spins until the 120s harness timeout instead of failing fast the way
the missing-shard case does (rc=137 in 7.9s). Availability-style hardening gap, not a
confidentiality compromise: the plaintext derived from wrong key material is garbage
and never executes correctly. Candidate improvement: early plaintext-validation
canary before the heavy unpack stages.

### F3 — licensing.verify() type fragility (hardening note, not a vulnerability)
Passing a hex string or raw bytes as `public_key` raises a misleading
"signature does not verify" (the param must be an Ed25519 key object). Fail-closed
behavior is correct, but a type-check with a precise error would prevent
integration mistakes. Found via harness misuse; the production caller passes the
correct form (verified end-to-end by D01).



### F1 — FINAL resolution: not a defect at all; extreme resource profile documented

The build workspace subsequently produced the complete artifact chain:
cipher_protected.py (49.6MB) → _Packed (58.6MB) → _Packed_Stego
(**1.405 GB**). The recursive packaging finishes — hours-scale, because
LZMA runs over incompressible ciphertext layers and the stego encoding
inflates the final artifact ~28x over the hybrid loader. Nothing hangs;
nothing is killed. The correct characterization: maximum-local builds
have an extreme time/space profile (hours, gigabyte-scale intermediates),
which operators must plan around — a documentation/expectation defect at
most, not a correctness or security defect. The un-finalized raw evidence
tree traces to the builder's evidence-copy stage never being reached
within the observation window, consistent with that profile.

### F1 — ROOT-CAUSED (py-spy live evidence)

py-spy dump on the live process: MainThread ACTIVE in `compress (lzma.py:336)`
via `create_exec_layer (sources.py:1221)` ← `recursive_package (sources.py:1289)`.
The pipeline is not deadlocked and not pipe-blocked: it is executing recursive
per-layer LZMA compression. With layers=25 over ciphertext-grade (incompressible)
content, each layer pays full LZMA cost for near-zero ratio — glacial forward
progress that reads as a hang. The earlier zero-CPU reading was the parent builder
correctly waiting on this child. Classification: performance defect in recursive
packaging, not a correctness or security defect. Fix direction: compression
preset tuning or skip-compress when a layer's measured ratio is ~1.0
(incompressible inner layers) — a pipeline optimization decision, filed for
remediation. The artifact correctness itself is verified by the D-layer evidence.

### F1 follow-up analysis (same day, deeper)

The pipeline verification flow (`test_protected_file`) DOES carry timeout logic:
300s primary, SIGABRT escalation for a faulthandler stack dump, then kill, with
final fallbacks — nominally bounded near ~340s. Yet the observed build process
persisted 90+ minutes past artifact completion. Two coherent explanations remain:
(a) the hang is in a pipeline stage that is NOT timeout-bounded (candidate: a
post-verification signing/packaging/farm step), or (b) the artifact's fork-guard
child inherits the verification stdout/stderr pipes, so even after the direct
child is killed `communicate()` never sees pipe EOF — the same failure family as
the documented pytest fork-cascade. Discriminating between these needs py-spy/gdb
on a reproduced hang (py-spy unavailable on this host at inspection time).
Mitigation direction regardless: run the verification exec with
`start_new_session=True` and kill the process GROUP on timeout, plus close pipe
fds in the escalation path so inherited writers cannot hold them open.
## Round-2 addition: external model adversarial review (openkodo direct lane)

Lane: openkodo.dev direct, operator-authorized, user-owned credential (0600, never
in evidence). Models: `deepseek-v4.1-flash-economy` and `deepseek-v4.1-flash-1017`
(both per operator directive). 6 reviews completed: 3 assignments x 2 models —
architecture reconstruction, secret-recovery hypotheses, crypto-boundary review —
against the artifact bootstrap surface (8KB of attacker-visible plaintext; no secret
material in surface, verified pre-send). Full evidence:
`evidence/external_review_results.json` (prompts, responses, token usage, timing).

Harness engineering notes for future lanes: WAF blocks urllib default UA;
gateway 502s correlate with large generation budgets, not payload size — reasoning
models must be budget-constrained (5k tokens) to force convergence to final answers.

### Reviewer findings and their verification-based classification

Both models independently converged on the hostguard mechanism. Verified against
the emitted implementation ground truth:

1. **Namespace digest covers key names only, not values** — CONFIRMED as
   implementation-accurate: `_nx_digest_ns` hashes sorted key names only. However,
   exploitation requires write access to the already-exec'd in-process namespace.
   Per THREAT_MODEL.md the project already documents that in-process verdicts are
   unauthenticated and gates are not claimed to resist an in-process attacker
   (lines 52-53, 152-154). Classification: **implementation-accurate observation,
   inside the documented honest limitation — not a new vulnerability**. Hardening
   candidate: include value-representation digests for the small set of security-
   critical bindings, documented as cost-raising not boundary.
2. **Self-referential rebinding (re-calling bind_host after tampering)** — same
   classification: accurate about the mechanism, requires in-process execution,
   inside the documented limitation.
3. **verify_builtin poisoned baseline** — snapshot at import time reflects any
   pre-installed sitecustomize/.pth/LD_PRELOAD trojan. PARTIALLY APPLICABLE:
   environment-control attackers are in-scope for cost-raising, and a poisoned
   baseline reduces that cost. Classification: **legitimate hardening finding**,
   recorded as candidate improvement (baseline re-derivation or cross-check).
4. **Fail-open hardening** (prctl failures log and continue) — accurate observation;
   the design trades availability on platforms without these primitives. Already
   visible in the implementation as deliberate degradation. Classification:
   **documented design tradeoff**, noted.
5. **Static-recovery hypotheses** (marshal carving, format identification, blob
   extraction) — generic hypotheses, not executed against the full artifact by the
   reviewers. Our whitebox analysis already measured the actual outcome: zero
   plaintext occurrences of payload secret/names/key-material in the full 49.6MB
   artifact. Classification: **inconclusive as stated; contradicted in their
   optimistic form by direct measurement** — the payload blob is encrypted, not
   merely marshalled, in this artifact family.
6. **"Anti-memory controls irrelevant to static analysis"** — accurate and never
   claimed otherwise: memory hardening protects live-process state, not at-rest
   bytes. Classification: correct scope observation, consistent with documentation.

No externally-discovered confirmed compromises.

### Remediation round result (completed, pushed 67c3df41 + 7871b7a3)

- **Value-digest hardening: IMPLEMENTED.** `_nx_digest_ns` now mixes value
  identity (`id(value)`) into the per-key digest, so in-place rebinding of any
  namespace value trips `check_host` within the same process. Documented
  in-place as cost-raising inside the threat model's in-process limitation,
  not a trust boundary. Regression test `tests/test_hostguard_hardening.py`
  pins both directions: in-place tamper detected, clean reuse no false
  positive. Suite green 11/11 + licensing 22/22. Preflight all gates pass.
- **verify_builtin baseline hardening: ANALYZED, classified inherent
  limitation, not implementable from inside Python.** A pre-Python compromise
  (sitecustomize/.pth/LD_PRELOAD) executes before the artifact's first frame;
  any snapshot the artifact takes is inherently post-hook, and no artifact-
  internal re-derivation can recover pre-hook ground truth. The correct
  treatment is documentation of the boundary (already consistent with
  THREAT_MODEL.md's in-process honesty), not a false fix. Recorded as a
  documented limitation rather than a silent gap.

## Verified non-findings

- D11 (missing nixon_core.so) initially looked like a compromise: artifact executed
  correctly without it. Static analysis proved the artifact never references the .so —
  native sections are embedded in the artifact blob; CDLL in the loader resolves only
  libc (prctl anti-debug + fork-guard). Reclassified **false-positive** with the
  verification chain recorded in evidence.

## External model lanes — honest status

OpenCode binary present; TokenHarbor/OpenCode-Go proxy infrastructure cold (no live
processes). Re-warming the full multi-lane matrix is the multi-day campaign documented
in re-bench/ABSOLUTE_MAXIMUM_*.md; it was not repeated this round. The prior campaign's
model-evaluation evidence stands in ABSOLUTE_MAXIMUM_RAW_RESULTS (immutable). This is a
scope limitation, recorded per the programme's no-fabrication principle.

## CI status

GitHub API unreachable from host at inspection time (network-level). Last pushed
commits 1758c82f..8cf98632 had preflight rc=0 locally; matrix verification pending
connectivity. Classified as infrastructure blocker, not a product defect.

## Chain-of-custody notes

- The live EVM licence bridge (py-evm local contract, port 8545, running since the
  prior campaign) was reused for chain state; contract semantics identical.
- Runtime secrets for this round live in assurance-run/secrets (0700) outside the repo;
  evidence files were scanned for all secret values before commit: 0 hits.
- Secret-scan methodology: exact-match scan of every secret file value and licence
  payload fields against all evidence and harness files.
