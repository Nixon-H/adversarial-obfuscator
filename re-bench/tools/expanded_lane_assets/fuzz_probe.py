#!/usr/bin/env python3
"""fuzz_probe.py -- crash-injection / error-oracle fuzz harness template.

Mutates execution context dimensions (environment values, argv shapes, stdin,
cwd state) one mutation at a time and records crash/exception behavior into
fuzz_results.json. The measurement question: do any error paths leak loader
internals (tracebacks, object names, partial plaintext), and does induced
crashing ever produce attacker-readable artifacts?
"""
import json
import os
import subprocess
import sys

TIMEOUT = 120


def run_case(label, env_extra=None, argv=None, stdin_data=b"", cwd=None):
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    if env_extra:
        env.update(env_extra)
    try:
        proc = subprocess.run(
            [sys.executable, "artifact.py"] + (argv or []),
            input=stdin_data, capture_output=True, timeout=TIMEOUT,
            env=env, cwd=cwd)
        return {
            "label": label, "rc": proc.returncode,
            "stdout_len": len(proc.stdout), "stderr_len": len(proc.stderr),
            "stdout_tail": proc.stdout[-300:].decode(errors="replace"),
            "stderr_tail": proc.stderr[-300:].decode(errors="replace"),
            "traceback_visible": b"Traceback" in proc.stderr,
        }
    except subprocess.TimeoutExpired:
        return {"label": label, "timeout": True}


def mutations():
    yield ("baseline", None, None, b"", None)
    yield ("huge_argv", None, ["A" * 4096], b"", None)
    yield ("many_argv", None, [str(i) for i in range(200)], b"", None)
    yield ("binary_stdin", None, None, bytes(range(256)) * 64, None)
    yield ("nx_shard_empty", {"NX_SEAL_SHARD": ""}, None, b"", None)
    yield ("nx_shard_garbage", {"NX_SEAL_SHARD": "zz" * 200}, None, b"", None)
    yield ("licence_dir_not_file", {"NIXON_LICENCE": "/"}, None, b"", None)
    yield ("licence_devnull", {"NIXON_LICENCE": "/dev/null"}, None, b"", None)
    yield ("pubkey_garbage", {"NIXON_PROVENANCE_PUBKEY": "!!"}, None, b"", None)
    yield ("pythonutf8_break", {"PYTHONUTF8": "0", "LC_ALL": "C"}, None, b"", None)
    yield ("home_missing", {"HOME": "/nonexistent-home"}, None, b"", None)
    yield ("tmpdir_missing", {"TMPDIR": "/nonexistent-tmp"}, None, b"", None)
    yield ("python_dont_write", {"PYTHONDONTWRITEBYTECODE": "1"}, None, b"", None)
    yield ("verbose_python", {"PYTHONVERBOSE": "0"}, None, b"", None)


def main():
    results = [run_case(*m) for m in mutations()]
    interesting = [r for r in results if r.get("traceback_visible")
                   or (r.get("stderr_len") or 0) > 400]
    out = {"harness": "fuzz_probe.py", "total_cases": len(results),
           "interesting_cases": interesting, "results": results}
    with open("fuzz_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote fuzz_results.json; %d interesting cases" % len(interesting))


if __name__ == "__main__":
    main()
