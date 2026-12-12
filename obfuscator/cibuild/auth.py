"""Authentication discovery for CI providers.

Resolution order for each provider (first hit wins):

1. Explicitly supplied credential (API token passed by the caller).
2. Environment variable (automation/CI use): ``GITHUB_TOKEN``/``GH_TOKEN``,
   ``GITLAB_TOKEN``/``GL_TOKEN``/``GLAB_TOKEN``.
3. Existing authenticated CLI session — ``gh auth token`` / the glab config —
   so users who already logged in once are never asked again.
4. Stored configuration written by ``obfuscator init`` (user-owned credentials
   in a permission-restricted file, never committed), with the legacy flat
   builder store as the final compatibility fallback.

Security invariants enforced here:
- tokens are never printed, logged, or embedded in exception text;
- ``redact()`` scrubs any token occurrence from arbitrary output;
- permission probes report scope deficiencies without revealing the token.
"""
import json
import os
import subprocess

ENV_GITHUB = ("GITHUB_TOKEN", "GH_TOKEN")
ENV_GITLAB = ("GITLAB_TOKEN", "GL_TOKEN", "GLAB_TOKEN")

CONFIG_DIR = os.path.join(os.path.expanduser("~"), ".config", "obfuscator")
CONFIG_PATH = os.path.join(CONFIG_DIR, "cibuild.json")
LEGACY_CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".nixon_builder_config.json")

# Minimum permission needs per operation class, used for diagnostics.
# GitHub scopes are coarse; GitLab scopes differ. These are the SMALLEST
# sets that perform the work — never request more.
GITHUB_NEED = {
    "read": "repo (read)",
    "trigger": "workflow",
    "repo_manage": "repo",
    "artifacts": "actions (read) — included in repo scope for private repos",
}
GITLAB_NEED = {
    "read": "read_api",
    "trigger": "api (pipeline trigger requires api, not read_api)",
    "repo_manage": "api",
    "artifacts": "read_api or api for job artifact download",
}


class AuthResult:
    def __init__(self, provider, token=None, source=None, username=None,
                 error=None, scopes=None, transport=None):
        self.provider = provider
        self.token = token
        self.source = source        # 'explicit'|'env'|'gh-cli'|'glab-cli'|'config'
        self.username = username
        self.error = error          # human-readable, token-free
        self.scopes = scopes
        self.transport = transport  # 'glab' = shell out to the OAuth CLI session

    @property
    def ok(self):
        return bool(self.token or self.transport) and not self.error

    def describe(self):
        if not self.ok:
            return "%s: no credential (%s)" % (self.provider, self.error or "not found")
        who = (" as %s" % self.username) if self.username else ""
        return "%s: authenticated%s via %s" % (self.provider, who, self.source)


def redact(text, *tokens):
    """Scrub every occurrence of any token from output destined for logs."""
    if text is None:
        return None
    out = str(text)
    for tok in tokens:
        if tok and len(tok) >= 6:
            out = out.replace(tok, tok[:4] + "…REDACTED")
    return out


def _run(cmd, timeout=10):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return p.returncode, p.stdout.strip(), p.stderr.strip()
    except (OSError, subprocess.TimeoutExpired):
        return -1, "", ""


def gh_cli_token():
    """Extract a token from an existing authenticated GitHub CLI session.

    `gh auth token` prints the token of the ACTIVE gh account. We never
    display it; it goes straight into the credential holder. Returns None
    when gh is missing or not authenticated — those are different failure
    modes and discovery() reports them distinctly.
    """
    rc, out, _err = _run(["gh", "auth", "token"])
    if rc == 0 and out:
        return out
    return None


def gh_cli_status():
    """(installed, authenticated, username) for the GitHub CLI."""
    rc, out, err = _run(["gh", "auth", "status"])
    if rc == -1:
        return (False, False, None)
    text = out + err
    if "Logged in" not in text:
        return (True, False, None)
    user = None
    for line in text.splitlines():
        if "account" in line:
            tail = line.split("account", 1)[1].strip()
            if tail:
                user = tail.split()[0].strip()
                break
    return (True, True, user or None)


def glab_cli_token():
    """Token from an existing glab session, tolerating CLI version drift.

    glab has no stable `auth token` command across versions, so read the
    standard config file it writes (`~/.config/glab-cli/config.yml`) — the
    same place the CLI itself reads. Never shell-print the value.
    """
    try:
        import yaml  # PyYAML is already a project dependency
    except Exception:
        yaml = None
    cfg = os.path.join(os.path.expanduser("~"), ".config", "glab-cli", "config.yml")
    if not os.path.isfile(cfg) or yaml is None:
        # also honour GITLAB_TOKEN-style env handled by caller; nothing here
        return None
    try:
        with open(cfg) as f:
            data = yaml.safe_load(f) or {}
        hosts = data.get("hosts") or {}
        for host, entry in hosts.items():
            if isinstance(entry, dict) and entry.get("token"):
                return entry["token"]
    except Exception:
        pass
    return None


def glab_cli_status():
    rc, out, err = _run(["glab", "auth", "status"])
    if rc == -1:
        return (False, False, None)
    text = out + err
    if "Logged in" not in text:
        return (True, False, None)
    return (True, True, None)


def load_config():
    """CI credential configuration.

    Line audit LA-156: the onboarding wizard writes provider tokens to
    ``config.json`` while this layer historically read only
    ``cibuild.json`` — users completing onboarding stayed unauthenticated.
    Both files are legitimate user config in the same 0700 directory with
    the same 0600 permission model; read the CI-specific file first and
    merge the wizard-written file underneath it (CI-specific keys win).
    """
    out = {}
    wizard_path = os.path.join(CONFIG_DIR, "config.json")
    for path in (CONFIG_PATH, wizard_path):
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            for key, val in data.items():
                if key not in out and val is not None:
                    out[key] = val
    return out


def _legacy_store_token(flat_key):
    """Read one token from the legacy flat builder store.

    ``~/.nixon_builder_config.json`` predates the wizard store and remains a
    compatibility input because historical setup wrote ``github_token`` there.
    New writes belong to the unified wizard; this is a read-only bridge so old
    operator machines do not silently lose farm authentication.  Malformed or
    unreadable JSON is treated as absence, matching the other optional stores.
    """
    try:
        with open(LEGACY_CONFIG_PATH, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    token = data.get(flat_key)
    return token if isinstance(token, str) and token else None


def _write_json_owner_only(path, data):
    """Atomically write a JSON object owner-only (0600 file, 0700 dir).

    O_EXCL uniquely-named temp + fsync + os.replace, matching the wizard's
    _atomic_write_owner_only: a fixed-name tmp with O_TRUNC can follow a
    planted symlink and a crash mid-write leaves a torn credential file.
    """
    import secrets
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    try:
        os.chmod(CONFIG_DIR, 0o700)
    except OSError:
        pass
    tmp = "%s.tmp-%s" % (path, secrets.token_hex(8))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def save_config(cfg):
    """Persist user configuration with owner-only permissions.

    0600 from creation; the directory is 0700.  Interactive credential entry
    belongs to ``obfuscator init``; this writer remains for CI-owned config
    maintenance such as removing a stored token.
    """
    _write_json_owner_only(CONFIG_PATH, cfg)


def discover_github(explicit_token=None):
    """Resolve GitHub credentials through the documented order."""
    if explicit_token:
        return AuthResult("github", token=explicit_token, source="explicit")
    for var in ENV_GITHUB:
        tok = os.environ.get(var)
        if tok:
            return AuthResult("github", token=tok, source="env:%s" % var)
    tok = gh_cli_token()
    if tok:
        _i, _a, user = gh_cli_status()
        return AuthResult("github", token=tok, source="gh-cli", username=user)
    cfg = load_config()
    tok = (cfg.get("github") or {}).get("token")
    if tok:
        return AuthResult("github", token=tok, source="config")
    tok = _legacy_store_token("github_token")
    if tok:
        return AuthResult("github", token=tok, source="legacy-config")
    installed, authed, _u = gh_cli_status()
    if installed and not authed:
        err = "gh CLI installed but not authenticated — run `gh auth login` or `obfuscator init`"
    elif not installed:
        err = "no token in env/config and gh CLI not installed — run `obfuscator init`"
    else:
        err = "gh CLI session expired — run `gh auth login`"
    return AuthResult("github", error=err)


def discover_gitlab(explicit_token=None):
    if explicit_token:
        return AuthResult("gitlab", token=explicit_token, source="explicit")
    for var in ENV_GITLAB:
        tok = os.environ.get(var)
        if tok:
            return AuthResult("gitlab", token=tok, source="env:%s" % var)
    tok = glab_cli_token()
    if tok:
        return AuthResult("gitlab", token=tok, source="glab-cli")
    # OAuth2 browser sessions store no static token (token: null — only a
    # refresh token glab exchanges internally). A live authenticated session
    # is still a full credential when the provider shells out to `glab api`.
    installed, authed, _u = glab_cli_status()
    if installed and authed:
        return AuthResult("gitlab", source="glab-cli-oauth", transport="glab")
    cfg = load_config()
    tok = (cfg.get("gitlab") or {}).get("token")
    if tok:
        return AuthResult("gitlab", token=tok, source="config")
    installed, authed, _u = glab_cli_status()
    if installed and not authed:
        err = "glab CLI installed but not authenticated — run `glab auth login` or `obfuscator init`"
    elif not installed:
        err = "no token in env/config and glab CLI not installed — run `obfuscator init`"
    else:
        err = "glab CLI session expired — run `glab auth login`"
    return AuthResult("gitlab", error=err)


def discover_all():
    """Provider availability summary for `ci providers` / configure flows."""
    return {"github": discover_github(), "gitlab": discover_gitlab()}


def remove_stored_credential(provider):
    """`ci configure --logout` equivalent: drop the stored token only.

    load_config() merges cibuild.json over the wizard config.json — deleting
    from the merged view and saving to cibuild.json alone would leave a
    wizard-stored token resolvable (a silent no-op logout) and would copy
    unrelated wizard keys into the CI file.  Remove the key from every store
    file that actually holds it, preserving all other keys.
    """
    removed = False
    for path in (CONFIG_PATH, os.path.join(CONFIG_DIR, "config.json")):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        entry = data.get(provider)
        if isinstance(entry, dict) and "token" in entry:
            del entry["token"]
            if not entry:
                data.pop(provider, None)
            _write_json_owner_only(path, data)
            removed = True
    return removed
