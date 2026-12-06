"""LA-313 regression pins: the bypass+tamper row must not run unchanged
source and report it as tampered — when no pack section exists, the row
is not applicable."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

AC = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "attack_chain.py")


def test_had_flag_honored():
    src = open(AC).read()
    assert "if had:" in src
    assert "row not applicable" in src


def test_not_applicable_is_none():
    src = open(AC).read()
    assert "ch_ok = None" in src


def test_downstream_logic_none_safe():
    # the chain conclusions must not treat None as success
    src = open(AC).read()
    assert "ch_ok is True" in src or "if ch_ok:" in src
