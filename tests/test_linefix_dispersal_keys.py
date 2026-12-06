"""LA-388/389 regression pins: Shamir coefficients from a CSPRNG; partial
keys independent per share and load-bearing at reconstruction."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.dispersal.payload_dispersal import (  # noqa: E402
    PayloadDispersal, ShamirSharing)


# ---- LA-388 ----

def test_coefficients_use_csprng_source():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "dispersal",
                            "payload_dispersal.py")).read()
    assert "_secrets.randbelow" in src
    # the coefficient generation in split_secret must not use Mersenne
    # Twister randomness (the mmap layout jitter use is unrelated)
    split_body = src.split("def split_secret", 1)[1].split("def ", 1)[0]
    assert "random.randint" not in split_body
    assert "_rng" not in split_body


def test_split_is_nondeterministic():
    secret = b"\x10" * 32
    s1 = ShamirSharing.split_secret(secret, 4, 2)
    s2 = ShamirSharing.split_secret(secret, 4, 2)
    # fresh random coefficients every time — deterministic output would
    # mean the coefficients are not independently random
    assert [bytes(x[1]) for x in s1] != [bytes(x[1]) for x in s2]


def test_split_roundtrip_still_correct():
    secret = bytes(range(200))
    shares = ShamirSharing.split_secret(secret, 5, 3)
    assert ShamirSharing.recover_secret(shares[:3], 3) == secret


# ---- LA-389 ----

def test_partial_keys_independent_per_share():
    d = PayloadDispersal()
    shares = d.disperse(b"A" * 64, num_shares=4, threshold=2)
    keys = [s.partial_key for s in shares]
    assert len(set(keys)) == len(keys)


def test_roundtrip_with_carried_keys():
    d = PayloadDispersal()
    payload = b"payload-bytes" * 20
    shares = d.disperse(payload, num_shares=5, threshold=3)
    assert d.reconstruct(shares[:3]) == payload


def test_corrupt_key_never_yields_payload():
    d = PayloadDispersal()
    payload = b"payload-bytes" * 20
    shares = d.disperse(payload, num_shares=5, threshold=3)
    shares[0].partial_key = bytes(16)
    try:
        out = d.reconstruct(shares[:3])
    except ValueError:
        return  # loud failure is correct
    assert out != payload, "corrupted key silently yielded the payload"


def test_missing_key_fails_loudly():
    d = PayloadDispersal()
    shares = d.disperse(b"payload-bytes" * 20, num_shares=5, threshold=3)
    shares[1].partial_key = b""
    with pytest.raises(ValueError, match="partial key"):
        d.reconstruct(shares[:3])


def test_no_instance_master_key():
    d = PayloadDispersal()
    d.disperse(b"z" * 32, num_shares=3, threshold=2)
    assert not getattr(d, "_master_key", None)
