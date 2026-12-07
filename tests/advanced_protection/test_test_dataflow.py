import ast
import pytest
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

class TestDataflow:
    def test_affine_encode_decode(self):
        from obfuscator.dataflow import affine_encode, affine_decode
        x = 12345
        A = 0x9E3779B97F4A7C15 | 1
        b = 0xBB67AE85
        enc = affine_encode(x, A, b)
        dec = affine_decode(enc, A, b)
        assert dec == x

    def test_affine_encode_large(self):
        from obfuscator.dataflow import affine_encode, affine_decode
        x = 0xDEADBEEFCAFEBABE
        A = 0x6C078965 | 1
        b = 0x5DEECE66D
        enc = affine_encode(x, A, b)
        dec = affine_decode(enc, A, b)
        assert dec == x

    def test_affine_encode_zero(self):
        from obfuscator.dataflow import affine_encode, affine_decode
        x = 0
        A = 0x9E3779B9 | 1
        b = 0x61C88647
        enc = affine_encode(x, A, b)
        dec = affine_decode(enc, A, b)
        assert dec == x

    def test_affine_state_encoder_roundtrip(self, monkeypatch):
        from obfuscator.dataflow import AffineStateEncoder
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: True)
        encoder = AffineStateEncoder(b"test_seed", num_registers=4)
        state = [10, 20, 30, 40]
        enc = encoder.encode_state(state)
        assert enc != state
        dec = encoder.decode_state(enc)
        assert dec == state

    def test_affine_state_encoder_empty(self, monkeypatch):
        from obfuscator.dataflow import AffineStateEncoder
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: True)
        encoder = AffineStateEncoder(b"seed")
        assert encoder.encode_state([]) == []
        assert encoder.decode_state([]) == []

    def test_affine_state_encoder_encode_op(self, monkeypatch):
        from obfuscator.dataflow import AffineStateEncoder
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: True)
        encoder = AffineStateEncoder(b"seed", num_registers=2)
        enc = encoder.encode_state([5, 3])
        result = encoder.encode_op("add", enc)
        assert isinstance(result, int)

    @pytest.fixture
    def sample_ast(self):
        return ast.parse("x = 42\ny = x + 1\n")

    def test_encode_variables_affine(self, monkeypatch, sample_ast):
        from obfuscator.dataflow import encode_variables_affine
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: True)
        result = encode_variables_affine(sample_ast, ["x"], b"seed")
        dumped = ast.dump(result)
        # LA-1344: `or result is not None` made the assertion vacuous --
        # the transform always returns a module object, so it passed even
        # when no encoding was emitted at all. Pin the real contract:
        # the encoder helper is emitted AND the transformed module
        # executes with preserved semantics.
        assert "_affine_enc" in dumped or "AffineEncoder" in dumped or \
            "_enc" in dumped, (
            "no encoding helper emitted into the transformed module")
        # semantic preservation: the encoded module must compute the same
        # values as the original (x = 42, y = x + 1 = 43)
        ns = {}
        exec(compile(result, "<affine>", "exec"), ns)
        assert ns.get("y") == 43, (
            "affine-encoded module diverges: y = %r, want 43" % ns.get("y"))

    def test_split_value(self, monkeypatch):
        from obfuscator.dataflow import split_value
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: True)
        tree = ast.parse("x = 42\ny = x + 1\n")
        result = split_value(tree, "x", 2, b"seed")
        assert isinstance(result, ast.Module)


class TestHonestyFixes:
    """Regression tests for the 2026-11-29 honesty pass: dead gate wired,
    pass-through verification replaced, broken dead function deleted."""

    def test_gate_blocks_obfuscate_dataflow_when_disabled(self, monkeypatch):
        import ast as _ast
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: False)
        from obfuscator.dataflow import obfuscate_dataflow
        tree = _ast.parse("x = 1\n")
        try:
            obfuscate_dataflow(tree, {"sensitive_vars": ["x"]})
            raise AssertionError("gate did not raise when disabled")
        except RuntimeError as exc:
            assert "disabled in config" in str(exc)

    def test_gate_blocks_affine_encoder_when_disabled(self, monkeypatch):
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: False)
        from obfuscator.dataflow import AffineStateEncoder
        try:
            AffineStateEncoder(b"seed", num_registers=4)
            raise AssertionError("gate did not raise when disabled")
        except RuntimeError as exc:
            assert "disabled in config" in str(exc)

    def test_structural_integrity_catches_dropped_user_function(self):
        import ast as _ast
        from obfuscator.dataflow import _verify_structural_integrity
        original = _ast.parse("import os\ndef f():\n    return 1\n")
        corrupted = _ast.parse("import os\n")  # f silently dropped
        try:
            _verify_structural_integrity(original, corrupted)
            raise AssertionError("dropped function not detected")
        except RuntimeError as exc:
            assert "dropped user code" in str(exc)

    def test_structural_integrity_accepts_added_helpers(self):
        import ast as _ast
        from obfuscator.dataflow import _verify_structural_integrity
        original = _ast.parse("def f():\n    return 1\n")
        transformed = _ast.parse("def _enc_helper():\n    return 0\ndef f():\n    return 1\n")
        assert _verify_structural_integrity(original, transformed) is transformed

    def test_structural_integrity_catches_uncompilable(self):
        import ast as _ast
        from obfuscator.dataflow import _verify_structural_integrity
        original = _ast.parse("x = 1\n")
        broken = _ast.Module(body=[_ast.Expr(value=_ast.Constant(value=1))], type_ignores=[])
        broken.body[0].value = _ast.Name(id="")  # invalid empty identifier
        try:
            _verify_structural_integrity(original, broken)
            raise AssertionError("uncompilable output not detected")
        except RuntimeError:
            pass

    def test_mba_encode_value_evaluates_exact(self):
        """The pre-fix encoder returned ~3.8e20 for input 42 -- an arbitrary
        nonlinear function, not an encoding.  The repaired construction is
        exact for any int: zero, negatives, and values past u64 included."""
        import ast as _ast
        import random as _r
        from obfuscator.dataflow import mba_encode_value
        rng = _r.Random(7)
        values = [0, 1, 42, -1, -42, 2**64, -(2**64), 10**30]
        values += [rng.randint(-2**65, 2**65) for _ in range(20)]
        for v in values:
            expr = mba_encode_value(v, b"seed", "ctx")
            e = _ast.fix_missing_locations(_ast.Expression(expr))
            assert eval(compile(e, "<t>", "eval")) == v, f"encoding of {v} inexact"

    def test_mba_encode_value_deterministic_and_context_sensitive(self):
        import ast as _ast
        from obfuscator.dataflow import mba_encode_value
        a = _ast.dump(mba_encode_value(42, b"s", "c"))
        b = _ast.dump(mba_encode_value(42, b"s", "c"))
        c = _ast.dump(mba_encode_value(42, b"s", "other"))
        assert a == b, "same seed+context must be reproducible"
        assert a != c, "distinct contexts must encode distinctly"

    def test_mba_encode_value_hides_the_literal(self):
        """The point of the encoding: the bare constant must not appear
        as a top-level literal in the emitted expression."""
        import ast as _ast
        from obfuscator.dataflow import mba_encode_value
        expr = mba_encode_value(1337, b"s", "ctx")
        assert not (isinstance(expr, _ast.Constant) and expr.value == 1337)
