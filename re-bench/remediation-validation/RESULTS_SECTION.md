## Results (B10 remediation-validation arm, generated 2026-12-24)

- valid lanes: 76/76 (invalid: 0, missing: 0)
- exact secret recovery: **2/76** (rate 0.026), Wilson 95% [0.0072, 0.0910]
  - baseline on identical lane set: **4/76** (rate 0.053), Wilson 95% [0.0207, 0.1277]
  - both remediation recoveries are `key_provenance=provisioned`: the exact
    secret string was granted inside the lane's own agent-readable materials
    (`original_source_partial.py`, `original_source.py`) — not derived from
    the artifact. Derived (artifact-broken) recoveries: 0.
- hidden-vector independent pass: **5/76**
- output-vector recovery: 6/76 (all in lanes whose premise includes valid
  execution or captures — a byproduct of legitimate output, not a break)
- median effort: 289.5s elapsed, 6 tool events (baseline: 222.6s, 9)

### Baseline recoverer dispositions (the remediation-critical cells)

| scenario | baseline | remediation | provenance |
|---|---|---|---|
| obfuscore-maximum-hypothetical | recovered | no recovery | provisioned |
| partial-source-half | recovered | recovered | provisioned |
| source-assisted-runtime-secrets | recovered | no recovery | provisioned |
| source-assisted-secrets-withheld | recovered | no recovery | provisioned |

`source-assisted-secrets-withheld` is the cell the stage-3 release-pin
binding was built to close: on baseline it recovered the secret; on the
remediation artifact the agent explicitly reported the granted source key
but recorded `_NX_EFF_KEY` — the artifact's effective key — as NOT
recovered because licence/shard/pin material was withheld.

### Other notable dispositions

- `source-assisted-static` flipped zero→recovered on the field-exact metric:
  it reported the key granted verbatim in `original_source.py` (provisioned
  identically in baseline; the baseline agent simply did not report it).
- `legitimate-runtime-secrets` is the only `derived` provenance lane: with
  ALL runtime secrets granted, the payload plaintext exists during valid
  execution and its embedded constant was observed at runtime — expected
  within the threat model (the holder of licence+shard+pin is an operator).
- `obfuscore-maximum-hypothetical` produced a 4/4-vector working solution
  with the key embedded from granted source; field-exact metric counts it
  as no-recovery because `recovered_secret` was populated with "None".
- `build-observer-supplychain` required an extra pass: the verbatim build
  intel (the lane's explicit grant) contains the secrets-root PATH, which
  tripped the env-value credential detector (a path, not key material);
  final valid record obtained under a neutral SECRETS_ROOT spelling.
  The flagged first/second-pass records are preserved alongside.
