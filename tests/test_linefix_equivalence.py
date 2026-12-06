"""LA-433/434 regression pins: sound normalization, base-anchored equivalence."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.diversity_pool import (
    DistributedDiversityPool, _normalize_for_equivalence as norm)

BASE = "x = 1\ny = x + 2\nprint(y)\n"


def test_la434_uniform_wrong_variants_fail():
    # audit reproduction: custom generator emitting the same wrong program
    # for every variant used to pass (variants only compared to each other)
    pool = DistributedDiversityPool(pool_secret=b"p" * 32)
    pool._variant_generator = lambda vid, seed: "x = 9999\nevil()\n"
    pool.generate_variants(BASE, 3)
    assert pool.verify_semantic_equivalence() is False


def test_la434_builtin_positive_control():
    pool = DistributedDiversityPool(pool_secret=b"p" * 32)
    pool.generate_variants(BASE, 3)
    assert pool.verify_semantic_equivalence() is True


def test_la433_user_nop_with_side_effects_not_dropped():
    a = norm("_nop_ab12 = write_audit()\nx = 1\n")
    b = norm("x = 1\n")
    assert a != b, "user nop assignments with effects must survive normalization"


def test_la433_constant_nop_still_absorbed():
    c = norm("_nop_ab12 = 42\nx = 1\n")
    b = norm("x = 1\n")
    assert c == b, "generator-shape constant nops must still invert"


def test_la433_side_effect_ordering_not_sorted():
    d = norm("x = f()\ny = g()\n")
    e = norm("y = g()\nx = f()\n")
    assert d != e, "side-effecting assignment order is observable"


def test_la433_pure_reorders_still_absorbed():
    f = norm("x = 1\ny = 2\n")
    g = norm("y = 2\nx = 1\n")
    assert f == g
