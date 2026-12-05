"""LA-123 regression pins: customer_salt interpolated into generated Python
must be validated exactly like build_id."""
import sys, os, base64
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_emit_validates_salt():
    import obfuscator.key_emit as ke
    s0 = base64.b64encode(b"A" * 32).decode()
    s1 = base64.b64encode(b"B" * 32).decode()
    for bad in ['x";import os#', 'x"\\', 'x"\ny=1', 'x"\ry=1']:
        try:
            ke.emit_key_loader(s0, s1, "b1", "KEY", customer_salt=bad)
            raise AssertionError(f"injection salt accepted: {bad!r}")
        except ValueError:
            pass


def test_valid_salt_still_emits():
    import obfuscator.key_emit as ke
    s0 = base64.b64encode(b"A" * 32).decode()
    s1 = base64.b64encode(b"B" * 32).decode()
    out = ke.emit_key_loader(s0, s1, "b1", "KEY", customer_salt="corp-salt")
    assert '_NX_CUSTOMER_SALT = "corp-salt"' in out


def test_validation_in_emit_function():
    src = open(os.path.join(REPO, "obfuscator", "key_emit.py")).read()
    idx = src.index("def emit_key_loader")
    body = src[idx:idx + 3200]
    assert "customer_salt contains unsafe characters" in body
