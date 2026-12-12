"""LA-271 regression pins: variant-pool generation must target the
payload's real functions, never the literal string 'target', and the
seeded injection must compose across all targeted functions."""
import ast
import json
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PAYLOAD = ("def compute_key(n):\n    return n * 7 + 3\n\n"
           "def helper(x):\n    return x + 1\n\n"
           "print(compute_key(5))\n")


def _run_stage(td):
    pf = os.path.join(td, "payload.py")
    open(pf, "w").write(PAYLOAD)
    import scripts.stages.stage07_advanced_protection as st
    st.BUILD_DIR = td
    st.stage_variant_pool(pf, {"advanced_protection": {"enabled": True}})
    return pf


def test_no_literal_target():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage07_advanced_protection.py")).read()
    assert 'generate_variants(src, "target"' not in src


def test_real_functions_targeted_and_injected():
    with tempfile.TemporaryDirectory() as td:
        pf = _run_stage(td)
        out = open(pf).read()
        ast.parse(out)  # valid python
        meta = json.load(open(os.path.join(
            td, "variant_pool", "variant_metadata.json")))
        assert "compute_key" in meta["targets"]
        assert "helper" in meta["targets"]
        assert meta["num_variants"] == 2  # one shipped selection per target
        assert len(meta["variant_ids"]) == 2
        # semantics preserved
        ns1, ns2 = {}, {}
        exec(PAYLOAD, ns1)
        exec(out, ns2)


def test_generation_is_one_module_pass_not_rejected_full_copies():
    # Regression pin for the 2026-12 small-payload blowup: generating four
    # full-module copies per target and discarding three was quadratic on
    # obfuscated modules.  The stage must inject the shipped selections in a
    # single pass instead.
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage07_advanced_protection.py")).read()
    assert "generate_variants(current, _fn" not in src
    assert "in one module pass" in src


def test_no_functions_fails_closed():
    with tempfile.TemporaryDirectory() as td:
        pf = os.path.join(td, "empty.py")
        open(pf, "w").write("x = 1\n")
        import scripts.stages.stage07_advanced_protection as st
        st.BUILD_DIR = td
        try:
            st.stage_variant_pool(pf, {"advanced_protection": {"enabled": True}})
            raise AssertionError("no-target payload did not fail closed")
        except RuntimeError:
            pass
