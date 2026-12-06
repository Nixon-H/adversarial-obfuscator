"""LA-710: authenticated environment binding in the poly engine.

The pre-fix produced unauthenticated garbage plaintext in the wrong
environment -- consumers could execute arbitrary bytes rather than
receive a clear failure.  An authentication magic is now prepended
before encryption and verified after decryption; mismatch raises.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_correct_environment_round_trips():
    from scripts.poly.poly_engine import PolyEngine
    eng = PolyEngine(seed=42)
    result = eng.encrypt_for_environment(b"secret payload data")
    ns = {}
    exec(result["decrypt_code"], ns)
    assert ns["__poly_decrypt"]() == b"secret payload data", \
        "positive control: genuine decryption must remain intact"


def test_tampered_ciphertext_fails_closed():
    import re
    from scripts.poly.poly_engine import PolyEngine
    eng = PolyEngine(seed=42)
    result = eng.encrypt_for_environment(b"secret payload data")
    code = result["decrypt_code"]
    ct = re.search(r"__ct = '([^']+)'", code).group(1)
    flip = ct[:5] + ("A" if ct[5] != "A" else "B") + ct[6:]
    bad = code.replace(f"__ct = '{ct}'", f"__ct = '{flip}'")
    ns = {}
    # the generated artifact decrypts at exec time (__result contract),
    # so the authentication failure surfaces during exec itself --
    # stronger fail-closed: consumers can never even reach the garbage.
    try:
        exec(bad, ns)
        raise AssertionError("tampered ciphertext must never yield output -- that was LA-710")
    except ValueError as e:
        assert "authentication failed" in str(e)


def test_magic_prepended_before_encryption():
    src = open(ROOT + "/scripts/poly/poly_engine.py", encoding="utf-8").read()
    assert 'plaintext = b"POLYENVOK" + plaintext' in src


def test_decrypt_verifies_before_returning():
    src = open(ROOT + "/scripts/poly/poly_engine.py", encoding="utf-8").read()
    assert "__pt.startswith(b'POLYENVOK')" in src
    assert "raise ValueError" in src
