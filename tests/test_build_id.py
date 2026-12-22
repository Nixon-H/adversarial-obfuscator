"""Batch-3 build-id salt: per-build BLOB_KEY derivation in the hybrid loader.

Identical payload+key pairs must emit different blobs/loaders per build
(salted effective key ``xor(key, sha256(build_id))``); both decrypt
correctly; a tampered build id fails; a fixed build id is deterministic.
"""
import marshal
import os
import re
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.core.utils import fast_xor_bytes
from obfuscator.key_emit import derive_effective_key

_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))
_PAYLOAD_SRC = "BUILD_ID_E2E = 100 + 23\n"


def _enc_blob():
    marshalled = marshal.dumps(compile(_PAYLOAD_SRC, "<build_id_e2e>", "exec"))
    return fast_xor_bytes(zlib.compress(marshalled), _RAW_KEY)


def _install_key_capture(ns):
    """Capture key material just before the loader zeroizes it (F-5 fix).

    The post-execution BLOB_KEY is intentionally wiped before payload
    execution, so asserting on it after the fact would test zeroization, not
    derivation. The spy records the pre-wipe values and then calls the real
    zeroizer.
    """
    captured = {}
    original = ns["_nx_zeroize_key_material"]

    def _capture():
        for name in ("BLOB_KEY", "_NX_EFF_KEY"):
            value = ns.get(name)
            if value is not None:
                captured[name] = bytes(value)
        return original()

    ns["_nx_zeroize_key_material"] = _capture
    return captured


def _run_loader(src):
    ns = {"__name__": "build_id_loader"}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<build_id_loader>", "exec"), ns)
    captured = _install_key_capture(ns)
    ns["_nx_cfi_mark"]("enter")
    ns["_exec_fallback"]()
    ns["_captured_keys"] = captured
    return ns


def test_same_payload_twice_different_blobs():
    enc = _enc_blob()
    _, _, fb1 = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), build_id="bid-aaa")
    _, _, fb2 = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), build_id="bid-bbb")
    assert fb1 and fb2 and fb1 != fb2


def test_both_decrypt_correctly():
    enc = _enc_blob()
    for bid in ("bid-aaa", "bid-bbb"):
        src, _, _ = generate_hybrid_loader_script(
            dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), build_id=bid,
            identity_gate=False, self_check=False)
        compile(src, "<build_id_loader>", "exec")
        ns = _run_loader(src)
        assert ns.get("BUILD_ID_E2E") == 123, bid
        expected = derive_effective_key(_RAW_KEY, bid)
        assert ns["_captured_keys"]["BLOB_KEY"] == expected, bid
        # F-5: the live key is zeroized before payload execution.
        assert not any(ns.get("BLOB_KEY") or b""), bid
        assert bytes(ns.get("BLOB_KEY") or b"") != expected, bid


def test_tampered_build_id_fails():
    enc = _enc_blob()
    src, _, _ = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), build_id="bid-good",
        identity_gate=False, self_check=False)
    bid = re.search(r'_NX_BUILD_ID = "([^"]+)"', src).group(1)
    tampered = src.replace('"%s"' % bid, '"%s-tampered"' % bid, 1)
    ns = {"__name__": "build_id_tampered"}
    exec(compile((tampered).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<build_id_tampered>", "exec"), ns)
    captured = _install_key_capture(ns)
    import pytest
    with pytest.raises(SystemExit) as exc:
        ns["_nx_cfi_mark"]("enter")
        ns["_exec_fallback"]()
    assert exc.value.code != 0
    # The key really differs from the untampered derivation. The tampered
    # build fails before the zeroizer runs, so fall back to the live value;
    # if it had been wiped, the captured pre-wipe value is used instead.
    observed = captured.get("BLOB_KEY", bytes(ns.get("BLOB_KEY") or b""))
    assert observed and observed != derive_effective_key(_RAW_KEY, "bid-good")


def test_deterministic_with_fixed_build_id():
    enc = _enc_blob()
    kw = dict(build_id="bid-fixed")
    _, _, fb1 = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), **kw)
    _, _, fb2 = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), **kw)
    assert fb1 == fb2


def test_random_build_id_by_default():
    enc = _enc_blob()
    _, _, fb1 = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc), _RAW_KEY.hex())
    _, _, fb2 = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc), _RAW_KEY.hex())
    assert fb1 != fb2  # fresh os.urandom(8) salt per call (overwhelmingly)
