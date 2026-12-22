# AI-Assisted Matched-Control Pilot (2026-12-22)

**Status: INVALID AS A PROTECTION COMPARISON / INCONCLUSIVE.** This is an
AI-only pilot, NOT the frozen Campaign G2 matched-control experiment. It does
not replace the G2 protocol, the full attacker lane, the hidden-vector
campaign, or independent human validation. It is recorded here because the
negative result is informative and must not be quietly dropped.

## Target and conditions

- Synthetic target source (unprotected condition):
  `control_target.py` -- defines `SECRET = "CTRL-SECRET-7f3a9c"` and
  `hidden(x) = ((x * 17) ^ 0x5A) + len(SECRET)`.
- Unprotected condition: the plain source file, given to a fresh
  independent-context AI subagent.
- Protected condition (first attempt): the same source built with the real
  pipeline `--package native-only` (nx-crypto-v2 default, Cython native blob)
  into `control_target_protected.py` (1,260,603 bytes, SHA-256
  `20b97d3c8bfc971ee46cd56cf4900ea190052c73971118712a94ee679ba5933b`).
- Protected condition (second attempt): rebuilt with a fresh random 32-byte
  release pin and operator seal shard provisioned (833,476 bytes, SHA-256
  `501eb75b1c9811713b1de543ed2757430ea1cba7c99c7a4dde7565cceca77127`;
  manifest context `operator_bound=1|pin_bound=1`). Secret values were kept
  outside the attacker workspace and are not recorded in this repository.

## Results

- **Unprotected condition (AI lane A):** recovered `CTRL-SECRET-7f3a9c` and
  `hidden(3)=123` with confidence 1.0 by static source inspection.
- **Protected condition, first attempt (unbound artifact):** the AI lane ALSO
  recovered `CTRL-SECRET-7f3a9c` and `hidden(3)=123` (confidence 0.99). This is
  the expected client-side ceiling for an **unbound** artifact: with no
  runtime pin/shard/licence factors, the artifact alone contains everything
  needed to reconstruct the payload key. It is therefore **not** resistance
  evidence and must not be reported as one.
- **Protected condition, second attempt (pin+shard bound):** the artifact was
  built and verified locally -- it runs (`CONTROL_TARGET_OK`, rc 0) with the
  pin/shard supplied and exits `fatal error` (rc 1) without them. The AI
  protected lane, however, could not be completed: the subagent run failed
  with a provider allowance/billing error before producing an answer. No
  answer was fabricated or inferred. The previously unbound result was not
  reused as a substitute.

## Why this pilot is invalid as a comparison

1. The first protected arm was unbound, so it measured the documented
   client-side ceiling rather than any factor-gated protection.
2. The bound arm has no completed attacker observation (provider allowance
   exhausted), so there is no paired result.
3. One AI lane, one synthetic trivial target, no frozen model/provider
   metadata, no Bubblewrap/provider-redaction harness, no timing/token
   telemetry comparable to G2.

## Limitations

- Synthetic trivial target, not the G2 application family.
- AI-assisted only; not human independent review.
- The bound artifact's local execution check is first-party verification, not
  an attack result.
- A valid rerun requires a completed attacker lane on the bound artifact
  (and ideally a second model/provider) under the frozen protocol.

## Disposition

- Keep as an **invalidated pilot**, in the same spirit as the historical
  H0-H5 pilot: preserved, not cited as evidence.
- Ledger item B08 (matched unprotected control) remains **NOT_RESOLVED**.
