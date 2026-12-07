# Deployment-binding configuration — licence, web3, access gates, Cloudflare

How to configure the four deployment-binding flag families. These are NOT
protections (those are default-on) — they bind the artifact to YOUR
infrastructure: your licence server keys, your chain contract, your
Cloudflare worker, your customer machines. Verified against the CLI parser
and `ConfigManager` on 2026-12-03.

## Config storage — two stores, honest picture

| store | path | what lives there |
|---|---|---|
| legacy ConfigManager | `~/.nixon_builder_config.json` | `cf_token`, `cf_account`, `github_token` — read automatically by every build |
| wizard config | `~/.config/obfuscator/config.json` (mode 0600) | github/gitlab tokens, TOTP seed, chain binding — written by `obfuscator init` |

Known fragmentation, documented not hidden: the wizard store is the newer
one; the CF credentials still flow through the legacy store. CLI flags
always win over either store (`--cf-token` overrides stored config).

## Cloudflare (`--cf-token`, `--cf-account`) — remote-exec worker

What it buys: `--package cloud` deploys a licence/remote-exec worker —
functions marked `@remote` in your payload execute server-side, gated by
phone approval. The cipher-master key exists ONLY server-side; artifacts
phone home (syscall-verified AF_INET connects) and **fail closed without
approval** (exit 79 loader fatal after expiry) — proven end-to-end
2026-11-27, evidence archived in `re-bench/ABSOLUTE_MAXIMUM_REPORTS_ARCHIVE.md`.

### Credential setup

1. Cloudflare dashboard → My Profile → API Tokens → Create Token
2. Needs **Workers Scripts: Edit** on your account (custom template:
   `Account.Cloudflare Workers Scripts: Edit` + `Account Settings: Read`)
3. Account ID: dashboard → Workers & Pages → right sidebar
4. Store once, use everywhere:
   ```bash
   python3 -c "import json; json.dump({'cf_token':'PASTE','cf_account':'PASTE'}, open('$HOME/.nixon_builder_config.json','w'))"
   chmod 600 ~/.nixon_builder_config.json
   ```
5. Or per-build: `--cf-token TOK --cf-account ID` (overrides store)

Verify: `--package cloud` build prints `[+] Worker Active: https://...`.
Failure modes are loud: missing token exits 1 before any build work.

### Approval architecture — what the deployed worker actually does

Request-bound phone approval (validated live 2026-11-27, 11/11 checks):

- customer devices enrol **non-extractable WebCrypto ECDSA P-256 keys**
  through single-use tokens — no copyable secret ever transits the
  customer machine
- authenticated requests park in the worker's Durable Object; execution
  happens only after the phone signs **the exact stored request hash** —
  each signature binds one displayed request, so typed-code capture and
  request-independent piggybacking are structurally impossible for
  enrolled customers
- passkey user verification (biometric or PIN) is enforced server-side at
  every approval: the UV flag, RP binding, and exact challenge binding are
  all verified. Hardware residency of the key is a device-dependent property
  the server cannot verify -- consumer passkeys deliberately withhold
  attestation (fmt:none is the norm even for genuine Secure Enclave keys),
  so a software authenticator cannot be distinguished at enrolment. The
  hardware-backed guarantee holds for modern-phone enrolment but is not a
  server-enforced invariant; the approval ceremony is phone-listing →
  biometric/PIN approve → server-side execution → result returned
- set `NIXON_REMOTE_APPROVAL_MODE=required` on the worker (binding, not
  local env — see ENVIRONMENT_VARIABLES.md) — verified that valid TOTP
  pairs can no longer bypass approval when required is set
- approval expiry 900s — the original 120s default is too short for human
  response; raise it via the worker binding

### TOTP pairing — customer-bound credential mode

The hardened worker supports the recommended customer-bound mode: a
worker-only master secret derives independent HMAC and TOTP credentials
per customer ID, with static customer revocation, fixed-window
per-customer rate limiting, daily quotas, HMAC-valid TOTP-failure
throttling, and verified-code-pair replay limitation. The wizard's TOTP
seed generation (`obfuscator init`) produces the seed; enrolment happens
through the worker's pairing ceremony.

### Admin operations

Admin endpoints on the worker give dynamic key revocation and customer
disable/enable. Anomaly detection is **alert-only** (velocity windows,
novel-function annotations) — it annotates and notifies, it does not
block: verified live that velocity-flagged approvals still execute.

### What `@remote` marking means for protection

Unmarked client-side logic remains extractable — the remote split only
protects what you mark. Marking more functions `@remote` is a packaging
decision, not new code. Silent-noop protection exists: `--transforms
remote` with no `@remote` functions now fails closed instead of shipping
a fully-local artifact (fixed 2026-11-27 after being caught as a real
defect).

### The honest residual boundary — architectural, not implementation

Proven and documented, do not overclaim:

- approval cannot attest the customer host
- cannot stop a legitimate user from approving a malicious operation
- cannot prove physical device separation beyond enrolled-key possession
- depends on single-use enrolment tokens reaching the intended device
- Cloudflare remains inside the operator trust boundary
- AM-001 is formally accepted as an architectural limitation of
  client-side execution: a customer-controlled machine that legitimately
  possesses enough key material is outside what any client-side scheme
  can fully defend

## Licence gate (`--licence`) — customer binding

Sub-options (one flag, space/comma-separated):
- `token=FILE` — require a signed token at runtime. **The token key material
  is the seal mask and is NOT in the artifact** — a missing token means the
  payload cannot decrypt. This is the real binding.
- `salt=STRING` — per-customer differ WITHOUT a token: salt ships IN the
  artifact — separates customer builds but is NOT a secret. Never mistake
  it for binding.
- `env-only` — token read only from `NIXON_LICENCE` env var
- `bootstrap-encrypted` — loader string table encrypted with token key
- `chain` — verify the signed ERC-721 owner on-chain (needs --web3)

Issue tokens per LICENSING.md (Ed25519, offline-signable):
```bash
python3 -m obfuscator.licensing pubkey --key-hex "$SEED"   # one-time
python3 -m obfuscator.licensing issue --key-hex "$SEED" --customer acme --days 30 > licence.json
```
Then build: `--licence token=licence.json bootstrap-encrypted`

## Web3 chain binding (`--web3`)

Sub-options: `rpc=URL explorer=URL contract=ADDR shards=URL1,URL2 deploy
deploy-rpc=URL`. The `chain` licence sub-option verifies ERC-721 ownership
on-chain at runtime — the customer proves contract ownership rather than
presenting a file. `shards=` splits key material across endpoints so no
single endpoint holds it whole. `deploy` deploys the contract as part of
the build flow. Requires a deployed contract — see the chain field in
licensing.py; the wizard (`obfuscator init`) can store contract/chain-id/rpc
for reuse.

## Access gates (`--access`) — runtime environment requirements

`hwid=STR`/`lock-hwid=STR` machine binding, `trial=7d`, `expire=YYYY-MM-DD`,
`bind-mac`, `one-shot`/`kod` (kill-on-detect), `hostguard`, `driver-check`,
geofence (`allow-countries=US,DE`/`block-countries=RU`), `webhook=URL`
alerting, `vm-threshold=50` VM-score tolerance. These are runtime gates —
they compose with any package tier.

## `--bind` — file embedding

Binds files inside the payload (data files your payload needs, sealed with
it). Different from licence binding — this is payload content, not a gate.

## Composition with the maximal tier

```bash
obfuscator build app.py --package native-only all --opt-level 5 \
    --licence token=licence.json bootstrap-encrypted \
    --access expire=2027-01-01 hostguard webhook=https://ops.example/hook
```

Every binding composes freely — none weakens any protection; they are
orthogonal gates evaluated at runtime.
