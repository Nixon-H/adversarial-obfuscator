"""LA-230 regression pins: TemporalRedundancyWrapper honors the configuration
contract — default-on (protection posture) but an explicit temporal_redundancy
False skips it entirely, exactly like break_decompiler and the other passes."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PROG = "def foo():\n    a = 1\n    b = 2\n    c = a + b\n    return c\n\nprint(foo())\n"


def _count_invocations(options):
    import obfuscator.core.sources as S
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    calls = []
    orig = TemporalRedundancyWrapper.visit

    def counting_visit(self, tree):
        calls.append(1)
        return orig(self, tree)

    TemporalRedundancyWrapper.visit = counting_visit
    try:
        S.apply_ast_mutation(PROG, options)
    finally:
        TemporalRedundancyWrapper.visit = orig
    return len(calls)


def test_default_invokes_wrapper():
    assert _count_invocations({"seed": 1}) > 0


def test_explicit_true_invokes_wrapper():
    assert _count_invocations({"seed": 1, "temporal_redundancy": True}) > 0


def test_explicit_false_skips_wrapper():
    assert _count_invocations({"seed": 1, "temporal_redundancy": False}) == 0


def test_gate_structure_present():
    src = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    assert "options.get('temporal_redundancy', True)" in src


def test_wrapping_still_fires_when_enabled():
    """The feature itself is intact: a zero-arg pure function still wraps."""
    from obfuscator.core.transforms import TemporalRedundancyWrapper
    import ast
    out = TemporalRedundancyWrapper().visit(ast.parse(PROG))
    text = ast.unparse(out)
    assert "_impl" in text
