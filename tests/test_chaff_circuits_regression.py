"""Regression tests for irgen/chaff_circuits.py (HIGH: generate_chaff_pipeline
emitted chaff `def` source inside a list literal -> SyntaxError; MEDIUM:
obfuscate_verification's router sent the CORRECT input to a chaff circuit)."""
import ast

import irgen.chaff_circuits as cc

SRC = "def f(x):\n    return x * 2 + 1\n"


def test_generated_pipeline_parses_and_runs():
    out = cc.generate_chaff_pipeline(SRC, ["f"], 3, 42)
    ast.parse(out)  # must be valid Python (was SyntaxError before the fix)
    ns = {}
    exec(out, ns)
    # The wrapper must call the REAL circuit.
    assert ns["verify_f"](5) == ns["f"](5) == 11


def test_chaff_pool_holds_names_not_source():
    out = cc.generate_chaff_pipeline(SRC, ["f"], 3, 42)
    tree = ast.parse(out)
    pools = [n for n in ast.walk(tree)
             if isinstance(n, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id.startswith("__chaff_pool_") for t in n.targets)]
    assert pools, "expected a __chaff_pool_ assignment"
    for pool in pools:
        assert isinstance(pool.value, ast.List)
        for elt in pool.value.elts:
            assert isinstance(elt, ast.Name), "pool entries must be function names, not def source"


def test_obfuscated_router_routes_correct_input_to_real():
    gen = cc.ChaffCircuitGenerator(42, 3)
    node = ast.parse(SRC).body[0]
    chaff = [gen._transform_ast_func(node, "f", t) for t in ("xor", "rotate", "popcount")]
    names = [c.name for c in chaff]
    wrapper = gen.obfuscate_verification("f", names, 5)
    mod_src = SRC + "\n" + "\n".join(ast.unparse(c) for c in chaff) + "\n" + wrapper
    ast.parse(mod_src)
    ns = {}
    exec(mod_src, ns)
    # Correct input -> real circuit.
    assert ns["verify_obf_f"](5) == ns["f"](5)
    # Wrong input -> a chaff circuit (result differs from the real one).
    r = ns["verify_obf_f"](6)
    assert r != ns["f"](6)
    assert r in {ns[n](6) for n in names}


def test_router_compares_full_integer_before_mba():
    """Aliases outside 32 bits must not be mistaken for the expected input."""
    gen = cc.ChaffCircuitGenerator(42, 2)
    wrapper = gen.obfuscate_verification("real", ["chaff_a", "chaff_b"], 5)
    ns = {}
    exec(
        "def real(x):\n    return x\n"
        "def chaff_a(x):\n    return 101\n"
        "def chaff_b(x):\n    return 102\n",
        ns,
    )
    exec(wrapper, ns)
    verify = ns["verify_obf_real"]
    assert verify(5) == 5
    for alias in (5 + 2**32, 5 - 2**32, 5 + 2**64, 5 - 2**64):
        assert verify(alias) in (101, 102), alias


def test_chaff_gate_uses_canonical_resolution(monkeypatch):
    # LA-009 regression pin: the gate must consult the canonical master
    # switch and the union-resolved feature flag -- never the legacy raw
    # shadow_compiler.irgen.chaff_circuits.enabled location, which nothing
    # in the tree writes.
    import irgen.chaff_circuits as cc

    # legacy location set, canonical feature absent, master ON -> still off
    monkeypatch.setattr(cc, "_advanced_protection_enabled", lambda: True)
    monkeypatch.setattr(cc, "_load_config", lambda: {
        "shadow_compiler": {"irgen": {"chaff_circuits": {"enabled": True}}}})
    assert cc._chaff_enabled() is False

    # canonical feature flag in the union + master ON -> enabled
    monkeypatch.setattr(cc, "_load_config", lambda: {
        "shadow_compiler": {"advanced_protection": {
            "enabled": True, "features": {"chaff_circuits": True}}}})
    assert cc._chaff_enabled() is True

    # master OFF -> always off, even with the canonical flag present
    monkeypatch.setattr(cc, "_advanced_protection_enabled", lambda: False)
    assert cc._chaff_enabled() is False


def test_requested_chaff_count_is_delivered_exactly():
    # LA-010 regression pin: requests beyond the template-table size must not
    # be silently capped -- cycling delivers exactly the requested count of
    # independently randomized, uniquely named instances.
    import irgen.chaff_circuits as cc
    out = cc.generate_chaff_pipeline(SRC, ["f"], 10, 42)
    tree = ast.parse(out)
    defs = [n.name for n in tree.body
            if isinstance(n, ast.FunctionDef) and "_chaff_" in n.name]
    assert len(defs) == 10
    assert len(set(defs)) == 10
    out3 = cc.generate_chaff_pipeline(SRC, ["f"], 3, 42)
    defs3 = [n.name for n in ast.parse(out3).body
             if isinstance(n, ast.FunctionDef) and "_chaff_" in n.name]
    assert len(defs3) == 3
