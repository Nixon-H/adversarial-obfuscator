"""LA-420/421/422 regression pins: attestation timestamp authentication,
secret-erasing self-destruct, responder-liveness verification."""
import sys
import time

sys.path.insert(0, ".")
from scripts.distributed.dist_attestation import DistributedAttestation


def test_positive_control_verifies():
    da = DistributedAttestation(num_nodes=3, challenge_timeout=5.0)
    ch = da.create_challenge(0, 1)
    resp = da.respond_to_challenge(1, ch)
    assert da.verify_response(0, resp) is True


def test_la420_forged_timestamp_rejected():
    # audit reproduction: timestamp was outside the MAC, so a fabricated
    # fresh timestamp kept a replayed/forged response valid
    da = DistributedAttestation(num_nodes=3, challenge_timeout=5.0)
    ch = da.create_challenge(0, 1)
    resp = da.respond_to_challenge(1, ch)
    resp.timestamp = time.time() + 3600
    assert da.verify_response(0, resp) is False


def test_la421_self_destruct_erases_secrets():
    da = DistributedAttestation(num_nodes=3)
    da._self_destruct("test")
    for node in da._nodes.values():
        assert node.secret == b"\x00" * 32, "secret material must be overwritten"


def test_la422_failed_responder_response_rejected():
    # audit reproduction: capture valid response, fail the responder,
    # the response must stop verifying
    da = DistributedAttestation(num_nodes=3, challenge_timeout=5.0)
    ch = da.create_challenge(0, 1)
    resp = da.respond_to_challenge(1, ch)
    da.simulate_node_failure(1)
    assert da.verify_response(0, resp) is False


def test_timestamp_bound_in_signature():
    src = open("scripts/distributed/dist_attestation.py").read()
    assert 'struct.pack(">d", ts)' in src
    assert 'struct.pack(">d", response.timestamp)' in src
