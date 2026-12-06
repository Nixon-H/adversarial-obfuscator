"""LA-524/532/535 regression pins."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402


# ---- LA-524 ----

def test_scan_all_records_missing_paths(tmp_path):
    from scripts.false_confidence.scan import scan_all
    good = tmp_path / "ok.py"
    good.write_text("x = 1\n")
    out = scan_all([str(good), str(tmp_path / "missing")])
    assert str(tmp_path / "missing") in out, "missing path silently omitted"
    assert out[str(tmp_path / "missing")].scan_error is not None


def test_scan_source_deduplicates(tmp_path):
    from scripts.false_confidence.scan import scan_source
    f = tmp_path / "t.py"
    # one line matching a pattern once must count once
    f.write_text("def test_x():\n    pass\n")
    result = scan_source(str(tmp_path))
    keys = [(p.pattern_name, p.file_match, p.line_number)
            for p in result.patterns_found]
    assert len(keys) == len(set(keys)), "duplicate matches in scan results"
    assert result.total_count == len(result.patterns_found)


# ---- LA-532 ----

def test_unknown_feature_rejected():
    from scripts.feature_retirement.analyzer import RetirementAnalyzer
    analyzer = RetirementAnalyzer()
    with pytest.raises((KeyError, ValueError)):
        analyzer.assess_feature("definitely_not_a_real_feature_xyz")


def test_known_feature_still_assessed():
    from scripts.feature_retirement.analyzer import RetirementAnalyzer
    analyzer = RetirementAnalyzer()
    if not analyzer.feature_map:
        pytest.skip("empty feature map")
    known = sorted(analyzer.feature_map)[0]
    out = analyzer.assess_feature(known)
    assert out is not None


# ---- LA-535 ----

def test_cyclic_circuit_rejected():
    from scripts.fhe_vm.circuit import CircuitEvaluator, FHECircuit
    circuit = FHECircuit()
    a = circuit.new_gate("add", [])
    b = circuit.new_gate("add", [])
    # hand-craft the cycle: each gate depends on the other
    circuit.gates[a].operands = [b]
    circuit.gates[b].operands = [a]
    circuit.set_output(a)
    vm = CircuitEvaluator.__new__(CircuitEvaluator)
    with pytest.raises(ValueError, match="cyclic or malformed"):
        vm._topological_sort(circuit)


def test_acyclic_circuit_still_orders():
    from scripts.fhe_vm.circuit import CircuitEvaluator, FHECircuit
    circuit = FHECircuit()
    a = circuit.new_gate("input", [])
    b = circuit.new_gate("add", [a])
    circuit.set_output(b)
    vm = CircuitEvaluator.__new__(CircuitEvaluator)
    order = vm._topological_sort(circuit)
    assert sorted(order) == [a, b]
