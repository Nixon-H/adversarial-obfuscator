"""C-05: benchmark build-seed minimum-strength policy and replay evidence.

The historical benchmark reused an 8-digit decimal build seed.  The builder and
common release-build boundary now enforce a 128-bit numerical-width and
character-diversity format heuristic (NOT an entropy estimator), normalize
accepted decimal/hex forms to decimal, reject cross-artifact seed reuse via an
operator-local fingerprint ledger, and record non-sensitive policy metadata.
Seed replay must still require the operator release pin/shard: a seed-aware
build reproduces raw purpose draws, while operator secrets alter the effective
key.
"""
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _load_build_absolute():
    path = ROOT / "re-bench" / "tools" / "build_absolute.py"
    spec = importlib.util.spec_from_file_location("absmax_build_absolute_c05", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_benchmark_build_seed_policy_accepts_and_normalizes_high_entropy_values():
    mod = _load_build_absolute()
    normalize = mod.normalize_benchmark_build_seed

    assert normalize("") == ""
    assert normalize("   ") == ""
    assert normalize(None) == ""
    assert mod.BUILD_SEED_MIN_BITS == 128

    # 64-hex CSPRNG-style seed (the recommended form) normalizes deterministically.
    hex_seed = "0123456789abcdef" * 4
    normalized = normalize(hex_seed)
    assert normalized.isdigit()
    assert int(normalized) == int(hex_seed, 16)
    assert normalize(normalized) == normalized, "normalization must be idempotent"
    assert normalize("0x" + hex_seed) == normalized

    # A high-diversity decimal integer is accepted unchanged.
    dec_seed = "98765432109876543210987654321098765432109876543210"
    assert normalize(dec_seed) == str(int(dec_seed))
    # The audit's predictable 40-digit pattern passes the format heuristic:
    # this is exactly why the policy is not advertised as an entropy measure.
    predictable = "1234567890123456789012345678901234567890"
    assert normalize(predictable) == predictable


@pytest.mark.parametrize("bad", [
    "12345678",                         # historical 8-digit low entropy
    "0" * 64,                           # all-zero hex
    "ab" * 16,                          # 128-bit width, 2-symbol pattern
    "ab" * 32,                          # 256-bit width, 2-symbol pattern
    "0" * 32 + "f" * 4,                 # low-diversity hex
    "1" * 39,                           # low-diversity decimal
    "123456789012345678901234567890123456789",  # < 2^127
    "not-a-seed",
    "-" + "9" * 40,
    "12 34 56 78",
])
def test_benchmark_build_seed_policy_rejects_low_entropy_or_malformed(bad):
    mod = _load_build_absolute()
    with pytest.raises(SystemExit):
        mod.normalize_benchmark_build_seed(bad)


def test_builder_records_policy_without_publishing_seed_value():
    src = (ROOT / "re-bench" / "tools" / "build_absolute.py").read_text(encoding="utf-8")
    assert "normalize_benchmark_build_seed" in src
    assert "BUILD_SEED_MIN_BITS = 128" in src
    assert "'build_seed_policy'" in src
    assert "'value_published':False" in src
    # The policy metadata block must not interpolate the seed value itself.
    policy_block = src.split("'build_seed_policy':", 1)[1].split("},", 1)[0]
    assert "'value_published':False" in policy_block
    assert "{build_seed}" not in policy_block
    assert "str(build_seed)" not in policy_block


def test_two_seeded_releases_replay_build_material_but_operator_secret_still_required():
    from obfuscator.build_entropy import build_bytes, configure_seed
    from obfuscator.core.artifact_aead import (
        open_core_envelope_pure, seal_core_payload_pure,
    )
    from obfuscator.key_emit import apply_operator_key_mask, apply_pin_key_mask

    mod = _load_build_absolute()
    seed_a = mod.normalize_benchmark_build_seed("0123456789abcdef" * 4)
    seed_b = mod.normalize_benchmark_build_seed("fedcba9876543210" * 4)
    import hashlib
    import hmac
    pin_a = hashlib.sha256(b"c05-pin-a").hexdigest()
    pin_b = hashlib.sha256(b"c05-pin-b").hexdigest()
    seal_shard = hashlib.sha256(b"c05-seal-shard").hexdigest()
    other_shard = hashlib.sha256(b"c05-other-shard").hexdigest()
    plaintext = b"seed-aware replay payload"

    def build_once(seed, pin, shard):
        # Use the actual pipeline build-entropy purposes so this pins the
        # build-time key/nonce material a source+seed attacker could derive.
        configure_seed(seed)
        raw = build_bytes("pipeline.pack.core-key", 32)
        key = apply_operator_key_mask(apply_pin_key_mask(raw, pin), shard, "")
        # F-9: nonce is a keyed PRF of the sealed plaintext, not an
        # independently seeded build draw.
        nonce = hmac.new(
            key, b"nixon-artifact-core-nonce-v1|" + plaintext,
            hashlib.sha256).digest()[:12]
        envelope = seal_core_payload_pure(key, nonce, plaintext)
        return raw, nonce, key, envelope

    try:
        raw_a1, nonce_a1, key_a1, env_a1 = build_once(seed_a, pin_a, seal_shard)
        raw_a2, nonce_a2, key_a2, env_a2 = build_once(seed_a, pin_a, seal_shard)
        # Cross-release prediction: two independently configured releases with
        # the same seed and same operator secrets give exact key, nonce, and
        # AEAD envelope bytes (the predicted same-seed relationship).
        assert raw_a1 == raw_a2
        assert nonce_a1 == nonce_a2
        assert key_a1 == key_a2
        assert env_a1 == env_a2
        assert len(nonce_a1) == 12 and len(raw_a1) == 32

        # Cross-build seed separation: a different seed changes build draws.
        raw_b, nonce_b, key_b, env_b = build_once(seed_b, pin_a, seal_shard)
        assert raw_b != raw_a1
        assert nonce_b != nonce_a1
        assert key_b != key_a1
        assert env_b != env_a1

        # Operator secrets remain mandatory: the same seed with a different pin
        # or a different shard derives a different effective key and fails AEAD.
        _, _, key_wrong_pin, _ = build_once(seed_a, pin_b, seal_shard)
        _, _, key_wrong_shard, _ = build_once(seed_a, pin_a, other_shard)
        assert key_wrong_pin != key_a1
        assert key_wrong_shard != key_a1
        with pytest.raises(ValueError):
            open_core_envelope_pure(key_wrong_pin, nonce_a1, env_a1)
        with pytest.raises(ValueError):
            open_core_envelope_pure(key_wrong_shard, nonce_a1, env_a1)
        assert open_core_envelope_pure(key_a1, nonce_a1, env_a1) == plaintext

        # Removing the pin/shard masks yields a key that cannot open the envelope.
        with pytest.raises(ValueError):
            open_core_envelope_pure(raw_a1, nonce_a1, env_a1)
    finally:
        configure_seed(None)


def test_common_release_boundary_enforces_policy_when_release_mode_enabled(monkeypatch):
    from obfuscator.build_entropy import (
        normalize_release_seed, validate_configured_release_seed,
    )
    monkeypatch.delenv("NIXON_REQUIRE_PROVENANCE", raising=False)
    monkeypatch.delenv("NIXON_RELEASE_BUILD", raising=False)
    monkeypatch.setenv("NX_BUILD_SEED", "424242")
    assert validate_configured_release_seed() == ""
    monkeypatch.setenv("NIXON_REQUIRE_PROVENANCE", "1")
    with pytest.raises(SystemExit):
        validate_configured_release_seed()
    monkeypatch.setenv("NIXON_RELEASE_BUILD", "1")
    monkeypatch.setenv("NX_BUILD_SEED", "0123456789abcdef" * 4)
    normalized = validate_configured_release_seed()
    assert normalized.isdigit()
    import os
    assert os.environ["NX_BUILD_SEED"] == normalized
    with pytest.raises(ValueError):
        normalize_release_seed("424242")
    pipeline_src = (ROOT / "obfuscator" / "core" / "pipeline.py").read_text()
    build_src = (ROOT / "scripts" / "build.py").read_text()
    assert "validate_configured_release_seed" in pipeline_src
    assert "validate_release_seed_policy" in build_src


def test_seed_reuse_ledger_rejects_cross_artifact_reuse(tmp_path, monkeypatch):
    mod = _load_build_absolute()
    seed = mod.normalize_benchmark_build_seed("0123456789abcdef" * 4)
    ledger = tmp_path / ".seed-use-ledger.json"
    monkeypatch.delenv("NIXON_REPRODUCIBLE", raising=False)
    first = mod.check_and_record_seed_use(seed, "absolute-native-only/cipher", ledger)
    assert first and len(first) == 16
    # Same artifact rebuild requires explicit reproducibility/debug mode.
    with pytest.raises(SystemExit):
        mod.check_and_record_seed_use(seed, "absolute-native-only/cipher", ledger)
    monkeypatch.setenv("NIXON_REPRODUCIBLE", "1")
    assert mod.check_and_record_seed_use(seed, "absolute-native-only/cipher", ledger) == first
    monkeypatch.delenv("NIXON_REPRODUCIBLE", raising=False)
    with pytest.raises(SystemExit):
        mod.check_and_record_seed_use(seed, "absolute/cipher", ledger)
    text = ledger.read_text()
    assert seed not in text, "ledger must store only seed fingerprints, never the seed"
    assert ledger.stat().st_mode & 0o777 == 0o600
