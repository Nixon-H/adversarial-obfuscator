"""LA-705: payload dispersal implements real dispersed execution.

The pre-fix chopped sequential bodies into contiguous statement groups:
bare unwrapped statements, first/last-statement-only variable analysis,
no executable contexts, no dependency resolution.  Slices are now real
functions receiving threaded state and returning dataflow-derived
outputs; returns rewrite to bindings; loop/with/except targets and
builtins are correctly excluded from inputs.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _run_chain(src, num_slices, init_state):
    from scripts.payload.dispersal import PayloadDisperser
    d = PayloadDisperser(seed=1)
    state = dict(init_state)
    slices = d.disperse(src, num_slices=num_slices)
    for s in slices:
        ns = {}
        exec(compile(s.source, f"s{s.index}", "exec"), ns)
        state.update(ns[f"slice_{s.index}"](state))
    return state, slices


def test_arithmetic_chain_semantics_preserved():
    src = ("def payload(data):\n    x = data * 2\n    y = x + 1\n"
           "    z = y * 3\n    return z\n")
    state, _ = _run_chain(src, 3, {"data": 5})
    assert state.get("_slice_return") == 33, \
        "dispersed execution must preserve the original function semantics"


def test_control_flow_chain_preserved():
    src = ("def payload2(n):\n    total = 0\n    for i in range(n):\n"
           "        total += i\n    result = total * 2\n    return result\n")
    state, _ = _run_chain(src, 2, {"n": 10})
    assert state.get("_slice_return") == 90


def test_slices_are_executable_wrappers():
    src = "def p(d):\n    a = d\n    b = a\n    return b\n"
    _, slices = _run_chain(src, 2, {"d": 1})
    for s in slices:
        assert s.source.startswith("def slice_"), \
            "bare statement sequences are not executable contexts -- that was LA-705"


def test_dataflow_inputs_correct():
    from scripts.payload.dispersal import PayloadDisperser
    import ast
    d = PayloadDisperser(seed=1)
    stmts = ast.parse("for i in range(3):\n    x = i\n").body
    inputs, outputs = d._dataflow_vars(stmts)
    assert "i" not in inputs, "loop targets bind within the statement"
    assert "range" not in inputs, "builtins are not threaded inputs"
    assert "x" in outputs
