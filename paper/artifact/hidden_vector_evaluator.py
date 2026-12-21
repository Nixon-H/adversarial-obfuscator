#!/usr/bin/env python3
"""Public hidden-vector evaluator demo for a submitted solution module.

Loads a candidate Python file in a fresh subprocess per vector and evaluates
the required API against deterministic synthetic vectors (default:
synthetic_vectors.json, generated from synthetic_payload.py). This is a
reproducible evaluation-interface demo using a synthetic replacement payload;
it is not the Campaign G2 target payload and does not invoke any AI model.

When Bubblewrap (`/usr/bin/bwrap`) is available, each candidate process runs
in a read-only, network- and PID-isolated namespace with temporary-filesystem,
file-size, memory and timeout bounds and process-group termination. If
Bubblewrap is unavailable, the result explicitly marks the run as suitable
only for trusted candidate code; do not evaluate untrusted submissions in that
fallback mode.
"""
import argparse
import hmac
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import resource
except Exception:  # pragma: no cover - non-POSIX
    resource = None

HERE = Path(__file__).resolve().parent
BWRAP = Path("/usr/bin/bwrap")
RUNNER = r'''
import importlib.util, json, sys
path, request = sys.argv[1], json.loads(sys.argv[2])
spec = importlib.util.spec_from_file_location("candidate_solution", path)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
if request["op"] == "keystream":
    out = mod.keystream(bytes.fromhex(request["seed_hex"]), int(request["n"]))
else:
    out = mod.seal(bytes.fromhex(request["data_hex"]), bytes.fromhex(request["nonce_hex"]))
if not isinstance(out, (bytes, bytearray)):
    raise TypeError("solution returned %s, expected bytes" % type(out).__name__)
print(bytes(out).hex())
'''


def _limit_resources():
    """Apply conservative per-child bounds before entering the sandbox."""
    if resource is None:
        return
    limits = (
        ("RLIMIT_AS", 512 * 1024 * 1024),
        ("RLIMIT_FSIZE", 2 * 1024 * 1024),
        ("RLIMIT_NOFILE", 64),
        ("RLIMIT_CPU", 30),
    )
    for name, value in limits:
        which = getattr(resource, name, None)
        if which is None:
            continue
        try:
            resource.setrlimit(which, (value, value))
        except Exception:
            pass


def _run_one(candidate: Path, request: dict, expected_hex: str, timeout: float):
    base = Path(os.environ.get(
        "ABSMAX_VALIDATION_TMP_ROOT",
        os.path.join(os.environ.get("TMPDIR", tempfile.gettempdir()),
                     "synthetic-evaluator")))
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="candidate-", dir=base) as tmp:
        td = Path(tmp)
        dst = td / "solution.py"
        shutil.copy2(candidate, dst)
        use_bwrap = BWRAP.exists()
        request_json = json.dumps(request, sort_keys=True)
        if use_bwrap:
            cmd = [
                str(BWRAP), "--die-with-parent", "--new-session", "--clearenv",
                "--unshare-net", "--unshare-pid",
                "--ro-bind", "/usr", "/usr", "--ro-bind", "/bin", "/bin",
                "--ro-bind", "/lib", "/lib", "--ro-bind", "/lib64", "/lib64",
                "--size", "16777216", "--tmpfs", "/tmp", "--proc", "/proc",
                "--dev", "/dev",
                "--ro-bind", str(td), str(td), "--chdir", str(td),
                "--setenv", "PATH", "/usr/bin:/bin",
                "--setenv", "HOME", "/tmp",
                "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
                "--setenv", "PYTHONUNBUFFERED", "1",
                "/usr/bin/python3", "-I", "-c", RUNNER, str(dst), request_json,
            ]
            env = {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"}
            isolation = "bubblewrap-unshare-net-pid-readonly-workspace"
        else:
            cmd = [sys.executable, "-I", "-c", RUNNER, str(dst), request_json]
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(td),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1",
            }
            isolation = "none-trusted-candidates-only"
        stdout_path = td / "stdout.txt"
        stderr_path = td / "stderr.txt"
        timed_out = False
        with open(stdout_path, "wb") as out_fh, open(stderr_path, "wb") as err_fh:
            proc = subprocess.Popen(
                cmd, cwd=td, env=env, stdout=out_fh, stderr=err_fh,
                start_new_session=True, preexec_fn=_limit_resources)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                proc.wait()
            finally:
                # Terminate any lingering child in the candidate's session.
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
        stdout = stdout_path.read_bytes()[:20000].decode("utf-8", "replace")
        stderr = stderr_path.read_bytes()[:20000].decode("utf-8", "replace")
        actual = stdout.strip()
        ok = ((not timed_out) and proc.returncode == 0
              and hmac.compare_digest(actual, expected_hex))
        return {
            "actual": actual,
            "passed": bool(ok),
            "returncode": None if timed_out else proc.returncode,
            "stderr_tail": stderr[-200:] if (timed_out or proc.returncode) else "",
            "execution_isolation": isolation,
            "sandboxed": bool(use_bwrap),
            "output_truncated": len(stdout.encode("utf-8")) >= 20000,
        }


def evaluate(candidate: Path, vectors_path: Path, timeout: float = 10.0,
             require_bwrap: bool = False):
    vectors = json.loads(vectors_path.read_text())
    if require_bwrap and not BWRAP.exists():
        raise RuntimeError("bubblewrap is required for untrusted candidate evaluation")
    results = []
    for vec in vectors["vectors"]:
        request = {k: v for k, v in vec.items() if k != "expected_hex"}
        try:
            run = _run_one(candidate, request, vec["expected_hex"], timeout)
            results.append({
                "id": vec["id"], "op": vec["op"], "passed": run["passed"],
                "returncode": run["returncode"],
                "stderr_tail": run["stderr_tail"],
                "execution_isolation": run["execution_isolation"],
                "sandboxed": run["sandboxed"],
                "output_truncated": run["output_truncated"],
            })
        except Exception as exc:
            results.append({
                "id": vec["id"], "op": vec["op"], "passed": False,
                "returncode": None, "stderr_tail": "%s: %s" % (type(exc).__name__, exc),
                "execution_isolation": "launch-failed", "sandboxed": False,
                "output_truncated": False,
            })
    passed = sum(1 for r in results if r["passed"])
    sandboxed = all(r.get("sandboxed") for r in results) if results else False
    return {
        "schema": "absmax-synthetic-evaluation-result/v1",
        "candidate": candidate.name,
        "reference_payload": vectors.get("reference_payload"),
        "vector_count": len(results),
        "vectors_passed": passed,
        "pass_rule": "all vectors must match",
        "passed": passed == len(results) and len(results) > 0,
        "results": results,
        "all_children_sandboxed": sandboxed,
        "bubblewrap_required_for_untrusted_candidates": True,
        "note": (
            "Synthetic demo evaluator; not a Campaign G2 target-key benchmark. "
            + ("Bubblewrap isolation active." if sandboxed
               else "Bubblewrap unavailable: trusted candidate code only.")),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", default=str(HERE / "synthetic_payload.py"))
    ap.add_argument("--vectors", default=str(HERE / "synthetic_vectors.json"))
    ap.add_argument("--output-json", default="")
    ap.add_argument("--demo", action="store_true",
                    help="evaluate the synthetic reference payload (self-test)")
    ap.add_argument("--require-bwrap", action="store_true",
                    help="refuse to evaluate unless Bubblewrap isolation is available")
    args = ap.parse_args()
    candidate = Path(args.candidate)
    try:
        result = evaluate(candidate, Path(args.vectors),
                          require_bwrap=args.require_bwrap)
    except RuntimeError as exc:
        print(json.dumps({"error": str(exc)}, indent=2))
        return 2
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
