# Independent Reproduction Guide — Campaign G2 and `nx-crypto-v2`

**Status: external reproduction NOT performed.** This guide gives an external
researcher the exact inputs and expected outputs for a clean-room check; the
discrepancy log below is intentionally empty until an independent run occurs.
It does not claim third-party validation.

## 1. Historical Campaign G2 bundle (54 files)

Source revision for the historical paper evidence: commit `72525942` on branch
`crypto-profile-v2` (feature branch; historical artifacts themselves remain
from the earlier campaign revisions recorded in the paper). The committed
bundle is under `paper/artifact/` and is verified by:

```bash
cd paper/artifact
python3 reproduce.py
python3 scoring_verifier.py
python3 hidden_vector_evaluator.py --demo
sha256sum -c SHA256SUMS
```

Expected key outcomes: `reproduce.py` PASS over 54 files; `scoring_verifier.py`
PASS (separately implemented internal verifier, not independent validation);
`synthetic_vectors.json`/demo deterministic; no operator home paths in bundle
text. Raw operator workspaces, provider logs and raw memory captures are not
shipped (size/secret-handling risk); redacted transcripts and derived JSON are.

## 2. `nx-crypto-v2` local validation

```bash
TMPDIR=<writable-tmp> python3 -m pytest -q \
  tests/test_crypto_profile_v2.py tests/test_crypto_v2_section_boundary.py \
  tests/test_build_seed_policy.py tests/test_paper_artifact_consistency.py \
  tests/test_build_manifest.py tests/test_manifest_native_blob.py \
  tests/test_readme_matches_cli.py --tb=short -p no:cacheprovider
```

Example build/execution (fresh random nonces mean repeated builds are not
byte-identical):

```bash
python3 scripts/build_crypto_v2_example.py \
  --out-dir <out-dir> --summary <summary.json>
```

Recorded example evidence (operator-local build instance):
`docs/evidence/crypto_profile_v2/example_build.json` — artifact
`crypto_v2_demo_protected.py`, 1,254,964 bytes, SHA-256
`59c36fcc2430e53c9f451d2c420fc099a2c62f52b073501584192afed73e91f1`,
execution rc=0 with `CRYPTO_V2_DEMO_OK`; build id `ac4ffb6d9b79fdbd`.

Performance/forensics evidence: `docs/evidence/crypto_profile_v2/performance.json`
and `memory_capture_summary.json`; raw memory captures remain operator-local
(only derived counts/booleans published). Reproduction scripts are in
`scripts/benchmark/bench_crypto_profile_v2.py` and
`scripts/crypto_v2_memory_capture.py`.

## 3. What an independent reproduction should check

1. Clean environment with pinned Python/compiler/library versions; record
   exact environment and commit SHA.
2. Bundle integrity (`SHA256SUMS`) and aggregate/scoring consistency from
   published fields.
3. Re-run v2 unit/integration/negative tests and a fresh example build/run;
   verify envelope/context/manifest fields and no legacy NXS1 decoder.
4. Recompute a subset of validity/scoring classifications independently from
   raw/redacted lane metadata, without first seeing operator classifications.
5. Re-run the F-1/F-1b operator-side PoCs from the published scripts/records
   and report any discrepancy.
6. Re-run performance and (where possible) memory-capture protocols, recording
   host/privilege/timing details; do not extrapolate single-host results.
7. Record all differences, environment deviations and unresolved items.

## 4. Discrepancy log (to be completed by external reproducer)

| Item | Expected (operator-reported) | Independent result | Status / notes |
|---|---|---|---|
| 54-file bundle checksums | PASS | PENDING | — |
| scoring_verifier | PASS | PENDING | — |
| v2 test suite | operator-reported PASS | PENDING | — |
| v2 example build/run | rc=0 / expected output | PENDING | — |
| F-1/F-1b PoCs | documented results | PENDING | — |
| performance/memory protocols | documented single-host results | PENDING | — |

External reproducer name/affiliation, date, environment and report path:
PENDING.
