"""LA-359 regression pins: the claim audit must scan the obfuscator
codebase — not the payload directory — with generated trees pruned."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts",
                     "stages", "stage_claim_verifier.py")
DET = os.path.join(os.path.dirname(__file__), "..", "scripts",
                   "claim_verifier", "detector.py")
VER = os.path.join(os.path.dirname(__file__), "..", "scripts",
                   "claim_verifier", "verifier.py")


def test_stage_scans_codebase():
    src = open(STAGE).read()
    assert "scan_root = _ROOT" in src
    assert 'getattr(args, "payload", _ROOT)' not in src


def test_detector_prunes():
    src = open(DET).read()
    assert "dirnames[:]" in src
    assert '"re-bench"' in src or "re-bench" in src
    assert "200 * 1024" in src


def test_evidence_walker_prunes():
    src = open(VER).read()
    assert "dirnames[:]" in src
    assert "200 * 1024" in src


def test_scan_finds_real_claims_behavioral():
    from scripts.claim_verifier.detector import ClaimDetector, CLAIM_PATTERNS
    root = os.path.join(os.path.dirname(__file__), "..")
    det = ClaimDetector(os.path.abspath(root))
    ms = det.scan_for_pattern(CLAIM_PATTERNS[0])
    # the codebase genuinely makes claims — a vacuous result is wrong
    assert len(ms) > 0
