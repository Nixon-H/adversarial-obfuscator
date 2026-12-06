"""LA-289 regression pins: build output must never persist environment
variable VALUES — presence-only structure is the honest evidence."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage31_poly_engine.py")


def test_profile_sanitised_before_persist():
    src = open(STAGE).read()
    assert '"<present>"' in src
    assert "_safe_profile" in src


def test_raw_profile_not_written():
    src = open(STAGE).read()
    # the verbatim write shape must be gone
    assert '"environment_profile": profile,' not in src


def test_derivation_unaffected():
    # the in-memory profile still feeds encrypt_for_environment BEFORE
    # sanitization — the sanitization only affects what persists.
    src = open(STAGE).read()
    i_encrypt = src.find("encrypt_for_environment")
    i_safe = src.find("_safe_profile")
    assert 0 < i_encrypt < i_safe
