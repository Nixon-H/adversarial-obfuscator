"""Regression pins for audit findings F3, F6, F10, F11 (2026-12-04 batch 1)."""
import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_f3_mba_consumer_uses_bool_not_equivalent_attr():
    """mba_validator.validate returns bool; the build consumer must not use
    .equivalent (AttributeError swallowed by except = validation never ran)."""
    src = (ROOT / 'scripts/build.py').read_text()
    assert 'vresult.equivalent' not in src
    import sys
    sys.path.insert(0, str(ROOT / 'scripts/validation'))
    import inspect
    import mba_validator
    sig = inspect.getsource(mba_validator.MBAValidator.validate)
    assert '-> bool' in sig


def test_f6_gate_propagates_false_property_votes():
    """The artefact gate must record explicit False property results."""
    src = (ROOT / 'scripts/transfer/artefact_gate.py').read_text()
    assert 'prop_result = prop(fn)' in src
    assert 'if prop_result is False:' in src


def test_f10_shamir_coefficients_use_csprng():
    """Shamir polynomial coefficients must come from a CSPRNG."""
    src = (ROOT / 'scripts/dispersal/payload_dispersal.py').read_text()
    assert '_secrets.randbelow' in src
    assert 'random.randint(0, ShamirSharing.PRIME - 1)' not in src


def test_f10_shamir_split_recover_roundtrip():
    """Behavioural pin: split/recover still round-trips after the CSPRNG fix."""
    import sys
    sys.path.insert(0, str(ROOT / 'scripts/dispersal'))
    from payload_dispersal import ShamirSharing
    secret = bytes(range(32))
    shares = ShamirSharing.split_secret(secret, num_shares=5, threshold=3)
    assert len(shares) == 5
    recovered = ShamirSharing.recover_secret(shares[:3], threshold=3)
    assert recovered == secret


def test_f11_fragment_encryption_never_downgrades_silently():
    """No silent XOR fallback: missing encrypt.aes must raise, not downgrade."""
    src = (ROOT / 'scripts/fragment/fragment_compiler.py').read_text()
    assert 'refusing silent cipher downgrade' in src
    # the fallback keystream construction must be gone
    assert 'counter += 1' not in src


def test_f11_fragment_encryption_works_with_aes_present():
    """Positive control: AES path encrypts when the module is available."""
    import sys
    sys.path.insert(0, str(ROOT / 'scripts/fragment'))
    from fragment_compiler import aes_ctr_encrypt_fragment
    ct = aes_ctr_encrypt_fragment(b'hello fragment', b'k' * 32)
    assert ct != b'hello fragment'
    assert len(ct) > 0
