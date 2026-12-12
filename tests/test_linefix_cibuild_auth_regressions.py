"""LA-156 regression pins: CI auth must read wizard-written config."""
import sys, os, json, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _with_config(files):
    """Run load_config against a temp dir seeded with the given files."""
    import obfuscator.cibuild.auth as auth
    td = tempfile.mkdtemp()
    old_dir, old_path = auth.CONFIG_DIR, auth.CONFIG_PATH
    auth.CONFIG_DIR = td
    auth.CONFIG_PATH = os.path.join(td, "cibuild.json")
    try:
        for name, data in files.items():
            with open(os.path.join(td, name), "w") as f:
                json.dump(data, f)
        return auth.load_config()
    finally:
        auth.CONFIG_DIR, auth.CONFIG_PATH = old_dir, old_path


def test_wizard_config_tokens_visible():
    """Tokens the onboarding wizard wrote to config.json must authenticate."""
    cfg = _with_config({"config.json": {"github": {"token": "wiz"}}})
    assert (cfg.get("github") or {}).get("token") == "wiz"


def test_cibuild_config_takes_precedence():
    cfg = _with_config({
        "config.json": {"github": {"token": "wiz"}},
        "cibuild.json": {"github": {"token": "ci"}},
    })
    assert (cfg.get("github") or {}).get("token") == "ci"


def test_missing_files_still_empty():
    assert _with_config({}) == {}


def _with_store(files, fn):
    """Run fn() against a temp config dir seeded with the given files."""
    import obfuscator.cibuild.auth as auth
    td = tempfile.mkdtemp()
    old_dir, old_path = auth.CONFIG_DIR, auth.CONFIG_PATH
    auth.CONFIG_DIR = td
    auth.CONFIG_PATH = os.path.join(td, "cibuild.json")
    try:
        for name, data in files.items():
            with open(os.path.join(td, name), "w") as f:
                json.dump(data, f)
        return fn(auth), td
    finally:
        auth.CONFIG_DIR, auth.CONFIG_PATH = old_dir, old_path


def test_remove_stored_credential_deletes_wizard_file_token():
    """A token the wizard wrote to config.json must not survive logout."""
    files = {"config.json": {"github": {"token": "wiz"}, "chain": {"rpc": "r"}},
             "cibuild.json": {"github": {"token": "ci"}}}
    removed, td = _with_store(
        files, lambda a: a.remove_stored_credential("github"))
    assert removed is True
    with open(os.path.join(td, "config.json")) as f:
        wiz = json.load(f)
    assert "token" not in wiz.get("github", {})
    assert wiz["chain"]["rpc"] == "r"  # unrelated keys preserved
    with open(os.path.join(td, "cibuild.json")) as f:
        ci = json.load(f)
    assert "token" not in ci.get("github", {})
    # cibuild.json must not absorb wizard keys through a merged save
    assert "chain" not in ci


def test_remove_stored_credential_absent_is_false():
    removed, _td = _with_store(
        {"config.json": {"github": {"token": "wiz"}}},
        lambda a: a.remove_stored_credential("gitlab"))
    assert removed is False


def test_remove_stored_credential_wizard_only():
    removed, td = _with_store(
        {"config.json": {"github": {"token": "wiz"}}},
        lambda a: a.remove_stored_credential("github"))
    assert removed is True
    with open(os.path.join(td, "config.json")) as f:
        assert "github" not in json.load(f)


def test_save_config_owner_only_and_no_fixed_tmp():
    import stat
    import obfuscator.cibuild.auth as auth
    td = tempfile.mkdtemp()
    old_dir, old_path = auth.CONFIG_DIR, auth.CONFIG_PATH
    auth.CONFIG_DIR = td
    auth.CONFIG_PATH = os.path.join(td, "cibuild.json")
    try:
        auth.save_config({"k": "v"})
        mode = stat.S_IMODE(os.stat(auth.CONFIG_PATH).st_mode)
        assert mode == 0o600, oct(mode)
        assert not os.path.exists(auth.CONFIG_PATH + ".tmp")
    finally:
        auth.CONFIG_DIR, auth.CONFIG_PATH = old_dir, old_path
