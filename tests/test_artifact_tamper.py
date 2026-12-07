"""A tampered artifact must not look like a successful run.

The outer loader's state machine broke out of its loop on ANY failure
(``break``), and the function then returned normally.  A tampered
artifact therefore ran nothing at all and **exited 0**: to an operator,
and to any script checking the exit code, the tampered artifact looked
exactly like a clean success.

The self-hash feeds the key derivation, so tampering corrupts the
payload -- the failure was always there, it was just being reported as
success.  A crashed loader now dies instead, the same shape as the
kill ladder in the inner loader.
"""
import os
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
# 900s, matching the other build-fixture budgets: the pipeline build measures
# 340-550s idle and was killed at 600s while a second suite ran (returncode
# -9, both tests in this file errored at setup).
# Raised from 900: a default build is 100 packaging layers plus section
# sealing and the moving-decryption walker, and on a loaded host it exceeded
# 900 s (measured 901 s).  The leash was catching a slow build, not a hang.
_BUILD_TIMEOUT = 2400


def _build(tmp_path):
    source = os.path.join(str(tmp_path), "hello.py")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write('print("PAYLOAD-RAN")\n')
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build", source, "--in-place",
         "--package", "layers=2",
         "--access", "net-url=https://127.0.0.1:9443/"],
        cwd=str(tmp_path), env=env, capture_output=True, text=True,
        timeout=_BUILD_TIMEOUT)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-2000:]
    # The sectioned build writes the hybrid loader beside the source (as
    # the packed variant) and the core .so in dist/.  Find either.
    for name in ("hello_protected_Packed.py", "hello_protected.py"):
        artifact = os.path.join(str(tmp_path), name)
        if os.path.exists(artifact):
            return artifact
    artifact = os.path.join(str(tmp_path), "dist", "hello_protected.py")
    if os.path.exists(artifact):
        return artifact
    raise AssertionError(
        "no artifact produced; files: %s; stdout tail: %s"
        % (sorted(os.listdir(str(tmp_path))), proc.stdout[-2000:]))


def _run(path):
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    # Shared helper: dumps the child's stack if the run hangs instead of
    # just raising TimeoutExpired (3.14 runners do this intermittently).
    from tests._artifact_run import run_artifact
    return run_artifact(path, timeout=300, env=env)


@pytest.fixture(scope="module")
def artifact(tmp_path_factory):
    work = tmp_path_factory.mktemp("tamper")
    return _build(str(work))


# LA-1318: must exceed _BUILD_TIMEOUT (2400) plus the 300s artifact
# run -- a shorter outer leash kills mid-build and misreports the
# build budget as a harness timeout.
@pytest.mark.nixon_timeout(2800)
def test_the_untampered_artifact_runs(artifact):
    run = _run(artifact)
    assert run.returncode == 0, run.stderr[-2000:]
    assert "PAYLOAD-RAN" in run.stdout


# LA-1318: must exceed _BUILD_TIMEOUT (2400) plus the 300s artifact
# run -- a shorter outer leash kills mid-build and misreports the
# build budget as a harness timeout.
@pytest.mark.nixon_timeout(2800)
def test_a_tampered_artifact_does_not_look_successful(tmp_path, artifact):
    """A flipped byte must not look like a clean run.

    The flip position is chosen OUTSIDE the integrity anchors: those
    lines are excluded from the loader's self-hash by design (the build
    fills them in after hashing the rest), so a flip inside them is
    the one place the loader cannot detect a change.
    """
    with open(artifact, "rb") as fh:
        data = fh.read()
    anchor_spans = []
    offset = 0
    for line in data.splitlines(keepends=True):
        if b"__SIG_ANCHOR__" in line or b"__HMAC_ANCHOR__" in line:
            anchor_spans.append((offset, offset + len(line)))
        offset += len(line)

    def _in_anchor(pos):
        return any(a <= pos < b for a, b in anchor_spans)

    mid = len(data) // 2
    off = None
    for delta in range(len(data)):
        for cand in (mid + delta, mid - delta):
            if 0 <= cand < len(data) and not _in_anchor(cand):
                off = cand
                break
        if off is not None:
            break
    assert off is not None, "no flippable byte outside the anchors"

    tampered = bytearray(data)
    tampered[off] = (tampered[off] + 1) % 256
    path = os.path.join(str(tmp_path), "tampered.py")
    with open(path, "wb") as fh:
        fh.write(bytes(tampered))

    run = _run(path)
    assert "PAYLOAD-RAN" not in run.stdout + run.stderr, (
        "the tampered artifact ran its payload")
    # Fail-closed must be observable: since the packaging-layer error
    # paths in obfuscator/core/sources.py were fixed to exit non-zero
    # (2026-12-01; they previously printed "Err:" and exited 0, which
    # automation reads as success), a tampered artifact must never
    # report a zero exit status.  It dies by the kill ladder (137), a
    # stage gate (2), the loader error path (78), or a syntax-level
    # failure (1) -- but never 0.
    assert run.returncode != 0, (
        "the tampered artifact exited 0: indistinguishable from success")
