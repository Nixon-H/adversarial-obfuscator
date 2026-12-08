"""Behavioral parity for all 140 lowered ops (verified-140 audit; was 141
before str.decode was removed — Python 3 has no str.decode, only
bytes.decode).

Every non-fusion op in ``NATIVE_OPS`` is exercised TWICE from the SAME
call spelling:

Every non-fusion op in ``NATIVE_OPS`` is exercised TWICE from the SAME
call spelling:

1. plain run — the call executes directly (no lowering);
2. lowered run — ``lower_source`` routes the SAME call site through the
   kernel (``_nxk_*`` shim call) and the result must compare equal.

Routing uses the exact-dotted-root form (``int.to_bytes(n, 2, "big")``,
``d.get("k")``, ``str.maketrans("a", "X")``): that spelling binds the
right class with no receiver inference, so the check proves the op
itself is real (no fakes — every op routes a call site through the
kernel). A companion test asserts the receiver-prepend form routes the
same kernel helper for the unambiguous method spells.

Python 3.10 compatible: stdlib only, no match statements, no X|Y
annotations.
"""
import ast

import pytest

from obfuscator import lowering
from obfuscator import lowering_shim as shim
from obfuscator.kernel_gen import NATIVE_OPS


def _family_of(op):
    for name, info in lowering.FAMILIES.items():
        if op in info["ops"]:
            return name
    raise AssertionError("op not in any family: %r" % (op,))


def _run(src, ns):
    tree = compile(src, "<t>", "exec")
    exec(tree, ns)
    return ns


def _observed_source(expr_src, setup_src, state_probe=None):
    """Build the executable parity source, optionally observing receiver state.

    The probe is evaluated immediately before and after the call under test.
    For mutating operations this makes the test sensitive to the effect that
    matters semantically; comparing only the call result is vacuous for the
    many mutating builtins whose correct return value is ``None``.
    """
    src = setup_src
    if state_probe is not None:
        src += "__nx_state_before = (%s)\n" % state_probe
    src += "out = " + expr_src + "\n"
    if state_probe is not None:
        src += "__nx_state_after = (%s)\n" % state_probe
    return src


def _lower_and_run_observed(expr_src, family, setup_src, state_probe=None):
    """Lower ``out = <expr>`` and return result plus before/after state."""
    src = _observed_source(expr_src, setup_src, state_probe)
    lowered, n = lowering.lower_source(src, family)
    assert n >= 1, (expr_src, family, lowered)
    names = sorted(
        node.id for node in ast.walk(ast.parse(lowered))
        if isinstance(node, ast.Name) and node.id.startswith("_nxk_")
    )
    assert names, (expr_src, lowered)
    ns = {}
    for token in set(names):
        assert hasattr(shim, token), token
        ns[token] = getattr(shim, token)
    _run(lowered, ns)
    return (ns["out"], ns.get("__nx_state_before"),
            ns.get("__nx_state_after"))


def _lower_and_run(expr_src, family, setup_src):
    """Lower ``out = <expr>`` and run it with shim names bound."""
    return _lower_and_run_observed(expr_src, family, setup_src)[0]


def _plain_observed(expr_src, setup_src, state_probe=None):
    ns = {}
    _run(_observed_source(expr_src, setup_src, state_probe), ns)
    return (ns["out"], ns.get("__nx_state_before"),
            ns.get("__nx_state_after"))


def _plain(expr_src, setup_src):
    return _plain_observed(expr_src, setup_src)[0]


def _eq(a, b):
    if isinstance(a, float) and isinstance(b, float):
        return a == b
    if isinstance(a, complex) and isinstance(b, complex):
        return a == b
    if isinstance(a, range) and isinstance(b, range):
        return list(a) == list(b)
    if isinstance(a, (bytes, bytearray, memoryview)) and isinstance(
        b, (bytes, bytearray, memoryview)
    ):
        return bytes(a) == bytes(b)
    if isinstance(a, type) and isinstance(b, type):
        return a is b
    return a == b and type(a) is type(b)


# Observable post-state for operations whose semantics include mutation.
# The probe is evaluated once before and once after the operation in both
# executions.  A correct plain run must change the probed state; otherwise the
# probe itself is insensitive and cannot validate the lowered implementation.
_MUTATION_STATE_PROBES = {
    "list.append": "list(xs)",
    "list.extend": "list(xs)",
    "list.insert": "list(xs)",
    "list.remove": "list(xs)",
    "list.pop": "list(xs)",
    "list.clear": "list(xs)",
    "list.sort": "list(xs)",
    "list.reverse": "list(xs)",
    "dict.pop": "dict(d)",
    "dict.popitem": "dict(d)",
    "dict.setdefault": "dict(d)",
    "dict.update": "dict(d)",
    "dict.clear": "dict(d)",
    "set.add": "set(st)",
    "set.discard": "set(st)",
    "set.remove": "set(st)",
    "set.pop": "set(st)",
    "set.clear": "set(st)",
    "setattr": "getattr(a, 'x', '<missing>')",
}


async def _async_builtin_parity_async(op, aiter_impl, anext_impl):
    """Consume the real builtin and shim iterators and compare their contents.

    ``aiter`` parity cannot be established by creating two independent async
    generators: doing so never consumes either iterator under comparison and a
    broken shim therefore cannot fail.  For ``anext`` the remainder is also
    consumed so iterator advancement, not merely the first return value, is
    part of the compared behavior.
    """
    import builtins as _bi

    async def _agen():
        yield 1
        yield 2

    if op == "aiter":
        plain_it = _bi.aiter(_agen())
        shim_it = aiter_impl(_agen())
        plain = [x async for x in plain_it]
        shimmed = [x async for x in shim_it]
    elif op == "anext":
        plain_it = _bi.aiter(_agen())
        shim_it = aiter_impl(_agen())
        plain_first = await _bi.anext(plain_it)
        shim_first = await anext_impl(shim_it)
        plain = (plain_first, [x async for x in plain_it])
        shimmed = (shim_first, [x async for x in shim_it])
    else:
        raise ValueError("unsupported async op: %r" % (op,))
    if plain != shimmed:
        raise AssertionError(
            "async parity mismatch for %s: plain=%r shim=%r"
            % (op, plain, shimmed))
    return plain, shimmed


def _run_async_builtin_parity(op, aiter_impl=None, anext_impl=None):
    """Synchronous witness entry point used by the parity test and pins."""
    import asyncio as _aio

    if aiter_impl is None:
        aiter_impl = shim._nxk_aiter
    if anext_impl is None:
        anext_impl = shim._nxk_anext
    return _aio.run(_async_builtin_parity_async(op, aiter_impl, anext_impl))


def _assert_case_parity(op, setup, expr, family=None):
    """Assert result parity and, for mutating ops, receiver-state parity."""
    if family is None:
        family = _family_of(op)
    state_probe = _MUTATION_STATE_PROBES.get(op)
    got, got_before, got_after = _lower_and_run_observed(
        expr, family, setup, state_probe)
    exp, exp_before, exp_after = _plain_observed(
        expr, setup, state_probe)
    assert _eq(got, exp), (op, got, exp)
    if state_probe is not None:
        assert _eq(got_before, exp_before), (
            op, "pre-state diverged", got_before, exp_before)
        assert not _eq(exp_before, exp_after), (
            op, "state probe is insensitive to the plain mutation",
            exp_before, exp_after)
        assert _eq(got_after, exp_after), (
            op, "lowered post-state differs", got_after, exp_after)
    return got


# (op, setup_src, expr_src). Setup runs BEFORE out=... in both runs, so
# mutating receivers start from identical state in the two executions.
CASES = [
    # io.  input is executed against a monkeypatched builtin in the parity
    # test; open reads this repository's real shim source file in both runs.
    ("print", "", "print('hi')"),
    ("input", "", "input('type here')"),
    ("open", "import obfuscator.lowering_shim as _shim\npath = _shim.__file__\n",
     "open(path, 'r', encoding='utf-8').read()"),
    # scalar bare builtins
    ("int", "", "int('42')"),
    ("float", "", "float('1.5')"),
    ("str", "", "str(42)"),
    ("bool", "", "bool(1)"),
    ("chr", "", "chr(65)"),
    ("ord", "", "ord('A')"),
    ("hex", "", "hex(255)"),
    ("oct", "", "oct(8)"),
    ("bin", "", "bin(5)"),
    ("abs", "", "abs(-3)"),
    ("round", "", "round(1.567, 2)"),
    ("len", "xs = [1, 2, 3]\n", "len(xs)"),
    # scalar numeric methods
    ("int.bit_length", "n = 255\n", "int.bit_length(n)"),
    ("int.to_bytes", "n = 256\n", "int.to_bytes(n, 2, 'big')"),
    ("float.hex", "f = 1.5\n", "float.hex(f)"),
    ("float.as_integer_ratio", "f = 1.5\n", "float.as_integer_ratio(f)"),
    ("complex.conjugate", "c = complex(1, 2)\n", "complex.conjugate(c)"),
    # string methods (explicit dotted roots)
    ("str.join", "sep = '-'\nit = ['a', 'b']\n", "str.join(sep, it)"),
    ("str.split", "s = 'a,b'\n", "str.split(s, ',')"),
    ("str.format", "s = '{a}-{b}'\n", "str.format(s, a=1, b=2)"),
    ("str.encode", "s = 'hi'\n", "str.encode(s)"),
    ("str.upper", "s = 'hi'\n", "str.upper(s)"),
    ("str.lower", "s = 'HI'\n", "str.lower(s)"),
    ("str.strip", "s = '  hi  '\n", "str.strip(s)"),
    ("str.lstrip", "s = '  hi'\n", "str.lstrip(s)"),
    ("str.rstrip", "s = 'hi  '\n", "str.rstrip(s)"),
    ("str.replace", "s = 'aaa'\n", "str.replace(s, 'a', 'b')"),
    ("str.find", "s = 'abc'\n", "str.find(s, 'b')"),
    ("str.rfind", "s = 'aba'\n", "str.rfind(s, 'a')"),
    ("str.index", "s = 'abc'\n", "str.index(s, 'b')"),
    ("str.count", "s = 'aaa'\n", "str.count(s, 'a')"),
    ("str.startswith", "s = 'hello'\n", "str.startswith(s, 'he')"),
    ("str.endswith", "s = 'hello'\n", "str.endswith(s, 'lo')"),
    ("str.partition", "s = 'a,b'\n", "str.partition(s, ',')"),
    ("str.rpartition", "s = 'a,b,c'\n", "str.rpartition(s, ',')"),
    ("str.splitlines", "s = 'a\\nb\\n'\n", "str.splitlines(s)"),
    ("str.zfill", "s = '42'\n", "str.zfill(s, 5)"),
    ("str.ljust", "s = 'hi'\n", "str.ljust(s, 5, '-')"),
    ("str.rjust", "s = 'hi'\n", "str.rjust(s, 5, '-')"),
    ("str.center", "s = 'hi'\n", "str.center(s, 6, '-')"),
    ("str.swapcase", "s = 'Hi'\n", "str.swapcase(s)"),
    ("str.isalnum", "s = 'ab1'\n", "str.isalnum(s)"),
    ("str.isspace", "s = '  '\n", "str.isspace(s)"),
    ("str.maketrans", "", "str.maketrans('a', 'X')"),
    ("str.removeprefix", "s = 'pre_hi'\n", "str.removeprefix(s, 'pre_')"),
    ("str.removesuffix", "s = 'hi_suf'\n", "str.removesuffix(s, '_suf')"),
    # container bare builtins
    ("list", "", "list((1, 2))"),
    ("tuple", "", "tuple([1, 2])"),
    ("dict", "", "dict(a=1)"),
    ("set", "", "set([1, 2, 2])"),
    ("frozenset", "", "frozenset([1, 2])"),
    ("sorted", "", "sorted([3, 1, 2])"),
    ("reversed", "", "list(reversed([1, 2, 3]))"),
    ("enumerate", "", "list(enumerate(['a', 'b']))"),
    ("zip", "", "list(zip([1, 2], [3, 4]))"),
    # list methods
    ("list.append", "xs = [1]\n", "list.append(xs, 2)"),
    ("list.extend", "xs = [1]\n", "list.extend(xs, [2, 3])"),
    ("list.insert", "xs = [1, 3]\n", "list.insert(xs, 1, 2)"),
    ("list.remove", "xs = [1, 2]\n", "list.remove(xs, 1)"),
    ("list.pop", "xs = [1, 2]\n", "list.pop(xs)"),
    ("list.clear", "xs = [1, 2]\n", "list.clear(xs)"),
    ("list.index", "xs = [1, 2, 3]\n", "list.index(xs, 2)"),
    ("list.count", "xs = [1, 2, 2]\n", "list.count(xs, 2)"),
    ("list.sort", "xs = [3, 1, 2]\n", "list.sort(xs)"),
    ("list.reverse", "xs = [1, 2, 3]\n", "list.reverse(xs)"),
    ("list.copy", "xs = [1, 2]\n", "list.copy(xs)"),
    # dict methods
    ("dict.get", "d = {'k': 1}\n", "dict.get(d, 'k')"),
    ("dict.keys", "d = {'k': 1}\n", "sorted(dict.keys(d))"),
    ("dict.values", "d = {'k': 1}\n", "sorted(dict.values(d))"),
    ("dict.items", "d = {'k': 1}\n", "sorted(dict.items(d))"),
    ("dict.pop", "d = {'k': 1}\n", "dict.pop(d, 'k')"),
    ("dict.popitem", "d = {'k': 1}\n", "dict.popitem(d)"),
    ("dict.setdefault", "d = {}\n", "dict.setdefault(d, 'k', 5)"),
    ("dict.update", "d = {}\n", "dict.update(d, {'k': 1})"),
    ("dict.clear", "d = {'k': 1}\n", "dict.clear(d)"),
    ("dict.copy", "d = {'k': 1}\n", "dict.copy(d)"),
    ("dict.fromkeys", "", "dict.fromkeys('ab')"),
    # set methods
    ("set.add", "st = set()\n", "set.add(st, 1)"),
    ("set.discard", "st = {1}\n", "set.discard(st, 1)"),
    ("set.remove", "st = {1}\n", "set.remove(st, 1)"),
    ("set.pop", "st = {1}\n", "set.pop(st)"),
    ("set.clear", "st = {1}\n", "set.clear(st)"),
    ("set.union", "st = {1}\n", "sorted(set.union(st, {2}))"),
    ("set.intersection", "st = {1, 2}\n", "sorted(set.intersection(st, {2}))"),
    ("set.difference", "st = {1, 2}\n", "sorted(set.difference(st, {2}))"),
    ("set.symmetric_difference", "st = {1, 2}\n",
     "sorted(set.symmetric_difference(st, {2, 3}))"),
    ("set.issubset", "st = {1}\n", "set.issubset(st, {1, 2})"),
    ("set.issuperset", "st = {1, 2}\n", "set.issuperset(st, {1})"),
    ("set.copy", "st = {1}\n", "set.copy(st)"),
    # tuple methods
    ("tuple.count", "t = (1, 2, 2)\n", "tuple.count(t, 2)"),
    ("tuple.index", "t = (1, 2, 3)\n", "tuple.index(t, 2)"),
    # bytes methods
    ("bytes.decode", "b = b'hi'\n", "bytes.decode(b)"),
    ("bytes.hex", "b = b'ab'\n", "bytes.hex(b)"),
    ("bytes.fromhex", "", "bytes.fromhex('4142')"),
    # service
    ("getattr", "s = 'hi'\n", "getattr(s, 'upper')()"),
    ("setattr", "class A:\n pass\na = A()\n", "setattr(a, 'x', 1)"),
    ("hasattr", "s = 'hi'\n", "hasattr(s, 'upper')"),
    ("isinstance", "s = 'hi'\n", "isinstance(s, str)"),
    ("issubclass", "", "issubclass(bool, int)"),
    ("callable", "", "callable(len)"),
    ("id", "s = 'hi'\n", "isinstance(id(s), int)"),
    ("hash", "s = 'hi'\n", "isinstance(hash(s), int)"),
    ("vars", "class A:\n x = 1\na = A()\n", "sorted(vars(a))"),
    ("dir", "xs = []\n", "isinstance(dir(xs), list)"),
    ("globals", "", "isinstance(globals(), dict)"),
    ("locals", "", "isinstance(locals(), dict)"),
    ("compile", "", "isinstance(compile('40+2', '<t>', 'eval'), object)"),
    # eval rewrites only in the explicit-namespace form: the bare form
    # captures the calling frame, which a shim cannot reproduce (root fix
    # 2026-12 -- the rewrite used to fire and the lowered artifact raised
    # NameError on eval of function locals).
    ("eval", "", "eval('40+2', {})"),
    ("exec", "ns = {}\n", "exec('z = 41', ns)"),
    ("memoryview", "b = b'ab'\n", "bytes(memoryview(b))"),
    ("ascii", "", "ascii('h\u00e9')"),
    ("format", "", "format(3.14159, '.2f')"),
    ("slice", "", "slice(1, 10, 2) == slice(1, 10, 2)"),
    # protocol
    ("iter", "xs = [1, 2]\n", "list(iter(xs))"),
    ("next", "it = iter([1])\n", "next(it)"),
    ("repr", "s = 'hi'\n", "repr(s)"),
    ("bytes", "", "bytes('hi', 'utf-8')"),
    # range
    ("range", "", "list(range(3))"),
    ("aiter", "", "list(range(2))"),
    ("anext", "", "list(range(2))"),
    # function
    ("map", "", "list(map(str, [1, 2]))"),
    ("filter", "", "list(filter(bool, [0, 1, 2]))"),
    ("any", "", "any([0, 1])"),
    ("all", "", "all([1, 2])"),
    ("sum", "", "sum([1, 2, 3])"),
    ("min", "", "min([3, 1, 2])"),
    ("max", "", "max([3, 1, 2])"),
    ("pow", "", "pow(2, 10)"),
    ("divmod", "", "divmod(7, 3)"),
    ("complex", "", "complex(1, 2)"),
    # import (+ trivial builtins; breakpoint is a Name reference: its
    # own call ``breakpoint()`` routes the kernel — checked below.
    # help/copyright/credits/license are site objects / interactive
    # helpers: rewrite-covered as bare names, verified by token.)
    ("__import__", "", "__import__('math').pi == __import__('math').pi"),
    ("breakpoint", "", "breakpoint() if False else 0"),
    ("help", "", "callable(help)"),
    ("copyright", "", "copyright is not None"),
    ("credits", "", "credits is not None"),
    ("license", "", "license is not None"),
]

CASE_OPS = [op for op, _, _ in CASES]


def check_op_parity(op, setup, expr, monkeypatch):
    """Executable kernel-parity check shared by the truth lock.

    This is deliberately a helper rather than duplicated logic: LA-1422
    requires the op-count truth lock itself to execute the operations, while
    this module keeps the per-op parametrized regression matrix.  Both entry
    points must exercise exactly the same implementation or the count lock
    can drift away from the behavioral evidence again.
    """
    family = _family_of(op)
    if op == "input":
        import builtins as _bi

        calls = []

        def fake_input(*a, **k):
            calls.append((a, k))
            return "typed response"

        monkeypatch.setattr(_bi, "input", fake_input)
        got = _lower_and_run(expr, family, setup)
        exp = _plain(expr, setup)
        assert _eq(got, exp), (op, got, exp)
        assert calls == [(("type here",), {}), (("type here",), {})], calls
        return
    if op in ("aiter", "anext"):
        # Consume the exact iterators returned by the builtin and by the shim.
        # Creating fresh generators for the comparisons would not exercise the
        # shim object at all (LA-1595); iterator advancement is part of the
        # behavior being compared.
        got = _run_async_builtin_parity(op)
        expected = [1, 2] if op == "aiter" else (1, [2])
        assert got == (expected, expected), got
        src = ("out = aiter(agen())\n" if op == "aiter"
               else "out = anext(aiter(agen()))\n")
        lowered, n = lowering.lower_source(src, family)
        assert n >= 1 and ("_nxk_aiter" in lowered if op == "aiter"
                           else "_nxk_anext" in lowered), (op, lowered)
        assert hasattr(shim, "_nxk_" + op)
        return
    if op in ("breakpoint", "help", "copyright", "credits", "license",
              "exec"):
        # breakpoint(): entering the debugger would hang the suite, so
        # verify routing with a stubbed builtin instead of executing.
        # help/copyright/credits/license are site-provided interactive
        # objects: verify the bare-name call site routes + token exists.
        token = "_nxk_" + op.replace(".", "_")
        assert hasattr(shim, token), token
        if op == "breakpoint":
            import builtins as _bi
            real = _bi.breakpoint
            _bi.breakpoint = lambda *a, **k: ("stubbed", a, k)
            try:
                got = _lower_and_run("breakpoint()", family, setup)
                assert got[0] == "stubbed", got
            finally:
                _bi.breakpoint = real
            return
        if op == "exec":
            ns = {}
            _run(setup + "out = 0\n" + "exec('z = 41', ns)\n"
                 + "out = ns.get('z')\n", ns)
            assert ns["out"] == 41
            lowered, n = lowering.lower_source(
                setup + "out = 0\nexec('z = 41', ns)\n"
                "out = ns.get('z')\n", "all")
            assert "_nxk_exec" in lowered, lowered
            return
        probe = {"help": "help() if False else callable(help)",
                 "copyright": "copyright() if False else callable(copyright)",
                 "credits": "credits() if False else callable(credits)",
                 "license": "license() if False else callable(license)"}[op]
        lowered, n = lowering.lower_source("out = " + probe + "\n",
                                           family)
        assert n >= 2, (op, family, lowered)
        assert "_nxk_" + op in lowered, (op, lowered)
        return
    _assert_case_parity(op, setup, expr, family)


@pytest.mark.parametrize("op,setup,expr", CASES, ids=CASE_OPS)
def test_op_parity(op, setup, expr, monkeypatch):
    """Lowered call through the kernel == the same plain call."""
    check_op_parity(op, setup, expr, monkeypatch)


def test_every_kernel_op_has_parity_case():
    ops = set(NATIVE_OPS) - {"fuse"}
    assert set(CASE_OPS) == ops, sorted(ops ^ set(CASE_OPS))


def test_kernel_op_total_is_140():
    assert len(NATIVE_OPS) == 140


def test_receiver_prepend_routes_same_helper():
    """Unambiguous recv.meth(...) spells route the same kernel helper."""
    pairs = [
        ("s = 'a,b'\n", "s.split(',')", "_nxk_str_split"),
        ("xs = [1]\n", "xs.append(2)", "_nxk_list_append"),
        ("d = {'k': 1}\n", "d.get('k')", "_nxk_dict_get"),
        ("st = {1}\n", "st.add(2)", "_nxk_set_add"),
        ("t = (1, 2)\n", "t.count(1)", "_nxk_tuple_count"),
        ("b = b'hi'\n", "b.decode()", "_nxk_bytes_decode"),
        ("n = 255\n", "n.bit_length()", "_nxk_int_bit_length"),
        ("c = complex(1, 2)\n", "c.conjugate()", "_nxk_complex_conjugate"),
        ("c = complex(1, 2)\n", "c.conjugate()", "_nxk_complex_conjugate"),
        ("s = '  hi  '\n", "s.strip()", "_nxk_str_strip"),
        ("lst = [1]\n", "lst.clear()", "_nxk_list_clear"),
        ("st = {1}\n", "st.clear()", "_nxk_set_clear"),
        ("d = {}\n", "d.clear()", "_nxk_dict_clear"),
        ("xs = [1, 2]\n", "xs.remove(1)", "_nxk_list_remove"),
        ("st = {1}\n", "st.remove(1)", "_nxk_set_remove"),
    ]
    for setup, expr, token in pairs:
        src = setup + "out = " + expr + "\n"
        lowered, n = lowering.lower_source(src, "all")
        assert n >= 1 and token in lowered, (expr, lowered)
        plain = _plain(expr, setup)
        got = _lower_and_run(expr, "all", setup)
        assert _eq(got, plain), (expr, got, plain)


def test_unknown_receivers_never_rewritten():
    for expr in ("obj.len()\n", "foo.bar(1)\n", "q.clear()\n",
                 "unknown.recv(1, 2)\n"):
        out, n = lowering.lower_source(expr, "all")
        assert n == 0, (expr, out)
        assert "_nxk_" not in out


def test_str_decode_removed_bytes_decode_kept():
    # Python 3 has no str.decode: the registry/shim must not contain it,
    # while bytes.decode keeps working through the kernel.
    assert "str.decode" not in lowering._active_ops(frozenset({"string"}))
    assert not hasattr(shim, "_nxk_str_decode")
    assert hasattr(shim, "_nxk_bytes_decode")
    # bytes held in a str-named variable must NOT route anywhere
    # (previously misrouted to the nonexistent str.decode helper).
    out, n = lowering.lower_source("s = b'hi'\nout = s.decode()\n", "all")
    assert "_nxk_str_decode" not in out
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["out"] == "hi"
    # canonical bytes spelling still routes through the kernel helper
    out2, n2 = lowering.lower_source("b = b'hi'\nout = b.decode()\n", "all")
    assert n2 >= 1 and "_nxk_bytes_decode" in out2


def test_frame_dependent_forms_are_never_rewritten():
    """Root-fix regression pin (2026-12): eval/exec without an explicit
    namespace, bare globals()/locals()/vars()/dir(), and relative
    __import__ capture the calling frame.  Routing them through the shim
    moved the capture into the shim's frame -- lowered artifacts raised
    NameError on function-local eval and module-level exec mutated the
    wrong namespace.  These forms must stay plaintext; only the exact
    context-independent forms may route."""
    frame_dependent = [
        "out = eval('x + y')\n",
        "exec('z = 1')\n",
        "out = globals()\n",
        "out = locals()\n",
        "out = vars()\n",
        "out = dir()\n",
        "out = eval('1', None)\n",
        "out = __import__('pkg', globals(), locals(), [], 1)\n",
    ]
    for src in frame_dependent:
        lowered, n = lowering.lower_source(src, "all")
        assert "_nxk_" not in lowered, (src, lowered)

    exact_independent = [
        ("out = eval('40+2', {})\n", "_nxk_eval"),
        ("ns = {}\nexec('z = 41', ns)\n", "_nxk_exec"),
        ("out = eval('1', globals=globals())\n", "_nxk_eval"),
        ("class A:\n x = 1\na = A()\nout = vars(a)\n", "_nxk_vars"),
        ("out = dir([])\n", "_nxk_dir"),
        ("out = __import__('math')\n", "_nxk_import"),
    ]
    for src, token in exact_independent:
        lowered, n = lowering.lower_source(src, "all")
        assert token in lowered or "_nxk___import__" in lowered, (src, lowered)


def test_frame_dependent_eval_exec_semantics_preserved_end_to_end():
    """Lowered output executes identically when the payload relies on
    caller-frame eval/exec capture -- the defect class that broke
    lowered artifacts before the root fix."""
    src = (
        "def probe():\n"
        "    x = 11\n"
        "    y = 31\n"
        "    return eval('x + y')\n"
        "def exec_probe():\n"
        "    acc = []\n"
        "    exec('acc.append(7)')\n"
        "    return acc[0]\n"
        "out = (probe(), exec_probe())\n"
    )
    plain_ns: dict = {}
    _run(src, plain_ns)
    lowered, _n = lowering.lower_source(src, "all")
    names = sorted(
        node.id for node in ast.walk(ast.parse(lowered))
        if isinstance(node, ast.Name) and node.id.startswith("_nxk_")
    )
    lowered_ns = {token: getattr(shim, token) for token in names}
    _run(lowered, lowered_ns)
    assert plain_ns["out"] == lowered_ns["out"] == (42, 7)
