"""LA-178 regression pins: heuristic JIT classification is reachable for
genuine ideal candidates and selective against everything else."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_ideal_startup_shim_reachable():
    import obfuscator.classification as cl
    src = "def init_k():\n    return 1\n"
    scores = cl._compute_scores(ast.parse(src), src.splitlines())
    assert scores["init_k"]["jit_target"] >= 0.35


def test_ordinary_small_function_excluded():
    import obfuscator.classification as cl
    src = "def get_x():\n    return 1\n"
    scores = cl._compute_scores(ast.parse(src), src.splitlines())
    assert scores["get_x"]["jit_target"] < 0.35


def test_large_startup_function_excluded():
    import obfuscator.classification as cl
    src = "def init_big():\n    a=1\n    b=2\n    c=3\n    d=4\n    e=5\n    f=6\n    g=7\n    return a\n"
    scores = cl._compute_scores(ast.parse(src), src.splitlines())
    assert scores["init_big"]["jit_target"] < 0.35


def test_weight_documents_calibration():
    import obfuscator.classification as cl
    assert cl._SCORE_WEIGHTS["startup_small"] >= 0.35, \
        "weight below threshold means dead heuristic again"
