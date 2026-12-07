"""LA-1594/LA-1595 regression pins.

The lowering parity harness must compare the receivers and async iterators it
claims to compare.  These pins keep both directions honest: the real shim
passes, while semantically broken shims are detected even when they preserve
the nominal return value that the old test relied on.
"""

import pytest

from obfuscator import lowering_shim as shim
from tests import test_lowering_parity_141 as parity


_CASE_BY_OP = {op: (setup, expr) for op, setup, expr in parity.CASES}


@pytest.mark.parametrize("op", sorted(parity._MUTATION_STATE_PROBES))
def test_real_shim_preserves_observable_mutation_state(op):
    setup, expr = _CASE_BY_OP[op]
    parity._assert_case_parity(op, setup, expr)


@pytest.mark.parametrize("op", ["list.append", "dict.update", "setattr"])
def test_noop_mutating_shim_is_detected_despite_none_return(op, monkeypatch):
    setup, expr = _CASE_BY_OP[op]
    token = "_nxk_" + op.replace(".", "_")
    monkeypatch.setattr(shim, token, lambda *args, **kwargs: None)
    with pytest.raises(AssertionError, match="lowered post-state differs"):
        parity._assert_case_parity(op, setup, expr)


def test_async_aiter_positive_control_consumes_real_shim_iterator():
    assert parity._run_async_builtin_parity("aiter") == ([1, 2], [1, 2])


def test_async_anext_positive_control_tracks_iterator_advancement():
    assert parity._run_async_builtin_parity("anext") == ((1, [2]), (1, [2]))


def test_async_aiter_detects_substituted_empty_iterator():
    async def empty():
        if False:
            yield None

    def broken_aiter(_obj):
        return empty()

    with pytest.raises(AssertionError, match="async parity mismatch"):
        parity._run_async_builtin_parity("aiter", aiter_impl=broken_aiter)


def test_async_anext_detects_wrong_first_value():
    async def broken_anext(_it):
        return 99

    with pytest.raises(AssertionError, match="async parity mismatch"):
        parity._run_async_builtin_parity("anext", anext_impl=broken_anext)
