"""HWID-lock integration: build-time lock_payload <-> loader inline-unlock roundtrip.

The loader template (obfuscator/core/pipeline.py::generate_hybrid_loader_script)
embeds a stdlib-only ``_nx_hwid_unlock`` (PBKDF2-HMAC-SHA256 + SHA-256-CTR
stream, mirroring obfuscator/hwid_lock.py). The runtime HWID is the composite
``node|mac|machine-id|platform`` fingerprint — identical to
``obfuscator.trial_bind.fallback_fingerprint()`` — so ``--hwid`` must equal that
string (this is what the documented operator workflow passes). Wrong host or
tampered data raises ValueError.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from obfuscator.hwid_lock import lock_payload


def _extract_emitted_nodes(loader_src, assign_names, func_names, filename):
    """Execute exactly selected emitted AST nodes and nothing else.

    LA-1334/LA-1374: loader-tail execution was not a narrow extraction -- it
    ran gates, payload bootstrap and process-global side effects unrelated to
    the function under test.  AST extraction preserves the emitted function
    text's semantics while keeping the test process isolated.
    """
    import ast
    tree = ast.parse(loader_src, filename=filename)
    selected = []
    seen_assigns = set()
    seen_funcs = set()
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            names = {t.id for t in targets if isinstance(t, ast.Name)}
            if names & assign_names:
                selected.append(node)
                seen_assigns |= names & assign_names
        elif isinstance(node, ast.FunctionDef) and node.name in func_names:
            selected.append(node)
            seen_funcs.add(node.name)
    assert seen_assigns == set(assign_names), seen_assigns
    assert seen_funcs == set(func_names), seen_funcs
    assert len(selected) == len(assign_names) + len(func_names), (
        "narrow loader extraction pulled unexpected nodes")
    module = ast.Module(body=selected, type_ignores=[])
    ast.fix_missing_locations(module)
    ns = {"__name__": "hwid_unlock_test"}
    exec(compile(module, filename, "exec"), ns)
    assert "_nx_fork_guard" not in ns
    return ns


def _extract_unlock(loader_src):
    ns = _extract_emitted_nodes(
        loader_src,
        {"_NX_HWID_LOCK", "_NX_HWID_STATIC"},
        {"_nx_hwid_mac", "_nx_hwid_dynamic", "_nx_hwid_unlock"},
        "<hwid_unlock>",
    )
    assert callable(ns["_nx_hwid_unlock"])
    return ns["_nx_hwid_unlock"]


def _extract_xor_decrypt(loader_src):
    ns = _extract_emitted_nodes(
        loader_src, set(), {"_xor_decrypt"}, "<nxs1_xor_decrypt>",
    )
    assert callable(ns["_xor_decrypt"])
    return ns["_xor_decrypt"]


def _hwid():
    """What the emitted loader derives: the composite fallback fingerprint.

    The loader's ``_nx_hwid_dynamic()`` collects
    ``node|mac|machine-id|platform`` byte-identically to
    ``fallback_fingerprint()`` — the MAC component comes from
    /sys/class/net/*/address rather than uuid.getnode() (which can shell
    out to ip/ifconfig/arp and blocks inside the threaded loader).
    """
    from obfuscator.trial_bind import fallback_fingerprint
    return fallback_fingerprint()


def test_inline_unlock_roundtrip_same_host():
    hwid = _hwid()
    payload = b"marshal-payload-bytes\x00\x01\x02"
    pack = lock_payload(payload, hwid)
    blob = json.dumps(pack, sort_keys=True).encode("utf-8")

    loader_src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    assert "_NX_HWID_LOCK = 'ENABLED'" in loader_src
    unlock = _extract_unlock(loader_src)
    assert unlock(blob) == payload


def test_inline_unlock_disabled_is_passthrough():
    loader_src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
    )
    assert "_NX_HWID_LOCK = 'DISABLED'" in loader_src
    unlock = _extract_unlock(loader_src)
    assert unlock(b"raw-bytes") == b"raw-bytes"


def test_inline_unlock_wrong_hwid_raises():
    other_hwid = "not-" + _hwid()
    real_pack = lock_payload(b"secret", other_hwid)
    blob = json.dumps(real_pack, sort_keys=True).encode("utf-8")
    loader_src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    unlock = _extract_unlock(loader_src)
    with pytest.raises(ValueError):
        unlock(blob)


def test_inline_unlock_tampered_raises():
    hwid = _hwid()
    pack = lock_payload(b"secret-data", hwid)
    pack["data"] = ("00" if pack["data"][:2] != "00" else "ff") + pack["data"][2:]
    blob = json.dumps(pack, sort_keys=True).encode("utf-8")
    loader_src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    unlock = _extract_unlock(loader_src)
    with pytest.raises(ValueError):
        unlock(blob)


def test_inline_unlock_matches_reference_unlock():
    """Cross-check inline unlock against hwid_lock.unlock_payload."""
    from obfuscator.hwid_lock import unlock_payload

    hwid = _hwid()
    payload = b"\x00\xff binary \x01 payload"
    pack = lock_payload(payload, hwid)
    blob = json.dumps(pack, sort_keys=True).encode("utf-8")
    loader_src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    unlock = _extract_unlock(loader_src)
    assert unlock(blob) == unlock_payload(pack, hwid) == payload


def _decrypt_emitted_blob(packed_b64, key_hex, loader_src, build_id="testbuild01"):
    """Open a packed blob with the exact emitted loader decrypt function.

    LA-1374: the old helper was a hand-written mirror of NXS1.  Agreement with
    that copy proved nothing when either the build-time packing or the shipped
    loader drifted.  The key derivation remains the production build-time API;
    the envelope opening below is the loader's own emitted ``_xor_decrypt``.
    """
    import base64 as _b64
    from obfuscator.key_emit import derive_effective_key
    raw_key = bytes.fromhex(key_hex)
    eff = derive_effective_key(raw_key, build_id, "")
    data = _b64.b64decode(packed_b64, validate=True)
    assert data[:4] == b"NXS1", "packed blob is not the NXS1 envelope"
    return _extract_xor_decrypt(loader_src)(data, eff)


def test_native_blob_hwid_wrapped_when_lock_enabled():
    """Round-3/4 benchmark finding: the hwid lock used to gate only the
    Python fallback, so the artefact as shipped ran on any host through the
    native path. The native module image must now be hwid-sealed inside the
    envelope exactly like the fallback blob."""
    hwid = _hwid()
    elf = b"\x7fELF" + b"\x02\x01\x01\x00" + bytes(range(64))
    key_hex = "11" * 32
    blobs = {"windows": "", "linux": __import__("base64").b64encode(elf).decode(), "darwin": ""}
    loader_src, packed, _fb = generate_hybrid_loader_script(
        blobs, b"", key_hex, hwid=hwid, hwid_lock=True, build_id="testbuild01",
    )
    assert packed["linux"], "native blob missing from packed output"
    inner = _decrypt_emitted_blob(packed["linux"], key_hex, loader_src)
    # The decrypted content must NOT be the raw module image: it is a hwid
    # lock pack that only the matching fingerprint opens.
    assert not inner.startswith(b"\x7fELF"), "native blob shipped unwrapped"
    pack = json.loads(inner.decode("utf-8"))
    assert set(("salt", "nonce", "data", "mac")) <= set(pack)
    loader_unlock = _extract_unlock(loader_src)
    assert loader_unlock(inner) == elf


def test_native_blob_unlock_fails_for_wrong_host():
    hwid = _hwid()
    elf = b"\x7fELF" + bytes(range(64))
    key_hex = "22" * 32
    blobs = {"windows": "", "linux": __import__("base64").b64encode(elf).decode(), "darwin": ""}
    loader_src, packed, _fb = generate_hybrid_loader_script(
        blobs, b"", key_hex, hwid=hwid, hwid_lock=True, build_id="testbuild01",
    )
    inner = _decrypt_emitted_blob(packed["linux"], key_hex, loader_src)
    loader_unlock = _extract_unlock(loader_src)
    pack = json.loads(inner.decode("utf-8"))
    # The pack itself is well-formed, but the wrong fingerprint cannot open it.
    from obfuscator.hwid_lock import unlock_payload
    with pytest.raises(ValueError):
        unlock_payload(pack, "wronghost|" + hwid)
    # The loader's own helper, deriving THIS host's fingerprint, opens it --
    # matching the build-time fingerprint used above.
    assert loader_unlock(inner) == elf


def test_native_blob_unwrapped_when_lock_disabled():
    elf = b"\x7fELF" + bytes(range(64))
    key_hex = "33" * 32
    blobs = {"windows": "", "linux": __import__("base64").b64encode(elf).decode(), "darwin": ""}
    _loader_src, packed, _fb = generate_hybrid_loader_script(
        blobs, b"", key_hex, hwid_lock=False, build_id="testbuild01",
    )
    inner = _decrypt_emitted_blob(packed["linux"], key_hex, _loader_src)
    assert inner == elf, "disabled path must remain byte-identical"


def test_loader_native_path_invokes_hwid_unwrap():
    loader_src, _p, _fb = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "00" * 32,
        hwid_lock=True,
    )
    # Native loading now decrypts once into one mutable buffer and unwraps
    # that buffer once.  Pin the single-copy architecture explicitly: an
    # immutable bytes round-trip here would recreate the old double-copy
    # plaintext exposure.
    assert "_plain = _xor_decrypt(_cand, _NX_EFF_KEY)" in loader_src
    assert "_plain = _nx_hwid_unlock(_plain)" in loader_src
    assert "_nx_hwid_unlock(bytes(" not in loader_src
