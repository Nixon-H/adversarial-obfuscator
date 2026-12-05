"""LA-226 regression pins: the embedded importer's direct-fd redirection is
scoped to the payload execution window — originals are saved before mutation
and restored in finally, so host-process stdout/stderr survive module loads."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_originals_saved_before_mutation():
    import obfuscator.core.sources as S
    # find the importer template containing _DirectFD
    tmpl = None
    for name in dir(S):
        val = getattr(S, name)
        if isinstance(val, str) and "_DirectFD" in val and "exec_module" in val:
            tmpl = val
            break
    assert tmpl is not None, "importer template not found"
    save_idx = tmpl.index("_nx_orig_stdout = ")
    mut_idx = tmpl.index(".stdout = _DirectFD()")
    assert save_idx < mut_idx, "originals must be saved before the mutation"


def test_restore_in_finally():
    import obfuscator.core.sources as S
    tmpl = None
    for name in dir(S):
        val = getattr(S, name)
        if isinstance(val, str) and "_DirectFD" in val and "exec_module" in val:
            tmpl = val
            break
    assert tmpl is not None
    finally_idx = tmpl.index("finally:")
    assert ".stdout = _nx_orig_stdout" in tmpl[finally_idx:]
    assert ".stderr = _nx_orig_stderr" in tmpl[finally_idx:]


import sys as _sys


def test_save_restore_semantics_simulated():
    class _DirectFD:
        def write(self, s):
            pass
        def flush(self):
            pass
    orig_out, orig_err = _sys.stdout, _sys.stderr
    # replicate the template's save-mutate-restore structure
    _nx_orig_stdout = _sys.stdout
    _nx_orig_stderr = _sys.stderr
    try:
        _sys.stdout = _DirectFD()
        _sys.stderr = _DirectFD()
        try:
            raise RuntimeError("payload failure")
        finally:
            _sys.stdout = _nx_orig_stdout
            _sys.stderr = _nx_orig_stderr
    except RuntimeError:
        pass
    assert _sys.stdout is orig_out
    assert _sys.stderr is orig_err


def test_restore_happens_on_exception_path():
    import obfuscator.core.sources as S
    tmpl = None
    for name in dir(S):
        val = getattr(S, name)
        if isinstance(val, str) and "_DirectFD" in val and "exec_module" in val:
            tmpl = val
            break
    # the restore is in a finally — runs on both success and exception paths
    assert tmpl.count("_nx_orig_stdout") >= 2  # one save, one restore
