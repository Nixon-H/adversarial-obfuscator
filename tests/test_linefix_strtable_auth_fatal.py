"""LA-227 regression pins: string-table HMAC authentication failure raises the
dedicated _NxTableTampered exception and never collapses into a valid-looking
empty string — tampering kills the artifact instead of silently altering
control flow and configuration."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest


def _extract_strdec():
    """Extract the FUNC_STR_DEC template region and prepare it for exec."""
    src_text = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    start = src_text.index("_nx_salt_m = ({i_salt_val} >> 3) & 0xFF")
    end = src_text.index("_打印輸出한글ไทย=print", start)
    tmpl = src_text[start:end]
    tmpl = tmpl.replace("{i_salt_val}", "200").replace("{FUNC_STR_DEC}", "str_dec").replace("{FUNC_TBL_INIT}", "tbl_init")
    for mangled, plain in [
        ("_nixon_ベース베이스", "base64"),
        ("_nixon_ハッシュ해시", "hashlib"),
        ("_nixon_エイチマックにエ이치", "hmac"),
        ("_nixon_エイチマック에이치", "hmac"),
    ]:
        tmpl = tmpl.replace(mangled, plain)
    return tmpl


def _make_entry(tbl_key, plaintext, tamper=False):
    import hashlib, hmac, base64
    idx_key = hashlib.sha256(tbl_key + str(0).encode()).digest()
    enc = bytes([b ^ idx_key[i % 32] for i, b in enumerate(plaintext)])
    tag = hmac.new(tbl_key, enc, hashlib.sha256).digest()[:8]
    if tamper:
        tag = bytes([tag[0] ^ 1]) + tag[1:]
    return base64.b64encode(enc + tag).decode()


def _ns(entry_b64):
    harness = (
        'def tbl_init():\n'
        '    return {"router": {0: ("x", 0, 0)}, "tables": {0: {0: %s}}, "keys": {0: base64.b64encode(tbl_key).decode()}}\n'
        % repr(entry_b64)
    )
    full = 'import base64, hashlib, hmac\ntbl_key = b"k" * 16\n' + harness + _extract_strdec()
    ns = {}
    exec(compile(full, "<h>", "exec"), ns)
    return ns


def test_valid_entry_decrypts():
    ns = _ns(_make_entry(b"k" * 16, b"config-value"))
    assert ns["str_dec"](0) == "config-value"


def test_tampered_entry_raises_never_empty():
    ns = _ns(_make_entry(b"k" * 16, b"config-value", tamper=True))
    with pytest.raises(Exception) as exc_info:
        ns["str_dec"](0)
    assert type(exc_info.value).__name__ == "_NxTableTampered"


def test_tamper_exception_class_in_template():
    tmpl = _extract_strdec()
    assert "class _NxTableTampered" in tmpl
    assert "except _NxTableTampered" in tmpl  # re-raise before the catch-all


def test_missing_route_still_graceful():
    """A genuinely-absent table index keeps the graceful empty-string path —
    only authentication failure is fatal."""
    # the absent-route early return is preserved
    tmpl = _extract_strdec()
    assert 'if not route: return ""' in tmpl
