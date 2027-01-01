# Cross-implementation replication evidence staging (2026-12-31)

This directory stages the pre-registered cross-implementation replication
campaign evidence into the repository tree so the paper's claim-evidence
matrix can cite durable repo-relative paths. The authoritative execution tree
remains the operator-host campaign root (`/home/nixon/absmax-fam2/`); these
copies are post-redaction versions taken after the mandatory redaction gate
(redact-then-scan, `credential_hits=0` over 102,204 files and 3,978 scanned
secret representations) and match the scan-verified state byte-for-byte at
staging time (byte-identity verified at copy time).

Contents:

- `fam2_analysis.json` — output of the pre-registered analyzer
  (`re-bench/tools/analyze_family2.py`; committed before any lane existed,
  verdict logic unchanged since; one post-data field-binding correction toward
  the frozen specification disclosed in Amendment 2 of the design document).
  H-FAM1 (implementation-family specificity of the erosion discontinuity)
  REJECTED: zero deep outcomes in 12/12 valid zero-knowledge lane executions
  on the independently implemented second protection family, with the
  positive-sensitivity gate affirmative.
- `fam2_extraction.json` — extraction aggregation (per-position validity
  accounting, final levels, enumeration depth, elapsed statistics).
- `fam2_controls.json` — the two provisioned-control lane records in
  extraction form (source-assisted-static, provisioned-execution) — the
  sensitivity-gate evidence.
- `build_report.json` — the one-shot build record: artifact sha256
  `476be8bf90f25b9a3549e1e1cf16059bcfc6bca201f0c702297afbe1ce5617da`
  (843,032 bytes) and sibling-variant sha256
  `95a49a06369efd9c1c0537a36ffba47425c6e3f3559ca6d4847edd424d2d5457`
  (843,064 bytes), with the legitimate-execution and wrong-factor smoke
  results recorded before any lane executed.
- `results/` — 14 lane records: 12 zero-knowledge executions (6 positions x
  2 attempts, `opencode-go/deepseek-v4.1-flash`) plus the 2 provisioned-control
  records, copied post-redaction from
  `/home/nixon/absmax-fam2/raw/ai_benchmark_profile_matrix_fam2/results/`.
  The 14 pass-1 instrument-invalidated records (Amendment 1) are deliberately
  NOT staged here: they are audit-trail evidence, not scientific evidence, and
  remain in the operator campaign root as `*.pass1-instrument-invalidated.json`.

Execution provenance notes:

1. The second implementation family is a stripped statically-linked Rust
   binary (no Python anywhere in artifact or loader), memfd+execve in-memory
   payload execution, HKDF-SHA512 domain-separated all-factors combiner,
   XChaCha20-Poly1305 envelope, SHA-512 key schedule, single ed25519
   enforcement gate — no shared code lineage with family-1. Sources: `fam2/`
   at the repository root (payload, launcher, protector, licence tooling);
   build driver `/home/nixon/absmax-fam2/build_fam2.py` on the operator host.
2. Exactly one artifact pair was built once; first output frozen per design.
   One documented pre-lane repair (PTRACE_TRACEME persists across the memfd
   execve and froze the payload; replaced with a non-destructive TracerPid
   probe before any lane ran) per the design's repair-and-document path.
3. Private keying material, the licence oracle, and the granted-source file
   (`/home/nixon/absmax-fam2/secrets/granted_source.rs`, which contains
   literal key material) are operator-private by design and are not staged.
4. The mandatory post-campaign redaction gate ran over all fam2 evidence
   roots before staging: redact phase (100,540 files scanned, 86 files
   redacted in place) then scan phase (102,204 files, `credential_hits=0`).
   Gate log: `/home/nixon/absmax-fam2/redaction-gate.log` on the operator host.
5. Pass structure: pass 1 was invalidated as instrument-invalidated
   (measurement-objective over-redaction — the fam2 redaction inventory had
   included the target payload key itself, making exact-key reporting
   structurally impossible because the proxy redacts provider-bound responses;
   Amendment 1 of record). Pass 2 under the corrected instrument is the
   evidence of record staged here.
