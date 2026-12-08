#!/usr/bin/env python3
"""Profile the obfuscation pipeline to find hot spots.

Usage: python3 scripts/profile_pipeline.py [--output profile.stats]
"""
import argparse
import cProfile
import os
import pstats
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# LA-772: the pre-fix repeated the SAME "def add" ten times, so the
# profiled payload was one trivial function overwritten nine times -- not
# a realistic complexity/size profile of what the pipeline transforms.
# Distinct varied functions exercise real per-function work.
SOURCE = "\n".join(
    "def add_{i}(a, b):\n"
    "    total = a + b * {i}\n"
    "    for step in range({i} + 2):\n"
    "        total = (total + step) ^ (total >> 1)\n"
    "    return total\n".format(i=i)
    for i in range(10))
DEFAULT_OUTPUT = "pipeline.prof"


def _parse_args(argv=None):
    """Parse the documented CLI instead of treating sys.argv[1] as a path."""
    parser = argparse.ArgumentParser(
        description="Profile the obfuscation pipeline to find hot spots.")
    parser.add_argument(
        "--output", default=DEFAULT_OUTPUT,
        help="profile statistics output path (default: %(default)s)")
    return parser.parse_args(argv)


def run():
    from obfuscator.core import ObfuscationTransformer
    t = ObfuscationTransformer(seed=42)
    for _ in range(5):
        t.transform(SOURCE)


def main(argv=None):
    args = _parse_args(argv)
    cProfile.run("run()", args.output)
    p = pstats.Stats(args.output)
    p.sort_stats("cumtime").print_stats(20)
    print(f"\nProfile saved to {args.output}")
    print(f"View with: python3 -m pstats {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
