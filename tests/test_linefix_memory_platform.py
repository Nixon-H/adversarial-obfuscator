"""LA-1103: memory probe must report inapplicability, not zeros.

The memory-maps probe reads /proc/<pid>/maps, which exists only on Linux.
On macOS/Windows every open raised OSError and the probe reported
max_maps=0/rwx=0 -- reading as "no evidence found" when the truth was
"probe cannot run here".  It now reports applicable=False up front, and
even on Linux a run with zero successful reads is measurement_failed.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench import dynamic_probes  # noqa: E402


def test_non_linux_reports_inapplicable_not_zeros(monkeypatch, tmp_path):
    # simulate a platform without /proc (the probe only isdir-checks /proc)
    monkeypatch.setattr(os.path, "isdir", lambda p: False)
    art = tmp_path / "a.py"
    art.write_text("print('x')\n", encoding="utf-8")
    result = dynamic_probes.probe_memory_maps(str(art))
    assert result["applicable"] is False
    assert "max_maps" not in result or result.get("measurement_failed"), \
        "zeros on a platform without /proc are a false absence of evidence"
    assert "/proc" in result["note"]


def test_linux_zero_reads_is_measurement_failure_not_evidence(tmp_path, monkeypatch):
    # artefact that exits instantly: even on Linux the probe may never
    # complete a single maps read -- that must not read as "no RWX found"
    if not os.path.isdir("/proc"):
        import pytest
        pytest.skip("linux-specific witness")
    monkeypatch.setattr(os, "environ", dict(os.environ))
    art = tmp_path / "a.py"
    art.write_text("pass\n", encoding="utf-8")
    result = dynamic_probes.probe_memory_maps(str(art), timeout=5)
    if result.get("maps_reads", 0) == 0:
        assert result.get("measurement_failed") is True
    else:
        # a read happened: the measurement is genuine either way
        assert result["applicable"] is True
        assert "rwx_mappings" in result
