"""Regression tests for the unified `obfuscator init` wizard.

The wizard handles bearer tokens and private key seeds.  These tests drive the
real step functions with mocked terminal input and assert the security contract
behaviorally: hidden entry, presence-only confirmation, mode-0600 atomic writes,
no unrequested overwrite, and report-only behavior without a tty.
"""
import json
import os
import stat
import sys
import types

import pytest

import obfuscator.init_wizard as wizard


def _feed_input(monkeypatch, answers):
    remaining = iter(answers)

    def fake_input(prompt=""):
        try:
            return next(remaining)
        except StopIteration as exc:
            raise AssertionError("unexpected input prompt: %r" % (prompt,)) from exc

    monkeypatch.setattr("builtins.input", fake_input)


def _feed_getpass(monkeypatch, answers):
    remaining = iter(answers)

    def fake_getpass(prompt=""):
        try:
            return next(remaining)
        except StopIteration as exc:
            raise AssertionError("unexpected hidden prompt: %r" % (prompt,)) from exc

    monkeypatch.setattr(wizard.getpass, "getpass", fake_getpass)


def _forbid_input(monkeypatch):
    def fail_input(prompt=""):
        raise AssertionError("input() was called in report-only mode")

    def fail_getpass(prompt=""):
        raise AssertionError("getpass() was called in report-only mode")

    monkeypatch.setattr("builtins.input", fail_input)
    monkeypatch.setattr(wizard.getpass, "getpass", fail_getpass)


def _patch_wizard_paths(monkeypatch, tmp_path):
    config_dir = tmp_path / "obfuscator-config"
    monkeypatch.setattr(wizard, "CONFIG_DIR", str(config_dir))
    monkeypatch.setattr(wizard, "CONFIG_PATH", str(config_dir / "config.json"))
    return config_dir


def _patch_legacy_store(monkeypatch, path):
    from obfuscator.core.utils import ConfigManager
    monkeypatch.setattr(ConfigManager, "CONFIG_FILE", str(path))
    return ConfigManager


def test_save_config_is_atomic_owner_only_and_symlink_safe(tmp_path, monkeypatch):
    config_dir = _patch_wizard_paths(monkeypatch, tmp_path)
    victim = tmp_path / "victim.json"
    victim.write_text("sentinel", encoding="utf-8")
    config_dir.mkdir()
    os.symlink(victim, os.path.join(str(config_dir), "config.json"))

    wizard.save_config({"github": {"token": "stored-but-not-printed"}})

    config_path = config_dir / "config.json"
    assert victim.read_text(encoding="utf-8") == "sentinel"
    assert not config_path.is_symlink()
    assert stat.S_IMODE(config_path.stat().st_mode) == 0o600
    assert json.loads(config_path.read_text(encoding="utf-8")) == {
        "github": {"token": "stored-but-not-printed"}
    }


def test_write_secret_file_is_owner_only_and_replaces_symlink(tmp_path):
    target = tmp_path / "seed.hex"
    victim = tmp_path / "victim"
    victim.write_text("untouched", encoding="utf-8")
    os.symlink(victim, target)

    wizard.write_secret_file(str(target), "ab" * 32)

    assert victim.read_text(encoding="utf-8") == "untouched"
    assert not target.is_symlink()
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert target.read_text(encoding="utf-8") == ("ab" * 32) + "\n"


def test_cloudflare_step_validates_and_stores_in_legacy_store(tmp_path, monkeypatch, capsys):
    _patch_wizard_paths(monkeypatch, tmp_path)
    legacy = tmp_path / "legacy.json"
    _patch_legacy_store(monkeypatch, legacy)
    token = "cf-secret-token-123456"
    account = "0123456789abcdef0123456789abcdef"
    seen = []

    def fake_validate(got_token, got_account):
        seen.append((got_token, got_account))
        return True, "Cloudflare API accepted the credentials"

    monkeypatch.setattr(wizard, "validate_cloudflare_credentials", fake_validate)
    _feed_input(monkeypatch, ["y", account])
    _feed_getpass(monkeypatch, [token])

    wizard.step_cloudflare()

    stored = json.loads(legacy.read_text(encoding="utf-8"))
    assert stored == {"cf_token": token, "cf_account": account}
    assert stat.S_IMODE(legacy.stat().st_mode) == 0o600
    assert seen == [(token, account)]
    out = capsys.readouterr().out
    assert token not in out
    assert "values not displayed" in out


def test_cloudflare_existing_credentials_are_not_overwritten_without_confirmation(
        tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"cf_token": "old-token", "cf_account": "old-account"}),
                      encoding="utf-8")
    _patch_legacy_store(monkeypatch, legacy)
    _feed_input(monkeypatch, ["n"])
    _feed_getpass(monkeypatch, [])

    wizard.step_cloudflare()

    assert json.loads(legacy.read_text(encoding="utf-8")) == {
        "cf_token": "old-token", "cf_account": "old-account"
    }


def test_cloudflare_validation_failure_defaults_to_not_storing(tmp_path, monkeypatch):
    legacy = tmp_path / "legacy.json"
    _patch_legacy_store(monkeypatch, legacy)
    monkeypatch.setattr(wizard, "validate_cloudflare_credentials",
                        lambda token, account: (False, "rejected"))
    _feed_input(monkeypatch, ["y", "account-id", ""])
    _feed_getpass(monkeypatch, ["cf-secret"])

    wizard.step_cloudflare()

    assert not legacy.exists()


def test_cloudflare_validation_detail_redacts_token():
    token = "token-that-must-not-leak"

    class FakeDeployer:
        def __init__(self, got_token, got_account):
            assert got_token == token
            assert got_account == "account"

        def validate_credentials(self):
            return False, "provider echoed " + token + " in an error"

    ok, detail = wizard.validate_cloudflare_credentials(
        token, "account", deployer_factory=FakeDeployer)
    assert not ok
    assert token not in detail
    assert "<redacted>" in detail


@pytest.mark.parametrize(
    "step,seed_name,pub_name,private_env,public_env",
    [
        (wizard.step_licence_issuer, wizard.LICENCE_ISSUER_SEED_NAME,
         wizard.LICENCE_ISSUER_PUB_NAME, "NIXON_LICENCE_PRIVATE_KEY",
         "NIXON_LICENCE_PUBLIC_KEY"),
        (wizard.step_artefact_signing, wizard.ARTEFACT_SIGN_SEED_NAME,
         wizard.ARTEFACT_SIGN_PUB_NAME, "NIXON_ARTEFACT_SIGN_KEY",
         "NIXON_ARTEFACT_SIGN_PUBKEY"),
    ])
def test_ed25519_steps_generate_owner_only_keypair_without_printing_seed(
        tmp_path, monkeypatch, capsys, step, seed_name, pub_name,
        private_env, public_env):
    pytest.importorskip("cryptography")
    config_dir = _patch_wizard_paths(monkeypatch, tmp_path)
    _feed_input(monkeypatch, ["1"])
    _feed_getpass(monkeypatch, [])

    step()

    seed_path = config_dir / seed_name
    pub_path = config_dir / pub_name
    seed = seed_path.read_text(encoding="utf-8").strip()
    pubkey = pub_path.read_text(encoding="utf-8").strip()
    assert len(seed) == 64
    assert len(pubkey) == 64
    assert stat.S_IMODE(seed_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(pub_path.stat().st_mode) == 0o600

    from obfuscator.licensing import private_key_from_hex, public_key_hex
    assert public_key_hex(private_key_from_hex(seed)) == pubkey
    out = capsys.readouterr().out
    assert seed not in out
    assert pubkey in out  # the public key is deliberately shown once
    assert private_env in out
    assert public_env in out


def test_ed25519_import_uses_hidden_entry_and_never_prints_seed(tmp_path, monkeypatch, capsys):
    pytest.importorskip("cryptography")
    config_dir = _patch_wizard_paths(monkeypatch, tmp_path)
    imported = "cd" * 32
    _feed_input(monkeypatch, ["2"])
    _feed_getpass(monkeypatch, [imported])

    wizard.step_licence_issuer()

    seed_path = config_dir / wizard.LICENCE_ISSUER_SEED_NAME
    assert seed_path.read_text(encoding="utf-8").strip() == imported
    out = capsys.readouterr().out
    assert imported not in out


def test_ed25519_existing_key_is_not_replaced_without_confirmation(tmp_path, monkeypatch):
    config_dir = _patch_wizard_paths(monkeypatch, tmp_path)
    config_dir.mkdir()
    seed_path = config_dir / wizard.LICENCE_ISSUER_SEED_NAME
    seed_path.write_text("aa" * 32 + "\n", encoding="utf-8")
    _feed_input(monkeypatch, ["n"])
    _feed_getpass(monkeypatch, [])

    wizard.step_licence_issuer()

    assert seed_path.read_text(encoding="utf-8") == "aa" * 32 + "\n"


def test_web3_step_stores_only_consumed_defaults_and_hides_rpc(tmp_path, monkeypatch, capsys):
    _patch_wizard_paths(monkeypatch, tmp_path)
    contract = "0x" + "12" * 20
    rpc = "https://rpc.example/secret-rpc-credential"
    _feed_input(monkeypatch, ["y", contract])
    _feed_getpass(monkeypatch, [rpc])
    cfg = {}

    wizard.step_web3(cfg)

    assert cfg["chain"] == {"contract": contract, "rpc": rpc}
    assert "chain_id" not in cfg["chain"]
    stored = json.loads((tmp_path / "obfuscator-config" / "config.json").read_text(
        encoding="utf-8"))
    assert stored["chain"] == cfg["chain"]
    out = capsys.readouterr().out
    assert rpc not in out
    assert "NIXON_DEPLOY_KEY" in out
    assert "never stored" in out


def test_web3_stored_defaults_fill_but_never_override_explicit_cli():
    from obfuscator.core.pipeline import apply_stored_web3_defaults
    stored = {"contract": "0x" + "12" * 20, "rpc": "https://stored-rpc"}
    args = types.SimpleNamespace()
    apply_stored_web3_defaults(args, chain=stored)
    assert args.contract == stored["contract"]
    assert args.rpc == stored["rpc"]

    explicit = types.SimpleNamespace(contract="0x" + "34" * 20, rpc=None)
    apply_stored_web3_defaults(explicit, chain=stored)
    assert explicit.contract == "0x" + "34" * 20
    assert explicit.rpc == stored["rpc"]


def test_totp_step_does_not_write_persistent_seed(tmp_path, monkeypatch, capsys):
    _patch_wizard_paths(monkeypatch, tmp_path)
    cfg = {}
    wizard.step_totp(cfg)
    assert cfg == {}
    out = capsys.readouterr().out
    assert "minted fresh" in out
    assert "no persistent TOTP seed" in out


def test_retired_totp_seed_cleanup_requires_confirmation(tmp_path, monkeypatch, capsys):
    _patch_wizard_paths(monkeypatch, tmp_path)
    cfg = {"remote": {"totp_secret": "totp-secret-value", "other": True}}
    _feed_input(monkeypatch, ["y"])

    wizard.step_totp(cfg)

    assert "totp_secret" not in (cfg.get("remote") or {})
    assert (cfg.get("remote") or {}).get("other") is True
    out = capsys.readouterr().out
    assert "totp-secret-value" not in out


def test_ttyless_invocation_is_report_only_and_never_prints_secrets(
        tmp_path, monkeypatch, capsys):
    config_dir = _patch_wizard_paths(monkeypatch, tmp_path)
    config_dir.mkdir()
    wizard_config = config_dir / "config.json"
    wizard_config.write_text(json.dumps({
        "github": {"token": "github-secret"},
        "remote": {"totp_secret": "totp-secret"},
        "chain": {"contract": "0x" + "12" * 20, "rpc": "rpc-secret"},
    }), encoding="utf-8")
    legacy = tmp_path / "legacy.json"
    legacy.write_text(json.dumps({"cf_token": "cf-secret", "github_token": "legacy-secret"}),
                      encoding="utf-8")
    _patch_legacy_store(monkeypatch, legacy)
    monkeypatch.setattr(wizard, "detect_state",
                        lambda: {"platform": "testos", "gh": None, "glab": None,
                                 "docker": None})
    monkeypatch.setattr(sys, "stdin", types.SimpleNamespace(isatty=lambda: False))
    _forbid_input(monkeypatch)

    rc = wizard.run_wizard()

    assert rc == 0
    out = capsys.readouterr().out
    assert "non-interactive mode: reporting state only" in out
    for secret in ("github-secret", "totp-secret", "rpc-secret", "cf-secret", "legacy-secret"):
        assert secret not in out
    assert '"github_token": true' in out
    assert '"cloudflare_token": true' in out


def test_provider_token_entry_is_hidden_and_existing_token_is_kept(
        tmp_path, monkeypatch, capsys):
    _patch_wizard_paths(monkeypatch, tmp_path)
    cfg = {}
    token = "github-token-secret"
    _feed_input(monkeypatch, ["2"])
    _feed_getpass(monkeypatch, [token])

    wizard.step_provider_auth({"gh": None}, cfg, "github")

    assert cfg["github"]["token"] == token
    out = capsys.readouterr().out
    assert token not in out

    _feed_input(monkeypatch, ["n"])
    _feed_getpass(monkeypatch, [])
    wizard.step_provider_auth({"gh": None}, cfg, "github")
    assert cfg["github"]["token"] == token


def test_legacy_config_manager_wizard_only_redirects_and_does_not_write(
        tmp_path, monkeypatch, capsys):
    from obfuscator.core.utils import ConfigManager, UI
    monkeypatch.setattr(ConfigManager, "CONFIG_FILE", str(tmp_path / "legacy.json"))
    manager = ConfigManager()

    def fail_prompt(*args, **kwargs):
        raise AssertionError("legacy wizard prompted")

    monkeypatch.setattr(UI, "prompt", staticmethod(fail_prompt))
    manager.run_wizard()

    out = capsys.readouterr().out
    assert "obfuscator init" in out
    assert not (tmp_path / "legacy.json").exists()


def test_ui_secret_prompt_uses_getpass_not_stdin(monkeypatch):
    from obfuscator.core.utils import UI
    monkeypatch.setattr("getpass.getpass", lambda prompt: "hidden-secret")

    class ExplodingStdin:
        def readline(self):
            raise AssertionError("secret input used echoing readline")

    monkeypatch.setattr(sys, "stdin", ExplodingStdin())
    assert UI.prompt("Token: ", secret=True) == "hidden-secret"
