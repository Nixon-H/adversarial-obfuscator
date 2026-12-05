"""LA-555: randomized execution was not semantics-preserving.

Raw shuffles permuted arbitrary dependent statements -- fragments
defining values used by later fragments failed or computed wrong
results, and 'commutative merging' cannot repair sequential dependency
violations.  Randomization now uses dependency-respecting linear
extensions: write-before-read edges preserved, independent fragments
still permute.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)

DEPENDENT = "base = 10\n\ndoubled = base * 2\n\nfinal = doubled + 5\n"


def test_dependent_code_correct_across_seeds():
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    for seed in range(10):
        ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=20)
        ex.fragment_code(DEPENDENT)
        ns = ex.execute_all_randomized(seed=seed)
        assert ns["final"] == 25, \
            "seed %d: dependent computation broke under permutation" % seed


def test_independent_fragments_still_permute():
    """The timing-randomization property survives honestly."""
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=16)
    ex.fragment_code("a = 1\nb = 2\nc = 3\nd = 4\n")
    orders = {tuple(ex._random_linear_extension(s)) for s in range(10)}
    assert len(orders) > 1, "independent fragments no longer permute"


def test_no_raw_shuffle():
    src = open(ROOT + "/scripts/fragment/micro_fragment.py",
               encoding="utf-8").read()
    i = src.index("def execute_all_randomized")
    body = src[i:i+1800]
    assert "rng.shuffle" not in body, \
        "raw shuffles of dependent statements must never come back"


def test_dependency_edges_respected():
    """Write-before-read ordering is invariant across all seeds."""
    from scripts.fragment.micro_fragment import MicroFragmentExecutor
    ex = MicroFragmentExecutor(master_key=b"m" * 32, fragment_size=20)
    ex.fragment_code(DEPENDENT)
    for seed in range(10):
        order = ex._random_linear_extension(seed)
        # fragment containing 'base = 10' must precede readers
        pos = {fidx: i for i, fidx in enumerate(order)}
        deps = ex._fragment_dependencies()
        for b in range(len(ex.fragments)):
            for a in range(b):
                if deps[a][0] & deps[b][1]:
                    assert pos[a] < pos[b], \
                        "dependency edge violated at seed %d" % seed
