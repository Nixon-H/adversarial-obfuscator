"""LA-199 regression pins: woven decoy calls are guarded so decoy-internal
failure can never propagate into payload functions; the labyrinth cost is
documented honestly rather than claimed inert."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _woven_source(seed=5):
    import obfuscator.anti_rea as ar
    src = "def work(n):\n    if n <= 0:\n        return 0\n    return work(n - 1) + 1\n"
    inj = ar.AntiReaInjector(intensity="maximum", seed=seed)
    out = inj.visit(ast.parse(src))
    ast.fix_missing_locations(out)
    return ast.unparse(out)


def test_woven_call_is_guarded():
    text = _woven_source()
    assert "try:" in text and "except Exception" in text


def test_woven_matches_unwoven_at_recursion_edge():
    """Differential pin: at every recursion limit, the woven payload behaves
    exactly as the unwoven one — same result or same failure. Pre-fix, a
    narrow band existed where the unwoven payload succeeded and the woven
    one died of RecursionError raised inside the decoy."""
    import obfuscator.anti_rea as ar
    plain_src = ("def work(n):\n    if n <= 0:\n        return 0\n"
                 "    return work(n - 1) + 1\n")
    inj = ar.AntiReaInjector(intensity="maximum", seed=5)
    out = inj.visit(ast.parse(plain_src))
    ast.fix_missing_locations(out)
    woven_text = ast.unparse(out)
    compile(woven_text, "<w>", "exec")

    def probe(src_text, n, lim):
        ns = {}
        exec(compile(src_text, "<x>", "exec"), ns)
        sys.setrecursionlimit(lim)
        try:
            try:
                return ("ok", ns["work"](n))
            except RecursionError:
                return ("re", None)
        finally:
            sys.setrecursionlimit(1000)

    for lim in (105, 120, 140, 200, 1000):
        assert probe(plain_src, 100, lim) == probe(woven_text, 100, lim), lim


def test_module_docstring_no_longer_claims_inert():
    import obfuscator.anti_rea as ar
    doc = ar.__doc__ or ""
    assert "Everything here is inert" not in doc
    assert "never called" not in doc
