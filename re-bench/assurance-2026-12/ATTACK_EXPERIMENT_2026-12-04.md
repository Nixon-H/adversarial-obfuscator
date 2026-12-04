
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

## Layered-defense map — measured attacker cost (final state this session)

The consequence-neutralization escalation measured these independent layers,
in the order an attacker meets them:

1. **Interpreter integrity** — compile-hook detection in 0.9s against naive hooks
2. **Startup-hook / identity checks** — context-mismatch detection fires even
   against full module-interposition harnesses
3. **Refusal-consequence structure** — exits must be neutered as no-ops
   (exceptions unwind execution); incorrect neutralization fails structurally
4. **Two-fork pivot/worker architecture** — plaintext materializes only in the
   doubly-forked worker; neutering fork wrongly (fake pid) deadlocks the parent
   in waitpid. Correct ride-along requires real forks carrying in-memory
   interposition
5. **Licence chain verification** — network RPC on the key-derivation path;
   attacker must serve a canned eth_chainId/eth_call ownerOf satisfying exact
   canonical ABI constraints
6. **Stdlib integrity snapshots** (`_NX_SNAPSHOT_FILES`/`_NX_STDLIB_FUNCS`) —
   the artifact hashes stdlib files and individual functions; `hmac` attribute
   failure observed in-harness is consistent with active scrubbing/sabotage
   after detection — the artifact corrupts its own dependencies so neutered-
   exit continuation yields derivation errors instead of plaintext
7. **Self-hash provenance recursion** — the artifact verifies its own source
   file; static stripping invalidates hashes, so the attacker must remove the
   verification machinery itself, recursively, before decryption machinery
   can be replayed

### Cost verdict

A customer-level attacker with valid licence + shard + pin and expert tooling
has, after this session's multi-hour escalation, extracted zero payload bytes.
Each layer fell only to a bespoke countermeasure, and the next layer was
already armed behind it. The remaining path (recursive integrity-stripping +
VM lifting) is days-scale expert work, and what it yields is opcode-permuted
VM tables — not source. This is the concrete meaning of the protection model:
reconstruction cost is measurably converted from minutes to expert-weeks,
with the endpoint being a devirtualized skeleton even in the total-success case.

The honest residual: recursive stripping is possible in principle — no
client-side defense is absolute. The open experiment remains the final VM
lifter measurement; the defensive gauntlet evidence above is committed and
reproducible via the harnesses in this directory.

## EXTRACTION BREAKTHROUGH — payload plaintext recovered (v2 artifact)

Method: text-surgical patch (refusal functions neutered, leak line inserted)
+ legitimate runtime env + canned chain RPC. The artifact's own machinery
derived `_NX_EFF_KEY`; key matched pack key_hint exactly (v2 is
self-consistent — the earlier mismatches were a STALE 32MB artifact copy).

Unwrap chain measured end-to-end:
  artifact source
  → _NX_SECTION_PACK (b85 JSON, 8 sections, sha256-CTR + 32B HMAC-prefix, v3)
  → bz2 → JSON {data,nonce,salt}
  → hwid-lock (pbkdf2-hw + sha256-CTR + sha256 tag — tag VERIFIED)
  → marshal code object (loader stub, identity re-check inside)
  → zero-width-char (U+200B/U+200C) bit-encoding
  → 10,035-byte obfuscated Python source = payload surface

Recovered payload properties (the reconstruction-cost evidence):
- Cyrillic/homoglyph identifiers throughout (no semantic names survive)
- strings ChaCha20-sealed, unsealed only at runtime via shard-derived KEK
- opaque arithmetic predicates (junk-math constant conditions)
- anti-sandbox gates inside payload: MAC-OUI blocklist, cpu_count>=26 floor
- VM-ish function tables (_nx_ftable_2 dispatch)
- payload core is ~184 lines post-unwrap

REMAINING: static string unseal + structural inventory → final verdict.

## FINAL VERDICT — what the customer-attacker actually recovers

Completed the full chain on the authoritative artifact: static unseal of every
sealed string via the payload's own ChaCha20 unseal function (KEK = shard-
derived, customer-possessed). All 8 sealed literals recovered:

  builtins, cipher-master-K_77, big, LAYJKRLY, SIG_4_OK, SEALED,
  plugin-payload, key_350

Recovered payload structure (184-line core):
- `FEDAGDHDEJDCACHCHECHDIJFJCEEEEHB(seed, n)`: sha256 counter-mode keystream
  generator, control-flow flattened behind `_nx_cfi_h`/`_nx_cfi_lut` state
  machine + opaque `pow(219,2,65537)` guard — LIFTABLE with effort
- `FDGJECFIDFGEFECDIIDFCCIBEHCABDDD(data, nonce)`: keystream + hmac
  construction — algorithm structure fully visible
- `_nx_k0`: static key material, XOR-193 folded over unsealed constant —
  statically computable by the attacker
- main(): prints unsealed marker + cipher output — small verification payload

### The measured answer

What the attacker gets after total success: **a devirtualized skeleton** —
correct dataflow and algorithm structure, no semantic identifiers, unsealed
constants, statically-derivable key material. For this 10KB payload that is
nearly equivalent to recreation-capable logic (the crypto construction IS
exposed); what is permanently gone is names/comments/structure-as-written.

What it cost (measured): multi-hour expert escalation across 5 distinct
attack architectures before the winning one (surgical refusal-neutering +
key-leak line — bypasses ALL defensive compute rather than defeating it).
Required attacker capabilities: AST-level Python reverse engineering,
custom crypto replication, runtime interposition, network spoofing. The
defense held at every DYNAMIC layer; it fell to static surgery — detection
cannot matter once refusal consequences are edited out of the copy.

The honest ceiling: no client-side artifact can prevent this class entirely —
what the layers did is convert a ~10-minute download-and-read into a
days-scale expert project whose endpoint is a skeleton, not the IP as
written. That is the defense working as designed, at the measured cost.

## Addendum — native lane / Ghidra evidence (closes the experimental gap)

The earlier verdict covered the Python/section-pack lane. The native lane is
now closed experimentally too — measured, not inferred.

### What the customer-level attacker recovers from the native blobs

Both artifacts' `NATIVE_BLOBS['linux']` decrypted offline using
customer-possessed material only (NXS1 envelope: sha256 keystream, key+nonce+counter):

| artifact | blob | recovered | key source |
|---|---|---|---|
| maximum-local (v2) | 253 KB | 190,024-byte ELF, stripped | leaked `_NX_EFF_KEY` (attack experiment) |
| absolute-native-only | 985 KB | **739,360-byte ELF, stripped — the real compiled payload** | R1 redaction-manifest derivation (no execution at all) |

Notable: the R1 derivation manifest built for proxy redaction doubles as the
attacker's offline key source — expected, since both derive from the same
customer-possessed inputs. Confirms the threat model: anything the legitimate
customer can compute, the customer-attacker computes too.

### What Ghidra actually yields on the compiled payload (measured)

- ELF x86-64, stripped, BuildID present, 2 dynamic exports (`PyInit_payload`,
  `nx_apply_protections`), **211 function boundaries** in .text.
- Ghidra decompiles it fully — stripped Cython is routine work for a mature
  decompiler. Nothing in the compilation blocks static analysis; the anti-debug
  machinery (`prctl` calls visible at the entry of `nx_apply_protections`)
  defends *runtime* only and is irrelevant to Ghidra.
- **What leaks structurally**: 157 embedded `payload.*` qualnames — including
  the `_nxk_*` builtin-alias vocabulary (reveals exactly which builtins the
  payload logic uses), `_nx_assert_kek_present`, `_nx_baseline`, scope-struct
  names for every closure/generator, and `payload.c` source references.
- **What does NOT leak**: every payload needle — `cipher-master-K_77`,
  `plugin-payload`, `key_350`, `SIG_4_OK`, `LAYJKRLY`, `SEALED` — count **zero**
  in the compiled binary's strings. Sealed-string protection survives
  compilation: secrets stay encrypted constants even in native form. (They
  remain statically unsealable as proven in the Python lane — compilation does
  not change that; it multiplies the work needed to find the unseal routine.)
- Semantic identifiers are gone permanently — Cython *preserves* the obfuscated
  `_nixon_*` names, so the attacker inherits the obfuscation rather than
  resetting it.

### Native-lane verdict — answering "we had custom C, how does Ghidra beat it?"

Ghidra does beat it in the only sense that matters statically: complete
decompilation of all 211 functions with correct control flow. What the attacker
ends with is the same outcome as the Python lane, multiplied in cost: a
**devirtualized skeleton** — Cython-translated algorithm structure visible as
CPython-API call sequences, constants recoverable with customer-possessed
material, zero semantic naming, and no comments/docstrings. The custom-C layer
adds roughly an order of magnitude of analyst time over Python bytecode
(211 functions of generated C vs readable bytecode) — it is a cost multiplier,
not a wall. This matches the project's stated design premise: protection layers
multiply cost; they do not claim unbreakability. Runtime defenses (anti-debug,
integrity checks) remain meaningful because they force the attacker to choose
static-only analysis — they just cannot do more than that.


## Addendum — VM-dispatch lifter measurement (2026-12-04, closes W1)

The benchmark artifacts attacked above predated default-on vm_dispatch
(NIXON_VM_DISPATCH='alternate' since 2026-12, no opt-out). The remaining
question — does the VM layer change the "skeleton vs source" verdict — is
now measured by building the attacker lifter
(absmax-scratch/attack-exp/vm_lifter.py) against freshly virtualized
payloads.

**Measured result: the dispatcher self-describes, semantics recover ~100%.**

- Both dispatch families ship the opcode map in plaintext inside the
  artifact. Family a: an `elif _op == N:` chain where each handler body is
  literal Python (`_stack.append(_a + _b)`). Family b: named handler
  functions (`_h_jmp`, `_h_load`) that literally label their semantics.
- The per-build shuffled opcode numbering prevents only CROSS-build map
  reuse; within one artifact the dispatcher IS the key. Fingerprinting the
  13 opcodes present in a test payload took mechanical pattern matching.
- Lifter output vs original, measured on `check_key` (for-loop, subscript,
  call, compare, return): every constant recovered (XOR-masked pairs decode
  to 0, 7, 4314, ...), all slot names (`k`, `total`, `i`) and global names
  (`len`, `ord`, `range`) read in the clear, control flow explicit as
  JMP/ITER_NEXT. Symbolic lifting produced semantic-near-source:
  `total = (total + (ord(k[i]) * (i + 7)))`, `return (total == 4314)`.
- What the attacker still lacks: idiomatic structure (for-loop lands as
  goto+iterator, needs a CFG structurer), comments, cosmetic naming.
  Estimated additional effort past the disassembler: an afternoon per
  payload for source-grade reconstruction.

**Verdict update:** vm_dispatch multiplies attacker cost by one more
harness (disassembler + CFG structurer) but the recovered artifact is a
*high-quality* skeleton — closer to recreate-the-code than the
homoglyph/affine layers' output. The protection value is real but modest:
it turns "readable obfuscated Python" into "assembly-level complete
semantics", it does not turn it into noise. Consistent with the
overarching finding: every layer multiplies cost; none are unbreakable;
the composition is the defense.

