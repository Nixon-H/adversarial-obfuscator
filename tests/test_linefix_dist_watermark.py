"""LA-426: build-written watermark shares were undecryptable after the build.

The build constructed DistributedWatermark with an ephemeral random
secret, so no later process could verify or reconstruct the shares.
The secret is now owner-derivable (env secret, or HKDF from the owner
signing key), shares are round-trip validated in-build, and provenance
is recorded.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

OWNER_KEY = "ab" * 32


def _secret():
    from scripts.binding.crypto_binding import hkdf_expand
    return hkdf_expand(bytes.fromhex(OWNER_KEY), b"dist-watermark-v1", 32)


def test_owner_rederived_secret_reconstructs():
    from scripts.distributed.dist_watermark import DistributedWatermark, WatermarkShare
    dw1 = DistributedWatermark(watermark_secret=_secret(), mode="simulation")
    shares = dw1.shard_watermark(b"NixonCorp-Distributed", 5)
    dw2 = DistributedWatermark(watermark_secret=_secret(), mode="simulation")
    loaded = [WatermarkShare.deserialize(s.serialize()) for s in shares]
    assert dw2.extract_from_shares(loaded) == b"NixonCorp-Distributed"


def test_wrong_secret_fails_verification():
    from scripts.distributed.dist_watermark import DistributedWatermark
    dw1 = DistributedWatermark(watermark_secret=_secret(), mode="simulation")
    shares = dw1.shard_watermark(b"wm", 3)
    attacker = DistributedWatermark(watermark_secret=os.urandom(32), mode="simulation")
    assert not any(attacker.verify_share(s) for s in shares), \
        "wrong secret must not verify any share"


def test_build_wires_owner_provenance():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    assert "NIXON_WATERMARK_SECRET_HEX" in src
    assert "hkdf:NIXON_ED25519_PRIVATE_KEY_HEX" in src
    assert "DistributedWatermark(watermark_secret=_wm_secret" in src, \
        "the ephemeral-secret construction must never come back"
    assert "provenance.json" in src


def test_build_validates_roundtrip():
    src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    assert "extract_from_shares(shares)" in src
    assert "raise RuntimeError" in src.split("extract_from_shares(shares)")[1][:400], \
        "validation must fail closed"
