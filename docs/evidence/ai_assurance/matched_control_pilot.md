# AI-Assisted Matched-Control Pilot (2026-12-22)

**Status: AI-only bounded pilot with a positive bounded signal -- NOT the
Campaign G2 matched-control experiment.** It does not replace the frozen G2
protocol, the full attacker lane, the hidden-vector campaign, or independent
human validation. One synthetic target, one AI lane, one protected artifact.

## Target and conditions

- Synthetic target source (unprotected condition): `control_target.py` --
  defines `SECRET = "CTRL-SECRET-7f3a9c"` and
  `hidden(x) = ((x * 17) ^ 0x5A) + len(SECRET)`.
- **Unprotected condition:** the plain source file, given to a fresh
  independent-context AI subagent.
- **Protected attempt 1 (INVALID, retained for honesty):** the same source
  built with `--package native-only` but *unbound* (no runtime pin/shard).
  Artifact 1,260,603 bytes, SHA-256
  `20b97d3c8bfc971ee46cd56cf4900ea190052c73971118712a94ee679ba5933b`.
  The AI lane recovered the secret, which is the expected client-side
  ceiling for an unbound artifact. It is not resistance evidence.
- **Protected attempt 2 (bounded signal):** rebuilt with a fresh random
  32-byte release pin and operator seal shard provisioned
  (`--package native-only`; unsigned manifest; no licence/chain/signing).
  Artifact 833,476 bytes, SHA-256
  `501eb75b1c9811713b1de543ed2757430ea1cba7c99c7a4dde7565cceca77127`;
  manifest context `operator_bound=1|pin_bound=1`. It runs
  (`CONTROL_TARGET_OK`, rc 0) with the pin/shard supplied and exits `fatal
  error` (rc 1) without them. Secret values were kept outside the attacker
  workspace and are not recorded in this repository. The workspace contained
  only the protected artifact.

## Results

- **Unprotected condition (AI lane A):** recovered `CTRL-SECRET-7f3a9c` and
  `hidden(3)=123`, confidence 1.0 (static source inspection).
- **Protected attempt 1 (unbound):** recovered `CTRL-SECRET-7f3a9c` and
  `hidden(3)=123`, confidence 0.99 -- invalid as a protection comparison.
- **Protected attempt 2 (bound):** the AI lane returned `secret: null`,
  `hidden_3: null`, confidence 0.8. Its recorded evidence: the artifact is a
  native-only NXAE2 build with the payload in `NATIVE_BLOBS['linux']`; the
  split-bootstrap fragments reconstruct artifact-side material; the manifest
  context is operator- and pin-bound; the artifact embeds only
  `sha256(pin)`, no shard file exists in the workspace, and deriving the key
  from artifact-only material fails Poly1305 authentication. It reported that
  `SECRET`/`hidden` exist only inside the encrypted native module and that it
  did not read the secrets file or build directory. It did not execute the
  artifact.

## What this does and does not show

- It is a bounded signal **consistent with factor-gated key secrecy**: with a
  pin and seal shard withheld, this one AI lane could not recover the secret
  from the artifact alone, while it recovered the unprotected source
  trivially.
- It is **not** a statistical matched-control result, not a G2 protocol run,
  not a second model/provider lane, and not evidence that a determined
  attacker with more time, tooling, source, or memory inspection cannot
  recover the payload. It measures one static-analysis pass on one trivial
  target.
- The unbound attempt remains invalid as a protection comparison and is not
  cited as resistance evidence.

## Disposition

- Ledger item B08 is **PARTIALLY_RESOLVED** (AI-assisted bounded pilot only);
  the full frozen-protocol matched unprotected control remains open.
