"""Comparisons must not put a string literal or a wrong type into `icmp`.

Two defects lived here:

* ``x == "literal"`` emitted ``eq i32 %x, "literal"``.  LLVM has no bare
  string value, so the whole llvmgen stage died with "string literal used
  as a value" -- for every payload, because the obfuscator injects
  ``__name__ == "__main__"`` into every module.
* ``a is not b`` forced ``ptr`` on the operands, emitting
  ``icmp ne ptr %i32handle, ...`` which llc rejects with "defined with
  type 'i32' but expected 'ptr'".

Both are pinned here at the IR-text level, which is where they surfaced.
"""
import ast
import sys
import os


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from irgen.compile import compile_py_to_ir  # noqa: E402


def _ir(source):
    module = compile_py_to_ir(source)
    return module.to_text() if hasattr(module, "to_text") else str(module)


def test_string_literal_comparison_emits_a_runtime_call():
    ir = _ir('name = "x"\nflag = name == "__main__"\n')
    assert "__builtin_str_eq" in ir
    # The literal must never appear as an icmp operand.
    for line in ir.splitlines():
        if "icmp" in line:
            assert '"' not in line, f"string literal in icmp: {line.strip()}"


def test_string_literal_not_equal_negates_the_helper():
    ir = _ir('name = "x"\nflag = name != "__main__"\n')
    assert "__builtin_str_eq" in ir
    for line in ir.splitlines():
        if "icmp" in line:
            assert '"' not in line, f"string literal in icmp: {line.strip()}"


def test_two_string_literals_still_fold():
    """Both sides constant is decidable at compile time -- no call needed."""
    ir = _ir('flag = "__main__" == "__main__"\n')
    assert "__builtin_str_eq" not in ir


def test_is_not_does_not_force_pointer_type():
    ir = _ir("a = 1\nb = 2\nflag = a is not b\n")
    for line in ir.splitlines():
        if "icmp" in line:
            assert "icmp ne ptr" not in line, (
                f"`is not` forced ptr on an i32 operand: {line.strip()}")


def test_is_does_not_force_pointer_type():
    ir = _ir("a = 1\nb = 2\nflag = a is b\n")
    for line in ir.splitlines():
        if "icmp" in line:
            assert "icmp eq ptr" not in line, (
                f"`is` forced ptr on an i32 operand: {line.strip()}")


def test_module_guard_lowers_without_a_string_operand():
    """The exact shape the obfuscator injects into every payload."""
    ir = _ir('if __name__ == "__main__":\n    x = 1\n')
    for line in ir.splitlines():
        if "icmp" in line:
            assert '"' not in line, f"string literal in icmp: {line.strip()}"


def test_ifexp_string_branches_materialize_handles_before_the_phi():
    """The decoy/licence shape that killed the full small-payload build.

    ``"enterprise" if valid else "none"`` compiled both literals directly
    into the phi.  LLVM has no bare string value; in this IR strings are
    runtime objects represented by i32 handles, so each literal must be
    materialized through ``__str_const`` in its own branch and the phi must
    carry only handles.
    """
    ir = _ir(
        'def encode_signature_table(valid):\n'
        '    return {"tier": "enterprise" if valid else "none"}\n'
    )
    assert ir.count("__str_const") >= 2
    for line in ir.splitlines():
        if " phi " in line or "= phi " in line:
            assert '"' not in line, f"string literal in phi: {line.strip()}"


def test_ifexp_string_phi_lowers_to_llvm():
    ir = _ir(
        'def encode_signature_table(valid):\n'
        '    return {"tier": "enterprise" if valid else "none"}\n'
    )
    from llvmgen.lower import lower_ir_to_llvm
    llvm = lower_ir_to_llvm(ir)
    assert "@__str_const" in llvm
    assert 'phi i32' in llvm


def test_string_assignment_stores_runtime_handle_not_pointer_bytes():
    """The fake-API trap shape from the full payload build.

    ``url = "https://..."; victim(url, headers)`` used to emit
    ``store i32 "https://..."`` into the ordinary object slot.  llvmgen
    compensated by widening the slot to ptr, so the later load was ptr while
    ``victim`` remained an i32-handle callee -- the llc failure
    ``defined with type 'ptr' but expected 'i32'``.  The slot must receive
    the runtime-object handle instead.
    """
    ir = _ir(
        'def victim(url, headers):\n'
        '    body = "{\\"status\\":\\"ok\\"}"\n'
        '    return 1\n'
        'def attest(challenge):\n'
        '    url = "https://attest.nx/verify"\n'
        '    headers = {"X-Nonce": "abc"}\n'
        '    return victim(url, headers)\n'
    )
    assert "__str_const" in ir
    for line in ir.splitlines():
        assert not line.strip().startswith('store i32 "'), (
            f"bare string literal stored in an i32 object slot: {line.strip()}"
        )

    from llvmgen.lower import lower_ir_to_llvm
    llvm = lower_ir_to_llvm(ir)
    assert "load ptr, ptr" not in llvm
    assert "call i32 @victim(ptr" not in llvm


def test_module_global_annotation_binding_is_visible_inside_functions():
    """A module-level annotated dict is a real global binding, not an
    unresolved name merely because functions are hoisted before module-entry
    assignments."""
    compile_py_to_ir(
        'G: dict = {"a": 1}\n'
        'def f(i):\n'
        '    G["x"] = i\n'
        '    return G["a"]\n'
    )


def test_function_local_lexical_binding_can_appear_after_a_state_machine_load():
    """Python locals are function-scoped.  Flattened state machines can textually
    read a variable in an earlier block while the state machine executes the
    assigning block first; the compiler must prebind the lexical local."""
    compile_py_to_ir(
        'def f(sw):\n'
        '    if sw == 1:\n'
        '        return x\n'
        '    else:\n'
        '        x = 3\n'
        '        return x\n'
    )


def test_anti_rea_obligation_template_uses_positional_ir_compatible_dict_copy():
    from obfuscator.anti_rea import obligation_flood
    import random
    _names, source = obligation_flood(random.Random(1), 2)
    assert "index=index" not in source
    compile_py_to_ir(source)


def test_reasoning_trap_reentry_matches_multiarg_victim_arity():
    """The circular trap's final edge must not call a two-argument victim
    with the one-argument trap-chain shape; that emitted invalid LLVM."""
    from obfuscator.reasoning_traps import ReasoningLoopInjector
    source = "def victim(url, headers):\n    return 0\n"
    tree = ast.parse(source)
    tree = ReasoningLoopInjector(seed=1).inject_loop(tree, depth=3)
    module = compile_py_to_ir(ast.unparse(tree))
    text = str(module)
    assert "call i32 @victim(2, 3)" in text
