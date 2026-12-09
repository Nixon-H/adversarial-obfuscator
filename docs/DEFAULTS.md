# Defaults and Operational Behaviour

**Status:** verified against the live parsers and modules on 2026-12-01;
parser-default tables re-verified against the post-excision parsers on
2026-12-09 (the fixed-maximum CLI: no `--opt-level`, `--lowering`,
`--anti-rea-level`, `--exclude`, `--skip`, `--fast`, `--section-count`). Every
default below names its authoritative source. The warning that matters most
when reading this file: **a parser default is not the final runtime
behaviour** — config files, environment variables and namespace consolidation
all intervene, and each row says so where they do.

Related: [`CLI.md`](CLI.md) for the generated flag reference,
[`USER_GUIDE.md`](USER_GUIDE.md) §9 for the environment-variable table.

---

## 1. Source emitter (`scripts/build.py`) parser defaults

Source: `scripts/build.py` `add_argument` calls.

| Flag | Parser default | Effective behaviour |
|---|---|---|
| transform posture | fixed at maximum since 2026-12-09 | `obfuscator/opt_levels.py::resolve` returns the level-5 set unconditionally; there is no `--opt-level` flag and no ladder — weakening values fail closed |
| counter-REA shields | **maximum**, unconditional | counter-REA deception runs at maximum in every build; there is no `--anti-rea-level` flag — lowering or disabling it does not exist as an option |
| the six canonical base transforms (`cfg_flatten` … `unicode_ids`) | unconditional at the default ladder | the retired per-transform `--no-*` opt-outs no longer parse; protection is not optional |
| `--vm-dispatch` | None (unset) | default ON at `alternate` in the native pipeline with no off opt-out; `a`/`b`/`alternate` select the family, `NIXON_VM_DISPATCH` env wins over the CLI value |
| `--seed` | None | random keys and draws; setting it makes the **source emitter** byte-identical but never the packed loader |
| `--access` / `--package` | None | namespaces empty; `--access` on this CLI is a hard refusal pointing at the loader CLI. There is no `--transforms` on this CLI at all (deleted 2026-12-08 — the protection passes are unconditional) |
| `--validate` | None = **on, non-fatal** since 2026-12-08 | SMT validation runs in every default build; `fail` strengthens to abort-on-refutation, `false`/`no`/`0` opts out of the cost |
| `--sign-key-env` | `""` | no provenance signing key read |
| semantic lowering | `all`, unconditional | every implemented lowering family on in every build; there is no `--lowering` flag — the cost tradeoff is not selectable because protection is not optional |
| `--diagnostic` / `--build-id` | False / `""` | diagnostic mode off |
| `--verify` / `--research` | None | nothing additionally run — but seven research lanes (`gpu-hybrid`, `uarch-watermark`, `uarch-diversity`, `fhe-vm`, `io-research`, `kernel-assist`, `rop`) are default-on regardless. There is no `--skip` or `--exclude` surface at all: no stage or protection may be omitted |

## 2. Packed loader (`obfuscator.core.pipeline`) parser defaults

Source: `obfuscator/core/pipeline.py` `add_argument` calls.

| Flag | Parser default | Effective behaviour |
|---|---|---|
| counter-REA shields | **maximum**, unconditional | counter-REA shielding on at maximum in every loader build; no toggle, no level flag, no `--exclude` escape — the shields are not optional |
| strict detection enforcement | unconditional since 2026-12-02 | no strictness or fast-path flag exists; the warn-only reduced profile was removed |
| section splitting | **on**, no opt-out spelling | Shamir section splitting on with the unconditional section layout; skipped under `--package native-only` (no fallback payload) |
| split bootstrap | **on**, no opt-out spelling | the Shamir-fragmented key bootstrap runs in every loader build (obfuscation-grade; all shares co-located in the artifact — not cryptographic threshold secrecy) |
| transform posture | fixed at maximum | the loader applies the full transform set in every build; there is no `--opt-level` flag |
| `--python` | current interpreter | target runtime version defaults to the building interpreter |
| `--in-place` / `--public` / `--skip-cloud` | False | off unless requested (the `--stego` spelling was removed with the feature on 2026-12-06; the `--pin-structure` spelling was removed on 2026-12-09 — structure pinning is not requestable at all) |
| `--tor` / `--tor-proxy` | False / None | direct network; tor-proxy defaults to `127.0.0.1:9050` or `NIXON_TOR_PROXY` when enabled |
| `--watermark` | `""` | no watermark unless given |
| `--platform` | `'auto'` | farm platform auto-selection |

Retired per-knob spellings (`--hwid`, `--trial`, `--cfg-flatten` …) are
**unrecognized arguments** on both parsers: passing one fails the parse, not
a silent ignore. Source: parser definitions and the
`--access` help text ("the former per-knob spellings were removed 2026-11-12").

## 3. Configuration file defaults

Source: `config/default.json` (`shadow_compiler` namespace).

- All six pipeline stages **on**: obfuscate, irgen, llvmgen, encrypt, relay, runtime.
- All eight obfuscator passes **on**: cfg_flatten, opaque_predicates,
  bogus_exceptions, mba_subs, fragment_strings, unicode_ids,
  provenance_removal, dataflow_obfuscation.
- `irgen`: optimization_level **2**; variant_pool, semantic_fragmentation,
  jit_templates, watermarking, bitslicing (word_size 64) and chaff_circuits
  (num_chaff 10) all **enabled**.
- `llvmgen`: OLLVM passes bcf/fla/sub/replay/speculative; integrity on; ROP
  enabled with empty target list.
- `encrypt`: chacha20-poly1305, block_size 64, rodata encryption and entropy
  flattening enabled.

Precedence note: `shadow_config.py` is the canonical resolution layer.
The master gate is the single consolidated switch
`advanced_protection.enabled`; feature flags union per exact key across
the main feature table and the nested `extras.features` table — true in
either table wins, so disabling a feature requires false in every table
that carries it. Consumers must go through
`_advanced_protection_enabled()` (which delegates to `shadow_config`).

## 4. Runtime enforcement defaults (inside artefacts)

Source: the named modules.

| Mechanism | Default | Off-switch |
|---|---|---|
| Memory hardening (`obfuscator/memguard.py`) | **on, automatic, no flag** — enforcement leads every packed loader before blob operations | none by design |
| Frozen-stdlib snapshot (`frozen_snapshot.py`) | gate **on** | none — unconditional (the env opt-out was removed 2026-12-09) |
| Stdlib verification (`stdlib_verify.py`) | gate **on** | none — unconditional (the env opt-out was removed 2026-12-09) |
| Audit-hook plant detection (`hook_detector.py`) | detector **on** | none — unconditional (the env opt-out was removed 2026-12-09) |
| Audit-hook timing kill (`hook_detector.py`) | **disarmed** — report-only | `NIXON_AUDIT_TIMING` any non-`"0"` value arms, including empty string |
| VM-verdict kill (`vm_score.py`) | **report-only** | `NIXON_KOD` anything but `"0"` arms, including empty string |
| BYOVD driver gate (`driver_blocklist.py`) | **disarmed** — enumerate-only, never exits | `NIXON_DRIVER_CHECK` arms fail-closed enforcement |
| Kill-ladder debug (`kill_ladder.py`) | silent kills | `NIXON_LADDER_DEBUG=1` prints reasons to stderr |
| Log redirect | `build.log` default `1`, but `scripts/build.py` `setdefault("0")` — plain builds print to console | `NIXON_LOG_REDIRECT` |

The arming semantics matter: for `NIXON_KOD` and `NIXON_AUDIT_TIMING` an
**empty string arms** — only unset or exactly `"0"` leaves them disarmed.
Source: the modules' own docstrings, mirrored in `USER_GUIDE.md` §9.

## 5. Licence and access-gate defaults

Source: `obfuscator/licensing.py`, pipeline `--access`/`--licence` handling.

- No licence gate at all unless `--licence` is passed — the artefact is
  ungated by default.
- `--licence env-only` reads the token only from `NIXON_LICENCE` at run time.
- Geofence, webhook, hostguard, driver-check: all off unless their sub-option
  is present in `--access`.
- `vm-threshold` has no effect unless given; the documented example value is
  50 in the parser help, not a default.
- Licence verification is **fail-closed**: a missing token where `token=` is
  configured means the payload cannot decrypt (the token key material is the
  seal mask), not merely a refusal message.

## 6. Remote-execution defaults

Source: `obfuscator/cloudflare_remote.py`.

- `NIXON_REMOTE_TOTP_PAIR_MAX_USES` default **1** — a verified TOTP code pair
  is single-use unless the operator raises it.
- Remote bind address `127.0.0.1:8787` (relay `--remote-bind`); non-loopback
  requires explicit `--allow-remote`.
- `NIXON_REMOTE_SECRET` is the only source of the relay shared secret — never
  a command-line value.
- Split execution is entirely opt-in: no `@remote` handling happens unless
  `--transforms remote` is passed.

## 7. Build-system and verification defaults

Source: named files.

- `NIXON_TEST_TIMEOUT` default **600 s** per-test budget (`tests/conftest.py`).
- `--verify`/`--research` namespaces: empty unless passed; names are
  the catalog keys in `scripts/build.py` (`_VERIFY_CATALOG`, `_RESEARCH_CATALOG`).
  There is no skip catalog — stage skipping was removed with the rest of the
  weakening surface.
- numpy absence: research stages skip gracefully (`scripts/stages/stage_io_research.py`,
  `obfuscator/core/np_safe.py`); the build never fails for missing numpy.
- Cloud build farm: only `platform=github` is implemented; `--skip-cloud`
  forces fully local builds; `all` packaging never includes cloud.
