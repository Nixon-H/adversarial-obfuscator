"""LA-1086: restamp probe replicates the runtime filter byte-for-byte.

The runtime self-check skips LINES containing the stamp values; the
probe deleted only the assignment substrings, leaving newlines and
line remainders in the hashed stream -- restamping a byte stream the
runtime never hashes, invalidating the attack evidence.
"""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(ROOT + "/pydeobsbench/selfcheck_bypass2.py", encoding="utf-8").read()


def test_line_granular_exclusion():
    assert "splitlines(keepends=True)" in SRC, \
        "the probe must replicate line-granular exclusion (LA-1086)"


def test_substring_deletion_gone():
    assert "body.replace(ck.group(0)" not in SRC, \
        "substring deletion hashed a different byte stream than the runtime"


def test_positive_control_merkle_intact():
    assert "def merkle(content)" in SRC and "_NX_SELF_CK" in SRC, \
        "probe machinery must survive"


def test_filter_semantics_match_runtime():
    # runtime filter: whole lines containing values excluded, keepends
    values = ["a" * 64, "b" * 64]
    sample = 'x = 1\n_NX_SELF_CK = "%s"\ny = 2\n' % values[0]
    lines = sample.splitlines(keepends=True)
    body = "".join(l for l in lines if not any(v and v in l for v in values))
    assert body == "x = 1\ny = 2\n", \
        "line containing the stamp value must be entirely excluded"
