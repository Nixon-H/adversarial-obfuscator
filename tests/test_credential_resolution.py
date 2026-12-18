"""Credential discovery order regression tests.

The build-farm split-brain was a production defect: the in-build farm lane saw
environment tokens while the `build-farm` subcommand read only the legacy file.
These tests pin one shared order across the CI discovery layer and the core
pipeline helpers, without ever printing credential material.
"""
import json
import types

import obfuscator.cibuild.auth as auth


def _clear_github_env(monkeypatch):
    for name in auth.ENV_GITHUB:
        monkeypatch.delenv(name, raising=False)


def _isolate_github_discovery(monkeypatch, tmp_path, stored=None):
    """Make every lower-precedence source deterministic."""
    _clear_github_env(monkeypatch)
    monkeypatch.setattr(auth, "gh_cli_token", lambda: None)
    monkeypatch.setattr(auth, "gh_cli_status", lambda: (False, False, None))
    monkeypatch.setattr(auth, "load_config", lambda: dict(stored or {}))
    legacy = tmp_path / "legacy-builder.json"
    monkeypatch.setattr(auth, "LEGACY_CONFIG_PATH", str(legacy))
    return legacy


def test_github_discovery_explicit_beats_everything(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path,
                              stored={"github": {"token": "stored"}})
    monkeypatch.setenv("GITHUB_TOKEN", "env-token")
    result = auth.discover_github("explicit-token")
    assert result.ok
    assert result.token == "explicit-token"
    assert result.source == "explicit"


def test_github_discovery_env_beats_cli_session_and_stores(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path,
                              stored={"github": {"token": "stored"}})
    monkeypatch.setattr(auth, "gh_cli_token", lambda: "cli-token")
    monkeypatch.setenv("GH_TOKEN", "env-token")
    result = auth.discover_github()
    assert result.token == "env-token"
    assert result.source == "env:GH_TOKEN"


def test_github_discovery_cli_session_beats_stored_config(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path,
                              stored={"github": {"token": "stored"}})
    monkeypatch.setattr(auth, "gh_cli_token", lambda: "cli-token")
    monkeypatch.setattr(auth, "gh_cli_status", lambda: (True, True, "operator"))
    result = auth.discover_github()
    assert result.token == "cli-token"
    assert result.source == "gh-cli"
    assert result.username == "operator"


def test_github_discovery_wizard_store_beats_legacy_flat_fallback(monkeypatch, tmp_path):
    legacy = _isolate_github_discovery(
        monkeypatch, tmp_path, stored={"github": {"token": "wizard-token"}})
    legacy.write_text(json.dumps({"github_token": "legacy-token"}), encoding="utf-8")
    result = auth.discover_github()
    assert result.token == "wizard-token"
    assert result.source == "config"


def test_github_discovery_reads_legacy_flat_store_as_final_fallback(monkeypatch, tmp_path):
    legacy = _isolate_github_discovery(monkeypatch, tmp_path)
    legacy.write_text(json.dumps({"github_token": "legacy-token"}), encoding="utf-8")
    result = auth.discover_github()
    assert result.ok
    assert result.token == "legacy-token"
    assert result.source == "legacy-config"


def test_pipeline_github_farm_token_honors_env(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path)
    monkeypatch.setenv("GITHUB_TOKEN", "env-farm-token")
    from obfuscator.core.pipeline import resolve_github_farm_token
    assert resolve_github_farm_token() == "env-farm-token"


def test_pipeline_github_farm_token_uses_same_discovery(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path,
                              stored={"github": {"token": "wizard-farm-token"}})
    from obfuscator.core.pipeline import resolve_github_farm_token
    assert resolve_github_farm_token() == "wizard-farm-token"


def test_build_farm_lane_delegates_to_shared_resolver():
    import inspect
    import obfuscator.core.pipeline as pipeline
    dispatch_source = inspect.getsource(pipeline.main)
    build_farm_branch = dispatch_source[dispatch_source.find("elif args.command == 'build-farm'"):]
    assert "resolve_github_farm_token()" in build_farm_branch
    assert 'cm.get("github_token")' not in build_farm_branch


def test_cloudflare_resolution_env_store_order(monkeypatch):
    # Operator credentials deliberately have no CLI spelling: they are
    # configured once through the `init` wizard (stored config) or the
    # environment in automation.  This test pins the two surviving tiers --
    # environment wins over the flat store -- and pins that even a namespace
    # carrying legacy cf_token/cf_account attributes is ignored, so the
    # retired per-build flags cannot silently re-enter the resolution order.
    from obfuscator.core.pipeline import resolve_cloudflare_credentials
    for name in ("CLOUDFLARE_API_TOKEN", "CF_API_TOKEN",
                 "CLOUDFLARE_ACCOUNT_ID", "CF_ACCOUNT_ID"):
        monkeypatch.delenv(name, raising=False)
    cfg = {"cf_token": "stored-token", "cf_account": "stored-account"}

    args = types.SimpleNamespace(cf_token="explicit-token", cf_account=None)
    assert resolve_cloudflare_credentials(args, cfg) == ("stored-token", "stored-account")

    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "env-token")
    monkeypatch.setenv("CF_ACCOUNT_ID", "env-account")
    assert resolve_cloudflare_credentials(types.SimpleNamespace(), cfg) == ("env-token", "env-account")

    for name in ("CLOUDFLARE_API_TOKEN", "CF_ACCOUNT_ID"):
        monkeypatch.delenv(name, raising=False)
    assert resolve_cloudflare_credentials(types.SimpleNamespace(), cfg) == ("stored-token", "stored-account")


def test_cloudflare_cli_flags_retired():
    # The per-build --cf-token/--cf-account spellings are retired: `init` is
    # the single configuration entry point.  Pin their absence from the
    # parser so they cannot creep back.
    import obfuscator.core.pipeline as pipeline
    import inspect as _inspect
    src = _inspect.getsource(pipeline)
    assert "add_argument('--cf-token'" not in src
    assert "add_argument('--cf-account'" not in src
    assert 'add_argument("--cf-token"' not in src
    assert 'add_argument("--cf-account"' not in src


def test_cloudflare_deployer_validation_uses_read_only_subdomain_probe(monkeypatch):
    from obfuscator.core.pipeline import CloudflareDeployer
    deployer = CloudflareDeployer("cf-token-secret", "account")
    calls = []

    def fake_req(method, endpoint, data=None):
        calls.append((method, endpoint, data))
        return {"success": True, "result": {"subdomain": None}}

    monkeypatch.setattr(deployer, "_req", fake_req)
    ok, detail = deployer.validate_credentials()
    assert ok
    assert "accepted" in detail
    assert calls == [("GET", "workers/subdomain", None)]


def test_cloudflare_deployer_validation_redacts_provider_error(monkeypatch):
    from obfuscator.core.pipeline import CloudflareDeployer
    token = "cf-token-secret"
    deployer = CloudflareDeployer(token, "account")
    monkeypatch.setattr(deployer, "_req", lambda *args, **kwargs: {
        "success": False,
        "errors": [{"message": "bad token " + token}],
    })
    ok, detail = deployer.validate_credentials()
    assert not ok
    assert token not in detail
    assert "<redacted>" in detail


def test_ci_auth_errors_point_to_init_not_workflow_configuration(monkeypatch, tmp_path):
    _isolate_github_discovery(monkeypatch, tmp_path)
    result = auth.discover_github()
    assert not result.ok
    assert "obfuscator init" in result.error
    assert "obfuscator ci configure" not in result.error

    monkeypatch.setattr(auth, "glab_cli_token", lambda: None)
    monkeypatch.setattr(auth, "glab_cli_status", lambda: (False, False, None))
    monkeypatch.setattr(auth, "load_config", lambda: {})
    result = auth.discover_gitlab()
    assert not result.ok
    assert "obfuscator init" in result.error
    assert "obfuscator ci configure" not in result.error


def test_zero_arg_legacy_trigger_is_redirection_not_credential_probe():
    import inspect
    import obfuscator.core.pipeline as pipeline
    source = inspect.getsource(pipeline.main)
    assert "len(sys.argv) < 2" in source
    zero_arg = source[source.find("len(sys.argv) < 2") - 80:
                      source.find("len(sys.argv) < 2") + 500]
    assert "cm.run_wizard()" in zero_arg
    assert 'cm.get("github_token")' not in zero_arg
    assert 'cm.get("cf_token")' not in zero_arg
