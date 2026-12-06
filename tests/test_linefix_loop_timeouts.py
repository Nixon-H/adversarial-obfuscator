"""LA-248 regression pin: subprocess timeouts in the adversarial loop's
build/benchmark/regression wrappers must be counted as failures of that
step (feeding rollback and max_bench_failures accounting), never escape
as uncaught TimeoutExpired and terminate the whole loop."""
import subprocess

import adversarial_loop


def _timeout_raiser(*args, **kwargs):
    raise subprocess.TimeoutExpired(args[0] if args else ["cmd"],
                                    kwargs.get("timeout") or 1)


def test_build_timeout_is_a_build_failure_not_a_crash(monkeypatch):
    monkeypatch.setattr(adversarial_loop.subprocess, "run", _timeout_raiser)
    # must return False (failure), NOT raise TimeoutExpired
    assert adversarial_loop.rebuild_payload() is False


def test_benchmark_timeout_is_counted_failure_not_a_crash(monkeypatch, tmp_path):
    monkeypatch.setattr(adversarial_loop.subprocess, "run", _timeout_raiser)
    result = adversarial_loop.run_benchmark(str(tmp_path / "bench"))
    # must be the failure sentinel the loop's accounting already keys on
    assert result.get("_failed") is True
    assert result.get("results") == {}


def test_regression_test_timeout_is_a_regression_not_a_crash(monkeypatch, tmp_path):
    monkeypatch.setattr(adversarial_loop.subprocess, "run", _timeout_raiser)
    # force at least one candidate test file to "exist" so the subprocess
    # path is exercised
    candidate = adversarial_loop.ROOT / "tests" / "test_mba_validator.py"
    assert candidate.exists(), "pin assumes the regression candidate exists"
    assert adversarial_loop.check_regressions() is False


def test_non_timeout_failure_semantics_preserved(monkeypatch):
    """Feature preservation: non-timeout subprocess results still behave
    exactly as before — nonzero rc is a failure, zero rc a success."""
    class FakeResult:
        def __init__(self, rc):
            self.returncode = rc
            self.stderr = ""
            self.stdout = ""

    monkeypatch.setattr(adversarial_loop.subprocess, "run",
                        lambda *a, **k: FakeResult(1))
    assert adversarial_loop.rebuild_payload() is False
    monkeypatch.setattr(adversarial_loop.subprocess, "run",
                        lambda *a, **k: FakeResult(0))
    assert adversarial_loop.rebuild_payload() is True
