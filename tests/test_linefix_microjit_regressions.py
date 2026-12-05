"""LA-023 regression pins: register swap maps must validate as composed
bijections — non-injective or colliding maps fail closed."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CODE = b'\x48\x89\xc0'  # mov rax, rax


def _eng():
    from irgen.microjit import MicroJITEngine
    return MicroJITEngine(42)


def test_identity_map_accepted():
    _eng().swap_registers(CODE, {0: 0})


def test_bijective_swap_accepted():
    """Feature preservation: legitimate bijections must not over-reject."""
    _eng().swap_registers(CODE, {0: 1, 1: 0})


def test_non_injective_rejected():
    """Two source registers merging into one target is silent semantic
    corruption — must fail closed."""
    import pytest
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {0: 3, 1: 3})


def test_identity_collision_rejected():
    """A target colliding with an unmapped register's implicit identity is
    a merge even though explicit values look unique."""
    import pytest
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {0: 5})


def test_out_of_range_rejected():
    import pytest
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {0: 16})
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {-1: 0})


def test_non_integer_rejected():
    import pytest
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {0: "rax"})
    with pytest.raises(ValueError):
        _eng().swap_registers(CODE, {True: 0})
