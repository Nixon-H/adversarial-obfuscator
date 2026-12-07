"""LA-931 regression pins: honest perf-probe statistics."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.extended import perf_probe


def test_la931_full_statistics(tmp_path):
    prog = tmp_path / "prog.py"
    prog.write_text("print(\"ok\")\n")
    res = perf_probe(str(prog), [[]], repeats=3)
    run = res["runs"][0]
    assert "dt_mean" in run
    assert "dt_worst" in run
    assert "failure_count" in run
    assert run["repeat_count"] == 3


def test_la931_healthy_run_zero_failures(tmp_path):
    prog = tmp_path / "prog.py"
    prog.write_text("print(\"ok\")\n")
    res = perf_probe(str(prog), [[]], repeats=2)
    run = res["runs"][0]
    assert run["ok"] is True
    assert run["failure_count"] == 0


def test_la931_measurement_note():
    prog_src = open("scripts/transfer/extended.py").read()
    assert "measurement_note" in prog_src
    assert "dt_worst" in prog_src
