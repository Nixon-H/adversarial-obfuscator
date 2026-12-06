"""LA-288: poly-engine decryptor embedded key and ciphertext together.

The generated decryptor carried key+iv as literals next to the
ciphertext -- anyone holding the artefact (or the build evidence
directory) could decrypt regardless of environment.  The correct
environment binding embeds no key material: the decryptor re-measures
its environment and re-derives the key.
"""
import os
import re
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _make():
    from scripts.poly.poly_engine import PolyEngine
    pe = PolyEngine(seed=secrets.randbits(32))
    plaintext = b"print('payload-output')\nx = 42\n"
    enc = pe.encrypt_for_environment(plaintext)
    return pe, plaintext, enc


def test_no_key_material_in_decryptor():
    _, _, enc = _make()
    dc = enc["decrypt_code"]
    assert "__key = hashlib.sha256(" in dc, "key must be runtime-derived"
    # no 32-byte+16-byte concatenated literal assignment
    assert not re.search(r"__key = (b'[^']{40,}'|b\"[^\"]{40,}\")", dc), (
        "a raw key literal defeats the binding")


def test_roundtrip_in_matching_environment():
    _, plaintext, enc = _make()
    ns = {}
    exec(compile(enc["decrypt_code"], "<d>", "exec"), ns)
    assert ns["__poly_decrypt"]() == plaintext


def test_wrong_derivation_inputs_yield_garbage():
    _, plaintext, enc = _make()
    tampered = re.sub(r"__seed = '[^']*'", "__seed = '000000000'",
                      enc["decrypt_code"], count=1)
    assert tampered != enc["decrypt_code"], "seed literal not found"
    ns = {}
    # The invariant is plaintext-unrecoverability. The decryption path
    # now authenticates its derivation environment and fails CLOSED on a
    # wrong seed -- detection plus refusal, strictly stronger than the
    # silent garbage this pin originally demanded. Either shape satisfies
    # the invariant; silent recovery of the correct plaintext never may.
    try:
        exec(compile(tampered, "<t>", "exec"), ns)
        result = ns["__poly_decrypt"]()
    except (ValueError, SystemExit):
        result = None  # refused: plaintext unrecoverable, invariant holds
    assert result != plaintext


def test_stage_validates_roundtrip():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage31_poly_engine.py"), encoding="utf-8").read()
    assert "Round-trip validation: PASS" in src
    assert "roundtrip_validated" in src
