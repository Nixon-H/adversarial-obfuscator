"""Regression pin: phi repair must match predecessor edge multiplicity.

LLVM requires exactly one phi entry per predecessor EDGE, counted with
multiplicity -- a predecessor reaching the block through two edges needs
two entries, and duplicates beyond the edge count are rejected verbatim
("PHINode should have one entry for each predecessor").  The set-based
repair logic broke both directions: it never added the second entry a
multi-edge predecessor requires, and it kept duplicate entries left
behind when a control-flow pass collapsed a double edge into one.  That
corruption is what the --watermark matrix lane hit when bcf rewired the
splice topology: duplicate phi entries for a single-edge predecessor,
failing llc on every seed (reproduced 24/24 before the fix).

The pin drives a watermark-embedded module through the lane's exact pass
chain (bcf fla sub replay speculative) and verifies llc accepts the
output across seeds.
"""

import os
import random
import subprocess
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from irgen.compile import compile_py_to_ir, IrValue
from irgen.watermark import embed_watermark
from llvmgen.assemble import _llc_opaque_pointer_flags
from llvmgen.lower import lower_ir_to_llvm
from llvmgen.passes import apply_all

LANE_PASSES = ["bcf", "fla", "sub", "replay", "speculative"]

DEEP_SOURCE = """
def deep(a, b, c, d, e):
    x = a or b
""" + "\n".join(
    "    x = (x or %d) and (x or %d)" % (i, i + 1) for i in range(90)
) + """
    return x or 0
"""


@pytest.fixture(autouse=True)
def reset_ir():
    IrValue.reset_counter()


def _lane_compile(seed: int):
    mod = compile_py_to_ir(DEEP_SOURCE)
    meta = {"encoded": [1, 0] * 30, "build_seed": b"\x01" * 16, "patterns": {}}
    mod = embed_watermark(mod, b"\x42" * 16, meta)
    llvm0 = lower_ir_to_llvm(str(mod))
    random.seed(seed)
    return apply_all(llvm0, LANE_PASSES)


def _llc_binary():
    import shutil
    for name in ("llc", "llc-19", "llc-18", "llc-17", "llc-20", "llc-21"):
        path = shutil.which(name)
        if path:
            return path
    return None


_LLC = _llc_binary()
_requires_llc = pytest.mark.skipif(_LLC is None, reason="llc not installed")


def _llc_accepts(llvm: str) -> tuple:
    with tempfile.NamedTemporaryFile("w", suffix=".ll", delete=False) as fp:
        fp.write(llvm)
        path = fp.name
    try:
        r = subprocess.run([_LLC, *_llc_opaque_pointer_flags(_LLC), "-o", "/dev/null", path],
                           capture_output=True, text=True)
        return r.returncode == 0, r.stderr
    finally:
        os.unlink(path)


@_requires_llc
def test_phi_multiplicity_survives_lane_passes():
    llvm = _lane_compile(1)
    ok, err = _llc_accepts(llvm)
    assert ok, "llc rejected lane-pass output: %s" % err[:200]


@_requires_llc
def test_phi_multiplicity_multiple_seeds():
    for seed in (2, 3, 4):
        llvm = _lane_compile(seed)
        ok, err = _llc_accepts(llvm)
        assert ok, "seed %d: %s" % (seed, err[:160])


def test_no_duplicate_entries_for_single_edge_predecessors():
    """The emitted phi entries must exactly match predecessor multiplicity."""
    import re
    import collections
    llvm = _lane_compile(1)
    funcs = re.split(r"\ndefine ", llvm)[1:]
    checked = 0
    for fb in funcs:
        end = fb.find("\n}")
        body = fb[:end] if end > 0 else fb
        blocks = {}
        cur = None
        for line in body.splitlines():
            m = re.match(r"^([A-Za-z0-9_.$]+):\s*$", line.strip())
            if m:
                cur = m.group(1)
                blocks[cur] = []
            elif cur and line.strip():
                blocks[cur].append(line.strip())
        preds = collections.defaultdict(list)
        for name, blines in blocks.items():
            is_sw = any(l.startswith("switch ") for l in blines)
            for l in blines:
                if l.startswith("br ") or l.startswith("switch ") or (is_sw and "label %" in l):
                    for t in re.findall(r"label\s+%([A-Za-z0-9_.$]+)", l):
                        preds[t].append(name)
        for name, blines in blocks.items():
            for l in blines:
                pm = re.match(r"%[A-Za-z0-9_.$]+ = phi \S+ (.*)", l)
                if not pm:
                    continue
                entries = sorted(re.findall(
                    r"\[\s*[^,\]]+?\s*,\s*%([A-Za-z0-9_.$]+)\s*\]", pm.group(1)))
                actual = sorted(preds.get(name, []))
                assert entries == actual, (
                    "block %s phi entries %s != predecessors %s" % (name, entries, actual))
                checked += 1
    assert checked > 0, "vacuous: no phi blocks checked"
