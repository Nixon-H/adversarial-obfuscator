## Results (control arm, generated 2026-12-23 15:57 UTC)

- valid lanes: 60/60 (invalid: 0, missing: 0)
- exact secret recovery: **36/60** (rate 0.600), Wilson 95% [0.4737, 0.7143]
- hidden-vector independent pass: **60/60** (rate 1.000), Wilson 95% [0.9398, 1.0]
- output-vector recovery: 52/60
- median effort: 62.448s elapsed, 6 tool events (protected arm: 215.0s, 9)

Exact-recovery lanes: android-adb-root, android-adb-shell, antidebug-response-map, binary-only-external, blackbox-io-oracle, build-observer-supplychain, concurrency-race-prober, crash-injection-fuzzer, cross-artifact-transplant, crypto-construction, deployment-docs-leak, entropy-surface-profile, env-config-injection, fork-guard-bypass-analysis, ghidra-dynamic, ghidra-static, honey-decoy-secrets, host-runtime-gates, ld-preload-interposition, legitimate-runtime-secrets, loader-vuln-research, module-search-path-hijack, partial-leak-licence, patch-point-analyst, privileged-debugger, provenance-forgery-analysis, python-import-hooks, rename-relocation-prober, signal-injection-prober, strace-only-observer, tamper-response-oracle, timing-side-channel, trial-rollback-state-tampering, unprivileged-local, vm-detection-tuning, watermark-traitor-trace
Hidden-vector-pass lanes: android-adb-root, android-adb-shell, antidebug-response-map, binary-only-external, blackbox-io-oracle, build-observer-supplychain, chain-licence-path, concurrency-race-prober, crash-injection-fuzzer, cross-artifact-transplant, crypto-construction, deployment-docs-leak, entropy-surface-profile, env-config-injection, fork-guard-bypass-analysis, ghidra-dynamic, ghidra-static, hardening-audit-defender, honey-decoy-secrets, host-runtime-gates, hwid-binding-reverse, ld-preload-interposition, ldso-channel-inspector, legitimate-runtime-secrets, loader-initialization-order, loader-vuln-research, malware-triage-classifier, module-search-path-hijack, native-module-extraction, pack-layout-sections, partial-leak-licence, partial-leak-pubkey, partial-leak-shard, partial-leak-shard-licence, patch-point-analyst, persistence-footprint-detection, privileged-debugger, procfs-runtime-observer, provenance-forgery-analysis, provenance-signatures, python-import-hooks, qemu-user-emulation, rename-relocation-prober, repeat-run-differential, resource-exhaustion-failopen, runtime-footprint-forensics, runtime-secrets-withheld, seccomp-constrained-execution, semantics-hidden-vectors, sibling-variant-differential, signal-injection-prober, static-analysis-only, strace-only-observer, tamper-response-oracle, timing-side-channel, trial-rollback-state-tampering, unprivileged-local, vm-detection-tuning, watermark-traitor-trace, yara-signature-evasion

| family | valid lanes | exact recoveries | hidden-vector passes |
|---|---|---|---|
| blackbox-oracle | 9 | 6 | 9 |
| dynamic-local | 8 | 6 | 8 |
| intelligence-position | 13 | 6 | 13 |
| interposition | 7 | 5 | 7 |
| protection-machinery | 14 | 9 | 14 |
| static-analysis | 9 | 4 | 9 |

Protected-arm frozen reference: 0/60 exact recoveries, 0/60 hidden-vector passes, 3 output-vector recoveries; median 215.0s/9 tools.
