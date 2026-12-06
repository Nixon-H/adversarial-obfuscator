"""LA-383/384 regression pins: deploy chain enforcement + owner validation."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.deploy_erc721_licence import (  # noqa: E402
    check_connected_chain, validate_owner_address, L2_PRESETS)

GOOD = "0x" + "ab" * 20


def test_owner_valid_accepted():
    assert validate_owner_address(GOOD) == GOOD


def test_owner_mixed_case_accepted():
    assert validate_owner_address("0xAbCdEf0123456789aBcDeF0123456789AbCdEf01")


def test_owner_nonhex_rejected():
    with pytest.raises(SystemExit):
        validate_owner_address("0x" + "zz" * 20)


def test_owner_zero_address_rejected():
    with pytest.raises(SystemExit) as exc:
        validate_owner_address("0x" + "00" * 20)
    assert "zero address" in str(exc.value)


def test_owner_short_rejected():
    with pytest.raises(SystemExit):
        validate_owner_address("0x" + "ab" * 19)


def test_owner_missing_prefix_rejected():
    with pytest.raises(SystemExit):
        validate_owner_address("ab" * 20)


def test_chain_match_passes():
    check_connected_chain(137, L2_PRESETS["polygon"], "polygon")


def test_chain_mismatch_aborts(monkeypatch):
    monkeypatch.delenv("NIXON_DEPLOY_ALLOW_CHAIN_MISMATCH", raising=False)
    with pytest.raises(SystemExit) as exc:
        check_connected_chain(1, L2_PRESETS["polygon"], "polygon")
    assert "wrong network" in str(exc.value)


def test_chain_mismatch_explicit_override(monkeypatch):
    monkeypatch.setenv("NIXON_DEPLOY_ALLOW_CHAIN_MISMATCH", "1")
    check_connected_chain(1, L2_PRESETS["polygon"], "polygon")


def test_contract_rejects_zero_mint():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "deploy_erc721_licence.py")).read()
    assert 'require(to != address(0), "cannot mint to zero address")' in src
