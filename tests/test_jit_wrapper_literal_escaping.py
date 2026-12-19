"""Regression pins for the JIT-wrapper ciphertext literal escaping fix.

Root cause proven in the 2026-12-11 windows py3.14 lane failure
(test_decoy_api_options_forwarded, TypeError: not all arguments converted
during string formatting): _make_python_jit_wrapper embedded XOR
ciphertext into a double-quoted literal with only unicode_escape
processing, and unicode_escape does not escape the quote byte itself.
For the keys whose ciphertext contains 0x22 the literal terminated
early and the remaining ciphertext spilled into executable code —
either syntactically invalid (ast.parse raised inside a bare except and
the JIT wrapper silently never applied — a coverage hole) or
valid-but-wrong (spilled bytes parsed as `% 4` applied to specifier-less
ciphertext — the CI failure).  These pins lock the fix: ciphertext
containing quote bytes must round-trip exactly.
"""
import ast
import inspect
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import obfuscator.core.transforms as T  # noqa: E402


def _owner():
    for name in dir(T):
        obj = getattr(T, name)
        if inspect.isclass(obj) and hasattr(obj, "_make_python_jit_wrapper"):
            return obj
    raise AssertionError("_make_python_jit_wrapper owner class missing")


def _quote_key(func_src):
    for key in range(1, 256):
        ct = "".join(chr(ord(c) ^ key) for c in func_src)
        if '"' in ct:
            return key
    raise AssertionError("no quote-producing key found — test invariant broken")


def test_ciphertext_with_quote_byte_roundtrips_exactly():
    func_src = 'def foo(x):\n    a = x + 1\n    return a\n'
    key = _quote_key(func_src)
    inst = _owner().__new__(_owner())
    node = ast.parse(func_src).body[0]
    wrapper = inst._make_python_jit_wrapper(node, func_src, key, "_nx_tmpl_0", set())
    # pre-fix corruption case one: the wrapper would not even parse.
    tree = ast.parse(wrapper)
    assert tree is not None
    ns = {}
    exec(compile(wrapper, "<w>", "exec"), ns)
    # semantic correctness: the JIT wrapper must reproduce the function.
    assert ns["foo"](2) == 3
    assert ns["foo"](10) == 11


def test_no_unescaped_quote_in_emitted_literal():
    func_src = 'def foo(x):\n    a = x + 1\n    return a\n'
    key = _quote_key(func_src)
    ct = "".join(chr(ord(c) ^ key) for c in func_src)
    assert '"' in ct  # pin the non-vacuity precondition itself
    inst = _owner().__new__(_owner())
    node = ast.parse(func_src).body[0]
    wrapper = inst._make_python_jit_wrapper(node, func_src, key, "_nx_tmpl_0", set())
    line = [ln for ln in wrapper.splitlines() if "_nx_tmpl_0" in ln and "=" in ln][0]
    # the literal segment must not contain a bare quote that terminates it
    literal = line.split("=", 1)[1].strip()
    body = literal[1:-1]
    assert '\\"' in body or '"' not in body.replace('\\"', "")


def test_roundtrip_across_all_keys():
    func_src = 'def bar(y):\n    b = y * 3\n    c = b - 1\n    return c\n'
    inst = _owner().__new__(_owner())
    node = ast.parse(func_src).body[0]
    for key in range(1, 256):
        wrapper = inst._make_python_jit_wrapper(node, func_src, key, "_nx_tmpl_0", set())
        ast.parse(wrapper)  # must parse for EVERY key — no silent loss
        ns = {}
        exec(compile(wrapper, "<w>", "exec"), ns)
        assert ns["bar"](4) == 11, key
