"""Tests for semantic watermarking in Nixon IR."""

import os
import shutil
import subprocess
import sys
from functools import lru_cache

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from irgen.compile import (
    compile_py_to_ir,
    ir_module_from_json,
    ir_module_to_json,
    IrModule,
    IrFunction,
    IrValue,
    IrType,
)
from scripts.watermark.semantic_watermark import (
    embed_watermark,
    extract_watermark,
    verify_watermark,
    message_to_bits,
    bits_to_message,
)


# ---------------------------------------------------------------------------
# Native execution helper used by the semantic-preservation test
# ---------------------------------------------------------------------------

@lru_cache(maxsize=4)
def _clang_opaque_pointer_flags(clang):
    """Return the LLVM-14 transition flag only when this clang needs it."""
    probe = "define ptr @f(ptr %p) {\n  ret ptr %p\n}\n"
    for flags in ([], ["-mllvm", "-opaque-pointers"]):
        try:
            result = subprocess.run(
                [clang, *flags, "-x", "ir", "-c", "-o", os.devnull, "-"],
                input=probe, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if result.returncode == 0:
            return flags
    return []


def _compile_ir_executable(module, workdir, stem):
    """Lower an IR module and link it into a runnable test executable."""
    pytest.importorskip("llvmgen.lower")
    from llvmgen.lower import lower_ir_to_llvm

    clang = shutil.which("clang")
    if clang is None:
        pytest.fail("clang is required to execute lowered IR in this test")

    ll_path = workdir / f"{stem}.ll"
    runtime_path = workdir / f"{stem}_print.c"
    exe_path = workdir / stem
    ll_path.write_text(lower_ir_to_llvm(str(module)))
    runtime_path.write_text(
        '#include <stdio.h>\n'
        'void __builtin_print(int x) { printf("%d\\n", x); }\n')
    subprocess.run(
        [clang, "-O0", *_clang_opaque_pointer_flags(clang),
         str(ll_path), str(runtime_path), "-o", str(exe_path)],
        check=True, capture_output=True, text=True, timeout=120)
    return exe_path


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture(autouse=True)
def reset_ir():
    IrValue.reset_counter()


@pytest.fixture
def simple_module():
    source = """
def add(a, b):
    return a + b

def main():
    x = 1
    y = 2
    z = add(x, y)
    if z > 0:
        print(z)
    else:
        print(0)
    return z
"""
    return compile_py_to_ir(source)


@pytest.fixture
def complex_module():
    source = """
def fib(n):
    if n <= 1:
        return n
    return fib(n - 1) + fib(n - 2)

def factorial(n):
    result = 1
    i = 1
    while i <= n:
        result = result * i
        i = i + 1
    return result

def process(data):
    total = 0
    for item in data:
        if item > 0:
            total = total + item
        else:
            total = total - item
    return total
"""
    return compile_py_to_ir(source)


# ---------------------------------------------------------------------------
# Bit encoding tests
# ---------------------------------------------------------------------------

class TestBitEncoding:
    """
    TestBitEncoding
    
    Positive test cases for bitencoding.
    """
    def test_message_to_bits_roundtrip(self):
        msg = "Hello"
        bits = message_to_bits(msg)
        recovered = bits_to_message(bits)
        assert recovered == msg

    def test_message_to_bits_empty(self):
        assert message_to_bits("") == []
        assert bits_to_message([]) == ""

    def test_message_to_bits_unicode(self):
        msg = "Copyright 2026 NixonCorp"
        bits = message_to_bits(msg)
        recovered = bits_to_message(bits)
        assert recovered == msg

    def test_message_to_bits_uuid(self):
        msg = "550e8400-e29b-41d4-a716-446655440000"
        bits = message_to_bits(msg)
        recovered = bits_to_message(bits)
        assert recovered == msg


# ---------------------------------------------------------------------------
# Embed + Extract roundtrip tests
# ---------------------------------------------------------------------------

class TestEmbedExtractRoundtrip:
    """
    TestEmbedExtractRoundtrip
    
    Positive test cases for embedextractroundtrip.
    """
    def test_simple_message(self, simple_module):
        msg = "NixonCorp"
        embed_watermark(simple_module, msg)
        extracted = extract_watermark(simple_module)
        assert extracted is not None
        assert msg in extracted

    def test_complex_message(self, complex_module):
        msg = "Copyright 2026 NixonCorp"
        embed_watermark(complex_module, msg)
        extracted = extract_watermark(complex_module)
        assert extracted is not None
        assert "NixonCorp" in extracted

    def test_uuid_message(self, complex_module):
        msg = "550e8400-e29b-41d4-a716-446655440000"
        embed_watermark(complex_module, msg)
        extracted = extract_watermark(complex_module)
        assert extracted is not None
        assert "550e8400" in extracted

    def test_short_message(self, simple_module):
        msg = "X"
        embed_watermark(simple_module, msg)
        extracted = extract_watermark(simple_module)
        assert extracted is not None

    def test_empty_message(self, simple_module):
        msg = ""
        embed_watermark(simple_module, msg)
        extracted = extract_watermark(simple_module)
        assert extracted is not None

    def test_roundtrip_preserves_semantics(self, simple_module, tmp_path):
        """Embedding must preserve observable behavior, not merely stringify.

        The regression this guards is a vacuous semantic claim: this test
        previously rendered the IR to text and checked metadata without
        lowering or running either side.  Compile the pre-watermark and
        watermarked modules all the way to native executables and compare
        the observable result of ``main`` (stdout and exit status).
        """
        msg = "test_watermark"
        original_module = ir_module_from_json(ir_module_to_json(simple_module))
        embed_watermark(simple_module, msg)
        assert verify_watermark(simple_module, msg)

        original_exe = _compile_ir_executable(
            original_module, tmp_path, "original")
        watermarked_exe = _compile_ir_executable(
            simple_module, tmp_path, "watermarked")
        original_run = subprocess.run(
            [str(original_exe)], capture_output=True, text=True, timeout=10)
        watermarked_run = subprocess.run(
            [str(watermarked_exe)], capture_output=True, text=True, timeout=10)

        assert watermarked_run.returncode == original_run.returncode
        assert watermarked_run.stdout == original_run.stdout
        assert watermarked_run.stderr == original_run.stderr
        # Positive control: the unwatermarked program really executed the
        # branch and arithmetic under test (main returns/prints z == 3).
        assert original_run.returncode == 3
        assert original_run.stdout == "3\n"

    def test_different_messages_different_ir(self):
        mod1 = compile_py_to_ir("def f():\n    return 1 + 2\n")
        mod2 = compile_py_to_ir("def f():\n    return 1 + 2\n")
        embed_watermark(mod1, "message_a")
        embed_watermark(mod2, "message_b")
        assert str(mod1) != str(mod2)


# ---------------------------------------------------------------------------
# Verification tests
# ---------------------------------------------------------------------------

class TestVerification:
    """
    TestVerification
    
    Positive test cases for verification.
    """
    def test_correct_watermark_passes(self, simple_module):
        msg = "NixonCorp"
        embed_watermark(simple_module, msg)
        assert verify_watermark(simple_module, msg) is True

    def test_wrong_watermark_fails(self, simple_module):
        embed_watermark(simple_module, "real_message")
        assert verify_watermark(simple_module, "wrong_message") is False

    def test_no_watermark_fails(self, simple_module):
        assert verify_watermark(simple_module, "anything") is False


# ---------------------------------------------------------------------------
# Explicit IR structure tests
# ---------------------------------------------------------------------------

class TestExplicitIR:
    """
    TestExplicitIR
    
    Positive test cases for explicitir.
    """
    def test_embed_on_empty_module(self):
        mod = IrModule("empty")
        embed_watermark(mod, "test")
        assert verify_watermark(mod, "test") is True

    def test_embed_on_function_without_blocks(self):
        mod = IrModule("test")
        func = IrFunction("empty", IrType.void())
        mod.functions.append(func)
        embed_watermark(mod, "test")
        assert verify_watermark(mod, "test") is True

    def test_watermark_preserves_function_count(self, complex_module):
        initial_count = len(complex_module.functions)
        embed_watermark(complex_module, "preserve_test")
        assert len(complex_module.functions) >= initial_count


# ---------------------------------------------------------------------------
# Resilience tests
# ---------------------------------------------------------------------------

class TestResilience:
    """
    TestResilience
    
    Positive test cases for resilience.
    """
    def test_resilient_to_variable_renaming(self):
        source = """
def calc(x, y):
    result = x + y
    if result > 10:
        return result
    return 0
"""
        mod = compile_py_to_ir(source)
        msg = "RenamingTest"
        embed_watermark(mod, msg)

        for func in mod.functions:
            for block in func.blocks:
                block.label = block.label.replace("entry", "ENTRY").replace("bb", "BLOCK")

        assert verify_watermark(mod, msg)

    def test_resilient_to_function_reordering(self):
        source = """
def first():
    return 1

def second():
    return 2

def third():
    return 3
"""
        mod = compile_py_to_ir(source)
        msg = "ReorderingTest"
        embed_watermark(mod, msg)

        mod.functions.reverse()

        assert verify_watermark(mod, msg)

    def test_resilient_to_code_reformatting(self):
        source = """
def compute(a, b):
    x = a + b
    y = a * b
    if x > y:
        return x
    return y
"""
        mod = compile_py_to_ir(source)
        msg = "ReformatTest"
        embed_watermark(mod, msg)

        for func in mod.functions:
            for block in func.blocks:
                for inst in block.instructions:
                    if inst.result is not None:
                        inst.result.name = f"%v_{hash(str(inst)) & 0xFFFF}"

        assert verify_watermark(mod, msg)


# ---------------------------------------------------------------------------
# Integration tests
# ---------------------------------------------------------------------------

class TestIntegration:
    """
    TestIntegration
    
    Positive test cases for integration.
    """
    def test_multiple_watermarks_same_module(self):
        """Embedding twice should still allow extraction."""
        source = """
def f():
    return 42
"""
        mod = compile_py_to_ir(source)
        embed_watermark(mod, "first_watermark")
        embed_watermark(mod, "second_watermark")
        extracted = extract_watermark(mod)
        assert extracted is not None
        assert "second" in extracted

    def test_ir_text_roundtrip(self, tmp_path):
        """Watermark must survive serialize -> parse -> extract.

        ``str(module)`` is a display rendering, not a parseable exchange
        format.  The lossless JSON codec is the round-trip contract; write
        it, parse it back into an IR module, and extract from that parsed
        representation rather than re-reading the same string.
        """
        source = """
def add(a, b):
    return a + b
"""
        mod = compile_py_to_ir(source)
        msg = "RoundTrip"
        embed_watermark(mod, msg)

        serialized = ir_module_to_json(mod)
        ir_path = tmp_path / "watermarked.ir.json"
        ir_path.write_text(serialized)

        parsed = ir_module_from_json(ir_path.read_text())
        assert str(parsed) == str(mod), (
            "the parsed module must reconstruct the serialized structure")
        assert extract_watermark(parsed) == msg
        assert verify_watermark(parsed, msg)


# ---------------------------------------------------------------------------
# CLI integration
# ---------------------------------------------------------------------------

class TestCLI:
    """
    TestCLI
    
    Positive test cases for cli.
    """
    def test_irgen_watermark_cli_embed_detect(self, tmp_path):
        """The irgen watermark CLI must embed and detect the same message."""
        import ast
        import subprocess
        from irgen.compile import IrCompiler, ir_module_to_text

        module = IrCompiler("wm").compile(
            ast.parse("def f(x):\n    return x + 1\n"))
        in_path = tmp_path / "in.ir"
        out_path = tmp_path / "out.ir"
        in_path.write_text(ir_module_to_text(module))

        subprocess.run(
            [sys.executable, "-m", "irgen.watermark", "embed",
             str(in_path), "-o", str(out_path), "--watermark", "abcd"],
            check=True, capture_output=True, text=True)
        proc = subprocess.run(
            [sys.executable, "-m", "irgen.watermark", "detect",
             str(out_path), "--seed", "00" * 16],
            check=True, capture_output=True, text=True)
        assert "abcd" in proc.stdout

    def test_main_runs(self):
        from scripts.watermark.semantic_watermark import main
        import io
        import contextlib
        import tempfile

        source = "def f():\n    return 1 + 2\n"

        with tempfile.NamedTemporaryFile(mode="w", suffix=".py", delete=False) as f:
            f.write(source)
            in_path = f.name

        with tempfile.NamedTemporaryFile(mode="w", suffix=".ir", delete=False) as f:
            out_path = f.name

        try:
            old_argv = sys.argv
            sys.argv = ["wm", "embed", in_path, "-o", out_path, "-m", "CLITest"]
            with contextlib.redirect_stdout(io.StringIO()):
                main()
            sys.argv = old_argv
            assert os.path.exists(out_path)
        finally:
            os.unlink(in_path)
            if os.path.exists(out_path):
                os.unlink(out_path)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])


def test_bch_roundtrip_and_error_correction_regression():
    """Regression: the generator multiplied duplicate cyclotomic cosets and
    the BM update scaled by inv(d) instead of d/b with branch swap -- so
    encode/decode failed even at ZERO errors and never corrected errors."""
    import random as _random
    from irgen.watermark import BCHCode
    code = BCHCode(255, 20)
    rng = _random.Random(1234)
    for _ in range(10):
        data = bytes(rng.randrange(256) for _ in range(14))
        enc = code.encode(data)
        assert code.decode(enc, len(data) * 8)[:len(data)] == data
        bits = bytearray(enc)
        for pos in rng.sample(range(255), 20):
            bits[pos // 8] ^= 1 << (7 - pos % 8)
        assert code.decode(bytes(bits), len(data) * 8)[:len(data)] == data


def test_generate_watermark_uses_consistent_bch_capacity(monkeypatch):
    import hashlib
    import irgen.watermark as wm

    monkeypatch.setattr(wm, "_ADVANCED_PROTECTION_ENABLED", True)
    expected = hashlib.blake2b(b"customer" + b"build", digest_size=32).digest()[:14]
    encoded, meta = wm.generate_watermark(b"customer", b"build")
    assert len(encoded) == 32
    assert meta["bits"] == [(byte >> bit) & 1 for byte in expected for bit in range(7, -1, -1)]
    assert meta["bit_count"] == 255
    assert wm.BCHCode(255, 20).decode(encoded, 112) == expected

    raw, raw_meta = wm.generate_watermark(b"customer", b"build", error_correct=False)
    assert raw == expected
    assert raw_meta["bits"] == meta["bits"]
    assert raw_meta["bit_count"] == 112


def test_bch_encode_rejects_capacity_overflow():
    import irgen.watermark as wm

    with pytest.raises(ValueError, match="capacity"):
        wm.BCHCode(255, 20).encode(b"x" * 15)


def test_bch_decode_rejects_uncorrectable_errors():
    import irgen.watermark as wm

    code = wm.BCHCode(255, 20)
    encoded = bytearray(code.encode(b"x" * 14))
    for bit in range(21):
        encoded[bit // 8] ^= 1 << (7 - bit % 8)
    with pytest.raises(ValueError, match="uncorrectable"):
        code.decode(bytes(encoded), 112)


def test_watermark_is_one_seed_bound_sequence(monkeypatch):
    import irgen.watermark as wm
    from irgen.compile import IrBlock, IrType

    monkeypatch.setattr(wm, "_ADVANCED_PROTECTION_ENABLED", True)
    module = IrModule("m")
    for name in ("first", "second"):
        func = IrFunction(name, IrType.i32())
        block = IrBlock("entry")
        block.set_terminator("ret", operands=[IrType.i32(), 0])
        func.blocks.append(block)
        module.functions.append(func)

    payload = b"\xab\xcd"
    wm.embed_watermark(module, payload, {"build_seed": b"seed"})
    markers = [
        block for func in module.functions for block in func.blocks
        if block.label.startswith("_wm_") and block.terminator is not None
        and block.terminator.opcode == "br"
    ]
    assert len(markers) == 16
    assert wm.detect_watermark(module, b"seed") == payload
    assert wm.detect_watermark(module, b"other-seed") is None


def test_watermark_detection_rejects_unbound_markers(monkeypatch):
    import random
    import irgen.watermark as wm
    from irgen.compile import IrBlock, IrFunction, IrModule, IrType

    monkeypatch.setattr(wm, "_ADVANCED_PROTECTION_ENABLED", True)
    module = IrModule("m")
    func = IrFunction("f", IrType.i32())
    entry = IrBlock("entry")
    entry.set_terminator("ret", operands=[IrType.i32(), 0])
    func.blocks.append(entry)
    module.functions.append(func)
    for index in range(16):
        wm._make_watermark_block(func, f"forged_{index}", index % 2, random.Random(index))
    assert wm.detect_watermark(module, b"seed") is None


def test_bch_watermark_detection_returns_payload(monkeypatch):
    import hashlib
    import irgen.watermark as wm
    from irgen.compile import IrBlock, IrFunction, IrModule, IrType

    monkeypatch.setattr(wm, "_ADVANCED_PROTECTION_ENABLED", True)
    module = IrModule("m")
    func = IrFunction("f", IrType.i32())
    entry = IrBlock("entry")
    entry.set_terminator("ret", operands=[IrType.i32(), 0])
    func.blocks.append(entry)
    module.functions.append(func)
    encoded, meta = wm.generate_watermark(b"customer", b"build")
    meta["build_seed"] = b"build"
    wm.embed_watermark(module, encoded, meta)
    expected = hashlib.blake2b(b"customer" + b"build", digest_size=32).digest()[:14]
    assert wm.detect_watermark(module, b"build") == expected
