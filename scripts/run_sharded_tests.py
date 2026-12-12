#!/usr/bin/env python3
"""Run the pytest suite in contiguous alphabetical shards, one process each.

Why this exists: a single pytest process accumulating the whole 31k+ suite
retains objects for every test outcome and never releases them (measured:
monotonic non-plateauing RSS growth, ~25 MB per heavy parametrized file,
and PYTHONMALLOC=malloc does not help because the retention is structural,
not arena hoarding).  On memory-ceiling runners the process dies silently
mid-suite — the linux bitslice-51% death signature.  Running contiguous
shards in sequential fresh processes resets accumulation at each boundary
while preserving the exact concatenated test ordering of a single run.

Semantics: every shard runs even if an earlier one fails (same evidence
completeness as one monolithic pytest invocation without -x); the exit
status is non-zero if any shard failed.
"""
from __future__ import annotations

import argparse
import glob
import os
import subprocess
import sys


def shard_files(test_root: str, shards: int) -> list[list[str]]:
    # python_files in pytest.ini is "test_*.py bench_*.py" — both patterns
    # must be sharded or the 24 bench files with real test functions
    # silently drop out of CI.  test_data/ and fixtures/ are excluded by
    # norecursedirs there and by the flat top-level glob here alike.
    files = sorted(
        glob.glob(os.path.join(test_root, "test_*.py"))
        + glob.glob(os.path.join(test_root, "bench_*.py"))
    )
    if not files:
        raise SystemExit(f"no test files found under {test_root}")
    # Contiguous blocks: concatenating shard order reproduces the exact
    # ordering of a single pytest run, so behaviour is unchanged except
    # at process boundaries.  Blocks (not stride interleaving) keep this
    # property obvious.
    n = len(files)
    out = []
    for s in range(shards):
        lo = (n * s) // shards
        hi = (n * (s + 1)) // shards
        out.append(files[lo:hi])
    return out


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--shards", type=int, default=4)
    parser.add_argument("--test-root", default="tests")
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("pytest_args", nargs=argparse.REMAINDER,
                        help="arguments forwarded to each pytest invocation; "
                             "use -- to separate them from runner options")
    args = parser.parse_args(argv)

    shards = shard_files(args.test_root, max(1, args.shards))
    pytest_args = args.pytest_args
    if pytest_args and pytest_args[0] == "--":
        pytest_args = pytest_args[1:]

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    failures = 0
    for idx, batch in enumerate(shards, 1):
        print(f"=== shard {idx}/{len(shards)}: {len(batch)} files "
              f"({os.path.basename(batch[0])} .. {os.path.basename(batch[-1])}) ===",
              flush=True)
        cmd = [args.python, "-u", "-m", "pytest", *batch, *pytest_args]
        rc = subprocess.run(cmd, env=env).returncode
        if rc != 0:
            failures += 1
            print(f"=== shard {idx}/{len(shards)} FAILED rc={rc} ===", flush=True)
    if failures:
        print(f"sharded run: {failures}/{len(shards)} shards failed", flush=True)
        return 1
    print(f"sharded run: all {len(shards)} shards passed", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
