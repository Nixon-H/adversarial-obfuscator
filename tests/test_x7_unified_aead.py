"""X7: authenticated artifact-core encryption, end to end.

The artifact core used to be an unauthenticated XOR stream because the loader
had to remain stdlib-only.  These tests pin the replacement construction:

* build time: ``cryptography`` ChaCha20-Poly1305 seals LZMA-compressed core
  plaintext as ``ciphertext || tag`` with a 96-bit nonce;
* run time: the embedded pure-Python RFC 8439 implementation verifies the
  tag before returning even compressed plaintext;
* tamper: the embedded decryptor terminates with status 6;
* artifact level: a real built artifact round-trips, and a bit-exact
  ciphertext/tag tamper reaches the authenticated core boundary and exits 6.

Current-artifact note (2026-12): LA-237 made section splitting unconditional,
so the real ``--package portable`` artifact is the hybrid sectioned loader.
It does not contain the older onion-packed whole-core ChaCha20 envelope or
its top-level nonce/part byte literals.  The artifact test below therefore
attacks the authenticated section seal that is actually shipped, not a
reconstruction of the retired emission shape.  The exact ChaCha20-Poly1305
implementation remains pinned by the unit tests above; claiming to find that
whole-core envelope in the default sectioned artifact would be false.

The artifact rewrite helper is intentionally test-only.  It re-stamps the
hybrid artifact's internal self-check so the test can reach the inner core
authentication boundary; that does not weaken the shipping loader.  Without
that deliberate bypass the outer integrity gate correctly kills the edited
artifact first, normally with status 137.
"""

import ast
import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
import sys

import pytest

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_BUILD_TIMEOUT = 1200
_MARKER = "x7-unified-aead-roundtrip"


# RFC 8439 §2.8.2 AEAD ChaCha20-Poly1305 known-answer input/output.
_RFC_KEY = bytes.fromhex(
    "808182838485868788898a8b8c8d8e8f"
    "909192939495969798999a9b9c9d9e9f"
)
_RFC_NONCE = bytes.fromhex("070000004041424344454647")
_RFC_AAD = bytes.fromhex("50515253c0c1c2c3c4c5c6c7")
_RFC_PLAINTEXT = (
    b"Ladies and Gentlemen of the class of '99: If I could offer you "
    b"only one tip for the future, sunscreen would be it."
)
_RFC_CIPHERTEXT = bytes.fromhex(
    "d31a8d34648e60db7b86afbc53ef7ec2"
    "a4aded51296e08fea9e2b5a736ee62d6"
    "3dbea45e8ca9671282fafb69da92728b"
    "1a71de0a9e060b2905d6a5b67ecd3b36"
    "92ddbd7f2d778b8c9803aee328091b58"
    "fab324e4fad675945585808b4831d7bc"
    "3ff4def08e4b7a9de576d26586cec64b"
    "6116"
)
_RFC_TAG = bytes.fromhex("1ae10b594f09e26a7e902ecbd0600691")


def _cipher_namespace():
    """Execute the exact emitted cipher template in an isolated namespace."""
    from obfuscator.core.sources import CIPHER_SOURCE

    namespace = {}
    source = CIPHER_SOURCE.replace("{CIPHER_CLS}", "NixonArtifactCipher")
    exec(compile(source, "<embedded-artifact-aead>", "exec"), namespace)  # noqa: S102 - exact shipped template
    return namespace


def test_embedded_pure_python_matches_rfc8439_known_answer():
    ns = _cipher_namespace()
    sealed = ns["_nx_aead_seal"](_RFC_KEY, _RFC_NONCE, _RFC_PLAINTEXT, _RFC_AAD)
    assert sealed[:-16] == _RFC_CIPHERTEXT
    assert sealed[-16:] == _RFC_TAG
    opened = ns["_nx_aead_open_envelope"](
        _RFC_KEY, _RFC_NONCE, sealed, _RFC_AAD)
    assert opened == _RFC_PLAINTEXT


@pytest.mark.parametrize("size", [0, 1, 15, 16, 17, 63, 64, 65, 1024, 4097])
def test_embedded_runtime_matches_cryptography_backend(size):
    pytest.importorskip("cryptography.hazmat.primitives.ciphers.aead")
    from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

    from obfuscator.core.artifact_aead import CORE_AAD

    key = bytes((index * 11 + size) & 0xFF for index in range(32))
    nonce = bytes((index * 7 + size) & 0xFF for index in range(12))
    plaintext = bytes((index * 37) & 0xFF for index in range(size))
    reference = ChaCha20Poly1305(key).encrypt(nonce, plaintext, CORE_AAD)

    ns = _cipher_namespace()
    cipher = ns["NixonArtifactCipher"](key)
    assert cipher.decrypt(reference, nonce) == plaintext
    assert cipher.encrypt(plaintext, nonce) == reference


def test_build_seal_refuses_missing_cryptography(monkeypatch):
    """No cryptography backend must mean no artifact, never an XOR downgrade."""
    from obfuscator.core.artifact_aead import seal_core_payload

    for name in list(sys.modules):
        if name == "cryptography" or name.startswith("cryptography."):
            monkeypatch.setitem(sys.modules, name, None)
    monkeypatch.setitem(sys.modules, "cryptography", None)
    with pytest.raises(RuntimeError, match="refusing to downgrade"):
        seal_core_payload(b"K" * 32, b"N" * 12, b"payload")


def test_runtime_decryptor_is_stdlib_only():
    """All imports in the emitted runtime decryptor are Python stdlib modules."""
    from obfuscator.core.sources import CIPHER_SOURCE

    source = CIPHER_SOURCE.replace("{CIPHER_CLS}", "NixonArtifactCipher")
    tree = ast.parse(source)
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported
    assert imported <= {"hmac", "struct", "os", "sys"}
    assert all(name in sys.stdlib_module_names for name in imported)
    forbidden = ("cryptography", "Crypto", "OpenSSL", "ctypes", "subprocess")
    for token in forbidden:
        assert token not in source


@pytest.mark.parametrize(
    "mutation", ["ciphertext", "tag", "truncated", "wrong-key", "wrong-nonce"]
)
def test_embedded_decryptor_tamper_exits_6_before_plaintext(mutation):
    from obfuscator.core.artifact_aead import seal_core_payload

    key = b"K" * 32
    nonce = b"N" * 12
    plaintext = b"authenticated compressed plaintext" * 8
    envelope = bytearray(seal_core_payload(key, nonce, plaintext))
    use_key = key
    use_nonce = nonce
    if mutation == "ciphertext":
        envelope[0] ^= 1
    elif mutation == "tag":
        envelope[-1] ^= 1
    elif mutation == "truncated":
        envelope = envelope[:-17]
    elif mutation == "wrong-key":
        use_key = b"X" * 32
    elif mutation == "wrong-nonce":
        use_nonce = b"Z" * 12

    program = """
from obfuscator.core.sources import CIPHER_SOURCE
ns = {}
exec(compile(CIPHER_SOURCE.replace('{CIPHER_CLS}', 'NixonArtifactCipher'), '<x7>', 'exec'), ns)
plain = ns['NixonArtifactCipher'](%r).decrypt(%r, %r)
print('PLAINTEXT-RELEASED', plain[:16].hex())
""" % (use_key, bytes(envelope), use_nonce)
    env = dict(os.environ)
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-c", program], cwd=REPO_ROOT, env=env,
        capture_output=True, text=True, timeout=20)
    assert proc.returncode == 6, (
        mutation, proc.returncode, proc.stdout[-500:], proc.stderr[-500:])
    assert "artifact core authentication failed" in proc.stderr
    assert "PLAINTEXT-RELEASED" not in proc.stdout


def test_pipeline_core_construction_is_compress_then_aead():
    """Static wiring: no XOR/AES-CTR core fallback and no pre-auth decompress."""
    with open(os.path.join(REPO_ROOT, "obfuscator", "core", "pipeline.py"),
              encoding="utf-8") as fh:
        pipeline_src = fh.read()
    with open(os.path.join(REPO_ROOT, "obfuscator", "core", "sources.py"),
              encoding="utf-8") as fh:
        sources_src = fh.read()

    compress_at = pipeline_src.index("compressed_core_plaintext = lzma.compress(padded_raw)")
    seal_at = pipeline_src.index("core_blob = seal_core_payload(", compress_at)
    core_slice = pipeline_src[compress_at:seal_at]
    assert "encrypt_payload" not in core_slice
    assert "use_aes_ctr=False" not in core_slice
    assert "os.urandom(CORE_NONCE_SIZE)" in pipeline_src

    pass_through = sources_src.index('ctx["raw"] = ctx["raw_enc"]')
    decrypt_at = sources_src.index('cip.decrypt(ctx["raw"], {VAR_NONCE})', pass_through)
    decompress_at = sources_src.index(
        '_nixon_エルゼット압축.decompress(_nx_authenticated_compressed)', decrypt_at)
    assert pass_through < decrypt_at < decompress_at


# ---------------------------------------------------------------------------
# Real artifact verification helpers (test-only hybrid self-check rewrite).
# ---------------------------------------------------------------------------


def _top_level_literals(text):
    tree = ast.parse(text)
    literals = []
    for node in tree.body:
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        target = node.targets[0]
        if not isinstance(target, ast.Name):
            continue
        if isinstance(node.value, ast.Constant) and isinstance(node.value.value, (bytes, str)):
            literals.append((node.lineno, target.id, node.value.value))
    return literals


def _top_level_assignment_line(text, wanted):
    tree = ast.parse(text)
    matches = []
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name)
                and node.targets[0].id == wanted):
            matches.append(node.lineno)
    if len(matches) != 1:
        raise AssertionError(
            "could not locate exactly one top-level %s assignment" % wanted)
    return matches[0]


def _section_pack_assignment(text):
    """Return the top-level hybrid section-pack assignment.

    The current portable artifact is not the retired onion-packed loader: its
    payload travels as one base85-encoded JSON section pack.  The pack string
    is deliberately not split into the old 1000-character stage0 chunks.
    """
    matches = [
        (line, name, value) for line, name, value in _top_level_literals(text)
        if name == "_NX_SECTION_PACK" and isinstance(value, str) and value
    ]
    if len(matches) != 1:
        raise AssertionError(
            "could not locate exactly one nonempty _NX_SECTION_PACK assignment")
    return matches[0]


def _decode_section_pack(pack_b85):
    try:
        pack = json.loads(base64.b85decode(pack_b85).decode("utf-8"))
    except Exception as exc:
        raise AssertionError("section pack is not valid base85 JSON: %s" % (exc,))
    sections = pack.get("sections")
    if not isinstance(sections, list) or not sections:
        raise AssertionError("section pack has no sections")
    for section in sections:
        if not isinstance(section, dict):
            raise AssertionError("section pack entry is not an object")
        data = bytes.fromhex(section.get("data", ""))
        nonce = bytes.fromhex(section.get("nonce", ""))
        if len(data) <= 32 or not nonce:
            raise AssertionError("section pack entry is truncated")
    return pack


def _flip_hex_byte(hex_value, index):
    raw = bytearray(bytes.fromhex(hex_value))
    raw[index] ^= 0x01
    return bytes(raw).hex()


def _merkle_root(chunks):
    hashes = [hashlib.sha256(chunk).hexdigest() for chunk in chunks]
    while len(hashes) > 1:
        if len(hashes) % 2:
            hashes.append(hashes[-1])
        parents = []
        for index in range(0, len(hashes), 2):
            combined = (hashes[index] + hashes[index + 1]).encode("ascii")
            parents.append(hashlib.sha256(combined).hexdigest())
        hashes = parents
    return hashes[0] if hashes else ""


def _exact_assignment_slot(line, name):
    """Mirror the hybrid runtime's exact slot-line shape."""
    stripped = line.rstrip()
    if not stripped.startswith(name + b" = "):
        return False
    value = stripped.split(b" = ", 1)[1]
    return (len(value) >= 2 and value.startswith(b'"')
            and value.endswith(b'"') and b'"' not in value[1:-1])


def _restamp_hybrid_selfcheck(data):
    """Recompute the hybrid loader's Merkle/HMAC anchors after a test edit.

    This mirrors the documented attacker bypass of an unsigned artifact.  It
    is used only to reach the inner authenticated-section control; it is not
    part of the shipping runtime.  The filter below is the hybrid filter --
    not the retired unified-loader ``_SIG_ANCHOR_``/``_HMAC_ANCHOR_`` one.
    """
    key_match = re.search(
        rb'(?m)^_NX_SELF_HK = "([0-9a-f]{64})"', data)
    if not key_match:
        raise AssertionError("hybrid self-check HMAC key slot not found")
    token_match = re.search(rb'(?m)^_NX_SELF_TOK = "([^"]*)"', data)
    token = token_match.group(1) if token_match else b""

    lines = data.splitlines(keepends=True)
    filtered = []
    for line in lines:
        if (_exact_assignment_slot(line, b"_NX_SELF_CK")
                or _exact_assignment_slot(line, b"_NX_SELF_HM")
                or _exact_assignment_slot(line, b"_NX_CFI_SEQ")
                or _exact_assignment_slot(line, b"_NX_PROV_SIG")
                or _exact_assignment_slot(line, b"_NX_PROV_PK")):
            continue
        if token and _exact_assignment_slot(line, b"_NX_SELF_TOK"):
            continue
        filtered.append(line)
    content = b"".join(filtered)
    chunks = [content[index:index + 1024]
              for index in range(0, len(content), 1024)]
    new_root = _merkle_root(chunks).encode("ascii")
    new_hmac = hmac.new(
        bytes.fromhex(key_match.group(1).decode("ascii")), content,
        hashlib.sha256).hexdigest().encode("ascii")

    out, count = re.subn(
        rb'(?m)^_NX_SELF_CK = "[0-9a-f]{64}"',
        b'_NX_SELF_CK = "' + new_root + b'"', data, count=1)
    if count != 1:
        raise AssertionError("hybrid Merkle slot was not replaced exactly once")
    out, count = re.subn(
        rb'(?m)^_NX_SELF_HM = "[0-9a-f]{64}"',
        b'_NX_SELF_HM = "' + new_hmac + b'"', out, count=1)
    if count != 1:
        raise AssertionError("hybrid HMAC slot was not replaced exactly once")
    return out


def _rewrite_artifact_with_section_tamper(artifact, output, mutation):
    """Flip one bit inside the real artifact's authenticated section stream.

    No key recovery is needed: the structural state digest intentionally binds
    counts, indexes, salts and ciphertext lengths, not ciphertext contents.
    A same-length bit flip therefore passes every framing check and reaches
    the per-section authentication verification itself.  ``wrong-nonce`` is
    the wrong-chain control: the ciphertext bytes are untouched, but the
    nonce used for both decryption and tag context no longer matches the
    builder's authenticated state.
    """
    with open(artifact, encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines(keepends=True)
    line_no, name, pack_b85 = _section_pack_assignment(text)
    native_line = _top_level_assignment_line(text, "NATIVE_BLOBS")
    pack = _decode_section_pack(pack_b85)
    section = pack["sections"][0]

    if mutation == "authentication-tag":
        # The first 32 plaintext bytes of every v3 section are its encrypted
        # authentication tag.  Flipping the first ciphertext byte flips a tag
        # bit after stream decryption, so verification must fail before use.
        section["data"] = _flip_hex_byte(section["data"], 0)
    elif mutation == "ciphertext":
        # The final byte is payload ciphertext, not framing.  Its plaintext
        # bit is covered by the same tag even though the tag bytes were not
        # themselves edited.
        section["data"] = _flip_hex_byte(
            section["data"], len(bytes.fromhex(section["data"])) - 1)
    elif mutation == "wrong-nonce":
        # Correct ciphertext under the wrong chain/context state.  The pack
        # state digest does not cover the nonce (the MAC context does), so
        # this control reaches authentication rather than the framing gate.
        section["nonce"] = _flip_hex_byte(section["nonce"], 0)
    else:
        raise ValueError("unknown section tamper: %r" % (mutation,))

    packed_json = json.dumps(pack, sort_keys=True).encode("utf-8")
    encoded = base64.b85encode(packed_json).decode("ascii")
    lines[line_no - 1] = "%s = %r\n" % (name, encoded)
    # On this host the best-effort native lane succeeds, so the unmodified
    # artifact never exercises its Python/section core at all.  Route this
    # test copy through the embedded fallback by emptying the native table.
    # That is part of the explicit test-only rewrite (like the self-check
    # restamp), and the positive control below proves the section-stream
    # lane with the runtime path marker before any tamper is applied.
    lines[native_line - 1] = (
        "NATIVE_BLOBS = {'windows': '', 'linux': '', 'darwin': ''}\n")
    rewritten = "".join(lines).encode("utf-8")
    rewritten = _restamp_hybrid_selfcheck(rewritten)
    with open(output, "wb") as fh:
        fh.write(rewritten)
    return len(bytes.fromhex(pack["sections"][0]["data"]))


def _write_section_fallback_copy(artifact, output):
    """Write an untampered copy forced onto the embedded section lane."""
    with open(artifact, encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines(keepends=True)
    native_line = _top_level_assignment_line(text, "NATIVE_BLOBS")
    lines[native_line - 1] = (
        "NATIVE_BLOBS = {'windows': '', 'linux': '', 'darwin': ''}\n")
    rewritten = "".join(lines).encode("utf-8")
    rewritten = _restamp_hybrid_selfcheck(rewritten)
    with open(output, "wb") as fh:
        fh.write(rewritten)


def _run_artifact(path, timeout=90, extra_env=None):
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    if extra_env:
        env.update(extra_env)
    from tests._artifact_run import run_artifact
    return run_artifact(str(path), timeout=timeout, env=env)


def _build_x7_artifact(work):
    source = os.path.join(str(work), "hello.py")
    with open(source, "w", encoding="utf-8") as fh:
        fh.write('print("%s")\n' % _MARKER)
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
    command = [
        sys.executable, "-m", "obfuscator.core.pipeline", "build", source,
        "--in-place", "--package", "portable",
        "--opt-level", "0",
        "--access", "net-url=https://127.0.0.1:9443/",
    ]
    proc = subprocess.run(
        command, cwd=str(work), env=env, capture_output=True, text=True,
        timeout=_BUILD_TIMEOUT)
    assert proc.returncode == 0, proc.stdout[-4000:] + proc.stderr[-3000:]
    artifact = os.path.join(str(work), "dist", "hello_protected.py")
    assert os.path.exists(artifact), (
        "pipeline CLI produced no artifact; stdout tail: %s" % proc.stdout[-2000:])
    return artifact


@pytest.fixture(scope="module")
def x7_artifact(tmp_path_factory):
    work = tmp_path_factory.mktemp("x7_aead_build")
    return _build_x7_artifact(str(work))


@pytest.mark.nixon_timeout(1300)
def test_real_artifact_roundtrip(x7_artifact, tmp_path):
    # Native lane first: the artifact as built must run.  On hosts with a
    # working compiler this lane can succeed without touching the section
    # pack, so it is not sufficient evidence for the authenticated core.
    proc = _run_artifact(x7_artifact)
    assert proc.returncode == 0, proc.stdout[-1000:] + proc.stderr[-2000:]
    assert _MARKER in proc.stdout

    # Positive control for the lane under attack: an untampered copy routed
    # through the embedded fallback must run, and the runtime marker must
    # prove that the moving section stream -- not the native lane -- ran.
    routed = os.path.join(str(tmp_path), "section_lane_roundtrip.py")
    _write_section_fallback_copy(x7_artifact, routed)
    marker_file = os.path.join(str(tmp_path), "section-path-marker")
    proc = _run_artifact(
        routed, extra_env={"NIXON_PATH_MARKER": marker_file})
    assert proc.returncode == 0, proc.stdout[-1000:] + proc.stderr[-2000:]
    assert _MARKER in proc.stdout
    with open(marker_file, encoding="utf-8") as fh:
        assert "section-stream" in fh.read()


@pytest.mark.nixon_timeout(1300)
def test_real_artifact_core_tag_tamper_reaches_aead_and_exits_6(
        x7_artifact, tmp_path):
    """End-to-end tamper evidence for the artifact core that actually ships.

    The test name retains the original X7 node, but the structure is the
    current one documented at the top of this file: LA-237 made the sectioned
    hybrid artifact unconditional, so there is no onion-wrapped whole-core
    envelope to decode.  These attacks are stronger, not weaker, than a
    source check: they execute real edited artifacts after re-stamping only
    the outer unsigned self-check.  Because each edit is same-length and
    state-consistent, framing cannot reject them; rejection must come from
    the per-section authentication verification.  Plaintext release is an
    explicit negative assertion in every case.
    """
    for mutation in ("authentication-tag", "ciphertext", "wrong-nonce"):
        tampered = os.path.join(
            str(tmp_path), "core_%s_tampered.py" % mutation.replace("-", "_"))
        core_size = _rewrite_artifact_with_section_tamper(
            x7_artifact, tampered, mutation)
        assert core_size > 32
        proc = _run_artifact(tampered)
        assert proc.returncode == 6, (
            "%s tamper must reach the authenticated core boundary and exit 6; "
            "rc=%r stdout=%r stderr=%r" % (
                mutation, proc.returncode, proc.stdout[-1000:],
                proc.stderr[-2000:]))
        assert "artifact core authentication failed" in proc.stderr
        assert _MARKER not in proc.stdout
