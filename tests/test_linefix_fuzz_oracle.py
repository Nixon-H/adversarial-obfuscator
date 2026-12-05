"""LA-582: pack fuzz oracle binds full pack content, not just structure.

The accepted-pack whitelist excluded ciphertext and state digests --
a bit-flipped ciphertext decrypting to correct-length plaintext was
indistinguishable from a genuine pack, so corrupted-plaintext
acceptance went undetected.  The whitelist now binds canonical
full-content digests.
"""
import copy
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_full_content_digest_binding():
    import scripts.fuzz.nx_fuzz as fz
    pack = {"v": 2, "count": 1, "total": 3, "sections": [{"i": 0, "ct": "AAAA"}]}
    fz._KNOWN_GOOD_DIGESTS.add(fz._pack_digest(pack))
    mutated = copy.deepcopy(pack)
    mutated["sections"][0]["ct"] = "AAAB"
    assert fz._pack_digest(mutated) not in fz._KNOWN_GOOD_DIGESTS
    assert fz._pack_digest(pack) in fz._KNOWN_GOOD_DIGESTS


def test_digest_wired_into_acceptance_check():
    src = open(ROOT + "/scripts/fuzz/nx_fuzz.py", encoding="utf-8").read()
    assert "_pack_digest(pack) not in _KNOWN_GOOD_DIGESTS" in src, \
        "the acceptance check must consult full-content digests"


def test_seed_population_records_digests():
    src = open(ROOT + "/scripts/fuzz/nx_fuzz.py", encoding="utf-8").read()
    assert "_KNOWN_GOOD_DIGESTS.add(_pack_digest(pack))" in src


def test_structure_check_retained():
    """Positive control: the skeleton check remains as defense-in-depth."""
    src = open(ROOT + "/scripts/fuzz/nx_fuzz.py", encoding="utf-8").read()
    assert "skel not in _KNOWN_GOOD_SKELETONS" in src
