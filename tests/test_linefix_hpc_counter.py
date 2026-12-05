"""LA-080 regression pins: HPC measurement must use one persistent counter
and hardware-meaningful plausibility."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_arithmetic_expected_value():
    """The LFSR pseudo-random 'expected' value had no relationship to any
    hardware counter — it must be gone entirely."""
    src = open(os.path.join(REPO, "runtime", "src", "hpc.rs")).read()
    assert "expected_counter_value" not in src


def test_single_counter_measurement():
    """read_pmc opens a fresh counter per call; before/after pairs measure
    nothing. Both consumers must use measure_delta instead."""
    src = open(os.path.join(REPO, "runtime", "src", "hpc_key.rs")).read()
    # live calls are gone (comments may mention the history)
    assert "hpc::read_pmc(" not in src
    assert src.count("hpc::measure_delta(") >= 2


def test_plausibility_is_hardware_meaningful():
    """real_hardware derives from a nonzero count after work that must
    produce cache misses — not from equality with arithmetic."""
    src = open(os.path.join(REPO, "runtime", "src", "hpc_key.rs")).read()
    assert "delta != 0" in src
    assert "delta == expected" not in src
