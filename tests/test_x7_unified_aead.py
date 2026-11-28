"""X7: authenticated artifact-core encryption, end to end.

The artifact core used to be an unauthenticated XOR stream because the loader
had to remain stdlib-only.  These tests pin the replacement construction:

* build time: ``cryptography`` ChaCha20-Poly1305 seals LZMA-compressed core
  plaintext as ``ciphertext || tag`` with a 96-bit nonce;
* run time: the embedded pure-Python RFC 8439 implementation verifies the
  tag before returning even compressed plaintext;
* tamper: the embedded decryptor terminates with status 6;
* artifact level: a real built artifact round-trips, and a precisely
  re-encoded core-tag tamper reaches that AEAD boundary and exits 6.

The artifact rewrite helper is intentionally test-only.  It re-stamps the
artifact-internal self-check so the test can reach the innermost core layer;
that does not weaken the shipping loader.  Without that deliberate bypass the
outer integrity gate correctly kills the edited artifact first, normally with
status 137.
"""

import ast
import base64
import hashlib
import hmac
import io
import json
import os
import re
import subprocess
import sys
import zipfile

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
# Real artifact verification helpers (test-only onion rewrite).
# ---------------------------------------------------------------------------


def _rot_encode(data):
    return bytes((value + 13) % 256 for value in data)


def _rot_decode(data):
    return bytes((value - 13) % 256 for value in data)


def _layer_encode(data, operation):
    if operation == "b64":
        return base64.b64encode(data)
    if operation == "b32":
        return base64.b32encode(data)
    if operation == "b16":
        return base64.b16encode(data)
    if operation == "b85":
        return base64.b85encode(data)
    if operation == "rot13":
        return _rot_encode(data)
    raise ValueError("unknown onion layer: %r" % (operation,))


def _layer_decode(data, operation):
    if operation == "b64":
        return base64.b64decode(data)
    if operation == "b32":
        return base64.b32decode(data)
    if operation == "b16":
        return base64.b16decode(data)
    if operation == "b85":
        return base64.b85decode(data)
    if operation == "rot13":
        return _rot_decode(data)
    raise ValueError("unknown onion layer: %r" % (operation,))


def _onion_encode(data, recipe):
    for operation in recipe:
        data = _layer_encode(data, operation)
    return data


def _onion_decode(data, recipe):
    for operation in reversed(recipe):
        data = _layer_decode(data, operation)
    return data


def _unpack_recipe(value):
    outer = base64.b64decode(value)
    rotated = _rot_decode(outer)
    inner = base64.b64decode(rotated)
    recipe = json.loads(inner.decode("utf-8"))
    operations = {"b64", "b32", "b16", "b85", "rot13"}
    if not isinstance(recipe, list) or not recipe:
        raise ValueError("not a recipe")
    if any(operation not in operations for operation in recipe):
        raise ValueError("not a recipe")
    return recipe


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


def _payload_chunks(literals):
    """Locate the contiguous run of stage0 payload chunk assignments.

    The random chunk prefix itself may end in decimal digits, so splitting a
    "numeric suffix" off the name is ambiguous.  The robust structural signal
    is the contiguous run of long base64 assignments emitted by the packer;
    it is orders of magnitude longer than any other such run in the loader.
    """
    candidates = []
    for line_no, name, value in literals:
        if not isinstance(value, str):
            continue
        if not re.fullmatch(r"[A-Za-z0-9+/=]+", value):
            continue
        candidates.append((line_no, name, value))

    best = []
    for index in range(len(candidates) - 1):
        first, second = candidates[index], candidates[index + 1]
        if len(first[2]) != 1000 or second[0] != first[0] + 1:
            continue
        prefix = os.path.commonprefix([first[1], second[1]])
        first_suffix = first[1][len(prefix):]
        second_suffix = second[1][len(prefix):]
        if not (prefix and first_suffix.isdigit() and second_suffix.isdigit()):
            continue
        if int(second_suffix) != int(first_suffix) + 1:
            continue

        # The exact generated names are prefix + decimal counter.  Following
        # that sequence avoids absorbing unrelated long string-table entries
        # that may happen to start on the line after the payload chunks.
        run = [first]
        expected = int(second_suffix)
        cursor = index + 1
        while cursor < len(candidates):
            item = candidates[cursor]
            if item[0] != run[-1][0] + 1 or item[1] != prefix + str(expected):
                break
            run.append(item)
            expected += 1
            cursor += 1
        if len(run) > len(best):
            best = run
    if len(best) < 2:
        raise AssertionError("could not locate the artifact payload chunk run")
    return best


def _artifact_packing(path):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    literals = _top_level_literals(text)

    byte_values = [(line, value) for line, _name, value in literals
                   if line < 700 and isinstance(value, bytes)]
    key_sequence = None
    for index in range(len(byte_values) - 4):
        window = byte_values[index:index + 5]
        if [len(value) for _line, value in window] == [12, 32, 32, 16, 16]:
            key_sequence = window
            break
    if key_sequence is None:
        raise AssertionError("could not locate nonce/part/stage0 key sequence")
    stage0_key = key_sequence[3][1] + key_sequence[4][1]

    recipes = []
    for line, _name, value in literals:
        if line >= 700 or not isinstance(value, str):
            continue
        try:
            recipes.append(_unpack_recipe(value))
        except Exception:
            pass
    if len(recipes) < 2:
        raise AssertionError("could not decode inner/outer onion recipes")

    chunks = _payload_chunks(literals)
    return text.splitlines(keepends=True), chunks, stage0_key, recipes[0], recipes[1]


def _decode_core_envelope(path):
    lines, chunks, stage0_key, recipe_in, recipe_out = _artifact_packing(path)
    stage0_b64 = "".join(value for _line, _name, value in chunks)
    stage0_raw = base64.b64decode(stage0_b64)
    payload_encoded = bytes(
        stage0_raw[index] ^ stage0_key[index % len(stage0_key)]
        for index in range(len(stage0_raw)))
    payload_text = payload_encoded.decode("utf-8")
    mid_zip = _onion_decode(payload_text.encode("latin1"), recipe_out)
    with zipfile.ZipFile(io.BytesIO(mid_zip)) as archive:
        inner_onion = archive.read("payload")
    core_envelope = _onion_decode(inner_onion, recipe_in)
    return lines, chunks, stage0_key, recipe_in, recipe_out, core_envelope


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


def _restamp_internal_selfcheck(data):
    """Recompute the artifact-internal Merkle/HMAC anchors for the test attack.

    This mirrors the documented attacker bypass of an unsigned artifact.  It
    is used only to reach the inner AEAD control; it is not part of the
    shipping runtime.
    """
    lines = data.splitlines(keepends=True)
    sig_line = next(line for line in lines if b"_SIG_ANCHOR_" in line)
    hmac_line = next(line for line in lines if b"_HMAC_ANCHOR_" in line)
    old_root = re.search(rb"[0-9a-f]{64}", sig_line).group(0)
    old_hmac = re.search(rb"[0-9a-f]{64}", hmac_line).group(0)
    key_line = next(line for line in lines
                    if line.strip().startswith(b"_HMAC_KEY_ ="))
    key_hex = re.search(rb"b\"([0-9a-f]{64})\"", key_line).group(1)
    filtered = [line for line in lines
                if old_root not in line and old_hmac not in line]
    content = b"".join(filtered)
    chunks = [content[index:index + 1024]
              for index in range(0, len(content), 1024)]
    new_root = _merkle_root(chunks).encode("ascii")
    new_hmac = hmac.new(
        bytes.fromhex(key_hex.decode("ascii")), content,
        hashlib.sha256).hexdigest().encode("ascii")
    return data.replace(old_root, new_root, 1).replace(old_hmac, new_hmac, 1)


def _rewrite_artifact_with_core_tag_flip(artifact, output):
    (lines, chunks, stage0_key, recipe_in, recipe_out,
     core_envelope) = _decode_core_envelope(artifact)
    assert len(core_envelope) > 16

    tampered_core = bytearray(core_envelope)
    tampered_core[-1] ^= 1  # final Poly1305 tag bit flip
    inner_onion = _onion_encode(bytes(tampered_core), recipe_in)
    mid_buffer = io.BytesIO()
    with zipfile.ZipFile(mid_buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("payload", inner_onion)
    payload_text = _onion_encode(mid_buffer.getvalue(), recipe_out).decode("utf-8")
    stage0_raw = bytes(
        ord(char) ^ stage0_key[index % len(stage0_key)]
        for index, char in enumerate(payload_text))
    stage0_b64 = base64.b64encode(stage0_raw).decode("ascii")

    # Keep the original chunk count and names.  Per-chunk lengths are not a
    # semantic boundary (the loader concatenates them), so any length drift
    # from recompression is carried by the final chunk.
    pieces = []
    position = 0
    for _line, _name, old_value in chunks:
        pieces.append(stage0_b64[position:position + len(old_value)])
        position += len(old_value)
    if position < len(stage0_b64):
        pieces[-1] += stage0_b64[position:]
    for (line_no, name, _old_value), piece in zip(chunks, pieces):
        lines[line_no - 1] = '%s = "%s"\n' % (name, piece)

    rewritten = "".join(lines).encode("utf-8")
    rewritten = _restamp_internal_selfcheck(rewritten)
    with open(output, "wb") as fh:
        fh.write(rewritten)
    return len(core_envelope)


def _run_artifact(path, timeout=90):
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO_ROOT + os.pathsep + env.get("PYTHONPATH", "")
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
        "--in-place", "--package", "portable", "--no-section-split",
        "--opt-level", "0", "--fast",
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
def test_real_artifact_roundtrip(x7_artifact):
    proc = _run_artifact(x7_artifact)
    assert proc.returncode == 0, proc.stdout[-1000:] + proc.stderr[-2000:]
    assert _MARKER in proc.stdout


@pytest.mark.nixon_timeout(1300)
def test_real_artifact_core_tag_tamper_reaches_aead_and_exits_6(
        x7_artifact, tmp_path):
    tampered = os.path.join(str(tmp_path), "core_tag_tampered.py")
    core_size = _rewrite_artifact_with_core_tag_flip(x7_artifact, tampered)
    assert core_size > 16
    proc = _run_artifact(tampered)
    assert proc.returncode == 6, (
        "core tag tamper must reach the AEAD boundary and exit 6; "
        "rc=%r stdout=%r stderr=%r" % (
            proc.returncode, proc.stdout[-1000:], proc.stderr[-2000:]))
    assert "artifact core authentication failed" in proc.stderr
    assert _MARKER not in proc.stdout
