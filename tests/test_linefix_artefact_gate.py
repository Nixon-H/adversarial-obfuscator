"""LA-903 regression pins: vacuous-property honesty in the artefact gate."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.artefact_gate import STRESS_PROPS, _props_are_vacuous


def test_la903_stress_props_detected_vacuous():
    assert _props_are_vacuous(STRESS_PROPS) is True


def test_la903_real_props_not_vacuous():
    assert _props_are_vacuous([lambda f: f(1) == 1]) is False


def test_la903_gate_count_honest_separation():
    src = open("scripts/transfer/artefact_gate.py").read()
    assert "import_only_labels" in src
    assert "property_exercised_labels" in src


def test_la903_vacuous_marker():
    src = open("scripts/transfer/artefact_gate.py").read()
    assert "STRESS_PROPS_VACUOUS" in src
