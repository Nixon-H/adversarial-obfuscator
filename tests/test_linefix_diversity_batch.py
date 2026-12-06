"""LA-431/435/436/442/445 regression pins."""
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.distributed.diversity_pool import DistributedDiversityPool  # noqa: E402
from scripts.distributed.dist_watermark import _shamir_reconstruct  # noqa: E402


# ---- LA-431 ----

def test_mixed_length_shares_rejected():
    with pytest.raises(ValueError, match="inconsistent share lengths"):
        _shamir_reconstruct([(0, b"abcd"), (1, b"ab")], 2)


def test_consistent_length_shares_accepted_shape():
    # length validation happens before interpolation; equal lengths pass it
    try:
        _shamir_reconstruct([(0, b"\x00" * 4), (1, b"\x00" * 4)], 2)
    except ValueError as e:
        assert "inconsistent" not in str(e)


# ---- LA-435 ----

def test_builtin_variants_are_bytecode_distinct():
    pool = DistributedDiversityPool()
    base = "x = 1\nprint(x)\n"
    variants = pool.generate_variants(base, 3)
    bytecodes = set()
    for v in variants:
        co = compile(v.code, "<v>", "exec")
        bytecodes.add(co.co_code + str(co.co_consts).encode())
    assert len(bytecodes) == 3, "bytecode-identical variants: no diversity"


def test_builtin_variants_preserve_semantics():
    pool = DistributedDiversityPool()
    base = "x = 41\nprint(x + 1)\n"
    variants = pool.generate_variants(base, 2)
    for v in variants:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            exec(compile(v.code, "<v>", "exec"), {"__name__": "__main__"})
        assert buf.getvalue() == "42\n"


def test_diversity_is_not_comment_only():
    pool = DistributedDiversityPool()
    variants = pool.generate_variants("x = 1\n", 1)
    code = variants[0].code
    assert "_nx_dv_" in code
    assert any(line.strip().startswith("_nx_dv_") and "=" in line
               and not line.strip().startswith("#")
               for line in code.splitlines())


# ---- LA-436 ----

def test_regenerate_variants_clears_stale():
    pool = DistributedDiversityPool()
    pool.generate_variants("x = 1\n", 5)
    assert len(pool._variants) == 5
    pool.generate_variants("x = 1\n", 2)
    assert len(pool._variants) == 2
    assert max(pool._variants) == 1


def test_reconfigure_nodes_clears_stale():
    pool = DistributedDiversityPool()
    pool.setup_nodes(6)
    assert len(pool._nodes) == 6
    pool.setup_nodes(2)
    assert len(pool._nodes) == 2
    assert max(pool._nodes) == 1


# ---- LA-442 ----

def _mkmsg(source, ts):
    from scripts.distributed.recovery_prevention import TrafficMessage
    return TrafficMessage(source=source, destination=1, timestamp=ts,
                          length=10, payload=b"x", is_noise=False)


def test_constant_time_no_evidence_fails_closed():
    from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer
    rp = ExecutionRecoveryPreventer()
    # one message per source: no interval evidence anywhere
    rp._traffic_log.append(_mkmsg(0, 1.0))
    rp._traffic_log.append(_mkmsg(1, 1.0))
    assert rp.is_constant_time_traffic() is False


def test_constant_time_real_evidence_still_evaluated():
    from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer
    rp = ExecutionRecoveryPreventer()
    base = 1000.0
    for i in range(5):
        rp._traffic_log.append(_mkmsg(0, base + i * 1.0))
    assert rp.is_constant_time_traffic() is True
    # jittered traffic is not constant-time
    rp2 = ExecutionRecoveryPreventer()
    rp2._traffic_log.append(_mkmsg(0, base))
    rp2._traffic_log.append(_mkmsg(0, base + 0.1))
    rp2._traffic_log.append(_mkmsg(0, base + 5.0))
    assert rp2.is_constant_time_traffic() is False


# ---- LA-445 ----

def test_empty_pass_sets_clear_error():
    from scripts.diversity.generator import generate_variant
    with pytest.raises(ValueError, match="pass_sets is empty"):
        generate_variant("x = 1\n", 0, {"pass_sets": []})


def test_nonempty_pass_sets_unaffected():
    from scripts.diversity.generator import generate_variant
    out = generate_variant("x = 1\nprint(x)\n", 0,
                           {"pass_sets": [["rename"]]})
    assert isinstance(out, str)
