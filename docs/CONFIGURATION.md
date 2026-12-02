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
function calls can offload to the worker with approval gating.

Setup:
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
