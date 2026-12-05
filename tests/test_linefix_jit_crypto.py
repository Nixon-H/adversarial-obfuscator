"""LA-100 regression pins: JIT template crypto must use the authenticated
container — no repeating-key XOR anywhere in the JIT module."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "jit.rs")).read()


def test_no_repeating_xor_primitive():
    src = _src()
    assert "fn xor_decrypt" not in src, \
        "the repeating-key XOR primitive must not exist in the crate"


def test_template_uses_authenticated_container():
    src = _src()
    idx = src.index("pub fn specialize_template_with_class")
    block = src[idx:idx + 2200]
    assert "decrypt_authenticated_blob" in block
    assert "authentication failed" in block


def test_producer_uses_real_encryption():
    src = _src()
    idx = src.index("fn make_template")
    block = src[idx:idx + 900]
    assert "encrypt_authenticated_blob" in block
    import re
    code = re.sub(r"//[^\n]*", "", block)  # strip comments — match live ops only
    assert "xor_decrypt" not in code
    assert not re.search(r"\^= *key", code), \
        "test producer must not use the XOR format"
