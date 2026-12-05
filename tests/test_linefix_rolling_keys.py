"""LA-303: rolling-key chains never verified and were discarded.

verify_chain derived every fragment key from self._master_key and never
replicated the rolling evolution, so a rolling-mode chain could never
verify -- the feature was dead on arrival behind a swallowed stage
error.  Verification now replays the bind-time key schedule; decryption
walks the prefix; the stage round-trips byte-exactly in-build and
records honest build-time-validation evidence.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _binder():
    from scripts.binding.crypto_binding import CryptoFragmentBinder, Fragment
    b = CryptoFragmentBinder(chain_secret=os.urandom(32), rolling_key_mode=True)
    frags = [Fragment(fragment_id=str(i), payload=b"data%d" % i) for i in range(4)]
    return b, b.bind_fragments(frags)


def test_rolling_chain_verifies_in_order():
    b, bound = _binder()
    assert b.verify_chain(bound), "in-order rolling chain must verify"


def test_rolling_reorder_detected():
    b, bound = _binder()
    swapped = [bound[1], bound[0]] + bound[2:]
    assert not b.verify_chain(swapped), "reorder must fail"


def test_rolling_roundtrip_byte_exact():
    b, bound = _binder()
    recovered = b""
    for i in range(len(bound)):
        frag = b.decrypt_fragment_by_index(bound, i)
        assert frag is not None, "fragment %d failed to decrypt" % i
        recovered += frag
    assert recovered == b"data0data1data2data3"


def test_stage_evidence_honest():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_rolling_keys.py"), encoding="utf-8").read()
    assert '"evidence_kind": "build-time validation only"' in src
    assert '"chain_secret": "<destroyed>"' in src
    assert "Round-trip validation: PASS" in src
