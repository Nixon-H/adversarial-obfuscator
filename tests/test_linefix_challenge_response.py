"""LA-840/841 regression pins: replay protection, per-peer lockout."""
import sys

sys.path.insert(0, ".")
from scripts.runtime.challenge_response import ChallengeResponse


def _cr():
    return ChallengeResponse(timeout=30.0, shared_secret=b"test-secret-key")


def test_la840_replay_rejected():
    cr = _cr()
    ch = cr.create_challenge("peer-a")
    resp = cr.respond_to_challenge("peer-a", ch)
    assert cr.verify_response(ch, resp) is True
    assert cr.verify_response(ch, resp) is False


def test_la840_challenge_consumed():
    cr = _cr()
    ch = cr.create_challenge("peer-a")
    resp = cr.respond_to_challenge("peer-a", ch)
    cr.verify_response(ch, resp)
    # a fresh response object against the consumed challenge still fails
    resp2 = cr.respond_to_challenge("peer-a", ch)
    if resp2 is not None:
        assert cr.verify_response(ch, resp2) is False


def test_la841_per_peer_lockout():
    cr = _cr()
    for _ in range(3):
        cr._record_failure("evil")
    assert "evil" in cr._locked_peers
    assert not cr._self_destructed
    assert cr.create_challenge("honest-peer") is not None


def test_la841_monotonic_deadline():
    import time
    cr = _cr()
    ch = cr.create_challenge("peer-a")
    now = time.monotonic()
    assert ch.deadline > now
    assert ch.deadline < now + 100
