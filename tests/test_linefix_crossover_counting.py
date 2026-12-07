"""LA-296/447/504 regression pins."""
import sys

sys.path.insert(0, ".")


def test_la296_no_synthetic_event_count_duration():
    import ast as _ast
    src = open("scripts/stages/stage_exposure.py").read()
    # scan LIVE code only -- the LA-515 fix comment legitimately quotes
    # the anti-pattern in prose
    tree = _ast.parse(src)
    live = []
    for node in _ast.walk(tree):
        if isinstance(node, _ast.BinOp):
            try:
                seg = _ast.unparse(node)
                live.append(seg.replace(" ", ""))
            except Exception:
                pass
    assert not any("len(events)*1000" in seg for seg in live), \
        "synthetic event-count duration must stay gone"


def test_la447_crossover_combines_both_parents():
    from scripts.diversity.guided_generator import GuidedDiversityGenerator
    a = "import os\nXA = 1111\ndef fa():\n    return XA\nprint(fa())\n"
    b = "import sys\nXB = 2222\ndef fb():\n    return XB\nprint(fb())\n"
    child = GuidedDiversityGenerator._crossover_sources(a, b)
    assert child is not None
    compile(child, "<c>", "exec")
    assert "XA" in child or "fa" in child, "must carry parent A material"
    assert "XB" in child or "fb" in child, "must carry parent B material"


def test_la447_degenerate_input_honest_fallback():
    from scripts.diversity.guided_generator import GuidedDiversityGenerator
    a = "x = 1\ny = 2\nprint(x)\n"
    assert GuidedDiversityGenerator._crossover_sources(a, "not python !!") is None


def test_la504_inner_fallback_counted_simulated(tmp_path):
    from scripts.evaluation.multi_tool import MultiToolEvaluator
    art = tmp_path / "a.py"
    art.write_text("print(1)\n")
    ev = MultiToolEvaluator()
    ev._angr_available = True
    ev._run_angr = lambda p: ev.simulator.simulate(ev._extract_metrics(p), "angr")
    r = ev.evaluate(str(art))
    assert r["tools_simulated"] >= 1, \
        "hidden inner fallback must count as simulated, never as a real tool run"


def test_la504_counting_positive_control(tmp_path):
    from scripts.evaluation.multi_tool import MultiToolEvaluator
    art = tmp_path / "a.py"
    art.write_text("print(1)\n")
    r = MultiToolEvaluator().evaluate(str(art))
    assert "tools_found" in r and "tools_simulated" in r
    assert r["tools_found"] + r["tools_simulated"] >= len(r["tools_tested"]) - 1
