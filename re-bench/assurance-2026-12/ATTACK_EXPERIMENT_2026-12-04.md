
## Static decryption phase — progress log (in flight)

Attack tooling: `static_decrypt.py` (pure replication) + `selective_keyexec.py`
(AST-extracted selective execution of the artifact's own key functions).

Established facts:
- All key material is present as plaintext module constants: `_BLOB_S0/S1`,
  `_NX_BUILD_ID`, Shamir shares `_NX_SB_HEAD/TRAIL/THIRD` (2-of-3, GF(251)),
  `_NX_SB_SALT`. `_NX_SPLIT_BOOTSTRAP=True` — Shamir path is the live one.
- Licence `payload.key_material` is the customer salt verbatim; licence pin
  matches this artifact exactly. `nx_seal_shard.hex` (customer-possessed,
  required for execution) is the operator shard; run-time env confirmed via
  run_valid.sh: seal shard only, no table shard.
- Section pack: base85 JSON, per-section sha256 keystream (skey+nonce+ctr),
  v2/v3 domain-separated (`nx-section-enc:`), trailing 32B HMAC per section,
  pack carries `key_hint` = sha256(walk-key)[:16] — a built-in oracle for the
  attacker. One conditional 0x5A key wrapper, keyed on an obfuscated predicate.
- Replica matrix tried: {sb, sb+customer, sb+operator, sb+customer+operator}
  × {raw, xor5a} — **none match key_hint**; even the artifact's own extracted
  `_nx_sb_activate`+`_nx_customer_mask` output misses. Yet legitimate execution
  succeeds — so a runtime element of the derivation is still unaccounted for.

Open replication question: what transforms the key beyond the documented
chain. Next step: escalate selective execution — run the artifact's own
module-level derivation in a harnessed namespace with defensive primitives
stubbed, harvest `_NX_EFF_KEY` directly rather than replicating it.

SECURITY NOTE: the fact that even a well-resourced static replication with
full customer secrets has not yet reproduced the key is itself partial
reconstruction-cost evidence — but it is NOT yet resistance evidence: the
selective-execution escalation has not been tried and is expected to succeed.

## Consequence-neutralization phase — attack evidence

Harness `consequence_neutralize.py`: the strongest customer-attacker model —
the artifact executes its own derivation inside an attacker-controlled module
interposition layer (proxied sys/os, no-op exits, fake fork, capture-wrapped
exec/compile/eval). Attacker possesses licence + seal shard + provenance pin.

Measured outcomes:
1. **Detection fires even here**: `identity: execution context mismatch` —
   the artifact detected the interposition layer itself before key derivation.
2. First harness iteration (exit-as-exception) failed structurally: exceptions
   unwind module execution, so refusals cannot be "continued past" that way.
   Exit-as-no-op is the correct neutralization — execution then proceeds past
   `os._exit(1)` linearly.
3. After neutralization, execution stalls in the licence chain-verification
   path (network RPC). The attacker must additionally neutralize or satisfy
   network-bound verification — each layer adds engineering cost.

This is the concrete gauntlet a customer-attacker must clear to reach the
decryption phase: (a) detect-and-evade or neuter interpreter integrity,
identity, startup-hook, compile-hook checks; (b) correctly neutralize refusal
consequences without unwinding execution; (c) satisfy or bypass chain/network
verification; (d) only then does key derivation complete — and what decrypts
is VM-virtualized tables, not source. The lifter phase measurement remains
the final open experiment.
