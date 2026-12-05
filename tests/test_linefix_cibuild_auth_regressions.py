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
