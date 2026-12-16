"""Challenge-response must work between two instances with a shared key.

The original per-instance random salt meant two peers could never derive
the same secret, so every cross-party verification failed.
"""
from scripts.runtime.challenge_response import ChallengeResponse


def test_shared_secret_roundtrip():
    key = b"pre-shared-key"
    challenger = ChallengeResponse(shared_secret=key)
    responder = ChallengeResponse(shared_secret=key)

    challenge = challenger.create_challenge("peer-A")
    assert challenge is not None
    response = responder.respond_to_challenge("peer-A", challenge)
    assert response is not None and response.success is True
    assert challenger.verify_response(challenge, response) is True


def test_without_shared_secret_cross_party_fails():
    challenger = ChallengeResponse()
    responder = ChallengeResponse()
    challenge = challenger.create_challenge("peer-A")
    response = responder.respond_to_challenge("peer-A", challenge)
    assert response is not None and response.success is False


def test_tampered_response_is_rejected():
    key = b"pre-shared-key"
    challenger = ChallengeResponse(shared_secret=key)
    responder = ChallengeResponse(shared_secret=key)
    challenge = challenger.create_challenge("peer-A")
    response = responder.respond_to_challenge("peer-A", challenge)
    # The tamper must actually tamper: overwriting the last byte with a
    # constant is a no-op whenever the original byte already equals it
    # (1/256 for a fixed zero -- the round-13 CI 3.11 failure measured
    # exactly that interleaving of probability), and a no-op "tampered"
    # response MUST verify, because nothing about it is invalid.  XOR
    # flips every bit pattern, so the mutation is deterministic.
    last = response.response_data[-1]
    response.response_data = response.response_data[:-1] + bytes([last ^ 0xFF])
    assert challenger.verify_response(challenge, response) is False
