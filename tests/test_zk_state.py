"""Tests for ZK State-Bound Execution package.

All tests verify functional correctness, negative cases (invalid proofs,
tampered proofs, replay attacks), and configuration defaults.
"""

from __future__ import annotations

import os
import sys
import time
import json

import pytest


sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.zk_state.sigma_protocol import (
    SigmaProver, SigmaVerifier, GroupParameters,
)
from scripts.zk_state.state_machine import StateMachine
from scripts.zk_state.prover import StateBoundProver
from scripts.zk_state.verifier import StateBoundVerifier
from scripts.zk_state.state_config import ZKStateConfig, load_config, check_prerequisites


# =========================================================================
# Sigma Protocol Tests
# =========================================================================


@pytest.fixture(scope="module")
def sigma_params():
    """Use the fixed RFC 2409 1024-bit safe-prime group.

    These tests exercise sigma-protocol algebra and replay/state logic, not
    random prime generation. Generating fresh safe primes made this module
    take minutes without adding meaningful coverage.
    """
    p = int(("FFFFFFFF FFFFFFFF C90FDAA2 2168C234 C4C6628B 80DC1CD1"
             "29024E08 8A67CC74 020BBEA6 3B139B22 514A0879 8E3404DD"
             "EF9519B3 CD3A431B 302B0A6D F25F1437 4FE1356D 6D51C245"
             "E485B576 625E7EC6 F44C42E9 A637ED6B 0BFF5CB6 F406B7ED"
             "EE386BFB 5A899FA5 AE9F2411 7C4B1FE6 49286651 ECE65381"
             "FFFFFFFF FFFFFFFF").replace(" ", ""), 16)
    return GroupParameters(p=p, q=(p - 1) // 2, g=4)


def test_sigma_protocol(sigma_params):
    """Positive test: prover creates a valid proof, verifier accepts."""
    params = sigma_params
    prover = SigmaProver(params)
    verifier = SigmaVerifier(params)

    secret, public_key = prover.generate_keypair()
    state_commitment = 0xABCD1234

    proof = prover.prove_state(state_commitment, secret)

    assert proof.commitment > 0
    assert proof.challenge >= 0
    assert proof.response >= 0
    assert proof.public_key == public_key

    valid = verifier.verify_state(proof, state_commitment)
    assert valid, "Sigma protocol proof should be valid"


def test_sigma_protocol_invalid(sigma_params):
    """Negative test: invalid proof is rejected."""
    params = sigma_params
    prover = SigmaProver(params)
    verifier = SigmaVerifier(params)

    secret, _ = prover.generate_keypair()
    state_commitment = 0xABCD1234
    proof = prover.prove_state(state_commitment, secret)

    # Verify against a different state commitment
    valid = verifier.verify_state(proof, 0xDEADBEEF)
    assert not valid, "Proof should be invalid for different state commitment"


def test_sigma_protocol_tampered(sigma_params):
    """Negative test: tampered proof is rejected."""
    params = sigma_params
    prover = SigmaProver(params)
    verifier = SigmaVerifier(params)

    secret, _ = prover.generate_keypair()
    state_commitment = 0xABCD1234
    proof = prover.prove_state(state_commitment, secret)

    from dataclasses import replace

    tampered = replace(proof, response=proof.response ^ 0xFF)
    valid = verifier.verify_state(tampered, state_commitment)
    assert not valid, "Tampered proof should be invalid"


# =========================================================================
# State Machine Tests
# =========================================================================


def test_state_machine_transition(sigma_params):
    """Positive test: valid state transition is accepted."""
    sm = StateMachine(initial_state=42, group=sigma_params)
    initial_commitment = sm.get_state_commitment()
    state_proof = sm.transition(100)

    assert sm.get_state_commitment() == state_proof.state_commitment
    assert state_proof.state_commitment != initial_commitment
    assert state_proof.nonce == 1

    valid = sm.verify_transition(state_proof)
    assert valid, "Valid transition should be accepted"


def test_state_machine_invalid_transition(sigma_params):
    """Negative test: invalid transition (wrong secret) is rejected."""
    params = sigma_params
    sm = StateMachine(initial_state=42, group=params)

    from scripts.zk_state.sigma_protocol import SigmaProver
    from scripts.zk_state.state_machine import StateProof
    import hashlib

    h = hashlib.sha256()
    h.update(str(100).encode())
    h.update(str(sm.get_public_key()).encode())
    wrong_commitment = int.from_bytes(h.digest(), "big")

    wrong_prover = SigmaProver(params)
    wrong_secret, _ = wrong_prover.generate_keypair()
    wrong_proof = wrong_prover.prove_state(wrong_commitment, wrong_secret)

    fake_proof = StateProof(
        state_commitment=wrong_commitment,
        transition_proof=wrong_proof,
        timestamp=time.time(),
        nonce=999,
    )

    valid = sm.verify_transition(fake_proof)
    assert not valid, "Invalid transition should be rejected"


def test_state_machine_replay(sigma_params):
    """Negative test: replay attack is detected."""
    sm = StateMachine(initial_state=42, group=sigma_params)
    state_proof = sm.transition(100)

    valid_first = sm.verify_transition(state_proof)
    assert valid_first, "First verification should pass"

    valid_replay = sm.verify_transition(state_proof)
    assert not valid_replay, "Replay should be rejected (same StateProof)"

    from dataclasses import replace
    proof_copy = replace(state_proof)
    valid_copy = sm.verify_transition(proof_copy)
    assert not valid_copy, "Direct replay of a copy should also be rejected"

    # LA-1583 regression pin: the nonce is cryptographically bound into
    # the Fiat-Shamir transcript.  Copying a valid proof with an
    # incremented nonce -- the measured bypass -- must FAIL verification
    # even on a fresh machine that has seen no nonce at all.
    import copy as _copy
    sm_fresh = StateMachine(initial_state=42, group=sigma_params,
                            secret=sm._secret)
    clone = _copy.deepcopy(state_proof)
    clone.nonce += 1
    assert not sm_fresh.verify_transition(clone), (
        "incremented-nonce clone verified: the nonce is outside the "
        "transcript and replay detection is bypassable")
    # positive control on the fresh machine: the unmodified proof verifies.
    sm_fresh2 = StateMachine(initial_state=42, group=sigma_params,
                             secret=sm._secret)
    assert sm_fresh2.verify_transition(_copy.deepcopy(state_proof))


def test_state_machine_wrong_state_commitment(sigma_params):
    """Negative test: proof with a different state commitment (same secret key) is rejected."""
    params = sigma_params
    prover = SigmaProver(params)
    secret, public_key = prover.generate_keypair()

    sm = StateMachine(initial_state=42, group=params, secret=secret)
    sm.transition(100)

    wrong_commitment = 0xBADBAD
    wrong_proof = prover.prove_state(wrong_commitment, secret)

    from scripts.zk_state.state_machine import StateProof
    import time

    fake_proof = StateProof(
        state_commitment=wrong_commitment,
        transition_proof=wrong_proof,
        timestamp=time.time(),
        nonce=999,
    )

    # Non-circular semantics: verification is not about matching the
    # machine's own current state.  A proof whose commitment differs from
    # the caller's expectation must reject when an expectation is given.
    assert not sm.verify_transition(
        fake_proof, expected_state_commitment=sm._state_commitment
    ), "Proof with unexpected state commitment should be rejected"


def test_cross_verifier_replay(sigma_params):
    """Negative test: proof from one SM is rejected by another SM with same key."""
    params = sigma_params
    prover = SigmaProver(params)
    secret, public_key = prover.generate_keypair()

    sm1 = StateMachine(initial_state=42, group=params, secret=secret)
    state_proof = sm1.transition(100)

    valid = sm1.verify_transition(state_proof)
    assert valid, "SM1 should accept its own proof"

    sm2 = StateMachine(initial_state=999, group=params, secret=secret)
    valid_cross = sm2.verify_transition(state_proof)
    assert valid_cross, (
        "A cryptographically valid proof must verify on any machine holding "
        "the key -- verification binding to the verifier's own current state "
        "was the circularity defect this repair removed")
    # Replay protection is the actual cross-machine defense: the same proof
    # presented twice must reject the second time.
    assert not sm2.verify_transition(state_proof), "replayed proof should be rejected"


# =========================================================================
# Phase ZK State Integration Tests
# =========================================================================


def test_phase_zk_state_runs(tmp_path, monkeypatch, sigma_params):
    """Integration test: stage_zk_state with --zk-state=True returns valid manifest."""
    from scripts.stages.stage_zk_state import stage_zk_state
    import scripts.zk_state.sigma_protocol as sigma_module
    monkeypatch.setattr(sigma_module, "generate_parameters",
                        lambda bits=1024: sigma_params)

    # LA-1584: the stage binds the state machine to real artifact bytes.
    # The pre-fix fixture provided no payload at all and accepted a
    # random self-certified transition as evidence; the stage now
    # refuses to run without something to bind.
    payload_file = tmp_path / "payload.py"
    payload_file.write_bytes(b"print('protected payload')\n")

    class FakeArgs:
        zk_state = True
        zk_state_config = ""
        build_dir = str(tmp_path)
        payload = str(payload_file)
        output = ""

    manifest = stage_zk_state(FakeArgs())
    assert manifest is not None, "Should return a manifest when enabled"
    assert manifest["zk_state"] is True
    assert manifest["state_machine"]["transition_valid"] is True
    assert manifest["latency_ms"]["total"] > 0
    # the commitment chain is anchored to the artifact bytes, provenance
    # recorded honestly.
    import hashlib as _hl
    want = _hl.sha256(b"print('protected payload')\n").hexdigest()
    assert manifest["binding"]["payload_sha256"] == want
    assert "payload" in manifest["binding"]["bound_inputs"]
    assert manifest["binding"]["verification"] == "independent-machine"


def test_phase_zk_state_refuses_bindingless_self_certification(tmp_path, monkeypatch, sigma_params):
    """LA-1584 regression pin: with no payload or artifact bytes to bind,
    the stage must REFUSE rather than self-certify a random state."""
    from scripts.stages.stage_zk_state import stage_zk_state
    import scripts.zk_state.sigma_protocol as sigma_module
    monkeypatch.setattr(sigma_module, "generate_parameters",
                        lambda bits=1024: sigma_params)

    class BareArgs:
        zk_state = True
        zk_state_config = ""
        build_dir = str(tmp_path)
        payload = ""
        output = ""

    assert stage_zk_state(BareArgs()) is None


def test_phase_zk_state_binding_is_deterministic(tmp_path, monkeypatch, sigma_params):
    """LA-1584: identical artifact bytes yield identical initial state --
    the state is evidence-bound, not random."""
    from scripts.stages.stage_zk_state import stage_zk_state
    import scripts.zk_state.sigma_protocol as sigma_module
    monkeypatch.setattr(sigma_module, "generate_parameters",
                        lambda bits=1024: sigma_params)
    payload_file = tmp_path / "payload.py"
    payload_file.write_bytes(b"x = 1\n")

    class FakeArgs:
        zk_state = True
        zk_state_config = ""
        build_dir = str(tmp_path)
        payload = str(payload_file)
        output = ""

    m1 = stage_zk_state(FakeArgs())
    m2 = stage_zk_state(FakeArgs())
    assert m1["state_machine"]["initial_state"] == m2["state_machine"]["initial_state"]
    # and DIFFERENT bytes bind a different state
    payload_file.write_bytes(b"x = 2\n")
    m3 = stage_zk_state(FakeArgs())
    assert m3["state_machine"]["initial_state"] != m1["state_machine"]["initial_state"]


def test_phase_zk_state_disabled():
    """Integration test: stage_zk_state with --zk-state=False returns None."""
    from scripts.stages.stage_zk_state import stage_zk_state

    class FakeArgs:
        zk_state = False

    manifest = stage_zk_state(FakeArgs())
    assert manifest is None, "Should return None when disabled"


# =========================================================================
# Prover/Verifier Roundtrip Tests
# =========================================================================


def test_prover_verifier_roundtrip(sigma_params):
    """Positive test: full prover → verifier roundtrip works."""
    prover = StateBoundProver(group=sigma_params)
    verifier = StateBoundVerifier(group=prover.group)

    state = 0xCAFE
    inputs = {"_function": "test_fn", "x": 42, "y": "hello"}

    execution_proof = prover.prove_execution(inputs, state)
    result = verifier.verify_execution(execution_proof, state)

    assert result.valid, "Execution proof should be valid"
    assert result.state_match, "State commitment should match"
    assert result.replay_safe, "Nonce should be fresh"
    assert result.latency_ms >= 0.0, "Latency should be non-negative"


def test_prover_invalid_state(sigma_params):
    """Negative test: invalid state is rejected by verifier."""
    prover = StateBoundProver(group=sigma_params)
    verifier = StateBoundVerifier(group=prover.group)

    state = 0xCAFE
    inputs = {"_function": "test_fn", "x": 42}
    execution_proof = prover.prove_execution(inputs, state)

    result = verifier.verify_execution(execution_proof, 0xBEEF)
    assert not result.valid, "Proof for different state should be invalid"
    assert not result.state_match, "State should not match"


def test_verifier_replay_detection(sigma_params):
    """Positive test: replay detection works."""
    prover = StateBoundProver(group=sigma_params)
    verifier = StateBoundVerifier(group=prover.group)

    state = 0xCAFE
    inputs = {"_function": "test_fn", "x": 1}

    proof1 = prover.prove_execution(inputs, state)
    result1 = verifier.verify_execution(proof1, state)
    assert result1.replay_safe, "First use should be replay-safe"

    proof2 = prover.prove_execution(inputs, state)
    result2 = verifier.verify_execution(proof2, state)
    assert result2.replay_safe, "Second use (different nonce) should be safe"

    replay_check = verifier.check_replay(proof1)
    assert not replay_check, "Already-seen nonce should be rejected"

    # LA-1583 regression pin (execution path): an incremented-nonce clone
    # of a valid execution proof must fail sigma verification on a fresh
    # verifier -- the nonce is inside the transcript now.
    import copy as _copy
    clone = _copy.deepcopy(proof1)
    clone.nonce += 1
    fresh = StateBoundVerifier(group=prover.group)
    clone_result = fresh.verify_execution(clone, state)
    assert not clone_result.valid, (
        "incremented-nonce execution clone verified: replay detection "
        "bypassable because the nonce was outside the transcript")


# =========================================================================
# Configuration Tests
# =========================================================================


def test_config_defaults():
    """Test that default config is disabled with safe defaults."""
    config = ZKStateConfig()
    assert config.enabled is False
    assert config.state_file == ""
    assert config.require_online is False
    assert config.proof_cache_size == 100


def test_config_loading():
    """Test loading config from args."""
    class FakeArgs:
        zk_state = True
        zk_state_config = ""

    config = load_config(FakeArgs())
    assert config.enabled is True
    assert config.state_file == ""
    assert config.require_online is False


def test_config_disabled():
    """Test config remains disabled when flag not set."""
    class FakeArgs:
        zk_state = False
        zk_state_config = ""

    config = load_config(FakeArgs())
    assert config.enabled is False


def test_config_from_file(tmp_path):
    """Test loading config from a JSON file."""
    state_file = str(tmp_path / "zk.state")
    config_path = str(tmp_path / "zk-config.json")
    with open(config_path, "w", encoding="utf-8") as f:
        json.dump({"state_file": state_file, "require_online": True,
                   "proof_cache_size": 50}, f)

    class FakeArgs:
        zk_state = True
        zk_state_config = config_path

    config = load_config(FakeArgs())
    assert config.enabled is True
    assert config.state_file == state_file
    assert config.require_online is True
    assert config.proof_cache_size == 50


def test_offline_mode(sigma_params):
    """Test that ZK state works in offline mode (no state file)."""
    class FakeArgs:
        zk_state = True
        zk_state_config = ""

    config = load_config(FakeArgs())
    assert config.enabled is True
    assert config.state_file == ""

    prover = StateBoundProver(group=sigma_params)
    verifier = StateBoundVerifier(group=prover.group)

    state = 42
    inputs = {"_function": "offline_test", "data": "test"}
    proof = prover.prove_execution(inputs, state)
    result = verifier.verify_execution(proof, state)
    assert result.valid, "Offline mode should work"


def test_check_prerequisites():
    """Test that prerequisites check passes."""
    assert check_prerequisites() is True


class TestSigmaProtocolInteractive:
    """Interactive three-move form of the sigma protocol."""

    def _proto(self):
        from scripts.zk_state.sigma_protocol import SigmaProtocol, GroupParameters
        # small safe-prime group p=23 q=11 (2^11 mod 23 == 1) for fast tests
        return SigmaProtocol(GroupParameters(p=23, q=11, g=2))

    def test_honest_roundtrip_accepts(self):
        from scripts.zk_state.sigma_protocol import _mod_pow
        proto = self._proto()
        x = 7
        y = _mod_pow(2, x, 23)
        t, c, s = proto.prove_interactive(x)
        assert proto.verify(t, c, s, y) is True

    def test_wrong_witness_rejects(self):
        from scripts.zk_state.sigma_protocol import _mod_pow
        proto = self._proto()
        y = _mod_pow(2, 7, 23)
        t, c, s = proto.prove_interactive(9)  # proof for a different witness
        assert proto.verify(t, c, s, y) is False

    def test_response_for_wrong_challenge_rejects(self):
        from scripts.zk_state.sigma_protocol import _mod_pow
        proto = self._proto()
        x = 7
        y = _mod_pow(2, x, 23)
        t, r = proto.commit()
        c_real = proto.challenge()
        c_fake = (c_real % 10) + 1
        if c_fake == c_real:
            c_fake += 1
        s = proto.respond(r, c_fake, x)
        assert proto.verify(t, c_real, s, y) is False

    def test_noninteractive_composition_roundtrips(self):
        proto = self._proto()
        proof = proto.prove(42)
        assert proto.verify_proof(proof, 42) is True
        # In the toy group (q=11) a wrong state only rejects when the
        # recomputed challenge differs mod q -- collisions are expected
        # ~1/11 of the time, so pick a state that actually differs.
        from scripts.zk_state.sigma_protocol import _hash_to_challenge
        differing = None
        for candidate in range(1, 200):
            if candidate == 42:
                continue
            recomputed = _hash_to_challenge(
                proof.commitment, candidate, proof.public_key, mod=proto.group.q)
            original = _hash_to_challenge(
                proof.commitment, 42, proof.public_key, mod=proto.group.q)
            if recomputed != original:
                differing = candidate
                break
        assert differing is not None, "no differing-challenge state found -- binding broken"
        assert proto.verify_proof(proof, differing) is False  # wrong state binding

    def test_out_of_subgroup_rejected(self):
        from scripts.zk_state.sigma_protocol import _mod_pow
        proto = self._proto()
        x = 7
        y = _mod_pow(2, x, 23)
        t, c, s = proto.prove_interactive(x)
        # order-2 element (p-1 = -1 has order 2, outside order-q subgroup)
        assert proto.verify(22, c, s, y) is False
        assert proto.verify(t, c, s, 22) is False


class TestParameterGenerationRegression:
    """Regression: default parameter construction must terminate.

    Before the RFC 3526 standardisation, generate_parameters performed a
    fresh safe-prime search at every construction; a 2048-bit safe prime
    requires both q and 2q+1 prime, making the search computationally
    infeasible in pure Python -- every default StateBoundProver() hung
    inside Miller-Rabin (observed: 70+ minutes wall time in a partition
    run).  The standardised groups are exactly as strong as fresh ones
    because discrete-log security depends on group order, not parameter
    secrecy.
    """

    def test_default_construction_terminates_promptly(self):
        import time
        from scripts.zk_state.prover import StateBoundProver
        start = time.time()
        StateBoundProver()
        elapsed = time.time() - start
        assert elapsed < 30, (
            "parameter construction took %.1fs -- infeasible-generation "
            "regression" % elapsed)

    def test_group_is_structurally_valid_safe_prime(self):
        from scripts.zk_state.sigma_protocol import generate_parameters
        g = generate_parameters(2048)
        assert g.p.bit_length() == 2048
        assert 2 * g.q + 1 == g.p, "p must equal 2q+1 (safe prime)"
        # g=4 is a quadratic residue in any safe-prime group; order-q
        # membership is the construction contract the prover relies on.
        assert pow(g.g, g.q, g.p) == 1
        assert pow(g.g, 2, g.p) != 1, "generator must not be low-order"

    def test_minimum_security_monotonicity(self):
        """bits is a minimum-security floor: stronger never weaker."""
        from scripts.zk_state.sigma_protocol import generate_parameters
        assert generate_parameters(2048).p.bit_length() >= 2048
        assert generate_parameters(1024).p.bit_length() >= 2048
        assert generate_parameters(3072).p.bit_length() >= 3072

    def test_roundtrip_proof_with_standard_group(self):
        """Full proof roundtrip on default-constructed parameters."""
        from scripts.zk_state.prover import StateBoundProver
        from scripts.zk_state.verifier import StateBoundVerifier
        prover = StateBoundProver()
        verifier = StateBoundVerifier(group=prover.group)
        proof = prover.prove_execution(
            {"_function": "fn:test", "x": 1}, 0xCAFE)
        result = verifier.verify_execution(proof, 0xCAFE)
        assert result.valid, "roundtrip proof on default group must verify"
        # Negative control: same proof against wrong state must fail.
        bad = verifier.verify_execution(proof, 0xBEEF)
        assert not bad.valid
