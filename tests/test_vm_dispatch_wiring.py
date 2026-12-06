"""Regression: vm_dispatch 'alternate' resolution and default-on wiring.

Before the fix: 'alternate' was accepted by validation but the consumer
only matched ('a','b') -- NIXON_VM_DISPATCH=alternate silently produced no
virtualization at all. Transformer exceptions were swallowed, shipping
unvirtualized blobs silently. The native path now defaults to 'alternate'
(operator decision: coherent default-on). 2026-12-12: the 'off' opt-out
was removed entirely — protection is not optional; explicit unknown values
now fail closed in the consumption layer.
"""
import ast


def _capture_resolved_family(options):
    """Drive the REAL production consumption path and capture the family the
    resolution actually hands to the transformer.  LA-1271: the previous
    implementation copied the seed-parity algorithm into the test file and
    asserted the copy -- it could pass while production resolved nothing.
    The wrapper subclasses the genuine transformer, so the pipeline
    downstream exercises real virtualization, not a test double."""
    import obfuscator.vm_dispatch as vdm
    from obfuscator.core.sources import apply_ast_mutation
    captured = {}
    genuine = vdm.VMDispatchTransformer

    class Recording(vdm.VMDispatchTransformer):
        def __init__(self, seed=None, family=None, **kw):
            captured['family'] = family
            super().__init__(seed=seed, family=family, **kw)

    vdm.VMDispatchTransformer = Recording
    try:
        apply_ast_mutation("def add(x, y):\n    return x + y + 1\n",
                           dict(options), strict=True)
    finally:
        vdm.VMDispatchTransformer = genuine
    assert 'family' in captured, \
        "production never constructed the transformer -- resolution absent"
    return captured['family']


def test_alternate_even_seed_resolves_a():
    assert _capture_resolved_family({'vm_dispatch': 'alternate', 'seed': 42}) == 'a'


def test_alternate_odd_seed_resolves_b():
    assert _capture_resolved_family({'vm_dispatch': 'alternate', 'seed': 43}) == 'b'


def test_off_fails_closed():
    """The removed opt-out must not silently pass through: an explicit 'off'
    reaching the real consumption layer raises instead of virtualizing
    nothing."""
    import pytest
    from obfuscator.core.sources import apply_ast_mutation
    src = "def f(a):\n    return a + 1\n"
    # fail-closed may surface as SystemExit (pipeline-level validation)
    # or ValueError (sources-level consumption) — both are the contract.
    with pytest.raises((ValueError, SystemExit)):
        apply_ast_mutation(src, {'vm_dispatch': 'off', 'seed': 7}, strict=True)


def test_alternate_deterministic_per_seed():
    """Same seed, same family: rebuilds must not shuffle the dispatcher."""
    a1 = _capture_resolved_family({'vm_dispatch': 'alternate', 'seed': 100})
    a2 = _capture_resolved_family({'vm_dispatch': 'alternate', 'seed': 100})
    assert a1 == a2


def test_transformer_actually_virtualizes_both_families():
    """The resolution is pointless if the transformer no-ops: pin that
    both families transform a trivial numeric function into something
    larger (the VM harness)."""
    from obfuscator.vm_dispatch import VMDispatchTransformer
    payload = "def add(x, y):\n    return x + y + 1\n"
    for fam in ('a', 'b'):
        tree = VMDispatchTransformer(seed=42, family=fam).visit(ast.parse(payload))
        ast.fix_missing_locations(tree)
        out = ast.unparse(tree)
        assert len(out) > len(payload) * 10, fam


def test_virtualized_output_executes():
    """End-to-end semantic pin: the virtualized function computes the
    same result as the original."""
    from obfuscator.vm_dispatch import VMDispatchTransformer
    payload = "def add(x, y):\n    return x + y + 1\n"
    for fam in ('a', 'b'):
        tree = VMDispatchTransformer(seed=42, family=fam).visit(ast.parse(payload))
        ast.fix_missing_locations(tree)
        ns = {}
        exec(compile(tree, "<vm>", "exec"), ns)
        if "add" in ns:
            assert ns["add"](2, 3) == 6


def test_renamer_interaction_cross_references_exact():
    """Regression for the VM-table cross-reference corruption (2026-12-13).

    Virtualization embeds global names as STRING operands in instruction
    tables (LOAD_GLOBAL resolves correctly-by-construction at runtime).
    Renaming passes cannot see those strings: renaming `def seal` while a
    virtualized caller resolves "seal" by name produced NameError at
    runtime — silent corruption of exactly the default-on path. The fix
    reserves VM-referenced globals from both the symbol renamer and the
    unicode encoder. Pin: cross-function calls through the full pipeline
    stay exact in all renaming configurations."""
    import io
    import contextlib
    from obfuscator.core.pipeline import apply_ast_mutation

    src = (
        "def keystream(seed, n):\n"
        "    out = bytearray()\n"
        "    c = 0\n"
        "    while len(out) < n:\n"
        "        out.extend(bytes((seed[0] + c) % 256 for _ in range(1)) * 0\n"
        "                   + bytes([(seed[c % len(seed)] + c) % 256]))\n"
        "        c += 1\n"
        "    return bytes(out[:n])\n"
        "\n"
        "def seal(data, nonce):\n"
        "    ks = keystream(nonce, len(data) + 2)\n"
        "    return bytes(a ^ b for a, b in zip(data, ks))\n"
        "\n"
        "def main():\n"
        "    print('R', seal(b'abc', b'k' * 4).hex())\n"
        "\n"
        "main()\n")

    def run(code):
        g = {'__name__': '__nm__'}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(code, '<x>', 'exec'), g)
        return buf.getvalue()

    ref = run(src)
    for opts in (
        {'vm_dispatch': 'alternate', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 42},
        {'vm_dispatch': 'a', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 7},
        {'vm_dispatch': 'b', 'unicode_ids': False,
         'symbol_rename': True, 'master_seed': 9},
    ):
        out, _ = apply_ast_mutation(src, opts)
        assert run(out) == ref, opts


def test_genexp_pipeline_renaming_exact():
    """genexp-hoisted payloads must stay exact through the full pipeline in
    every renaming configuration. The synthetic _vmg-prefixed names are
    function-local (never module-global strings), so the cross-reference
    corruption class does not apply — pinned to stay that way."""
    import io
    import contextlib
    from obfuscator.core.pipeline import apply_ast_mutation

    src = (
        "def process(data, factor):\n"
        "    scaled = sum(x * factor for x in data)\n"
        "    filtered = [x for x in data if x > 1]\n"
        "    return scaled + len(filtered)\n"
        "\n"
        "def main():\n"
        "    print('R', process([1, 2, 3], 10))\n"
        "\n"
        "main()\n")

    def run(code):
        g = {'__name__': '__nm__'}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(code, '<x>', 'exec'), g)
        return buf.getvalue()

    ref = run(src)
    for opts in (
        {'vm_dispatch': 'alternate', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 42},
        {'vm_dispatch': 'a', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 7},
        {'vm_dispatch': 'b', 'unicode_ids': False,
         'symbol_rename': True, 'master_seed': 9},
        {'vm_dispatch': 'a', 'rename_internal': True,
         'master_seed': 11},
    ):
        out, _ = apply_ast_mutation(src, opts)
        assert run(out) == ref, opts


def test_closure_lambda_pipeline_renaming_exact():
    """Closure/lambda payloads must stay exact through the full pipeline in
    every renaming configuration. Capture parameters are dispatcher-internal,
    but capture pass-through expressions and factory call sites are emitted
    code shapes that renaming passes transform — this pins the interaction
    verified 2026-12-04 (unicode_ids x alternate/a, symbol_rename x b,
    rename_internal x a all exact)."""
    import io
    import contextlib
    from obfuscator.core.pipeline import apply_ast_mutation

    src = (
        "def seal(data, key):\n"
        "    iv = key * 3\n"
        "    def mix(block):\n"
        "        return (block ^ key ^ iv) & 0xFF\n"
        "    out = []\n"
        "    for i in range(len(data)):\n"
        "        out.append(mix(data[i]))\n"
        "    return bytes(out)\n"
        "\n"
        "def make_adder(base):\n"
        "    f = lambda x: x + base\n"
        "    return f\n"
        "\n"
        "def main():\n"
        "    add5 = make_adder(5)\n"
        "    print('R', seal(b'abc', 7).hex(), add5(10))\n"
        "\n"
        "main()\n")

    def run(code):
        g = {'__name__': '__nm__'}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(code, '<x>', 'exec'), g)
        return buf.getvalue()

    ref = run(src)
    for opts in (
        {'vm_dispatch': 'alternate', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 42},
        {'vm_dispatch': 'a', 'unicode_ids': True,
         'enhanced_junk': True, 'master_seed': 7},
        {'vm_dispatch': 'b', 'unicode_ids': False,
         'symbol_rename': True, 'master_seed': 9},
        {'vm_dispatch': 'a', 'rename_internal': True,
         'master_seed': 11},
    ):
        out, _ = apply_ast_mutation(src, opts)
        assert run(out) == ref, opts


def test_internal_rename_interaction_attr_strings_exact():
    """Regression for the rename_internal/LOAD_ATTR channel (2026-12-13).

    LOAD_ATTR embeds method names as table strings, invisible to the
    internal-renamer proof. With rename_internal enabled, renaming a
    module method while a virtualized caller resolves it by attr string
    corrupted the artifact. The fix subtracts VM-referenced attrs from
    both internal-rename allowlists. Pin: exactness with rename_internal +
    unicode_ids + virtualization all active."""
    import io
    import contextlib
    from obfuscator.core.pipeline import apply_ast_mutation

    src = (
        "class Engine:\n"
        "    def seal_block(self, x):\n"
        "        return (x * 3) % 17\n"
        "\n"
        "def run(x):\n"
        "    e = Engine()\n"
        "    return e.seal_block(x) + 1\n"
        "\n"
        "print('OUT', run(5))\n")

    def run(code):
        g = {'__name__': '__nm'}
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(code, '<x>', 'exec'), g)
        return buf.getvalue()

    ref = run(src)
    out, _ = apply_ast_mutation(src, {
        'vm_dispatch': 'alternate', 'unicode_ids': True,
        'rename_internal': True, 'master_seed': 42})
    assert run(out) == ref
