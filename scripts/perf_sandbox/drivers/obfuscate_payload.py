"""
obfuscate_payload.py

Purpose:
    Measurement driver: run the AST obfuscation transform over a
    payload a fixed number of times with a fixed seed, holding the
    result so the work cannot be optimised away, and print the output
    length to stdout for a sanity check.

Architectural Role:
    Workload body for the ``obfuscate_payload`` entry of the read-only
    perf sandbox. The transform is the dominant cost of a build, so
    its wall time and peak RSS are the sandbox's primary numbers.

Dependencies:
    obfuscator.core.ObfuscationTransformer; the payload is read from
    the frozen snapshot.

Security Relevance:
    Seeded explicitly: an unseeded transform varies per run, which
    would make both the timing and the output size irreproducible.
"""

import argparse
import hashlib
import os
import sys

SEED = 42


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Time the AST obfuscation transform.")
    parser.add_argument("--payload", required=True, help="source file to transform")
    parser.add_argument("--iterations", type=int, default=3,
                        help="transforms per process (default: %(default)s)")
    return parser.parse_args(argv)


def main(argv=None):
    args = _parse_args(argv)
    with open(args.payload, "r", encoding="utf-8") as fh:
        source = fh.read()
    # The transform reports progress on stdout. It goes to devnull so the
    # measured stdout is only the summary line below, which must be
    # byte-identical across repeats.
    digest = hashlib.sha256()
    total = 0
    with open(os.devnull, "w", encoding="utf-8") as sink:
        real_stdout = sys.stdout
        sys.stdout = sink
        try:
            from obfuscator.core import ObfuscationTransformer
            for _ in range(args.iterations):
                output = ObfuscationTransformer(seed=SEED).transform(source)
                total += len(output)
                digest.update(output.encode("utf-8"))
        finally:
            sys.stdout = real_stdout
    # The sandbox compares this line across repeats: a seeded transform that
    # emits different code per run is measuring different work each time.
    print("transformed_bytes=%d iterations=%d sha256=%s"
          % (total, args.iterations, digest.hexdigest()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
