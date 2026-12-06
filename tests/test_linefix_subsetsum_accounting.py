"""LA-341 regression pins: the subset-sum pass must report predicates as
applied only when branches actually use them — every emitted helper is
load-bearing, no dead arrays, no inflated count."""
import random
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.c_transform import insert_subset_sum_predicates  # noqa: E402


def _src_with_ifs(n=3):
    body = "\n".join(
        f"    if (x > {i}) {{\n        printf(\"%d\", {i});\n    }}"
        for i in range(n))
    return ("#include <stdio.h>\n"
            "int main(void) {\n"
            "    int x = 1;\n"
            f"{body}\n"
            "    return 0;\n"
            "}\n")


def test_no_eligible_branches_emits_nothing_and_claims_nothing():
    src = "int main(void) { return 0; }\n"  # no if-lines at all
    out, count = insert_subset_sum_predicates(src, b"seed", random.Random(1))
    assert count == 0
    assert out == src  # no dead helper pollution
    assert "__nx_ss" not in out


def test_every_wrapped_branch_guarantees_at_least_one():
    """Across many seeds, a source WITH eligible branches must always wrap
    at least one — the count can never again be nonzero-with-zero-use or
    zero-use-with-nonzero-count."""
    src = _src_with_ifs(2)  # few branches: p=0.2 usually selects none
    zero_wrap_seeds = 0
    for seed in range(60):
        out, count = insert_subset_sum_predicates(
            src, b"seed", random.Random(seed))
        wrapped = out.count("if ((__nx_ss_check(")
        if count > 0:
            assert wrapped >= 1
            assert wrapped == count
        else:
            zero_wrap_seeds += 1
    # the guarantee: with eligible branches the pass never reports 0
    assert zero_wrap_seeds == 0


def test_emitted_arrays_match_wrapped_count():
    """No dead helpers: the number of emitted set arrays equals the number
    of wrapping predicates equals the returned count."""
    src = _src_with_ifs(8)
    out, count = insert_subset_sum_predicates(src, b"seed", random.Random(7))
    import re
    decls = len(re.findall(
        r"static const unsigned long long __nx_ss_set_\d+\[\]", out))
    wrapped = out.count("if ((__nx_ss_check(")
    assert decls == count
    assert wrapped == count


def test_count_never_exceeds_eligible():
    src = _src_with_ifs(1)
    out, count = insert_subset_sum_predicates(src, b"seed", random.Random(3))
    assert count <= 1


def test_transform_deterministic_per_seed():
    src = _src_with_ifs(4)
    out1, c1 = insert_subset_sum_predicates(src, b"seed", random.Random(42))
    out2, c2 = insert_subset_sum_predicates(src, b"seed", random.Random(42))
    assert out1 == out2 and c1 == c2
