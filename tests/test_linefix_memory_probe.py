"""LA-1112/1113/1114: memory-probe budget, per-snapshot maxima, fd scoping.

LA-1112: the timeout argument was accepted but never used -- it now bounds
the whole measurement wall-clock.
LA-1113: hits were unioned across samples, reporting cumulative exposure as
the documented maximum simultaneous count; per-sample maxima are now the
headline numbers with cumulative exposure reported under its own name.
LA-1114: the fd scan read up to 1 MiB of every non-device file the target
held open; it is now fstat-validated and scoped to the artefact's own
directory tree.
"""
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from pydeobsbench.memory_probe import probe_memory_extraction  # noqa: E402

pytestmark = pytest.mark.skipif(not os.path.isdir("/proc"),
                                reason="memory probe requires Linux /proc")


def test_timeout_is_a_wall_clock_budget(tmp_path):
    art = tmp_path / "art.py"
    art.write_text("import time; time.sleep(30)\n", encoding="utf-8")
    started = time.monotonic()
    probe_memory_extraction(str(art), timeout=3, samples=1000, settle=0.1)
    elapsed = time.monotonic() - started
    # pre-fix: sampling alone was unbounded (1000 * 0.1 = 100 s) and the
    # final wait added up to 30 s more.  The deadline caps everything.
    assert elapsed < 12, "the timeout argument must bound the whole probe"


def test_per_sample_maxima_and_cumulative_are_distinct_fields(tmp_path):
    needle = "fixture_probe_secret_LA1113"
    art = tmp_path / "art.py"
    # the needle lives in memory briefly; the probe must report per-sample
    # maxima alongside cumulative exposure, never conflating them
    art.write_text(
        "x = '%s'\nimport time\ntime.sleep(2)\nprint('done')\n" % needle,
        encoding="utf-8")
    result = probe_memory_extraction(
        str(art), target={"secrets": [needle], "names": []},
        timeout=8, samples=20, settle=0.05)
    assert result["ran"]
    assert "secrets_cumulative" in result
    assert "secrets_cumulative_hit" in result
    # invariant: the per-snapshot maximum can never exceed the cumulative
    assert result["secrets_recovered"] <= result["secrets_cumulative"]
    assert set(result["secrets_hit"]) <= set(result["secrets_cumulative_hit"])


def test_fd_scan_never_reads_files_outside_the_artifact_tree(tmp_path):
    # canary secret exists ONLY inside a file outside the artefact's
    # directory.  The artefact opens it (holds the fd) but never reads it,
    # so its bytes never enter the artefact's memory -- the ONLY way the
    # probe can see them is by reading the fd itself, which is exactly the
    # over-broad read LA-1114 closes.
    canary = "fixture_canary_secret_LA1114"
    outside_dir = tmp_path / "outside"
    outside_dir.mkdir()
    (outside_dir / "sensitive.txt").write_text(canary, encoding="utf-8")
    workdir = tmp_path / "workdir"
    workdir.mkdir()
    art = workdir / "art.py"
    art.write_text(
        "import time\n"
        "fh = open(%r)\n" % str(outside_dir / "sensitive.txt") +
        "time.sleep(3)\n",
        encoding="utf-8")
    result = probe_memory_extraction(
        str(art), target={"secrets": [canary], "names": []},
        timeout=8, samples=10, settle=0.05)
    assert result["ran"]
    assert canary not in result["secrets_cumulative_hit"], \
        "the probe read a sensitive host file it had no business touching"
