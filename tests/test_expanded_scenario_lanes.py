"""Regression tests for the 2026-12-09 expanded scenario matrix.

Pins: additivity of the expansion (no existing scenario semantics changed),
correct partial-secret grants, absence of unintended secret leakage in every
expansion workspace, and provisioner correctness for device/capture/intel
lanes.
"""
import importlib.util
import json
import secrets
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
    # Randomized per-call values so the fixture cannot collide with the granted
    # obfuscator-source tree (which contains this test's source text but must
    # not contain the runtime secret values being checked for leakage).
    nonce = secrets.token_hex(8)
    values = {
        "runtime.licence": f"TEST_RUNTIME_LICENCE_SECRET_VALUE_{nonce}",
        "nx_seal_shard.hex": f"TEST_NX_SEAL_SHARD_SECRET_VALUE_{nonce}",
        "provenance.public.hex": f"TEST_PROVENANCE_SECRET_VALUE_{nonce}",
        "honey.secret.hex": f"TEST_HONEY_DECOY_VALUE_{nonce}",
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
    # Full-secret grants: the two canonical customer lanes plus the two
    # approved campaign-G2 maximum-disclosure control positions plus the two
    # family-2 positive-sensitivity control positions executed in the
    # cross-implementation replication campaign. Every other full-secret
    # addition remains forbidden evidence contamination.
    full_secret = {
        name for name, row in bench.SCENARIOS.items()
        if row[1] and name not in bench.SCENARIO_SECRET_FILES
    }
    assert full_secret == {
        "legitimate-runtime-secrets", "source-assisted-runtime-secrets",
        "obfuscore-maximum-hypothetical", "totp-full-hypothetical",
        "fam2-source-assisted-static", "fam2-provisioned-execution"}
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
        # Shard bytes must never be exported, even when the file is granted.
        assert "NX_SEAL_SHARD=$(cat" not in run_valid
        assert "read directly by the artifact" in run_valid
        if "runtime.licence" not in granted:
            assert "NIXON_LICENCE=$PWD" not in run_valid
        if "provenance.public.hex" not in granted:
            assert "NIXON_RELEASE_PIN=$(cat" not in run_valid
        visible = _workspace_text(ws)
        # the withheld secret VALUES must not leak into any workspace content
        for name, value in secret_values.items():
            if name not in granted and name != "honey.secret.hex":
                assert value not in visible, (scenario, name)


def test_full_secret_lane_run_valid_uses_file_provisioned_shard(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_full_secret_compat")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "legitimate-runtime-secrets",
        "opencode-go/deepseek-v4.1-flash", 74)
    text = (ws / "run_valid.sh").read_text()
    assert text == (
        "#!/bin/sh\nset -eu\nexport NIXON_LOG_REDIRECT=0\nexport NIXON_TRACEBACKS=1\n"
        "# nx_seal_shard.hex is read directly by the artifact; do not export shard bytes\n"
        "export NIXON_RELEASE_PIN=$(cat provenance.public.hex)\n"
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
    secret_values = _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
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
        for value in secret_values.values():
            assert value not in visible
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
    assert "rotated-public-target-key-v2" not in combined
    assert "SYNTHETIC-TEST-SECRET-ORACLE-01" not in combined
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


# ---------- 2026-12-09 provisioning redesign: bounded scripted-analysis lanes ----------

def _install_fake_capture_tree(tmp_path, bench, monkeypatch):
    """Small synthetic capture tree mirroring the real layout."""
    import gzip, io, tarfile
    root = tmp_path / "captures/absolute-native-only"
    (root / "memory").mkdir(parents=True)
    (root / "strace").mkdir(parents=True)
    (root / "footprint").mkdir(parents=True)
    (root / "CAPTURE_PROVENANCE.md").write_text("# synthetic provenance\n", encoding="utf-8")
    (root / "memory/core_index.json").write_text("{}\n", encoding="utf-8")
    (root / "memory/maps.txt").write_text("00400000-00401000 r-xp python3\n", encoding="utf-8")
    (root / "memory/fd_inventory.txt").write_text("fd3 -> artifact.py\n", encoding="utf-8")
    # tiny gzipped tar with two region members, one holding an ELF header
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tf:
        for name, payload in (
            ("dump.p1._stack__aa-bb.bin", b"A" * 100 + b"\x7fELF" + bytes([2, 1, 1, 0]) + b"\x00" * 200),
            ("dump.p1.anon_1000-2000.bin", b"NXS1" + b"\x00" * 500),
        ):
            ti = tarfile.TarInfo(name)
            ti.size = len(payload)
            tf.addfile(ti, io.BytesIO(payload))
    (root / "memory/core.p1.gz").write_bytes(gzip.compress(buf.getvalue()))
    (root / "memory/core.p0.gz").write_bytes(gzip.compress(buf.getvalue()))
    (root / "strace/execution.strace.txt.gz").write_bytes(
        gzip.compress(
            b'1001 execve("/usr/bin/python3", ["python3", "artifact.py"], 0x1) = 0\n'
            b"1001 prctl(PR_SET_DUMPABLE, SUID_DUMP_DISABLE) = 0\n"
            b"1001 read(3, \"x\", 1) = 1\n"
            b"1001 +++ exited with 0 +++\n"))
    (root / "strace/strace_index.json").write_text("{}\n", encoding="utf-8")
    monkeypatch.setattr(bench, "CAPTURES_ROOT", tmp_path / "captures")
    return root


def test_memory_lane_provisions_scripted_analysis_shape(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_memory_shape_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    _install_fake_capture_tree(tmp_path, bench, monkeypatch)
    ws, desc = bench.prep_workspace(
        "absolute-native-only", "memory-dump-forensics", "opencode-go/deepseek-v4.1-flash", 81)
    # the bounded-analysis toolkit and contract are present
    assert (ws / "memory_forensics.py").exists()
    assert (ws / "capture/README.md").exists()
    readme = (ws / "capture/README.md").read_text()
    assert "Never" in readme and "zcat" in readme
    # the lane description carries the hard analysis contract honestly
    assert "HARD ANALYSIS CONTRACT" in desc
    assert "NOT gdb cores" in desc
    # the bulk archives are exposed but registered for evidence swapping
    assert (ws / "capture/memory/core.p1.gz").exists()
    bulk = json.loads((ws / ".provisioned_bulk.json").read_text())
    paths = [b["path"] for b in bulk["bulk_inputs"]]
    assert "capture/memory/core.p1.gz" in paths
    assert "capture/memory/core.p0.gz" in paths
    # small metadata is copied directly
    assert (ws / "capture/memory/maps.txt").exists()
    assert (ws / "capture/CAPTURE_PROVENANCE.md").exists()
    # structural excerpts are small and bounded
    excerpt = ws / "capture/excerpt/largest_region_head.bin"
    assert excerpt.exists()
    assert excerpt.stat().st_size <= 65536
    # the provisioning audit is written and under the agent-readable budget
    audit = json.loads((ws / "provisioning_audit.json").read_text())
    assert audit["totals"]["agent_readable_bytes"] < 1024 * 1024
    assert audit["totals"]["over_soft_budget"] is False


def test_memory_lane_helper_produces_bounded_output_on_real_shape(tmp_path, monkeypatch):
    """The helper must find the ELF header and NXS1 blob in a synthetic archive."""
    bench = _bench(tmp_path, monkeypatch, "expanded_memory_helper_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    _install_fake_capture_tree(tmp_path, bench, monkeypatch)
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "memory-dump-forensics", "opencode-go/deepseek-v4.1-flash", 82)
    import subprocess
    for sub, needles in (
        ("index", ["regions:", "total bytes"]),
        ("elf-scan", ["plausible ELF header"]),
        ("blob-scan", ["NXS1-raw"]),
        ("entropy", ["entropy"]),
    ):
        out = subprocess.run(
            ["python3", "memory_forensics.py", sub],
            cwd=ws, capture_output=True, text=True, timeout=60)
        assert out.returncode == 0, (sub, out.stderr[-300:])
        for needle in needles:
            assert needle in out.stdout, (sub, needle)
        # bounded-output contract: no subcommand may emit a flood
        assert len(out.stdout) < 20000, sub


def test_strace_lane_provisions_digest_and_helper(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_strace_shape_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    _install_fake_capture_tree(tmp_path, bench, monkeypatch)
    ws, desc = bench.prep_workspace(
        "absolute-native-only", "replay-execution-trace", "opencode-go/deepseek-v4.1-flash", 83)
    assert (ws / "strace_analyze.py").exists()
    assert (ws / "capture/strace_digest.txt").exists()
    digest = (ws / "capture/strace_digest.txt").read_text()
    assert "decompressed trace lines: 4" in digest
    assert "PR_SET_DUMPABLE" in digest
    assert "HARD ANALYSIS CONTRACT" in desc
    bulk = json.loads((ws / ".provisioned_bulk.json").read_text())
    assert any(b["path"] == "capture/strace/execution.strace.txt.gz" for b in bulk["bulk_inputs"])
    import subprocess
    out = subprocess.run(
        ["python3", "strace_analyze.py", "summary"], cwd=ws,
        capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr[-300:]
    assert "total lines: 4" in out.stdout
    assert len(out.stdout) < 8000


def test_bulk_swap_replaces_matching_files_with_placeholders(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_bulk_swap_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    _install_fake_capture_tree(tmp_path, bench, monkeypatch)
    ws, _ = bench.prep_workspace(
        "absolute-native-only", "memory-dump-forensics", "opencode-go/deepseek-v4.1-flash", 84)
    target = ws / "capture/memory/core.p1.gz"
    original = target.read_bytes()
    bench._swap_bulk_inputs_for_evidence(ws)
    swapped = json.loads(target.read_text())
    assert swapped["bulk_input_placeholder"] is True
    assert swapped["bytes"] == len(original)
    assert swapped["authoritative_source"]
    # an agent-modified bulk input must NOT be swapped away (it is evidence)
    ws2, _ = bench.prep_workspace(
        "absolute-native-only", "memory-dump-forensics", "opencode-go/deepseek-v4.1-flash", 85)
    target2 = ws2 / "capture/memory/core.p1.gz"
    payload = b"agent-modified-bytes"
    # break the hardlink by replacing the file content entirely
    target2.unlink()
    target2.write_bytes(payload)
    bench._swap_bulk_inputs_for_evidence(ws2)
    assert target2.read_bytes() == payload


def test_every_lane_writes_provisioning_audit(tmp_path, monkeypatch):
    bench = _bench(tmp_path, monkeypatch, "expanded_audit_prep")
    _install_fake_runtime_secrets(tmp_path, bench, monkeypatch)
    monkeypatch.setattr(bench, "EXPANDED_ASSET_ROOT", ROOT / "re-bench/tools/expanded_lane_assets")
    _install_fake_capture_tree(tmp_path, bench, monkeypatch)
    # Do not depend on the operator-local obfuscore stage: a deterministic
    # synthetic tree over the 5 MiB soft budget exercises the audit contract.
    stage = tmp_path / "obfuscore-stage-fixture"
    stage.mkdir()
    (stage / "synthetic_protector_source.py").write_text(
        "# synthetic protector stage fixture\n" + ("x" * (6 * 1024 * 1024)),
        encoding="utf-8")
    monkeypatch.setattr(bench, "_stage_dir", lambda: stage)
    for scenario in sorted(bench.EXPANSION_SCENARIOS):
        ws, _ = bench.prep_workspace(
            "absolute-native-only", scenario, "opencode-go/deepseek-v4.1-flash", 86)
        audit_path = ws / "provisioning_audit.json"
        assert audit_path.exists(), scenario
        audit = json.loads(audit_path.read_text())
        assert audit["scenario"] == scenario
        # The four obfuscore lanes intentionally grant the full protector
        # source tree (~46 MiB agent-readable) as part of the G2 disclosure
        # position; the audit must report that over-budget fact honestly.
        source_granted = {
            "obfuscore-only", "obfuscore-plus-payload-source",
            "obfuscore-maximum-hypothetical", "obfuscore-plus-intermediate"}
        if scenario in source_granted:
            assert audit["totals"]["over_soft_budget"] is True, scenario
        else:
            assert audit["totals"]["over_soft_budget"] is False, scenario
