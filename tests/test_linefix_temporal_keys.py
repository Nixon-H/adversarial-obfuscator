"""LA-286 regression pins: temporal-key evidence must be honestly labeled
and the derivation machinery validated in-build."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

STAGE = os.path.join(os.path.dirname(__file__), "..", "scripts", "stages",
                     "stage32_temporal_keys.py")


def test_evidence_honestly_labeled():
    src = open(STAGE).read()
    assert "artifact binding exists" in src  # evidence states the binding absence honestly
    assert "external key service" in src


def test_derivation_validated_in_build():
    src = open(STAGE).read()
    assert "same-genesis chains disagree" in src
    # probe validation must use small indices — derivation cost is linear
    # in window index and live indices are ~1e7
    assert "derive_key_for_window(1)" in src


def test_no_key_material_written():
    src = open(STAGE).read()
    # key material must not be WRITTEN — the names may survive in the
    # explanatory comment describing what was removed.
    assert '"master_key":' not in src
    assert '"key_hex":' not in src


def test_machinery_deterministic_behavioral():
    # the exact property the stage validates: same genesis, same window,
    # same key; next window differs.
    from scripts.binding.temporal_key import TemporalKeyChain
    genesis = b"\x01" * 32
    a = TemporalKeyChain(genesis_secret=genesis, window_seconds=60.0)
    b = TemporalKeyChain(genesis_secret=genesis, window_seconds=60.0)
    ka = a.derive_key_for_window(1)
    kb = b.derive_key_for_window(1)
    assert ka.key == kb.key
    kn = a.derive_key_for_window(2)
    assert kn.key != ka.key
