"""LA-142 regression pins: residue randomization must rewrite the
configured punctuation-containing separators, not just alphanumeric tokens."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.residue_random import apply_residue, build_residue_map, residue_literals_in


def test_separators_family_actually_rewritten():
    mapping = build_residue_map(42)
    src = "x = '::NX::' + '|NX|' + '--NX-SEP--'"
    out, _ = apply_residue(src, True, mapping)
    # the exact LA-142 defect: separators could never match as one token
    assert "::NX::" not in out
    assert "|NX|" not in out
    assert "--NX-SEP--" not in out
    # and residue scan must report the output clean of canonical literals
    assert residue_literals_in(out) == {}


def test_alphanumeric_tokens_still_rewritten():
    mapping = build_residue_map(42)
    out, _ = apply_residue("y = 'NX_PAD_16'", True, mapping)
    assert "NX_PAD_16" not in out


def test_embedded_identifier_not_rewritten():
    # whole-token safety for alphanumeric keys must survive the new
    # literal-matching implementation.
    mapping = build_residue_map(42)
    out, _ = apply_residue("z = MONX_PAD_16X", True, mapping)
    assert "MONX_PAD_16X" in out


def test_rewrite_deterministic_single_pass():
    mapping = build_residue_map(42)
    src = "a = '::NX::NX_PAD_16'"
    out1, _ = apply_residue(src, True, mapping)
    out2, _ = apply_residue(src, True, mapping)
    assert out1 == out2
    # replacements are never rescanned: no replacement text contains a
    # canonical literal, so a second application is a no-op.
    out3, _ = apply_residue(out1, True, mapping)
    assert out3 == out1
