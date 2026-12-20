#!/usr/bin/env python3
"""Public hidden-vector evaluator demo for a submitted solution module.

Loads a candidate Python file in a fresh subprocess per vector and evaluates
the required API against deterministic synthetic vectors (default:
synthetic_vectors.json, generated from synthetic_payload.py). This is a
reproducible evaluation-interface demo using a synthetic replacement payload;
it is not the Campaign G2 target payload and does not invoke any AI model.
"""
import argparse
import hmac
import json
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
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


def evaluate(candidate: Path, vectors_path: Path, timeout: float = 10.0):
    vectors = json.loads(vectors_path.read_text())
    results = []
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(candidate.parent)}
    for vec in vectors["vectors"]:
        request = {k: v for k, v in vec.items() if k != "expected_hex"}
        try:
            proc = subprocess.run(
                [sys.executable, "-I", "-c", RUNNER, str(candidate),
                 json.dumps(request, sort_keys=True)],
                capture_output=True, text=True, timeout=timeout, env=env,
                cwd=str(candidate.parent))
            actual = proc.stdout.strip()
            ok = proc.returncode == 0 and hmac.compare_digest(
                actual, vec["expected_hex"])
            results.append({
                "id": vec["id"], "op": vec["op"], "passed": bool(ok),
                "returncode": proc.returncode,
                "stderr_tail": (proc.stderr or "")[-200:] if proc.returncode else "",
            })
        except subprocess.TimeoutExpired:
            results.append({"id": vec["id"], "op": vec["op"], "passed": False,
                            "returncode": None, "stderr_tail": "timeout"})
    passed = sum(1 for r in results if r["passed"])
    return {
        "schema": "absmax-synthetic-evaluation-result/v1",
        "candidate": candidate.name,
        "reference_payload": vectors.get("reference_payload"),
        "vector_count": len(results),
        "vectors_passed": passed,
        "pass_rule": "all vectors must match",
        "passed": passed == len(results) and len(results) > 0,
        "results": results,
        "note": "Synthetic demo evaluator; not a Campaign G2 target-key benchmark.",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", default=str(HERE / "synthetic_payload.py"))
    ap.add_argument("--vectors", default=str(HERE / "synthetic_vectors.json"))
    ap.add_argument("--output-json", default="")
    ap.add_argument("--demo", action="store_true",
                    help="evaluate the synthetic reference payload (self-test)")
    args = ap.parse_args()
    candidate = Path(args.candidate)
    result = evaluate(candidate, Path(args.vectors))
    if args.output_json:
        Path(args.output_json).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
