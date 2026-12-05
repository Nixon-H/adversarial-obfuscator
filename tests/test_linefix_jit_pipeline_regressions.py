"""LA-021 regression pins: jit_pipeline must never emit a module that drops
target functions without a callable replacement."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_pipeline_fails_closed():
    """The transformation cannot produce an executable module — it must
    refuse rather than emit silently-broken output."""
    import pytest
    from irgen.jit_template import jit_pipeline
    from irgen.compile import IrModule
    mod = IrModule("test")
    with pytest.raises(NotImplementedError, match="cannot produce an executable"):
        jit_pipeline(mod, ["target"], b"\x00" * 32)


def test_failure_message_names_the_defect():
    from irgen.jit_template import jit_pipeline
    from irgen.compile import IrModule
    try:
        jit_pipeline(IrModule("t"), ["f"], b"\x00" * 32)
        raise AssertionError("pipeline did not fail closed")
    except NotImplementedError as e:
        assert "callable replacement" in str(e)
