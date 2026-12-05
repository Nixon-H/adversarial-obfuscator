"""LA-046/047 regression pins: canonical build-seed coercion and per-bit
watermark edge correctness."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import ast


def test_hex_string_seed_decodes_to_bytes():
    """Generation stores build_seed as hex; coercion must decode it —
    the pre-fix ASCII encoding produced different bytes per stage."""
    from irgen.watermark import _coerce_build_seed
    assert _coerce_build_seed("00" * 16) == b"\x00" * 16
    assert _coerce_build_seed("aabb") == b"\xaa\xbb"


def test_nonhex_passphrase_still_encodes():
    from irgen.watermark import _coerce_build_seed
    assert _coerce_build_seed("myseed") == b"myseed"


def test_bytes_passthrough():
    from irgen.watermark import _coerce_build_seed
    assert _coerce_build_seed(b"\x01\x02") == b"\x01\x02"


def test_mixed_bit_watermark_round_trips_exactly():
    """LA-047: embed a mixed-bit watermark, write, reload, detect — the
    recovered bits must match exactly; wrong per-bit edge wiring corrupts
    the extraction."""
    import tempfile
    from irgen.compile import IrCompiler, ir_module_to_text
    from irgen.watermark import (embed_watermark, detect_watermark,
                                 generate_watermark, load_ir)
    wm_bytes, meta = generate_watermark(b"cust", b"build", error_correct=False)
    module = IrCompiler("wm").compile(ast.parse(
        "def f(x):\n    if x or x <= 1:\n        return x\n    return x + 1\n"))
    embedded = embed_watermark(module, wm_bytes, meta)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ir', delete=False) as tf:
        tf.write(ir_module_to_text(embedded))
        path = tf.name
    try:
        reloaded = load_ir(path)
        result = detect_watermark(reloaded, meta["build_seed"])
    finally:
        os.unlink(path)
    assert bytes(result) == wm_bytes


def test_seed_hex_string_detect_interoperates():
    """Detection with the hex-string seed form must recover the same
    watermark as detection with raw bytes."""
    import tempfile
    from irgen.compile import IrCompiler, ir_module_to_text
    from irgen.watermark import (embed_watermark, detect_watermark,
                                 generate_watermark, load_ir)
    wm_bytes, meta = generate_watermark(b"cust", b"build", error_correct=False)
    module = IrCompiler("wm").compile(ast.parse("def f(x):\n    return x + 1\n"))
    embedded = embed_watermark(module, wm_bytes, meta)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.ir', delete=False) as tf:
        tf.write(ir_module_to_text(embedded))
        path = tf.name
    try:
        reloaded = load_ir(path)
        seed_bytes = meta["build_seed"]
        seed_hex = seed_bytes.hex() if isinstance(seed_bytes, (bytes, bytearray)) else seed_bytes
        r_bytes = detect_watermark(reloaded, seed_bytes)
        r_hex = detect_watermark(reloaded, seed_hex)
    finally:
        os.unlink(path)
    assert bytes(r_bytes) == bytes(r_hex) == wm_bytes
