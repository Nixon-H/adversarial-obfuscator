"""LA-137 regression pins: the honeypayload design contradiction is resolved
honestly — documentation must match the deliberate indistinguishability posture."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_contradiction_resolution_documented():
    import obfuscator.honeypayload as hp
    assert "LA-137" in hp.__doc__
    assert "negative deception" in hp.__doc__


def test_no_false_executability_promise():
    import obfuscator.honeypayload as hp
    assert "self-defeating" in hp.__doc__.lower()


def test_decoy_still_builds_and_seals():
    from obfuscator.honeypayload import build_honey_pack, decoy_is_plausible
    hp = build_honey_pack(b"s" * 32, "build1", operator_secret="o" * 16)
    assert hp["pack_b85"]
    assert decoy_is_plausible(hp["source"])
