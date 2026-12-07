"""LA-1036/1037/1038/1041 regression pins: watermark survival/guard honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1036_false_survival_claim_corrected():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "LA-1036 honesty correction" in src
    assert "survive ALL obfuscation transformations" not in src.split("LA-1036 honesty correction")[0].split("Security Relevance")[1] if "Security Relevance" in src else True


def test_la1037_fragmentation_declared_nonexecutable():
    src = open(ROOT + "/scripts/watermark/semantic_watermark.py", encoding="utf-8").read()
    assert "NEVER" in src and "structural/name evidence" in src


def test_la1038_feasibility_guard():
    src = open(ROOT + "/scripts/watermark/cfg_chain.py", encoding="utf-8").read()
    assert "_MAX_FEASIBLE_CHAIN_BITS" in src
    assert "compile-feasible" in src


def test_la1038_oversize_refuses():
    from scripts.watermark.cfg_chain import embed_chain_in_function
    from irgen.compile import compile_py_to_ir
    fn = compile_py_to_ir("def t(x):\n    return x\n").functions[0]
    try:
        embed_chain_in_function(fn, [1] * 500)
        assert False, "oversized chain embedded"
    except ValueError as e:
        assert "compile-feasible" in str(e)


def test_la1041_no_import_time_execution():
    src = open(ROOT + "/scripts/watermark/uarch_watermark.py", encoding="utf-8").read()
    assert "_uarch_wm_materialize" in src
    assert "__getattr__" in src


def test_la1041_import_fast():
    import tempfile, os, importlib.util, time
    from scripts.watermark.uarch_watermark import MicroarchitecturalWatermark
    out = MicroarchitecturalWatermark().embed("def t(x):\n    return x * 2\n", "WM")
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "art.py")
        with open(p, "w") as f:
            f.write(out)
        spec = importlib.util.spec_from_file_location("wmt", p)
        mod = importlib.util.module_from_spec(spec)
        t0 = time.perf_counter()
        spec.loader.exec_module(mod)
        ms = (time.perf_counter() - t0) * 1000
        assert ms < 500
        assert mod.__dict__.get("_uarch_wm_bit_deltas") is None
