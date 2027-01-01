"""Regression tests for the key-schedule-state memory residue scanner."""
import hmac as hmac_mod
import hashlib
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from obfuscator.chacha20 import chacha20_block
from scripts.scan_memory_keystream_state import (
    _find_all,
    _hex_of_raw_frags,
    _hotp_needles,
    _keystream_needles,
    _positive_control,
    _provisioning_needles,
    _utf16_frags,
)

KEY = bytes(range(32))
NONCE = bytes(range(12))


def test_state_block_embeds_key_verbatim():
    needles, _meta = _keystream_needles(KEY, NONCE, 4096)
    states = {n["form"]: n["needle"] for n in needles["chacha20_state_block"]}
    for counter in range(5):
        state = states[f"state_ctr{counter}"]
        assert len(state) == 64
        assert state[:16] == b"expand 32-byte k"
        assert state[16:48] == KEY
        assert state[48:52] == struct.pack("<I", counter)
        assert state[52:64] == NONCE


def test_poly1305_otk_is_block0_prefix():
    needles, _meta = _keystream_needles(KEY, NONCE, 4096)
    otk = needles["poly1305_otk"][0]["needle"]
    assert otk == chacha20_block(KEY, 0, NONCE)[:32]


def test_keystream_head_matches_block_function():
    needles, _meta = _keystream_needles(KEY, NONCE, 4096)
    head = needles["keystream_head"][0]["needle"]
    expect = b"".join(chacha20_block(KEY, ctr, NONCE) for ctr in range(1, 9))
    assert head == expect


def test_sampled_blocks_are_real_keystream():
    needles, _meta = _keystream_needles(KEY, NONCE, 4096)
    for item in needles["keystream_block_sampled"]:
        ctr = int(item["form"].split("_")[1])
        assert item["needle"] == chacha20_block(KEY, ctr, NONCE)


def test_fragments_are_substrings_of_head_keystream():
    needles, _meta = _keystream_needles(KEY, NONCE, 4096)
    stream = b"".join(chacha20_block(KEY, ctr, NONCE) for ctr in range(1, 5))
    for item in needles["keystream_fragment_16b"]:
        assert item["needle"] in stream


def test_hotp_needles_cover_window_and_match_rfc():
    # RFC 4226/6238 shape: HMAC-SHA1(seed, >Q counter)
    seed_b32 = "JBSWY3DPEHPK3PXPJBSWY3DPEHPK3PXP"
    needles = _hotp_needles(seed_b32, [1_700_000_000.0])
    assert len(needles) == 2 * 4 + 1
    from obfuscator.totp_gate import seed_bytes
    seed = seed_bytes(seed_b32)
    center = 1_700_000_000 // 30
    digests = {n["counter"]: n["needle"] for n in needles}
    for ctr in range(center - 4, center + 5):
        assert digests[ctr] == hmac_mod.new(
            seed, struct.pack(">Q", ctr), hashlib.sha1).digest()


def test_provisioning_needles_respect_secret_flag():
    exp = {
        "provisioning_inputs": {
            "release_pin": bytes(range(32)),
            "licence_signature_hex": b"ab" * 64,
        },
        "provisioning_input_secret": {
            "release_pin": True,
            "licence_signature_hex": False,
        },
    }
    out = _provisioning_needles(exp)
    assert "provisioning_input:release_pin" in out
    assert "provisioning_input:licence_signature_hex" not in out


def test_provisioning_needles_skip_structural_json():
    exp = {
        "provisioning_inputs": {
            "licence_token_json": b'{"a":"' + b"x" * 500 + b'"}',
            "licence_payload_canonical_json": b'{"b":1}',
            "totp_seed_raw": bytes(range(16)),
        },
        "provisioning_input_secret": {},
    }
    out = _provisioning_needles(exp)
    assert set(out) == {"provisioning_input:totp_seed_raw"}


def test_utf16_frags_and_hex_of_raw_forms():
    frags = _utf16_frags(b"0123456789abcdef0123")
    assert b"0\x001\x002\x003\x00"[:32] in frags["utf16le"] or \
        any(f.startswith(b"0\x00") for f in frags["utf16le"])
    raw_frags = _hex_of_raw_frags(bytes(range(16)))
    assert b"0001020304050607" in raw_frags
    assert b"0001020304050607".upper() in raw_frags


def test_find_all_reports_every_offset():
    data = b"xx" + b"needle" + b"yy" + b"needle"
    assert _find_all(data, b"needle") == [2, 10]


def test_positive_control_detects_all_classes():
    groups = {
        "class_a": [{"form": "f", "needle": b"\x01" * 32}],
        "class_b": [{"form": "f", "needle": b"\x02" * 20}],
    }
    pc = _positive_control(groups)
    assert pc["passed"] and pc["classes_checked"] == 2


def test_ciphertext_coincident_needles_excluded():
    # zero-plaintext region -> ciphertext equals keystream -> needle dropped
    key = bytes(range(32))
    nonce = bytes(range(12))
    stream = b"".join(chacha20_block(key, ctr, nonce) for ctr in range(1, 9))
    needles, meta = _keystream_needles(key, nonce, 512, ciphertext=stream)
    assert meta["ciphertext_coincident_excluded"] > 0
    all_needles = [n["needle"] for v in needles.values() for n in v]
    assert stream[:512] not in all_needles
