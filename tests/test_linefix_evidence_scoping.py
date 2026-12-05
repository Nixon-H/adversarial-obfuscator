"""LA-560/LA-563/LA-564: evidence ledger fabrication family.

LA-563: from_build_artifacts(build_dir) never read build_dir -- a
repository-static ledger regardless of what was built.  LA-560:
collect_all enumerated all stages/tests for every build.  LA-564:
claim-text keying overwrote distinct feature claims and merged evidence.
Now: build-scoped registration, collision-disambiguated keys.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_empty_build_yields_empty_ledger(tmp_path):
    from scripts.evidence.ledger import EvidenceLedger
    ledger = EvidenceLedger().from_build_artifacts(str(tmp_path))
    assert len(ledger.claims) == 0, \
        "an empty build must not inherit repository-static claims"


def test_build_artifacts_drive_claims(tmp_path):
    from scripts.evidence.ledger import EvidenceLedger
    json.dump({"x": 1}, open(tmp_path / "fhe_vm_manifest.json", "w"))
    ledger = EvidenceLedger().from_build_artifacts(str(tmp_path))
    assert len(ledger.claims) == 1
    assert any("Encrypted execution" in k for k in ledger.claims)


def test_nonexistent_build_dir_safe():
    from scripts.evidence.ledger import EvidenceLedger
    ledger = EvidenceLedger().from_build_artifacts("/nonexistent-xyz")
    assert len(ledger.claims) == 0


def test_claim_collision_no_overwrite():
    from scripts.evidence.ledger import EvidenceLedger
    ledger = EvidenceLedger()
    ledger.register_claim("Encrypted execution", "encrypt", "security", "theoretical")
    ledger.register_claim("Encrypted execution", "FHE-VM", "security", "theoretical")
    assert len(ledger.claims) == 2, \
        "distinct feature claims must not overwrite each other"
    features = {c.feature for c in ledger.claims.values()}
    assert features == {"encrypt", "FHE-VM"}


def test_collision_evidence_streams_separate(tmp_path):
    from scripts.evidence.ledger import EvidenceLedger
    ledger = EvidenceLedger()
    k1 = ledger.register_claim("Encrypted execution", "encrypt", "security", "theoretical")
    ledger.register_claim("Encrypted execution", "FHE-VM", "security", "theoretical")
    tf = tmp_path / "ev.bin"
    tf.write_bytes(b"x")
    key_fhe = ledger.resolve_key("Encrypted execution", "FHE-VM")
    ledger.add_evidence(key_fhe, "test", str(tf))
    assert ledger.evidence[key_fhe], "evidence must route to the FHE-VM claim"
    assert not ledger.evidence.get("Encrypted execution"), \
        "the encrypt claim's stream must stay separate"
