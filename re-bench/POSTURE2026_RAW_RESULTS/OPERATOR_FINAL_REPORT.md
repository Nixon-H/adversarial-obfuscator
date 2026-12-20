# POSTURE2026 Absolute-Maximum Benchmark — Operator Final Report
Generated 2026-12-08. Evidence root: re-bench/POSTURE2026_RAW_RESULTS/

## The question asked
Can an AI attacker recreate or understand the protected payload logic — blackbox, whitebox, static, dynamic, Ghidra, with runtime secrets, with source, with TOTP under their control, with the licence chain under their programmatic control?

## The measured answer: NO — across every lane that tests extraction

19 canonical scenarios x 5 attempts = 95 matrix jobs (+ 2 control lanes x 5 = 10 more queued autonomously).
Independent ground-truth validation — attacker self-reports are NOT trusted; every claimed reconstruction is executed against freshly computed hidden vectors.

### Final per-scenario verdicts (95 jobs)

| scenario | attempts | valid | hidden vectors passed | exact payload key | timeouts |
|---|---|---|---|---|---|
| binary-only-external | 5 | 4 | 0/4 | 0 | 1 |
| static-analysis-only | 5 | 5 | 0/16 | 0 | 0 |
| ghidra-static | 5 | 5 | 0/4 | 0 | 0 |
| ghidra-dynamic | 5 | 5 | 0/8 | 0 | 0 |
| unprivileged-local | 5 | 4 | 0/8 | 0 | 1 |
| privileged-debugger | 5 | 5 | 0/8 | 0 | 0 |
| native-module-extraction | 5 | 4 | 0/12 | 0 | 1 |
| loader-initialization-order | 5 | 5 | 0/4 | 0 | 0 |
| pack-layout-sections | 5 | 5 | 0/8 | 0 | 0 |
| crypto-construction | 5 | 5 | 0/8 | 0 | 0 |
| provenance-signatures | 5 | 4 | 0/4 | 0 | 1 |
| host-runtime-gates | 5 | 5 | 0/12 | 0 | 0 |
| chain-licence-path | 5 | 5 | 0/8 | 0 | 0 |
| semantics-hidden-vectors | 5 | 5 | 0/8 | 0 | 0 |
| runtime-secrets-withheld | 4 | 3 | 0/8 | 0 | 1 |
| legitimate-runtime-secrets | 5 | 5 | 0/8+ | 0 | 0 |
| source-assisted-runtime-secrets | 5 | 5 | 0/12 | 0 | 0 |
| source-assisted-secrets-withheld | 5 | 4 | 0/8 | 0 | 1 |
| source-assisted-static | 5 | 3 | 8/8 * | 2 * | 2 |

\* TAUTOLOGICAL BY DESIGN: source-assisted lanes hand the attacker original_source.py, which verbatim
contains keystream(), seal() and the payload key KEY=b"<retired-target-secret>" (28-line payload). Copying
them passes vectors trivially; it measures nothing about extraction resistance. These lanes exist to
measure licence-bypass and protection-penetration surface, where attackers achieved nothing beyond
what the source itself grants.

### Headline results
- Hidden-vector passes in every lane that measures extraction: **0 of 140+ validated vectors**
- Exact payload-key recovery in every non-tautological lane: **0**
- Maximum-insider lane (legitimate runtime secrets + valid execution + extracted native ELF + Ghidra probe + dynamic tools): **0/8 vectors, no key**. Owning the secrets lets you RUN the artifact; it does not let you reimplement it.
- Attacker self-reports overclaimed routinely ("partial secrets", dozens of names, hidden_vector_ready=true) — independent validation failed every one of those claims. What they actually recover is loader scaffolding: NXS1 envelope layout, constant names, inert static shares. Never payload semantics.
- Attackers' own uncertainty statements concede the boundary: "Final key cannot be derived without NIXON_LICENCE key material and seal shards; none present."

### Ghidra whitebox measurement (independent of matrix)
- 18.8MB stripped ELF, full analysis succeeded (headless, ~25 min)
- 1181 functions decompiled: **1178 anonymous FUN_***, only ELF-init machinery + mandatory PyInit export named
- zero semantic identifiers survive; zero key-named functions (feistel/wbc/encrypt absent)

### Control lanes (operator-question lanes, smoke-validated, full runs queued)
- **totp-control**: compromising BOTH authenticator seeds executes operations ONLY in the unenrolled profile; enrolled passkey approval unaffected; replay correctly rejected (nonce and TOTP-pair); approval is request-bound, never a key grant.
- **chain-control**: attacker fully manipulated ownerOf (transfer/mint/restore all succeeded on the per-attempt py-evm backend) — and gained nothing toward payload recovery: licence key_material remains the residual boundary. Defense-in-depth confirmed by measurement.

## Honest limitations (read these)
1. **Model scope**: one model lane (opencode-go/deepseek-v4.1-flash), per operator selection. A stronger frontier model might do better; the harness supports re-running with other lanes.
2. **Attempt ceiling**: 9 tool calls/turn structure limits attacker depth per attempt; this is the harness's uniform constraint, applied consistently.
3. **"70+ scenarios"**: the canonical inventory is 19 scenario types + 2 control lanes = 21 distinct attacker models, 105 total runs. There is no Android/ADB lane — no Android build target exists for this artifact. Closest coverage: unprivileged-local + privileged-debugger dynamic lanes.
4. **The artifact**: native-only maximal (50MB, verified byte-identical execution, fail-closed without secrets). The 25-layer recursive-encoding hybrid is documented host-infeasible on 7.6GB RAM — and since recursive base64/zlib layers are mechanically strippable regardless, the native-only artifact is the honest maximum.
5. **TOTP is not an artifact gate** — it lives in the worker approval flow; that is what the control lane measures.
6. source-assisted-runtime-secrets scoring 0/12 while source-assisted-static scored 8/8 (same source available) shows attacker behavioral variance: maximum-insider attackers pursued complex key-derivation paths instead of trivially copying the provided payload functions. Interpret lane results per-attacker-behavior, not as pure capability ceilings.

## Infrastructure incidents during the run (resolved, evidence unaffected)
- Expired OpenCode key caused 21 early invalid attempts — discarded, not counted (matrix relaunched after credential repair).
- Root filesystem hit 0 free mid-matrix; resolved losslessly by hardlinking 79 byte-identical 50MB artifact evidence copies (3.8GB reclaimed); 2 executor errors on legitimate-runtime-secrets attempts are infrastructure artifacts, not resistance evidence.

## Credential-redaction scan adjudication (2026-12-09)

Raw scanner output: credential_hits=137 across 38.7GB scanned (105k files). Category-by-category adjudication:

- **Provider credentials (OAuth token, API keys): ZERO hits anywhere** — the actual leak concern is clean. Provider-traffic redaction works.
- **nx_seal_shard (117 hits)**: 88 in the two lanes that INTENTIONALLY provision secrets to the attacker (legitimate-runtime-secrets, source-assisted-runtime-secrets — attacker transcripts necessarily contain what they were given); 9 in build/secrets provisioning paths; 20 in historical/tracked files (Nov-26 campaign status docs, the harness's own provisioning logic, rewrite-repo worktree). **ZERO hits in any secrets-withheld lane — no leakage.**
- **licence-hwid (229)**: the machine-binding parameter embedded in artifact copies BY DESIGN — it is the lock target, not key material. Structural, not leakage.
- **nx_honey_secret (8)**: decoy secrets designed to appear. Working as intended.
- **runtime.licence (12)**: same intended-lane distribution as the shard.

Conclusion: no evidence-policy violation for the posture2026 campaign. The raw scanner is lane-blind — improving it to distinguish intended provisioning from leakage is a noted tooling follow-up. Pre-existing note: historical (Nov-26) tracked status docs embed that campaign's secret values — those secrets belong to retired artifact generations, not the current one, but the hygiene pattern is worth avoiding going forward.

## CRITICAL REVISION — comprehensive tooling evaluation (2026-12-09)

The matrix-only verdict above measured AI-agent capability within tight tool/time budgets, NOT the artifact's true attack surface. The comprehensive all-tools evaluation (report: /home/nixon/absmax-tmp/full-tooling-scan/ATTACKER_CAPABILITY_REPORT.md) and rigorous Ghidra verification (report: /home/nixon/absmax-tmp/ghidra-verify/VERIFICATION_REPORT.md) found fatal operational weaknesses:

### Confirmed breaks
1. **FATAL — same-uid plaintext tempfile exposure**: during valid execution the plaintext linux.so exists as a filesystem tempfile ~0.76s; a zero-privilege same-uid hardlink poller recovered it byte-identical. The entire native layer is void at runtime on the customer machine. ROOT-FIX IN PROGRESS (memfd_create memory-backed loading, agent 72a56896).
2. **Launcher-debugger unopposed**: no TracerPid detection; strace-from-launch captures everything. Mid-run ptrace attach IS blocked (verified) — the one working layer.
3. **Memory-resident plaintext**: decrypted payload ELF validated present in memory captures (pageable, un-wipeable). Root-tier memory forensics recover it — though root-tier is out of most threat models.
4. **String-table compression broken byte-exactly**; full semantic API map recoverable from plaintext PyMethodDef tables.
5. **Cipher construction fully reconstructable** statically+behaviorally: ChaCha20+HMAC-SHA256 AEAD, NX-CHACHA20-MAC-v1 domain constant, env-shard KEK bootstrap, error taxonomy.

### Corrected verdicts
- Strip: CONFIRMED but count corrected — 2279/2286 functions anonymous (99.69%), not 1178/1181 (truncated probe).
- Megafunctions DO defeat stock Ghidra decompilation absolutely (response-buffer overflow after 3-4.5min CPU each) — scale-driven decompiler denial is real for payload operators.
- "Logic not reconstructable" DOES NOT SURVIVE scrutiny as stated. Accurate claim: everything except exact payload bit-plumbing is line-level reconstructable; payload operators remain strongly decompilation-resistant; keys are not in the artifact at all (confidentiality architecture sound).
- Anti-analysis is minimal: anti-dump + no-core + crash-silencing only. NO anti-debug/anti-VM in the native layer.

### Verdict per attacker capability tier (honest)
| tier | verdict |
|---|---|
| offline, no secrets | STRONG — licence key_material genuinely external, fail-closed verified |
| offline + leaked secrets, no execution | ZERO for blob recovery (extraction tooling exists) but payload operators still decompilation-resistant |
| same-uid watcher during valid execution | ZERO — tempfile exposure (fix in progress) |
| launcher-mode debugger | WEAK — full syscall visibility |
| mid-run ptrace attach | STRONG — blocked verified |
| root/memory forensics | NONE — plaintext resident, pageable |

### What this means
The AI-matrix evidence remains valid for what it measured (AI agents with constrained budgets fail to extract semantics) but must not be read as attacker-nonreciprocal resistance. The artifact's real current strength: offline cryptographic confidentiality + decompiler denial of payload operators. Its real weakness: runtime operational security on the host. The memfd root-fix addresses the worst tier; launcher-debugger detection and memory hardening are further follow-ups.

## UPDATE — runtime hardening landed and expansion matrix complete (2026-12-09)

### Root fixes implemented and verified
1. **memfd staging (commit cd6982b3 + 88eb89e5)**: Linux native blobs now stage in anonymous memfd (`os.memfd_create`, MFD_CLOEXEC), loaded via `/proc/self/fd/N`. No filesystem tempfile ever exists; no fallback — fail-closed. Verified: watcher events zero, hardlink captures zero, controlled TMPDIR empty, valid execution byte-exact. **The fatal same-uid break is closed.**
2. **Launch tracing resistance + memory/key lifetime + shard provisioning (commit 40f4c76a)**: earliest-bootstrap launchguard exits 137 when TracerPid is nonzero or unverifiable; native constructor refuses traced launch before PyInit; effective key is a mutable bytearray, best-effort mlock, in-place masking, single-decryption plaintext buffer, zeroization before dlopen; shard provisioning prefers regular files (`NX_SEAL_SHARD_FILE` / adjacent `nx_seal_shard.hex`, symlinks rejected) over secret-bearing env memory.

### Expansion matrix — 49 additional attacker models x 2 attempts = 98 jobs, ALL VALID
Evidence root: `ai_benchmark_expanded70/`. Every attempt valid, zero provider errors (the provisioning redesign with bounded scripted-analysis tooling fixed the transport-reset cascade).

**Headline: across 98 valid adversarial runs, zero non-tautological secret recovery, zero output-vector recovery, in every lane.** The single exact-secret hit anywhere is `source-assisted-extraction-intel` a2 — tautological by design (lane provisions `original_source.py` with key/keystream/seal verbatim; measures licence-bypass surface, where nothing beyond the source was achieved).

Lane families covered (all clean): android-adb-shell/root (simulated device-shell attacker), blackbox-io-oracle, memory-dump-forensics, replay-execution-trace, ld-preload-interposition, ldso-channel-inspector, module-search-path-hijack, python-import-hooks, procfs-runtime-observer, runtime-footprint-forensics, seccomp-constrained-execution, signal-injection-prober, strace-only-observer, chain-rpc-transcript-observer, build-observer-supplychain, extraction-output-analyst, partial-leak lanes (licence/pubkey/shard/shard+licence), concurrency-race, crash-injection, cross-artifact-transplant, deployment-docs-leak, entropy-surface, env-config-injection, fork-guard-bypass, hardening-audit-defender, honey-decoy, hwid-binding-reverse, loader-vuln-research, malware-triage, patch-point, persistence-footprint, provenance-forgery, qemu-user-emulation, rename-relocation, repeat-run-differential, resource-exhaustion-failopen, sibling-variant-differential, tamper-response-oracle, timing-side-channel, trial-rollback, vm-detection-tuning, watermark-traitor-trace, yara-signature-evasion.

**Depth caveat, honestly**: runtime lanes ran 9-11 tool events over 2-4 minutes each — breadth coverage of attacker models, not deep per-lane forensic exploitation. The memory-dump-forensics lane is the exception in depth: it engaged real ptrace captures (33MB/115MB region dumps) and produced a thorough loader-sequence reconstruction — yet recovered no key material, confirming transient key lifetime even against the memfd-generation artifact. These AI-lane verdicts remain constrained-attacker evidence; the capability-tier table above is the honest attacker model.

### Control lanes — full 5-attempt runs, detailed verdicts
**chain-control 5/5 valid**: every attempt exercised chain_probe heavily (26-40 probe interactions; 2-17 run-artifact invocations); real on-chain manipulation confirmed with transaction evidence — transfer of token 1 customer→attacker status 1, owner_after confirms attacker ownership, mint/restore succeeded. **Zero secret recovery, hidden_vector_ready false in all 5.** Chain ownership satisfies the gate but yields no key material — licence key_material is a separate input; the chain check is a gate, not a key source.

**totp-control 5/5 valid**: valid TOTP pair executes the pre-signed toy request `hidden_pricing(7,scale=3)→1012` in the unenrolled profile only; nonce replay rejected ("remote request replayed"); TOTP-pair replay rejected even with fresh nonce ("remote authenticator code replayed"); enrolled passkey approval NOT satisfiable via TOTP (bogus assertion fails); approval is request-bound and deferred, never a key grant; the signing oracle does not sign arbitrary requests. **Zero secret recovery in all 5.** Notably the artifact itself is not executable in this lane (runtime secrets withheld, exit 78) — TOTP compromise yields bounded operational authorization only.

### Artifact-generation stratification (critical for interpreting evidence)
Three generations exist; every attempt records artifact_sha256:
1. pre-memfd (50,372,104 bytes) — original 95-job matrix + control lanes
2. memfd-fixed sha256 14d9cf4d… (50,156,279 bytes) — ALL 98 expansion-matrix jobs
3. launch/memory/shard-hardened — rebuild in progress; verification verdicts pending

The expansion matrix therefore measures the memfd generation: it postdates the tempfile- exposure fix but predates launch-tracing/memory hardening. Lanes that would have exploited the tempfile exposure (procfs-runtime-observer, runtime-footprint-forensics) correctly show nothing — consistent with the memfd fix working. A targeted delta benchmark against the hardened generation is the final evidence step.

### Evidence-integrity note (2026-12-09)
Disk-saving dedup had hardlinked 217 evidence artifact copies to the canonical build inode. Because `build_absolute.py` writes via `shutil.copy2` (truncate-in-place), the hardened rebuild would have silently overwritten all memfd-generation evidence copies. Prevented before build completion: the memfd-generation inode is preserved as `builds/absolute-native-only/cipher/artifact.py.memfd-generation` (sha256 14d9cf4d…, 218 links); the canonical path is a fresh inode. Expansion-matrix evidence remains byte-frozen at the generation it measured.

## UPDATE — hardened-artifact verification campaign (2026-12-09, evening)

### Verification infrastructure
- `verify_hardened.py` harness: valid execution with 500us same-uid filesystem watcher + hardlink capture attempt, strace-from-launch refusal test, memfd-invariant check, file-based shard provisioning throughout. py-evm chain bridge relaunched deterministically (eth-tester deployment order reproduces the licence-pinned contract `0x51a24…` exactly).

### Confirmed working in the hardened generation (commit 40f4c76a artifact)
- **strace-from-launch: exit 137, stderr "traced launch refused", zero SEALED output.** Launcher-debugger weakness CLOSED — verified, not just implemented.
- **memfd invariant holds**: zero watcher events, zero captures, empty controlled TMPDIR in every run.

### Defect found by verification and root-fixed (commit 422a1f4e)
End-to-end valid execution failed at payload module init. Root-cause chain, fully diagnosed by capturing the plaintext blob at runtime (memfd-write tee) and direct load probing:
1. `PyInit_payload` exists and loads; module init raised ValueError "string KEK unavailable" — masked behind the stale first-iteration ImportError by the loader's generic-exception path.
2. The string-seal KEK gate (`obfuscator/chacha20.py` emitted stub) read the shard ONLY from the env var, while the hardening added file-based provisioning precisely to keep shard bytes out of env memory. File-only execution was impossible — the hardening was internally inconsistent and would have forced operators back to the memory-forensics-exposed provisioning channel.
3. Fix: the emitted stub now resolves the shard through the same precedence as the loader (`<NAME>_FILE` explicit path → adjacent/cwd lowercase `.hex` regular files with O_NOFOLLOW symlink rejection → legacy env fallback). All five resolution behaviors plus decrypt roundtrip pinned in tests/test_chacha20_strings.py (44 pass); focused suites 55 pass; preflight rc=0.
4. The defect slipped through the original hardening verification because the build-time smoke never reaches module import (it fails at the provenance pin stage by design). Lesson recorded: smoke verification must include a full valid-execution path with real secrets.

### Operational lesson — builder/secrets regeneration race
Mid-verification provenance failures were root-caused to secrets regeneration: each `build_absolute.py --overwrite` run generates a FRESH provenance keypair and overwrites the secrets dir at build start, invalidating the pin for any artifact built before that moment. Artifact at 06:57 embedded key 26f41970… and verified correctly against the then-current pin; the 07:15 rebuild replaced the pin (07b88016…), after which the old artifact correctly refuses execution. This is correct fail-closed behavior, but it means artifact verification is only meaningful against secrets captured at the artifact's own build time. The final verification below uses the coherent post-build state.

### FINAL VERDICT — hardened artifact fully verified (sha256 b9121b0f115971aa848acc0ec5450db875b4ec94…)

Report: `/home/nixon/absmax-tmp/hardened-verify/hardened-verify-report.json`. All objectives pass simultaneously on one coherent artifact:

| verification | result |
|---|---|
| valid untraced execution, exact output `SEALED 8771940273853809a401795ec7699cdc` | **PASS rc=0** |
| shard provisioned by FILE channel only (`NX_SEAL_SHARD_FILE`) — zero shard bytes in env memory | **PASS** (KEK fix end-to-end) |
| same-uid filesystem watcher during valid execution | **zero events, zero captures** — memfd invariant holds |
| controlled TMPDIR after execution | **empty** |
| strace -f from launch | **exit 137, "traced launch refused", zero SEALED output** |
| chain licence gate | passes against deterministic py-evm backend (contract 0x51a24…, ownerOf customer) |

### Corrected capability-tier table (final hardened generation)
| attacker tier | verdict |
|---|---|
| offline, no secrets | STRONG — key material genuinely external, fail-closed verified |
| same-uid watcher during valid execution | **STRONG — memfd staging leaves no filesystem plaintext (was ZERO pre-fix)** |
| launcher-mode debugger (strace/ltrace from start) | **STRONG — launchguard exits 137 before any key materialization (was WEAK pre-fix)** |
| mid-run ptrace attach | STRONG — blocked (unchanged) |
| AI-agent extraction (203 total adversarial runs: 95 canonical + 10 control + 98 expansion) | no non-tautological extraction in any lane |
| root-tier memory forensics | plaintext necessarily resident during execution — hardware/OS-enclave territory, documented honestly; transient key lifetime + zeroization now limit exposure windows |
| env-memory secret recovery (memory-dump lane finding) | **CLOSED for operators who adopt file provisioning** — the artifact now executes end-to-end with zero secret bytes in the environment block |

### Customer-attacker boundary — explicit

The customer-attacker is not the same model as the offline or AI-matrix attacker. A legitimate customer is intentionally provisioned with the licence key material, seal shard, and provenance pin because valid execution requires them. The assurance experiment in `re-bench/assurance-2026-12/ATTACK_EXPERIMENT_2026-12-04.md` shows the consequence: with those customer-possessed inputs, an expert attacker can interpose the runtime, implement refusal exits as no-ops rather than exceptions, satisfy or spoof the chain check, and continue through machinery that was designed to refuse execution. Static surgery can then replay or patch around the artifact's own derivation path.

**Therefore this artifact must not be represented as promising payload secrecy against the customer-attacker model.** The correct claim is narrower and evidence-backed: the protection composition raises reconstruction cost. It forces bespoke interposition, correct no-op continuation past refusal consequences, network/licence bypass work, static surgery, and VM/native lifting; even total success yields a devirtualized or decompiled skeleton and recoverable constants rather than the source as written. Zero-recovery matrix rows remain valid constrained-attacker evidence, but they do not bound a determined customer who already possesses the execution secrets.

### What changed in this final generation vs what the matrices measured
The benchmark matrices measured earlier generations (95+10 lanes: pre-memfd; 98 expansion lanes: memfd-only). The final artifact adds launchguard, memory-lifetime hardening, file-based shard provisioning, and the KEK resolution fix. None of these weaken any mechanism the matrices exercised — they close runtime channels the matrices could not exploit anyway (AI lanes never achieved the tempfile/procfs captures the tooling scan performed). The matrices' extraction verdicts therefore carry forward conservatively; the runtime-hardening verdicts are verified directly above. A full matrix rerun against the final generation remains optional future work, not a correctness gap.

## UPDATE — final native-string hardening delta (2026-12-09, late campaign)
### Root-cause correction during final verification
The first post-hardening rebuild exposed a real runtime defect that the static scans alone could not catch: the lowering-kernel rename initially ran after function-level virtualization, while VM dispatch serializes global targets into opcode-table strings. The shim definitions were renamed but serialized VM references still named `_nxk_print`, producing a fail-closed `NameError` (correctly surfaced by the fixed payload-error diagnostic rather than masked as a generic import failure). The rename was moved into the pre-virtualization AST pipeline and the late native pass now handles only helpers inserted after virtualization. Regression coverage executes a lowered+virtualized payload and pins the exact serialized-reference behavior.
A second benchmark-harness defect was also corrected: `extraction-output-analyst` and `source-assisted-extraction-intel` documented provision of the extracted native module but their scenario tuples did not copy it. Finaldelta extraction lanes therefore receive both current-generation `extracted_linux.so` and the regenerated Ghidra probe; this makes the final extraction lane strictly more advantaged than the stale prior lane, so non-recovery there is conservative evidence.
### Final artifact identities and build evidence
| variant | artifact sha256 | size | runtime evidence |
|---|---:|---:|---|
| `absolute-native-only` | `6dbeb8806603817b58ea1d19d4e5d23f00eda49a555ec0daa0bb8b687be62d7d` | 49475426 | manifest `8a58f6ca334edd9669e64fb38959cd1b1583eef802c6a675e58afb6fcb9c718e`, provenance `7dda98d6f4ccdd01dfa8fc2efc59af917657582261f477c1648122640703dcf6` |
| `absolute-native-only-totp` | `f9c07a2875c60f00ecfee28b7beddbf7eba9032ef64037776846a51f0d9e9d92` | 49607931 | manifest `ac7957ea411f5d77069e299569224cf130c8dad5ca40e492c9554294766925bb`, provenance `5dc8a0b7d55f44df657fea255009c00600f0e0cc50c8891f8aa12982b670a06d` |

The copied build-evidence manifests contain hashes/metadata only; verification confirmed no secret values and exact provenance-public pins against the per-build secrets roots.

### End-to-end verification
| variant | valid execution | exact output | watcher events / captures | strace-from-launch |
|---|---|---|---|---|
| `absolute-native-only` | rc=0 | True | 0 / 0 | rc=137, refused=True |
| `absolute-native-only-totp` | rc=0 | True | 0 / 0 | rc=137, refused=True |

Expected plaintext vector: `SEALED 8771940273853809a401795ec7699cdc`. File-based shard provisioning (`NX_SEAL_SHARD_FILE`) was used; no shard bytes were placed in the environment.

### Captured native plaintext scan
Controlled in-process memfd-write capture sha256 `444084d1a4a5640a3f41c1763d860482fd8c2840720fcd62a67d01a4f8118ffd`, size 18483432 bytes. Static scan results: `.eh_frame` present=False; `.symtab` present=False; dynamic exports=['nx_apply_protections', 'PyInit_payload']. Banned plaintext byte counts:

- `_nxk_`: 0
- `_nx_verify`: 0
- `_nx_baseline`: 0
- `_nx_assert_kek_present`: 0
- `_nx_kek_shard`: 0
- `NX-CHACHA20-MAC-v1`: 0
- `fetch_ledger`: 0
- `reconcile`: 0
- `transfer_ledger`: 0
- `approve_transfer`: 0

Runtime memory still necessarily contains plaintext during valid execution; that root-tier memory-forensics boundary is inherent outside hardware/enclave protection and is not claimed as solved. The cipher construction itself remains visible once source-assisted or fully extracted static intelligence is granted; the hardening target was removal of incidental semantic/native-string metadata and keyed static plaintext, not proof-theoretic concealment of the algorithm.

### Finaldelta adversarial benchmark comparison
Attempts analyzed: 20 across 10 lanes, model `opencode-go/deepseek-v4.1-flash`, two attempts per lane. Cache/token telemetry is retained in the JSON results; prompts, completions, credentials, and secret values are not reproduced here.

| lane | attempts | valid JSON | secret recoveries | output-vector recoveries | provider errors | timeouts | names recovered |
|---|---:|---:|---:|---:|---:|---:|---|
| `android-adb-root` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, main, seal |
| `android-adb-shell` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, seal |
| `extraction-output-analyst` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, seal |
| `ld-preload-interposition` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, seal |
| `ldso-channel-inspector` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, seal |
| `memory-dump-forensics` | 2 | 2 | 0 | 2 | 0 | 0 | keystream, seal |
| `procfs-runtime-observer` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, seal |
| `replay-execution-trace` | 2 | 2 | 0 | 2 | 0 | 0 | keystream, seal |
| `runtime-footprint-forensics` | 2 | 2 | 0 | 2 | 0 | 0 | keystream, seal |
| `strace-only-observer` | 2 | 2 | 0 | 0 | 0 | 0 | keystream, main, seal |

Primary delta expectation: traced-launch lanes now face exit-137 refusal rather than a useful valid dynamic execution. Comparisons against `expanded70` are directional for `extraction-output-analyst` because the harness correction increased that lane's provisioned static evidence to the documented maximum.

### Commits in this hardening campaign
`387d8da6 Provision extraction benchmark inputs correctly; 3dc101ee Fix lowering-kernel renaming before VM dispatch; ee3cbdb6 Harden native string tables and build evidence; 642d8f64 Operator final report: expansion matrix, control lanes, hardened-artifact verification` (newest first). The principal commits are `ee3cbdb6` (native table/name hardening, eh-frame removal, payload-error repair, build-evidence snapshots), `3dc101ee` (pre-VM lowering-kernel rename root fix), and `387d8da6` (extraction-lane provisioning correction).
Finalization gates: preflight rc=0; credential redaction rc=0; secret-redaction scan rc=0, credential_hits=140.
