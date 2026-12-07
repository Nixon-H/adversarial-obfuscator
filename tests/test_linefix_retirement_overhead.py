"""LA-530/531 regression pins: honest retirement heuristics."""
import sys

sys.path.insert(0, ".")
from scripts.feature_retirement.analyzer import RetirementAnalyzer


def test_la531_classify_always_unmeasured():
    a = RetirementAnalyzer()
    for name in ["vm_encrypt_proof_key", "obfuscation", "anything"]:
        assert a.classify_feature_type(name) == "unmeasured", \
            "effectiveness class cannot derive from feature-name keywords"


def test_la530_overhead_name_independent():
    a = RetirementAnalyzer()
    info = {"runtime_file": "x.rs", "impl_module": "scripts/foo/bar.py", "test_file": "test_x.py"}
    o1 = a.compute_overhead("vm_jit_encrypt_gpu", info)
    o2 = a.compute_overhead("plain_boring_name", info)
    assert o1 == o2, "identical integration must yield identical overhead regardless of name"


def test_la530_no_keyword_sets_remain():
    src = open("scripts/feature_retirement/analyzer.py").read()
    body = src.split("class RetirementAnalyzer")[0]
    for dead in ("_HIGH_EFFECTIVENESS", "_MEDIUM_EFFECTIVENESS", "_LOW_EFFECTIVENESS"):
        assert dead not in body, f"{dead} tier set must stay removed"


def test_la530_positive_control_integration_varies():
    a = RetirementAnalyzer()
    bare = a.compute_overhead("f", {})
    wired = a.compute_overhead("f", {"runtime_file": "x.rs", "impl_module": "scripts/a/b.py"})
    assert wired != bare, "integration surface differences must still register"


def test_la1494_measured_performance_cost_replaces_integration_proxy():
    a = RetirementAnalyzer()
    info = {"runtime_file": "x.rs", "impl_module": "scripts/a/b.py"}
    measured = {"performance_cost": 0.73}
    assert a.compute_overhead("f", info, measured=measured) == 0.73
    assert a.compute_overhead("f", info) != 0.73


def test_la1494_measured_cost_validation_is_strict():
    import pytest
    a = RetirementAnalyzer()
    with pytest.raises(ValueError):
        a.compute_overhead("f", {}, measured={"performance_cost": 1.01})
