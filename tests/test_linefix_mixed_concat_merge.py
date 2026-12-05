"""Pre-existing defect: implicit mixed concatenation broke encrypted artifacts.

Templates use implicit string concatenation mixing plain literals and
f-strings across lines inside parentheses, e.g. the FHE template's
``raise ValueError("add_batch inputs must be full batch-size ciphertext "
f"arrays (...)")``.  The string-table encryption rewrite replaces plain
literals with decrypt CALLS -- and a call adjacent to a literal is not
concatenation, so every artifact whose draw selected a mixed-group member
died at compile time with "perhaps you forgot a comma".  Pin mode hit it
deterministically (validation failure on every pinned build).

The merge pass must make mixed plain/f-string groups explicit and
parenthesised before the rewrite, handle PEP 701 multi-token f-strings,
and leave both all-plain groups (merged into one literal) and all-fstring
groups (no encryptable member) correct.
"""
import textwrap

from obfuscator.core.pipeline import _merge_adjacent_string_literals as merge


def test_mixed_plain_then_fstring_becomes_explicit():
    src = textwrap.dedent('''\
        raise ValueError(
            "add_batch inputs must be full batch-size ciphertext "
            f"arrays (got {len(c1)}/{len(c2)}, need {self.batch_size})")
    ''')
    out = merge(src)
    assert ' + ' in out, 'mixed group left implicit — encryption would break it'
    compile(out, '<t>', 'exec')


def test_encryption_rewrite_product_is_valid():
    """Simulate what the string-table rewrite does to the plain member:
    the result must still parse."""
    src = textwrap.dedent('''\
        raise ValueError(
            "add_batch inputs must be full batch-size ciphertext "
            f"arrays (got {len(c1)}, need {self.batch_size})")
    ''')
    out = merge(src)
    rewritten = out.replace(
        '"add_batch inputs must be full batch-size ciphertext "', '_dec(202)', 1)
    assert '_dec(202)' in rewritten, 'merge shape unexpected — test needs updating'
    compile(rewritten, '<t>', 'exec')


def test_fstring_first_mixed_group_explicit():
    src = 'raise ValueError(\n    f"head {x} "\n    "tail")\n'
    out = merge(src)
    assert ' + ' in out
    compile(out, '<t>', 'exec')


def test_pep701_multiline_fstring_member():
    """3.12+ tokenises f-strings as FSTRING_START..FSTRING_END sequences;
    the merge must still find the group boundary."""
    src = 'raise ValueError(\n    "plain "\n    f"interp {len(x) + 1} end")\n'
    out = merge(src)
    assert ' + ' in out
    compile(out, '<t>', 'exec')


def test_all_plain_groups_still_merge_to_one_literal():
    out = merge('x = "abc" "def"\n')
    assert "'abcdef'" in out or '"abcdef"' in out


def test_all_fstring_groups_pass_through():
    src = 'x = f"a{1}" f"b{2}"\n'
    assert merge(src) == src


def test_concatenation_semantics_preserved():
    out = merge('x = ("abc" f"{10+5}de")\n')
    ns = {}
    exec(compile(out, '<t>', 'exec'), ns)
    assert ns['x'] == 'abc15de'
