"""LA-423/424 regression pins: distributed key exchange instead of
centralized secrets; HMAC authentication with strict parsing."""
import hashlib
import hmac
import os
import struct
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.distributed.dist_attestation import (  # noqa: E402
    DistributedAttestation, AttestationChallenge,
    _derive_pair_secret_distributed, _sign_response, _x25519_public)


# ---- LA-423 ----

def test_pair_secret_symmetric_key_exchange():
    da = DistributedAttestation(num_nodes=3)
    s0, s1 = da._nodes[0].secret, da._nodes[1].secret
    p01 = _derive_pair_secret_distributed(s0, 0, _x25519_public(s1), 1)
    p10 = _derive_pair_secret_distributed(s1, 1, _x25519_public(s0), 0)
    assert p01 == p10


def test_pair_secret_not_derivable_without_private_key():
    da = DistributedAttestation(num_nodes=3)
    s0, s1 = da._nodes[0].secret, da._nodes[1].secret
    real = _derive_pair_secret_distributed(s0, 0, _x25519_public(s1), 1)
    # an attacker holding only public keys cannot derive the pair secret
    import os as _os
    attacker_guess = hashlib.sha256(
        _x25519_public(s0) + _x25519_public(s1)).digest()
    assert attacker_guess != real
    # and a random secret derives a different value
    fake = _derive_pair_secret_distributed(
        _os.urandom(32), 0, _x25519_public(s1), 1)
    assert fake != real


def test_no_concatenated_secret_derivation_remains():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed",
                            "dist_attestation.py")).read()
    assert "combined[:32] = secret_a.secret" not in src


def test_worker_message_carries_no_pair_secret():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "distributed",
                            "dist_attestation.py")).read()
    assert "in_queues[j].put((challenge, j, pair_secret))" not in src


def test_multiprocess_attestation_real_possession():
    da = DistributedAttestation(num_nodes=2, mode="multiprocess",
                                challenge_timeout=5.0)
    res = da.run_pairwise_attestation()
    assert all(res.values())


# ---- LA-424 ----

def test_challenge_sig_is_hmac():
    da = DistributedAttestation(num_nodes=2)
    ch = da.create_challenge(0, 1)
    assert ch is not None
    pair = da._derive_pair_secret(0, 1)
    body = ch.challenge_data[:-32]
    sig = ch.challenge_data[-32:]
    assert hmac.compare_digest(
        sig, hmac.new(pair, body, hashlib.sha256).digest())
    # and NOT the raw prefix construction
    assert not hmac.compare_digest(
        sig, hashlib.sha256(pair + body).digest())


def test_response_sig_is_hmac():
    ts = time.time()
    sig = _sign_response(b"k" * 32, b"data", ts)
    expected = hmac.new(b"k" * 32, b"data" + struct.pack(">d", ts) + b"OK",
                        hashlib.sha256).digest()
    assert hmac.compare_digest(sig, expected)


def test_short_challenge_rejected_not_misparsed():
    da = DistributedAttestation(num_nodes=2)
    ch = da.create_challenge(0, 1)
    bad = AttestationChallenge(0, ch.challenge_data[:20],
                               ch.timestamp, ch.deadline + 100)
    resp = da.respond_to_challenge(1, bad)
    assert resp is not None and resp.success is False


def test_attestation_roundtrip_still_passes():
    da = DistributedAttestation(num_nodes=3)
    res = da.run_pairwise_attestation()
    assert all(res.values())
