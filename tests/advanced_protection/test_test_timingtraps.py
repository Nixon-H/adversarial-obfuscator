import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

class TestTimingTraps:
    def test_rust_timing_traps_compile(self):
        import subprocess
        result = subprocess.run(
            ["cargo", "test", "--lib", "--", "timing::tests"],
            cwd=os.path.join(os.path.dirname(__file__), "..", "..", "runtime"),
            capture_output=True, text=True, timeout=900,
        )
        # LA-1256: `or "ok" in stdout` passed whenever ANY cargo line
        # succeeded -- cargo prints per-test ok lines even when sibling
        # tests or other units fail.  The return code is the only honest
        # signal; cargo unavailability skips rather than fabricates.
        if result.returncode != 0 and "error: no such command" in result.stderr:
            import pytest
            pytest.skip("cargo unavailable in this environment")
        assert result.returncode == 0, result.stderr

    def test_rust_timing_traps_summary(self):
        import subprocess
        result = subprocess.run(
            ["cargo", "test", "--lib", "--", "timing::tests", "--nocapture"],
            cwd=os.path.join(os.path.dirname(__file__), "..", "..", "runtime"),
            capture_output=True, text=True, timeout=900,
        )
        for line in result.stdout.splitlines():
            if "test timing::tests" in line:
                assert "FAILED" not in line, line
