"""LA-470 regression pins: environment value adaptation has a real
structured-key inverse instead of an unexplained one-way integer."""

import pytest

from scripts.environment.poly_engine import EnvironmentalPolyEngine


def test_roundtrip_uint32_boundary_values_positive_control():
    eng = EnvironmentalPolyEngine(seed=123)
    for value in (0, 1, 2, 1000, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFE, 0xFFFFFFFF):
        adapted, metadata = eng.adapt_value_to_environment(value)
        assert 0 <= adapted <= 0xFFFFFFFF
        assert EnvironmentalPolyEngine.decode_environment_adapted_value(adapted, metadata) == value


def test_independent_decoder_instance_recovers_value():
    encoder = EnvironmentalPolyEngine(seed=1)
    decoder = EnvironmentalPolyEngine(seed=999999)
    adapted, metadata = encoder.adapt_value_to_environment(424242)
    assert encoder.seed != decoder.seed, "control: these really are independent random-seeded instances"
    assert decoder.decode_environment_adapted_value(adapted, metadata) == 424242


def test_metadata_is_structured_keying_material_with_honest_boundary():
    _adapted, metadata = EnvironmentalPolyEngine(seed=7).adapt_value_to_environment(10)
    assert metadata["encoding"] == "environment-mba-xor-v1"
    assert metadata["width_bits"] == 32
    assert metadata["input_domain"] == "uint32"
    assert isinstance(metadata["fingerprint"], str) and len(metadata["fingerprint"]) == 16
    assert metadata["mba_multiplier"] % 2 == 1, "odd multipliers are required for modular inversion"
    assert isinstance(metadata["mba_addend"], int)
    assert isinstance(metadata["mba_xor_mask"], int)
    assert "not encryption or authentication" in metadata["security_boundary"]


def test_each_os_transform_is_invertible():
    eng = EnvironmentalPolyEngine(seed=44)
    for os_name in ("linux", "windows", "darwin", "freebsd"):
        eng.detect_os = lambda os_name=os_name: os_name
        eng._env_fingerprint = "0123456789abcdef"
        adapted, metadata = eng.adapt_value_to_environment(0x12345678)
        assert metadata["os"] == os_name
        assert eng.decode_environment_adapted_value(adapted, metadata) == 0x12345678


def test_non_uint32_encode_inputs_are_rejected():
    eng = EnvironmentalPolyEngine(seed=9)
    for bad in (-1, 0x100000000, 2**80):
        with pytest.raises(ValueError, match="uint32"):
            eng.adapt_value_to_environment(bad)
    for bad_type in (True, 1.5, "42"):
        with pytest.raises(TypeError):
            eng.adapt_value_to_environment(bad_type)


def test_malformed_decode_inputs_are_rejected():
    eng = EnvironmentalPolyEngine(seed=10)
    adapted, metadata = eng.adapt_value_to_environment(1234)
    with pytest.raises(ValueError, match="uint32"):
        eng.decode_environment_adapted_value(0x100000000, metadata)
    with pytest.raises(TypeError):
        eng.decode_environment_adapted_value(adapted, "not-a-dict")

    for key, value in (
        ("version", 2),
        ("encoding", "other"),
        ("width_bits", 64),
        ("input_domain", "int"),
        ("fingerprint", "not hex!"),
        ("mba_multiplier", 4),
    ):
        bad = dict(metadata)
        bad[key] = value
        with pytest.raises(ValueError):
            eng.decode_environment_adapted_value(adapted, bad)


def test_metadata_actually_controls_decoding():
    eng = EnvironmentalPolyEngine(seed=11)
    adapted, metadata = eng.adapt_value_to_environment(777)
    altered = dict(metadata)
    altered["mba_addend"] = (metadata["mba_addend"] + 1) & 0xFFFFFFFF
    assert eng.decode_environment_adapted_value(adapted, altered) != 777, (
        "control: metadata is operative keying material, not decorative prose"
    )
    assert eng.decode_environment_adapted_value(adapted, metadata) == 777
