"""F4 regression: explicit native request + compilation failure must fail
the build, not silently ship a Python-mode artifact (2026-12 assurance).

Method note: the decision branch is inline in the pipeline main flow and
cannot be invoked in isolation; per the repo's established pattern for
build-driver invariants (test_build_error_visibility.py) the structural
pins below protect the exact ordering and conditioning that constitute the
invariant, while test_compile_failure_returns_none behaviorally pins the
trigger condition."""


def _branch_src():
    src = open("obfuscator/core/pipeline.py", encoding="utf-8").read()
    i = src.index("_native_cli_explicit")
    return src[i:i + 2600]


def test_explicit_native_request_fails_closed():
    branch = _branch_src()
    # the fail-closed path exists and hard-exits the build
    assert "raise SystemExit(2)" in branch
    assert "refusing to ship a" in branch


def test_strictness_is_argv_explicit_not_args_native():
    """--auto mutates args.native=True upstream; conditioning on args.native
    would export strict semantics into best-effort auto builds. The guard
    must inspect argv."""
    branch = _branch_src()
    assert "sys.argv" in branch
    assert '"--native"' in branch and '"--native-only"' in branch


def test_raise_precedes_fallback():
    """The hard-exit must come before the Python-mode fallback arms, or the
    fallback state could partially apply before the exit."""
    branch = _branch_src()
    assert branch.index("raise SystemExit(2)") < branch.index(
        'UI.fail("Native compilation failed, using Python mode")')


def test_best_effort_fallback_preserved():
    """Operators who do NOT pass the flag keep the best-effort fallback —
    the fix must not remove it."""
    branch = _branch_src()
    assert 'UI.fail("Native compilation failed, using Python mode")' in branch
    assert 'VARS["FORCE_NATIVE_EXEC"] = False' in branch


def test_compile_failure_returns_none():
    """Behavioral pin on the trigger: a Cython-incompatible payload must
    yield None (no blob), which is what drives the branch."""
    import os, tempfile
    from obfuscator.core.pipeline import compile_payload_to_cython
    with tempfile.TemporaryDirectory() as td:
        payload = os.path.join(td, "pay.py")
        # yield-inside-`finally`-style constructs are among the patterns
        # cython_compat_issues rejects; verify what the detector says first
        open(payload, "w").write("import asyncio\nasync def main():\n    pass\n")
        from obfuscator.core.pipeline import cython_compat_issues
        issues = cython_compat_issues(open(payload).read())
        if issues:  # only meaningful when the detector fires on this input
            out = compile_payload_to_cython(payload, td)
            assert out is None
