"""LA-242: the runtime self-check exclusion must be exact-shape, not
value-containment.

Pre-fix, any line CONTAINING the Merkle root or HMAC hex was excluded
from verification content.  An attacker injecting malicious code could
append the two hex values in a comment on the injected line; the line
then excluded ITSELF from Merkle/HMAC/keyed-anchor verification while
the rest of the content — and therefore every anchor — remained
byte-identical.  Zero-cost injection lane even for licence-bound
artifacts.  The fix excludes a line only when it consists ENTIRELY of
simple name = "string" assignments and one RHS is exactly an anchor
value — a shape executable code can never match.
"""

import pytest


@pytest.fixture(scope="module")
def runtime_filter_region():
    src = open("obfuscator/core/sources.py").read()
    i = src.find("_nx_anchor_vals = tuple")
    assert i != -1, "runtime anchor-values tuple missing"
    return src[i:i + 1800]


def test_runtime_filter_is_shape_based(runtime_filter_region):
    assert "_nx_excludable" in runtime_filter_region
    assert 'not in l' not in runtime_filter_region.split(
        'def _nx_excludable')[0].split('tuple')[-1][:200], \
        "value-containment exclusion must be gone"


def test_runtime_filter_requires_pure_assignment_shape(runtime_filter_region):
    region = runtime_filter_region
    assert "if b' = ' not in p:" in region
    assert "_val.startswith(b'\"')" in region
    assert "_val.endswith(b'\"')" in region


def _shape_filter(vals):
    def _nx_excludable(l):
        s = l.rstrip()
        hit = False
        for p in s.split(b';'):
            p = p.strip()
            if b' = ' not in p:
                return False
            _nm, _val = p.split(b' = ', 1)
            if not (len(_val) >= 2 and _val.startswith(b'"')
                    and _val.endswith(b'"') and b'"' not in _val[1:-1]):
                return False
            if _val[1:-1] and _val[1:-1] in vals:
                hit = True
        return hit
    return _nx_excludable


def test_anchor_lines_excluded():
    ck, hm = b'a' * 64, b'b' * 64
    f = _shape_filter((ck, hm))
    assert f(b'_a1 = "' + ck + b'"; _SIG_ANCHOR_ = "__SIG_ANCHOR__"\n')
    assert f(b'_b2 = "' + hm + b'"; _HMAC_ANCHOR_ = "__HMAC_ANCHOR__"; _c3 = "'
             + b'0' * 64 + b'"\n')


def test_injected_code_with_hex_comment_not_excluded():
    ck, hm = b'a' * 64, b'b' * 64
    f = _shape_filter((ck, hm))
    assert not f(b'evil()  # ' + ck + b'\n')
    assert not f(b'import os; os.system("x")  # ' + hm + b'\n')
    assert not f(b'_a1 = "' + ck + b'"; _SIG_ANCHOR_ = "__SIG_ANCHOR__"; evil()\n')


def test_build_side_uses_same_shape_semantics():
    src = open("obfuscator/core/pipeline.py").read()
    assert "_nx_pure_assignment_line" in src
    assert "_nx_rt_shape_line" in src
    i = src.find("def _nx_pure_assignment_line")
    region = src[i:i + 900]
    assert "anchor_sig" in region and "anchor_hmac" in region, \
        "pass-1 must identify anchor lines by the stable marker values"
