"""`obfuscator init` — first-run onboarding wizard.

Guides a new operator through every credential/config the toolchain can use,
in dependency order, each step skippable and re-runnable:

  1. CLI bootstrap — pinned digest-verified gh/glab install when missing
  2. GitHub auth — reuse gh session / browser sign-in / token / skip
  3. GitLab auth — reuse glab session / browser sign-in / token / skip
  4. Cloudflare — validated worker credentials in the store builds read
  5. TOTP posture — per-artifact seeds, plus cleanup of the retired stored seed
  6. licence issuer identity — Ed25519 seed stored owner-only
  7. artefact-signing identity — Ed25519 seed stored owner-only
  8. web3 chain defaults — optional contract/RPC defaults for `--web3`
  9. docker — detection + what it enables

Security invariants:
- tokens and key seeds are read with getpass (never echoed), never logged,
  never printed back — confirmation output reports presence and source only
- the config file and key-seed files are written atomically mode 0600 in a
  user-owned 0700 directory
- browser sign-in is delegated to the CLI's own flow (gh/glab auth login) —
  the wizard never implements OAuth itself
- nothing here is mandatory: every step degrades to skip with instructions
- `NIXON_DEPLOY_KEY` is deliberately never stored: it remains environment-only
"""
import getpass
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import sys

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "obfuscator")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")

LICENCE_ISSUER_SEED_NAME = "licence-issuer-seed.hex"
LICENCE_ISSUER_PUB_NAME = "licence-issuer-seed.pub"
ARTEFACT_SIGN_SEED_NAME = "artefact-signing-seed.hex"
ARTEFACT_SIGN_PUB_NAME = "artefact-signing-seed.pub"


def _out(msg):
    print(msg)


def _ask(prompt, default=None):
    suffix = " [%s]" % default if default else ""
    try:
        ans = input("%s%s: " % (prompt, suffix)).strip()
    except (EOFError, KeyboardInterrupt):
        _out("")
        return default or ""
    return ans or (default or "")


def _ask_yn(prompt, default=True):
    d = "Y/n" if default else "y/N"
    ans = _ask("%s (%s)" % (prompt, d), "y" if default else "n").lower()
    return ans.startswith("y")


def _ask_secret(prompt):
    try:
        return getpass.getpass(prompt).strip()
    except (EOFError, KeyboardInterrupt):
        _out("")
        return ""


def _atomic_write_owner_only(path, text):
    """Atomically write text with owner-only permissions from creation.

    The temporary file is O_EXCL/0600 in the destination directory and is
    renamed over ``path`` only after a complete write+fsync.  os.replace
    replaces a symlink itself rather than following it, so a planted link at
    the target cannot redirect secret material into an unrelated file.
    """
    target = os.path.abspath(path)
    directory = os.path.dirname(target) or "."
    os.makedirs(directory, mode=0o700, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass
    tmp = target + ".tmp-" + secrets.token_hex(8)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        try:
            os.fchmod(fd, 0o600)
        except AttributeError:
            # Windows has no fchmod(2); os.open already applied the mode at
            # creation on POSIX, and the path-based chmod is the portable
            # fallback elsewhere.  Genuine posix fchmod failures propagate:
            # the fail-closed secret-write contract must not be masked.
            os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_secret_file(path, text):
    """Write one owner-only secret-bearing text file atomically."""
    _atomic_write_owner_only(path, text.strip() + "\n")


def load_config():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    text = json.dumps(cfg, indent=2, sort_keys=True) + "\n"
    _atomic_write_owner_only(CONFIG_PATH, text)


def licence_issuer_seed_path():
    return os.path.join(CONFIG_DIR, LICENCE_ISSUER_SEED_NAME)


def licence_issuer_pub_path():
    return os.path.join(CONFIG_DIR, LICENCE_ISSUER_PUB_NAME)


def artefact_sign_seed_path():
    return os.path.join(CONFIG_DIR, ARTEFACT_SIGN_SEED_NAME)


def artefact_sign_pub_path():
    return os.path.join(CONFIG_DIR, ARTEFACT_SIGN_PUB_NAME)


def _read_json_object(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def legacy_config_path():
    """Path of the legacy flat store the build pipeline historically reads."""
    try:
        from obfuscator.core.utils import ConfigManager
        return ConfigManager.CONFIG_FILE
    except Exception:
        return os.path.join(os.path.expanduser("~"), ".nixon_builder_config.json")


def _legacy_config():
    return _read_json_object(legacy_config_path())


def detect_state():
    state = {"platform": sys.platform}
    for tool in ("gh", "glab", "docker"):
        state[tool] = shutil.which(tool) or None
    for tool in ("gh", "glab"):
        if not state[tool]:
            local = os.path.join(os.path.expanduser("~"), ".local", "bin",
                                 tool + (".exe" if os.name == "nt" else ""))
            if os.path.isfile(local):
                state[tool] = local
    return state


def step_cli_bootstrap(state):
    missing = [t for t in ("gh", "glab") if not state.get(t)]
    if not missing:
        _out("[1/9] CLI tools: gh and glab both present — nothing to install")
        return
    _out("[1/9] CLI tools missing: %s" % ", ".join(missing))
    if not _ask_yn("  Install them now (pinned, digest-verified, user-local)?", True):
        _out("  skipped — auth steps depending on them will offer token entry instead")
        return
    from obfuscator.cibuild.bootstrap import install_cli, BootstrapError
    for tool in missing:
        try:
            path = install_cli(tool, progress=lambda m: _out("  " + m))
            state[tool] = path
        except BootstrapError as e:
            _out("  %s install failed closed: %s" % (tool, e))


def _cli_authenticated(binary):
    try:
        p = subprocess.run([binary, "auth", "status"], capture_output=True,
                           timeout=20)
        return p.returncode == 0 and b"Logged in" in (p.stdout + p.stderr)
    except (OSError, subprocess.TimeoutExpired):
        return False


def step_provider_auth(state, cfg, provider):
    label = "GitHub" if provider == "github" else "GitLab"
    cli = "gh" if provider == "github" else "glab"
    idx = "2/9" if provider == "github" else "3/9"
    have_cli = bool(state.get(cli))
    # Reuse an existing CLI session without asking anything.  CLI sessions are
    # deliberately resolved before stored tokens by the credential consumers.
    if have_cli and _cli_authenticated(state.get(cli) or cli):
        _out("[%s] %s: existing %s session is authenticated — reusing it" % (idx, label, cli))
        return
    existing_token = bool((cfg.get(provider) or {}).get("token"))
    if existing_token:
        _out("[%s] %s: a token is already stored — kept (not displayed)" % (idx, label))
        if not _ask_yn("  replace the stored token?", False):
            return
    else:
        _out("[%s] %s authentication" % (idx, label))
    _out("  1) browser sign-in via %s (recommended)%s" % (cli, "" if have_cli else " — needs the CLI installed"))
    _out("  2) paste a token (input hidden; stored permission-restricted)")
    _out("  3) skip")
    choice = _ask("  choice", "1" if have_cli else "2")
    if choice == "1" and have_cli:
        binary = state.get(cli) or cli
        _out("  launching %s auth login — follow its prompts (choose web/browser when offered)" % cli)
        try:
            subprocess.run([binary, "auth", "login"], timeout=600)
        except (OSError, subprocess.TimeoutExpired) as e:
            _out("  sign-in did not complete: %s" % type(e).__name__)
        if _cli_authenticated(binary):
            _out("  %s sign-in verified" % label)
        else:
            _out("  %s still not authenticated — you can re-run init any time" % label)
    elif choice == "1" or choice == "2":
        if choice == "1":
            # Sign-in needs the CLI; without it a bare "1" used to fall
            # through to "skipped" — auth intent silently dropped.
            _out("  %s is not installed (step 1 can install it) — falling back to token entry" % cli)
        token = _ask_secret("  paste %s token (input hidden): " % label)
        if token:
            cfg.setdefault(provider, {})["token"] = token
            save_config(cfg)
            _out("  token stored in %s (mode 0600; value not displayed)" % CONFIG_PATH)
        else:
            _out("  empty — nothing stored")
    else:
        _out("  skipped")


def _redacted_detail(text, secret):
    detail = " ".join(str(text or "").split())
    if secret:
        detail = detail.replace(secret, "<redacted>")
    return detail[:240]


def validate_cloudflare_credentials(token, account, deployer_factory=None):
    """Validate Cloudflare worker credentials with one read-only API call.

    Returns ``(ok, detail)``.  The detail string is operator-facing and is
    scrubbed of the token before it is returned.  Network failure is reported
    as a validation failure; the caller decides whether the operator may store
    unvalidated credentials explicitly.
    """
    if not token or not account:
        return False, "missing token or account id"
    if deployer_factory is None:
        try:
            from obfuscator.core.pipeline import CloudflareDeployer as deployer_factory
        except Exception as exc:
            return False, "Cloudflare deployer unavailable: %s" % type(exc).__name__
    try:
        deployer = deployer_factory(token, account)
        validator = getattr(deployer, "validate_credentials", None)
        if callable(validator):
            outcome = validator()
            if isinstance(outcome, tuple):
                ok, detail = outcome
            else:
                ok, detail = bool(outcome), "Cloudflare API accepted the credentials"
        else:
            # Test doubles and older deployer implementations expose only the
            # read-only subdomain probe.  Treat an affirmative read as valid.
            subdomain = deployer.get_subdomain()
            ok = bool(subdomain)
            detail = ("Cloudflare API accepted the credentials" if ok
                      else "workers subdomain could not be read")
    except Exception as exc:
        ok = False
        detail = "%s: %s" % (type(exc).__name__, exc)
    return bool(ok), _redacted_detail(detail, token)


def step_cloudflare():
    """Configure the flat legacy store the build pipeline actually reads."""
    _out("[4/9] Cloudflare worker credentials (optional)")
    _out("  token requirements: Workers Scripts:Edit + Account Settings:Read")
    _out("  create one at Cloudflare dashboard → My Profile → API Tokens")
    try:
        from obfuscator.core.utils import ConfigManager
        cm = ConfigManager()
    except SystemExit:
        raise
    except Exception as exc:
        _out("  cannot open the build credential store: %s" % type(exc).__name__)
        return
    have_token = bool(cm.get("cf_token"))
    have_account = bool(cm.get("cf_account"))
    if have_token and have_account:
        _out("  already configured — kept (values not displayed)")
        if not _ask_yn("  replace the stored Cloudflare credentials?", False):
            return
    elif have_token or have_account:
        _out("  incomplete stored credentials found — repair requires both values")
        if not _ask_yn("  replace the incomplete Cloudflare entry?", True):
            return
    elif not _ask_yn("  configure Cloudflare credentials now?", True):
        _out("  skipped")
        return
    token = _ask_secret("  paste Cloudflare API token (input hidden): ")
    account = _ask("  Cloudflare account ID")
    if not token or not account:
        _out("  incomplete entry — nothing stored")
        return
    valid, detail = validate_cloudflare_credentials(token, account)
    if valid:
        _out("  live validation succeeded: %s" % detail)
    else:
        _out("  live validation failed: %s" % detail)
        if not _ask_yn("  store the credentials anyway (network validation can be transient)?", False):
            _out("  not stored")
            return
    cm.set("cf_token", token)
    cm.set("cf_account", account)
    cm.save()
    _out("  Cloudflare credentials stored in %s (mode 0600; values not displayed)"
         % legacy_config_path())


def step_totp(cfg):
    _out("[5/9] TOTP enrolment posture")
    _out("  artifact TOTP seeds are minted fresh per `--access totp` build;")
    _out("  the build writes the enrolment document as mode 0600 beside the artifact.")
    _out("  remote-execution customer TOTP secrets are derived server-side by the worker.")
    existing = (cfg.get("remote") or {}).get("totp_secret")
    if not existing:
        _out("  no persistent TOTP seed is needed or stored")
        return
    _out("  a retired stored remote.totp_secret is present; no current consumer reads it")
    if _ask_yn("  delete that obsolete seed from the wizard config?", False):
        remote = dict(cfg.get("remote") or {})
        remote.pop("totp_secret", None)
        if remote:
            cfg["remote"] = remote
        else:
            cfg.pop("remote", None)
        save_config(cfg)
        _out("  obsolete seed removed (value was not displayed)")
    else:
        _out("  obsolete seed kept untouched")


def _canonical_ed25519_seed(seed_hex):
    compact = "".join(str(seed_hex or "").split()).lower()
    raw = bytes.fromhex(compact)
    if len(raw) != 32:
        raise ValueError("Ed25519 seed must be 32 bytes, got %d" % len(raw))
    return raw.hex()


def _ed25519_public_hex(seed_hex):
    from obfuscator.licensing import private_key_from_hex, public_key_hex
    return public_key_hex(private_key_from_hex(seed_hex))


def _prompt_ed25519_seed(label):
    _out("  1) generate a new %s" % label)
    _out("  2) import an existing 32-byte seed hex (input hidden)")
    _out("  3) skip")
    choice = _ask("  choice", "1")
    if choice == "1":
        return secrets.token_hex(32)
    if choice == "2":
        return _ask_secret("  paste %s seed hex (input hidden): " % label)
    return ""


def _step_ed25519_identity(idx, title, label, seed_path, pub_path,
                           private_env, public_env, usage_lines):
    _out("[%s] %s" % (idx, title))
    for line in usage_lines:
        _out("  " + line)
    if os.path.exists(seed_path) or os.path.exists(pub_path):
        _out("  key material already exists — kept (private seed not displayed)")
        if not _ask_yn("  replace the existing key pair?", False):
            return
    seed = _prompt_ed25519_seed(label)
    if not seed:
        _out("  skipped")
        return
    try:
        canonical = _canonical_ed25519_seed(seed)
        pubkey = _ed25519_public_hex(canonical)
    except Exception as exc:
        _out("  invalid or unusable Ed25519 seed (%s) — nothing stored" % type(exc).__name__)
        return
    try:
        write_secret_file(seed_path, canonical)
        write_secret_file(pub_path, pubkey)
    except OSError as exc:
        _out("  key write failed: %s" % exc)
        return
    _out("  seed stored in %s (mode 0600; value not displayed)" % seed_path)
    _out("  public key (not secret, shown once): %s" % pubkey)
    _out("  POSIX-shell exports for shells that need them:")
    _out("    export %s=$(cat %s)" % (private_env, shlex.quote(seed_path)))
    _out("    export %s=$(cat %s)" % (public_env, shlex.quote(pub_path)))


def step_licence_issuer():
    _step_ed25519_identity(
        "6/9",
        "licence issuer identity (optional)",
        "licence issuer",
        licence_issuer_seed_path(),
        licence_issuer_pub_path(),
        "NIXON_LICENCE_PRIVATE_KEY",
        "NIXON_LICENCE_PUBLIC_KEY",
        (
            "signs offline customer licence tokens; the private seed never leaves this file",
            "the public key is safe to pin into builds as the token verification key",
        ))


def step_artefact_signing():
    _step_ed25519_identity(
        "7/9",
        "artefact provenance-signing key (optional)",
        "artefact signing",
        artefact_sign_seed_path(),
        artefact_sign_pub_path(),
        "NIXON_ARTEFACT_SIGN_KEY",
        "NIXON_ARTEFACT_SIGN_PUBKEY",
        (
            "signs protected artefact provenance at build time; publish the pubkey pin out-of-band",
            "use a separate identity from the licence issuer key so rotation is independent",
        ))


def _valid_contract_address(text):
    return bool(re.fullmatch(r"0x[0-9a-fA-F]{40}", str(text or "").strip()))


def step_web3(cfg):
    _out("[8/9] web3 chain binding defaults (optional)")
    _out("  stored contract/RPC become build defaults; explicit `--web3` values override them")
    _out("  NIXON_DEPLOY_KEY is never stored here: the ERC-721 deployment script reads it")
    _out("  from the process environment only, in the shell that performs deployment")
    existing = cfg.get("chain") or {}
    if existing:
        _out("  existing chain defaults found — values not displayed")
        action = _ask("  action (keep/replace/clear)", "keep").lower()
        if action.startswith("c"):
            cfg.pop("chain", None)
            save_config(cfg)
            _out("  chain defaults cleared")
            return
        if not action.startswith("r"):
            _out("  kept")
            return
    elif not _ask_yn("  configure chain defaults?", False):
        _out("  skipped")
        return
    contract = _ask("  licence contract address (0x + 40 hex)")
    rpc = _ask_secret("  rpc URL, including any embedded credential (input hidden): ")
    if not contract or not rpc:
        _out("  incomplete entry — nothing stored")
        return
    if not _valid_contract_address(contract):
        _out("  malformed contract address — nothing stored")
        return
    cfg["chain"] = {"contract": contract.strip(), "rpc": rpc}
    save_config(cfg)
    _out("  chain defaults stored (contract present, rpc present; values not displayed)")


def step_docker(state):
    _out("[9/9] docker")
    if not state.get("docker"):
        _out("  docker not found — everything works without it; if you install")
        _out("  it later, re-run init and the docker lane becomes available")
        return
    try:
        p = subprocess.run(["docker", "info"], capture_output=True, timeout=20)
        if p.returncode == 0:
            _out("  docker present and the daemon answers — the docker lane is")
            _out("  available: zero-host-setup builds in the pinned image.")
            _out("  quickstart: docker build -t obfuscator .   (docs/DOCKER.md)")
        else:
            _out("  docker binary present but the daemon is not answering —")
            _out("  start it (or permission-fix your user) to use the docker lane")
    except (OSError, subprocess.TimeoutExpired):
        _out("  docker probe failed — treated as unavailable")


def _presence_report(cfg):
    legacy = _legacy_config()
    return {
        "github_token": bool((cfg.get("github") or {}).get("token") or legacy.get("github_token")),
        "gitlab_token": bool((cfg.get("gitlab") or {}).get("token")),
        "cloudflare_token": bool(legacy.get("cf_token")),
        "cloudflare_account": bool(legacy.get("cf_account")),
        "totp_seed": bool((cfg.get("remote") or {}).get("totp_secret")),
        "licence_issuer_key": os.path.exists(licence_issuer_seed_path()),
        "artefact_signing_key": os.path.exists(artefact_sign_seed_path()),
        "chain_contract": bool((cfg.get("chain") or {}).get("contract")),
        "chain_rpc": bool((cfg.get("chain") or {}).get("rpc")),
    }


def run_wizard(non_interactive=False):
    _out("obfuscator init — first-run onboarding")
    _out("every step is skippable; re-run `obfuscator init` any time")
    _out("")
    cfg = load_config()
    state = detect_state()
    if non_interactive or not sys.stdin.isatty():
        # No tty means no operator can answer the prompts: report state
        # rather than block on input that can never arrive.  (The dedicated
        # --non-interactive flag was removed per the no-new-flags rule.)
        _out("non-interactive mode: reporting state only")
        environment = {k: bool(v) if k != "platform" else v
                       for k, v in state.items()}
        _out(json.dumps({"environment": environment,
                         "stored_presence": _presence_report(cfg)}, indent=1,
                        sort_keys=True))
        return 0
    step_cli_bootstrap(state)
    step_provider_auth(state, cfg, "github")
    step_provider_auth(state, cfg, "gitlab")
    step_cloudflare()
    step_totp(cfg)
    step_licence_issuer()
    step_artefact_signing()
    step_web3(cfg)
    step_docker(state)
    save_config(cfg)
    _out("")
    _out("init complete. `obfuscator ci providers` shows live auth status;")
    _out("re-run `obfuscator init` whenever you want to change any of this.")
    return 0
