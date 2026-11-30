"""Validate GitHub workflow files the way GitHub's parser would.

`yaml.safe_load` accepts duplicate mapping keys silently (last one
wins), so a workflow with two `env:` blocks in one step passes naive
validation -- and then the workflow fails in GitHub before any job
starts.  This loader rejects duplicates instead, and checks the
structural requirements GitHub enforces: jobs exist, steps have run
or uses, `uses: ./` references resolve to files that exist.
"""

import glob
import os
import sys

import yaml


class StrictLoader(yaml.SafeLoader):
    pass


def _no_duplicates(loader, node, deep=False):
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=True)
        if key in mapping:
            raise ValueError(
                f"duplicate key {key!r} at line {key_node.start_mark.line + 1} "
                "-- PyYAML accepts this silently, GitHub does not")
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


StrictLoader.construct_mapping = _no_duplicates


def check_file(path):
    errors = []
    try:
        with open(path) as f:
            doc = yaml.load(f, Loader=StrictLoader)
    except Exception as e:
        return [f"{path}: {e}"]
    if not isinstance(doc, dict):
        return [f"{path}: top level is not a mapping"]
    jobs = doc.get("jobs")
    if not isinstance(jobs, dict) or not jobs:
        errors.append(f"{path}: no jobs")
    else:
        for jname, job in jobs.items():
            if not isinstance(job, dict):
                continue
            if "uses" in job:
                ref = job["uses"]
                if isinstance(ref, str) and ref.startswith("./"):
                    target = os.path.join(os.path.dirname(path), "..", "..", ref[2:])
                    if not os.path.exists(os.path.normpath(target)):
                        errors.append(f"{path}: job {jname} uses {ref} which does not exist")
                continue
            for i, step in enumerate(job.get("steps", []) or []):
                if not isinstance(step, dict):
                    errors.append(f"{path}: job {jname} step {i} is not a mapping")
                    continue
                if "run" not in step and "uses" not in step:
                    errors.append(f"{path}: job {jname} step {i} has neither run nor uses")
    return errors


def main():
    root = os.path.join(os.path.dirname(__file__), "..", "..")
    workflows = sorted(glob.glob(os.path.join(root, ".github", "workflows", "*.yml")) +
                       glob.glob(os.path.join(root, ".github", "workflows", "*.yaml")))
    if not workflows:
        print("no workflow files found")
        return 1
    failures = []
    for path in workflows:
        errors = check_file(os.path.normpath(path))
        if errors:
            failures.extend(errors)
        else:
            print(f"ok   {os.path.basename(path)}")
    if failures:
        for e in failures:
            print(f"FAIL {e}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
