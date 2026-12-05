"""LA-192 regression pins: virtualized signatures preserve annotations."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _virtualize_exec(src, seed=1):
    from obfuscator.vm_dispatch import virtualize_source
    code, stats = virtualize_source(src, seed=seed)
    txt = code if isinstance(code, str) else code.decode("utf8", "replace")
    ns = {}
    exec(txt, ns)
    return ns, stats


def test_annotations_preserved():
    ns, stats = _virtualize_exec('def f(x: int, y: str = "a") -> int:\n    return x + len(y)\n')
    assert stats.get("virtualized") == 1
    ann = ns["f"].__annotations__
    assert ann.get("x") is int and ann.get("return") is int
    assert ns["f"](2, "ab") == 4


def test_unannotated_stays_clean():
    ns, stats = _virtualize_exec("def f(x, y=1):\n    return x + y\n")
    assert stats.get("virtualized") == 1
    assert ns["f"].__annotations__ == {}
    assert ns["f"](2, 3) == 5


def test_extended_parameter_form_annotations():
    ns, stats = _virtualize_exec(
        "def g(a: int, *args: str, k: float = 1.0, **kw: int) -> None:\n    return None\n")
    if stats.get("virtualized") == 1:
        ann = ns["g"].__annotations__
        assert ann.get("args") is str and ann.get("k") is float and ann.get("kw") is int
