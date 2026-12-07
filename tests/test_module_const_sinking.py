"""Regression tests for the namespace-introspection crack fixed 2026-12-03.

Measured attack on the openkodo scenario campaign: a Cython-compiled carrier
keeps module-level string constants as plain entries in the module __dict__;
importing the carrier -- even when access gates refuse to execute -- leaks
the material via namespace introspection. ModuleConstSinking inlines those
constants into the function bodies that read them so they never materialize
in the module namespace.
"""
import ast
import textwrap

from obfuscator.core.transforms import ModuleConstSinking
from obfuscator.core.sources import apply_ast_mutation


def _run(src):
    tree = ast.parse(textwrap.dedent(src))
    sinker = ModuleConstSinking()
    tree = sinker.run(tree)
    return ast.unparse(tree), sinker.sunk


def _exec_ns(src):
    ns = {}
    exec(compile(textwrap.dedent(src), '<t>', 'exec'), ns)
    return ns


def test_simple_const_sunk_and_binding_removed():
    out, sunk = _run('''
        SECRET = "topsecret-value"
        def reveal():
            return SECRET
    ''')
    assert sunk == 1
    assert 'SECRET = ' not in out
    assert "'topsecret-value'" in out or '"topsecret-value"' in out
    ns = _exec_ns(out)
    assert 'SECRET' not in ns
    assert ns['reveal']() == "topsecret-value"


def test_multiple_uses_all_inlined():
    out, sunk = _run('''
        KEY = "k-v"
        def a():
            return KEY + KEY
        def b():
            return len(KEY)
    ''')
    assert sunk == 1
    assert 'KEY = ' not in out
    ns = _exec_ns(out)
    assert 'KEY' not in ns
    assert ns['a']() == "k-vk-v"
    assert ns['b']() == 3


def test_module_level_use_bails():
    out, sunk = _run('''
        TOKEN = "t"
        print(TOKEN)
        def f():
            return TOKEN
    ''')
    assert sunk == 0
    assert 'TOKEN = ' in out


def test_store_use_bails():
    out, sunk = _run('''
        V = "x"
        def f():
            global V
            V = "y"
            return V
    ''')
    assert sunk == 0


def test_identity_comparison_bails():
    out, sunk = _run('''
        S = "sentinel"
        def f(x):
            return x is S
    ''')
    assert sunk == 0


def test_class_body_use_bails_but_method_use_sinks():
    # direct class-body read -> bail
    out, sunk = _run('''
        C = "cv"
        class X:
            v = C
    ''')
    assert sunk == 0
    # method read -> sinks
    out2, sunk2 = _run('''
        C = "cv"
        class X:
            def m(self):
                return C
    ''')
    assert sunk2 == 1
    ns = _exec_ns(out2)
    assert 'C' not in ns
    assert ns['X']().m() == "cv"


def test_default_arg_use_bails():
    out, sunk = _run('''
        D = "dv"
        def f(x=D):
            return x
    ''')
    assert sunk == 0


def test_dunder_names_never_sunk():
    out, sunk = _run('''
        __version__ = "1.0"
        def f():
            return __version__
    ''')
    assert sunk == 0
    assert '__version__' in out


def test_bytes_const_sunk():
    out, sunk = _run('''
        B = b"raw-bytes"
        def f():
            return B
    ''')
    assert sunk == 1
    ns = _exec_ns(out)
    assert ns['f']() == b"raw-bytes"


def test_end_to_end_mutation_leaves_no_module_binding():
    src = textwrap.dedent('''
        SIMSECRET = "sim-value-123"
        def main():
            return SIMSECRET
        if __name__ == "__main__":
            print(main())
    ''')
    mutated = apply_ast_mutation(src, {'opt_level': 1, 'symbol_rename': False,
                                       'anti_rea': False, 'enhanced_junk': False})
    if isinstance(mutated, tuple):
        mutated = mutated[0]
    ns = {}
    exec(compile(mutated, '<m>', 'exec'), ns)
    assert 'SIMSECRET' not in ns
    assert ns['main']() == "sim-value-123"


def test_level_zero_does_not_sink():
    src = 'SECRET = "x"\ndef f():\n    return SECRET\n'
    out = apply_ast_mutation(src, {'opt_level': 0})
    if isinstance(out, tuple):
        out = out[0]
    # no transforms at level 0: the module-level binding must survive
    assert 'SECRET' in out and '=' in out
    ns = {}
    exec(compile(out, '<z>', 'exec'), ns)
    # LA-1348: `or 'SECRET' in out` was vacuous -- the line above already
    # proved the identifier survives in source text. Level zero performs
    # no transforms, so the binding must execute to its exact value.
    assert ns.get('SECRET') == 'x', (
        "level-zero output lost or corrupted the SECRET binding: %r"
        % ns.get('SECRET'))
