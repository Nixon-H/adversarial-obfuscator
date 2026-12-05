"""`obfuscator init` — first-run onboarding wizard.

Guides a new operator through every credential/config the toolchain can use,
in dependency order, each step skippable and re-runnable:

  1. environment detection (platform, existing CLIs, existing auth, docker)
  2. CLI bootstrap — pinned digest-verified gh/glab install when missing
  3. GitHub auth — reuse gh session / browser sign-in / token / skip
  4. GitLab auth — reuse glab session / browser sign-in / token / skip
  5. TOTP — generate a remote-exec TOTP seed
  6. web3 chain binding — optional licence chain config
  7. docker — detection + what it enables

Security invariants:
- tokens are read with getpass (never echoed), never logged, never printed
  back — confirmation output reports presence and source only
- the config file is written mode 0600 in a user-owned directory
- browser sign-in is delegated to the CLI's own flow (gh/glab auth login) —
  the wizard never implements OAuth itself
- nothing here is mandatory: every step degrades to skip with instructions
"""
import getpass
import json
import os
import shutil
import stat
import subprocess
import sys

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "obfuscator")
CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")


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


def load_config():
    try:
        with open(CONFIG_PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(CONFIG_DIR, 0o700)
    except OSError:
        pass
    tmp = CONFIG_PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2, sort_keys=True)
    os.chmod(tmp, stat.S_IRUSR | stat.S_IWUSR)  # 0600 — owner only
    os.replace(tmp, CONFIG_PATH)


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
        _out("[1/7] CLI tools: gh and glab both present — nothing to install")
        return
    _out("[1/7] CLI tools missing: %s" % ", ".join(missing))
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
    idx = "2/7" if provider == "github" else "3/7"
    have_cli = bool(state.get(cli))
    # reuse an existing CLI session without asking anything
    if have_cli and _cli_authenticated(state.get(cli) or cli):
        _out("[%s] %s: existing %s session is authenticated — reusing it" % (idx, label, cli))
        return
    _out("[%s] %s authentication" % (idx, label))
    _out("  1) browser sign-in via %s (recommended)%s" % (cli, "" if have_cli else " — needs the CLI installed"))
    _out("  2) paste a token (stored permission-restricted)")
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
    elif choice == "2":
        token = getpass.getpass("  paste %s token (input hidden): " % label).strip()
        if token:
            cfg.setdefault(provider, {})["token"] = token
            save_config(cfg)
            _out("  token stored in %s (mode 0600)" % CONFIG_PATH)
        else:
            _out("  empty — nothing stored")
    else:
        _out("  skipped")


def step_totp(cfg):
    _out("[5/7] TOTP seed for remote-execution approval (optional)")
    existing = (cfg.get("remote") or {}).get("totp_secret")
    if existing:
        _out("  already configured — kept (not displayed)")
        if not _ask_yn("  generate a new one anyway?", False):
            return
    if not _ask_yn("  generate a TOTP seed now?", False):
        _out("  skipped")
        return
    try:
        from obfuscator.totp import new_base32_secret
    except ImportError:
        _out("  totp module unavailable in this build — skipped")
        return
    secret = new_base32_secret()
    cfg.setdefault("remote", {})["totp_secret"] = secret
    save_config(cfg)
    _out("  seed generated and stored (mode 0600). Add it to your authenticator:")
    _out("  %s" % secret)
    _out("  (shown once on purpose — it is the enrolment secret)")


def step_web3(cfg):
    _out("[6/7] web3 on-chain licence binding (optional)")
    if (cfg.get("chain") or {}).get("contract"):
        _out("  already configured — kept")
        return
    if not _ask_yn("  configure chain binding?", False):
        _out("  skipped")
        return
    contract = _ask("  contract address")
    chain_id = _ask("  chain id", "1")
    rpc = _ask("  rpc url (optional)")
    entry = {"contract": contract, "chain_id": chain_id}
    if rpc:
        entry["rpc"] = rpc
    cfg["chain"] = entry
    save_config(cfg)
    _out("  chain binding stored")


def step_docker(state):
    _out("[7/7] docker")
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
        _out(json.dumps({k: bool(v) if k != "platform" else v
                         for k, v in state.items()}, indent=1))
        return 0
    step_cli_bootstrap(state)
    step_provider_auth(state, cfg, "github")
    step_provider_auth(state, cfg, "gitlab")
    step_totp(cfg)
    step_web3(cfg)
    step_docker(state)
    save_config(cfg)
    _out("")
    _out("init complete. `obfuscator ci providers` shows live auth status;")
    _out("re-run `obfuscator init` whenever you want to change any of this.")
    return 0
