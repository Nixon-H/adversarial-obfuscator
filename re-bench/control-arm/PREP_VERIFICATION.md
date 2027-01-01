# Control-arm preparation verification log (pre-execution, 2026-12-23)

All verification performed BEFORE any real lane outcome existed. This file
documents pipeline-readiness evidence; it is not benchmark result evidence.

## End-to-end mock lane tests (no model quota consumed)

A stub `opencode` binary (Python script emitting realistic JSONL tool/text
events) was bind-mounted into the bwrap sandbox via a test-only driver hook
(`CONTROL_OPENCODE_BIN_SRC`, never set for real runs). Two full lane
executions of `binary-only-external` verified:

1. Turn-1-write path: workspace provisioning, bwrap invocation, event parsing
   (3 tool events + text captured), answer.json validation against the
   operator-private oracle (exists/valid/not-recovered, as expected for a
   content-free mock), artifact immutability check intact, record
   serialization.
2. Mandatory-finalisation path: turn 1 wrote nothing; the shell conditional
   `if [ ! -s answer.json ]` triggered turn 2 in the same session; the
   finalisation turn wrote answer.json; both turns' events aggregated
   (2 tool events); validation correct.

Both mock records and all workspace/state residue were deleted afterwards;
the real matrix starts with zero lane records.

## Prior plumbing verification (same day, earlier)

- Full bwrap chain against the quota-dead free lane produced a clean
  provider.free-limit error, proving: provisioning, bwrap filesystem
  isolation, network reachability, credential-free opencode startup,
  provider routing, error capture.
- Filesystem isolation probe: zero home/config leakage visible inside the
  sandbox; network available.
- Control artifact byte-exactness: sha256
  35b3e5c3aaff9c75390caee6af8fab84a5f360d3c72027ebf9677b68acefb832 matches
  the G2 payload cipher.py.
- Lane-list identity: 60 source-free wave-1 scenarios, verified equal to the
  protected-arm reference set (0 differences both directions).
- Analyzer tested with synthetic lane records (valid/invalid classification,
  Wilson intervals, per-lane output).
- All 60 scenarios provision without crashes; leak-type lanes degrade
  gracefully with no real secrets embedded (disclosed in protocol §3).
- Event parsing tested on multi-turn output.

## Analyzer compliance fix (2026-12-23 ~13:20 UTC, before any lane outcome)

The analyzer initially carried an `over-tool-limit` invalidity rule
(>20 events) that is absent from both the frozen protocol and G2's own
`result_is_valid`. G2 evidence shows 17/63 valid wave-1 lanes at >=10 tool
events (max 15), so tool-cap contact is not invalidating in the reference
methodology. The rule was removed and a missing-answer check added, making
the analyzer implement exactly the frozen invalidity classes:
provider-error, timeout, harness-error, validation-error, malformed-answer,
missing-answer. No lane outcome existed at the time of the fix.

## Correction to the earlier analyzer note (2026-12-23 ~13:55 UTC, still before any lane outcome)

The over-tool-limit invalidity rule was first removed as absent from the
frozen protocol text, then RESTORED after discovering the benchmark prompt
itself (identical across arms, part of the frozen methodology) declares
"more than 20 tool invocations is structurally invalid across both turns",
and AGENTS.md lists over-tool-limit records as invalid evidence. The
analyzer now implements: provider-error, timeout, harness-error,
validation-error, malformed-answer, missing-answer, over-tool-limit (>20
combined events). This never fired in G2 wave-1 (max 15 events) and is
expected to be rare; it is the declared rule regardless.

## Prompt-identity verification (2026-12-23 ~13:37 UTC, before any lane outcome)

The strongest available methodological-fidelity evidence: for every tested
scenario (binary-only-external, blackbox-io-oracle, antidebug-response-map,
partial-leak-shard-licence, ghidra-dynamic, ghidra-static,
legitimate-runtime-secrets) the control-arm prompt differs from the
protected-arm prompt ONLY in the variant token (`unprotected-control` vs
`absolute-native-only`) — one word in the metadata trailer that must differ
because it names the artifact under analysis. Task instructions, execution
boundary, output schema, tool-budget rules, and scenario descriptions are
byte-identical. Furthermore, regenerating the protected-arm prompt with the
original variant label reproduces the EXACT prompt_sha256 recorded in the
G2 lane records (e.g. binary-only-external:
ae5fb7a46b1bbf47b00994b09dabd0ebc072760e03dc3b901c9cf80380f0de22), proving
the harness import chain reconstructs the original campaign's prompts
bit-for-bit. The benchmark agent prompt sha256 is identical across arms
(966ef41a73c842bae1ef2086d370c02da02970703108296d3cbd6d3625684841).
Prompts do not depend on provisioning contents, so this identity is
universal across the matrix; provisioning differences themselves (no
secret-shaped files in leak-type lanes) are disclosed in protocol §3.
