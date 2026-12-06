"""LA-473/474 regression pins: calibration constants carry auditable
provenance and evidence classes instead of bare attribution."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---- LA-473 ----

def test_calibration_entries_are_structured():
    from scripts.evaluation.calibration_data import CALIBRATION_SOURCES
    for name, entry in CALIBRATION_SOURCES.items():
        assert isinstance(entry, dict), name
        assert "hours" in entry
        assert "evidence_class" in entry
        assert "applicability" in entry
        # unverified entries must SAY they are unverified -- a bare
        # label like "REcon 2016" presented as citation was the defect
        if entry["evidence_class"] == "unverified_attribution":
            assert entry["title"] is None or entry["what_was_measured"]


def test_no_bare_integer_hours():
    from scripts.evaluation.calibration_data import CALIBRATION_SOURCES
    for name, entry in CALIBRATION_SOURCES.items():
        assert not isinstance(entry, int), name


def test_calibration_table_level_evidence_class():
    from scripts.evaluation.calibration_data import (
        CALIBRATION_EVIDENCE_CLASS)
    assert CALIBRATION_EVIDENCE_CLASS == "unverified_attribution"


# ---- LA-474 ----

def test_tool_profile_thresholds_carry_units():
    from scripts.evaluation.tool_profiles import TOOL_PROFILES
    for tool, profile in TOOL_PROFILES.items():
        for key in ("cfg_flatten_sensitivity", "opaque_predicate_limit",
                    "mba_depth_limit"):
            entry = profile[key]
            assert entry["unit"], (tool, key)
            assert entry["evidence_class"] == "assumed", (tool, key)


def test_profile_value_unwraps():
    from scripts.evaluation.tool_profiles import profile_value
    assert profile_value("angr", "cfg_flatten_sensitivity") == 50
    assert isinstance(profile_value("rizin", "mba_depth_limit"), int)


def test_simulator_results_carry_evidence_class():
    from scripts.evaluation.tool_simulator import ToolSimulator
    out = ToolSimulator().simulate(
        {"protected_blocks": 100, "protected_opaque_predicates": 30,
         "protected_mba_depth": 6}, "angr")
    assert out["simulated"] is True
    assert out["evidence_class"] == "assumed"
