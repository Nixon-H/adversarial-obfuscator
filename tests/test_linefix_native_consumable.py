"""LA-335 regression pins: consumable native benchmark arguments must be
re-created per invocation, and a native symbol that exists but fails to
execute must surface as a harness error — never silently n/a."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.benchmark import lowering_perf  # noqa: E402


def _next_case():
    for c in lowering_perf.CASES:
        if c["family"] == "protocol" and c["op"] == "next":
            return c
    raise AssertionError("next case missing")


class _FakeNative:
    """Mimics the compiled kernel surface for the ops we exercise."""

    def next_impl(self, it):
        return next(it)


class _RaisingNative:
    def boom_impl(self, *a, **k):
        raise StopIteration()


def test_next_case_uses_per_call_factory():
    case = _next_case()
    assert case.get("nativargs_factory") is not None
    # the factory produces independent fresh iterators each call
    a1 = case["nativargs_factory"]()[0]
    a2 = case["nativargs_factory"]()[0]
    assert a1 is not a2
    assert next(a1) == 1 and next(a2) == 1


def test_next_case_survives_repeated_native_calls():
    """Behavioral witness: the native thunk must succeed across many
    invocations — before the fix the first call exhausted the shared
    pre-created iterator and every later call raised StopIteration."""
    case = _next_case()
    import types
    fake = types.SimpleNamespace()
    from obfuscator.kernel_gen import _token as kg_token
    setattr(fake, kg_token("next"), lambda it: next(it))
    row = lowering_perf.time_case(case, n=lowering_perf.MIN_N, repeats=2,
                                  native_module=fake)
    assert "native_error" not in row, row.get("native_error")
    assert "native_us" in row
    assert row.get("native_ok") is True


def test_failing_native_symbol_surfaces_error_not_silent_na():
    """A native symbol that exists but raises must record native_error."""
    case = _next_case()
    import types
    fake = types.SimpleNamespace()
    from obfuscator.kernel_gen import _token as kg_token

    def _boom(it):
        raise RuntimeError("kernel exploded")
    setattr(fake, kg_token("next"), _boom)
    row = lowering_perf.time_case(case, n=lowering_perf.MIN_N, repeats=1,
                                  native_module=fake)
    assert "native_us" not in row  # no fabricated timing
    assert "native_error" in row
    assert "kernel exploded" in row["native_error"] or "RuntimeError" in row["native_error"]


def test_markdown_renders_error_not_bare_na():
    row = {"family": "protocol", "op": "next", "plain_us": 1.0,
           "shim_us": 2.0, "ratio": 2.0, "ok": True,
           "native_error": "RuntimeError: boom"}
    meta = {"python": "3", "platform": "test", "host": "test",
            "date": "2026-12-04", "iterations": 1, "repeats": 1,
            "timer": "test", "families": ["protocol"]}
    md = lowering_perf.format_markdown(
        {"meta": meta, "results": [row], "summary": {}})
    assert "ERROR" in md
    # and the error shape must not be the silent triple-n/a
    lines = [l for l in md.splitlines() if "next" in l]
    assert lines and "ERROR" in lines[0]


def test_missing_symbol_still_clean_na():
    """A genuinely absent native implementation remains n/a (no error)."""
    case = _next_case()
    import types
    fake = types.SimpleNamespace()  # no symbols at all
    row = lowering_perf.time_case(case, n=lowering_perf.MIN_N, repeats=1,
                                  native_module=fake)
    assert "native_us" not in row
    assert "native_error" not in row
