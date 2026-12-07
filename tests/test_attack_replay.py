"""
test_attack_replay.py

Tests for Attack Replay and Verification.

Test coverage:
- Positive tests verify attack capture, replay, result comparison
- Negative tests verify empty captures, missing traces, edge cases
"""
import os
import sys
import tempfile


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestAttackCapture:
    """
    TestAttackCapture
    
    Positive test cases for attackcapture.
    """
    def test_attack_capture_dataclass(self):
        from scripts.attack_replay.capture import AttackCapture
        cap = AttackCapture(
            attack_id="test-001",
            attack_type="angr",
            capture_time="2024-01-01T00:00:00+00:00",
            binary_hash="a" * 64,
            source_hash="b" * 64,
            build_id="build_123",
            results={"cfg_recovered": True, "num_functions_found": 10},
            debug_trace="trace data",
            metadata={"env": "test"},
            capture_version="1.0.0",
        )
        assert cap.attack_id == "test-001"
        assert cap.attack_type == "angr"
        assert cap.results["cfg_recovered"] is True
        assert cap.debug_trace == "trace data"
        d = cap.to_dict()
        assert d["attack_id"] == "test-001"
        restored = AttackCapture.from_dict(d)
        assert restored.attack_id == cap.attack_id
        assert restored.attack_type == cap.attack_type

    def test_replay_result_dataclass(self):
        from scripts.attack_replay.replay import ReplayResult
        rr = ReplayResult(
            attack_id="test-001",
            attack_type="angr",
            original_results={"a": 1},
            replayed_results={"a": 1},
            match=True,
            similarity_score=1.0,
            delta={},
            replayed_at="2024-01-01T00:00:00+00:00",
        )
        assert rr.match is True
        assert rr.similarity_score == 1.0
        d = rr.to_dict()
        assert d["attack_id"] == "test-001"

    def test_capture_store_init(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            store = AttackCaptureStore(tmp)
            assert store.count() == 0
            assert os.path.exists(os.path.join(tmp, "captures"))

    def test_capture_and_load(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = os.path.join(tmp, "test.bin")
            src_path = os.path.join(tmp, "test.py")
            with open(bin_path, "w") as f:
                f.write("binary")
            with open(src_path, "w") as f:
                f.write("source")
            store = AttackCaptureStore(tmp)
            cap = store.capture(
                attack_type="angr",
                results={"cfg_recovered": True, "num_functions_found": 5},
                binary_path=bin_path,
                source_path=src_path,
            )
            assert store.count() == 1
            loaded = store.load(cap.attack_id)
            assert loaded is not None
            assert loaded.attack_type == "angr"
            assert loaded.results["cfg_recovered"] is True
            assert loaded.binary_hash == store.load(cap.attack_id).binary_hash

    def test_capture_list(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = os.path.join(tmp, "test.bin")
            src_path = os.path.join(tmp, "test.py")
            with open(bin_path, "w") as f:
                f.write("binary")
            with open(src_path, "w") as f:
                f.write("source")
            store = AttackCaptureStore(tmp)
            store.capture("angr", {"a": 1}, bin_path, src_path)
            store.capture("ghidra", {"b": 2}, bin_path, src_path)
            store.capture("angr", {"c": 3}, bin_path, src_path)
            all_caps = store.list_captures()
            assert len(all_caps) == 3
            angr_caps = store.list_captures(attack_type="angr")
            assert len(angr_caps) == 2
            ghidra_caps = store.list_captures(attack_type="ghidra")
            assert len(ghidra_caps) == 1


class TestComparator:
    """
    TestComparator
    
    Positive test cases for comparator.
    """
    def test_compare_results_exact(self):
        from scripts.attack_replay.comparator import compare_results
        original = {"status": "completed", "score": 0.85, "count": 10}
        replayed = {"status": "completed", "score": 0.85, "count": 10}
        match, similarity, deltas = compare_results(original, replayed)
        assert match is True
        assert similarity == 1.0
        assert deltas == []

    def test_compare_results_fuzzy(self):
        from scripts.attack_replay.comparator import compare_results
        original = {"score": 0.85}
        replayed = {"score": 0.86}
        match, similarity, deltas = compare_results(original, replayed, tolerance=0.1)
        assert match is True
        assert 0.9 <= similarity <= 1.0

    def test_compare_mismatch(self):
        from scripts.attack_replay.comparator import compare_results
        original = {"status": "completed", "score": 0.9, "count": 10}
        replayed = {"status": "failed", "score": 0.2, "count": 0}
        match, similarity, deltas = compare_results(original, replayed)
        assert match is False
        assert similarity < 0.5
        assert len(deltas) > 0

    def test_fuzzy_match(self):
        from scripts.attack_replay.comparator import fuzzy_match
        assert fuzzy_match(1.0, 1.05, tolerance=0.1) is True
        assert fuzzy_match(1.0, 1.2, tolerance=0.1) is False
        assert fuzzy_match("hello", "hallo", tolerance=0.3) is True
        assert fuzzy_match("hello", "world", tolerance=0.3) is False
        assert fuzzy_match(True, True) is True
        assert fuzzy_match(True, False) is False
        assert fuzzy_match([1, 2, 3], [1, 2, 3]) is True
        assert fuzzy_match([1, 2, 3], [1, 2, 4]) is False


class TestHistory:
    """
    TestHistory
    
    Positive test cases for history.
    """
    def test_history_add(self):
        from scripts.attack_replay.history import AttackHistory
        with tempfile.TemporaryDirectory() as tmp:
            history = AttackHistory(tmp)
            assert history.get_statistics()["total_entries"] == 0
            history.add_entry("angr", {"score": 0.8}, match=True, similarity_score=0.95)
            assert history.get_statistics()["total_entries"] == 1

    def test_history_trend(self):
        from scripts.attack_replay.history import AttackHistory
        with tempfile.TemporaryDirectory() as tmp:
            history = AttackHistory(tmp)
            history.add_entry("angr", {"score": 0.8}, match=True)
            history.add_entry("angr", {"score": 0.85}, match=True)
            history.add_entry("angr", {"score": 0.9}, match=True)
            trend = history.get_trend("angr", "score")
            assert len(trend) == 3
            assert trend[0]["value"] == 0.8
            assert trend[2]["value"] == 0.9

    def test_history_regression(self):
        from scripts.attack_replay.history import AttackHistory
        with tempfile.TemporaryDirectory() as tmp:
            history = AttackHistory(tmp)
            for i in range(10):
                history.add_entry("angr", {"score": 0.9}, match=True)
            for i in range(5):
                history.add_entry("angr", {"score": 0.3}, match=False)
            report = history.get_regression_report(window_size=5)
            assert report["regression_detected"] is True

    def test_history_statistics(self):
        from scripts.attack_replay.history import AttackHistory
        with tempfile.TemporaryDirectory() as tmp:
            history = AttackHistory(tmp)
            history.add_entry("angr", {"score": 0.9}, match=True)
            history.add_entry("ghidra", {"score": 0.8}, match=False)
            stats = history.get_statistics()
            assert stats["total_entries"] == 2
            assert "angr" in stats["attack_types"]
            assert "ghidra" in stats["attack_types"]


class TestNegative:
    """
    TestNegative
    
    Negative test cases — exercises error handling and edge cases for negative.
    """
    def test_empty_store(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            store = AttackCaptureStore(tmp)
            assert store.count() == 0
            assert store.list_captures() == []
            assert store.list_captures(attack_type="angr") == []

    def test_missing_capture(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            store = AttackCaptureStore(tmp)
            loaded = store.load("nonexistent-id")
            assert loaded is None
            deleted = store.delete("nonexistent-id")
            assert deleted is False


class TestReplay:
    """
    TestReplay
    
    Positive test cases for replay.
    """
    def test_replay_result_creation(self):
        from scripts.attack_replay.replay import ReplayResult
        rr = ReplayResult(
            attack_id="id1",
            attack_type="symbolic",
            original_results={"constraints_solved": 5},
            replayed_results={"constraints_solved": 5},
            match=True,
            similarity_score=1.0,
            delta={},
            replayed_at="2024-01-01T00:00:00Z",
        )
        assert rr.match
        d = rr.to_dict()
        assert d["match"] is True

    def test_capture_store_to_dict(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            store = AttackCaptureStore(tmp)
            d = store.to_dict()
            assert d["total_captures"] == 0
            assert d["store_dir"] == tmp

    def test_capture_delete(self):
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            bin_path = os.path.join(tmp, "test.bin")
            src_path = os.path.join(tmp, "test.py")
            with open(bin_path, "w") as f:
                f.write("binary")
            with open(src_path, "w") as f:
                f.write("source")
            store = AttackCaptureStore(tmp)
            cap = store.capture("angr", {"a": 1}, bin_path, src_path)
            assert store.count() == 1
            assert store.delete(cap.attack_id) is True
            assert store.count() == 0

    def test_capture_no_files(self):
        """LA-1400: empty paths are the legitimate no-artifact shape;
        nonexistent paths are invalid evidence and must be refused."""
        import pytest as _pytest
        from scripts.attack_replay.capture import AttackCaptureStore
        with tempfile.TemporaryDirectory() as tmp:
            store = AttackCaptureStore(tmp)
            cap = store.capture(
                attack_type="angr",
                results={"status": "completed"},
                binary_path="",
                source_path="",
            )
            assert cap.binary_hash == ""
            assert cap.source_hash == ""
            # the decisive direction: nonexistent is not empty
            with _pytest.raises(ValueError, match="does not exist"):
                store.capture(
                    attack_type="angr",
                    results={"status": "completed"},
                    binary_path="/nonexistent",
                    source_path="/nonexistent",
                )


# ── LA-1401: real-tool end-to-end evidence ───────────────────────────────
#
# Everything above this line exercises dataclasses, storage and comparison
# logic in isolation.  None of it ever ran an attack tool, so the central
# behavior named by the feature -- capture a REAL attack measurement and
# replay it against a later artifact -- was untested, and the Ghidra lane
# was in fact broken end to end (uncompilable script, unresolvable script
# path, fail-open zeroed metrics) while every test passed.  The tests below
# execute the real lane against real compiled targets.

import shutil  # noqa: E402
import subprocess  # noqa: E402

import pytest  # noqa: E402

GCC = shutil.which("gcc")


def _ghidra_headless():
    from scripts.redteam.ghidra_runner import _find_ghidra
    return _find_ghidra()


requires_ghidra = pytest.mark.skipif(
    _ghidra_headless() is None, reason="ghidra headless analyzer not installed"
)
requires_gcc = pytest.mark.skipif(GCC is None, reason="gcc not available")


def _compile_target(tmp_path, name, helpers):
    """Compile a target whose helper count shapes its function inventory."""
    lines = ["#include <stdio.h>"]
    for i in range(helpers):
        lines.append(f"int helper_{name}_{i}(int x) {{ return x * {i + 3} + {i}; }}")
    lines.append("int main(void) {")
    lines.append("    int acc = 0;")
    for i in range(helpers):
        lines.append(f"    acc += helper_{name}_{i}({i});")
    lines.append(f'    printf("{name}-canary-%d\\n", acc);')
    lines.append("    return 0;")
    lines.append("}")
    src = tmp_path / f"{name}.c"
    src.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = tmp_path / name
    subprocess.run(
        [GCC, "-O1", "-o", str(out), str(src)], check=True, capture_output=True
    )
    return str(out)


class _Config:
    def __init__(self, binary_path, source_path):
        self.binary_path = binary_path
        self.source_path = source_path


@requires_gcc
@requires_ghidra
def test_ghidra_replay_roundtrip_executes_the_real_lane(tmp_path):
    """Capture and replay a genuine Ghidra measurement end to end.

    Positive direction: replaying the SAME binary reproduces the measured
    attack result.  Negative direction: replaying the capture against a
    binary with a deliberately different function inventory must NOT match
    -- a comparison that cannot discriminate real measurement differences
    is not regression evidence.  Both directions are impossible vacuously:
    the capture itself is asserted nonzero, so a lane reporting zeros (the
    pre-fix broken integration) fails immediately.
    """
    from scripts.attack_replay.capture import capture_attack
    from scripts.attack_replay.replay import AttackReplay
    from scripts.redteam.ghidra_runner import run_ghidra_attack

    target_a = _compile_target(tmp_path, "alpha", 3)
    target_b = _compile_target(tmp_path, "bravo", 11)
    store_dir = str(tmp_path / "store")

    original = run_ghidra_attack(target_a, str(tmp_path / "lane-out"))
    assert original["status"] == "completed", original.get("error")
    assert original["decompilation_quality"] > 0.0, (
        "the lane measured no decompilation at all -- the measurement is "
        "vacuous even though it reports completed"
    )
    assert original["function_recovery_rate"] > 0.0
    assert original["strings_recovered"] > 0

    cap = capture_attack(
        store_dir=store_dir,
        attack_type="ghidra",
        results=original,
        binary_path=target_a,
        source_path="",
    )

    replay_same = AttackReplay(store_dir, _Config(target_a, "")).replay(cap.attack_id)
    assert replay_same is not None
    assert replay_same.replayed_results["status"] == "completed", (
        replay_same.replayed_results.get("error")
    )
    assert replay_same.replayed_results["decompilation_quality"] > 0.0
    assert replay_same.match is True, (
        "replaying the same binary through the real lane did not reproduce "
        "the captured measurement: %r" % (replay_same.delta,)
    )
    assert replay_same.similarity_score >= 0.9

    replay_other = AttackReplay(store_dir, _Config(target_b, "")).replay(cap.attack_id)
    assert replay_other is not None
    assert replay_other.replayed_results["status"] == "completed", (
        replay_other.replayed_results.get("error")
    )
    assert replay_other.match is False, (
        "a binary with a different function inventory replayed as a MATCH "
        "-- the comparison cannot discriminate real measurements"
    )


def test_volatile_telemetry_does_not_decide_replay_match():
    """Wall-clock timing is operational telemetry, not attack evidence.

    Two runs of the same attack on the same input differ in analysis_time_ms
    on machine load alone; if that field decided the comparison, identical
    inputs would mismatch and loaded machines would fabricate regressions.
    Evidentiary fields must still discriminate -- the exclusion is not a
    license to ignore measurement differences.
    """
    from scripts.attack_replay.comparator import compare_results
    base = {
        "status": "completed", "decompilation_quality": 0.8,
        "function_recovery_rate": 0.24, "strings_recovered": 168,
        "analysis_time_ms": 8000.0,
    }
    same_evidence = dict(base, analysis_time_ms=24000.0)
    match, similarity, _deltas = compare_results(base, same_evidence)
    assert match is True, "load-dependent timing noise decided a replay"
    assert similarity == 1.0

    different_evidence = dict(base, analysis_time_ms=8100.0,
                              decompilation_quality=0.1)
    match2, similarity2, _ = compare_results(base, different_evidence)
    assert match2 is False, "an evidentiary regression was laundered"
    assert similarity2 < similarity


def test_ghidra_lane_fails_closed_when_the_script_never_measures(
        tmp_path, monkeypatch):
    """A Ghidra run that exits 0 without script output is not evidence.

    The pre-fix lane reported status completed with zeroed metrics whenever
    the headless analyzer exited 0 -- which it does even when the analysis
    script never compiles.  A controlled analyzeHeadless double exits 0 and
    emits ordinary log text; the runner must refuse to call that completed.
    """
    import os
    import stat
    fake_home = tmp_path / "fake-ghidra"
    support = fake_home / "support"
    support.mkdir(parents=True)
    double = support / "analyzeHeadless"
    double.write_text(
        "#!/bin/sh\n"
        "echo 'INFO  REPORT: Analysis succeeded for file: x'\n"
        "echo 'INFO  REPORT: Import succeeded'\n"
        "exit 0\n",
        encoding="utf-8",
    )
    double.chmod(double.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("GHIDRA_HOME", str(fake_home))

    from scripts.redteam.ghidra_runner import run_ghidra_attack
    target = tmp_path / "bin"
    target.write_bytes(os.urandom(256))
    result = run_ghidra_attack(str(target), str(tmp_path / "out"))

    assert result["status"] != "completed", (
        "a run whose analysis script never measured anything reported "
        "completed -- fail-open zeroed metrics are back"
    )
    assert result["error"]


def test_ghidra_lane_parses_only_the_marker_line(tmp_path, monkeypatch):
    """Brace-shaped log noise must not parse as measurement output."""
    import os
    import stat
    fake_home = tmp_path / "fake-ghidra"
    support = fake_home / "support"
    support.mkdir(parents=True)
    double = support / "analyzeHeadless"
    double.write_text(
        "#!/bin/sh\n"
        "echo 'INFO  log noise with braces {not json measurement'\n"
        "echo 'INFO  NixonRedTeamAnalysis.java> "
        "NIXONRTJSON{\"functions_recovered\": 7,\"strings_recovered\": 42,"
        "\"decompilation_quality\": 0.5,\"decompilation_attempted\": 7,"
        "\"decompilation_measurement\": \"output_fraction\"} (GhidraScript)'\n"
        "exit 0\n",
        encoding="utf-8",
    )
    double.chmod(double.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("GHIDRA_HOME", str(fake_home))

    from scripts.redteam.ghidra_runner import run_ghidra_attack
    target = tmp_path / "bin"
    target.write_bytes(os.urandom(256))
    result = run_ghidra_attack(str(target), str(tmp_path / "out"))

    assert result["status"] == "completed", result.get("error")
    assert result["strings_recovered"] == 42
    assert result["decompilation_quality"] == 0.5
    assert abs(result["function_recovery_rate"] - 0.07) < 1e-9
