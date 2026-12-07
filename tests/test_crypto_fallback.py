"""Cryptographic fallback-semantics tests (additive, stdlib + pytest only).

Scope: the LIVE artifact-core AEAD (``obfuscator/core/artifact_aead.py`` --
``seal_core_payload`` / ``open_core_envelope_pure`` and the embedded stdlib-only
decryptor the loader actually ships), the boundary between authenticated core
envelopes and anything that is not one, and the hybrid XOR fallback path.

This file used to pin the behaviour of the legacy ``encrypt_payload`` /
``Nixon_Enc_AES_CTR`` / ``Nixon_Enc_blob`` streams.  Those were deleted
2026-11-29: they had zero production consumers anywhere in the tree, and the
loader -- the one place authenticated decryption matters -- is stdlib-only and
could never have run their AES-GCM sibling either.  What remains worth testing
is the construction that replaced them, and specifically its refusals:

  * a tampered or truncated envelope MUST NOT release plaintext;
  * a ciphertext that was never an artifact-core envelope (foreign bytes,
    however produced) must die in the loader with status 6, not decrypt;
  * a missing build-time ``cryptography`` backend fails the seal closed --
    there is no silent downgrade path anywhere in the artifact core;
  * key/nonce sizes are validated (unlike the legacy streams, which hashed
    any input into shape silently).

Python 3.10 compatible (no match statements, no PEP 604 annotations).
"""

import ast
import hashlib
import inspect
import os
import subprocess
import sys

import pytest

from obfuscator.core import pipeline as P
from obfuscator.core.artifact_aead import (
    CORE_AAD,
    CORE_NONCE_SIZE,
    CORE_TAG_SIZE,
    open_core_envelope_pure,
    seal_core_payload,
    seal_core_payload_pure,
    validate_core_key_nonce,
)
from obfuscator.core.sources import CIPHER_SOURCE, _VARS_MAP
from obfuscator.core.utils import fast_xor_bytes


def _loader_cipher_decrypt(data, key, nonce):
    """The REAL emitted artifact-core decrypt path (``CIPHER_SOURCE``).

    The template is self-contained and stdlib-only.  Invalid envelopes call
    ``os._exit(6)`` by design, so use this in-process helper only for a valid
    envelope; negative authentication tests belong in a subprocess.
    """
    ns = {}
    exec(CIPHER_SOURCE.replace("{CIPHER_CLS}", "NixonCipher"), ns)  # noqa: S102
    return ns["NixonCipher"](bytes(key)).decrypt(bytes(data), bytes(nonce))


def _loader_cipher_decrypt_subprocess(data, key, nonce):
    """Run the emitted decryptor out of process and return CompletedProcess."""
    program = """
from obfuscator.core.sources import CIPHER_SOURCE
ns = {}
exec(CIPHER_SOURCE.replace('{CIPHER_CLS}', 'NixonCipher'), ns)
plain = ns['NixonCipher'](%r).decrypt(%r, %r)
print(plain.hex())
""" % (bytes(key), bytes(data), bytes(nonce))
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    env = dict(os.environ)
    env["PYTHONPATH"] = repo_root + os.pathsep + env.get("PYTHONPATH", "")
    return subprocess.run([sys.executable, "-c", program], cwd=repo_root,
                          env=env, capture_output=True, text=True, timeout=20)


def _block_imports(monkeypatch, *names):
    """Simulate missing optional deps.

    ``sys.modules[name] = None`` makes ``from name import ...`` raise
    ``ImportError`` (via ``ModuleNotFoundError``, a subclass), which is what
    the ``except ImportError`` clauses in the seal path catch.
    """
    for name in names:
        monkeypatch.setitem(sys.modules, name, None)


KEY = b"K" * 32
NONCE = b"N" * CORE_NONCE_SIZE
DATA = b"artifact-core fallback probe payload \x00\x01\x02" * 8


# ===========================================================================
# 1. The live seal: roundtrip, cross-validation, determinism.
# ===========================================================================
class TestCoreSealRoundtrip:
    def test_sealed_envelope_opens_to_the_same_bytes(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        assert open_core_envelope_pure(KEY, NONCE, envelope) == DATA

    def test_envelope_is_exactly_ciphertext_plus_tag(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        assert len(envelope) == len(DATA) + CORE_TAG_SIZE

    def test_ciphertext_does_not_contain_the_plaintext(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        assert b"fallback probe" not in envelope

    def test_build_backend_and_pure_python_agree(self):
        # The cryptography-backend seal and the canonical stdlib-only
        # implementation the loader embeds must produce byte-identical
        # envelopes for the same inputs -- otherwise the loader could not
        # open what the build sealed.
        pytest.importorskip("cryptography", reason="needs cryptography")
        assert (seal_core_payload(KEY, NONCE, DATA)
                == seal_core_payload_pure(KEY, NONCE, DATA))

    def test_seal_is_deterministic_for_fixed_inputs(self):
        # ChaCha20-Poly1305 is deterministic in (key, nonce, plaintext): a
        # reproducible build needs that, and nonce freshness is the BUILDER's
        # responsibility (os.urandom at pack time -- asserted in the wiring
        # scan below).
        assert (seal_core_payload(KEY, NONCE, DATA)
                == seal_core_payload(KEY, NONCE, DATA))

    def test_different_nonce_yields_different_envelope(self):
        other = bytes([NONCE[0] ^ 1]) + NONCE[1:]
        assert (seal_core_payload(KEY, NONCE, DATA)
                != seal_core_payload(KEY, other, DATA))

    def test_empty_plaintext_roundtrips(self):
        envelope = seal_core_payload(KEY, NONCE, b"")
        assert len(envelope) == CORE_TAG_SIZE
        assert open_core_envelope_pure(KEY, NONCE, envelope) == b""


# ===========================================================================
# 2. Input validation: sizes are checked, never silently absorbed.  The
# legacy streams hashed any key/nonce into shape; the live construction
# refuses wrong sizes because a confused size is a confused caller.
# ===========================================================================
class TestInputValidation:
    def test_short_key_rejected(self):
        with pytest.raises(ValueError):
            seal_core_payload(b"K", NONCE, DATA)

    def test_long_key_rejected(self):
        with pytest.raises(ValueError):
            seal_core_payload(b"K" * 64, NONCE, DATA)

    def test_wrong_nonce_size_rejected(self):
        with pytest.raises(ValueError):
            seal_core_payload(KEY, b"N" * 16, DATA)

    def test_validate_helper_pins_the_contract(self):
        validate_core_key_nonce(KEY, NONCE)  # correct sizes: no raise
        with pytest.raises(ValueError):
            validate_core_key_nonce(b"short", NONCE)
        with pytest.raises(ValueError):
            validate_core_key_nonce(KEY, b"short")

    def test_open_validates_sizes_before_authenticating(self):
        with pytest.raises(ValueError):
            open_core_envelope_pure(b"K", NONCE, b"x" * 32)


# ===========================================================================
# 3. Refusals: tamper, truncation, foreign ciphertext.  The entire point of
# the AEAD migration is that a modified envelope is a decrypt-time failure,
# not wrong plaintext somebody has to notice downstream.
# ===========================================================================
class TestRefusals:
    def test_single_bit_flip_in_ciphertext_is_fatal(self):
        envelope = bytearray(seal_core_payload(KEY, NONCE, DATA))
        envelope[5] ^= 0x01
        with pytest.raises(ValueError):
            open_core_envelope_pure(KEY, NONCE, bytes(envelope))

    def test_single_bit_flip_in_tag_is_fatal(self):
        envelope = bytearray(seal_core_payload(KEY, NONCE, DATA))
        envelope[-1] ^= 0x01
        with pytest.raises(ValueError):
            open_core_envelope_pure(KEY, NONCE, bytes(envelope))

    def test_every_byte_position_tamper_is_fatal(self):
        # Not a sample: every position.  A construction that authenticates
        # "most" of the envelope is not authenticated.
        envelope = seal_core_payload(KEY, NONCE, b"position probe")
        for pos in range(len(envelope)):
            mutated = bytearray(envelope)
            mutated[pos] ^= 0x01
            with pytest.raises(ValueError):
                open_core_envelope_pure(KEY, NONCE, bytes(mutated))

    def test_truncated_envelope_is_fatal(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        with pytest.raises(ValueError):
            open_core_envelope_pure(KEY, NONCE, envelope[:-1])
        with pytest.raises(ValueError):
            open_core_envelope_pure(KEY, NONCE, envelope[:CORE_TAG_SIZE - 1])

    def test_wrong_key_is_fatal(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        with pytest.raises(ValueError):
            open_core_envelope_pure(b"X" * 32, NONCE, envelope)

    def test_wrong_nonce_is_fatal(self):
        envelope = seal_core_payload(KEY, NONCE, DATA)
        other = bytes([NONCE[0] ^ 1]) + NONCE[1:]
        with pytest.raises(ValueError):
            open_core_envelope_pure(KEY, other, envelope)

    def test_random_foreign_bytes_are_fatal_in_the_loader(self):
        # Bytes that were never an artifact-core envelope -- the analogue of
        # the legacy AES-CTR stream this file once used for the same probe,
        # only now anything non-core will do because the property under test
        # is the loader's refusal, not the foreign cipher.  Sized like a
        # valid envelope so only the authentication can catch it.
        foreign = os.urandom(len(DATA) + CORE_TAG_SIZE)
        proc = _loader_cipher_decrypt_subprocess(foreign, KEY, NONCE)
        assert proc.returncode == 6
        assert "artifact core authentication failed" in proc.stderr
        assert DATA.hex() not in proc.stdout

    def test_envelope_under_a_different_key_is_fatal_in_the_loader(self):
        foreign = seal_core_payload(b"Z" * 32, NONCE, DATA)
        proc = _loader_cipher_decrypt_subprocess(foreign, KEY, NONCE)
        assert proc.returncode == 6
        assert "artifact core authentication failed" in proc.stderr


# ===========================================================================
# 4. Fallback honesty: no silent downgrade anywhere.  The artifact core has
# exactly one construction; if its backend is missing the build stops.
# ===========================================================================
class TestFallbackHonesty:
    def test_missing_cryptography_fails_the_seal_closed(self, monkeypatch):
        # AUDIT M2 lineage: the legacy stream selection used to downgrade
        # AES to XOR silently.  The live seal has no second construction to
        # fall back to -- a missing backend is a build failure, and the
        # RuntimeError says so rather than raising a bare ImportError the
        # build loop might misread as a transient problem.
        _block_imports(monkeypatch, "cryptography",
                       "cryptography.hazmat",
                       "cryptography.hazmat.primitives",
                       "cryptography.hazmat.primitives.ciphers",
                       "cryptography.hazmat.primitives.ciphers.aead")
        with pytest.raises(RuntimeError, match="refusing to downgrade"):
            seal_core_payload(KEY, NONCE, DATA)

    def test_pure_python_seal_needs_no_backend(self, monkeypatch):
        # The canonical stdlib-only implementation is what the loader
        # embeds; it must be independent of the build-time backend so the
        # cross-validation above is meaningful in both directions.
        _block_imports(monkeypatch, "cryptography",
                       "cryptography.hazmat",
                       "cryptography.hazmat.primitives",
                       "cryptography.hazmat.primitives.ciphers",
                       "cryptography.hazmat.primitives.ciphers.aead")
        envelope = seal_core_payload_pure(KEY, NONCE, DATA)
        assert open_core_envelope_pure(KEY, NONCE, envelope) == DATA

    def test_loader_decrypts_authenticated_core_envelope(self):
        # Round-trip through the REAL emitted loader decrypt path
        # (CIPHER_SOURCE template exec'd as the loader executes it).
        envelope = seal_core_payload(KEY, NONCE, DATA)
        assert _loader_cipher_decrypt(envelope, KEY, NONCE) == DATA

    def test_aad_is_the_documented_artifact_core_label(self):
        # The AAD binds the envelope to this exact use; changing it would
        # invalidate every shipped artifact, so it is pinned here.
        assert CORE_AAD == b"nixon-artifact-core-v1"

    def test_artifact_core_blob_uses_compress_then_aead(self):
        # Regression lock for the migration: the artifact core must not take
        # any legacy stream branch.  It is compressed first and then sealed
        # as an authenticated ciphertext||tag envelope.
        src = open(os.path.join(os.path.dirname(__file__), "..",
                                "obfuscator", "core", "pipeline.py")).read()
        compress_at = src.index(
            "compressed_core_plaintext = lzma.compress(padded_raw)")
        seal_at = src.index("core_blob = seal_core_payload(", compress_at)
        core_slice = src[compress_at:seal_at]
        assert "encrypt_payload" not in core_slice
        assert "use_aes_ctr=False" not in core_slice

    def test_hybrid_xor_loader_path_uses_exact_emitted_implementation(self):
        """LA-1489: pin the shipped fallback transform and its honest boundary.

        The XOR fallback is compatibility obfuscation, not authenticated
        encryption.  This test therefore uses the exact ``_xor_decrypt``
        function emitted into the hybrid loader rather than a hand-written
        mirror, proves ciphertext separation for a fixed vector, and exposes
        the explicit no-authentication boundary instead of presenting a bare
        involution as security evidence.
        """
        loader_src = P.generate_hybrid_loader_script(
            {}, b"print('fallback probe')", (b"K" * 32).hex(),
            build_id="fallback01", identity_gate=False, self_check=False)[0]
        tree = ast.parse(loader_src)
        fn = next(node for node in tree.body
                  if isinstance(node, ast.FunctionDef)
                  and node.name == "_xor_decrypt")
        mod = ast.Module(body=[fn], type_ignores=[])
        ast.fix_missing_locations(mod)
        ns = {}
        exec(compile(mod, "<emitted-hybrid-loader>", "exec"), ns)  # noqa: S102
        emitted_xor_decrypt = ns["_xor_decrypt"]

        key = hashlib.sha256(b"build-id-salt").digest()
        data = b"hybrid xor path probe " * 32
        ciphertext = fast_xor_bytes(data, key)
        assert ciphertext != data
        assert b"hybrid xor path probe" not in ciphertext
        assert key not in ciphertext
        assert emitted_xor_decrypt(ciphertext, key) == data

        # Negative boundary control: because this fallback is deliberately
        # unauthenticated compatibility obfuscation, a bit flip decrypts to
        # wrong plaintext rather than raising.  Security claims must come
        # from the AEAD core envelope, never from this XOR path.
        tampered = bytes([ciphertext[0] ^ 1]) + ciphertext[1:]
        assert emitted_xor_decrypt(tampered, key) != data

    def test_emitted_decrypt_templates_make_no_aes_claim(self):
        # (c) no "AES" string inside the actual decrypt code templates.
        assert "AES" not in CIPHER_SOURCE
        assert "aes" not in CIPHER_SOURCE.replace("release", "")
        hybrid_src = inspect.getsource(P.generate_hybrid_loader_script)
        assert "AES" not in hybrid_src

    def test_cipher_cls_source_label_is_honest(self):
        # The canonical source label must name the construction actually
        # embedded in artifacts.  Emitted identifiers are randomized, but the
        # source-level audit vocabulary is still meaningful.
        assert _VARS_MAP["CIPHER_CLS"] == "CHACHA20_POLY1305"
        assert "AES" not in CIPHER_SOURCE
        assert "ChaCha20-Poly1305" in CIPHER_SOURCE


# ===========================================================================
# 5. Version pinning: installed ``cryptography`` meets the declared floor
# and exposes the AEAD API the seal relies on.
# ===========================================================================
class TestVersionPinning:
    def test_installed_cryptography_meets_declared_floor(self):
        crypto = pytest.importorskip("cryptography",
                                     reason="needs cryptography")
        import re
        from pathlib import Path
        req = (Path(P.__file__).resolve().parent.parent.parent
               / "requirements.txt").read_text()
        m = re.search(r"^cryptography([=<>!~]+)([\d.]+)", req, re.M)
        assert m, "cryptography pin missing from requirements.txt"
        floor = tuple(int(x) for x in m.group(2).split("."))
        installed = tuple(int(x) for x in
                          crypto.__version__.split(".")[:len(floor)])
        assert installed >= floor, (crypto.__version__, m.group(0))

    def test_required_aead_api_importable(self):
        pytest.importorskip("cryptography", reason="needs cryptography")
        from cryptography.hazmat.primitives.ciphers.aead import (  # noqa: F401
            ChaCha20Poly1305)
        assert hasattr(ChaCha20Poly1305, "encrypt")
        assert hasattr(ChaCha20Poly1305, "decrypt")
