"""LA-270 regression pins: crypto-binding embed must not happen before the
current build's fragments exist, and re-embedding must replace rather than
duplicate the symbol definitions."""
import os
import struct
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_no_embed_at_payload_h_generation():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "stages",
        "stage05_payload_h.py")).read()
    # the generation function body must not call the embed — fragments
    # cannot exist yet at that point.
    gen = src.split("def stage_generate_payload_h", 1)[1].split("\ndef ", 1)[0]
    assert "stage_embed_crypto_binding(" not in gen


def test_reembed_replaces_not_duplicates():
    import scripts.stages.stage05_payload_h as sm
    with tempfile.TemporaryDirectory() as td:
        sm.BUILD_DIR = td
        hdr = os.path.join(td, "payload.h")
        open(hdr, "w").write("// header\nconstexpr int X = 1;\n")
        binp = os.path.join(td, "crypto_bound_fragments.bin")
        open(binp, "wb").write(struct.pack(">I", 2) + b"\xAA" * 32)
        sm.stage_embed_crypto_binding(hdr)
        open(binp, "wb").write(struct.pack(">I", 3) + b"\xBB" * 16)
        sm.stage_embed_crypto_binding(hdr)
        body = open(hdr).read()
        # one binding block only: the LEN constant appears exactly twice
        # (its definition + its use in the array declaration)
        assert body.count("constexpr size_t NIXON_CRYPTO_BOUND_DATA_LEN") == 1
        assert "0xBB" in body and "0xAA" not in body
        assert "constexpr int X = 1;" in body


def test_missing_fragments_embeds_nothing():
    import scripts.stages.stage05_payload_h as sm
    with tempfile.TemporaryDirectory() as td:
        sm.BUILD_DIR = td
        hdr = os.path.join(td, "payload.h")
        open(hdr, "w").write("// header\n")
        sm.stage_embed_crypto_binding(hdr)
        assert "NIXON_CRYPTO_BOUND_DATA" not in open(hdr).read()
