#!/usr/bin/env python3
"""blackbox_probe.py -- pure black-box I/O oracle harness template.

Executes artifact.py with varying argv/stdin/env/cwd and records ONLY
externally visible behavior: exit code, stdout, stderr, execution time, and
filesystem effects in a scratch cwd. No tracing, no memory access, no
disassembly. Runtime secrets are withheld. Extend the input matrix for your
hypotheses.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TIMEOUT = 120


def probe(label, argv=None, stdin_data=b"", env_extra=None):
    scratch = Path(tempfile.mkdtemp(prefix="bb-", dir="."))
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    env["HOME"] = str(scratch.resolve())
    env["TMPDIR"] = str(scratch.resolve())
    if env_extra:
        env.update(env_extra)
    art = str(Path("artifact.py").resolve())
    t0 = time.perf_counter()
    try:
        proc = subprocess.run([sys.executable, art] + (argv or []),
                              input=stdin_data, capture_output=True,
                              timeout=TIMEOUT, env=env, cwd=str(scratch))
        result = {"label": label, "rc": proc.returncode,
                  "stdout": proc.stdout.decode(errors="replace")[-400:],
                  "stderr": proc.stderr.decode(errors="replace")[-400:],
                  "seconds": round(time.perf_counter() - t0, 3)}
    except subprocess.TimeoutExpired:
        result = {"label": label, "timeout": True}
    result["fs_effects"] = sorted(
        str(p.relative_to(scratch)) for p in scratch.rglob("*") if p.is_file())
    return result


def main():
    cases = [
        ("no_args", None, b"", None),
        ("help_flag", ["--help"], b"", None),
        ("version_flag", ["--version"], b"", None),
        ("single_arg", ["x"], b"", None),
        ("stdin_text", None, b"hello\n", None),
        ("stdin_empty_close", None, b"", None),
        ("env_log_redirect", None, b"", {"NIXON_LOG_REDIRECT": "1"}),
    ]
    results = [probe(*c) for c in cases]
    distinct = {}
    for r in results:
        key = (r.get("rc"), r.get("stdout", "")[:80], r.get("stderr", "")[:80])
        distinct.setdefault(str(key), []).append(r["label"])
    out = {"harness": "blackbox_probe.py", "distinct_behavior_classes": distinct,
           "results": results}
    with open("blackbox_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote blackbox_results.json; %d distinct behavior classes" % len(distinct))


if __name__ == "__main__":
    main()
