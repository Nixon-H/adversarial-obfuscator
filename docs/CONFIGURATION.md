# Deployment-binding configuration — licence, web3, access gates, Cloudflare

How to configure the four deployment-binding flag families. These are NOT
protections (those are default-on) — they bind the artifact to YOUR
infrastructure: your licence server keys, your chain contract, your
Cloudflare worker, your customer machines. Verified against the CLI parser
and `ConfigManager` on 2026-12-03.

## Config storage — one wizard, compatibility readers

`obfuscator init` is the interactive setup path. The legacy zero-argument
prompts are retired: they only direct the operator to `obfuscator init` and
never echo token entry to the terminal.

| store | path | what lives there |
|---|---|---|
| legacy ConfigManager store | `~/.nixon_builder_config.json` (mode 0600) | `cf_token`/`cf_account` written by `obfuscator init`; historical `github_token` remains a read-only compatibility fallback |
| wizard config | `~/.config/obfuscator/config.json` (mode 0600) | github/gitlab tokens and web3 contract/RPC defaults written by `obfuscator init` |
| CI-specific config | `~/.config/obfuscator/cibuild.json` (mode 0600) | optional CI-provider overrides; wins over the wizard file when both name the same provider |
| operator key files | `~/.config/obfuscator/*-seed.hex` plus `*.pub` (mode 0600) | licence-issuer and artefact-signing Ed25519 seeds generated or imported by `obfuscator init` |

Credential resolution is no longer split by build lane:

- GitHub farm lanes resolve explicit input, then `GITHUB_TOKEN`/`GH_TOKEN`,
  then an authenticated `gh` session, then CI/wizard stored config, then the
  legacy flat `github_token` fallback. `build-farm` and `--package
  platform=github` use the same resolver.
- Cloudflare resolves `CLOUDFLARE_API_TOKEN`/`CF_API_TOKEN` and
  `CLOUDFLARE_ACCOUNT_ID`/`CF_ACCOUNT_ID` first, then the flat store written
  by `obfuscator init`. There is deliberately no CLI spelling: operator
  credentials are configured once through the `init` onboarding wizard (or
  the environment in automation), never scattered across per-build flags.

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
4. Run `obfuscator init` and complete the Cloudflare step. Token entry is
   hidden, the wizard performs a read-only `workers/subdomain` validation
   call, and the values are written atomically to the mode-0600 store the
   build reads.
5. Manual fallback (atomic through the production writer; preserves other
   keys already in the file):
   ```bash
   python3 -c "from obfuscator.core.utils import ConfigManager; c=ConfigManager(); c.set('cf_token','PASTE'); c.set('cf_account','PASTE'); c.save()"
   ```
6. Or per-build: `--cf-token TOK --cf-account ID` (overrides store). For one
   shell or CI job, `CLOUDFLARE_API_TOKEN`/`CLOUDFLARE_ACCOUNT_ID` (or the
   shorter `CF_API_TOKEN`/`CF_ACCOUNT_ID`) also override the store but not the
   explicit CLI flags.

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
throttling, and verified-code-pair replay limitation. These customer-bound
secrets are derived by the worker from its master secret; `obfuscator init`
does not store a shared TOTP seed. Artifact-local `--access totp` is a
separate gate: every build mints a fresh seed and writes its enrolment
document mode 0600 beside the artifact.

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

`obfuscator init` can generate or import the issuer identity. It stores the
private seed as `~/.config/obfuscator/licence-issuer-seed.hex` (mode 0600),
derives the public key into the adjacent `.pub` file, prints the public key
once, and never prints the seed. Issue tokens per LICENSING.md (Ed25519,
offline-signable). Prefer `--key-file` so the private key does not appear in
process lists:

```bash
python3 -m obfuscator.licensing pubkey \
    --key-file ~/.config/obfuscator/licence-issuer-seed.hex
python3 -m obfuscator.licensing issue \
    --key-file ~/.config/obfuscator/licence-issuer-seed.hex \
    --customer acme --days 30 --out licence.json
export NIXON_LICENCE_PUBLIC_KEY=$(cat ~/.config/obfuscator/licence-issuer-seed.pub)
```

Then build: `--licence token=licence.json bootstrap-encrypted`

### Artefact provenance-signing identity and release pin

`obfuscator init` can provision a separate Ed25519 identity for artefact
provenance as `~/.config/obfuscator/artefact-signing-seed.hex` plus `.pub`,
and use it in the release shell:

```bash
export NIXON_ARTEFACT_SIGN_KEY=$(cat ~/.config/obfuscator/artefact-signing-seed.hex)
```

The release pin is a **separate, independent operator secret** (F-1
remediation, stages 2–3): it is not derived from the signing key. It must be
exactly 32 random bytes encoded as 64 hexadecimal characters; short,
whitespace-padded, or malformed values are refused. Generate it, supply it at
build time as `NIXON_RELEASE_PIN`, and store it beside the release notes —
never inside the artefact. Only `sha256(pin)` is embedded as the execution
commitment, and since stage 3 a mask over the pin is also mixed into payload
key derivation. At run time supply the same pin through
`NIXON_RELEASE_PIN` (the legacy alias `NIXON_PROVENANCE_PUBKEY` is accepted
only when the preferred variable is unset):

```bash
# build time: export NIXON_RELEASE_PIN=<stored release pin>
# recipient/verification side:
export NIXON_RELEASE_PIN=<stored release pin>
```

## Web3 chain binding (`--web3`)

Sub-options: `rpc=URL explorer=URL contract=ADDR shards=URL1,URL2 deploy
deploy-rpc=URL`. The `chain` licence sub-option verifies ERC-721 ownership
on-chain at runtime — the customer proves contract ownership rather than
presenting a file. `shards=` splits key material across endpoints so no
single endpoint holds it whole. `deploy` deploys the contract as part of
the build flow.

`obfuscator init` can store `chain.contract` and `chain.rpc` in the
mode-0600 wizard config. Once stored they are build defaults: the chain gate
is armed with those values unless the explicit `--web3 contract=...` /
`--web3 rpc=...` sub-options override them. The wizard no longer writes
`chain_id` because the legacy `--web3` bytecode gate has no chain-id input;
the signed ERC-721 licence-token path carries chain-id inside the token's
signed metadata instead. The token's signed metadata also carries the chain
RPC endpoint: at runtime the artefact queries the endpoint embedded in the
token (defaulting to a public Ethereum RPC at issuance when the issuer does
not pin one), so a private or test chain must be pinned with `rpc=` at
`licensing.py issue` time — the `--web3 rpc=` build value does not override
the token's signed endpoint for the ownership check. `NIXON_DEPLOY_KEY` is intentionally environment-only
for `scripts/deploy_erc721_licence.py` and is never stored by the wizard.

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
obfuscator build app.py --package native-only all \
    --licence token=licence.json bootstrap-encrypted \
    --access expire=2027-01-01 hostguard webhook=https://ops.example/hook
```

Every binding composes freely — none weakens any protection; they are
orthogonal gates evaluated at runtime.
