"""LA-1592 regression pins: transform-solver evidence must be real.

The old full-audit summary was predetermined by test doubles.  These pins
witness the production measurement path in both directions: z3 distinguishes
slot-dependent from genuinely constant expressions, initialized slots are
recovered from the real emitted ELF, extraction failure is loud, and the
summary remains sensitive to measured outcomes.
"""

import random
import re
import shutil
import subprocess

import pytest

from pydeobsbench import transform_solvers as ts
from scripts.c_transform import substitute_constants_mba


def test_z3_simplifier_distinguishes_constant_and_slot_dependent_expressions():
    constant, constant_seconds = ts.z3_mba_simplifier(
        "__nx_mba_0 - __nx_mba_0 + 5")
    dependent, dependent_seconds = ts.z3_mba_simplifier("__nx_mba_0 + 1")

    assert constant == 5
    assert dependent is None
    assert constant_seconds >= 0 and dependent_seconds >= 0


def test_z3_extracted_slot_mode_recovers_and_missing_slots_fail_closed():
    assert ts.z3_mba_simplifier(
        "__nx_mba_0 + 1", slot_values={"__nx_mba_0": 4})[0] == 5
    with pytest.raises(ValueError, match="runtime slot values missing"):
        ts.z3_mba_simplifier("__nx_mba_0 + 1", slot_values={})


def test_emitted_binary_slot_extraction_matches_source_initializers(tmp_path):
    transformed, count = substitute_constants_mba(
        ts.MBA_PROBE_SOURCE, b"pin-slots", random.Random(1), rounds=2, rate=1.0)
    assert count == 1
    binary = ts._compile_c_source(
        transformed, str(tmp_path), "mba_probe", "-O3", "MBA probe")

    extracted = ts.extract_mba_slot_values_from_binary(binary)
    declared = {
        "__nx_mba_" + index: int(value)
        for index, value in re.findall(
            r"static volatile int __nx_mba_(\d+) = (-?\d+);", transformed)
    }
    assert declared
    assert extracted == declared


def test_stripped_binary_slot_extraction_is_loud_not_protection_evidence(tmp_path):
    transformed, count = substitute_constants_mba(
        ts.MBA_PROBE_SOURCE, b"pin-strip", random.Random(1), rounds=2, rate=1.0)
    assert count == 1
    binary = ts._compile_c_source(
        transformed, str(tmp_path), "mba_probe", "-O3", "MBA probe")
    strip = shutil.which("strip")
    assert strip is not None, "binutils strip is required for this negative control"
    stripped = subprocess.run([strip, binary], capture_output=True, text=True)
    assert stripped.returncode == 0, stripped.stderr

    with pytest.raises(RuntimeError, match="no __nx_mba object symbols"):
        ts.extract_mba_slot_values_from_binary(binary)


def test_end_to_end_mba_measurement_recovers_constants_from_real_artifact(tmp_path):
    result = ts.probe_mba_emitted_artifact(
        12345, rounds=3, workdir=str(tmp_path))

    assert result["measured"] is True
    assert result["constant_recovered"] is True
    assert result["constant_recovered_without_slots"] is False
    assert result["constant_recovered_with_extracted_slots"] is True
    assert result["constant_recovery_channel"] == (
        "emitted-binary slot extraction plus z3 simplification")
    assert result["slot_extraction"]["slot_count"] >= 1
    assert {row["attack_channel"] for row in result["rows"]} == {
        "free_slot_z3", "extracted_slot_z3"}


def test_summary_remains_sensitive_to_measured_outcomes_in_both_directions():
    mba_weak = {"probe": "mba", "measured": True,
                "constant_recovered": True, "verdict": "recovered"}
    mba_not_recovered = {"probe": "mba", "measured": True,
                         "constant_recovered": False, "verdict": "not recovered"}
    opaque_folded = {"probe": "opaque_predicate", "measured": True,
                     "folded": 1, "verdict": "folded"}
    opaque_surviving = {"probe": "opaque_predicate", "measured": True,
                        "folded": 0, "verdict": "survived"}

    weak_summary = ts.summarise([mba_weak, opaque_folded])
    strong_summary = ts.summarise([mba_not_recovered, opaque_surviving])
    assert weak_summary["holds"] == 0
    assert strong_summary["holds"] == 2
