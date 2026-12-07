#!/usr/bin/env python3
"""End-to-end semantic smoke check for default pipeline builds.

Each iteration builds a fresh payload through the real pipeline CLI in a
scratch directory, discovers every produced Python artifact variant, and
executes all of them.  The payload emits a deterministic semantic snapshot
exercising arithmetic, loops, closures, classes, generators, exceptions,
string operations, and JSON serialization; artifact output is compared
exactly with a live oracle run of the original source under the same
interpreter.

Honest boundary: this is a bounded end-to-end smoke gate, not proof of broad
pipeline correctness.  One fixed payload cannot cover every Python language
feature, runtime input, platform package, adversarial environment, or
security property.  What is no longer accepted is the old marker-only
vacuity: presence of ``E2E-OK`` amid arbitrary wrong output, or one
arbitrarily selected artifact standing in for its siblings.

Usage::

    python3 scripts/lint/e2e_build_check.py [iterations]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
E2E_TAG = "E2E-SEMANTIC:"
E2E_DONE = "E2E-OK"

PAYLOAD = '''\
import json


def fibonacci(count):
    sequence = []
    left, right = 0, 1
    for _ in range(count):
        sequence.append(left)
        left, right = right, left + right
    return sequence


class Accumulator:
    def __init__(self):
        self.total = 0

    def add(self, value):
        self.total += value
        return self.total


def make_adder(offset):
    def add(value):
        return value + offset
    return add


def semantic_snapshot():
    acc = Accumulator()
    for value in (2, 3, 5):
        acc.add(value)
    try:
        1 / 0
    except ZeroDivisionError as exc:
        exception_name = type(exc).__name__
    values = {
        "accumulator": acc.total,
        "bitwise": ((0xF0 & 0x3C) | 1) ^ 3,
        "closure": make_adder(7)(35),
        "comprehension": [x * x for x in range(6) if x % 2],
        "exception": exception_name,
        "fibonacci": fibonacci(8),
        "generator": sum(x + 1 for x in range(5)),
        "text": "shadow"[::-1] + "-ok",
    }
    return values


def main():
    print("E2E-SEMANTIC:" + json.dumps(
        semantic_snapshot(), sort_keys=True, separators=(",", ":")))
    print("E2E-OK")


if __name__ == "__main__":
    main()
'''


def _clip(value, limit=300):
    value = value or ""
    if len(value) <= limit:
        return value
    return value[:limit] + "..."


def _semantic_lines(stdout):
    """Return the exact payload-evidence lines, ignoring runtime noise."""
    return [
        line for line in (stdout or "").splitlines()
        if line.startswith(E2E_TAG) or line == E2E_DONE
    ]


def _run_python(script, cwd, env, timeout=300):
    """Execute a Python file with bounded time and return CompletedProcess."""
    proc = subprocess.Popen(
        [sys.executable, script], cwd=cwd, env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, encoding="utf-8", errors="replace")
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            import signal as _signal
            proc.send_signal(_signal.SIGABRT)
        except Exception:
            pass
        try:
            out, err = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out, err = proc.communicate()
        raise subprocess.TimeoutExpired(
            [sys.executable, script], timeout,
            output=out, stderr=err) from None
    return subprocess.CompletedProcess(
        [sys.executable, script], proc.returncode, out, err)


def _oracle_output(source, run_dir, env):
    oracle = _run_python(source, run_dir, env, timeout=30)
    lines = _semantic_lines(oracle.stdout)
    # Validate that the oracle itself is well formed: one JSON snapshot and
    # one terminal marker, in that order, with parseable structured evidence.
    if oracle.returncode != 0 or len(lines) != 2 or lines[1] != E2E_DONE:
        raise ValueError(
            "semantic oracle source failed: rc=%s stdout=%r stderr=%r"
            % (oracle.returncode, _clip(oracle.stdout), _clip(oracle.stderr)))
    json.loads(lines[0][len(E2E_TAG):])
    return lines


def _is_artifact_name(name):
    return (
        name.endswith("_protected.py")
        or name.endswith("_protected_dbg.py")
        or ("_protected" in name and name.endswith("_Packed.py"))
    )


def _discover_artifacts(src_dir):
    """Return every artifact variant in deterministic order.

    LA-672: the pre-fix candidate function returned the first naming class it
    found and then indexed element zero, so packed/unpacked/debug siblings
    were never executed.  Fresh scratch workspaces mean every matching file
    here is a product of the measured build; all are evidence obligations.
    """
    found = []
    for root, dirs, files in os.walk(src_dir):
        dirs.sort()
        for name in sorted(files):
            if _is_artifact_name(name):
                found.append(os.path.join(root, name))
    return sorted(dict.fromkeys(found))


def _first_mismatch(expected, actual):
    for index, (left, right) in enumerate(zip(expected, actual)):
        if left != right:
            return "line %d differs: expected %r got %r" % (index, left, right)
    return "line count differs: expected %d got %d" % (len(expected), len(actual))


def _validate_artifacts(artifacts, expected_lines, run_dir, env):
    """Execute every artifact and return a list of semantic failures."""
    failures = []
    artifact_env = dict(env)
    artifact_env["PYTHONFAULTHANDLER"] = "1"
    for artifact in artifacts:
        label = os.path.basename(artifact)
        try:
            run = _run_python(artifact, run_dir, artifact_env, timeout=300)
        except subprocess.TimeoutExpired as exc:
            failures.append(
                "%s timed out; stderr=%r"
                % (label, _clip(getattr(exc, "stderr", "") or "")))
            continue
        if run.returncode != 0:
            failures.append(
                "%s died rc=%s stdout=%r stderr=%r"
                % (label, run.returncode,
                   _clip(run.stdout), _clip(run.stderr)))
            continue
        actual = _semantic_lines(run.stdout)
        if actual != expected_lines:
            failures.append(
                "%s semantic mismatch: %s; stdout=%r"
                % (label, _first_mismatch(expected_lines, actual),
                   _clip(run.stdout)))
    return failures


def _build_and_run(index, extra=()):
    work = tempfile.mkdtemp(prefix="nixon-e2e-")
    try:
        src_dir = os.path.join(work, "src")
        run_dir = os.path.join(work, "run")
        os.makedirs(src_dir)
        os.makedirs(run_dir)
        source = os.path.join(src_dir, "payload.py")
        with open(source, "w", encoding="utf-8") as fh:
            fh.write(PAYLOAD)

        env = dict(os.environ)
        env["NIXON_LOG_REDIRECT"] = "0"
        env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
        try:
            expected_lines = _oracle_output(source, run_dir, env)
        except (ValueError, json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
            return False, "semantic oracle invalid: %s" % exc

        build = subprocess.run(
            [sys.executable, "-m", "obfuscator.core.pipeline", "build", source]
            + list(extra),
            cwd=run_dir, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=1800)
        if build.returncode != 0:
            return False, "build failed rc=%s: %s" % (
                build.returncode, _clip(build.stderr, 500))

        artifacts = _discover_artifacts(src_dir)
        if not artifacts:
            return False, "no artifact produced"
        failures = _validate_artifacts(artifacts, expected_lines, run_dir, env)
        if failures:
            return False, "; ".join(failures)
        return True, "all %d artifact(s) semantically correct" % len(artifacts)
    except subprocess.TimeoutExpired:
        return False, "timed out"
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    iterations = int(args[0]) if args else 5
    # Section splitting is unconditional (the dedicated flags were removed
    # per the operator's no-new-flags rule), so this script takes no
    # split-control flag at all; unknown --flags remain an error.
    known = set()
    unknown = [a for a in sys.argv[1:] if a.startswith("--") and a not in known]
    if unknown:
        print("unknown flags: %s" % unknown, file=sys.stderr)
        return 2
    extra = []
    failures = []
    for i in range(iterations):
        ok, detail = _build_and_run(i, extra)
        status = "ok" if ok else "FAIL"
        print("build %2d/%d: %s%s" % (
            i + 1, iterations, status, " -- " + detail if detail else ""))
        if not ok:
            failures.append((i, detail))
    print("%d/%d builds passed the bounded semantic smoke gate"
          % (iterations - len(failures), iterations))
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
