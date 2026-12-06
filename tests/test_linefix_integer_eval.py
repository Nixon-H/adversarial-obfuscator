"""LA-1121: integer evaluator honours the ValueError contract and C semantics.

Division by zero raised raw ZeroDivisionError, escaping the documented
ValueError validation contract; FloorDiv used Python floor semantics while
the expressions model the artefact's C arithmetic, where division truncates
toward zero -- a different arithmetic question.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench.transform_solvers import evaluate_integer_expression  # noqa: E402


def test_division_truncates_toward_zero_like_c():
    assert evaluate_integer_expression("-7 // 2") == -3, \
        "C truncates: -7/2 == -3, not Python's floor -4"
    assert evaluate_integer_expression("7 // -2") == -3
    assert evaluate_integer_expression("7 // 2") == 3
    assert evaluate_integer_expression("-7 // -2") == 3


def test_zero_divisor_is_validation_error_not_raw_exception():
    with pytest.raises(ValueError, match="division by zero"):
        evaluate_integer_expression("1 // 0")
    # contract check: ZeroDivisionError must never escape as itself
    try:
        evaluate_integer_expression("5 // (3 - 3)")
    except ZeroDivisionError:
        pytest.fail("raw ZeroDivisionError escaped the ValueError contract")
    except ValueError:
        pass


def test_width_contract_still_enforced():
    with pytest.raises(ValueError):
        evaluate_integer_expression(str(2 ** 70))
