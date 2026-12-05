"""LA-075 regression pin: TEE init failure must fail closed, never fall
back to unprotected execution."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_tee_init_failure_exits():
    src = open(os.path.join(REPO, "runtime", "src", "lib.rs")).read()
    idx = src.index("if config.enable_tee")
    block = src[idx:idx + 1500]
    assert "scrub_and_exit" in block
    # the live fallback behavior is gone (the explanatory comment may
    # mention the historical string)
    assert 'eprintln!("TEE init failed (fallback)' not in block


def test_no_silent_continuation():
    src = open(os.path.join(REPO, "runtime", "src", "lib.rs")).read()
    # the old eprintln is gone everywhere, not just the main path
    assert 'eprintln!("TEE init failed (fallback)' not in src
