"""LA-1048: state-bound verifier pins a trusted prover key.

The verifier never compared execution_proof.public_key with a trusted
key -- anyone minting a keypair could forge accepted proofs.  The
verifier now accepts a trusted_public_key; proofs under other keys
fail regardless of sigma algebra, and unpinned verification honestly
reports that key authentication was not performed.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _actors():
    from scripts.zk_state.sigma_protocol import generate_parameters
    from scripts.zk_state.prover import StateBoundProver
    from scripts.zk_state.verifier import StateBoundVerifier
    g = generate_parameters(256)  # small params for test speed
    return g, StateBoundProver, StateBoundVerifier


def test_trusted_key_proof_accepted():
    g, SP, SV = _actors()
    prover = SP(group=g)
    proof = prover.prove_execution({"x": 1}, state=42)
    v = SV(group=g, trusted_public_key=proof.public_key)
    assert v.verify_execution(proof, 42).valid


def test_attacker_key_proof_rejected():
    g, SP, SV = _actors()
    prover = SP(group=g)
    proof = prover.prove_execution({"x": 1}, state=42)
    v = SV(group=g, trusted_public_key=proof.public_key)
    attacker = SP(group=g)
    forged = attacker.prove_execution({"x": 1}, state=42)
    r = v.verify_execution(forged, 42)
    assert not r.valid, "attacker-generated keys passed verification (LA-1048)"
    assert "non-trusted" in r.authentication


def test_positive_control_pinning_exists():
    src = open(ROOT + "/scripts/zk_state/verifier.py", encoding="utf-8").read()
    assert "trusted_public_key" in src and "key_authentic" in src, \
        "verifier must pin a trusted prover key"

def test_input_binding_verified():
    g, SP, SV = _actors()
    prover = SP(group=g)
    proof = prover.prove_execution({"x": 1, "_function": "default"}, state=42)
    v = SV(group=g, trusted_public_key=proof.public_key)
    assert v.verify_execution(proof, 42, inputs={"x": 1, "_function": "default"}).valid


def test_wrong_inputs_rejected():
    g, SP, SV = _actors()
    prover = SP(group=g)
    proof = prover.prove_execution({"x": 1, "_function": "default"}, state=42)
    v = SV(group=g, trusted_public_key=proof.public_key)
    r = v.verify_execution(proof, 42, inputs={"x": 999, "_function": "default"})
    assert not r.valid, "unverified input binding was LA-1049"


def test_positive_control_honest_semantics():
    from scripts.zk_state.verifier import StateBoundVerifier
    doc = StateBoundVerifier.verify_execution.__doc__ or ""
    assert "does NOT" in doc and "correct execution" in doc, \
        "LA-1050: proof semantic boundary must be explicit"


def test_la1051_verifier_only_constructor():
    src = open(ROOT + "/scripts/zk_state/state_machine.py", encoding="utf-8").read()
    assert "def verifier_only" in src
    assert "honest incapability" in src


def test_la1052_replay_scope_machine_readable():
    from scripts.zk_state.state_machine import StateMachine
    assert StateMachine.REPLAY_PROTECTION_SCOPE["survives_restart"] is False
    assert StateMachine.REPLAY_PROTECTION_SCOPE["timestamp_freshness_enforced"] is True


def test_la1053_2048_defaults():
    for f in ("state_machine.py", "prover.py", "verifier.py"):
        src = open(ROOT + "/scripts/zk_state/" + f, encoding="utf-8").read()
        code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
        assert "generate_parameters(1024)" not in code, f


def test_la1054_expected_key_binding():
    src = open(ROOT + "/scripts/zk_state/sigma_protocol.py", encoding="utf-8").read()
    assert "expected_public_key" in src
    assert "proof.public_key != expected_public_key" in src
