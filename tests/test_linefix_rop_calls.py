"""LA-827: call chains load the callee into rax before the call gadget.

The chain appended the `call rax` gadget address with NOTHING loaded
into rax -- the call target was whatever stale value the argument pops
left behind.  Unknown callees silently used the gadget's own synthetic
address as the target.  Correct construction: pop-rax callee first,
then the call gadget; unknown callees fail uncompilable.
"""
import ast
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _setup():
    from scripts.rop.rop_compiler import RopCompiler, GadgetFinder
    finder = GadgetFinder()
    finder.find_gadgets()
    return RopCompiler(finder=finder), finder


def _call_addr(finder):
    for g in finder.all_gadgets:
        if "call rax" in "; ".join(g.instructions):
            return g.address
    return None


def test_callee_loaded_before_call_gadget():
    compiler, finder = _setup()
    compiler._var_map = {"helper": 0x5000}
    compiler._compile_call_expr(ast.parse("helper(1)", mode="eval").body)
    entries = list(compiler._chain.entries)
    addr = _call_addr(finder)
    assert addr in entries, "call gadget must be invoked"
    i = entries.index(addr)
    assert entries[i - 1] == 0x5000, \
        "the callee must be popped into rax first -- stale rax was LA-827"
    assert not compiler.warnings


def test_unknown_callee_fails_uncompilable():
    compiler, _finder = _setup()
    compiler._var_map = {}
    compiler._compile_call_expr(ast.parse("missing_fn(1)", mode="eval").body)
    assert any("unknown-call-target" in w for w in compiler.warnings), \
        "unknown callees silently targeting stale rax was LA-827"


def test_no_hardcoded_gadget_as_target():
    src = open(ROOT + "/scripts/rop/rop_compiler.py", encoding="utf-8").read()
    fn = src[src.index("def _compile_call_expr"):src.index("def _get_call_name")]
    assert "target = 0x4010A2" not in fn, \
        "the synthetic gadget address is not a callee target"
