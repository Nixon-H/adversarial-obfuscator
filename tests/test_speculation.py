"""Tests for Item 123: Speculation-Aware Obfuscation."""
import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestSpeculationObfuscator:
    """
    TestSpeculationObfuscator
    
    Positive test cases for speculationobfuscator.
    """
    def test_obfuscate_adds_spec_guard(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        result = obfuscate_with_speculation(source)
        assert "_spec_guard" in result

    def test_obfuscate_preserves_original_code(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        result = obfuscate_with_speculation(source)
        assert "return x + 1" in result
        assert "def f" in result

    def test_obfuscate_adds_training_sequences(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        result = obfuscate_with_speculation(source)
        # At least one speculation gadget type should be present
        has_gadget = any(
            marker in result
            for marker in ["_spec_train_", "_spec_pred_", "_spec_gadget_", "_spec_arr_"]
        )
        assert has_gadget

    def test_different_seeds_different_output(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        r1 = obfuscate_with_speculation(source, seed=1)
        r2 = obfuscate_with_speculation(source, seed=2)
        assert r1 != r2

    def test_valid_python_after_obfuscation(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        result = obfuscate_with_speculation(source)
        try:
            ast.parse(result)
            valid = True
        except SyntaxError:
            valid = False
        assert valid

    def test_gadget_count_increments(self):
        from obfuscator.speculation_obfuscation import SpeculationObfuscator
        obf = SpeculationObfuscator(seed=42)
        tree = ast.parse("def f(x): return x + 1")
        obf.visit(tree)
        assert obf.gadget_count > 0

    def test_multiple_functions_obfuscated(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def a(x): return x\ndef b(y): return y + 1"
        result = obfuscate_with_speculation(source)
        assert "_spec_guard_a" in result
        assert "_spec_guard_b" in result

    def test_speculation_barrier_on_if(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x):\n    if x > 0:\n        return x\n    return 0"
        result = obfuscate_with_speculation(source)
        tree = ast.parse(result)
        if_count = sum(1 for n in ast.walk(tree) if isinstance(n, ast.If))
        # LA-1336: `if_count >= 1` passed on the ORIGINAL input alone --
        # the fixture already contains one if, so the assertion was
        # satisfied even if no barrier was emitted at all. Measured real
        # behaviour: the barriers raise the count from 1 to 14. Pin the
        # structural property: strictly more conditionals than the input.
        original_if_count = sum(
            1 for n in ast.walk(ast.parse(source)) if isinstance(n, ast.If))
        assert if_count > original_if_count, (
            "no speculation barrier conditionals emitted: input has %d "
            "if statements, output has %d" % (original_if_count, if_count))

    def test_array_bounds_gadget_inserted(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        result = obfuscate_with_speculation(source)
        assert "_spec_arr_" in result  # the array-bounds gadget must be inserted

    def test_speculation_obfuscation_deterministic(self):
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        source = "def f(x): return x + 1"
        r1 = obfuscate_with_speculation(source, seed=42)
        r2 = obfuscate_with_speculation(source, seed=42)
        assert r1 == r2

    def test_vm_b_runtime_handlers_are_not_instrumented(self):
        """VM-B emits dozens of interpreter handler closures per dispatcher.
        Treating that runtime machinery as payload made one speculation pass
        grow a small virtualized function by an order of magnitude."""
        from obfuscator.speculation_obfuscation import obfuscate_with_speculation
        from obfuscator.vm_dispatch import virtualize_source

        source = "def f(x):\n    if x:\n        return x + 1\n    return 0\n"
        vm_source, stats = virtualize_source(source, seed=12345, family="b")
        assert stats["virtualized"] == 1
        result = obfuscate_with_speculation(vm_source, seed=0xCAFEBABE)
        tree = ast.parse(result)
        handlers = [n for n in ast.walk(tree)
                    if isinstance(n, ast.FunctionDef) and n.name.startswith("_h_")]
        assert handlers, "test requires the VM-B nested handler shape"
        for handler in handlers:
            assert not any(
                isinstance(n, ast.Name) and n.id.startswith("_spec_")
                for n in ast.walk(handler)
            ), "speculation gadgets leaked into VM runtime handler " + handler.name
        assert len(result) < len(vm_source) * 2


class TestSpeculationPipeline:
    """
    TestSpeculationPipeline
    
    Positive test cases for speculationpipeline.
    """
    def test_spec_flag_wired_in_build(self):
        with open(os.path.join(_REPO_ROOT, "scripts", "build.py")) as f:
            content = f.read()
        assert "speculation_obfuscation" in content
        # unconditional since 2026-12-08 (pinned True in _apply_build_namespaces)
        assert "opts.speculation_obfuscation = True" in content

    def test_spec_flag_applied_once_in_build_composition(self):
        """The pass is owned by scripts/build.py after poisoning stages;
        stage01 must not pre-apply a second full-source round."""
        with open(os.path.join(_REPO_ROOT, "scripts", "build.py")) as f:
            build_content = f.read()
        with open(os.path.join(_REPO_ROOT, "scripts", "stages", "stage01_obfuscate.py")) as f:
            stage_content = f.read()
        assert "obfuscate_with_speculation" in build_content
        assert "obfuscate_with_speculation(" not in stage_content

    def test_auto_tune_reapplies_relocated_speculation_pass(self):
        """The resilience auto-tune rebuilds the artifact through
        stage_obfuscate, which intentionally no longer contains Item 123.
        It must re-run the relocated pass before replacing packaged source."""
        with open(os.path.join(_REPO_ROOT, "scripts", "build.py")) as f:
            build_content = f.read()
        loop = build_content.split("for iteration in range(4):", 1)[1]
        loop = loop.split("shutil.copy2(obfuscated_output, prot_source)", 1)[0]
        assert "stage_obfuscate(opts.payload, obfuscated_output, opts)" in loop
        assert "_apply_speculation_obfuscation(obfuscated_output, opts)" in loop

    def test_llvm_speculative_traps_exist(self):
        from llvmgen.passes import apply_speculative_traps
        ir = """
define i32 @test(i32 %x) {
entry:
  %cmp = icmp sgt i32 %x, 0
  br i1 %cmp, label %t, label %f
t:
  ret i32 1
f:
  ret i32 0
}
"""
        result = apply_speculative_traps(ir)
        assert "llvm.expect" in result
        assert "__spec_poison_buf" in result
        assert "__spec_state" in result

    def test_llvm_speculative_traps_preserves_semantics(self):
        from llvmgen.passes import apply_speculative_traps
        ir = """
define i32 @test(i32 %x) {
entry:
  %cmp = icmp sgt i32 %x, 0
  br i1 %cmp, label %t, label %f
t:
  ret i32 1
f:
  ret i32 0
}
"""
        result = apply_speculative_traps(ir)
        assert "define i32 @test" in result
        assert "ret i32 1" in result
        assert "ret i32 0" in result
