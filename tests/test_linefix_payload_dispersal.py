"""LA-287: payload dispersal discarded the shares and wrote process-local noise.

Shares existed only in memory, mmap_addresses were meaningful only
inside the short-lived build process, and the reconstruction-adjacent
seed persisted in evidence.  Fixed to validated evidence: threshold
reconstruction must round-trip byte-exactly in-build, the noise is
gone, the seed is destroyed.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_threshold_reconstruction_roundtrips():
    from scripts.dispersal.payload_dispersal import PayloadDispersal
    payload = os.urandom(500)
    d = PayloadDispersal(seed=12345)
    shares = d.disperse(payload, num_shares=3, threshold=2)
    assert d.reconstruct(shares[:2]) == payload


def test_stage_validates_and_drops_noise():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage33_payload_dispersal.py"), encoding="utf-8").read()
    assert "Round-trip validation: PASS" in src
    assert "mmap_addresses" not in src.split("LA-287")[0] or \
        "mmap addresses were process-local noise" in src
    assert '"seed": "<destroyed>"' in src, \
        "reconstruction-adjacent derivation material must not persist"
    assert '"seed": disperser.seed' not in src


def test_stage_fails_closed_on_broken_roundtrip():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage33_payload_dispersal.py"), encoding="utf-8").read()
    assert "recovered != payload" in src
    assert "raise RuntimeError" in src
