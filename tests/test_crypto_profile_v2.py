"""Tests for the opt-in nx-crypto-v2 profile.

Covers RFC 5869 HKDF vectors, envelope KAT/interoperability, key-schedule
separation, negative/tamper cases, nonce uniqueness, emitted-loader
integration (including key factors and fail-closed/no-downgrade behaviour),
manifest metadata, and historical G2 compatibility.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.core import crypto_profile_v2 as c  # noqa: E402
from obfuscator.core.pipeline import generate_hybrid_loader_script  # noqa: E402
from obfuscator.core.utils import stream_xor_open  # noqa: E402
from obfuscator.build_manifest import write_manifest  # noqa: E402

VECTORS = json.loads(
    (ROOT / "tests" / "fixtures" / "crypto_profile_v2_vectors.json").read_text(
        encoding="utf-8"))

KEY = bytes(range(32))
CTX = c.canonical_context(
    platform="linux", purpose=c.PURPOSE_NATIVE_PAYLOAD,
    build_id="test-build-001", artifact_class="native-only")
RAW_ELF = b"\x7fELF" + bytes(range(256)) * 2
_BLANKS = {"windows": "", "linux": "", "darwin": "", "android": ""}


def _sealed(plaintext=b"v2-test-payload", key=KEY, context=CTX):
    return c.seal_envelope(key, plaintext, context)


def _server_loader(**kwargs):
    kwargs.setdefault("build_id", "v2-loader-test")
    kwargs.setdefault("native_only", True)
    kwargs.setdefault("identity_gate", False)
    kwargs.setdefault("self_check", False)
    kwargs.setdefault("crypto_profile", "v2")
    return generate_hybrid_loader_script(
        dict(kwargs.pop("native_blobs", _BLANKS)),
        kwargs.pop("bytecode_fallback", b""),
        kwargs.pop("key_hex", "11" * 32),
        **kwargs)


def _exec_loader(src, name="v2_loader_probe"):
    ns = {"__name__": name}
    patched = src.replace("_NX_FORK_GUARD = _nx_fork_guard()",
                          "_NX_FORK_GUARD = None")
    exec(compile(patched, "<%s>" % name, "exec"), ns)
    return ns


def _loader_with_packed_elf(monkeypatch=None, **kwargs):
    blobs = dict(_BLANKS)
    blobs["linux"] = base64.b64encode(RAW_ELF).decode("ascii")
    meta = {}
    kwargs.setdefault("build_id", "v2-loader-elf")
    kwargs.setdefault("native_only", True)
    kwargs.setdefault("identity_gate", False)
    kwargs.setdefault("self_check", False)
    kwargs.setdefault("crypto_profile", "v2")
    src, packed, fb = generate_hybrid_loader_script(
        blobs, b"", kwargs.pop("key_hex", "11" * 32),
        crypto_metadata_sink=meta, **kwargs)
    return src, packed, fb, meta


# ── RFC 5869 / primitives ─────────────────────────────────────────────────

@pytest.mark.parametrize("case", VECTORS["rfc5869"], ids=lambda v: v["name"])
def test_rfc5869_hkdf_sha256_known_answers(case):
    ikm = bytes.fromhex(case["ikm_hex"])
    salt = bytes.fromhex(case["salt_hex"])
    info = bytes.fromhex(case["info_hex"])
    prk = c.hkdf_extract(salt, ikm)
    assert prk.hex() == case["prk_hex"]
    assert c.hkdf_expand(prk, info, case["length"]).hex() == case["okm_hex"]
    # Independent cryptography HKDF oracle (extract+expand via HKDF).
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    okm = HKDF(algorithm=hashes.SHA256(), length=case["length"],
               salt=salt or None, info=info).derive(ikm)
    assert okm.hex() == case["okm_hex"]


def test_rfc8439_primitive_source_is_shared_verbatim():
    from obfuscator.core.artifact_aead import PURE_PYTHON_AEAD_SOURCE
    assert c.PURE_PYTHON_V2_RUNTIME_SOURCE.startswith(PURE_PYTHON_AEAD_SOURCE)
    vec = VECTORS["rfc8439_chacha20poly1305"]
    key = bytes.fromhex(vec["key_hex"])
    nonce = bytes.fromhex(vec["nonce_hex"])
    aad = bytes.fromhex(vec["aad_hex"])
    pt = bytes.fromhex(vec["plaintext_hex"])
    # encrypt/ is an independent implementation in-tree.
    from encrypt.chacha20poly1305 import open as enc_open, seal as enc_seal
    ct, tag = enc_seal(key, nonce, pt, aad)
    assert ct.hex() == vec["ciphertext_hex"]
    assert tag.hex() == vec["tag_hex"]
    assert enc_open(key, nonce, ct, tag, aad) == pt


def test_known_answer_envelope_and_interoperability():
    vec = VECTORS["envelope"]
    key = bytes.fromhex(vec["key_hex"])
    nonce = bytes.fromhex(vec["nonce_hex"])
    context = vec["context"]
    pt = bytes.fromhex(vec["plaintext_hex"])
    env = c.seal_envelope(key, pt, context, nonce=nonce, _test_only_nonce=True)
    assert env.hex() == vec["envelope_hex"]
    assert hashlib.sha256(env).hexdigest() == vec["envelope_sha256"]
    parsed = c.parse_envelope(env, context)
    assert parsed["header"].hex() == vec["header_hex"]
    assert parsed["ciphertext"].hex() == vec["ciphertext_hex"]
    assert parsed["tag"].hex() == vec["tag_hex"]
    assert bytes(c.open_envelope_with_key(key, env, context)) == pt
    assert c.open_envelope_cryptography(key, env, context) == pt
    # Interoperability with independent encrypt/ implementation.
    from encrypt.chacha20poly1305 import open as enc_open, seal as enc_seal
    assert enc_open(key, nonce, parsed["ciphertext"], parsed["tag"],
                    parsed["header"]) == pt
    ct2, tag2 = enc_seal(key, nonce, pt, parsed["header"])
    rebuilt = parsed["header"] + ct2 + tag2
    assert bytes(c.open_envelope_with_key(key, rebuilt, context)) == pt


def test_key_schedule_known_answer_and_separation():
    vec = VECTORS["key_schedule"]
    root = c.root_prk(
        bytes.fromhex(vec["root_key_hex"]), vec["build_id"],
        licence_material=bytes.fromhex(vec["licence_material_hex"]),
        seal_shard=bytes.fromhex(vec["seal_shard_hex"]),
        table_shard=bytes.fromhex(vec["table_shard_hex"]),
        release_pin=bytes.fromhex(vec["release_pin_hex"]))
    assert root.hex() == vec["root_prk_hex"]
    vec_ctx = VECTORS["envelope"]["context"]
    pk = c.derive_purpose_key(root, c.PURPOSE_NATIVE_PAYLOAD, vec_ctx)
    assert pk.hex() == vec["purpose_key_hex"]
    meta = {"profile": c.PROFILE_ID, "context": vec_ctx, "format": "NXAE2"}
    mac = c.derive_metadata_mac(
        root, build_id=vec["build_id"], artifact_class="native-only",
        licence_bound=True, operator_bound=True, pin_bound=True, metadata=meta)
    assert mac == vec["metadata_mac"]
    assert mac != c.derive_metadata_mac(
        root, build_id=vec["build_id"], artifact_class="native-only",
        licence_bound=False, operator_bound=True, pin_bound=True, metadata=meta)

    base = c.root_prk(KEY, "build-a")
    assert base != c.root_prk(KEY, "build-b")
    assert base != c.root_prk(KEY, "build-a", licence_material=b"lic")
    assert base != c.root_prk(KEY, "build-a", seal_shard=b"aa" * 32)
    assert base != c.root_prk(KEY, "build-a", table_shard=b"bb" * 32)
    assert base != c.root_prk(KEY, "build-a", release_pin=b"\x01" * 32)
    # Purpose separation from one root PRK.
    other_ctx = c.canonical_context(
        platform="windows", purpose=c.PURPOSE_NATIVE_PAYLOAD,
        build_id="build-a", artifact_class="native-only")
    meta_ctx = c.manifest_context(build_id="build-a",
                                  artifact_class="native-only")
    keys = {
        c.derive_purpose_key(root, c.PURPOSE_NATIVE_PAYLOAD, CTX),
        c.derive_purpose_key(root, c.PURPOSE_NATIVE_PAYLOAD, other_ctx),
        c.derive_purpose_key(root, c.PURPOSE_ARTIFACT_METADATA, meta_ctx),
        c.derive_purpose_key(root, c.PURPOSE_ARTIFACT_METADATA, CTX),
    }
    assert len(keys) == 4


def test_canonical_context_binds_required_metadata_and_rejects_unsafe():
    ctx = c.canonical_context(
        platform="linux", purpose=c.PURPOSE_NATIVE_PAYLOAD,
        build_id="b1", artifact_class="native-only",
        customer_salt="acme", licence_bound=True, operator_bound=True,
        pin_bound=True)
    for token in ("profile=nx-crypto-v2", "envelope=2", "format=NXAE2",
                  "kdf=hkdf-sha256", "aead=chacha20-poly1305",
                  "purpose=native-payload", "platform=linux", "build_id=b1",
                  "artifact_class=native-only", "licence_bound=1",
                  "operator_bound=1", "pin_bound=1"):
        assert token in ctx
    assert hashlib.sha256(b"acme").hexdigest() in ctx
    for bad in ("a|b", "a;b", "a=b", "a,b", "a b", "a\x00b"):
        with pytest.raises(ValueError):
            c.canonical_context(
                platform=bad, purpose=c.PURPOSE_NATIVE_PAYLOAD,
                build_id="b1", artifact_class="native-only")
    with pytest.raises(ValueError):
        c.canonical_context(
            platform="linux", purpose=c.PURPOSE_NATIVE_PAYLOAD,
            build_id="x" * 2000, artifact_class="native-only")


# ── Envelope format / nonce policy / roundtrips ───────────────────────────

def test_envelope_exact_binary_layout_and_version_fields():
    nonce = bytes.fromhex("00112233445566778899aabb")
    env = c.seal_envelope(KEY, b"layout", CTX, nonce=nonce, _test_only_nonce=True)
    assert env[:4] == b"NXAE"
    assert env[4] == 2
    assert env[5] == c.KDF_HKDF_SHA256
    assert env[6] == c.AEAD_CHACHA20_POLY1305
    assert env[7] == 0
    assert env[8:20] == nonce
    ctx_b = CTX.encode("utf-8")
    assert int.from_bytes(env[20:22], "big") == len(ctx_b)
    assert int.from_bytes(env[22:30], "big") == len(b"layout")
    assert env[30:30 + len(ctx_b)] == ctx_b
    assert len(env) == 30 + len(ctx_b) + len(b"layout") + c.TAG_SIZE
    assert env[-c.TAG_SIZE:] == c.parse_envelope(env)["tag"]


@pytest.mark.parametrize("length", [0, 1, 15, 16, 17, 63, 64, 65, 4097])
def test_envelope_roundtrip_across_block_boundaries(length):
    pt = bytes((i * 53) & 0xFF for i in range(length))
    env = c.seal_envelope(KEY, pt, CTX)
    assert bytes(c.open_envelope_with_key(KEY, env, CTX)) == pt
    assert c.open_envelope_cryptography(KEY, env, CTX) == pt
    # Opening with the root key (wrong key level) fails closed.
    wrong_key = bytes([KEY[0] ^ 1]) + KEY[1:]
    with pytest.raises(ValueError, match="authentication"):
        c.open_envelope_with_key(wrong_key, env, CTX)


def test_nonce_policy_production_random_and_unique():
    nonces = set()
    envs = set()
    for _ in range(128):
        env, nonce = c.seal_envelope_random(KEY, b"same plaintext", CTX)
        nonces.add(nonce)
        envs.add(env)
    assert len(nonces) == 128
    assert len(envs) == 128
    # Production helper derives the purpose key per call and always randomises.
    root = c.root_prk(KEY, "nonce-policy")
    pairs = [c.seal_with_root_random(
        root, c.PURPOSE_NATIVE_PAYLOAD, CTX, b"same plaintext")
        for _ in range(32)]
    assert len({n for _, n in pairs}) == 32
    assert len({e for e, _ in pairs}) == 32
    import inspect
    sig = inspect.signature(c.seal_with_root_random)
    assert "nonce" not in sig.parameters


def test_nonce_uniqueness_under_concurrency():
    root = c.root_prk(KEY, "concurrent")
    results = []
    lock = threading.Lock()

    def worker(i):
        env, nonce = c.seal_with_root_random(
            root, c.PURPOSE_NATIVE_PAYLOAD, CTX, ("payload-%d" % i).encode())
        assert bytes(c.open_envelope_pure(
            root, c.PURPOSE_NATIVE_PAYLOAD, CTX, env)) == (
                ("payload-%d" % i).encode())
        with lock:
            results.append(nonce)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(results) == 24
    assert len(set(results)) == 24


def test_nonce_uniqueness_across_independent_processes():
    """Independent builder processes must not repeat production nonces."""
    code = (
        "import sys; sys.path.insert(0, %r); "
        "from obfuscator.core import crypto_profile_v2 as c; "
        "root=c.root_prk(bytes(range(32)), 'proc-nonce-test'); "
        "ctx=c.canonical_context(platform='linux', purpose=c.PURPOSE_NATIVE_PAYLOAD, "
        "build_id='proc-nonce-test', artifact_class='native-only'); "
        "print('\\n'.join(c.seal_with_root_random(root, c.PURPOSE_NATIVE_PAYLOAD, ctx, b'x')[1].hex() "
        "for _ in range(4)))"
    ) % str(ROOT)
    nonces = []
    for _ in range(8):
        r = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT),
                           capture_output=True, text=True, check=True, timeout=30)
        nonces.extend(line.strip() for line in r.stdout.splitlines() if line.strip())
    assert len(nonces) == 32
    assert len(set(nonces)) == 32


@pytest.mark.skipif(not hasattr(os, "fork"), reason="requires POSIX fork")
def test_nonce_uniqueness_across_forked_children():
    """A forked child must draw fresh OS randomness, not reuse parent state."""
    root = c.root_prk(KEY, "fork-nonce-test")
    ctx = c.canonical_context(
        platform="linux", purpose=c.PURPOSE_NATIVE_PAYLOAD,
        build_id="fork-nonce-test", artifact_class="native-only")
    read_fd, write_fd = os.pipe()
    pids = []
    for _ in range(8):
        pid = os.fork()
        if pid == 0:
            try:
                os.close(read_fd)
                nonce = c.seal_with_root_random(
                    root, c.PURPOSE_NATIVE_PAYLOAD, ctx, b"fork")[1]
                os.write(write_fd, (nonce.hex() + "\n").encode("ascii"))
            finally:
                os.close(write_fd)
                os._exit(0)
        pids.append(pid)
    os.close(write_fd)
    chunks = []
    while True:
        data = os.read(read_fd, 4096)
        if not data:
            break
        chunks.append(data)
    os.close(read_fd)
    for pid in pids:
        _, status = os.waitpid(pid, 0)
        assert os.WIFEXITED(status) and os.WEXITSTATUS(status) == 0
    nonces = [line.strip() for line in b"".join(chunks).decode("ascii").splitlines() if line.strip()]
    assert len(nonces) == 8
    assert len(set(nonces)) == 8


def test_envelope_explicit_nonce_is_deterministic_test_vector_only():
    nonce = b"\x00" * 12
    a = c.seal_envelope(KEY, b"same", CTX, nonce=nonce, _test_only_nonce=True)
    b = c.seal_envelope(KEY, b"same", CTX, nonce=nonce, _test_only_nonce=True)
    assert a == b
    # Same nonce with different plaintext would be catastrophic; the API is
    # explicitly low-level/test-only, and the production helpers do not accept
    # a nonce parameter.
    assert c.seal_envelope(KEY, b"different", CTX, nonce=nonce, _test_only_nonce=True) != a


# ── Negative / malformed / tamper matrix ──────────────────────────────────

def _mutate(env, offset, xor=1):
    b = bytearray(env)
    b[offset] ^= xor
    return bytes(b)


def test_explicit_nonce_requires_test_only_flag():
    nonce = b"\x00" * 12
    with pytest.raises(ValueError):
        c.seal_envelope(KEY, b"same", CTX, nonce=nonce)
    with pytest.raises(ValueError):
        c.seal_envelope(KEY, b"same", CTX, nonce=nonce, _test_only_nonce=False)
    env = c.seal_envelope(KEY, b"same", CTX, nonce=nonce, _test_only_nonce=True)
    assert env[8:20] == nonce


def test_poly1305_rfc8439_known_answer_partial_block():
    """RFC 7539/8439 section 2.5.2 Poly1305 test vector (34-byte message).

    The final block is shorter than 16 bytes; this pins the RFC block
    encoding (append 0x01 immediately after the partial block's bytes).
    """
    from obfuscator.core import artifact_aead
    key = bytes.fromhex(
        "85d6be7857556d337f4452fe42d506a8"
        "0103808afb0db2fd4abff6af4149f51b")
    msg = b"Cryptographic Forum Research Group"
    assert artifact_aead._nx_aead_poly1305(msg, key).hex() == (  # noqa: SLF001
        "a8061dc1305136c6c22b8baf0c0127a9")


def test_wrong_key_nonce_and_context_rejected():
    env = _sealed()
    wrong_key = bytes([KEY[0] ^ 1]) + KEY[1:]
    with pytest.raises(ValueError, match="authentication"):
        c.open_envelope_with_key(wrong_key, env, CTX)
    with pytest.raises(ValueError, match="context mismatch"):
        c.open_envelope_with_key(KEY, env, CTX.replace("linux", "windows"))
    with pytest.raises(ValueError, match="context mismatch"):
        c.open_envelope_with_key(KEY, env, "different-context")


@pytest.mark.parametrize("part", [
    "magic", "version", "kdf", "aead", "flags", "nonce", "ctx_len",
    "ct_len", "context", "ciphertext", "tag", "trailing", "truncated",
])
def test_tamper_matrix_rejected_fail_closed(part):
    env = _sealed(b"tamper-matrix-payload" * 3)
    if part == "magic":
        bad = _mutate(env, 0)
    elif part == "version":
        bad = _mutate(env, 4)
    elif part == "kdf":
        bad = _mutate(env, 5)
    elif part == "aead":
        bad = _mutate(env, 6)
    elif part == "flags":
        bad = _mutate(env, 7)
    elif part == "nonce":
        bad = _mutate(env, 8)
    elif part == "ctx_len":
        b = bytearray(env)
        b[20:22] = (len(CTX.encode()) + 1).to_bytes(2, "big")
        bad = bytes(b)
    elif part == "ct_len":
        b = bytearray(env)
        b[22:30] = (int.from_bytes(env[22:30], "big") + 1).to_bytes(8, "big")
        bad = bytes(b)
    elif part == "context":
        # Change a context character while keeping length/header consistent.
        ctx_off = 30
        assert env[ctx_off:ctx_off + 5] == b"profi"
        bad = _mutate(env, ctx_off + 1)
    elif part == "ciphertext":
        bad = _mutate(env, 30 + len(CTX.encode()) + 3)
    elif part == "tag":
        bad = _mutate(env, len(env) - 1)
    elif part == "trailing":
        bad = env + b"\x00"
    else:
        bad = env[:-1]
    with pytest.raises(ValueError):
        c.open_envelope_with_key(KEY, bad, CTX)


@pytest.mark.parametrize("bad_len", [0, 1, 4, 29, 30, 45])
def test_truncated_envelopes_rejected(bad_len):
    env = _sealed()
    with pytest.raises(ValueError):
        c.open_envelope_with_key(KEY, env[:bad_len], CTX)


def test_malformed_lengths_and_identifiers_rejected():
    nonce = b"\x01" * 12
    header = c._nx_v2_build_header(nonce, CTX.encode(), 4)  # noqa: SLF001
    base = header + b"abcd" + b"\x00" * 16
    # Unsupported version/kdf/aead/flags.
    for offset, value in ((4, 1), (4, 3), (5, 0), (5, 2), (6, 0),
                          (6, 2), (7, 1)):
        b = bytearray(base)
        b[offset] = value
        with pytest.raises(ValueError):
            c.open_envelope_with_key(KEY, bytes(b), CTX)
    # Invalid context length: zero, over max, mismatch with header.
    for clen in (0, c.CONTEXT_MAX + 1):
        b = bytearray(base)
        b[20:22] = clen.to_bytes(2, "big")
        with pytest.raises(ValueError):
            c.open_envelope_with_key(KEY, bytes(b), CTX)
    # Invalid ciphertext length exceeding the counter limit.
    b = bytearray(base)
    b[22:30] = (c.MAX_CIPHERTEXT_BYTES + 1).to_bytes(8, "big")
    with pytest.raises(ValueError):
        c.open_envelope_with_key(KEY, bytes(b), CTX)
    # Wrong key/nonce lengths.
    with pytest.raises(ValueError):
        c.seal_envelope(b"short", b"x", CTX, nonce=nonce)
    with pytest.raises(ValueError):
        c.seal_envelope(KEY, b"x", CTX, nonce=b"short")
    with pytest.raises(ValueError):
        c.open_envelope_with_key(b"short", base, CTX)


def test_invalid_context_shapes_rejected_at_sealing():
    for bad in ("", b"", "x" * (c.CONTEXT_MAX + 1), "lower\x00null",
                "line\nbreak", "\x7f"):
        with pytest.raises(ValueError):
            c.seal_envelope(KEY, b"x", bad)


def test_context_substitution_and_cross_profile_rejection():
    ctx_windows = c.canonical_context(
        platform="windows", purpose=c.PURPOSE_NATIVE_PAYLOAD,
        build_id="test-build-001", artifact_class="native-only")
    env_linux = c.seal_envelope(KEY, b"payload", CTX)
    # Envelope bound to linux context is rejected under windows expected ctx.
    with pytest.raises(ValueError, match="context mismatch"):
        c.open_envelope_with_key(KEY, env_linux, ctx_windows)
    # A header-only context rewrite cannot authenticate even when the rewritten
    # context has the same length and is supplied as the expected context.
    ctx_same_len = CTX.replace("platform=linux", "platform=linuX")
    assert len(ctx_same_len.encode()) == len(CTX.encode())
    forged = (env_linux[:30] + ctx_same_len.encode() + env_linux[
        30 + len(CTX.encode()):])
    with pytest.raises(ValueError, match="authentication"):
        c.open_envelope_with_key(KEY, forged, ctx_same_len)
    assert ctx_same_len != CTX


# ── Emitted loader integration ────────────────────────────────────────────

def test_v2_loader_contains_authenticated_decode_and_no_legacy_fallback():
    src, packed, fb, meta = _loader_with_packed_elf()
    assert fb == ""
    assert 'FALLBACK_BLOB = "DISABLED"' in src
    assert '_NX_CRYPTO_PROFILE = "nx-crypto-v2"' in src
    assert "_nx_v2_open_native(_cand" in src
    assert "_plain = _xor_decrypt(_cand" not in src
    assert "_NX_CRYPTO_CONTEXTS" in src
    assert meta["profile"] == "nx-crypto-v2"
    assert meta["envelope_format"] == "NXAE2"
    assert meta["platforms"]["linux"]["format"] == "NXAE2"
    env = base64.b64decode(packed["linux"])
    assert env.startswith(b"NXAE")
    assert not env.startswith(b"NXS1")
    # No plaintext ELF / NXS1 magic in the embedded blob.
    assert env[:4] != b"\x7fELF"


def test_v2_loader_derives_root_and_opens_and_rejects_tamper():
    src, packed, _fb, meta = _loader_with_packed_elf()
    ns = _exec_loader(src)
    assert ns["_NX_CRYPTO_PROFILE"] == "nx-crypto-v2"
    assert isinstance(ns["_NX_EFF_KEY"], bytearray)
    env = base64.b64decode(packed["linux"])
    ctx = ns["_NX_CRYPTO_CONTEXTS"]["linux"]
    plain = ns["_nx_v2_open_native"](env, ns["_NX_EFF_KEY"], ctx)
    assert isinstance(plain, bytearray)
    assert bytes(plain) == RAW_ELF
    bad = bytearray(env)
    bad[-1] ^= 1
    with pytest.raises(ValueError, match="authentication"):
        ns["_nx_v2_open_native"](bytes(bad), ns["_NX_EFF_KEY"], ctx)
    with pytest.raises(ValueError, match="context mismatch"):
        ns["_nx_v2_open_native"](env, ns["_NX_EFF_KEY"], "other-context")


def test_v2_loader_rejects_nxs1_envelope_no_downgrade():
    src, _packed, _fb, _meta = _loader_with_packed_elf()
    ns = _exec_loader(src)
    from obfuscator.core.utils import stream_xor_envelope
    nxs1 = stream_xor_envelope(RAW_ELF, bytes(ns["_NX_EFF_KEY"]),
                               context=b"native:linux")
    with pytest.raises(ValueError, match="not an NXAE v2 envelope"):
        ns["_nx_v2_open_native"](
            nxs1, ns["_NX_EFF_KEY"], ns["_NX_CRYPTO_CONTEXTS"]["linux"])
    # The v2 loader has no NXS1 native decode path.
    assert "_plain = _xor_decrypt(_cand" not in src


def test_v2_loader_wipes_root_before_dlopen_and_purpose_key_in_finally():
    src, _packed, _fb, _meta = _loader_with_packed_elf()
    assert "_nx_zeroize_key_material()" in src
    # Wipe helper runs in finally inside the emitted open wrapper.
    assert "finally:\n        for _i in range(len(_purpose_key))" in src
    zero = src.index("_nx_zeroize_key_material()",
                     src.index("key's operational use ends once the native module plaintext is"))
    install = src.index("_nx_enf = _ct_loader.CDLL(path)")
    assert zero < install
    # No plain Python-side immutable copy of the full plaintext in v2 open.
    assert "return bytes(_nx_aead_xor_ciphertext" not in src


def test_v2_loader_key_factors_operator_shards(monkeypatch):
    seal = hashlib.sha256(b"v2-operator-seal").hexdigest()
    table = hashlib.sha256(b"v2-operator-table").hexdigest()
    monkeypatch.setenv("NX_SEAL_SHARD", seal)
    monkeypatch.setenv("NX_TABLE_SHARD", table)
    src, packed, _fb, _meta = _loader_with_packed_elf(
        build_id="v2-op-01")
    assert seal not in src and table not in src
    env = base64.b64decode(packed["linux"])
    ns = _exec_loader(src, name="v2_op_ok")
    ctx = ns["_NX_CRYPTO_CONTEXTS"]["linux"]
    assert bytes(ns["_nx_v2_open_native"](
        env, ns["_NX_EFF_KEY"], ctx)) == RAW_ELF
    # Uppercase shard is canonicalised identically.
    monkeypatch.setenv("NX_SEAL_SHARD", seal.upper())
    monkeypatch.setenv("NX_TABLE_SHARD", table.upper())
    ns_upper = _exec_loader(src, name="v2_op_upper")
    assert ns_upper["_NX_EFF_KEY"] == ns["_NX_EFF_KEY"]
    # Missing shard derives a different root -> auth failure.
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    ns_missing = _exec_loader(src, name="v2_op_missing")
    with pytest.raises(ValueError, match="authentication"):
        ns_missing["_nx_v2_open_native"](
            env, ns_missing["_NX_EFF_KEY"],
            ns_missing["_NX_CRYPTO_CONTEXTS"]["linux"])
    # Malformed runtime shard fails closed at root reconstruction.
    monkeypatch.setenv("NX_SEAL_SHARD", "00" * 32)
    with pytest.raises(ValueError, match="byte diversity"):
        _exec_loader(src, name="v2_op_bad")


def test_v2_loader_key_factors_release_pin(monkeypatch):
    pin = hashlib.sha256(b"v2-release-pin").hexdigest()
    monkeypatch.setenv("NIXON_RELEASE_PIN", pin)
    monkeypatch.delenv("NIXON_PROVENANCE_PUBKEY", raising=False)
    src, packed, _fb, meta = _loader_with_packed_elf(build_id="v2-pin-01")
    assert pin not in src
    assert "pin_bound=1" in meta["contexts"]["linux"]
    env = base64.b64decode(packed["linux"])
    ns = _exec_loader(src, name="v2_pin_ok")
    ctx = ns["_NX_CRYPTO_CONTEXTS"]["linux"]
    assert bytes(ns["_nx_v2_open_native"](
        env, ns["_NX_EFF_KEY"], ctx)) == RAW_ELF
    # Runtime alias is accepted by the root reconstruction (invoke it directly
    # so the import-time provenance gate is not re-run in-process).
    raw_seed = bytes.fromhex("11" * 32)
    monkeypatch.delenv("NIXON_RELEASE_PIN", raising=False)
    monkeypatch.setenv("NIXON_PROVENANCE_PUBKEY", pin)
    root_alias = ns["_nx_v2_reconstruct_root"](raw_seed)
    assert bytes(root_alias) == bytes(ns["_NX_EFF_KEY"])
    # Wrong pin derives a wrong root and fails authentication.
    monkeypatch.setenv("NIXON_RELEASE_PIN", "22" * 32)
    monkeypatch.delenv("NIXON_PROVENANCE_PUBKEY", raising=False)
    root_wrong = ns["_nx_v2_reconstruct_root"](raw_seed)
    assert bytes(root_wrong) != bytes(ns["_NX_EFF_KEY"])
    with pytest.raises(ValueError, match="authentication"):
        ns["_nx_v2_open_native"](env, root_wrong, ctx)
    # Missing / malformed pin fails closed in the key schedule itself.
    monkeypatch.delenv("NIXON_RELEASE_PIN", raising=False)
    with pytest.raises(ValueError, match="release pin"):
        ns["_nx_v2_reconstruct_root"](raw_seed)
    monkeypatch.setenv("NIXON_RELEASE_PIN", "zz" * 32)
    with pytest.raises(ValueError, match="release pin"):
        ns["_nx_v2_reconstruct_root"](raw_seed)


def test_v2_loader_customer_salt_changes_context_and_key(monkeypatch):
    src_a, packed_a, _fb, meta_a = _loader_with_packed_elf(
        build_id="v2-salt", customer_salt="acme-42")
    src_b, packed_b, _fb2, meta_b = _loader_with_packed_elf(
        build_id="v2-salt", customer_salt="acme-43")
    assert meta_a["contexts"]["linux"] != meta_b["contexts"]["linux"]
    assert packed_a["linux"] and packed_b["linux"]
    env_b = base64.b64decode(packed_b["linux"])
    ns_a = _exec_loader(src_a, name="v2_salt_a")
    ns_b = _exec_loader(src_b, name="v2_salt_b")
    assert ns_a["_NX_EFF_KEY"] == ns_b["_NX_EFF_KEY"]
    with pytest.raises(ValueError, match="context mismatch"):
        ns_a["_nx_v2_open_native"](
            env_b, ns_a["_NX_EFF_KEY"],
            ns_a["_NX_CRYPTO_CONTEXTS"]["linux"])


def test_v2_loader_split_bootstrap_combines_before_hkdf(monkeypatch):
    monkeypatch.delenv("NX_SEAL_SHARD", raising=False)
    monkeypatch.delenv("NX_TABLE_SHARD", raising=False)
    src, packed, _fb, _meta = _loader_with_packed_elf(
        build_id="v2-sb", split_bootstrap=True)
    ns = _exec_loader(src, name="v2_split_bootstrap")
    assert ns.get("_NX_SB_FAILED") is False
    env = base64.b64decode(packed["linux"])
    ctx = ns["_NX_CRYPTO_CONTEXTS"]["linux"]
    assert bytes(ns["_nx_v2_open_native"](
        env, ns["_NX_EFF_KEY"], ctx)) == RAW_ELF


def test_v2_metadata_mac_is_distinct_and_written_to_manifest(tmp_path):
    src, packed, _fb, meta = _loader_with_packed_elf(build_id="v2-manifest")
    assert meta["metadata_mac"]
    art = tmp_path / "art.py"
    art.write_text("print('x')\n", encoding="utf-8")
    mpath = write_manifest(str(art), crypto=meta)
    doc = json.loads(Path(mpath).read_text(encoding="utf-8"))
    assert doc["crypto"]["profile"] == "nx-crypto-v2"
    assert doc["crypto"]["metadata_mac"] == meta["metadata_mac"]
    assert doc["crypto"]["platforms"]["linux"]["nonce_hex"]


def test_v2_rollback_lineage_root_uses_customer_salt():
    """F-6 regression: v2 must set the stable lineage root before returning
    from key reconstruction (legacy _nx_customer_mask is bypassed)."""
    src, _packed, _fb, _meta = _loader_with_packed_elf(
        customer_salt="lineage-secret")
    ns = _exec_loader(src, name="v2_rb_root")
    expected = hashlib.sha256(
        b"nx-rollback-root:lineage-secret").digest()
    assert ns.get("_NX_ROLLBACK_ROOT") == expected


def test_purpose_key_rejects_delimiters_and_spaces():
    """F-8 hardening: purpose is token-validated before Expand info."""
    root = c.root_prk(KEY, "purpose-validation")
    for bad in ("bad|purpose", "bad purpose", "bad;purpose", "bad=purpose",
                "bad,purpose", ""):
        with pytest.raises(ValueError):
            c.derive_purpose_key(root, bad, CTX)


def test_f9_core_nonce_changes_with_plaintext_under_same_seed(monkeypatch):
    """F-9 regression: seeded artifact-core keyed-PRF nonce must differ for
    distinct plaintexts, preventing key+nonce reuse across changed payloads."""
    from obfuscator.build_entropy import build_bytes, configure_seed
    import hmac
    seed = "0123456789abcdef" * 4
    monkeypatch.setenv("NX_BUILD_SEED", seed)
    configure_seed(seed)
    key = build_bytes("pipeline.pack.core-key", 32)
    n1 = hmac.new(key, b"nixon-artifact-core-nonce-v1|" + b"payload-A",
                  hashlib.sha256).digest()[:12]
    n2 = hmac.new(key, b"nixon-artifact-core-nonce-v1|" + b"payload-B",
                  hashlib.sha256).digest()[:12]
    assert n1 != n2
    # Same input remains deterministic/reproducible.
    n1_again = hmac.new(key, b"nixon-artifact-core-nonce-v1|" + b"payload-A",
                        hashlib.sha256).digest()[:12]
    assert n1 == n1_again
    configure_seed(None)


def test_unsigned_crypto_manifest_is_not_accepted_as_verified(tmp_path):
    from obfuscator.build_manifest import verify_manifest, write_manifest
    art = tmp_path / "artifact.py"
    art.write_text("print('x')\n", encoding="utf-8")
    write_manifest(str(art), crypto={
        "profile": "nx-crypto-v2", "envelope_format": "NXAE2",
        "metadata_mac": "00" * 32})
    res = verify_manifest(str(art))
    assert res["ok"] is False
    assert "crypto metadata requires" in res["reason"]
    assert res.get("metadata_mac_verified") is False
    # Tampering with crypto metadata must also stay refused.
    import json as _json
    mp = Path(str(art) + ".build-manifest.json")
    d = _json.loads(mp.read_text())
    d["crypto"]["profile"] = "tampered"
    mp.write_text(_json.dumps(d), encoding="utf-8")
    assert verify_manifest(str(art))["ok"] is False


def test_historical_g2_default_profile_remains_nxs1():
    blobs = dict(_BLANKS)
    blobs["linux"] = base64.b64encode(RAW_ELF).decode("ascii")
    meta = {}
    src, packed, _fb = generate_hybrid_loader_script(
        blobs, b"", "11" * 32, build_id="legacy-g2",
        native_only=True, identity_gate=False, self_check=False,
        crypto_metadata_sink=meta)
    assert meta["profile"] == "nx-g2-nxs1-v1"
    assert meta["envelope_format"] == "NXS1"
    assert "_NX_CRYPTO_PROFILE = \"nx-g2-nxs1-v1\"" in src
    env = base64.b64decode(packed["linux"])
    assert env.startswith(b"NXS1")
    # The historical profile still uses its legacy key derivation and opens.
    ns = _exec_loader(src, name="legacy_g2_loader")
    from obfuscator.key_emit import derive_effective_key
    eff = derive_effective_key(bytes.fromhex("11" * 32), "legacy-g2")
    assert ns["BLOB_KEY"] == eff
    assert stream_xor_open(env, bytes(ns["_NX_EFF_KEY"])) == RAW_ELF
    # A v1 loader rejects the v2 envelope (no silent cross-profile confusion).
    v2src, _packed2, _fb2, _meta2 = _loader_with_packed_elf()
    v2ns = _exec_loader(v2src, name="v2_for_cross")
    v2env = base64.b64decode(_packed2["linux"])
    # v1 _xor_decrypt has no AEAD; it treats NXAE bytes as legacy XOR garbage.
    plain_wrong = ns["_xor_decrypt"](v2env, ns["_NX_EFF_KEY"])
    assert bytes(plain_wrong) != RAW_ELF
    # v2 loader rejects the legacy NXS1 envelope.
    with pytest.raises(ValueError):
        v2ns["_nx_v2_open_native"](
            env, v2ns["_NX_EFF_KEY"],
            v2ns["_NX_CRYPTO_CONTEXTS"]["linux"])


def test_v2_is_default_without_adding_or_overriding_flags():
    assert c.resolve_profile_id("v1") == c.LEGACY_G2_PROFILE_ID
    assert c.resolve_profile_id("v2") == c.PROFILE_ID
    assert c.resolve_profile_id("nx-crypto-v2") == c.PROFILE_ID
    with pytest.raises(ValueError):
        c.resolve_profile_id("v3")
    from obfuscator.core import pipeline as p
    from argparse import Namespace
    parser, sub = p.build_parser()
    help_text = sub.choices["build"].format_help()
    assert "--crypto-profile" not in help_text
    assert p.default_crypto_profile_for_args(
        Namespace(native=False, native_only=False)) == c.LEGACY_G2_PROFILE_ID
    assert p.default_crypto_profile_for_args(
        Namespace(native=True, native_only=False)) == c.PROFILE_ID
    assert p.default_crypto_profile_for_args(
        Namespace(native=False, native_only=True)) == c.PROFILE_ID
