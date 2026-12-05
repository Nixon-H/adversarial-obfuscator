"""LA-339: MBA substitution rewrote integer-looking text inside string literals.

The scan was a plain regex with no lexer: `char *s = "= 42;"` had the
42 inside the quotes replaced with a volatile-slot arithmetic
expression -- syntactically valid C with silently corrupted runtime
string contents.  A one-pass string/char/comment mask now excludes
those positions.
"""
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

SRC = '''int helper(int x) {
    char *s = "= 42;";
    int real = 42;
    return real + x;
}
'''


def test_string_literal_never_rewritten():
    from scripts.c_transform import substitute_constants_mba
    for seed in range(10):
        out, count = substitute_constants_mba(
            SRC, seed=b"pin", rng=random.Random(seed), rate=1.0)
        assert '"= 42;"' in out, \
            "string contents corrupted on seed %d" % seed


def test_real_constants_still_transform():
    """No feature removal: genuine constants remain eligible."""
    from scripts.c_transform import substitute_constants_mba
    out, count = substitute_constants_mba(
        SRC, seed=b"pin", rng=random.Random(42), rate=1.0)
    assert count >= 1, "no substitution happened at all"


def test_comments_and_chars_masked():
    from scripts.c_transform import substitute_constants_mba
    src = "int f() {\n  // int x = 42;\n  char c = \'4\';\n  int y = 42;\n  return y;\n}\n"
    out, count = substitute_constants_mba(
        src, seed=b"pin", rng=random.Random(7), rate=1.0)
    assert "// int x = 42;" in out, "comment text rewritten"
    assert "'4'" in out, "char literal rewritten"
