"""LA-1136/LA-1137: honest scoring denominators and target validation.

LA-1136: names overlapping loader vocabulary could never score yet stayed
in names_total, capping recovery below full and hiding the exclusion.
They are now reported as unmeasurable_names and leave the denominator.

LA-1137: an unknown target name surfaced as a raw KeyError only after
earlier expensive builds/probes completed.  Names are validated up front.
"""
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pydeobsbench.run as benchrun  # noqa: E402
from pydeobsbench.targets import TARGETS  # noqa: E402


def test_loader_vocabulary_names_leave_the_denominator():
    # 'main' is in tiny's names and collides with loader vocabulary
    # (__main__) -- it must be reported as unmeasurable, not counted as an
    # unrecoverable failure or silently kept in the total.
    target = TARGETS["tiny"]
    assert "main" in target["names"], "fixture assumption"
    block = benchrun.score(
        target, {"payload_strings": {"_transient_strings": ["main seal sign"]}},
        target_name="tiny")
    sr = block["source_reconstruction"]
    assert "main" in sr["unmeasurable_names"]
    assert sr["names_total"] == len(target["names"]) - len(sr["unmeasurable_names"])
    assert sr["names_declared_total"] == len(target["names"])


def test_measurable_names_can_still_reach_full_recovery():
    target = TARGETS["tiny"]
    # LA-1127 moved analysis onto the transient string-list channel; the
    # legacy joined_text key is intentionally no longer consumed.
    block = benchrun.score(
        target, {"payload_strings": {"_transient_strings": target["names"] + target["secrets"]}},
        target_name="tiny")
    sr = block["source_reconstruction"]
    assert sr["names_from_payload"] == sr["names_total"], \
        "when everything measurable is recovered the score must reach full"


def test_unknown_target_rejected_before_work():
    proc = subprocess.run(
        [sys.executable, "-m", "pydeobsbench.run", "--targets", "tinyy"],
        capture_output=True, text=True,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert proc.returncode == 2
    assert "unknown target" in proc.stderr
    assert "tinyy" in proc.stderr
    assert proc.stdout == "", "no build or probe work should have started"
