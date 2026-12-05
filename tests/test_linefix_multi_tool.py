"""LA-502/LA-503: multi-tool evaluation fabrication.

_parse_angr_output ignored stdout entirely and returned hard-coded
constants for success, failure, and missing binary alike; extraction
recorded only file size so simulator inputs were all zero, and the
zero branch returned near-maximum resistance.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_hardcoded_angr_constants():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "multi_tool.py"), encoding="utf-8").read()
    i = src.index("_parse_angr_output")
    body = src[i:i+1500]
    assert "bb_accuracy': 50" not in body and '"bb_accuracy": 50' not in body, \
        "fabricated constants returned regardless of output"
    assert "returncode" in src, "failing invocations must not parse as success"


def test_empty_output_honest_failure():
    from scripts.evaluation.multi_tool import MultiToolEvaluator
    out = MultiToolEvaluator._parse_angr_output("")
    assert out.get("error"), "empty output must be honest failure"
    assert out["bb_accuracy"] is None


def test_extraction_real_signals():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "multi_tool.py"), encoding="utf-8").read()
    assert "protected_blocks" in src, "real signal extraction missing"
    assert "exec_wrapping" in src


def test_simulator_zero_not_maximum():
    from scripts.evaluation.tool_simulator import ToolSimulator
    sim = ToolSimulator()
    for tool in ("angr", "rizin", "readelf"):
        s = sim.simulate({"file_size": 20}, tool)
        assert s["bb_accuracy"] <= 10, \
            "%s: zero evidence yields %d -- maximum-resistance inversion" % (tool, s["bb_accuracy"])


def test_simulator_monotone():
    from scripts.evaluation.tool_simulator import ToolSimulator
    sim = ToolSimulator()
    prot = {"protected_blocks": 60, "protected_opaque_predicates": 30,
            "protected_mba_depth": 8}
    for tool in ("angr", "rizin", "readelf"):
        s_zero = sim.simulate({"file_size": 20}, tool)
        s_prot = sim.simulate(prot, tool)
        assert s_prot["bb_accuracy"] > s_zero["bb_accuracy"]
