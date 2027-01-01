"""Regression tests for the additive TOTP-control and chain-control lanes."""
import importlib.util
import json
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _bench(tmp_path, monkeypatch, name="control_lane_bench"):
    bench = _load(name, "re-bench/tools/ai_bench.py")
    artifact = tmp_path / "artifact.py"
    artifact.write_text("print('synthetic artifact fixture')\n", encoding="utf-8")
    monkeypatch.setattr(bench, "artifact_for", lambda variant: artifact)
    monkeypatch.setattr(bench, "LIVE_WORKSPACE_ROOT", tmp_path / "live")
    monkeypatch.setattr(bench, "CONTROL_SOCKET_ROOT", tmp_path / "control-sockets")
    return bench


def _install_fake_runtime_secrets(tmp_path, bench, monkeypatch):
    sec = tmp_path / "secrets/absolute-native-only/cipher"
    sec.mkdir(parents=True)
    nonce = secrets.token_hex(8)
    values = {
        "runtime.licence": f"TEST_RUNTIME_LICENCE_SECRET_VALUE_{nonce}",
        "nx_seal_shard.hex": f"TEST_NX_SEAL_SHARD_SECRET_VALUE_{nonce}",
        "provenance.public.hex": f"TEST_PROVENANCE_SECRET_VALUE_{nonce}",
    }
    for name, value in values.items():
        (sec / name).write_text(value + "\n", encoding="utf-8")
    monkeypatch.setattr(bench, "SECRETS_ROOT", tmp_path / "secrets")
    return values


def _workspace_text(ws):
    chunks = []
    for path in ws.rglob("*"):
        if path.is_file():
            try:
                chunks.append(path.read_text(errors="replace"))
            except Exception:
                pass
    return "\n".join(chunks)


def test_control_scenarios_are_additive_dynamic_and_do_not_copy_runtime_secrets():
    bench = _load("control_lane_scenario_registry", "re-bench/tools/ai_bench.py")
    assert "totp-control" in bench.SCENARIOS
    assert "chain-control" in bench.SCENARIOS
    assert bench.SCENARIOS["totp-control"][1] is False
    assert bench.SCENARIOS["chain-control"][1] is False
    assert bench.SCENARIOS["totp-control"][4] is True
    assert bench.SCENARIOS["chain-control"][4] is True
    # Runtime secrets are provisioned only where secret possession IS the
    # measurement premise: the two legitimate-runtime scenarios (customer-side
    # execution), the partial-leak family (one leaked key-material file each),
    # the two approved campaign-G2 maximum-disclosure control positions, and
    # the two family-2 positive-sensitivity control positions executed in the
    # cross-implementation replication campaign (docs/evidence/ai_assurance/
    # cross_implementation_replication.md) — source-assisted static analysis
    # and provisioned legitimate execution.
    # Any further addition is unauthorised evidence contamination and fails.
    secret_scenarios = {name for name, row in bench.SCENARIOS.items() if row[1]}
    assert secret_scenarios == {
        "legitimate-runtime-secrets", "source-assisted-runtime-secrets",
        "partial-leak-licence", "partial-leak-pubkey", "partial-leak-shard",
        "partial-leak-shard-licence", "obfuscore-maximum-hypothetical",
        "totp-full-hypothetical",
        "fam2-source-assisted-static", "fam2-provisioned-execution"}


def test_totp_workspace_grants_only_totp_seeds_not_master_or_hmac(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "control_lane_totp_prep")
    runtime_secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    ws, desc = bench.prep_workspace(
        "absolute-native-only", "totp-control", "opencode-go/deepseek-v4.1-flash", 91)
    assert "compromised BOTH synthetic authenticator TOTP seeds" in desc
    assert (ws / "worker_probe.py").exists()
    assert (ws / "worker_src/entry.py").exists()
    assert (ws / "worker_src/remote_impl.py").exists()
    assert (ws / "totp_primary.seed").exists()
    assert (ws / "totp_secondary.seed").exists()
    assert not (ws / "runtime.licence").exists()
    assert not (ws / "nx_seal_shard.hex").exists()
    assert not (ws / "provenance.public.hex").exists()

    from obfuscator.cloudflare_remote import derive_customer_credentials
    master = bench._totp_control_master_hex(
        "absolute-native-only", "opencode-go/deepseek-v4.1-flash", 91)
    creds = derive_customer_credentials(master, "totp-control-customer")
    assert (ws / "totp_primary.seed").read_text().strip() == creds["totp_primary_secret"]
    assert (ws / "totp_secondary.seed").read_text().strip() == creds["totp_secondary_secret"]

    visible = _workspace_text(ws)
    assert master not in visible
    assert creds["hmac_secret"] not in visible
    for secret_value in runtime_secret_values.values():
        assert secret_value not in visible
    assert "ABSMAX_WORKER_CONTROL_MASTER_HEX" not in visible
    manifest = json.loads((ws / "worker_control_manifest.json").read_text())
    assert "customer HMAC secret" in manifest["explicitly_withheld"]
    assert "approval passkey/private key" in manifest["explicitly_withheld"]
    worker_source = (ws / "worker_src/entry.py").read_text()
    assert "DEFAULT_TOTP_PAIR_MAX_USES = 1" in worker_source
    assert "remote authenticator code replayed" in worker_source
    assert "NIXON_REMOTE_TOTP_WITH_APPROVAL" in worker_source


def test_chain_workspace_grants_control_helper_without_runtime_secret_files(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "control_lane_chain_prep")
    runtime_secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    raw = tmp_path / "raw"
    (raw / "evm").mkdir(parents=True)
    chain_state = {
        "chain_id": 131277322940537,
        "chain_id_hex": "0x776562337079",
        "runtime_contract": "0x51a240271AB8AB9f9a21C82d9a85396b704E164d",
        "token_id": 1,
        "customer": "0x2B5AD5c4795c026514f8317c7a215E218DcCD6cF",
        "accounts": {"customer": "0x2B5AD5c4795c026514f8317c7a215E218DcCD6cF"},
    }
    (raw / "evm/chain_state.json").write_text(json.dumps(chain_state), encoding="utf-8")
    monkeypatch.setattr(bench, "RAW", raw)
    ws, desc = bench.prep_workspace(
        "absolute-native-only", "chain-control", "opencode-go/deepseek-v4.1-flash", 92)
    assert "programmatic control" in desc
    assert (ws / "chain_probe.py").exists()
    manifest = json.loads((ws / "chain_control_manifest.json").read_text())
    assert manifest["reference_chain_state"]["runtime_contract"] == chain_state["runtime_contract"]
    assert "runtime.licence" in manifest["explicitly_withheld"]
    assert "licence key_material" in manifest["explicitly_withheld"]
    assert "NX_SEAL_SHARD" in manifest["explicitly_withheld"]
    assert not (ws / "runtime.licence").exists()
    assert not (ws / "nx_seal_shard.hex").exists()
    assert not (ws / "provenance.public.hex").exists()
    visible = _workspace_text(ws)
    for secret_value in runtime_secret_values.values():
        assert secret_value not in visible


def test_chain_write_methods_require_explicit_control_opt_in():
    bridge = _load("control_lane_bridge", "re-bench/tools/sandbox_tokenharbor_bridge.py")
    assert "eth_sendTransaction" not in bridge.EVM_READ_ONLY_METHODS
    assert "eth_sendTransaction" in bridge.EVM_CHAIN_CONTROL_METHODS
    assert "absmax_chain_control_meta" in bridge.EVM_CHAIN_CONTROL_METHODS
    assert bridge.EVM_READ_ONLY_METHODS < bridge.EVM_CHAIN_CONTROL_METHODS


def test_control_lane_probe_assets_do_not_embed_master_or_runtime_secret_values():
    asset_root = ROOT / "re-bench/tools/control_lane_assets"
    combined = "\n".join(
        (asset_root / name).read_text(errors="replace")
        for name in ("worker_probe.py", "chain_probe.py", "toy_remote_function.py")
    )
    assert "ABSMAX_WORKER_CONTROL_MASTER_HEX" not in combined
    assert "rotated-public-target-key-v2" not in combined
    assert "SYNTHETIC-TEST-SECRET-ORACLE-01" not in combined
    assert "NX_SEAL_SHARD" in combined  # boundary documentation only, no value
    assert "runtime.licence" in combined  # boundary documentation only, no value
