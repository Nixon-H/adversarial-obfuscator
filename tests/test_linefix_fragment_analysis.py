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
    """Valid random instruction streams always fragment with full coverage;
    random garbage is refused fail-closed (LA-551)."""
    from scripts.fragment.fragment_compiler import FragmentAnalyzer
    lengths = {0: 1, 1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3,
               9: 2, 10: 3, 11: 3, 12: 3, 13: 3, 14: 4, 15: 1, 16: 5,
               17: 5, 18: 5, 19: 1, 20: 1, 21: 1, 22: 1, 23: 5, 24: 1,
               25: 2, 26: 2, 34: 10}
    random.seed(11)
    for _ in range(100):
        # build a random but VALID instruction stream
        blob = bytearray()
        while len(blob) < random.randint(5, 1400):
            op = random.choice(list(lengths))
            need = lengths[op]
            blob += bytes([op]) + bytes(random.randint(0, 255)
                                        for _ in range(need - 1))
        blob = bytes(blob)
        frags = FragmentAnalyzer().analyze(blob)
        assert frags, "no fragments produced for valid non-empty input"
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
    # LA-551: the compiler correctly refuses input that does not parse
    # under the VM opcode encoding, so the positive control must be a
    # genuinely valid instruction stream -- garbage bytes are the
    # negative case, not a compilation input.
    stream = bytearray()
    for _ in range(60):
        stream += bytes([1, 0, 0])      # opcode 1: 3-byte instruction
        stream += bytes([0])            # opcode 0: 1-byte instruction
        stream += bytes([16, 0, 0, 0, 0])  # opcode 16: 5-byte, boundary op
    frags = c.compile_all(bytes(stream))
    assert len(frags) > 0


def test_garbage_input_refused_fail_closed():
    """LA-551 negative control: random garbage byte strings are not valid
    instruction streams and must be refused, never fragmented into
    desynchronized coverage."""
    import pytest
    from scripts.fragment.fragment_compiler import FragmentAnalyzer
    random.seed(99)
    refusals = 0
    for _ in range(50):
        blob = bytes(random.randint(35, 255)
                     for _ in range(random.randint(5, 200)))
        # bytes >= 35 are never valid opcodes, so the stream is unparseable
        with pytest.raises(ValueError):
            FragmentAnalyzer().analyze(blob)
        refusals += 1
    assert refusals == 50
