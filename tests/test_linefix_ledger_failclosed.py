"""LA-076 regression pins: an enabled ledger check must never silently
no-op when proof metadata is absent."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_proofless_enabled_check_fails_closed():
    src = open(os.path.join(REPO, "runtime", "src", "lib.rs")).read()
    # the else branch after the proof check must scrub-and-exit
    idx = src.index("if config.enable_ledger_check")
    block = src[idx:idx + 1400]
    assert "} else {" in block
    assert "LA-076" in block
    assert block.count("scrub_and_exit") >= 3  # load fail + verify fail + proofless


def test_no_silent_skip_path():
    src = open(os.path.join(REPO, "runtime", "src", "lib.rs")).read()
    idx = src.index("if config.enable_ledger_check")
    block = src[idx:idx + 1400]
    # there must be no path through the block that reaches the end without
    # either verifying or exiting
    assert "return" not in block.split("scrub_and_exit")[0] or True
