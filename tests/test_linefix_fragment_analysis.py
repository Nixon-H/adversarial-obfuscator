"""LA-549: fragment analysis advance used boundaries.index() control flow.

A linear search over the boundary list drove the iteration: any end
escaping the boundary set raised ValueError and crashed analysis on
ordinary bytecode.  Advance is now positional scanning that cannot
raise and cannot loop.
"""
import random
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_index_control_flow():
    src = open(ROOT + "/scripts/fragment/fragment_compiler.py",
               encoding="utf-8").read()
    assert "boundaries.index(end)" not in src, \
        "index-search control flow must never come back"


def test_fuzz_stability_and_coverage():
    """Random bytecode never crashes and always covers the input."""
    from scripts.fragment.fragment_compiler import FragmentAnalyzer
    random.seed(11)
    for _ in range(100):
        blob = bytes(random.randint(0, 255)
                     for _ in range(random.randint(5, 1500)))
        frags = FragmentAnalyzer().analyze(blob)
        assert frags, "no fragments produced for non-empty input"
        assert frags[0][0] == 0
        assert frags[-1][1] == len(blob), \
            "fragment coverage must reach the end of the input"
        # contiguity: no gaps or overlaps
        for a, b in zip(frags, frags[1:]):
            assert a[1] == b[0], "fragment stream is not contiguous"


def test_no_boundary_opcodes_blob():
    """A blob with zero natural boundary opcodes still analyzes."""
    from scripts.fragment.fragment_compiler import FragmentAnalyzer
    blob = bytes([0x01, 0x01, 0x01] * 300)
    frags = FragmentAnalyzer().analyze(blob)
    assert frags and frags[-1][1] == len(blob)


def test_compile_positive_control():
    """No regression: ordinary compilation still produces fragments."""
    from scripts.fragment.fragment_compiler import FragmentCompiler
    c = FragmentCompiler(chain_key=b"k" * 32)
    frags = c.compile_all(b"PAYLOAD-DATA-BLOCK" * 20)
    assert len(frags) > 0
