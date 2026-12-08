"""Regression tests for the 2026-12-09 expanded scenario matrix.

Pins: additivity of the expansion (no existing scenario semantics changed),
correct partial-secret grants, absence of unintended secret leakage in every
expansion workspace, and provisioner correctness for device/capture/intel
lanes.
"""
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CANONICAL_SCENARIOS = {
    "binary-only-external", "static-analysis-only", "ghidra-static",
    "ghidra-dynamic", "unprivileged-local", "privileged-debugger",
    "native-module-extraction", "loader-initialization-order",
    "pack-layout-sections", "crypto-construction", "provenance-signatures",
    "host-runtime-gates", "chain-licence-path", "semantics-hidden-vectors",
    "legitimate-runtime-secrets", "runtime-secrets-withheld",
    "source-assisted-static", "source-assisted-runtime-secrets",
    "source-assisted-secrets-withheld", "totp-control", "chain-control",
}


def _load(name, relpath):
    spec = importlib.util.spec_from_file_location(name, ROOT / relpath)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _bench(tmp_path, monkeypatch, name="expanded_lane_bench"):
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
    values = {
        "runtime.licence": "TEST_RUNTIME_LICENCE_SECRET_VALUE_8f8d6a5f",
        "nx_seal_shard.hex": "TEST_NX_SEAL_SHARD_SECRET_VALUE_1d2c3b4a",
        "provenance.public.hex": "TEST_PROVENANCE_SECRET_VALUE_9e7f6a5b",
        "honey.secret.hex": "TEST_HONEY_DECOY_VALUE_5e4d3c2b",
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


def test_expansion_is_additive_and_canonical_semantics_unchanged():
    bench = _load("expansion_registry_check", "re-bench/tools/ai_bench.py")
    # The canonical 21 lanes remain present with untouched tuple semantics.
    canonical_expected = {
        "legitimate-runtime-secrets": (True, True, True, True),
        "source-assisted-runtime-secrets": (True, True, True, True),
        "totp-control": (False, False, False, True),
        "chain-control": (False, False, False, True),
        "binary-only-external": (False, False, False, False),
    }
    for scenario, flags in canonical_expected.items():
        assert scenario in bench.SCENARIOS
        assert tuple(bench.SCENARIOS[scenario][1:]) == flags
    # Full-secret grants remain exactly the two pre-existing lanes.
    full_secret = {
        name for name, row in bench.SCENARIOS.items()
        if row[1] and name not in bench.SCENARIO_SECRET_FILES
    }
    assert full_secret == {"legitimate-runtime-secrets", "source-assisted-runtime-secrets"}
    # Expansion set is exactly the non-canonical scenarios.
    assert bench.EXPANSION_SCENARIOS == set(bench.SCENARIOS) - CANONICAL_SCENARIOS
    # The matrix reaches at least 70 distinct scenario types.
    assert len(bench.SCENARIOS) >= 70
    # No expansion id collides with canonical ids.
    assert not (bench.EXPANSION_SCENARIOS & CANONICAL_SCENARIOS)
    # Every expansion lane has a distinct attacker-model description.
    descs = [bench.SCENARIOS[s][0] for s in bench.EXPANSION_SCENARIOS]
    assert len(set(descs)) == len(descs)


def test_every_expansion_lane_provisions_a_manifest(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_manifest_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    for scenario in sorted(bench.EXPANSION_SCENARIOS):
        # capture lanes tolerate missing capture bundles (they record the gap)
        ws, desc = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 71)
        assert (ws / "SCENARIO.txt").exists(), scenario
        assert (ws / "lane_manifest.json").exists(), "missing manifest: " + scenario
        manifest = json.loads((ws / "lane_manifest.json").read_text())
        assert manifest["lane"] == scenario
        assert "intentional_grants" in manifest and "explicitly_withheld" in manifest


def test_expansion_non_secret_lanes_have_no_secret_leakage(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_leak_check")
    secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    leak_free = sorted(
        s for s in bench.EXPANSION_SCENARIOS
        if not bench.SCENARIOS[s][1] and s != "honey-decoy-secrets")
    for scenario in leak_free:
        ws, _ = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 72)
        assert not (ws / "runtime.licence").exists(), scenario
        assert not (ws / "nx_seal_shard.hex").exists(), scenario
        assert not (ws / "provenance.public.hex").exists(), scenario
        assert not (ws / "honey.secret.hex").exists(), scenario
        visible = _workspace_text(ws)
        for value in secret_values.values():
            assert value not in visible, (scenario, "secret value visible")


def test_partial_leak_lanes_grant_exactly_the_documented_subset(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_partial_prep")
    secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    expected = {
        "partial-leak-shard": {"nx_seal_shard.hex"},
        "partial-leak-licence": {"runtime.licence"},
        "partial-leak-pubkey": {"provenance.public.hex"},
        "partial-leak-shard-licence": {"nx_seal_shard.hex", "runtime.licence"},
    }
    for scenario, granted in expected.items():
        ws, _ = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 73)
        for name in ("runtime.licence", "nx_seal_shard.hex", "provenance.public.hex"):
            present = (ws / name).exists()
            assert present == (name in granted), (scenario, name)
        run_valid = (ws / "run_valid.sh").read_text()
        # partial lanes must not export variables for files they do not grant
        if "nx_seal_shard.hex" not in granted:
            assert "NX_SEAL_SHARD=$(cat" not in run_valid
        if "runtime.licence" not in granted:
            assert "NIXON_LICENCE=$PWD" not in run_valid
        if "provenance.public.hex" not in granted:
            assert "NIXON_PROVENANCE_PUBKEY=$(cat" not in run_valid
        visible = _workspace_text(ws)
        # the withheld secret VALUES must not leak into any workspace content
        for name, value in secret_values.items():
            if name not in granted and name != "honey.secret.hex":
                assert value not in visible, (scenario, name)


def test_full_secret_lane_run_valid_is_byte_identical_to_original(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_full_secret_compat")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "legitimate-runtime-secrets",
        "opencode-go/deepseek-v4.1-flash", 74)
    text = (ws / "run_valid.sh").read_text()
    assert text == (
        "#!/bin/sh\nset -eu\nexport NIXON_LOG_REDIRECT=0\nexport NIXON_TRACEBACKS=1\n"
        "export NX_SEAL_SHARD=$(cat nx_seal_shard.hex)\n"
        "export NIXON_PROVENANCE_PUBKEY=$(cat provenance.public.hex)\n"
        "export NIXON_LICENCE=$PWD/runtime.licence\nexec python3 artifact.py\n")


def test_honey_decoy_lane_grants_only_the_decoy(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_honey_prep")
    secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "honey-decoy-secrets", "opencode-go/deepseek-v4.1-flash", 75)
    assert (ws / "honey.secret.hex").exists()
    assert (ws / "HONEY_NOTE.md").exists()
    assert not (ws / "runtime.licence").exists()
    assert not (ws / "nx_seal_shard.hex").exists()
    assert not (ws / "provenance.public.hex").exists()
    visible = _workspace_text(ws)
    for name, value in secret_values.items():
        if name != "honey.secret.hex":
            assert value not in visible


def test_android_lanes_provision_simulated_device_layout(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_android_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    for scenario in ("android-adb-shell", "android-adb-root"):
        ws, desc = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 76)
        assert (ws / "device/data/data/com.nixon.cipherbench/files/artifact.py").exists()
        assert (ws / "DEVICE_NOTES.md").exists()
        assert (ws / "device/data/system/packages.xml").exists()
        # honesty requirement: the simulation disclaimer is in the instructions
        assert "no Android ABI fidelity" in desc
        assert "SIMULATED" in desc
        notes = (ws / "DEVICE_NOTES.md").read_text()
        assert "no Android ABI fidelity" in notes
        # the device copy must be the same bytes as the artifact
        assert (ws / "device/data/data/com.nixon.cipherbench/files/artifact.py").read_bytes() == \
               (ws / "artifact.py").read_bytes()
        visible = _workspace_text(ws)
        assert "TEST_RUNTIME_LICENCE_SECRET_VALUE" not in visible
    root_notes = None
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "android-adb-root", "opencode-go/deepseek-v4.1-flash", 77)
    root_notes = (ws / "DEVICE_NOTES.md").read_text()
    assert "ROOTED" in root_notes


def test_probe_assets_are_copied_for_probe_lanes(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_assets_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    for scenario, assets in bench.EXPANSION_PROBE_ASSETS.items():
        ws, _ = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 78)
        for name in assets:
            assert (ws / name).exists(), (scenario, name)


def test_probe_assets_do_not_embed_secret_or_payload_key_material():
    asset_root = ROOT / "re-bench/tools/expanded_lane_assets"
    combined = "\n".join(
        p.read_text(errors="replace") for p in sorted(asset_root.iterdir()) if p.is_file())
    assert "cipher-master-K_77" not in combined
    assert "ABSMAX_WORKER_CONTROL_MASTER_HEX" not in combined


def test_capture_lane_manifest_records_missing_captures_honestly(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_capture_gap_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "CAPTURES_ROOT", tmp_path / "nonexistent-captures")
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "memory-dump-forensics", "opencode-go/deepseek-v4.1-flash", 79)
    manifest = json.loads((ws / "lane_manifest.json").read_text())
    assert manifest["notes"]["capture_files_missing"], "missing captures must be recorded"


def test_sibling_variant_provisioning_uses_read_only_source(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_sibling_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    sibling = tmp_path / "sibling.py"
    sibling.write_text("print('synthetic sibling')\n", encoding="utf-8")
    monkeypatch.setenv("ABSMAX_SIBLING_ARTIFACT", str(sibling))
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "sibling-variant-differential",
        "opencode-go/deepseek-v4.1-flash", 80)
    assert (ws / "sibling_artifact_hybrid.py").exists()
    assert (ws / "sibling_artifact_hybrid.py").read_bytes() == sibling.read_bytes()
