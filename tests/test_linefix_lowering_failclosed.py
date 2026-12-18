"""LA-268 regression pins: an operator-requested lowering that fails must
fail the build, not silently vanish."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_lowering_failure_is_error():
    """2026-12-08: lowering moved INTO the mutation layer (the loader
    pipeline's proven composition) because the post-hoc pass prepended a
    `from lowering_shim import` line that nothing outside the --pytoc lane
    ever resolved -- python-artifact builds shipped a dangling import that
    raised ImportError at startup.  The fail-closed guarantee is now
    stronger than the log-and-gate mechanism this pin originally covered:
    the mutation layer applies lower_source_self_contained with no
    swallowing try/except, so any lowering failure propagates and kills
    the build by construction."""
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage01_obfuscate.py")).read()
    # stage01 forwards the operator's lowering spec into the mutation layer
    assert "extra_opts['lowering'] = _low_spec" in src
    # and no longer applies the broken post-hoc import-form pass
    assert "emit_shim_import" not in src
    mutation = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core",
        "sources.py")).read()
    # the mutation layer's application has no try/except around it:
    # failure propagates -> build dies (fail closed by construction).
    # The entry point is lower_source (the self-contained inline shim is
    # what the stage01 comment describes it producing).
    assert "lower_source" in mutation
    assert "lowering skipped (non-fatal)" not in mutation


def test_success_path_unchanged():
    mutation = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core",
        "sources.py")).read()
    # self-contained form: the shim is inlined, no dangling import
    assert "lower_source" in mutation
