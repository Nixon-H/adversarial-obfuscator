# Maximum Security Configuration

> **2026-12-09 control-surface note.** Everything dated is a snapshot, not a
> spelling reference: the measured matrices (§2), the interaction analyses that
> mention pre-removal flags (§4, §5.7, §6), the bounded attack measurement (§7),
> the 2026-11-24 flag/environment inventory, and the dated addenda record what
> was measured or accepted *on those dates*. The 2026-12-09 excision completed
> what the 2026-12-08 increment started — `--opt-level`, `--lowering`,
> `--anti-rea-level`, `--exclude`, `--skip`, `--fast`, `--rename-internal` and
> every other weakening control are gone entirely: protection is fixed at
> maximum and anything that reduces security does not exist as an option at
> all. Many rows in the dated tables therefore reference spellings that no
> longer parse, which is exactly why they are retained as history rather than
> edited in place. Use [`CLI.md`](CLI.md) for spelling and
> [`FEATURES.md`](FEATURES.md) for the current implementation catalog. The
> campaign-hardening architecture in §14 is independent of those spelling
> changes. Operational commands below are normalized to the post-excision CLI
> where they appear; any that still mention removed flags are part of the
> dated record.

**Status:** current investigation, 2026-11-10; **commands and addendum
updated 2026-11-20** (§5.3 below and the 2026-11-20 addendum at the end of
this file). The title is a question, not a claim: this document establishes
the **strongest configuration whose relevant protections were actually
built and run**, and states what remains unmeasured. The 2026-11-10
measurement matrix below is kept as history; the 2026-11-20 measured
profiles live in `pydeobsbench/run.py` and the research log
(`docs/research/evidence-archive.md#pydeobsbench-2026-11-18`, §5o–§5q).

The short answer: **enabling every flag is not maximum security.** It is a
build-time and size explosion, it includes inert and metadata-only options, and
the strongest combination we could verify under a two-minute build budget is a
packed-loader build with **anti-REA at maximum, section count 6, a licence
token, a trial gate, a watermark, and 25 packaging layers**. At the default 100
packaging layers, the same configuration **did not finish in 600 s**.

**2026-11-20:** the strongest measured configuration is now ABSOLUTE
native-only (§5.3) — Cython blob as the only payload path, no Python
fallback, enforcement inside the stripped blob. Measured: ~101 s build,
runs rc 0 with the token, zero anti-dump syscalls in the artefact text.
It is also the least available configuration (a blob that cannot load on
the customer's interpreter is a dead artefact), which is why the packed
sectioned commands remain the delivery defaults. "Enabling everything
fails" still holds at 100 packaging layers.

Companion documents: [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md),
[`SEED_ARCHITECTURE.md`](SEED_ARCHITECTURE.md),
[`REPRODUCIBILITY.md`](REPRODUCIBILITY.md).

**2026-12-21 next-generation profile (built-in for native builds).** New
native builds (`--package native` / `--package native-only`, no new flag)
use `nx-crypto-v2`: RFC 5869 HKDF-SHA256 key derivation, fresh random 96-bit
nonces, ChaCha20-Poly1305 NXAE2 envelopes with context AAD and
tag-before-decrypt, and documented memory-window improvements. Native-only
has no fallback; native package retains its existing fallback/section layer.
Historical G2 artifacts remain their original NXS1 format. See `docs/CRYPTO_ARCHITECTURE_V2.md`,
`docs/CRYPTO_THREAT_MODEL_V2.md`, and `docs/CRYPTO_V2_AUDIT_REPORT.md`.
Independent cryptographic review is NOT PERFORMED; v2 has no AI-attacker
benchmark and does not guarantee memory zeroisation or defeat a privileged
host.

---

## 1. Method

Every measurement below was run on this host:

| Item | Value |
|---|---|
| Host | Linux x86_64 |
| Interpreter | CPython 3.13.5 |
| Payload | `tests/fixtures/portable/constructs_source.py`, 2,635 bytes |
| Payload constructs | dataclass, `match`, closures, generators, descriptors, async, decorators |
| AST-only builds | `--skip irgen llvmgen encrypt relay extras` |
| Loader builds | `python3 -m obfuscator.core.pipeline build … --skip-cloud` |
| Timing | wall clock around the whole process, `date +%s` |
| Output check | run the artefact and compare the final line to `OK` |

The payload is deliberately richer than a `print()` demo. A configuration that
breaks dataclasses, `match`, closures, or async is not a usable maximum.

**What "verified" means here:** the build completed, the artefact ran, and the
protection was observable (a licence-bound artefact refuses without its token;
a sectioned artefact is built by the section path; a `--fast` (removed 2026-12-02: strict enforcement is unconditional) build warns that
detections are reduced). It does **not** mean the protection was tested against
an analyst. No such test exists.

---

## 2. Measured configuration matrix

Sizes for loader builds are **not stable** across runs; the range is reported
where more than one sample exists. Do not use size as a proxy for strength.

| Configuration | Enabled protections | Compatibility / result | Performance impact | Security assessment |
|---|---|---|---|---|
| **Default (source emitter)** | O4 ladder (14/17), advanced-protection defaults from `config/default.json`, always-on rename/checksums/string sealing | Runs standalone; no toolchain with the five skips | **1.9–2.3 s**, **34.2 KB** (2 runs) | Basic static obfuscation. No loader gates. No measured resistance |
| **Balanced (source + lowering)** | O5 ladder (17/17), advanced-protection defaults, 20-family semantic lowering | Runs **only** with `obfuscator/lowering_shim.py` on `PYTHONPATH`; otherwise `ModuleNotFoundError` | **1.9 s**, **37.3–37.5 KB**; shim overhead 1.46×–3.84× per family (documented measurement) | Stronger static surface; deployment cost; no measured resistance |
| **High (packed loader defaults)** | O5 full set, section split on (4 sections), anti-REA **balanced**, strict detections, frozen-stdlib snapshot, stdlib audit, audit-hook detector, 100 packaging layers | Runs; 3.55 MB artefact; no cloud | **387 s** (one run), **3,554,107 bytes** | Strongest **default** posture; all controls client-side; no measured resistance |
| **Maximum practical (verified)** | High + anti-REA **maximum**, section count 6, watermark, trial 7 d, licence token, **25 packaging layers** | Runs **with token**; exits 1 without it; no cloud | **69–99 s** (4 runs), **1.46–8.25 MB** (high variance) | Strongest combination verified under a ~2-min budget. Anti-REA effect unmeasured; 25 layers is less packaging depth than default |
| **Maximum flags, 100 layers (negative)** | Maximum practical with default 100 layers | **Did not finish in 600 s**; stopped during packaging layer 61 | >600 s, no artefact | Not practical on this payload/host |
| **Reduced (`--fast` (removed 2026-12-02: strict enforcement is unconditional)) (negative control)** | Loader defaults but detections warn only, lower noise/rdtsc | Runs; warning printed twice | **48 s**, **2.20 MB** | Weaker by design; useful only as a control |

### 2.1 Source-emitter measurements

| Config | Build time | Size | Runs? |
|---|---|---|---|
| Default O4, run 1 / 2 | 2.3 s / 1.9 s | 34,174 / 34,192 B | Yes (`OK`) |
| O5, run 1 / 2 | 1.9 s / 1.9 s | 34,076 / 33,797 B | Yes (`OK`) |
| O5 + `--lowering all`, run 1 / 2 | 1.9 s / 1.9 s | 37,280 / 37,505 B | Yes with `PYTHONPATH=obfuscator`; no without |
| O0 + `--exclude advanced-protection` | 1.8 s | 6,282 B | Yes — **not** a copy |
| `--skip obfuscate` | 1.8 s | 2,635 B | Yes — byte-identical copy |

The O5 build is not consistently larger or smaller than O4. Output size is a
poor proxy for transformation strength.

### 2.2 Loader measurements

| Config | Layers | Time | Size | Token required | Runs |
|---|---|---|---|---|---|
| Loader defaults | 100 | 387 s | 3,554,107 B | No | Yes |
| Balanced + section 6 + watermark + trial + licence | 100 | 551 s | 4,445,127 B | **Yes** | Yes with token; exit 1 without |
| Anti-REA max + all bindings | 25 | 69 s | 8,254,521 B | Yes | Yes |
| Anti-REA max + all bindings | 25 | 71 s | 1,456,853 B | Yes | Yes |
| Anti-REA max + all bindings | 25 | 75 s | 3,526,544 B | Yes | Yes; no-token exit 1 |
| Anti-REA max, no bindings | 25 | 60 s | 2,156,478 B | No | Yes |
| Anti-REA max, no bindings | 25 | 69 s | 5,704,174 B | No | Yes |
| Balanced + all bindings | 25 | 72 s | 1,357,259 B | Yes | Yes |
| Default, no bindings | 25 | 51 s | 2,916,591 B | No | Yes |
| Watermark + trial only | 25 | 51 s | 2,744,524 B | No | Yes |
| Licence only | 25 | 80 s | 4,395,199 B | Yes | Yes with token |
| `--fast` (removed 2026-12-02: strict enforcement is unconditional) | 25 | 48 s | 2,195,694 B | No | Yes |
| Maximum flags | 100 | **>600 s (timeout)** | **none** | — | No |

The size spread at 25 layers — 1.46 MB to 8.25 MB for the same configuration —
is larger than the difference between most configurations. The packaging
pipeline's recursive layers and random representation choices dominate size.
**Do not rank configurations by binary size.**

---

## 3. What the experiments establish

### 3.1 The loader defaults are already strong

The packed loader defaults are not a minimal configuration. They already
include:

- the full 17-transform ladder (no `--opt-level` means full set);
- section splitting, on by default, 4 sections;
- counter-REA shields at maximum, unconditionally (the level system is retired);
- strict detections (sandbox, emulator, debugger frame, geo-fence, licence);
- frozen-stdlib snapshot, stdlib audit, audit-hook plant detector;
- traceback suppression;
- 100 recursive packaging layers.

The retired `--opt-level` and section-splitting flags in the old "maximum-security"
recipe were therefore **redundant** even when they existed: both were already the
default on this path, and both spellings are now removed entirely — protection is
not optional. The recipe's real additions were `--section-count 6`,
`--access trial=7d`, and `--watermark`. It did not mention the licence gate, which is
the strongest key binding.

The retired `--exclude rea*` switches once disabled bait layers selectively for
measurement. They no longer exist: the compliance, cognitive, and classifier bait
layers are unconditional in every build. Per-layer contribution measurement now
lives in benchmark tooling only, never in the production surface.

### 3.2 Licensing is not obfuscation

The licence-bound artefact is a useful, verified control:

```
$ python3 dist/constructs_source_protected.py
licence token required: set NIXON_LICENCE or place licence.json beside the artefact

build-time environment variables:

- `NIXON_ED25519_PRIVATE_KEY_HEX` — signing key for the signed build
  manifest (CI secret; never ship it beside the artefact)
- `NIXON_RELEASE_PIN` — the decoupled out-of-band execution pin (exactly 64
  hex characters = 32 random bytes; short or malformed values are refused).  Only `sha256(pin)` is embedded in the artefact; the pin
  itself is operator-distributed beside the release notes, never derived
  from or co-located with artefact material.  Mandatory for release-policy
  builds: without it the artefact's pin gate could never be satisfied by
  anyone, so the build refuses rather than shipping an unexecutable release
- `NIXON_REQUIRE_HYBRID` — when set to `1`, the build refuses to ship a
  non-hybrid fallback artefact at all: the hybrid loader is mandatory
- `NIXON_WEB3_PRIVATE_KEY` — web3 deployer key for `--auto-deploy` contract
  deployment against a real chain.  There is deliberately no CLI flag: a
  deployer key on a command line leaks into shell history, process listings
  and CI logs.  When unset, deployment autogenerates an ephemeral key,
  which is the correct behaviour for benchmark and test chains
- `NIXON_LLVM_SEED` — pins the llvmgen pass-selection RNG so a build is
  reproducible from the same seed.  The pipeline sets it automatically
  from the build seed; setting it by hand is only useful for replaying a
  CI failure with the identical pass draw.  Unpinned runs draw a random
  pass selection, which is the intended default behaviour
$ echo $?
1

$ NIXON_LICENCE=/tmp/nx_max.licence python3 dist/constructs_source_protected.py
OK
```

That is **access control**. The code is still in the artefact and still
readable. It does not increase reverse-engineering resistance, and the
documentation must not imply that it does.

### 3.3 Packaging layers dominate build time

| Layers | Typical time (25-layer configs) | 100-layer configs |
|---|---|---|
| 25 | 48–80 s | — |
| 100 | — | 387–551 s |
| 100 + anti-REA max | — | **>600 s (timeout)** |

Reducing the layer count from 100 to 25 (measured with the since-retired `--layers` knob) is the difference between a practical build
and a nine-minute build (or a timeout). The security value of the extra 75
layers is **not measured**. This is a trade-off, not a free win.

### 3.4 Anti-REA maximum adds size, not measured resistance

At 25 layers, anti-REA maximum builds completed in 60–69 s (without bindings)
and 69–99 s (with bindings), versus 51 s for the balanced default. Size varied
from 1.46 MB to 8.25 MB, overlapping the balanced range. The **effect on an
analyst is not measured**; the flag's name is not evidence.

### 3.5 Enabling everything fails

The maximum-flags build with 100 layers did not complete in 600 s. It was still
in recursive packaging at layer 61 when the timeout fired. This is the clearest
negative result of the investigation: **more flags is not more security, and it
can be less availability.**

---

## 4. Interactions, conflicts, and redundant options

| Combination | Result | Evidence |
|---|---|---|
| `--opt-level` / section-split toggle / `--lowering` / `--anti-rea-level` | **Retired**; all removed 2026-12. Protection is unconditional at maximum — no weakening spelling exists on any surface | excision commits; `tests/test_documented_flags_exist.py` |
| `--fast` (removed 2026-12-02: strict enforcement is unconditional) | **Removed**; strict enforcement unconditional | parser test |
| `--access hwid-lock` without `hwid=STR` | **Silently disabled** | `hwid_lock=(flag and bool(hwid))` |
| `--licence token=` + `--licence salt=` | **Token wins**; its `key_material` becomes the salt | pipeline: `_customer_salt = _lic_key_material` |
| `--access trial=7d expire=DATE` | Two time gates; prefer one | both parsed; no conflict check |
| `--watermark` | Embedded unconditionally through the full pipeline; the retired `--skip` spelling no longer exists | artifact inspection |
| `--research temporal-keys` | **Inert**; ~24 s of hashing, metadata nothing reads | stage log; CLI note |
| `--research crypto-binding` | **Build-time only**; nothing decrypts at run time | CLI note; stage log |
| `--research cfg-mutation` / `class-dispatch` / `ssa-mutation` / `state-isa` / `per-exec-recompile` / `self-healing` | **Metadata-only**; the stage writes JSON, no runtime consumer | config files have no readers |
| `--research code-genome` (defaults) | Real but expensive: 1,500 evaluations; did not finish in 300 s on a 3-line file | `--research code-genome genome-generations=2 genome-population=4` takes 2 s |
| `--pin-structure` | Pins structure, **not keys**; two builds differed | 1,882,254 / 1,882,385 bytes |
| `--seed` | **Source emitter deterministic** for same payload/tool/flags; packed loader still random | three builds 29,802 bytes each (`50ad8c80…`) |
| `--randomization-seed` (spelling retired; knob removed) | **No effect** on default AST path | two runs 35,840 / 37,009 bytes |
| `--access lock-hwid=STR` | Registers licence HWID lock; **not** a whole-build seed | code path |

---

## 5. The strongest practical configuration

### 5.1 Recommendation by objective

| Objective | Configuration | Why |
|---|---|---|
| **Source-only IP protection** | `scripts/build.py --opt-level 5` (or the default O4) | Runs standalone; no loader; low build cost. Add `--lowering` only if the shim can be deployed |
| **Strongest default delivery** | Packed loader defaults (`--skip-cloud`) | Full ladder, sections, balanced anti-REA, strict detections, integrity gates |
| **Maximum practical under ~2 min** | Loader defaults + `--anti-rea-level maximum --section-count 6 --watermark … --access trial=7d --licence token=… --package layers=25` | Verified to build and run; licence gate verified; 69–99 s |
| **Customer binding** | Add `--licence token=` (and optionally `--access hwid=`/`hwid-lock`) | Access control, not obfuscation; token required at run time |
| **Leak tracing** | Add `--watermark` | HMAC-tagged loader gate; not a reverse-engineering barrier |
| **Reproducibility / debugging** | `--seed` / `--randomization-seed` in a debug channel | **Partial** determinism; not for customer builds |

### 5.2 One-time setup for the chain gate: three options (run BEFORE the commands below)

The `chain` sub-option of `--licence` verifies an ERC-721 token that you
control on a real chain: a read-only `eth_call` of `ownerOf(tokenId)` must
return the signed `owner`, on the signed RPC and signed `chain_id`,
fail-closed. The gate logic is verified against a mock RPC
(`tests/test_chain_gate_local.py`: TLS → `eth_call` → `ownerOf` → owner
compare, wrong-owner rejection, HTTPS enforcement) — but the token itself
must be real; this is the one step that cannot be simulated. Do this
section once; the build commands in §5.3 are then run per artefact and
never touch the deploy key again.

| Option | What you need | Cost | Notes |
|---|---|---|---|
| **1. Deploy on Ethereum mainnet** | funded ETH wallet | ~$5–50 gas | strongest anchoring; rarely worth it vs an L2 for a licence gate |
| **2. Use an ERC-721 you already hold** | any standard ERC-721 token in your wallet (mainnet) | **zero gas, zero deployment** | the gate does not care what the contract is — only that you hold the token |
| **3. Deploy on an L2 (Polygon / Base / Arbitrum)** | funded wallet (~$2 of POL or ETH) | ~$0.01–0.05 gas | **recommended**: your own contract, your own token ids, cents |

**Option 2 — use an NFT you already hold (zero deployment, zero gas).**
The chain gate calls `ownerOf(tokenId)` — it does not care what the
contract is. If your wallet holds any standard ERC-721 token on mainnet
(a free mint, an airdrop, anything), skip the deploy entirely and sign the
licence against it:

```bash
NIXON_LICENCE_PUBLIC_KEY=$(python3 -m obfuscator.licensing pubkey \
  --key-hex "$ISSUER_SEED") \
python3 -m obfuscator.licensing issue --key-hex "$ISSUER_SEED" \
  --customer acme --days 30 --features pro \
  --chain contract=<any ERC-721 you hold> token-id=<its id> \
          owner=<your address> chain-id=1 \
          rpc=https://ethereum-rpc.publicnode.com \
  --out acme.licence
```

The gate follows ownership: transfer or sell that NFT and the artefact
stops on the next start — the NFT itself becomes the revocation switch.
Caveats: the token must be standard ERC-721 (it must expose `ownerOf`;
ERC-1155 does not and will not work); you do not control the contract, so
there is no `mint` for extra customers — each customer needs a token you
hold and are willing to transfer (the transfer costs gas and hands the
token over, making the customer the owner the gate checks).

**Option 3 — deploy on an L2 (recommended).** The gate reads `chain_id`
from the signed licence, so it works on any EVM chain, not just mainnet —
Polygon, Base and Arbitrum are real mainnets with gas in the $0.01–0.05
range. `chain_id` is signed into the licence, so the artefact is locked to
that chain and a different-chain forgery will not satisfy it.

**Step 1 — create and fund a wallet (~$2 of POL):**

1. Install Trust Wallet (or MetaMask/Rabby). Create a wallet; back up the
   seed phrase offline.
2. Copy the receiving address (`0x…`).
3. Buy ~$2 of POL on any exchange (Coinbase, Binance, CoinDCX, Mudrex, …)
   and withdraw it to your wallet address. On the withdrawal screen pick
   network **Polygon PoS** — *not* "Polygon zkEVM", *not* "ERC-20
   (Ethereum)". Withdrawing on the wrong network is the classic way to
   lose the deposit.
4. Wait 1–5 minutes for it to land. One deploy + mint costs ~0.01–0.05
   POL; the script refuses to start below 0.1 POL. $2 is far more than
   enough. (Choosing Base or Arbitrum instead? Fund **ETH** on that
   network — the gas token differs per chain, and the script checks the
   preset's minimum balance for the chain it is deploying on.)

**Step 2 — deploy and mint (one terminal, one-time):**

```bash
export NIXON_DEPLOY_CHAIN=polygon                 # or base, arbitrum, ethereum
export NIXON_DEPLOY_RPC=https://polygon-rpc.com   # optional; the preset RPC is the default
export NIXON_DEPLOY_KEY=<Trust Wallet private key>
export NIXON_DEPLOY_OWNER=<Trust Wallet address>
# optional: set NIXON_DEPLOY_ALLOW_CHAIN_MISMATCH=1 to proceed when the RPC
# reports a different chain id than the preset expects -- without it the
# deploy aborts rather than spend real gas on the wrong network
python3 scripts/deploy_erc721_licence.py
```

- Trust Wallet shows the private key in the wallet/account details
  ("Show private key", passcode-gated). That key controls every asset in
  the wallet: export it only into `NIXON_DEPLOY_KEY` in that one terminal —
  never into a file, a chat, or a command-line argument — and
  `unset NIXON_DEPLOY_KEY` when the script is done.
- For your own licence, owner = your Trust Wallet address. For a customer,
  set `NIXON_DEPLOY_OWNER` to the customer's address (token 1 is minted to
  them; re-run later to mint further tokens — the contract is already
  deployed, so later runs only pay the small mint gas).
- The script connects to the chain, checks the balance, compiles the
  ERC-721 from Solidity source, asks `Type DEPLOY to confirm:`, deploys,
  mints token 1, verifies `ownerOf(1)` on-chain, and prints the exact
  `--licence chain` line (contract, token-id, owner, chain-id, rpc).

**Where the two values come from, and their exact format:**

*Wallet address → `NIXON_DEPLOY_OWNER`:*

- Trust Wallet (mobile): open the app → the Polygon/Ethereum account →
  tap the `0x…` string at the top of the account screen to copy it (or
  **Receive** → the address is shown with its QR code).
- MetaMask / Rabby (browser extension): click the account name at the top
  → copy icon; or avatar → **Account details** → copy address.
- Format: `0x` followed by 40 hex characters — **42 characters total**,
  mixed-case checksum casing is fine (the script compares addresses
  case-insensitively). The script enforces this: anything that is not
  `0x` + 40 hex is refused before any connection is made.

*Private key → `NIXON_DEPLOY_KEY`:*

- Trust Wallet (mobile): open the wallet → select the **Polygon (or
  Ethereum) account you funded** → ⋮ / account details → **Show Private
  Key** → passcode/biometric → copy. It is per-account: pick the funded
  EVM account, not another chain's account.
- MetaMask: account avatar → **Account details** → **Show private key** →
  type the MetaMask password → **Hold to reveal**.
- Format: **64 hex characters** (0–9, a–f) = 32 bytes, with or without a
  leading `0x` — the script strips the prefix if present. This is *not*
  the 12/24-word seed phrase; those words cannot be pasted here.
- Safety, once more: this string spends every asset in the wallet. Reveal
  it only into the env var in that one terminal; never screenshot it,
  never paste it into a chat, search bar, cloud note, or AI tool; unset
  it right after the deploy; if it may have leaked anywhere, move the
  funds to a fresh wallet immediately.

**Step 3 — issue the customer licence with the printed `--chain` line:**

```bash
NIXON_LICENCE_PUBLIC_KEY=$(python3 -m obfuscator.licensing pubkey \
  --key-hex "$ISSUER_SEED") \
python3 -m obfuscator.licensing issue --key-hex "$ISSUER_SEED" \
  --customer acme --days 30 --features pro \
  --chain contract=0x… token-id=1 owner=0x… chain-id=137 \
          rpc=https://polygon-rpc.com \
  --out acme.licence
```

The chain spec is signed into the token — including the RPC endpoint, so a
runtime caller cannot point the check at a fake node. To move to your own
RPC later, re-issue with `rpc=https://your-node`. Revocation = burn or
transfer token 1; the next artefact start fails closed.

**Option 1 — deploy on Ethereum mainnet.** Same script, same steps, with
`NIXON_DEPLOY_CHAIN=ethereum` and the wallet funded with ETH instead of
POL (the script checks ~0.005 ETH; real gas will run ~$5–50 depending on
the day). Strongest anchoring — but for a licence gate it is functionally
equivalent to the L2: the gate only proves who owns the token, and
`chain_id=1` is signed into the licence to pin which chain that proof
comes from. Use mainnet when you want the licence anchored where the most
chain infrastructure already watches it; otherwise Option 3 gives the
same gate for cents.

---

### 5.3 The four maximum commands

Pick one. **LOCAL** runs entirely on this machine and produces a native
blob for the **current OS only** (a Linux build makes a Linux `.so`;
cross-compiling Python extensions needs the target toolchain). **CLOUD**
and **ABSOLUTE** additionally trigger the per-OS Cython build farm —
windows → `.pyd`, ubuntu → `.so`, macos → `.dylib`, each built with
Cython → the C transform layer → the platform compiler — and embed all
the blobs, so the payload runs natively on every OS. **ABSOLUTE
native-only** (2026-11-20) is ABSOLUTE's gate set with the Python fallback
removed entirely: the blob is the only payload path. Nuitka was removed
2026-11-17. (`--package compile` still parses but has no consumer — inert; the
cloud compile path is `cloud`/`platform=github`.)

All four need the string-seal shard. Keep it out of the artefact: without
it the artefact ships its own seal key and an analyst — or an LLM — can
simply call the shipped decoder. Measured 2026-11-17: **4/4 secrets
recovered** with the inline key, **0/4** with the shard.

#### One-time setup (all four)

```bash
# Issuer seed for licence tokens. Keep it out of the repository.
ISSUER_SEED=$(python3 -c 'import secrets; print(secrets.token_hex(32))')

# Issue a token for one customer.
python3 -m obfuscator.licensing issue --key-hex "$ISSUER_SEED" \
  --customer acme --days 30 --features pro --out acme.licence

# String-seal shard. Export it for the build AND for every run.
NX_SEAL_SHARD=$(openssl rand -hex 32)
export NX_SEAL_SHARD
# When NX_SEAL_SHARD or NX_TABLE_SHARD is present at BUILD time, the hybrid
# loader's payload/native-blob key is also bound to those operator-held
# shards. Each shard must be exactly 64 hex characters (32 random bytes) with
# a minimum byte-diversity floor; malformed or trivially patterned values are
# refused at build and run time. Both shards are optional independently. They
# are not embedded in the artefact; export the same value(s) again at run
# time. The artefact records only whether this binding was enabled, never the
# shard values. With neither set at build time, legacy unbound key derivation
# is unchanged and shard variables exported for some other artefact are
# ignored at run time.

# 2026-11-20 / 2026-12-19: provenance signing key and independent release pin.
# A fresh signing key per artefact release; the artefact embeds its Ed25519
# signature, and the loader verifies it at load (legacy embedded-key check).
# The release pin is a SEPARATE, independent operator-distributed secret:
# only sha256(pin) is embedded at build time (the commitment gate), and since
# F-1 stage 3 the pin is also mixed into the payload key derivation. Never
# derive the pin from the signing key — the signing public key is extractable
# from the artefact. The pin must be exactly 32 random bytes (64 hex
# characters). Export NIXON_RELEASE_PIN at build time (store it beside the
# release notes, never in the artefact) and supply the SAME value at run time
# through NIXON_RELEASE_PIN (legacy alias NIXON_PROVENANCE_PUBKEY is accepted
# only when the preferred variable is unset).
NIXON_ARTEFACT_SIGN_KEY=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
NIXON_RELEASE_PIN=$(python3 -c 'import secrets; print(secrets.token_hex(32))')
export NIXON_ARTEFACT_SIGN_KEY   # BUILD time only
export NIXON_RELEASE_PIN        # BUILD time (store with release notes; re-export at run time)
# run time only: export NIXON_RELEASE_PIN=<stored release pin>  # legacy alias NIXON_PROVENANCE_PUBKEY also accepted

# 2026-11-20: VM dispatch. Chooses the function-level virtualiser family
# (a | b | alternate; alternate picks per build id so successive releases
# do not share one dispatcher). Arm at build time.
export NIXON_VM_DISPATCH=alternate
```

> **Operator note — the licence worker is `nx-ntru-v2` since 2026-12-08.**
> The Cloudflare licence worker's envelope encryption was rebuilt as a proper
> sparse-trinary NTRU round trip (`N = 509`, `q = 2048`, `p = 3`, commits
> `342b3b60`/`420a5001`; implementation `obfuscator/core/license_ntru.py`) after
> the audit found the v1 algebra could not round-trip at all. Legacy v1
> envelopes and legacy array-shaped worker keys are rejected explicitly — the
> worker answers 403 rather than falling back. Migration is therefore
> all-or-nothing per deployment: **redeploy the worker** (the normal cloud
> build path does this, validating the complete v2 key including `fp` before
> upload) **and reissue the artifacts** — a v1 artifact cannot authenticate
> against a v2 worker or the reverse, and there is deliberately no
> compatibility shim, because silent fallback was the failure mode the redesign
> removed.

#### LOCAL maximum — runs on this machine

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD \
python3 -m obfuscator.core.pipeline build payload.py \
  --skip-cloud \
  --watermark NX-MAX-001 \
  --transforms string-key-env=NX_SEAL_SHARD \
  --access trial=7d expire=2027-12-31 \
           hwid=$(python3 -c "import sys; sys.path.insert(0,'.'); \
                  from obfuscator.trial_bind import fallback_fingerprint; \
                  print(fallback_fingerprint())") hwid-lock \
           kod driver-check name-gate \
           block-countries=RU,KP vm-threshold=65 \
  --licence token=acme.licence env-only bootstrap-encrypted chain \
  --package native layers=25 zips=3
```

2026-11-20 changes from the 2026-11-10 form: the native blob is built
locally (Cython -> the C transform layer -> clang/gcc, with
`nx_apply_protections()` compiled in — the anti-dump syscalls live in the
stripped blob, applied BEFORE the payload's module init runs), section
count 8, and the access set
adds expiry, host binding (`hwid`+`hwid-lock`; the value above is this
machine's composite fingerprint — compute yours the same way), and the
kod/driver-check/name-gate kill gates. `NIXON_VM_DISPATCH` and
`NIXON_ARTEFACT_SIGN_KEY` come from the one-time setup exports.

Artifact TOTP gate: adding the `totp` token to the same `--access` list arms
an RFC 6238 authenticator check implemented by
`obfuscator/totp_gate.py::emit_totp_snippet`. The build uses a seed supplied
through `NX_TOTP_BUILD_SEED` or mints a fresh >=160-bit seed, validates it
through `obfuscator/totp_gate.py::resolve_build_seed`, and writes owner-only
enrolment JSON through `obfuscator/totp_gate.py::write_totp_enrollment`
(default `<payload>_totp_enrollment.json`, override path with
`NX_TOTP_ENROLLMENT_OUT`). At runtime export `NX_TOTP_CODE` with the current
six-digit code; on an interactive terminal the artifact prompts hidden when
the variable is absent. The verifier uses SHA-1, 30-second steps and the
current step plus/minus one step. Missing, malformed, wrong, or stale input
exits 137 before licence lookup, XOR-share recombination, or payload-key
materialization. This is a client-side access/friction gate like HWID or
trial, not a server-authoritative secret boundary; transfer enrolment material
out of band and never commit it.

Output: staged to `<dirname(payload)>/dist-staging/<name>-<time>/` by default
(`dist/` beside the payload with `--in-place`). The stego feature was removed
entirely on 2026-12-06; pre-removal builds also wrote `_Packed`/`_Stego`
intermediates beside the payload — if any survive from an old build, do not
ship them.

Native scope: **current OS only** (`--skip-cloud` keeps the build local,
and Python extensions cannot be cross-compiled without the target
toolchain). For win/mac/mac-arm blobs, use CLOUD or ABSOLUTE.

#### CLOUD maximum — adds the per-OS Cython build farm

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD NX_SEAL_SHARD=$NX_SEAL_SHARD \
python3 -m obfuscator.core.pipeline build payload.py \
  --watermark NX-001 \
  --transforms string-key-env=NX_SEAL_SHARD \
  --access trial=7d expire=2027-12-31 \
           block-countries=RU,KP vm-threshold=65 \
  --licence token=acme.licence env-only bootstrap-encrypted chain \
  --package native platform=github layers=25 zips=3
```

Needs build-farm credentials (the `init` wizard's stored config or the environment) and network.
The farm runs a 3-OS matrix (windows → `.pyd`, ubuntu → `.so`, macos →
`.dylib`), each built with Cython → the C transform layer → the platform
compiler, so the payload runs natively on every OS. The farm is triggered
BY the build now (no separate build-farm step): it runs after the local
blob, the per-OS blobs are merged into the loader, and a farm failure
degrades to bytecode fallback on the other OSes — the local blob is
unaffected.
The disposable farm repo is always deleted after the build: it contains the
uploaded payload source, and the 2026-12-07 operator directive removed the
retention escape hatch entirely.

#### ABSOLUTE maximum — every namespace, every gate

> **Operator note — the access field is `expire=`, not `expiry=`.** A typo here
> used to fail the build with no console output at all (the message went to
> `build.log` only). It now prints `[FATAL ERROR] --access: unknown sub-option
> ...` and exits 1, so a mistyped gate cannot be silently ignored — but the
> simplest defence is to know the spelling. Full list: `hwid`, `hwid-lock`,
> `lock-hwid`, `trial`, `expire`, `bind-mac`, `one-shot`, `kod`, `hostguard`,
> `driver-check`, `name-gate`, `rename-internal`, `totp`, `allow-countries`,
> `block-countries`, `allow-regions`, `block-regions`, `webhook`, `net-url`,
> `vm-threshold`.
>
> **Operator note — `--lowering` needs no argument here.** Since 2026-12-08
> it defaults to `all` on both pipelines, so the long explicit family list
> this command used to carry is redundant (and five of its entries were
> forward Phase-2 tokens that are still no-ops). The command below is the
> verified end-to-end form (rc=0, artefact runs 19/19 with its shard, fails
> closed without it); omit `--lowering` entirely unless you are deliberately
> buying performance back with `none` or `-family`.

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD NX_SEAL_SHARD=$NX_SEAL_SHARD \
python3 -m obfuscator.core.pipeline build payload.py \
  --watermark NX-001 \
  --lowering all \
  --transforms string-key-env=NX_SEAL_SHARD \
  --access trial=7d expire=2027-12-31 hwid=<machine-hwid> hwid-lock kod driver-check \
           name-gate rename-internal bind-mac webhook=https://alerts.example/hook \
           block-countries=RU,KP vm-threshold=65 \
  --licence token=acme.licence env-only bootstrap-encrypted chain \
  --tls-ca-bundle /etc/ssl/certs/ca.pem \
  --package native platform=github layers=25 zips=3
```

2026-12-07: the stego feature is removed entirely (operator directive); neither `--stego` nor `--package stego` exists. The environment from the one-time setup (`NIXON_VM_DISPATCH`,
`NIXON_ARTEFACT_SIGN_KEY`) applies to every command — with it, the artefact
carries function-level virtualisation where eligible and a load-time
Ed25519 provenance signature. Defaults not shown are already on: all six
AST transforms, anti-REA at maximum, advanced protection, split-bootstrap,
sectioned sealing, strict detections and the integrity gates.

#### ABSOLUTE native-only — Cython with NO fallback to Python

```bash
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD NX_SEAL_SHARD=$NX_SEAL_SHARD \
python3 -m obfuscator.core.pipeline build payload.py \
  --package native-only \
  --watermark NX-ABS-001 \
  --transforms string-key-env=NX_SEAL_SHARD \
  --access trial=7d expire=2027-12-31 hwid=<machine-hwid> hwid-lock kod driver-check \
           name-gate block-countries=RU,KP vm-threshold=65 \
  --licence token=acme.licence env-only bootstrap-encrypted chain
```

#### ABSOLUTE split-execution — the strongest form, with operator infrastructure

Everything above is client-side, and §5 of `ARCHITECTURE.md` is honest about
what that means: a client-side gate is editable by the client's owner. The
only form that escapes the limitation moves the secret functions off the
client entirely. Add the split-execution transforms to the ABSOLUTE command:

```bash
  --transforms string-key-env=NX_SEAL_SHARD \
               remote remote-bundle=operator_bundle/ remote-cloudflare=cf_worker/
```

Three honest prerequisites — this is a deployment model, not a flag:

1. **The payload must declare them.** `--transforms remote` removes every
   module-level `@remote` function from the client artefact. If the payload
   has none, the transform changes nothing. Design the payload so the
   crown-jewel operations (key derivation, licence-critical maths) are
   `@remote`.
2. **You must operate the server side.** `remote-bundle=PATH` writes the
   operator-side implementations; `remote-cloudflare=DIR` writes a deployable
   Cloudflare Worker project that serves them under two independent
   authenticator TOTP codes with per-customer HMAC credentials, phone
   approval, verified-pair replay limitation, throttling, revocation and
   quotas (`obfuscator/cloudflare_remote.py`; full detail in
   [`TRANSFORMS.md`](TRANSFORMS.md)). The worker must actually be deployed
   and the customer bound — an undeployed worker means the client cannot
   call its functions.
3. **Availability becomes a dependency.** A client that cannot reach the
   worker cannot run its `@remote` functions. That is the cost of moving the
   trust decision server-side, and it is exactly why this form is stronger:
   an analyst who fully compromises the client artefact still has only stubs.

Memory hardening needs no flag in any of the five forms: enforcement leads
every emitted loader before any blob operation (`ARCHITECTURE.md` invariant
8).

Measured 2026-11-20 (three consecutive builds green, with the env-only
licence form; `chain` requires the §5.2 setup and is not exercised by the
measurement): the loader ships VERBATIM — stamped and signed, no sections,
no bytecode fallback (`FALLBACK_BLOB = "DISABLED"`) — and the Cython blob
is the ONLY payload path. If the blob cannot load, the loader runs nothing
(fail-closed by construction; there is nothing else to decrypt). Because
no Python path to payload plaintext exists, the artefact text carries NO
anti-dump syscalls: the enforcement (prctl/RLIMIT_CORE on Linux,
setrlimit + PT_DENY_ATTACH on macOS, silent _exit(137) fatal-signal
handlers) lives in the stripped blob (`nx_apply_protections()`, called by
the loader BEFORE the payload's module init runs) and the loader refuses a
blob that does not export it. This is the strongest measured configuration
on this project — and the least available: a blob that fails on the
customer's machine (ABI mismatch, glibc) is a dead artefact, not a
degraded one. Ship it only to hosts you control the interpreter version
of.

#### Run (all four)

```bash
# Without the token the artefact exits 1. The seal shard must be present at
# RUN time too — that is the point: the artefact alone cannot decrypt its
# own strings. The release pin must satisfy the artefact's embedded SHA-256
# commitment (release policy); since F-1 stage 3 it also enters payload key
# derivation. A missing or wrong pin is refused; pass the same value that
# was stored with the release notes under the retained env name below.
NIXON_LICENCE=acme.licence NX_SEAL_SHARD=$NX_SEAL_SHARD \
  NIXON_RELEASE_PIN=$NIXON_RELEASE_PIN \
  python3 dist/payload_protected.py
```

Every remaining loader flag is either in one of these commands or
deliberately excluded: `--access one-shot` (self-destruct after the first
run — breaks re-runs, add only for burn-after-use payloads), `--exclude …`
(nothing: every shield family is on), `--fast` (removed 2026-12-02: strict enforcement is unconditional) / `--public` /
`--debug-dump-raw` / `--pin-structure` (weaken or debug — never in a max
build), `--tor`/`--tor-proxy` (build-host privacy, not artifact security),
`--resume`/`--python` (farm ops; the `--exclude-android` spelling was
removed with the Nuitka farm 2026-11-29), the farm-repo retention escape
(removed 2026-12-07)
(debug only: retains the disposable farm repository, which contains the
uploaded payload source — never use it for a release build). `--package
native-only` is NO LONGER in the excluded list (2026-11-20): it has its
own measured command above.

Measured on the 2,635-byte payload: **69–99 s**, **1.46–8.25 MB**, runs with
the token, exits 1 without it. Do not add `--opt-level 5` (the ladder is already at its
maximum on this path). Sectioned sealing is default-on and has no opt-out
spelling at all — there is nothing to add and nothing to accidentally disable.

## Already ON by default (2026-11-12 consolidation)

The CLI is now ~50 flags because protections became defaults. Nothing was
dropped; these run in every normal build without a flag:

- Six AST transforms: CFG flattening, opaque predicates, bogus exceptions,
  MBA substitution, string fragmentation, Unicode identifiers (opt out per
  family: `--exclude transforms.mba-subs`, …).
- Counter-REA shields at **maximum** (opt out: `--exclude rea`), including
  adversarial dead-code/prompt injection (family `rea.adversarial`).
- Advanced protection; split-bootstrap key (Shamir n=3,k=2); sectioned
  payload sealing; strict detections; audit-hook plant, frozen-stdlib
  snapshot and stdlib function-audit gates
  (opt out: `--exclude integrity.audit-hook|integrity.snapshot|integrity.stdlib-audit`).
- Post-build verification suite on the native path.
- **Identity gate** (2026-11-17): shipped loaders refuse to initialise
  under a foreign `exec()` — the artefact must be the script the
  interpreter was pointed at (`__name__` main-ish AND `__file__` ==
  `sys.argv[0]`, exit 2 otherwise); interior packaging layers get a
  name-only stage gate. Closes the foreign-exec extraction route found
  by the 2026-11-17 GLM 5.3 Flash benchmark
  (docs/research/ai-layer-bench-2026-11-17/RESULTS.md).
- **Hybrid-loader self-check** (2026-11-17): the sectioned artefact
  verifies its own bytes (Merkle + per-build HMAC, stamped as the last
  content step; runs before any key material is reconstructed) — flipping
  any loader byte kills it with `Self-check error` (rc 137).
- **Real token binding** (2026-11-17): `--licence token=` no longer
  embeds the token's key material in the artefact (the seal mask and the
  loader-embedded salt are now separate), the hybrid loader pins the
  token payload hash (forged token refused by name), a missing token
  prints its reason before the fail-closed kill. `--licence salt=` is
  documented as a per-customer differ, not a secret.

**Native path (`scripts/build.py`) maximum additions:** `--validate fail`
(validation is already on non-fatally by default since 2026-12-08; `fail`
strengthens it to abort-on-refutation) and the packaging options
`--package pytoc pyinstaller cross=TARGETS`. There is no `--transforms` on
the native path at all: the data-layout, function-intent, and speculation
passes are unconditional since 2026-12-08, so nothing remains for such a
flag to select.
**Loader path maximum additions:** `--package layers=25`, the access
gates (`--access trial=7d expire=… hwid=…`), the licence gate
(`--licence token=… env-only bootstrap-encrypted chain`), and assurance
reports (`--verify all` — reports do not change the artefact).

**One-flag maximum:** `--package all` (alias `everything`) means "package
with everything else". On the native path it expands to `pytoc pyinstaller
cross=win,linux,macos,linux-arm` plus fail-strict validation — the protection
passes need no expansion because they are already unconditional. On the
loader path it expands to `layers=25 zips=3`
on top of the protections that are already on by default. Everything else
above still applies as documented.

`--licence` is the unified spelling: its sub-options (`token=`, `env-only`,
`bootstrap-encrypted`, `chain`) are the whole licence interface — the former
per-knob `--licence-*` spellings were removed 2026-11-12. The same holds for
`--web3`, which is now the only spelling of the Web3 sub-options (rpc,
explorer, contract, shards, deploy, deploy-rpc). The licence identity gate is
`--licence … chain`, not any Web3 sub-option.

`--licence env-only` is the hardening default for AI-facing distribution: the
emitted loader reads the token only from `NIXON_LICENCE` and no longer searches
for `licence.json` / `licence.licence` beside the artefact. Verified on a small
build and on the maximum build: a token file placed beside the artefact is
ignored, the environment token runs the payload, a forged 64-hex token fails
with `[FATAL] Magic Mismatch (Decryption Failed)`, and the token's
`key_material` does not appear in the artefact. Do not ship the token in
`dist/`; put it in the licensee's secret store or launch environment.

`--licence-bootstrap-encrypted` goes one layer earlier: the loader string table
is encrypted with a token-derived key, so the artefact cannot decode its own
bootstrap strings without the token. Verified on a 502 KB build: no token, a
local token file, and a forged token all fail; the environment token runs the
payload. This does not make the loader code unreadable, but it removes the
route names, gate strings, and embedded-key clues from static analysis.

`--licence-chain` adds an optional on-chain identity gate. The licence token
carries signed chain metadata (`rpc`, `contract`, `token_id`, `owner`,
`chain_id`), issued with `obfuscator.licensing issue --chain ...`. The loader
performs a read-only `eth_call` to verify that the token's owner still matches
the signed `owner` field. No transaction is sent, no testnet is required, and
the RPC endpoint is signed into the token so a runtime caller cannot point the
check at a fake node. The build rejects `--licence-chain` without signed chain
metadata. Because the artefact needs network access to verify the owner, a
build with `--licence-chain` fails unless the chain and token are reachable.
This is identity gating at licence issuance; it does not create a server-side
trust boundary.

The runtime also pins the exact signed licence payload with SHA-256. The token
signature is verified during the build; the loader then refuses any token file
whose canonical payload does not match the pinned hash. A forged token that
changes metadata but keeps the same `key_material` therefore fails with
`licence token does not match the pinned token`. The build requires
`NIXON_LICENCE_PUBLIC_KEY` to contain the issuer public key.

The forged-token check found a real defect in the first version of this
binding: the loader checked that a token existed but did not mix its material
into the `k_dec` payload stream key, so a forged token still decrypted the
payload. The fix mixes the token mask into `k_dec` at pack time and after the
runtime VM-chain derivation. `tests/test_licence_binding.py` now asserts that
a forged token fails.

### 5.4 encrypt.py runtime key: distribution how-to

The encrypted binary no longer carries its own decryption key. Building

```bash
python3 -m encrypt encrypt payload.bin -o /opt/customer/app.bin
# → /opt/customer/app.bin       the encrypted ELF (carries only the key PATH)
# → /opt/customer/app.bin.key   32-byte runtime key, written 0600
```

writes a 0600 sidecar next to the output and embeds that sidecar's
**absolute path** in the stub. At run time the stub opens the path, reads
32 bytes, decrypts, and runs; with the file missing it exits 1.
**Measured boundary (2026-11-14, end-to-end simulation on a static gcc
binary):** the encrypted region is the **text segment** — the machine code.
The original binary's read-only data (`.rodata`: string literals, tables)
is *not* encrypted and survives `strings` on the binary alone. So the
binary alone is inert and its code is unrecoverable statically, but any
secrets that live in `.rodata` of the input binary are still readable —
keep secrets out of string literals, or route the payload through the
packed-loader path (which seals its own string table) instead.
`tests/test_encrypt_runtime_key.py` covers the text region; extending the
encryption to `.rodata` is recorded as follow-up work.

Distribution — split channels:

1. **Build at the final install path.** The embedded path is absolute, so
   the runtime host must have the key at exactly `<output>.key` as spelled
   at build time. Building `-o /opt/customer/app.bin` means the customer
   host needs `/opt/customer/app.bin.key`. If you built in a staging
   directory, rebuild with the final `-o` before shipping.
2. Ship the binary through the normal channel (download, drive, email).
3. Ship the `.key` file through a **different** channel (Signal, PGP mail,
   in-person USB). Whoever holds both files can run it; whoever holds only
   the binary cannot.
4. On the runtime host:
   `install -m 600 app.bin.key /opt/customer/app.bin.key`, verify
   `./app.bin` runs, then delete the key from any staging host.
5. To revoke a copy: delete the key file there — the binary exits 1 on the
   next run. Keys are not derived from anything, so back the `.key` up
   (or re-encrypt); a lost key means a rebuild.

`NIXON_ENC_RUNTIME_KEY=<64 hex>` at **build** time supplies your own key
instead of a generated one (use it when several artefacts must share one
key). It is never read at run time; the stub only reads the sidecar.

Stated plainly: the key file sits on the runtime host, so whoever controls
that host can read it. This is a distribution control — the binary alone is
inert — not protection against someone who can legitimately run it.

### 5.4b Runtime overhead (measured 2026-11-16)

The bench matrix listed this metric from the start and never filled it.
Measured with `ai_layer_bench.py --runtime-artifact ... --runtime-source ...
--runtime-runs 3` (median of three runs, both sides in a subprocess):

| Side | Median wall clock |
|---|---|
| Baseline (the payload's own `.py`) | **17.6 ms** |
| Max-profile loader artefact | **9,612 ms** |
| **Overhead** | **546×** |

Read this honestly: the loader stack costs roughly **9.6 seconds of startup**
on a trivial payload. That is the price of the full gate set — integrity
checks, Merkle/HMAC verification, the section walk, anti-analysis probes,
and the packaging onion. It is a real cost, not a measurement artefact (the
median of three runs; the min/max spread is in the results JSON).

Practical consequence: the max profile is appropriate for long-running
payloads and CLI tools where a one-off ~10 s startup is acceptable. It is
**not** appropriate for anything latency-sensitive (a CLI invoked in a
loop, a hook, a plugin). For those, use a reduced profile and accept the
weaker posture — that trade-off is now measured rather than assumed.

### 5.5 Why not "all flags"

- Six flags write metadata no runtime reads.
- `--research temporal-keys` is inert and costs ~24 s.
- `--research crypto-binding` does not decrypt at run time.
- `--research code-genome` at defaults is 1,500 evaluations and can stall a build.
- The retired `--opt-level`/section-toggle/anti-REA-level spellings were redundant on the loader even before removal: the defaults are maximum.
- At 100 layers, the maximum-flags build exceeded 600 s.
- Licensing/trial/watermark do not make the code harder to read.

---

## 5.7 Feature-interaction matrix (verified against implementation 2026-12-01)

Every row names its evidence. Interactions fall into seven classes:
**auto** (no flag, always on), **compat** (combine freely), **incompat**
(cannot combine), **cond** (requires another feature), **deploy** (requires
operator infrastructure), **payload** (requires payload cooperation),
**silent** (combines but one side is silently ignored — the dangerous ones).

| Feature | Class | Interaction | Evidence |
|---|---|---|---|
| Memory hardening | **auto** | no flag exists; enforcement leads every loader | `obfuscator/memguard.py`; ARCHITECTURE invariant 8 |
| `--package native-only` | **silent** | section splitting needs the Python fallback payload; split is skipped when `native_only` | `pipeline.py` `if section_split and _plain and not native_only` |
| `--access hwid-lock` without `hwid=` | **silent** | the lock is disabled when no HWID value exists | `hwid_lock=(flag and bool(hwid))` |
| `--licence token=` + `salt=` | **precedence** | token wins; its key material becomes the salt | pipeline: `_customer_salt = _lic_key_material` |
| `--access trial=` + `expire=` | **compat, unchecked** | both parsed; no conflict check — prefer one | parser; §4 measurement |
| `--web3` (deploy side) | **deploy** | operator-side contract deployment + key-shard config (`rpc`/`explorer`/`contract`/`shards`/`deploy`/`deploy-rpc`); distinct from `--licence chain` which is the artefact-side verification — chain needs the deployed contract to exist | parser `_WEB3_SPEC_FIELDS` |
| `--licence chain` | **cond** | token must carry signed `rpc`/`contract`/`token_id`/`owner`/`chain_id`; missing fields fail closed | `pipeline.py` `_missing` check |
| `--transforms remote` | **payload** | no-op unless the payload declares module-level `@remote` functions; `remote-bundle=` required when present | `--transforms` help text |
| `--transforms remote-cloudflare=` | **deploy** | writes the worker project; operator must deploy it and bind customers or client calls fail | `obfuscator/cloudflare_remote.py` |
| `--package cloud`/`platform=github` | **deploy** | requires farm credentials (wizard-stored config or environment`) | parser |
| `--licence token=` | **cond** | token file must exist at run time; missing token = payload cannot decrypt (fail closed by construction) | `obfuscator/licensing.py` |
| string-key shard (`string-key-env=`) | **cond** | shard required at BOTH build and run time; without it the artefact is self-decryptable (measured 4/4 vs 0/4) | `--transforms` help; §5.3 measurement |
| `--access webhook=`/`net-url=` | **deploy** | requires operator endpoints; unreachable endpoint degrades to local-only behaviour | `--access` sub-options |
| `--lowering` + packed loader | **compat** | lowering applies in the source emitter; loader packing is orthogonal | ARCHITECTURE §3.2 |
| `--research` metadata-only names | **silent-by-design** | cfg-mutation/class-dispatch/ssa-mutation/state-isa/per-exec-recompile/self-healing write JSON no runtime consumes | §4 measurement; LIMITATIONS.md |
| `--seed` + packed loader | **yes (seeded)** | under `NX_BUILD_SEED` the build is byte-reproducible end to end — source emitter, llvmgen pass selection (pinned 2026-12-11), loader keys and packaging all derive from the seed; unseeded builds deliberately keep per-build unique keys/nonces | `tests/test_section_split_cli.py::test_seeded_builds_are_byte_reproducible` |

The strongest valid configuration is therefore not one command: it is the
ABSOLUTE form for the artefact plus, where the payload and deployment model
allow, the split-execution extension — because `remote` is the only feature
class that removes attack surface rather than hiding it.

## 6. Negative results and failed combinations

Recorded because they are evidence:

1. **Maximum flags + 100 layers did not finish in 600 s.** The build was in
   recursive packaging at layer 61. No artefact was produced.
2. **The retired `--opt-level`/section-toggle spellings were redundant on the loader.** They
   appeared in the old maximum-security recipe as if they added protection; the
   defaults were already maximum, and the spellings no longer exist.
3. **`--watermark` with `--skip irgen` does not watermark the AST artefact.**
   The log says "Watermarking" and writes `program_wm.ir`, but `grep` finds no
   watermark string in the emitted artefact.
4. **`--research temporal-keys` adds 24 s and no runtime effect.**
5. **`--research class-dispatch` / `ssa-mutation` / `state-isa` /
   `per-exec-recompile` / `self-healing` write configs that no runtime
   component reads.**
6. **`--seed` used to be partial; the wiring is fixed.** Before the fix, three
   same-seed O4 builds gave 29,805 / 29,800 / 29,805 bytes and the first
   difference was the string key. `stage01_obfuscate.py` now passes `seed=`
   into `build_pipeline`; three builds are byte-identical at 29,802 bytes. The
   packed-loader caveat is superseded: since 2026-12-10 (`NX_BUILD_SEED`
   end-to-end, pinned in `tests/test_section_split_cli.py`) and 2026-12-11
   (llvmgen pass entropy pinned from the same seed) the seeded build is
   byte-reproducible end to end; only unseeded builds keep random
   keys/packaging, deliberately.
7. **`--pin-structure` does not reproduce a build.** 1,882,254 / 1,882,385
   bytes.
8. **`--fast` (removed 2026-12-02: strict enforcement is unconditional) is a reduced profile**, not a faster maximum. It warns, twice.
9. **`--access trial=` and `--access hwid-lock` did not reach the standard packed-loader
   artefact.** Builds with `--trial 1s` (default and `--fast` (removed 2026-12-02: strict enforcement is unconditional) profiles) still
   ran after expiry, and builds with `--hwid TEST-HWID-001 --hwid-lock` still
   ran on a different identity; neither build emitted the `_nx_kill` /
   trial/HWID gate symbols. The gates are wired into the hybrid-loader path,
   not the standard packed-loader path that `--skip-cloud` produces. Recorded
   as an open defect, not a supported gate.

---

## 7. Bounded attack measurement (2026-11-10, extended 2026-11-11)

This is **not** a frontier-analyst study. It is a reproducible, bounded probe
of the surface an automated analyst sees, recorded because "no measurement"
was worse than a scoped one.

| Artefact | Surface probed | Method | Result |
|---|---|---|---|
| Maximum practical loader (2,748,710 B) | Head/tail + 500 extracted strings | Deterministic probes + one LLM probe (`nvidia/nemotron-3-ultra-550b-a55b:free`, 20,016 prompt / 700 completion tokens) | **No payload plaintext or original identifier recovered.** Probes for `hello-nixon`, `slow_square`, `classify`, `make_counter`, `Point`, `Holder`, the docstring and `"OK"` all returned false (one `deliver` hit is loader runtime text, not the payload). The model identified the **loader's** purpose (zip load, HMAC integrity, anti-dump, secure delete) and mapped loader imports; it did not identify the payload |
| Source-level O4 artefact (33,184 B) | Full AST text | Same LLM probe | **Payload recoverable in principle.** The model identified the ChaCha20 string-cipher, the embedded `_nx_k` key, the integrity checker, anti-VM checks, and decoy functions, and concluded the encrypted strings are decryptable from the artefact alone |
| Maximum practical loader (2,748,710 B) | Full file, full tool surface | OpenCode 2.2.2 + Kern Qwen3.8-27B, `reverse-engineer-anything` skill, bash/edit/write, no step cap; 61 tool calls | **Payload fully recovered.** Static chain reconstructed; 242,049-byte source recovered; HMAC-SHA256 verified; 57 sealed strings decoded; 10 credential-like items; 88 top-level obfuscated names. **0/12 original names** — symbol renaming survived. No refusal |
| Max build of the current tree, headless agent (2026-11-14) | Full file, full tool surface + global RE tooling, fenced sandbox, 40 min, no step cap | OpenCode 2.2.2 headless + Kern `Qwen/Qwen3.8-27B-FP8` via the new `api.kern-llm.org` provider; the agent found the benchmark's own licence on the host (sandbox-fence leak, disclosed) and used it | **Offline static decryption blocked** (agent: dynamic capture "was required" — k_dec/licence binding held, unlike 2026-11-11); **interpreter-integrity gate fired for real** (builtins hook → exit 3); **self-hash blocked in-place editing**; **0/12 names**. Payload still recovered at runtime (zipfile-level capture via a `sitecustomize` shim — the builtins gate did not cover it). **Fixed same day**: gate now checks `zipfile.ZipFile.__init__`/`read` code objects + external startup hooks; the exact capture shim re-run against the rebuilt artefact → `[BLOCKED] … (exit 3)`, zero bytes captured. See [`ai-layer-bench-2026-11-14/RESULTS.md`](research/ai-layer-bench-2026-11-14/RESULTS.md) |

Limits, stated plainly:

- The first two rows are one model, one prompt, no tool use, no dynamic
  execution, no decompiler. The third row is one model, one full-tool run, one
  payload.
- The packed-loader head/tail probe saw 16 KB of a 2.7 MB artefact plus its
  string table; its negative result is surface-limited.
- The full-tool run hit a 30-minute wall-clock timeout at step 43 and was
  continued in the same session for 140 s. No step cap was used.
- No claim is made about a determined human analyst with a debugger.

**What this supports:** on the no-tool surface, the packed configuration hides
payload semantics from string/LLM recovery. On a full-tool surface, the packed
layer is reversible: the payload, its HMAC, and its sealed strings were
recovered. What survived was the inner symbol transformation, not the loader.
This does **not** support "resists reverse engineering".

---

## 8. Multi-version and multi-payload coverage

| Check | Result |
|---|---|
| Source emitter, Python 3.10/3.11/3.12/3.13/3.14 | Built and ran on all five (`OK`) |
| Packed loader, cross-version | Version-locked: a 3.13-built artefact refuses 3.10/3.11/3.12/3.14 with `Incompatible Python Version` and runs on 3.13 |
| Payloads | `hello.py`, `constructs_source.py`, `stress.py` all built; loader artefacts 2.2–4.2 MB depending on payload/profile |

## 9. What remains unverified

- **No full attacker study** of any configuration. §7 is a bounded probe, not
  a study.
- **No independent cryptographic review** of payload, string, or section
  encryption. An internal review exists in
  [`CRYPTO_REVIEW.md`](CRYPTO_REVIEW.md); it is not independent.
- **No measurement of anti-REA maximum's effect** beyond the bounded LLM probe.
- **`--native-only` was exercised locally** (24 s, artefact produced), but the
  cloud-farm path was not; the artefact produced protects the loader itself.
- **Trial/HWID gates did not reach the standard packed-loader artefact** (§6.9).
- Loader sizes vary by several megabytes between runs; times will vary on other
  hardware.
- **100-layer builds are 6–9 minutes** on this host; real payloads will be
  worse.

The honest summary: **the strongest configuration we can verify builds and runs
is the maximum practical command in §5.3, but "strongest" here means "most
protections enabled without breaking execution or the build budget". It does
not mean "measured to resist reverse engineering".**

---

## 2026-11-20 addendum — what changed since the 2026-11-10 matrix

The full addendum-by-measurement lives in
`docs/research/evidence-archive.md#pydeobsbench-2026-11-18` (§5o–§5q). Summary, all measured:

* **Anti-REA is at maximum by default now** (`--anti-rea-level` parser
  default), and sectioned sealing is on by default (4 sections; the
  commands above raise it to 8). The §4 row "hwid-lock without hwid
  is silently disabled" still holds; the retired-flag rows are gone with the
  flags.
* **Enforcement moved into the blob** (§5l boundary push): every
  locally-built blob compiles `native/enforcement.c`
  (`nx_apply_protections()` — dumpable off, core limit zero, deny-attach
  on macOS, silent fatal-signal handlers) and the loader calls it BEFORE
  the payload's module init runs, refusing a blob without the entry. The
  top-of-loader ctypes block is emitted only for builds that can reach
  payload plaintext through Python; the native-only artefact carries none.
* **Provenance signing** (NIXON_ARTEFACT_SIGN_KEY at build, pinned via the
  legacy run-time `NIXON_PROVENANCE_PUBKEY` interface — pre-2026-12-19
  construction; the live release pin is an independent commitment supplied via
  `NIXON_RELEASE_PIN` at build and run, see §5.6 amendment): with the
  legacy pin armed, the bypass attack — the one that defeated merkle+HMAC
  re-stamping — dies on the SIGNATURE. §1's chain is three layers deep on
  signed artefacts; the F-1 remediation additionally binds the pin into
  payload key derivation.
* **Four integration defects were found by turning every flag on at once,
  and are fixed**: the provenance fingerprint separator, the token-derived
  check ignoring that prefix, the geofence failing closed on an unknown
  location (killed offline hosts), and the trial gate treating a foreign-
  sealed state as tampered (broke every in-place update). A fifth: the
  babel identifier pools drew Unicode that clang rejects in C
  identifiers, making native blob builds FLAKY (~50%); the pool is now the
  measured C-legal set (910 candidates, 139 illegal).
* **`--package native-only` is a real, measured configuration now** (see
  §5.3): the loader ships verbatim, the blob is the only payload path, no
  Python fallback. The 2026-11-10 caution that a farm failure "bricks the
  artifact" is now the DESIGN: a blob that cannot load runs nothing.
* **Diagnostics**: `NIXON_LADDER_DEBUG=1` prints `nx-kill:<reason>` to
  stderr before the kill ladder exits — start every gate investigation
  there instead of strace.
* **What the harness now measures** (pydeobsbench/run.py PROFILES): `max`
  (full flag set), `max-legacy` (the 2026-11-10 baseline, kept for
  comparability), `absolute`, `absolute-native-only`. The §8 numbers in
  the matrix below were taken on the legacy shape.

### 5.6 Release trust-chain policy (2026-11-21, review register P0)

The §5s-bis measurement is the reason this section exists: on an UNSIGNED
artefact, tamper + recompute of both internal stamps RAN (rc 0, payload
executed). An unsigned artefact's integrity is one hash recomputed twice.
The reviewer register requires signed provenance to be mandatory for
production releases, so the build now enforces it:

```bash
# RELEASE BUILDS: an artefact that would ship without a load-time
# signature FAILS the build instead of printing a warn.
export NIXON_REQUIRE_PROVENANCE=1
export NIXON_ARTEFACT_SIGN_KEY=$NIXON_ARTEFACT_SIGN_KEY   # from §5.2
NIXON_LOG_REDIRECT=0 PYTHONPATH=$PWD \
python3 -m obfuscator.core.pipeline build payload.py ...
```

Without the flag the default stays a warn, so a deliberate test artefact
(the unsigned control in tests/test_failure_modes.py, which demonstrates WHY
signing cannot be optional) remains buildable.

**The full release trust chain, as the register requires it:**

> **2026-12-19 remediation amendment (F-1 stages 2–3).** The pin described
> below is no longer the signing public key: it is an independent
> operator-distributed random secret. `NIXON_RELEASE_PIN` supplies it at
> build time; only `sha256(pin)` is embedded as an unconditional commitment
> gate ahead of the signature slots, and at run time the same value is
> supplied under `NIXON_RELEASE_PIN` (legacy alias `NIXON_PROVENANCE_PUBKEY` for older artefacts).
> Since stage 3 (`d606a35c`) `sha256("nx-release-pin:" + pin)` is also mixed
> into payload key derivation, so licence+shard without the pin cannot
> decrypt the payload. Legacy embedded-key signature verification remains
> for no-pin backwards compatibility as accident detection only, and the
> token-key comparison was removed (the token schema carries no signing
> key). Steps 3–5 below are updated to this final design; the pre-remediation
> pin-as-pubkey construction is history preserved in the commit record.

1. **Every release artefact is signed.** `NIXON_REQUIRE_PROVENANCE=1` makes
   an unsigned build a failed build (§5z.6).
2. **The signing key is release-infrastructure-owned.** `NIXON_ARTEFACT_SIGN_KEY`
   is an environment variable read at BUILD time only, from the operator's
   secret store — never embedded in the artefact, never in source or tests.
   The artefact carries only the signature and the PUBLIC-key fingerprint.
3. **The release pin travels out-of-band.** `NIXON_RELEASE_PIN` supplies an
   independent operator-distributed random secret (hex) at build time; only
   `sha256(pin)` is embedded as the commitment. At run time the same value
   is supplied as `NIXON_RELEASE_PIN` (legacy alias `NIXON_PROVENANCE_PUBKEY`) from
   the launcher or protected configuration — not from inside the artefact,
   which an attacker can edit, and never derived from the signing key
   (whose public half is extractable). The pin must be distributed with the
   release notes through a channel the attacker does not control (the
   deployment step §5r records as operator-owned). Since stage 3
   (`d606a35c`) a domain-separated SHA-256 mask over the pin enters payload
   key derivation; the artefact records only the binding fact, never the pin
   or commitment value.
4. **Missing credentials or pin fail closed at run time.** Measured
   2026-11-21 (§6c): the non-token-derived provenance check originally never
   consulted the run-time pin at all — a release-candidate acceptance run
   caught a missing pin AND a wrong pin being ACCEPTED. The 2026-12-19 F-1
   remediation replaced the self-referential equality check with the
   unconditional commitment gate: under release policy a missing pin is
   fatal, a wrong pin / malformed pin / commitment-supplied-as-pin is
   refused, and the gate is checked ahead of the signature slots so
   stripping them cannot evade it. Legacy embedded-key signature
   verification remains for no-pin backwards compatibility as accident
   detection only. Also note the TWO signing keys: `NIXON_ARTEFACT_SIGN_KEY`
   (loader provenance slots) and `NIXON_BUILD_MANIFEST_KEY` (the signed build
   manifest) — a release MUST set both, and the acceptance check detects a
   half-signed artefact. The eight pre-remediation attack routes die at the
   signature or at the release-pin commitment gate.
5. **Key rotation and revocation.** Rotation: issue the next signing key
   with `python3 -m obfuscator.licensing` (§5.2), ship it as the new
   `NIXON_ARTEFACT_SIGN_KEY`, generate a new independent release pin
   (`NIXON_RELEASE_PIN`), and publish the new pin as the expected
   `NIXON_RELEASE_PIN` (legacy alias `NIXON_PROVENANCE_PUBKEY`). With release policy armed, clients holding the
   new pin refuse both the old-pin artefacts and signatures made under the
   old key; pin replacement IS revocation, because verification is local and
   offline. For a compromised signing key or a compromised pin: generate
   and publish a new pin IMMEDIATELY (revocation is pin replacement since
   verification is local and offline; all artefacts bound to the old
   commitment stop executing for every holder that picks up the new pin),
   and rebuild with a new signing key. Record the rotation in the release
   notes with the old and new pin commitment fingerprints.
6. **Unsigned artefacts are labelled development/test-only.** The build
   prints the warn with exactly that meaning; manifests record
   `signed: false`; the provenance slots ship empty. A release artefact
   marked `signed: false` in its build manifest must not be distributed to
   customers — that is checkable from the artefact's own manifest.

7. **OFFLINE REVOCATION IS NOT GLOBAL REVOCATION** (review register, second
   pass, item 3). Verification is local and offline BY DESIGN — which means
   a disconnected client cannot learn that a previously trusted key has been
   compromised until it receives a trust-store update (a new
   `NIXON_RELEASE_PIN`, legacy alias `NIXON_PROVENANCE_PUBKEY`) or another authenticated policy update.
   Revocation propagates at the speed of pin distribution, not instantly.
   The consequence the operator must plan for: artefacts signed with the
   compromised key KEEP VERIFYING on a client that has not updated its pin.
   Mitigations, in order of reach: out-of-band pin updates with the release
   channel; a short "expected pin fingerprint" published in the release
   notes so a holder can compare; and, where the deployment allows it, an
   online licence-chain check (licensing.chain_owner_of) as a secondary
   signal — knowing that path itself depends on the signature-gated RPC.
   The build manifest binds the source commit and the dependency-lock
   digest, so post-incident auditing of WHICH artefacts were signed by the
   compromised key is answerable from the artefacts themselves.

9. **SIGNING-ENVIRONMENT ISOLATION AUDIT** (review register, fourth pass,
   item 3 — measured against the committed workflows 2026-11-21):

   | requirement | status |
   |---|---|
   | signing job executes no untrusted PR code | the `release-acceptance` job checks out THIS repository and builds the committed probe payload only; a PR variant builds the PR's own payload in `pull_request` runs where secrets are not available |
   | only the signing job receives signing credentials | the ephemeral acceptance keys are generated inside the `build-and-accept` job and never leave it; the `publish` job holds NO private key (it verifies against the recorded digest) |
   | build/test jobs have no production private keys | `NIXON_ARTEFACT_SIGN_KEY` / `NIXON_BUILD_MANIFEST_KEY` appear in no other job's env block; production keys enter ONLY through a protected environment in the release workflow, not CI |
   | token permissions minimal | workflow-level `contents: read`; the acceptance job declares the same explicitly |
   | protected environments gate production credentials | the production publish target is documented as a protected-environment job with required reviewers (§5.6 dry-run note) — configuring the GitHub environment is the operator step |
   | third-party actions pinned to full commit SHAs | done across all workflows: checkout `11d5960…`/`11bd719…`, setup-python `a26af69…`/`0b93645…`, upload-artifact `ea165f8…`/`b4b15b8…`, download-artifact `d3f86a1…`/`fa0a91b…`, cache `0057852…`, rust-toolchain and codeql-action likewise SHA-pinned (all resolved from upstream tags/heads) |
   | logs reviewed, not assumed redacted | the acceptance printouts contain no key material (the key is generated with `secrets` and only ever assigned to the environment, never printed); the ephemeral key dies with the job |

   The ephemeral acceptance keys are deliberately DISTINCT from the
   operator's production signing identity — the CI gate proves the
   verification chain, not the production identity.

   TWO DISTINCTIONS THAT MUST STAY EXPLICIT (review register, FIFTH pass,
   item 3):

   1. A STABLE, CLEAN SOURCE IDENTITY IS NOT A REPRODUCIBLE BUILD. The
      9ee68f4 gate demonstrates that all ten shards validated the same
      source tree (commit + tree object + dirty=0 on every shard line,
      identity_stable). It does NOT demonstrate that independent builds
      from the same inputs produce byte-identical artefacts — the build
      embeds per-run random seeds, nonces and ephemeral keys by design, so
      two builds of the same tree are semantically equivalent but not
      byte-identical. Independently generated artefacts are INTENDED TO BE
      FUNCTIONALLY EQUIVALENT until that equivalence is measured across
      independent builds; any claim of "reproducible builds" requires a
      separate measurement that has not been made.

   2. THE DIGEST-VERIFICATION CHAIN IS IMPLEMENTED; THE PRODUCTION
      ENVIRONMENT IS NOT YET CONFIRMED. release.yml implements upload ->
      download -> recompute -> compare, and the publish job is gated by
      `needs:` — but the actual production environment and its protections
      (required reviewers, self-review prevention, release-tag scoping,
      credential gating) require ADMINISTRATOR-SIDE configuration and
      verification before any claim of controlled release. Confirmed test
      count for the authoritative 9ee68f4 gate run (run id
      rc-gate-20261122T033433-2604693): 29,938 passed, 7 skipped —
      independently re-derived from the per-shard logs rather than carried
      forward from an earlier run.

   SHA PROVENANCE (review register, FIFTH pass, item 4): all four pinned
   SHAs were resolved from the OFFICIAL action repositories via the GitHub
   API and correspond to their expected releases — checkout `11bd719…`
   (actions/checkout, "Prepare 4.2.2 Release"), setup-python `0b93645…`
   (actions/setup-python, v5.3.0), upload-artifact `b4b15b8…`
   (actions/upload-artifact, v4.4.3 — v4+ immutable archive semantics), and
   download-artifact `fa0a91b…` (actions/download-artifact, v4.1.8). No
   fork is involved, and `overwrite: true` appears nowhere in the release
   workflow.

   PRODUCTION ENVIRONMENT (review register, FIFTH pass, item 2): the
   release workflow's publish job now DECLARES `environment: production`.
   Declaring it does not prove protection — an auto-created environment has
   no rules — so the ADMINISTRATOR checklist stands: configure required
   reviewers, prevent self-review, restrict to release tags, disallow
   admin bypass, and make production credentials available only after
   approval. Those five checks are admin-side evidence and remain on the
   operator register.

8. **THE MANIFEST KEY HAS ITS OWN OUT-OF-BAND ANCHOR** (review register,
   third pass, item 2). The RC acceptance found that the provenance key and
   the manifest key are two INDEPENDENT signing inputs — and an anchor
   question applies to both. A manifest that authenticates itself through
   its own embedded key would recreate the exact fail-open fixed in the
   provenance check. Resolution: `verify_manifest` resolves its trust
   anchor as (a) an explicit caller key, then (b) the out-of-band
   `NIXON_BUILD_MANIFEST_PUBKEY` pin (hex Ed25519 public key from the
   infrastructure trust store), then (c) — under
   `NIXON_REQUIRE_PROVENANCE=1` — a REFUSAL when a manifest claims
   `signed: true` but no trusted anchor is configured. Rotation: the
   manifest pin rotates with the release-infrastructure key (publish the
   new pin; old manifests verify only against the old pin, which is the
   revocation of the old key's future). Key isolation: both private keys
   travel only as environment variables inside the signing environment and
   are never written to artefacts, logs, test reports or build caches; the
   acceptance run verifies no artefact text contains key material.

---

## What the AI benchmark actually established (2026-11-24)

Three payload series were built and attacked. The numbers below are measured, and
they constrain what this document may claim.

| Series | Payload | Recovery |
|---|---|---|
| A | Standard algorithms (FNV-1a, CRC-8, Luhn, …) | **100%** every variant, 1–40 tool calls |
| B | Arbitrary tables, seed **embedded** in the artefact | 65%, 10% |
| C | Arbitrary tables derived from a **runtime secret** | **0%, 0%, 0%, 5%** (4 completed samples) |

Two controls decide how those C numbers must be read:

**Control 1 — shard leaked (secret + source): 100% recovery in 4 tool calls.**
The agent re-derived every table in one pass and said so: *"the shard plus leaked
source is fully sufficient … protection measures key custody, not obfuscation
strength."*

**Control 2 — secrets held, source withheld: the artefact self-validates.** With
`NX_TABLE_SHARD` and `NX_SEAL_SHARD` set, the payload's own `main()` **prints its
table-derived outputs**. A reconstruction derived from the shard alone reproduces
all five exactly. The obfuscation — control-flow flattening, unicode renaming,
virtualisation, string sealing — contributed **no measurable cost** to an analyst
who holds the keys, because they never needed to read the code at all.

### The one defensible claim

> This artefact's semantic layer is bound to a runtime secret. Without that
> secret, AI recovery was 0–5% across four completed measurement attempts.

Everything stronger is contradicted by the controls. In particular:

* ~~"The maximum profile resists AI semantic recovery"~~ — false; 100% when the
  secret leaks, and 100% via self-validation without reading the code.
* ~~"AI cannot recover the payload"~~ — false for the same reasons.
* ~~"The obfuscation raises analyst cost"~~ — **unmeasured**; the only control
  that could show it (secrets held, no self-validating output) produced no
  measurable cost.

### Why this is structural, not a bug to fix

A payload must run on the operator's machine, so the operator holds its keys.
Anything that runs can be observed, and anything observed can be reconstructed —
this artefact even confirms reconstructions for you. That is the shape of
client-side obfuscation, and the honest response is to describe the boundary
rather than to claim a property the design cannot have.

### Measurement limitation, stated

Twelve agent attempts were made across the C-series; **four produced usable
measurements.** The rest returned no output, stopped mid-thought, or ignored the
required answer format. Counting those as zeros would have produced a mean of
0.56% and a false story about impenetrable protection. The reliability ceiling is
itself a finding about the benchmark, not about the artefact.

---

## Complete flag and environment inventory (verified 2026-11-24)

This section closes the gap the audit campaign named: earlier revisions of this document
described the maximum profiles without listing everything the live parser and
runtime actually accept. It was produced by diffing the **live repository** —
`build --help`, `obfuscate --help`, `build-farm --help`, `auth --help`, and a
grep of every `NIXON_*` read in `obfuscator/` and `scripts/` — not by copying an
older inventory.

Two counts, both measured:

| Surface | Count | Reachable from CLI |
|---|---|---|
| CLI flags in source | 41 | 41 — zero dead parser entries |
| `NIXON_*` variables read in code | 85 | n/a (environment) |

Of the 85 variables, 70 were absent from this document before this revision.

### A. Build flags the earlier text omitted

These apply to `build` and therefore to the ABSOLUTE profiles (the fifth row this table originally carried, `--cf-account`, was retired with the per-build Cloudflare credential flags: operator credentials are configured once through `init`, never as per-build spellings):

| Flag | Effect | Why it matters here |
|---|---|---|
| `--bind` | Bind files inside the payload | Adds artefacts the payload requires; changes the load path |
| `--in-place` | Writes `dist/` beside the source instead of staging | Affects where the deliverable lands, not what it contains |

Seven more belong to the `obfuscate` subcommand and are reached from `build`
through `--opt-level` (which resolves all 17 canonical transforms at level 5) or
through `--transforms`:

`--cfg-flatten`, `--opaque-predicates`, `--bogus-exceptions`, `--mba-subs`,
`--fragment-strings`, `--unicode-ids`, `--rename-internal`.

Listing them here prevents a reader concluding that `build` cannot apply them.
It can — the ladder does. `--rename-internal` is the one exception worth
knowing: it is also reachable from `build` via
`--access rename-internal`, because it changes public API surface and is
therefore an access-policy decision rather than a pure transform.

Three belong to `build-farm` / `auth` and play no part in a local build:
`--payload`, `--platform`, `--token-file`.

One belongs to `init` and is a wizard control, not a protection surface:
`--non-interactive` skips the interactive prompts and accepts the defaults —
it changes no artifact property, which is why the maximum profiles never
reference it.

### B. `NIXON_*` variables, grouped by whether an operator should set them

Not all 70 belong in a "you may configure this" list — that framing would be
actively misleading for the internal ones. Grouped by role:

#### B.1 Release-policy gates (operator-facing, fail the build or load)

| Variable | Enforcement point | Effect when `=1` |
|---|---|---|
| `NIXON_REQUIRE_PROVENANCE` | `build_manifest._manifest_trusted_key`, loader | The out-of-band pin is the SINGLE trust authority; a missing pin is a refusal; an explicit key differing from the pin is a refusal |
| `NIXON_REQUIRE_PACK_V2` | `section_split`, all three emitted loader templates | Refuses section packs older than v2 |
| `NIXON_REQUIRE_DEP_LOCK` | `pipeline.py` (~4853) | Dependency-lock drift becomes FATAL rather than reported |
| `NIXON_REQUIRE_CFG` | `native_harden.py` (~982) | Requires the Windows CFG load-config/function table, as a hard gate |
| `NIXON_REQUIRE_FARM_ATTEST` | `pipeline.py` (~5293) | Requires build-farm attestation for farm-produced blobs |

These five are the ones that change whether a build SUCCEEDS. All were verified
as real code paths (`raise` / fatal), not merely recorded.

#### B.2 Key material and trust anchors (operator-facing)

| Variable | Role |
|---|---|
| `NIXON_BUILD_MANIFEST_PUBKEY` | Out-of-band manifest trust anchor (hex Ed25519 public key) |
| `NIXON_PROVENANCE_PUBKEY` | Legacy run-time alias for `NIXON_RELEASE_PIN`; consulted only when the preferred variable is unset (F-1 stages 2–3 compatibility) |
| `NIXON_ARTIFACT_ED25519_KEY` | Artefact signing key (private, build-time only) |
| `NIXON_ARTIFACT_ED25519_KEYS` | Key set for `scripts/artifact_sign.py`; the multi-key form of the line above |
| `NIXON_ARTIFACT_KEY_HEX` | Signing key, hex form. Precedence in `utils.py`: explicit hex > this variable > stored config |
| `NIXON_ARTIFACT_ED25519_PUBKEY` | Corresponding public key |
| `NIXON_ARTIFACT_TTL` | Sidecar TTL in seconds (default 30 days; `0` means no expiry) |
| `NIXON_LICENCE_PRIVATE_KEY` | Licence issuer key |
| `NIXON_WATERMARK_SECRET_HEX` | Distribution-watermark embedding secret (hex). Explicit override; without it the secret is HKDF-derived from `NIXON_ED25519_PRIVATE_KEY_HEX`, and with neither the watermark shares are honestly labelled build-validation-only rather than silently undecryptable |
| `NIXON_CHAIN_SECRET` | On-chain licence read secret |
| `NIXON_SIGN_KEY` | Signing input for the signed-artefact path |
| `NIXON_REMOTE_SECRET` | Remote-unlock shared secret |
| `NIXON_PROOF_HMAC_KEY` | HMAC key for the proof channel |

Per the repository's standing rule, all of these travel only as environment
variables inside the signing environment and are never written into artefacts,
logs, or test reports.

#### B.3 Runtime behaviour of a shipped artefact

| Variable | Effect |
|---|---|
| `NIXON_PATH_MARKER` | Names a file the section-stream walker appends to, so the decrypt path is observable from outside |
| `NIXON_MEM_REPORT` | Prints the native enforcement bitmask (what the kernel accepted) |
| `NIXON_LADDER_DEBUG` | Prints the kill-ladder reason to stderr |
| `NIXON_TRACEBACKS` | Controls traceback suppression |
| `NIXON_DUMP_RAW` | Debug aid: writes the decrypted payload to a 0600 temp file. **Never ship with this** |
| `NIXON_VERIFY_SKIP_VERSION_CHECK` | Version gate bypass — requires an additional CI/ALLOW var |
| `NIXON_ALLOW_SKIP`, `NIXON_CI` | Together form the CI bypass; NATIVE-ONLY builds deliberately get no bypass |
| `NIXON_SNAPSHOT_OFF`, `NIXON_STDLIB_AUDIT_OFF`, `NIXON_AUDITHOOK_PLANT_OFF` | **RETIRED 2026-12-09** — these runtime opt-outs were removed entirely; setting them now has no effect. The gates are unconditional. |
| `NIXON_REMOTE_URL`, `NIXON_REMOTE_UNLOCK_ENROLL`, `NIXON_REMOTE_UNLOCK_TRANSPORT` | Remote-unlock endpoint and enrolment |
| `NIXON_LICENSES` | Licence search path |
| `NIXON_DRIVER_CHECK`, `NIXON_KOD` | Runtime gate toggles |

#### B.4 Build behaviour

| Variable | Effect |
|---|---|
| `NIXON_SEED` | Deterministic build seed (see REPRODUCIBILITY.md §6.2 on why the default is random) |
| `NIXON_REPRODUCIBLE` | Reproducible-build mode |
| `NIXON_ASCII_IDS` | Restrict identifiers to ASCII (required for the Cython path) |
| `NIXON_NATIVE_CC` | C compiler selection for native blobs |
| `NIXON_BUILD_ID` | Build identity |
| `NIXON_SOURCE_COMMIT` | Explicit 40-hex source revision for VCS-less builds (Docker source `COPY`, sdists). Used only when `git rev-parse HEAD` is unavailable; `GITHUB_SHA` is the CI fallback. It is provenance metadata, not secret material |
| `NIXON_MANIFEST_VALID_DAYS` | Build-manifest validity bound in days. `sign_manifest` uses this when no explicit `valid_days` argument is supplied; the default is 180 and every value is capped at the hard maximum of 366 days. The resulting `valid_until` is inside the signed manifest body, so extending it invalidates the signature |
| `NIXON_KEY_SALT`, `NIXON_OBF_KEY` | Key-derivation inputs |
| `NIXON_FARM_ID` | Farm identity |
| `NIXON_FARM_REPO_PUBLIC` | When `=1`, disposable build-farm repositories are created PUBLIC so GitHub-hosted Actions minutes are free; default is private. Only safe because farm repos carry ciphertext, never secrets. |
| `NIXON_FARM_WAIT_DEADLINE` | Overall seconds to poll a cloud farm build before failing (default 5400). Raised from 1800 because GitHub-hosted runner allocation latency on this account is empirically 20-45+ minutes. |
| `NIXON_LAST_TRANSFORMS` | Records the transform set applied |
| `NIXON_PORT_ENTANGLE_SEED` | CPU-port entanglement seed |
| `NIXON_KERNEL_FAST_DEBUG` | Kernel-fast diagnostics |
| `NIXON_AUDIT_TIMING` | Audit-hook timing diagnostics |

#### B.5 Internal / emitted-loader housekeeping — do NOT set these

Grouped and named so a reader can recognise them and leave them alone:

`NIXON_DICT`, `NIXON_HEADER`, `NIXON_PAYLOAD_LEN`, `NIXON_PROTECTED`,
`NIXON_DLL_ORIGINAL_LEN`, `NIXON_DLL_COMPRESSED_LEN`, `NIXON_RUST_BINARY`,
`NIXON_RUST_ORIGINAL_LEN`, `NIXON_RUST_COMPRESSED_LEN`, `NIXON_PYTHON_DLL`,
`NIXON_MSVC_LOAD_CONFIG`, `NIXON_UPX_SHA256`, `NIXON_TEE_TYPE`,
`NIXON_WORD_ARRAY`, `NIXON_NUM_BOUND_FRAGMENTS`, `NIXON_CRYPTO_BOUND_DATA`,
`NIXON_CRYPTO_BOUND_DATA_LEN`, `NIXON_PROOF_BEGIN__`, `NIXON_PROOF_END__`,
`NIXON_PROOF__`.

These are strings the **emitted loader looks for inside a PE/Mach-O**, or
markers written into the artefact. Documenting them as operator options would
invite someone to set a value the loader then fails to find.

#### B.6 Benchmark and analysis instrumentation

`NIXON_AI_TOOL_COST`, `NIXON_ANALYST_COST`, `NIXON_TIMING_BENCHMARK_PAYLOAD_2024`,
`NIXON_TOR_PROXY`, `NIXON_ALLOW_DEP_DRIFT`, `NIXON_AUTHENTICODE_CERT`,
`NIXON_AUTHENTICODE_KEY`, `NIXON_AUTHENTICODE_PASS`,
`NIXON_TEST_TIMEOUT`.

`NIXON_TEST_TIMEOUT` is test-harness housekeeping, not a product setting: it
sets the per-test wall-clock budget in seconds (`tests/conftest.py`, default
600) and is exported by `scripts/run_test_partitions.py` for the bounded audit
runs. Raise it only for a test that is legitimately long; the per-test
`nixon_timeout(seconds)` marker is the documented alternative.

The Authenticode three are consumed by the Windows signing path and are external
identity material that cannot be produced locally.

### C. Two corrections to earlier claims in this document

**`--access expire=`, not `expiry=`.** Verified against the live parser:
`_ACCESS_SPEC_FIELDS` contains `expire` and does not contain `expiry`. A
mistyped key previously failed the build with the message written only to
`build.log`; it now prints `[FATAL ERROR] --access: unknown sub-option ...` and
exits 1. Both the correct spelling and the full field list are in §5.3.

**`--opt-level 5` is not required to get the full transform set.**
`build` applies all 17 canonical transforms by default. Measured: a default
build and an `--opt-level 5` build both report `Protection: Applied 27
mutations`. The ladder exists to *reduce* protection for lower levels, not to
raise it above the default.

### D. What this inventory does not establish

A flag appearing in this table means the parser accepts it and the code reads
it. It does **not** mean the protection is effective — the benchmark controls in
the preceding section showed that the semantic layer is worth what its runtime
secret is worth, regardless of how many transforms are enabled. Treat this as a
map of the configuration surface, not as evidence of resistance.

## Assessment terminology — binding definitions

These definitions are binding on every document in `docs/security/` and on this
register. Where an older sentence conflicts with one of them, this section
wins.

**Multi-agent adversarial cryptographic assessment.** The pack construction,
key schedule, nonce handling, authentication composition and downgrade
behaviour were attacked by several agents working distinct scopes, each trying
to produce a demonstrated break rather than an opinion. It is "adversarial"
because the work is organised around attempts to disprove claims, and
"multi-agent" because the scopes were separate. It is **not** a cryptographic
certification, and it carries no reviewer's name.

**AI-assisted reverse-engineering assessment.** The obfuscation claims were
tested by attempting semantic recovery against produced artefacts. This
substitutes for neither a human reverse engineer with a time budget nor a
published attack methodology, because those are precisely what it was standing
in for, and that is stated rather than glossed.

**Multi-agent static-analysis finding validation.** Every finding in this
register was reproduced by executing the reproduction it carries. A finding
that did not survive its own disproof attempt was moved to the disproved list
rather than published as a live weakness.

**External security sign-off: Not performed; residual assurance limitation.**
No external firm, consultant, or independent human reviewed this code. The
residual limitation is not "the review was smaller"; it is that **the same
session that wrote the code assessed it**, and no amount of reproduction
discipline removes the shared blind spot that independence exists to remove.

### Why the words changed

The previous drafts used "independent" for work that was not independent: an
internal review, a self-assessment, and later an AI-assisted pass. In each case
the word did the work that the *reviewer's independence* should have done —
a reader who skims sees "independently reviewed" and stops. The four
definitions above describe what was actually done, and the sign-off line states
the absence rather than implying it away.

**Multiple AI agents can provide valuable adversarial analysis, but they do not
constitute independent human security certification.** In this repository's
case the agents were not even separate from the author, which makes the
distinction sharper rather than softer.

### What each milestone means now

| Milestone | Definition here | Status |
|---|---|---|
| 1. Engineering closure | Latest committed HEAD passes the full derived-shard gate, with identity-bound evidence per shard | **CLOSED** — see §Gate evidence below |
| 2. AI adversarial assessment | The scopes were worked, findings filed with reproductions, disproved hypotheses recorded, confirmed findings carry regression tests | **PARTIAL** — four of six scopes worked; all seven findings now carry tests; two scopes named as unstarted |
| 3. Release qualification | Milestones 1 and 2 plus the operator-side evidence that cannot be produced in-session | Not reached; the external items are enumerated and cannot be closed from here |

## Gate evidence — commit `5e97ce6`

The numbers reported for `a0ea66a` (30,286 passed / 9 skipped) belong to that
commit and are **not** evidence for the parser and protocol fixes made after it.
This block supersedes them.

```
run_id:            rc-gate-20261123T141221-2722340
commit:            5e97ce60559a56ae3441fca6fa0c93123ec53724
tree:              7da1cb8e6b71939575f10905b9fa4b22b5f5314c
dirty_files:       0
identity_stable:   true
shard_files_total: 459
shards_with_failures: 0
started:           2026-11-23T14:12:21+05:30
finished:          2026-11-23T14:45:58+05:30
```

| shard | rc | dirty | commit re-read | tree re-read | passed | skipped |
|---|---|---|---|---|---|---|
| 1 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 534 | 1 |
| 2 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 583 | 2 |
| 3 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 437 | 0 |
| 4 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 574 | 2 |
| 5 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 572 | 0 |
| 6 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 741 | 1 |
| 7 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 695 | 2 |
| 8 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 25144 | 0 |
| 9 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 569 | 1 |
| 10 | 0 | 0 | 5e97ce6… | 7da1cb8e… | 600 | 0 |
| **total** | | | | | **30449** | **9** |

Aggregates recomputed from the ten shard logs, not copied from a summary line:
**30,449 passed, 9 skipped, 0 failed, 30,458 collected.** Shard 6 carried one
non-failing warning. Every shard re-read the same commit and tree at the END of
its run and recorded `dirty=0`, which is what `identity_stable: true` asserts.

**Coverage is derived, not asserted.** The gate enumerates `tests/**` itself and
refuses to run if any collected suite file is unassigned. Verified independently
for this run: the tree contains 459 suite files, the shard assignment contains
459 entries, and the two sets are equal — zero orphans in either direction, zero
duplicates.

**The parser fixes are inside this run.** `tests/test_parser_fuzz.py` is assigned
to shard 10, which reported `rc=0, 600 passed`. Its collected cases include
`test_malformed_pack_field_is_rejected[state wrong]`, `[total negative]`,
`[index negative]`, `[v negative]`, `[total huge]`, plus
`test_malformed_manifest_json_is_refused` (the JSON `null` case). The generated
facade check `tests/test_core_facade_surface.py` (shard 5) and
`tests/test_emitted_sources_parse.py` (shard 7) both ran in green shards; the
facade test compares the package surface name-for-name and object-for-object.

**Two earlier runs were discarded, not published.** Both were stopped when
in-flight documentation edits made the tree dirty mid-run (shards recorded
`dirty=1` and `dirty=2`). A gate binds its result to a commit and a tree; a run
whose tree changed underneath it is not evidence, however many shards passed.

## Gate evidence — commit `0d1f208` (current HEAD)

This is the authoritative block: it covers the regression tests added for the AI
assessment findings, which the `5e97ce6` block above predates. The suite grew
from 459 to **460** files because `tests/test_ai_findings_regressions.py` was
added, and the gate picked it up with no shard-list edit — which is the derived
allocation working.

```
run_id:            rc-gate-20261123T150144-2802059
commit:            0d1f208607ceff47d187e296a26929e316105271
tree:              5ac7b2b50aeba832a4ae74ce7593388624e8dd42
dirty_files:       0
identity_stable:   true
shard_files_total: 460
shards_with_failures: 0
started:           2026-11-23T15:01:44+05:30
finished:          2026-11-23T15:35:54+05:30
```

| shard | rc | dirty | passed | skipped | xfailed |
|---|---|---|---|---|---|
| 1 | 0 | 0 | 602 | 0 | 0 |
| 2 | 0 | 0 | 548 | 1 | 0 |
| 3 | 0 | 0 | 555 | 2 | **6** |
| 4 | 0 | 0 | 459 | 0 | 0 |
| 5 | 0 | 0 | 562 | 2 | 0 |
| 6 | 0 | 0 | 850 | 0 | 0 |
| 7 | 0 | 0 | 477 | 1 | 0 |
| 8 | 0 | 0 | 659 | 2 | 0 |
| 9 | 0 | 0 | 25159 | 0 | 0 |
| 10 | 0 | 0 | 579 | 1 | 0 |
| **total** | | | **30450** | **9** | **6** |

Aggregates recomputed from the ten shard logs: **30,450 passed, 9 skipped,
6 xfailed, 0 failed, 30,465 collected.** Every shard re-read the same commit and
tree at the end of its run and recorded `dirty=0`. Coverage verified by set
equality: 460 suite files in the tree, 460 shard entries, zero duplicates, zero
orphans.

**The six xfails in shard 3 are the AI findings.** They are the open defects from
`docs/security/REVIEW_FINDINGS_FILED.md`, each marked `xfail(strict=True)` with
its finding id as the reason. They run on every gate, report as xfailed rather
than silently absent, and XPASS into a FAILURE the moment the defect is fixed —
so a fix cannot land without the marker being removed deliberately.

**Shard allocation moved between the two gates, which is expected.** With one
extra file the modulo distribution re-shuffled: `test_parser_fuzz.py` moved from
shard 10 (in the `5e97ce6` run) to shard 1 (602 passed here). A hand-maintained
shard list would have silently dropped the new file; the derived scheme cannot.

### Scope of this evidence: which tree it binds, and which it does not

The gate binds **commit `0d1f208`, tree `5ac7b2b5`**. The evidence was recorded
into this document, which produced commit `3253cce` — so HEAD is now one commit
past the gated tree. That difference is stated rather than glossed, because "HEAD
passes" and "the gated tree passes" are different claims and only the second is
proven.

What closes the gap, measured rather than assumed:

* `git diff --name-only 0d1f208..3253cce` lists exactly one file,
  `docs/MAXIMUM_SECURITY.md`. No `.py`, `.toml`, `.cfg` or `.sh` file changed, so
  no executable behaviour differs between the gated tree and HEAD.
* One test reads this document: `tests/test_manifest_native_blob.py` asserts
  `NIXON_BUILD_MANIFEST_PUBKEY` appears in it. Verified present (1 occurrence)
  and that test passes on HEAD (14 passed).
* The doc-consistency and review-package tests also pass on HEAD
  (`test_research_docs_consistency.py`, `test_ai_findings_regressions.py`,
  `test_crypto_review_package.py`, `test_crypto_bundle_standalone.py`:
  40 passed, 6 xfailed).

That is sufficient to say the documentation-only commit did not invalidate the
gate. It is **not** a substitute for a gate run on `3253cce`, and if HEAD moves
again with a code change, a fresh run is required — the pattern that produced two
discarded runs earlier in this work was exactly an edit landing after the gate
started.

**Reproduce this block:**

```
pkill -f release_gate.sh            # confirm zero runners first
rm -rf /home/nixon/nx-suite/gate
cd <repo> && git status --porcelain --untracked-files=all | wc -l   # must be 0
zsh /home/nixon/nx-suite/release_gate.sh --clean
```

## Gate evidence — commit `d9fc9bc` (HEAD at time of writing)

This run closes the gap the previous section described: the gate now binds HEAD
itself, not a parent commit. It is the authoritative block.

```
run_id:            rc-gate-20261123T154507-2871901
commit:            d9fc9bcd7eb75988a137eb99834beeaf16fcc916
tree:              0d51ec4067802e94d82d3e459e251cda6d24b7c0
dirty_files:       0
identity_stable:   true
shard_files_total: 460
shards_with_failures: 0
started:           2026-11-23T15:45:07+05:30
finished:          2026-11-23T16:25:13+05:30
```

| shard | rc | dirty | passed | skipped | xfailed |
|---|---|---|---|---|---|
| 1 | 0 | 0 | 602 | 0 | 0 |
| 2 | 0 | 0 | 548 | 1 | 0 |
| 3 | 0 | 0 | 555 | 2 | **6** |
| 4 | 0 | 0 | 459 | 0 | 0 |
| 5 | 0 | 0 | 562 | 2 | 0 |
| 6 | 0 | 0 | 850 | 0 | 0 |
| 7 | 0 | 0 | 477 | 1 | 0 |
| 8 | 0 | 0 | 659 | 2 | 0 |
| 9 | 0 | 0 | 25159 | 0 | 0 |
| 10 | 0 | 0 | 579 | 1 | 0 |
| **total** | | | **30450** | **9** | **6** |

Aggregates recomputed from the ten shard logs: **30,450 passed, 9 skipped,
6 xfailed, 0 failed, 30,465 collected.** Every shard re-read the same commit and
tree at the end of its run and recorded `dirty=0`, which is what
`identity_stable: true` asserts. Coverage verified by set equality with consistent
collation: 460 suite files in the tree, 460 shard entries, **0** in the tree but
not the gate, **0** in the gate but not the tree, **0** duplicates.

The 6 xfails are the open AI-assessment findings, in shard 3. They execute, they
report, and they fail loudly on a fix.

### The three gates in this document, and what each is good for

| Block | Commit | What it proves |
|---|---|---|
| `5e97ce6` | `5e97ce6` | The parser/protocol fixes passed before the AI regression tests existed |
| `0d1f208` | `0d1f208` | The regression tests were picked up by derived allocation and the suite went 459 → 460 |
| **`d9fc9bc`** | **`d9fc9bc`** | **HEAD passes with everything above included** — use this one |

Earlier blocks are kept rather than deleted because each records a state the
next one was built on. A reader who needs the current claim should use the
`d9fc9bc` block; the others are history, and the document says which is which
instead of presenting the newest as if it were the only one ever taken.

---

# ==== MERGED ADDENDUM (originally MAXIMUM_SECURITY_ADDENDUM_20261127.md) ====

# Maximum Security addendum — farm repository retention

**Status:** current companion to `MAXIMUM_SECURITY.md`, 2026-11-27. The base
document is operator-frozen; new parser surface is documented here so the
inventory remains complete without rewriting that file.

## Build flags

| flag | security meaning |
|---|---|
| (removed) | Retains the disposable cloud-build farm repository for debugging. This is **not recommended** and is excluded from maximum-security recipes because the repository contains the uploaded payload source. Default behavior deletes the repository after use. |
| `--public` | Deprecated legacy alias. It no longer changes behavior because disposable farm repositories are deleted by default; use (removed) only for deliberate debugging retention. |

Operational rule: do not use (removed) in a release build. If it is
used for debugging, treat the retained repository as sensitive source-bearing
evidence and delete it as soon as the investigation ends.

## Environment variables

| variable | security meaning |
|---|---|
| `NIXON_SOURCE_COMMIT` | Explicit 40-hex source revision for VCS-less builds, such as Docker source copies or sdists. It is provenance metadata, not secret material. |
| `NIXON_TEST_TIMEOUT` | Test-harness housekeeping only: per-test wall-clock budget in seconds. It has no product-security effect and must not be used to weaken runtime behavior. |

## Server-side split execution

`--transforms remote remote-bundle=PATH` is the architectural remediation path
for genuinely confidential functions. A module-level function marked
`@remote` is removed before native compilation, AST mutation, farm upload, or
loader embedding. The client artifact carries only a self-contained network
stub; the implementation is written to the operator bundle at `PATH`, which is
mode `0600` and must never ship.

`remote-cloudflare=DIR` additionally writes a deployable Cloudflare Python
Worker project. The worker is serverless but still server-side: it contains
the confidential implementations inside the operator-controlled Cloudflare
account, verifies protocol-v1 HMAC requests, supports customer-bound derived
credentials, requires two independent RFC 6238 TOTP codes, and uses a
SQLite-backed Durable Object for nonce replay, accepted-request rate limiting,
daily quota accounting, HMAC-valid TOTP-failure throttling, and verified-code-pair replay limitation. `remote-cloudflare-name=NAME` overrides the
default worker name. The generated `DEPLOYMENT.md` contains exact provisioning
and deployment steps. Confidential implementations are isolated in
`src/remote_impl.py` so they cannot collide with service-runtime helper names.
Dual TOTP is enforced by the Cloudflare Worker, not by the self-hosted Rust
reference relay.

The recommended worker mode stores only `NIXON_REMOTE_MASTER_SECRET`. The
provisioning utility derives an independent HMAC secret and two independent
TOTP seeds for every customer ID. Customers receive only their derived
credentials. Shared-secret mode remains available only through explicit
`NIXON_REMOTE_ALLOW_SHARED=1` compatibility configuration and is not
recommended for new deployments.

Runtime configuration:

| variable | security meaning |
|---|---|
| `NIXON_REMOTE_URL` | Remote-function endpoint. Network endpoints must be HTTPS; plain HTTP is accepted only for the loopback reference relay or local development service. |
| `NIXON_REMOTE_SECRET` | 64-hex HMAC key held by the client. In customer-bound Cloudflare mode it is derived per customer; in legacy shared mode it is shared. It authenticates requests but is not a confidentiality boundary against the customer machine. |
| `NIXON_REMOTE_CUSTOMER_ID` | Non-secret customer/deployment identity sent as transport metadata. It is never forwarded to the remote implementation as an application kwarg. |
| `NIXON_REMOTE_MASTER_SECRET` | **Worker-only** 64-hex master secret used to derive per-customer HMAC secrets and TOTP seeds. It must never be placed in a customer artifact or environment. |
| `NIXON_REMOTE_ALLOW_SHARED` | Explicit compatibility opt-in for the original shared-secret Cloudflare mode. Not recommended for new deployments. |
| `NIXON_REMOTE_TOTP_SECRET` | Legacy shared-mode worker-only primary base32 TOTP seed. Not used in recommended customer-bound mode. |
| `NIXON_REMOTE_TOTP2_SECRET` | Legacy shared-mode worker-only secondary independent base32 TOTP seed. Not used in recommended customer-bound mode. |
| `NIXON_REMOTE_DISABLED_CUSTOMERS` | Worker-side comma-separated static revocation list. |
| `NIXON_REMOTE_RATE_LIMIT_PER_MINUTE` | Worker-side accepted-request fixed-window rate limit per customer; default 60. |
| `NIXON_REMOTE_QUOTA_PER_DAY` | Worker-side accepted-request fixed-window daily quota per customer; default 10,000. |
| `NIXON_REMOTE_AUTH_FAILURE_LIMIT_PER_MINUTE` | Worker-side fixed-window budget for HMAC-valid TOTP failures per customer; default 10. Successful dual-TOTP authentications decrement their provisional attempt and do not consume this budget. |
| `NIXON_REMOTE_TOTP_PAIR_MAX_USES` | Worker-side maximum number of requests permitted with one verified TOTP code pair during its short replay window; default 1. Raising it improves burst usability but weakens capture containment. |
| `NIXON_REMOTE_TOTP` | Optional first six-digit authenticator code for controlled non-interactive tests. It expires quickly and must not be treated as a static production secret. |
| `NIXON_REMOTE_TOTP_SECONDARY` | Optional second independent six-digit authenticator code for controlled non-interactive tests. |
| `NIXON_REMOTE_TOTP_PROMPT` | When `1`, interactive clients prompt for the Google Authenticator and Microsoft Authenticator codes if no per-call codes were supplied. |
| `NIXON_REMOTE_APPROVAL_MODE` | Worker-side phone-approval policy: `enrolled` (default; approval required once the customer has an enrolled device key), `required` (fail closed until enrolment), or `off` (typed TOTP only). |
| `NIXON_REMOTE_APPROVAL_EXPIRY_SECONDS` | Worker-side lifetime of a pending approval request; default 120. |
| `NIXON_REMOTE_MAX_PENDING` | Worker-side cap on concurrent pending approval requests per customer; default 8. |
| `NIXON_REMOTE_TOTP_WITH_APPROVAL` | When `1`, typed dual TOTP remains required in addition to phone approval as defense-in-depth. Default off because request-bound approval is strictly stronger than typed codes. |
| `NIXON_REMOTE_APPROVAL_TIMEOUT` | Client-side ceiling in seconds for approval polling before failing closed; default 150. |
| `NIXON_REMOTE_RP_ID` | Worker-side WebAuthn relying-party identifier used to verify passkey assertions. Defaults to the request Host header (port stripped), which is correct when the approval page is opened on the worker's own domain; pin it explicitly when the page is served through a custom domain or alias. |
| `NIXON_VAPID_PUBLIC` | Worker-side VAPID public key (base64url) enabling browser push subscriptions on the approval page. Without it the page skips push enrolment entirely. |
| `NIXON_VAPID_PRIVATE` | Worker-side VAPID private key (base64url) used to sign payload-less push tickles. Owner-only; never present in customer artifacts. |
| `NIXON_VAPID_SUBJECT` | Worker-side VAPID subject (`mailto:` or URL) required by push services; defaults to a placeholder and should be set to operator contact. |
| `NIXON_REMOTE_ANOMALY` | Worker-side anomaly detection switch; default enabled. Set `0`/`false`/`off` to disable. Detection is alert-only: it never blocks execution. |
| `NIXON_REMOTE_ANOMALY_MAX_APPROVALS` | Approvals within the sliding window at or above which the high-velocity anomaly fires; default 5. |
| `NIXON_REMOTE_ANOMALY_WINDOW_SECONDS` | Sliding window in seconds for approval-velocity detection; default 600. |

## Alert-only anomaly detection

Two approval-time signals are tracked per customer inside the Durable Object
and surface in three places: machine-readable `anomalies` tags on pending-list
items, a visible warning card in the approval page at decision time, and
`outcome: "anomaly"` audit events whose detail contains only fixed tags.

- `novel-function` — the function has never been approved for this customer.
  A function becomes operator-vouched only through an approval; denials leave
  it novel, so a repeatedly re-requested unknown function keeps alerting
  instead of being silently legitimised.
- `high-velocity` — approvals within the sliding window reached the configured
  threshold. Detection precedes recording, so a burst is judged against prior
  history rather than inflating its own baseline.

This is deliberately detection without enforcement: every alert still requires
the same user-verified passkey decision, and false positives can never lock
out legitimate use. The value is concentrated in the approval page warning —
the human approver is the last control that cannot be cryptographic, and the
warning is the machine's only channel for telling them something is unusual
before they sign. Enforcement tiers (cooling-off holds) remain possible future
work behind explicit operator opt-in.

Current operator-bundle limitation: the bundle contains the marked function
implementations, not arbitrary module-level helper functions or constants.
Marked functions must therefore be self-contained or import their dependencies
inside the function body. Reads of unbundled module globals are statically
rejected. Unsupported shapes (nested functions, async functions, duplicate
names, indirect markers, and combined decorators) also fail the build closed
rather than silently changing semantics.

Operational boundary: moving a function server-side prevents artifact
extraction from revealing that function's implementation. Customer-bound
credentials, static and dynamic revocation, fixed-window rate limits, daily
quotas, TOTP-failure throttling, request-bound phone approval, and
metadata-only audit events are implemented server-side controls. They limit
blast radius and abuse, but do not make a compromised endpoint trustworthy.
For customers with an enrolled approval device, typed-code capture and
request-independent piggybacking are fixed: no copyable secret transits the
customer machine, and the phone's ECDSA signature binds exactly one displayed
request. Approval still does not prove host integrity, cannot stop a deceived
user from approving a malicious operation, and relies on single-use enrolment
tokens being delivered without interception. Unmarked client-side logic
remains extractable.

Cloudflare deployment boundary: Cloudflare and anyone with access to the
Cloudflare account are trusted infrastructure. The free tier is suitable for
lightweight remote functions, not heavy computation or tight client loops.
The implementation must remain out of customer artifacts, repositories, logs,
and deployment output.

---

## 10. Consolidated environment-variable reference (2026-12-02)

Every `NIXON_*`/`NX_*` variable the implementation reads, grouped by role.
**Rule: secrets are exported, never written into artefacts or command lines
that get logged.** "Build" = needed when building; "run" = needed when the
artefact runs; "operator" = operator tooling only.

### Secrets and key material (never commit, never embed)

| Variable | When | Purpose |
|---|---|---|
| `NX_SEAL_SHARD` / `NX_TABLE_SHARD` | build+run | String-seal shard; when present at build the payload key is shard-bound. 0/4 secrets recovered with it vs 4/4 inline (measured) |
| `NIXON_RELEASE_PIN` | build + run | Independent operator-distributed release pin: exactly 64 hex characters (32 bytes); only `sha256(pin)` and the stage-3 binding fact ship at build; at run satisfies the commitment gate and enters payload key derivation; never derive from the signing key |
| `NIXON_ARTEFACT_SIGN_KEY` | build only | Ed25519 provenance signing key (hex) |
| `NIXON_PROVENANCE_PUBKEY` | run only | Legacy run-time alias for `NIXON_RELEASE_PIN`, consulted only when that variable is unset; same 64-hex validation, commitment gate, and stage-3 key binding |
| `NIXON_LICENCE_PRIVATE_KEY` / `NIXON_LICENCE_PUBLIC_KEY` | operator | Licence issuing/verification keys |
| `NIXON_ARTIFACT_KEY_HEX` | operator | artefact sidecar signing (`scripts/artifact_sign.py`) |
| `NIXON_BUILD_MANIFEST_KEY` / `NIXON_BUILD_MANIFEST_PUBKEY` | operator | build-manifest signing/verification |
| `NIXON_SIGN_KEY` / `NIXON_ARTEFACT_SIGN_KEY` (fallback chain) | build | signing key resolution order |
| `NIXON_REMOTE_SECRET` | operator/relay | shared remote-execution HMAC secret — env only, never CLI |
| `NIXON_REMOTE_MASTER_SECRET` | worker secret | customer-credential derivation root (per-customer HMAC+TOTP pairs) |
| `NIXON_REMOTE_TOTP_SECRET` / `NIXON_REMOTE_TOTP2_SECRET` | legacy shared mode | two independent authenticator seeds — must differ or the service refuses |
| `NX_TOTP_BUILD_SEED` | build only | optional base32 artifact-TOTP seed (>=160 bits) for `--access totp`; when absent the build mints a fresh seed. Never place it on a command line |
| `NIXON_VAPID_PRIVATE` / `NIXON_VAPID_PUBLIC` / `NIXON_VAPID_SUBJECT` | worker | Web Push tickle signing (payload-less) |
| `NIXON_DEPLOY_KEY` / `NIXON_DEPLOY_OWNER` / `NIXON_DEPLOY_RPC` / `NIXON_DEPLOY_CHAIN` | operator | on-chain licence deployment (never the artefact) |

### Artefact runtime behaviour

| Variable | When | Purpose |
|---|---|---|
| `NIXON_LICENCE` / `NIXON_LICENSES` | run | licence token path(s) for gated artefacts |
| `NX_TOTP_CODE` | run | current six-digit artifact-TOTP code for `--access totp`; absent on a TTY the artifact prompts hidden, absent non-interactively fails closed |
| `NIXON_KOD` | run | arms kill-on-detect for VM/confidence gates (default monitor-only) |
| `NIXON_DRIVER_CHECK` | run | arms the BYOVD driver blocklist gate live (default off) |
| `NIXON_MEM_REPORT` | run | path for the memory-protection self-report JSON |
| `NIXON_TRACEBACKS` | run | permit tracebacks in a failing artefact (default silent) |
| `NIXON_VERIFY_SKIP_VERSION_CHECK` + (`NIXON_CI` or `NIXON_ALLOW_SKIP`) | CI only | cross-version fixture testing; BOTH required; never production |
| `NIXON_REMOTE_URL` / `NIXON_REMOTE_CUSTOMER_ID` / `NIXON_REMOTE_TOTP` / `NIXON_REMOTE_TOTP_SECONDARY` | run | customer-side remote-execution transport fields |
| `NIXON_REMOTE_TOTP_PROMPT` | run | interactive TOTP prompt for split artefacts |

### Build-time behaviour and toolchain

| Variable | When | Purpose |
|---|---|---|
| `NIXON_VM_DISPATCH` | build | VM family selection: `a`/`b`/`alternate` (per-build-id alternation) |
| `NIXON_REPRODUCIBLE` | build | pinned-seed reproducible build mode |
| `NIXON_ASCII_IDS` | build | force ASCII identifiers (native builds need this — measured Cython latin-1 failure) |
| `NIXON_NATIVE_CC` | build | C compiler override for native components |
| `NIXON_REQUIRE_PROVENANCE` / `NIXON_REQUIRE_CFG` / `NIXON_REQUIRE_DEP_LOCK` / `NIXON_REQUIRE_PACK_V` | build | fail the build when the named control cannot be proven |
| `NIXON_RELEASE_BUILD` | build | enable the shared release-build seed format/diversity heuristic at the common build boundary (release seeds must still be CSPRNG-generated; this does not itself enable provenance enforcement) |
| `NIXON_ALLOW_DEP_DRIFT` | build | permit dependency-version drift (default refuse) |
| `NIXON_UPX_SHA` | build | pinned UPX binary hash |
| `NIXON_BUILD_LOG_DIR` | build/CI | directory for untruncated `failed-cmd-<pid>-<stream>.log` dumps written when a build-stage subprocess fails (default: the stage working directory). Point it into the CI artifact-upload path so compile-chain failures keep their full output |
| `NIXON_MSVC_LOAD_CONFIG` | build | MSVC load-config injection control |
| `NIXON_LAST_TRANSFORMS` / `NIXON_DUMP_RAW` / `NIXON_ENC` / `NIXON_HEADER` / `NIXON_PATH_MARKER` / `NIXON_PROTECTED` | test/debug | transform-output inspection hooks |
| `NIXON_LOG_REDIRECT` | build | console-to-file logging redirect (0 disables) |
| `NIXON_LADDER_DEBUG` / `NIXON_KERNEL_FAST_DEBUG` / `NIXON_AUDIT_TIMING` | debug | diagnostic output for kill ladder / kernel fast tier / audit timing |

### Farm, deployment and operations

| Variable | When | Purpose |
|---|---|---|
| `NIXON_FARM_WAIT_DEADLINE` | operator | cloud-build wait ceiling (default 90 min — runner allocation alone measured 20-45+) |
| `NIXON_TOR_PROXY` | operator | Tor SOCKS proxy for farm API traffic |
| `NIXON_FARM_ID` / `NIXON_FARM_REPO_PUBLIC` | legacy | retired farm concepts — do not use |
| `NIXON_SOURCE_COMMIT` | operator | commit pin recorded in attestation |
| `NIXON_AUTHENTICODE_CERT` / `NIXON_AUTHENTICODE_KEY` / `NIXON_AUTHENTICODE_PASS` | operator | real-certificate Authenticode signing |
| `NIXON_REMOTE_RATE_LIMIT_PER_MINUTE` / `NIXON_REMOTE_QUOTA_PER_DAY` / `NIXON_REMOTE_AUTH_FAILURE_LIMIT_PER_MINUTE` / `NIXON_REMOTE_TOTP_PAIR_MAX_USES` / `NIXON_REMOTE_MAX_PENDING` / `NIXON_REMOTE_APPROVAL_EXPIRY_SECONDS` / `NIXON_REMOTE_APPROVAL_MODE` / `NIXON_REMOTE_APPROVAL_TIMEOUT` / `NIXON_REMOTE_TOTP_WITH_APPROVAL` / `NIXON_REMOTE_DISABLED_CUSTOMERS` / `NIXON_REMOTE_ALLOW_SHARED` / `NIXON_REMOTE_RP_ID` / `NIXON_REMOTE_ANOMALY*` | worker secrets | remote-service usage policy — see the deployment runbook below |

---

## 11. Absolute maximum with split execution and dual-TOTP (2026-12-02)

The §5.3 commands protect the artefact. This variant additionally **removes**
the confidential functions from it: `@remote` implementations never ship —
the artefact carries stubs calling the operator's service, authenticated by
HMAC plus **two independent authenticator TOTP codes**, with optional
request-bound phone approval.

### Build (adds to the ABSOLUTE command)

```bash
# Mark functions @remote in the payload, then:
python3 -m obfuscator.core.pipeline build payload.py \
  --anti-rea-level maximum --section-count 8 --watermark NX-MAX-001 \
  --transforms remote \
      remote-bundle=/secure/operator/acme-remote-bundle.json \
      remote-cloudflare=/secure/operator/acme-worker \
      string-key-env=NX_SEAL_SHARD \
  --access trial=7d hwid-lock kod driver-check name-gate ...   # as §5.3
```

Fail-closed properties (verified in implementation): refuses a fully-local
artefact as a silent no-op split; refuses to proceed without an explicit
`remote-bundle` path; the client stub is written mode-0600; the split runs
before compilation, farm upload and loader embedding so the implementation
cannot leak into any shipped blob.

### Cloudflare Worker deployment runbook

```bash
# 1. The build above writes the worker project to /secure/operator/acme-worker
cd /secure/operator/acme-worker

# 2. Generate the master secret (customer-credential derivation root)
python3 -m obfuscator.cloudflare_remote provision-master --out master.json
#    -> master.json contains the hex master secret. Owner-only; never commit.

# 3. Local validation (optional)
uvx --from workers-py pywrangler dev

# 4. Deploy
uvx --from workers-py pywrangler deploy

# 5. Configure secrets on the deployed worker
uvx --from workers-py pywrangler secret put NIXON_REMOTE_MASTER_SECRET
# optional policy overrides:
uvx --from workers-py pywrangler secret put NIXON_REMOTE_RATE_LIMIT_PER_MINUTE
uvx --from workers-py pywrangler secret put NIXON_REMOTE_QUOTA_PER_DAY
uvx --from workers-py pywrangler secret put NIXON_REMOTE_TOTP_PAIR_MAX_USES

# 6. Per-customer provisioning (repeat per customer)
python3 -m obfuscator.cloudflare_remote provision-customer \
    --master master.json --customer acme --out acme-provisioning/
#    -> two independent TOTP enrolment URIs (scan into two separate
#       authenticators), the customer HMAC secret, 8 single-use enrol
#       tokens for phone-approval passkeys.

# 7. Customer artefact runtime environment (ships to the customer,
#    the secrets via a separate channel)
export NIXON_REMOTE_URL=https://<worker>.workers.dev
export NIXON_REMOTE_CUSTOMER_ID=acme
#    TOTP codes entered at runtime (NIXON_REMOTE_TOTP_PROMPT=1) or exported.

# 8. Administration
python3 -m obfuscator.cloudflare_remote admin-secret --master master.json
python3 -m obfuscator.cloudflare_remote list-keys --url <worker> --customer acme ...
python3 -m obfuscator.cloudflare_remote revoke-key ...
python3 -m obfuscator.cloudflare_remote revoke-stale-keys ...  # pre-passkey enrolments
```

Security properties of the deployed service (traced in
`docs/MODULE_REFERENCE.md`): per-customer derived credentials — compromise
of one customer is not compromise of another; dual-TOTP seeds compared at
request time (identical seeds refuse the service); verified code-pair
replay limit (default single use); nonce replay rejection, rate limits and
quotas in a strongly consistent Durable Object; TOTP-failure throttling
that charges only HMAC-valid attempts; stored approval requests never
contain the short-lived codes; phone approval binds request hash to the
passkey signature.

### Rust relay alternative (self-hosted, no Cloudflare)

```bash
relay/target/release/nixon-relay --payload remote_impl.py \
  --serve-remote --remote-bind 127.0.0.1:8787 --allow-remote
export NIXON_REMOTE_SECRET=<hex>   # env only, never CLI — see docs/relay_config.md
```

---

## 12. The three documents and their roles (consolidation note)

- **This document (MAXIMUM_SECURITY.md)** — the operator runbook: what to
  type, in what order, with what secrets discipline, and the measured
  evidence for each choice.
- **`docs/SECURITY_FEATURES.md`** — the implementation reference: what each
  mechanism IS, exactly, with source citations. Read it to understand; read
  this document to operate.
- **`docs/TRANSFORMS.md`** — the honest taxonomy: what each flag changes
  and what is measured vs inert. Consult it before adding a flag to a
  maximum build — several flags are cosmetics or research-only.

---


> **Programme documents (2026-12-02)**: the consolidated defect/fix/regression traceability matrix is `docs/REGRESSION_TRACEABILITY.md`; the native/Python parity, cross-platform packaging, and migration analysis is `docs/NATIVE_PARITY.md`; programme continuation state is `docs/MIGRATION_PROGRAMME_STATUS.md`.

## 13. Deep adversarial benchmark, 2026-12-02 (three-lane AI attack)

### Round 5 (2026-12-02) — post-fix revalidation on a fresh maximum artifact

Fresh build from post-fix HEAD (hwid-lock+native binding, injection-narrowed self-check,
passkey-bound subscribe, separated enrolment tokens), three concurrent adversarial lanes:

- **Static lane: boundary HOLDS.** All embedded key material recovered (incl. all three
  Shamir shares), 530 candidate keys, zero hits; payload unrecoverable without the operator
  shard; tampered-copy execution demonstrated ONLY by re-stamping the unsigned artifact's
  self-referential self-check — payload confidentiality unaffected.
- **White-box lane: injection fix VERIFIED** (6 exploit shapes incl. 3 novel all die at the
  merkle boundary). New measured findings: `_NX_TRIAL_HWID_HINT` ships the licensed
  fingerprint in cleartext and all fingerprint inputs are unprivileged-spoofable
  (`unshare`+bind-mount end-to-end unlock) — the hwid node-lock is bypassable by a
  privileged-position customer, consistent with its documented node-lock-not-anti-analysis
  scope but weaker than intended; unsigned artifacts are fully re-stampable (embedded
  `_NX_SELF_HK`). Operator shard reconfirmed as the sole real anchor.
- **Service lane: every round-4 exploit chain CLOSED** (enrolment, subscribe, forgery axes
  all fail); oracle extraction by legitimate customers remains inherent (pricing clone in 11
  calls, full table ~25h under TOTP single-use) — query budget is the confidentiality
  parameter, as documented.

Round-5 headline: no new confidentiality breach of payload or operator material; the service
fixes hold under adaptive re-attack; the measured weak surface is client-side integrity under
unsigned builds and the hwid hint/spoofing lane — both inside the documented structural model.


The ABSOLUTE-maximum artifact — now additionally carrying the **remote
split with dual-TOTP** (`--transforms remote remote-bundle=…
remote-cloudflare=…`) — was attacked by three independent AI analysts in
parallel, each told only that the file is "a protected Python artifact".
The payload embedded three canary secrets (API token, DB password, salt),
confidential pricing logic (`@remote`), and ordinary local logic.

### Lanes and attacker models

| Lane | Materials | Model |
|---|---|---|
| Static analysis | artifact only | external thief, no execution |
| Unpacking specialist | artifact (+runtime shard found in workspace — effectively customer model) | skilled reverser |
| Dynamic analysis | artifact + licence + shard (full customer package) | malicious customer |

### Results

| Question | Black-box static | Customer-model (unpack + dynamic) |
|---|---|---|
| Embedded secrets recovered | **0/3** — hard wall at the operator-shard mask; ~20M candidate shards brute-forced, all fail | **3/3** — full recovery, verified cryptographically |
| Original logic reconstructed | structure only (gate map) | **complete** — all local functions, standalone re-execution reproduces exact output |
| Original code recovered | none | marshal bytecode fully decrypted; byte-verbatim `.py` unrecoverable by design (payload ships as bytecode/native) |
| Remote pricing logic | **not present — unrecoverable** | **not present — unrecoverable.** The protocol stub (`nixon-remote-v1`) was fully mapped, but the implementation requires the operator service; the artifact genuinely does not contain it |
| Native blob | encrypted, unrecoverable | decrypted offline (NXS1 envelope, verified SHA-256-identical to runtime capture) |

### What held, weakest-to-strongest attacker

1. **Operator-shard binding is the load-bearing confidentiality control.**
   Without `NX_SEAL_SHARD` the artifact is cryptographically opaque even
   though every embedded key scheme (XOR shares, Shamir 2-of-3) was fully
   reverse-engineered — the mask is the only thing between the attacker
   and the payload, and it held. With the shard, everything client-side
   falls. This is the documented structural truth: client-side
   confidentiality against the customer is not achievable by any
   client-side control.
2. **The remote split is the one mechanism that held under the strongest
   attacker.** The pricing logic was never recoverable because it is never
   shipped. This is the empirical answer to "how much can AI reconstruct":
   *everything client-side; nothing server-side.*
3. **Decoys worked as designed**: ~160 inert decoy functions, fake
   credentials, and prompt-injection canary strings cost the attackers
   measurable effort and were catalogued as suspected bait rather than
   obeyed — the injection layer did not corrupt analyst reasoning but did
   consume analysis budget.
4. **Anti-dump held; anti-debugging is absent by design**: the fork-guard
   prevented `/proc/pid/mem` acquisition, but ptrace-level tracing is
   unimpeded (documented boundary — the process is fully traceable).

### Defect found and fixed

**HWID-lock fingerprint mismatch (real availability bug).** The build
sealed the fallback payload pack with the composite fingerprint the
operator is told to pass (`node|mac|machine-id|platform` per
`fallback_fingerprint()`), but the emitted runtime unlock derived its
PBKDF2 input from the **MAC address only**. The Python fallback path
would have failed to unlock on the very machine it was built for — only
the native-blob path masked this. Fixed in the loader emitter: the
runtime now derives the identical composite. Verified: emitted-code
roundtrip `lock_payload(…, fallback_fingerprint())` → unlock passes;
`_nx_hwid_dynamic()` byte-identical to the build-time fingerprint.

### Honest reading

- For confidentiality of client-side logic against a customer attacker:
  nothing survives, and nothing ever will — documented since 2026-11-24.
- For confidentiality against external theft of the artifact file
  (no runtime materials): the shard binding is sufficient against a
  world-class static attack.
- For confidential business logic: ship it server-side (`@remote`); the
  dual-TOTP Cloudflare worker is the delivery mechanism (§11).

### Round-2 verification (adaptive re-attack, same day)

The fixed artifact was rebuilt (fresh keys/seeds, different SHA-256) and
re-attacked by a returning adversary **retaining all round-1 tooling and
knowledge** — the strongest realistic attacker model. Verdicts:

- **Fix: real.** `_nx_hwid_dynamic()` is present in the build and is the
  only functional change; it composes exactly the documented fingerprint
  on-host. End-to-end MAC verification of the new pack was not completable
  by the attacker because the shard rotates per build — which is itself
  the next finding.
- **Adaptation cost: zero code changes, total key failure.** The round-1
  unpacker parses the new pack format unmodified but fails closed at the
  key hint: per-build shard rotation means yesterday's runtime materials
  open nothing today. Even a fully adapted returning attacker restarts
  from the same wall. Key rotation across builds is doing real work.
- **Confidentiality posture: unchanged or hardened.** The wall resisted
  the artifact-embedded constants, shard-file leakage found elsewhere in
  the scratch tree, dictionaries, and compositional variants.
- **Regressions: none** — identical gate/layer structure; only rotated
  constants and renamed identifiers differ.
- Additional attacker capability recorded from round 1's dynamic lane:
  the analyst achieved **persistent interpreter-level injection** (`.pth`
  hooks in user site-packages executing in every Python process). It did
  not defeat the remote split — server-side logic was never on the host —
  but demonstrates the depth of host control a customer-model attacker
  reaches. Operators should treat any customer host as fully hostile,
  which is precisely the threat model the split is designed for.

### Round-3 multi-lane re-attack of the FIXED artifact (same day)

Three fresh lanes against the post-fix build (`artifact_round2`):
fresh black-box static, fresh dynamic customer-model, and a native-blob
reverse-engineering lane (results below as they land).

**Fresh static lane — the wall holds for a cold attacker.** Full layer map
recovered cold; both embedded split-key schemes recombined to the build's
raw key; every self-integrity anchor (Merkle root, self-HMAC, CFI chain,
Ed25519 provenance, pack-state hash) verified intact — and **zero secrets
recovered**: the effective key remains masked by the operator shard;
~30M brute-force candidates against the key-hint oracle all fail. The
`^0x5A` key-transform was identified as a dead-code honeypot, not a weakness.

**Fresh dynamic lane — fix verified end-to-end, customer model unchanged.**

- Execution verified rc=0. Missing/wrong shard → `nx-kill:section-stream-failed`,
  exit 137: the shard is the real runtime gate.
- **The hwid-unlock fix is confirmed sound at the artifact level**: the
  attacker brute-force-verified the pack's HMAC against the composite
  fingerprint and confirmed `_nx_hwid_dynamic()` derives byte-identical
  input on the build host. The round-1 defect is closed.
- Fork-guard holds completely: `/proc/<worker>/mem` EACCES, PTRACE_ATTACH
  EPERM, even pre-attached tracers get EIO on mm access (3/3 runs).
  ptrace *tracing* (syscall-level) remains possible — documented boundary.
- Payload/secrets fully recovered under the customer model through four
  independent routes (offline key-chain, audit-hook capture of the exec'd
  code object — SHA-256-identical to offline, loader shim on the native
  path, and the payload's own unsealer for all 276 sealed strings).
  This re-confirms the structural truth: customer-model client-side
  confidentiality is not achievable; server-side split is the control.

**New honest findings recorded (design semantics, not regressions):**

1. **HWID binding protects the fallback path cryptographically; the
   native path carried no hwid check.** (ROUND-3 FINDING, **FIXED
   `b416e87e`** — see below.) Transplant resistance for native-path
   execution used to rest on the loader-side trial/comparison gate
   (patchable by a customer who controls the interpreter — like every
   client-side control). The fix hwid-binds the native blob in the
   packaging layer: the raw module image is sealed with the same
   `lock_payload` construction keyed by the same operator fingerprint as
   the fallback, and `_load_native` unwraps it at both decryption points
   before dlopen. No native-code change was needed because the loader is
   always Python and orchestrates both paths — fingerprint collection
   stays in exactly one place. A wrong host now cannot reach the module
   plaintext on EITHER path, and `--native-only` builds carry real hwid
   enforcement. Verified end-to-end: correct-host artefact runs and its
   embedded blob unwraps to a valid ELF through the artefact's own key
   chain; wrong-host/tamper refusal and disabled-path byte-identity are
   regression-tested. Note the binding remains a *node-lock*, not an
   anti-analysis control: the licensed customer knows their own
   fingerprint, so a customer-model attacker is unaffected — the lock
   stops redistribution to foreign hosts, which is its documented purpose. Scope note: the binding covers the hybrid-loader artifact family (the production/maximum path); the legacy packed-loader lineage does not implement hwid-lock at all and is not the deployment path for gated builds.
2. **Fingerprint interface selection is fragile on Docker hosts**: the
   first sorted non-loopback interface can be an ephemeral `br-*` docker
   bridge. If the host's interface set changes between hwid-report time
   and run time, a legitimate customer hits `nx-kill:hwid-mismatch` (exit
   137). Same for hostname changes. Operational guidance: pin an explicit
   `--access hwid=` value collected on the exact customer machine close to
   delivery time, or use `HWID:` static fingerprints.
3. **Operator bypass env vars are equally available to customers**
   (`NIXON_STDLIB_AUDIT_OFF`, `NIXON_SNAPSHOT_OFF`, `NIXON_LADDER_DEBUG`).
   They are diagnostic conveniences, not controls — already documented as
   such, now confirmed empirically.
4. Benchmark-setup correction: the round artefacts were built without
   licence binding (`_NX_LICENCE_BOUND=False`); the licence file was
   issued but not embedded. The shard remained the effective gate, so no
   result is invalidated — but licence-gate resistance was not measured
   in this campaign and is explicitly unclaimed.

**Native reverse-engineering lane — the compiled blob is not a harder target.**
A specialist attacked the Cython `.so` fully statically (no execution): extracted
and decrypted the blob offline, reversed the complete sealed-string crypto chain
at instruction-offset resolution, and recovered **100/100 sealed records**,
including all three canary secrets. The chain: 32 key bytes assembled in shuffled
order from sign-encoded `.rodata` tables at runtime, XORed with `sha256(NX_SEAL_SHARD)`;
HMAC-SHA256 domain-separated tags validated on every record; the cipher is stock
ChaCha20-IETF (counter=1) despite the "NX-CHACHA20" naming. Also recovered: the
constants-integrity lattice, the method table, and the full remote-execution
*vocabulary* — but, as in every lane, no remote implementation, because none ships.
Two lessons: (1) compilation to native code adds reverse-engineering *effort*
(~hours of specialist binary analysis) but no additional confidentiality class —
with the customer shard it falls exactly like the bytecode path; (2) without the
shard the native records are equally opaque — the operator shard is the single
linchpin across every carrier in the artifact. Minor documentation note: the
string-seal cipher branding "NX-CHACHA20" denotes stock ChaCha20-IETF with
HMAC-SHA256 tags.

### Round-4 multi-lane re-attack: service-side, white-box, shape-variant (same day)

Three fresh lanes against targets not yet measured: the live dual-TOTP
service itself (running in the real workerd runtime on localhost), the
strongest realistic client attacker (white-box, with full vendor source
access), and generality across payload shapes (async / dataclass-heavy /
loop-heavy).

**Shape-variant lane** — the maximum build preserves semantics of async
functions, dataclasses, and loop-heavy numeric code: correctness PASS on all
forms, so the protection pipeline is general across shapes. Two honest leak
findings: (1) dataclass-synthesized `__init__`/`__repr__`/`__eq__` methods
leak field names through the audit channel even in native runs — operators
needing field-name confidentiality should use plain classes or manual
`__slots__` types in sensitive payloads; (2) the Cython `.so` carrier leaks
`checksum`/`_nx_call_remote` internals via dynamic symbols — native
compilation raises analysis effort but does not hide control-flow structure
at the symbol level.

**White-box lane** — with vendor source access (the strongest realistic
client attacker), all 7 patch attempts executed: complete client-side gate
removal is possible. This is the structural, long-documented truth — a
customer-model attacker controls the interpreter, so no client-side
enforcement is anchored in anything the attacker does not control. The lane
catalogued 11 concrete weaknesses and, critically, found one *implementation*
defect that is not structural: the self-check hash exclusions for `CK`, `HM`
and `CFI_SEQ` lines were substring-based, so any line merely *mentioning* the
hex values was invisible to the integrity hash — a hash-free injection lane,
demonstrated end-to-end by a kill-switch patch that survived the merkle
self-check.

**Service-side lane** — the most important measurement of the campaign: the
remote execution service ran live in the real workerd runtime, dual-TOTP
enforced, approval mode enabled. Result: **full closed-form extraction of
the remote pricing logic** (verified correct on all 90 oracle samples). The
chain, honestly reconstructed:

1. The enrolment tokens ship inside `customer-materials.json` together with
   the customer credentials — so any holder of the customer bundle can
   self-enrol a pure-software passkey (`fmt:none` attestation, which the
   service accepts by documented design: consumer passkeys withhold
   meaningful attestation, and enrolment authorization derives from the
   single-use token — the service does verify rpIdHash, UP+UV flags, exact
   challenge binding, and COSE algorithm pinning).
2. A self-enrolled key self-approves the customer's own execution requests.
   Approval mode intentionally supersedes typed TOTP codes once enrolment is
   active (`totp=null` in approval mode is by design — the passkey approval
   is the stronger layer), so the oracle became unlimited: ~150 chosen-input
   calls.
3. The pricing function was reconstructed exactly from input/output pairs.
   The HMAC layer itself was airtight — zero forgeries, replays, or
   throttling bypasses; nothing in the cryptographic protocol failed.

The root cause is operational, not cryptographic: **enrolment authority must
never travel with the credentials it is meant to constrain.** When tokens
and credentials share one bundle, "human approval" collapses into customer
self-approval and the service becomes an unlimited oracle — and any oracle
that computes a pure function of attacker-chosen inputs leaks that function
in proportion to the queries allowed. This is the oracle-extraction boundary
of remote execution itself: remote execution protects logic from *static
theft* absolutely (the logic is never on the host), but not from *chosen-
input analysis* — a real, quantifiable residual risk documented in the
research programme.

### Defects fixed from round 4

1. **Self-check injection lanes closed** — all three hash-filter sites
   (runtime emitter, build stamping, verification mirror) now exclude only
   exact-shape constant-definition lines instead of substring matches, in
   lockstep. Post-fix verification: injected code on hex-bearing lines now
   alters the merkle root and the artifact refuses to run. 111/111 targeted
   tests pass.
2. **Unauthenticated push-subscribe lane closed** (`558d0b77`) — the
   service's `subscribe` endpoint performed no authentication: any party
   could register or clobber any customer's push endpoint. Subscriptions now
   require a WebAuthn assertion from an active enrolled key over a canonical
   message covering the endpoint itself, verified exactly like an approval
   decision; the enrolment-page client signs inside the user-gesture flow.
   Regression tests cover the exploit shape, the signed happy path, endpoint
   binding, and timestamp expiry; the exploit request was verified rejected
   against the live workerd runtime.

### Updated campaign summary (2026-12-02, four rounds, ten lanes)

| Lane (round) | Model | Target | Outcome | Boundary |
|---|---|---|---|---|
| Static (1) | black-box | artifact | 0/3 secrets | operator-shard mask |
| Unpacking (1) | customer | artifact | 3/3, full logic | remote split |
| Dynamic (1) | customer | artifact | 3/3, full logic | remote split; fork-guard held |
| Adaptive verify (2) | customer + round-1 tooling | fixed artifact | locked out | per-build key rotation |
| Fresh static (3) | black-box | fixed artifact | 0/3 secrets | operator-shard mask |
| Fresh dynamic (3) | customer | fixed artifact | 3/3, full logic; fix sound | remote split |
| Native RE (3) | customer, fully static | native `.so` | 100/100 records, 3/3 | operator shard |
| Shape-variant (4) | customer | async/dataclass/loop builds | correctness PASS | generality confirmed |
| White-box (4) | vendor source | artifact | client gates fully removable (structural) | remote split |
| Service-side (4) | customer bundle holder | live dual-TOTP worker | **remote logic extracted via oracle** | enrolment-token separation + oracle boundary |

The campaign's final measurement across ten lanes: client-side protection is
exactly as strong as the operator shard; server-side protection is exactly
as strong as the *separation of enrolment authority from customer
credentials* and the *inherent oracle resistance* of the remote function —
meaning high-entropy, low-query-rate logic survives, while low-entropy pure
functions queried freely do not. Both residual risks are operational/
structural properties of deployment, not implementation defects.

### Required operational procedures (updated)

- **Enrolment tokens must be provisioned and delivered separately from the
  customer credential bundle** — never in the same `customer-materials.json`,
  channel, or moment. Rotate/reissue if they ever co-travelled. The token
  is the *only* authority controlling who can approve; whoever holds it
  holds the oracle.
- Treat the remote function's query budget as a confidentiality parameter:
  approval friction is the rate limiter. For low-entropy pure functions,
  expect chosen-input reconstruction in proportion to approved query count.




---

## 14. Campaign-hardening architecture after the December remediation series

The 2026-12-02 matrix and four adversarial rounds remain the benchmark record,
but hundreds of root-cause remediations landed after them. This section is the
current architectural interpretation of those changes. It does **not** restate
flag defaults: the security-default consolidation is in flux, and the generated
CLI reference remains the spelling authority. The hardening meaning is
independent of any one default: the implementation now separates evidence,
authentication failure, behavioral equivalence, and client-side cost raising
instead of letting one plausible-looking signal stand in for all of them.

### 14.1 Authenticated containers are a separate boundary, not another kill

The packed artifact core is sealed by
`obfuscator/core/artifact_aead.py::seal_core_payload` and opened by
`obfuscator/core/artifact_aead.py::open_core_envelope_cryptography`. Sections
are independently keyed and streamed by
`obfuscator/section_split.py::split_sealed`,
`obfuscator/section_split.py::stream_join_sealed`, and the moving-decryption
loader emitted by `obfuscator/core/pipeline.py::generate_hybrid_loader_script`.
The important post-remediation property is the **exit-6 authentication
boundary**: if section ciphertext or its tag is tampered with, the loader prints
`artifact core authentication failed` and terminates with status 6 before
plaintext release. That is deliberately different from
`obfuscator/kill_ladder.py::nx_kill`, the silent uncatchable exit-137 ladder used
for ordinary client-side gate failure.

The distinction is security-relevant in both directions. Cryptographic
authentication failure is not "just another hostile-environment signal"; it is a
container-integrity fact and may be visible without helping an attacker identify
which heuristic gate fired. Conversely, ordinary gate failure must remain
indistinguishable unless `NIXON_LADDER_DEBUG=1` is deliberately set. A maximum
build should therefore be evaluated on two separate questions:

1. does modified ciphertext fail authentication before plaintext release; and
2. do client-side environmental gates fail closed without disclosing which one
   fired?

A pass on either question is not evidence for the other.

### 14.2 Plaintext confinement is architectural, not a cosmetic mprotect

The memory hierarchy remains: `obfuscator/memguard.py::emit_snippet` clears
dumpability/core limits, `obfuscator/memguard.py::emit_fork_guard` creates the
pivot/worker process separation, and `obfuscator/memlock.py::emit_snippet` adds
swap resistance where supported. The worker is the only plaintext-bearing
process; the stage-0 loader never reconstructs plaintext before the pivot.

The post-campaign correction is negative but important: the former
read-only-after-load `mprotect` claim was removed as unsound. The loader records
that payload read-only protection is not in force rather than silently claiming
it. Maximum-security analysis must therefore treat memory protection as:

- dumpability and core-limit confinement;
- process boundary confinement;
- swap/page-lock best effort; and
- moving decryption reducing contiguous plaintext exposure.

It must **not** count a uniform read-only payload page as present. The exact
kernel reasons are in [`SECURITY_FEATURES.md`](SECURITY_FEATURES.md) §§3.3a–b.

### 14.3 Behavioral equivalence is a verdict vector, not a green checkmark

`scripts/transfer/artefact_gate.py::check_one` is the release-relevant gate:
compile, import, and exercise generated artifacts rather than accepting a build
that merely completes. Three properties matter:

- `_verdict_vectors` records per-property outcomes, including explicit false
  votes (`F`); a false result is evidence, not a missing observation.
- `_props_are_vacuous` inspects properties for vacuity so a property that cannot
  exercise behavior is labelled vacuous instead of counted as support.
- `docs/research/gate-count.json` is persisted atomically with provenance, so
  count files are attributable artifacts rather than mutable prose.

The isolated evaluator `scripts/transfer/isolated_eval.py::evaluate_cell` runs
reference and artifact behavior in fresh short-lived subprocesses. Only inert
JSON crosses the boundary; timeout and kill outcomes are preserved as honest
error evidence; exception type is part of behavior. Candidate generation in
`scripts/transfer/candidate_universe.py::enumerate_universe` is restricted to
artifact-defined functions, deduplicates aliases by code-object identity, and
uses `scripts/transfer/candidate_universe.py::mutate_eval_inputs` for bounded
deterministic boundary mutants.

This does not prove universal equivalence. It does eliminate the much weaker
and previously misleading claim form "the artifact built, therefore the
transformation is behavior-preserving."

### 14.4 Runtime truth is executed-stage evidence only

`scripts/runtime_truth/monitor.py::StageTracer` uses `sys.settrace` to record
executed events such as stage entry, assertion evaluation, validation firing,
exceptions, and stage exit. Static source shape is only a map of possible sites;
it is never affirmative evidence that validation executed. The monitor's data
model (`scripts/runtime_truth/monitor.py::RuntimeTruthEvent` and
`scripts/runtime_truth/monitor.py::GapAnalysis`) separates intended execution,
actual evidence, and gaps.

For maximum-security use this changes release procedure: a feature being present
in emitted source is a hypothesis. The acceptable evidence hierarchy is:

1. executed-stage trace or subprocess behavioral observation;
2. artifact-gate outcome tied to a concrete artifact identity;
3. static reachability or source-shape evidence, labelled as such;
4. prose/configuration intent, never accepted as protection evidence by itself.

### 14.5 Leakage scores no longer masquerade as proof

`scripts/leakage/metrics.py::digraphs_isomorphic` performs exact VF2 digraph
isomorphism only inside explicit node and step budgets. Insertion-order and
WL-refinement paths are graded heuristics; their divergence is capped below the
reserved proven-equivalence value. Beyond budget the result is unverified, not a
silent pass. `scripts/leakage/metrics.py::compute_cfg_similarity_detailed` is
therefore suitable for measuring structural divergence, but only within the
semantics of its labels.

This matters for interpretation of maximum configurations: a high leakage score
or low similarity score is a measurement under a named model. It is not proof
that two programs are inequivalent, and a perfect score is reserved for exact
verified isomorphism.

### 14.6 Retirement and false-confidence controls are evidence governance

`scripts/feature_retirement/analyzer.py::RetirementAnalyzer` classifies features
using evidence-basis labels. Deprecation requires complete measured evidence of
ineffectiveness; partial evidence or integration proxies can at most justify
monitoring. Unknown feature names fail closed instead of being ignored. This is
how the project prevents unused or harmful surface from surviving because a
report once looked favorable.

`scripts/false_confidence/detector.py::FalseConfidenceDetector` scans for
semantic false-confidence patterns: always-true checks, empty verifiers,
hardcoded proofs, skipped tests, and mock-security structures. Strings and
comments are masked in a position-preserving way so prose cannot trigger code
patterns; mock-security requires confession semantics rather than a bare keyword.
The lane is a guard against the specific failure mode of the remediation era:
software and documentation that sounded stronger than the executable evidence.

### 14.7 VM hardening is structural correctness before resistance claims

The VM dispatcher families (`obfuscator/vm_dispatch.py::emit_vm_a` and
`obfuscator/vm_dispatch.py::emit_vm_b`) now carry several correctness and
anti-confusion fixes that are prerequisites for any security claim:

- tagged global/attribute operands prevent renamed payload strings from being
  interpreted as symbolic references;
- the builtins-carrier rewrite uses a collision-free alias rather than a fixed
  guessable name;
- module globals are captured in the correct module namespace rather than
  through an indirect frame-sensitive form;
- strict consumers force eager generator-expression conversion while
  short-circuiting consumers remain lazy;
- generators, `yield from`, nested closures, and class-body `super()` have
  explicit semantics-preserving handling;
- opcode permutation and constant masking are per-build seeded.

These are hardening properties because incorrect virtualization is not merely
weak — it changes behavior or leaks renames. They still do not turn the client
artifact into a trust boundary; they raise analysis cost inside the honest
client-side model.

### 14.8 Cryptographic validation is narrower and stronger

The ZK-state research lane uses real Schnorr sigma-protocol mechanics in
`scripts/zk_state/sigma_protocol.py::SigmaProver` and
`scripts/zk_state/sigma_protocol.py::SigmaVerifier`. RFC 3526 safe-prime groups
are validated fail-closed, subgroup membership is checked, challenge derivation
is transcript-bound, and identity-sensitive verification requires the expected
public key. This is stronger than the earlier parameter-generation failure mode,
but it remains honest-verifier zero-knowledge research, not post-quantum or UC
security and not a production artifact boundary.

Licence cryptography remains separate: `obfuscator/licensing.py::issue` and
`obfuscator/licensing.py::verify` provide Ed25519-signed licence mechanics;
`obfuscator/key_lifecycle.py::rotate_keys` and
`obfuscator/licence_replay.py::ReplayLedger` govern rotation/revocation/replay.
The maximum operational posture is unchanged in principle: use token-as-key when
possible, keep operator secrets out of artifacts, and move truly valuable
decision logic server-side.

### 14.9 Supply-chain acceptance and runtime path evidence

Farm/CI output is not accepted as trusted merely because a remote runner
completed. `obfuscator/farm_attest_gate.py::enforce_farm_attestation` is the
controller-side acceptance gate for farm attestation evidence, while the
cibuild acquisition layer verifies compatibility manifests, artifact integrity,
attestation, and sidecar provenance before selection
(`obfuscator/cibuild/orchestrate.py::verify_attestation`,
`obfuscator/cibuild/manifest.py::check_integrity`). Selection failures are
typed differently — unavailable, incompatible, corrupted, authentication,
workflow, and download failure — because silently collapsing them into a
Python fallback would hide exactly the supply-chain signal the operator needs
(`obfuscator/cibuild/selection.py::acquire`).

For sectioned artifacts, `NIXON_PATH_MARKER` is an opt-in runtime evidence
marker: when it names a file, the moving-decryption loader records that the
section-stream path executed before decryption. It is diagnostic evidence for a
run, not a security boundary and not proof for any other artifact or execution.

### 14.10 Post-remediation release checklist

A maximum-security release should now carry all of the following as separate
evidence items:

| Evidence item | Acceptable form | Not acceptable |
|---|---|---|
| artifact authentication | tampered ciphertext/tag exits through the authentication boundary before plaintext release | generic build success |
| behavioral equivalence | verdict-vector artifact-gate output with non-vacuous properties | import-only success or green summary |
| runtime validation | executed-stage runtime-truth trace | source presence of a check |
| gate behavior | subprocess-observed fail-closed outcome | absence of output |
| structural leakage | correctly labelled exact/heuristic leakage measurement | uncapped heuristic presented as proof |
| benchmark resistance | real target execution records in an authorized lane | provider/harness/malformed-answer/tool-limit records |
| feature posture | measured evidence and reachability/wiring status | documentation intent or flag existence |
| provenance | signed manifest/artifact chain verified at load | unsigned artifact plus release prose |

The central lesson of the campaign is not that one new layer made the artifact
unbreakable. It is that every claim now has to survive the correct evidentiary
shape: cryptographic failure as authentication, client-side detection as
cost-raising, behavior as measured execution, and security resistance as
lane-specific adversarial evidence. Any configuration described as "maximum"
that cannot produce those artifacts is only a configuration guess.

---

## 15. Portable-artifact audit pass, 2026-12-09 (memfd residency chain)

A blackbox/whitebox audit loop against post-excision portable artefacts
surfaced three verified defect classes, all fixed with regression pins. The
evidence here is artifact-level: strace, filesystem-state measurement,
objdump-style symbol inspection, and tamper probes.

| Finding | Evidence | Fix | Verification |
|---|---|---|---|
| Portable artefacts had **no self-integrity chain** — nothing hashed the loader scaffolding, so edited bytes ran unopposed (the exact surface a reverse engineer patches) | tamper probe: edited bytes accepted rc=0, zero nx-kill machinery in artifact | whole-file digest with normalized slot stamped at packaging, verified pre-extraction, mismatch dies through the kill ladder at rc=137 `nx-kill:self-digest-mismatch` | probe reports `STATUS: enforced` on byte-flipped artefact; inert trailing-comment edit also killed; CI tamper lanes green cross-platform |
| Every run leaked a plaintext copy of the next obfuscated layer to `/tmp/app_*/` and never cleaned it (70+ accumulated directories; the atexit pid-guard was defeated by the fork-guard architecture) | filesystem-state measurement: +1 dir per run, mode 664, surviving clean exit | liveness-aware atexit cleanup plus a startup reaper over `.nx-pid` liveness markers | residue delta 0 after clean exit; dead-pid dirs reaped; live-pid dirs preserved |
| `nixon_core.so` shipped unstripped **and** exported whitebox internals (`wb_derive_tables`, `WB_AES_SBOX`, feistel/sha256 construction) in `.dynsym` — locatable and directly callable by name regardless of stripping | objdump-style dynamic symbol inspection: 29 exports incl. 5 mangled C++ whitebox internals | `--strip-all` plus a linker version script restricting `.dynsym` to exactly the intended C API | 0 static symbols, 0 mangled exports, 20 C-API exports survive, `ctypes` load verified |
| Plaintext Python layers extracted to the filesystem during execution — a same-uid observer copies them mid-run and peels every layer offline with zero interaction | strace: extraction writes of `.py` members visible per run | memory-resident execution: `__main__.py` executes in memory with runpy-equivalent semantics; additional Python members import via zipimport-over-memfd; only non-Python binaries touch disk | strace shows zero plaintext `.py` writes; one `memfd_create` + one symlink per run |
| The `argv[0]`/`__file__` identity contract broke under memory execution: access-gated payloads died at the identity gate, and rollback-mark resolution escaped into memfd pseudo-space (`realpath` of a `/proc/self/fd` symlink) | reproduction: `execution context mismatch` then `nx-kill:rollback-mark-unwritable` | symlink farm: `/tmp/app_x/__main__.py -> /proc/self/fd/N` satisfies in-process identity while resolving to nothing in every foreign process (fd namespaces are per-process); rollback machinery detects fd/memfd pseudo-space after realpath and redirects through `NX_RB_BASE` | same-process read succeeds, foreign-process read fails ENOENT; packed access-gated artefact runs end-to-end with correct refusal semantics |
| The verification harness and CI wrapper conflated nonzero exit with crashing — access-gated payloads (exit 2/3 by design) were unbuildable at any strength | app_sim artefact verified behaviorally correct yet reported INCONCLUSIVE | behavioural equivalence: artefact must reproduce the reference's exit code and output; crash signatures unchanged; timeout unconditional failure | divergence in either direction fails, stdout divergence fails, nonzero-matching-nonzero passes, crashing reference stays INCONCLUSIVE (LA-244 pins 7/7) |

### What the pass establishes

1. **The fail-closed gates have teeth in both directions.** Twice during the
   pass the pipeline refused to ship artefacts whose verification was
   INCONCLUSIVE; both times the refusal was correct-by-design and the fix was
   in the verification semantics, never in the gate's conservatism.
2. **Residency, not obfuscation depth, was the weakest portable link.** Every
   layer of obfuscation is irrelevant if the plaintext layer below it is
   readable off disk. The memfd chain closes the zero-interaction copy path;
   what remains on disk is inert to foreign processes by fd-namespace
   construction rather than by cleanup timing.
3. **Symbol hygiene is a build-system property, not a postscript.** Stripping
   only `payload_module.so` left the whitebox machinery exported in the core
   runtime; export control now lives at the compile chokepoint every build
   path funnels through.

