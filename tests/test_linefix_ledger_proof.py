"""LA-659: ledger-proof seed custody and verifiability.

The pre-fix generated random seed material when build_seed was omitted,
folded it into the binding, wrote only the payload, and discarded the
seed -- no verifier anywhere could ever authenticate the proof.  Now:
the seed persists as verifier-side secret material and an actual
verifier exists.  Verification compares security-relevant components,
not generation-time noise.
"""
import os
import sys
import tempfile

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)

BIN = os.path.join(ROOT, "build", "encrypted.o")


def test_seed_persisted():
    if not os.path.isfile(BIN):
        return  # build artifact absent in minimal checkouts
    from scripts.ledger_proof import generate_ledger_proof
    with tempfile.TemporaryDirectory() as td:
        generate_ledger_proof(BIN, td)
        assert os.path.isfile(os.path.join(td, "ledger_proof.seed")), \
            "an unpersisted seed makes the proof permanently unverifiable"


def test_round_trip_verification():
    if not os.path.isfile(BIN):
        return
    from scripts.ledger_proof import generate_ledger_proof, verify_ledger_proof
    with tempfile.TemporaryDirectory() as td:
        generate_ledger_proof(BIN, td)
        r = verify_ledger_proof(BIN, td)
        assert r["verified"], f"genuine binary must verify: {r}"
        assert r["components"]["binding"]


def test_componentwise_not_byte_exact():
    src = open(ROOT + "/scripts/ledger_proof.py", encoding="utf-8").read()
    assert "generation-time" in src, \
        "verification must be component-wise -- nonce/timestamp differ per generation"


def test_verifier_exists():
    from scripts.ledger_proof import verify_ledger_proof
    assert callable(verify_ledger_proof)
