"""LA-282/283 regression pins: SSA mutation must not substitute example
data for real coverage; SGX zero-test runs must fail validation."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_no_example_substitution():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage13_ssa_mutation.py")).read()
    assert '"example_func"' not in src
    assert "refusing to substitute example data" in src


def test_sgx_zero_tests_is_error():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage26_sgx.py")).read()
    region = src.split("ZERO tests", 1)[0][-200:]
    assert 'log("ERROR"' in region


def test_sgx_real_pass_still_green():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage26_sgx.py")).read()
    assert "SGX tests passed" in src
