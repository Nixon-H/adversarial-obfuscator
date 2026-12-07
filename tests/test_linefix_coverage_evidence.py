"""LA-1550 pins: coverage requires verified transformation evidence."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.coverage.coverage_map import generate_coverage_map
from scripts.coverage.pipeline_tracker import PipelineTracker


def _fake_ir():
    class Block:
        instructions = []
        terminator = None

    class Func:
        def __init__(self, name):
            self.name = name
            self.blocks = [Block()]

    class Module:
        name = "evidence-test"
        functions = [Func("target")]
    return Module()


def _state(tracker):
    class Opts:
        rop = True

    class State:
        opts = Opts()
        function_overrides = {}
        globals = {"tracker": tracker}
    return State()


def _coverage(tracker):
    return generate_coverage_map(_fake_ir(), _state(tracker))


def test_bare_recorded_application_is_rejected_not_coverage():
    tracker = PipelineTracker()
    assert tracker.record_protection("target", "ROP") is False
    state = tracker.get_function_state("target")
    assert "ROP" not in state["applied"]
    assert "missing or invalid transformation evidence" in state["skipped"]["ROP"]
    coverage = _coverage(tracker)
    assert coverage.functions["target"].protections["ROP"] is False
    assert coverage.per_protection_stats["ROP"]["coverage_ratio"] == 0.0


def test_identical_before_after_evidence_is_not_a_transformation():
    tracker = PipelineTracker()
    assert tracker.record_protection(
        "target", "ROP", evidence={"before": "same-ir", "after": "same-ir"}) is False
    assert "ROP" not in tracker.get_function_state("target")["applied"]


def test_distinct_content_evidence_counts_and_serializes():
    tracker = PipelineTracker()
    assert tracker.record_protection(
        "target", "ROP", {"pass": "test"},
        evidence={"before": "plain-ir", "after": "protected-ir"}) is True
    state = tracker.get_function_state("target")
    details = state["details"]["ROP"]
    evidence = details["transformation_evidence"]
    assert details["evidence_status"] == "verified-transformation"
    assert evidence["verification"] == "sha256-recomputed"
    assert evidence["before_sha256"] != evidence["after_sha256"]
    assert len(evidence["before_sha256"]) == len(evidence["after_sha256"]) == 64
    serialized = tracker.to_dict()["functions"]["target"]["details"]["ROP"]
    assert serialized["transformation_evidence"]["after_sha256"] == evidence["after_sha256"]
    coverage = _coverage(tracker)
    assert coverage.functions["target"].protections["ROP"] is True
    assert coverage.per_protection_stats["ROP"]["coverage_ratio"] == 1.0


def test_artifact_snapshot_evidence_is_rehashed(tmp_path):
    before = tmp_path / "before.ir"
    after = tmp_path / "after.ir"
    before.write_text("plain-ir", encoding="utf-8")
    after.write_text("protected-ir", encoding="utf-8")
    tracker = PipelineTracker()
    assert tracker.record_protection(
        "target", "VM", evidence={
            "before_path": str(before), "after_path": str(after)}) is True
    evidence = tracker.get_function_state("target")["details"]["VM"]["transformation_evidence"]
    assert evidence["kind"] == "artifact_diff"
    assert evidence["before_bytes"] == len("plain-ir")
    assert evidence["after_bytes"] == len("protected-ir")


def test_coverage_rejects_evidence_tampered_after_recording():
    tracker = PipelineTracker()
    assert tracker.record_protection(
        "target", "ROP", evidence={"before": "plain-ir", "after": "protected-ir"}) is True
    details = tracker._state["target"]["details"]["ROP"]
    details["transformation_evidence"]["after_sha256"] = details[
        "transformation_evidence"]["before_sha256"]
    coverage = _coverage(tracker)
    assert coverage.functions["target"].protections["ROP"] is False
    assert any("lacked verified transformation evidence" in entry
               for entry in coverage.functions["target"].uncovered_paths)
