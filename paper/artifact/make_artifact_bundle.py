#!/usr/bin/env python3
"""Generate the anonymised G2 aggregate artifact bundle for the paper.

Source: /home/nixon/absmax-bench-g2 (operator evidence tree).
Only aggregate result records are exported; host paths, workspace paths and
raw transcripts are stripped. No secret values are present in the aggregate
files (verified by inspection and the repository redaction scanner).
Run from the paper/artifact directory: python3 make_artifact_bundle.py
"""
import json
from pathlib import Path

SRC = Path("/home/nixon/absmax-bench-g2")
OUT = Path(__file__).resolve().parent
DROP_KEYS = {"result_file", "result_path", "workspace", "raw_root",
             "secrets_root", "build_root", "path", "artifact_path"}


def clean(obj):
    if isinstance(obj, dict):
        return {k: clean(v) for k, v in obj.items() if k not in DROP_KEYS}
    if isinstance(obj, list):
        return [clean(v) for v in obj]
    if isinstance(obj, str) and "/home/nixon" in obj:
        return "<operator-evidence>/" + Path(obj).name
    return obj


def main():
    files = {
        "final_aggregate.json": SRC / "fv/final_aggregate.json",
        "depth_final.json": SRC / "fv/depth_final.json",
        "before_after.json": SRC / "fv/before_after.json",
        "resource_measurements.json": SRC / "fv/resource_measurements.json",
        "stage3_benchmark_summary.json": SRC / "s3/benchmark-summary.json",
    }
    for name, path in files.items():
        data = clean(json.loads(path.read_text()))
        (OUT / name).write_text(json.dumps(data, indent=2) + "\n")
        print("wrote", name)


if __name__ == "__main__":
    main()
