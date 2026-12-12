"""Regression pins for the transient-refusal verification retry.

A hardened artefact exits 137/-9 by design under memory pressure or
tracing; the OOM killer produces the same signature on saturated CI
runners.  Either way the execution carries no behavioural evidence and
the verdict would be INCONCLUSIVE through no defect of the artefact --
the py3.11 memguard lane failure of 2026-12-11 was exactly this class.
The harness retries exactly once after a backoff, strictly limited to
crash/timeout outcomes with no output evidence; a completed run whose
output mismatches never retries, so retry can never mask divergence.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.core.pipeline import test_protected_file as _tpf
# the import is aliased because pytest would otherwise collect the
# pipeline function itself as a test in this module (test_ prefix).
# usage below goes through the underscore name only



def _write(tmp_path, name, body):
    p = tmp_path / name
    p.write_text(body)
    return str(p)


def test_refusal_retry_fires_exactly_once(tmp_path):
    counter = tmp_path / "count.txt"
    original = _write(tmp_path, "orig.py", "print('hello')\n")
    # Fake artefact: records each invocation then dies with the memguard
    # refusal signature (137), producing no stdout evidence.
    artefact = _write(tmp_path, "art.py", (
        "import sys\n"
        "p = r'%s'\n"
        "n = 0\n"
        "try:\n"
        "    n = int(open(p).read().strip() or '0')\n"
        "except Exception:\n"
        "    pass\n"
        "open(p, 'w').write(str(n + 1))\n"
        "sys.exit(137)\n"
    ) % str(counter).replace('\\', '\\\\'))
    res = _tpf(artefact, original)
    # exactly one retry => exactly two executions total
    assert counter.read_text().strip() == "2"
    assert res['obfuscated']['status'] == 'FAIL'
    assert res['obfuscated']['returncode'] == 137


def test_completed_run_never_retries(tmp_path):
    counter = tmp_path / "count.txt"
    original = _write(tmp_path, "orig.py", "print('hello')\n")
    # Artefact completes cleanly with WRONG output: genuine divergence.
    # It also counts invocations; comparison evidence must never retry.
    artefact = _write(tmp_path, "art.py", (
        "p = r'%s'\n"
        "n = 0\n"
        "try:\n"
        "    n = int(open(p).read().strip() or '0')\n"
        "except Exception:\n"
        "    pass\n"
        "open(p, 'w').write(str(n + 1))\n"
        "print('goodbye')\n"
    ) % str(counter).replace('\\', '\\\\'))
    res = _tpf(artefact, original)
    assert counter.read_text().strip() == "1"
    assert res['obfuscated']['status'] == 'PASS'
    assert res['comparison']['outputs_match'] is False


def test_matching_run_passes_without_retry(tmp_path):
    counter = tmp_path / "count.txt"
    original = _write(tmp_path, "orig.py", "print('hello')\n")
    artefact = _write(tmp_path, "art.py", (
        "p = r'%s'\n"
        "n = 0\n"
        "try:\n"
        "    n = int(open(p).read().strip() or '0')\n"
        "except Exception:\n"
        "    pass\n"
        "open(p, 'w').write(str(n + 1))\n"
        "print('hello')\n"
    ) % str(counter).replace('\\', '\\\\'))
    res = _tpf(artefact, original)
    assert counter.read_text().strip() == "1"
    assert res['obfuscated']['status'] == 'PASS'
    assert res['comparison']['outputs_match'] is True
