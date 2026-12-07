import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

class TestSpeculative:

    SIMPLE_IR = """
define i32 @test(i32 %x, i32 %y) {
entry:
  %cmp = icmp slt i32 %x, %y
  br i1 %cmp, label %true_block, label %false_block
true_block:
  %r1 = add i32 %x, 1
  ret i32 %r1
false_block:
  %r2 = sub i32 %y, 1
  ret i32 %r2
}
"""

    def test_trap_blocks_added(self):
        from llvmgen.passes import apply_speculative_traps
        result = apply_speculative_traps(self.SIMPLE_IR)
        assert "spec_trap" in result
        assert "real_check" in result

    def test_trap_contains_cache_poisoning(self):
        from llvmgen.passes import apply_speculative_traps
        result = apply_speculative_traps(self.SIMPLE_IR)
        assert "getelementptr" in result
        assert "@__spec_poison_buf" in result
        assert "load volatile" in result
        assert "store volatile" in result
        assert "@__spec_state" in result
        assert "@__spec_scratch" in result

    def test_expect_intrinsic_inserted(self):
        from llvmgen.passes import apply_speculative_traps
        result = apply_speculative_traps(self.SIMPLE_IR)
        assert "@llvm.expect.i64" in result

    def test_global_poison_buffer_declared(self):
        from llvmgen.passes import apply_speculative_traps
        result = apply_speculative_traps(self.SIMPLE_IR)
        assert "@__spec_poison_buf = global [4096 x i8]" in result
        assert "@__spec_state = global i64" in result
        assert "@__spec_scratch = global i64" in result

    def test_no_branches_unchanged(self):
        from llvmgen.passes import apply_speculative_traps
        ir = """
define i32 @no_branches(i32 %x) {
entry:
  %r = add i32 %x, 1
  ret i32 %r
}
"""
        result = apply_speculative_traps(ir)
        assert "spec_trap" not in result

    def test_rust_speculative_module_valid(self):
        import subprocess, os
        spec_path = os.path.join(
            os.path.dirname(__file__), "..", "..", "runtime", "src", "speculative.rs"
        )
        assert os.path.exists(spec_path), "speculative.rs not found"
        with open(spec_path) as f:
            content = f.read()
        assert "pub static mut SPEC_POISON_BUF" in content
        assert "pub static mut SPEC_STATE" in content
        assert "pub static mut SPEC_SCRATCH" in content
        assert "mod tests" in content
        # LA-1282: rustfmt --check is a FORMATTING oracle -- it neither
        # type-checks nor compiles, and treating its absence as a failure
        # conflated toolchain erosion with product defect.  The real
        # validity oracle is `cargo check` on the runtime crate; rustfmt
        # stays only as an optional style signal.  Both skip honestly when
        # the toolchain is absent.
        import shutil
        crate_root = os.path.join(os.path.dirname(spec_path), "..")
        if shutil.which("cargo"):
            result = subprocess.run(
                ["cargo", "check", "--manifest-path",
                 os.path.join(crate_root, "Cargo.toml")],
                capture_output=True, text=True, timeout=300,
            )
            assert result.returncode == 0, (
                f"runtime crate does not compile:\n{result.stderr[-800:]}"
            )
        else:
            import pytest
            pytest.skip("cargo toolchain absent -- compile validity unmeasurable here")
        if shutil.which("rustfmt"):
            fmt = subprocess.run(
                ["rustfmt", "--check", spec_path],
                capture_output=True, text=True, timeout=30,
            )
            assert fmt.returncode == 0, (
                f"speculative.rs has syntax errors:\n{fmt.stderr}"
            )
