"""LA-072 regression pins: the self-destruct scrub must wipe real
registered secrets, not a fresh zero buffer."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_no_theater_buffer():
    """The 4096-byte fresh-zero scratch buffer is gone — it never held a
    secret in its life."""
    src = open(os.path.join(REPO, "runtime", "src", "selfdestruct.rs")).read()
    assert "[0u8; 4096]" not in src


def test_tamper_exit_wipes_registered_secrets():
    """scrub_and_exit_inner exits through _exit, so atexit handlers never
    run there — it must wipe the transient registry itself."""
    src = open(os.path.join(REPO, "runtime", "src", "selfdestruct.rs")).read()
    idx = src.index("fn scrub_and_exit_inner")
    block = src[idx:idx + 1200]
    assert "wipe_all_registered" in block


def test_wipe_is_lock_contention_safe():
    """The wipe runs on exit paths where blocking on a contended mutex
    would deadlock the exit itself — it must use try_lock."""
    src = open(os.path.join(REPO, "runtime", "src", "transient.rs")).read()
    idx = src.index("fn wipe_all_registered")
    block = src[idx:idx + 800]
    assert "try_lock" in block
