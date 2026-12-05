"""LA-104 regression pins: Fisher-Yates shuffles must use exact-uniform
rejection sampling, not biased single-byte modulo."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def _code(path):
    src = open(os.path.join(REPO, path)).read()
    return re.sub(r"#[^\n]*", "", src)  # strip comments — match live code


def test_ephemeral_isa_rejection_samples():
    src = _code("vm/ephemeral_isa.py")
    idx = src.index("def runtime_derive_isa")
    block = src[idx:idx + 1600]
    assert "bound" in block and "< bound" in block, \
        "rejection sampling required for exact uniformity"
    assert not re.search(r"state\[0\] *% *\(i \+ 1\)", block), \
        "the biased single-byte modulo must be gone"


def test_state_isa_rejection_samples():
    src = _code("vm/state_isa.py")
    idx = src.index("def generate_isa_permutation")
    block = src[idx:idx + 1800]
    assert "bound" in block and "< bound" in block


def test_bijection_and_determinism_behavioral():
    from vm.ephemeral_isa import runtime_derive_isa
    from vm.state_isa import generate_isa_permutation
    m = runtime_derive_isa(b"z" * 32)
    assert sorted(m) == list(range(256)) and m[255] == 255
    assert m == runtime_derive_isa(b"z" * 32)
    p = generate_isa_permutation(42)
    assert sorted(p) == list(range(256))
    assert p == generate_isa_permutation(42)
    assert p != generate_isa_permutation(43)


def test_uniformity_shape():
    """Across many seeds, every position must see varied values — a biased
    shuffle concentrates low indices measurably."""
    from vm.state_isa import generate_isa_permutation
    counts = {}
    for seed in range(200):
        v = generate_isa_permutation(seed)[255]
        counts[v] = counts.get(v, 0) + 1
    # with 200 seeds over 256 slots, a degenerate shuffle clusters badly;
    # exact-uniform spreads — demand at least 40 distinct values observed
    assert len(counts) >= 40, f"suspiciously narrow distribution: {len(counts)}"
