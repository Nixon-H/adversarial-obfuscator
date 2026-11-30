"""Regression pins for sound semantic-equivalence verification.

The old verify_semantic_equivalence compared SETS of AST operation types:
x = 1 and x = 99999 * evil() can share an op-set, so arbitrary semantic
differences passed as 'equivalent'.  The repair compares normalized ASTs,
where normalization inverts exactly the generator's transformation
classes.  These tests pin both directions.
"""
from scripts.distributed.diversity_pool import (
    DistributedDiversityPool,
    VariantInfo,
)

BASE = """x = a + b
y = c + d
z = x + y
result = z * 2
"""


def _pool(num=4):
    pool = DistributedDiversityPool(pool_secret=b"\x00" * 32)
    pool.generate_variants(BASE, num)
    return pool


def _inject(pool, vid, code):
    pool._variants[vid] = VariantInfo(
        variant_id=vid, code=code, checksum=b"",
        deployed_on=None, deployed_at=None)


def test_generator_variants_verify():
    assert _pool().verify_semantic_equivalence()


def test_constant_change_rejected():
    pool = _pool()
    _inject(pool, 900, BASE.replace("z * 2", "z * 3"))
    assert not pool.verify_semantic_equivalence()


def test_call_target_change_rejected():
    pool = _pool()
    _inject(pool, 901, "x = a + b\ny = c + d\nz = x + y\nresult = quux(w)\n")
    assert not pool.verify_semantic_equivalence()


def test_op_set_no_longer_sufficient():
    # the exact false-positive class: identical op categories, different
    # semantics -- must reject now
    pool = _pool()
    _inject(pool, 902, "x = a - b\ny = c + d\nz = x + y\nresult = z * 2\n")
    assert not pool.verify_semantic_equivalence()


def test_unparseable_rejected():
    pool = _pool()
    _inject(pool, 903, "def broken(:\n")
    assert not pool.verify_semantic_equivalence()
