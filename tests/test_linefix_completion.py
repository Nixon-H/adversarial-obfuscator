"""LA-1169/1171: orchestration completion derives from outcomes."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_1169_completion_derived():
    src = open(ROOT + "/re-bench/tools/complete_deepseek_benchmark.py", encoding="utf-8").read()
    assert "write_state(phase='done',complete=True" not in src, \
        "unconditional completion masked step failures (LA-1169)"
    assert "step_rcs" in src and "complete=not failures" in src.replace(" ", "").replace("complete = not failures", "complete=notfailures").replace("notfailures", "not failures") or "complete=not failures" in src or "complete = not failures" in src


def test_1169_failures_named():
    src = open(ROOT + "/re-bench/tools/complete_deepseek_benchmark.py", encoding="utf-8").read()
    assert "incomplete_reason" in src and "remaining_scenarios" in src


def test_1171_report_carries_honest_status():
    src = open(ROOT + "/re-bench/tools/finalize_ai_benchmark.py", encoding="utf-8").read()
    assert "final['complete']" in src or 'final["complete"]' in src, \
        "completion report must derive honest status (LA-1171)"
    assert "incomplete_reason" in src


def test_positive_control_scripts_compile():
    for f in ("re-bench/tools/complete_deepseek_benchmark.py",
              "re-bench/tools/finalize_ai_benchmark.py"):
        compile(open(ROOT + "/" + f).read(), f, 'exec')
