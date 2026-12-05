"""LA-279: history-bound fragments were neither persisted nor decryptable.

Three chained defects, exposed in order by the positive validation:

1. The stage bound fragments with a fresh chain secret, wrote only
   metadata, discarded the secret, and the catch-all swallowed even the
   reorder self-test's RuntimeError -- the negative test could never
   fail a build.
2. The positive round-trip validation then exposed that the binder's
   own decrypt path was broken: it derived keys with the FINAL
   accumulator state for every fragment, while binding uses the
   per-fragment state captured before each evolution step.  Not even
   fragment 0 decrypted.
3. The stage's manual prev-hash threading hashed plaintext, but the
   chain evolves on ciphertext hashes.

Fix: binder decrypts with the per-fragment accumulated_hash stored at
bind time; the stage validates the round trip honestly, the self-test
escapes, failures fail the build, and the evidence file admits it is
validation evidence, not a runnable decryption chain.
"""
import hashlib
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_history_bound_roundtrip_end_to_end():
    """The core proof: history-bound fragments decrypt back byte-exactly."""
    from scripts.binding.crypto_binding import CryptoFragmentBinder, Fragment
    data = os.urandom(400)
    chunk = 100
    frags = [Fragment(fragment_id=str(i), payload=data[i:i+chunk])
             for i in range(0, len(data), chunk)]
    binder = CryptoFragmentBinder(chain_secret=os.urandom(32),
                                  history_bound_mode=True)
    bound = binder.bind_fragments(frags)
    recon = b""
    for i in range(len(bound)):
        pt = binder.decrypt_fragment_by_index(bound, i)
        assert pt is not None, "fragment %d failed to decrypt" % i
        recon += pt
    assert recon == data, "round-trip reconstruction mismatch"


def test_decrypt_uses_per_fragment_accumulator_not_final_state():
    """Regression pin for the binder semantics: the key derivation must
    read the fragment's own bind-time accumulator."""
    src = open(os.path.join(ROOT, "scripts", "binding", "crypto_binding.py"),
               encoding="utf-8").read()
    i = src.index("def decrypt_fragment_by_index")
    body = src[i:src.index("\n    def ", i + 10)]
    assert "bf.accumulated_hash" in body or 'getattr(bf, "accumulated_hash"' in body, (
        "decrypt must use the per-fragment bind-time accumulator")
    assert "self._accumulated_hash if self._history_bound_mode else None)" \
        not in body or "_acc if self._history_bound_mode" in body


def test_reorder_selftest_cannot_be_swallowed():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage12_history_bound.py"), encoding="utf-8").read()
    except_block = src[src.index("except Exception as e:"):]
    assert "raise" in except_block.split("def ")[0], (
        "the catch-all must re-raise: a neutered self-test ships broken "
        "protection behind green builds")


def test_stage_roundtrip_validation_present():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage12_history_bound.py"), encoding="utf-8").read()
    assert "Round-trip validation: PASS" in src
    assert "reconstructed != data" in src
    assert '"<destroyed>"' in src, "evidence must not pretend key material survives"


def test_plaintext_prev_hash_threading_gone():
    """The chain evolves on ciphertext hashes; threading plaintext hashes
    was part of the defect."""
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage12_history_bound.py"), encoding="utf-8").read()
    assert "hashlib.sha256(_pt).digest()" not in src
