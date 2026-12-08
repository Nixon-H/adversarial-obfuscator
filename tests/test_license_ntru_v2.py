"""Cross-language nx-ntru-v2 round-trip evidence.

The Python half of these tests exec's the exact stdlib-only source that is
embedded in shipped artifacts.  The JavaScript half executes the exact ES
module uploaded to Cloudflare.  Nothing here reimplements either half in the
test itself: the only test-side code is framing, tampering, and assertions.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from obfuscator.core.license_ntru import (
    NTRU_V2_CORRECTNESS_BOUND,
    NTRU_V2_F_MINUS,
    NTRU_V2_F_PLUS,
    NTRU_V2_N,
    NTRU_V2_Q,
    convolution_mod,
    decrypt_session_coefficients,
    generate_sparse_ntru_keypair,
    validate_private_key_object,
)
from obfuscator.core.pipeline import PHANTOM_NODE_JS, _license_worker_js
from obfuscator.core.sources import LICENSE_NETWORK_CRYPTO_SOURCE


def _node_executable():
    candidates = [shutil.which("node"),
                  "/home/nixon/.config/nvm/versions/node/v22.23.2/bin/node"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            probe = subprocess.run([candidate, "--version"], capture_output=True, text=True)
            if probe.returncode == 0:
                return candidate
    raise AssertionError("Node.js is required for the cross-language worker round-trip")


def _artifact_crypto_namespace():
    ns = {}
    exec(compile(LICENSE_NETWORK_CRYPTO_SOURCE, "<license-network>", "exec"), ns)
    return ns


def test_v2_correctness_bound_and_key_inverses_close():
    """The parameter proof is exact: 253 + 3*254 = 1015 < 1024."""
    assert NTRU_V2_CORRECTNESS_BOUND == 1015
    assert NTRU_V2_CORRECTNESS_BOUND < NTRU_V2_Q // 2
    private, public_h = generate_sparse_ntru_keypair()
    assert validate_private_key_object(private)
    assert len(public_h) == NTRU_V2_N
    assert all(0 <= coeff < NTRU_V2_Q for coeff in public_h)
    assert private["f"].count(1) == NTRU_V2_F_PLUS
    assert private["f"].count(-1) == NTRU_V2_F_MINUS
    fp_check = convolution_mod(
        [coeff % 3 for coeff in private["f"]], private["fp"], NTRU_V2_N, 3)
    assert fp_check[0] == 1
    assert not any(fp_check[1:])


def test_embedded_aes256_gcm_matches_independent_backend():
    """The artifact's stdlib AES-GCM is exact, not a lookalike stream."""
    pytest_crypto = pytest.importorskip(
        "cryptography.hazmat.primitives.ciphers.aead")
    aesgcm_cls = pytest_crypto.AESGCM
    crypto_ns = _artifact_crypto_namespace()

    fips_key = bytes.fromhex(
        "000102030405060708090a0b0c0d0e0f"
        "101112131415161718191a1b1c1d1e1f")
    round_keys = crypto_ns["_nx_license_aes_expand_key"](fips_key)
    block = crypto_ns["_nx_license_aes_encrypt_block"](
        bytes.fromhex("00112233445566778899aabbccddeeff"), round_keys)
    assert block.hex() == "8ea2b7ca516745bfeafc49904b496089"

    for size in (0, 1, 15, 16, 17, 63, 64, 65, 127):
        key = bytes((index * 11 + size) & 0xFF for index in range(32))
        iv = bytes((index * 7 + size) & 0xFF for index in range(12))
        plaintext = bytes((index * 37 + size) & 0xFF for index in range(size))
        aad = b"nx-test-aad" + bytes([size])
        embedded = crypto_ns["_nx_license_aesgcm_encrypt"](key, iv, plaintext, aad)
        reference = aesgcm_cls(key).encrypt(iv, plaintext, aad)
        assert embedded == reference
        assert crypto_ns["_nx_license_aesgcm_decrypt"](key, iv, embedded, aad) == plaintext


def test_python_reference_and_embedded_encryptor_roundtrip():
    """Build-side decryption validates the exact artifact encryptor."""
    crypto_ns = _artifact_crypto_namespace()
    private, public_h = generate_sparse_ntru_keypair()
    for trial in range(8):
        token = os.urandom(32)
        e_poly, blob = crypto_ns["_nx_license_ntru_encrypt"](token, public_h)
        assert len(blob) == NTRU_V2_N * 2
        assert decrypt_session_coefficients(private, e_poly) == token, trial
        encoded = [int.from_bytes(blob[i:i + 2], "big") for i in range(0, len(blob), 2)]
        assert encoded == e_poly


def _flip(data, offset):
    out = bytearray(data)
    out[offset] ^= 1
    return bytes(out)


def test_python_artifact_to_javascript_worker_statistical_roundtrip(tmp_path):
    """56 exact-artifact ciphertexts through the exact worker: zero failures.

    Positive lane: 56 random 32-byte session tokens (14,336 message bits)
    are encrypted by the exact embedded Python artifact source, decrypted by
    the exact exported worker decryption function, and then used through the
    worker's AES-GCM request/response path.  The measured bit-error count must
    be zero and every final licence response must open to the expected key.

    Negative lanes: wrong private key, tampered NTRU coefficient, tampered
    AES-GCM tag, legacy length-first envelope, legacy array-shaped key, and
    damaged v2 magic all return 403 rather than falling back or silently
    accepting a mixed deployment.
    """
    node = _node_executable()
    crypto_ns = _artifact_crypto_namespace()
    private, public_h = generate_sparse_ntru_keypair()
    wrong_private, _wrong_public = generate_sparse_ntru_keypair()
    hwid = "license-v2-statistical-hwid"
    final_key = "FINAL-LICENSE-KEY-v2"
    positive_count = 56

    trials = []
    for index in range(positive_count):
        token = os.urandom(32)
        envelope, ntru_blob = crypto_ns["_nx_license_encrypt_request"](
            token, public_h, hwid)
        trials.append({
            "name": "positive-%02d" % index,
            "kind": "positive",
            "sessionToken": token.hex(),
            "envelope": envelope.hex(),
            "ntruBlob": ntru_blob.hex(),
        })

    base_token = os.urandom(32)
    base_envelope, base_blob = crypto_ns["_nx_license_encrypt_request"](
        base_token, public_h, hwid)
    negative_specs = [
        ("wrong-key", base_envelope),
        ("tamper-ntru", _flip(base_envelope, 20)),
        ("tamper-aes-tag", _flip(base_envelope, len(base_envelope) - 1)),
        ("legacy-envelope", base_envelope[len(b"nx-ntru-v2"):]),
        ("legacy-key", base_envelope),
        ("bad-magic", _flip(base_envelope, 0)),
    ]
    for name, envelope in negative_specs:
        trials.append({
            "name": name,
            "kind": name,
            "sessionToken": base_token.hex(),
            "envelope": envelope.hex(),
            "ntruBlob": base_blob.hex(),
        })

    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps({
        "finalKey": final_key,
        "hw": hwid,
        "keyMaterial": private,
        "wrongKeyMaterial": wrong_private,
        "legacyKeyMaterial": [0] * NTRU_V2_N,
        "trials": trials,
    }), encoding="utf-8")
    worker_path = tmp_path / "worker.mjs"
    worker_path.write_text(PHANTOM_NODE_JS, encoding="utf-8")
    probe_path = tmp_path / "probe.mjs"
    probe_path.write_text(r'''
import { webcrypto } from "node:crypto";
import { readFile } from "node:fs/promises";
if (!globalThis.crypto || !globalThis.crypto.subtle || !globalThis.crypto.getRandomValues) {
  Object.defineProperty(globalThis, "crypto", {
    value: webcrypto, configurable: true, writable: true,
  });
}
const { default: worker, nxLicenseV2DecryptSession } = await import("./worker.mjs");
const input = JSON.parse(await readFile("./input.json", "utf8"));
function bytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}
function hex(data) {
  return Array.from(data).map((b) => b.toString(16).padStart(2, "0")).join("");
}
function bitErrors(recovered, expectedHex) {
  if (!recovered) return 256;
  const expected = bytes(expectedHex);
  let errors = 0;
  for (let i = 0; i < 32; i++) {
    let x = recovered[i] ^ expected[i];
    while (x) { errors += x & 1; x >>= 1; }
  }
  return errors;
}
function cPolyFromEnvelope(data) {
  const start = 12;
  const out = new Array(509);
  for (let i = 0; i < 509; i++) out[i] = (data[start + i * 2] << 8) | data[start + i * 2 + 1];
  return out;
}
const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(input.hw));
const licenceKvKey = hex(new Uint8Array(digest));
const results = [];
let totalBitErrors = 0;
let comparedBits = 0;
for (const trial of input.trials) {
  const data = bytes(trial.envelope);
  let keyMaterial = input.keyMaterial;
  if (trial.kind === "wrong-key") keyMaterial = input.wrongKeyMaterial;
  if (trial.kind === "legacy-key") keyMaterial = input.legacyKeyMaterial;
  if (trial.kind === "positive") {
    const recovered = nxLicenseV2DecryptSession(cPolyFromEnvelope(data), keyMaterial);
    totalBitErrors += bitErrors(recovered, trial.sessionToken);
    comparedBits += 256;
  }
  const store = new Map([[licenceKvKey, input.finalKey]]);
  const env = {
    NTRU_PRIV: JSON.stringify(keyMaterial),
    LICENSES: {
      get: async (key) => store.get(key),
      put: async (key, value) => store.set(key, String(value)),
    },
  };
  const response = await worker.fetch(new Request("https://worker.test", {
    method: "POST", body: data,
  }), env);
  const responseBody = new Uint8Array(await response.arrayBuffer());
  results.push({name: trial.name, kind: trial.kind, status: response.status,
                responseHex: hex(responseBody)});
}
console.log(JSON.stringify({results, totalBitErrors, comparedBits}));
''', encoding="utf-8")
    result = subprocess.run([node, str(probe_path)], cwd=tmp_path,
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, (result.stdout, result.stderr)
    output = json.loads(result.stdout)
    positive_results = [item for item in output["results"] if item["kind"] == "positive"]
    negative_results = [item for item in output["results"] if item["kind"] != "positive"]
    assert len(positive_results) == positive_count
    assert output["comparedBits"] == positive_count * 256
    assert output["totalBitErrors"] == 0
    assert all(item["status"] == 200 for item in positive_results), positive_results[:3]
    positive_trials = [trial for trial in trials if trial["kind"] == "positive"]
    for trial, item in zip(positive_trials, positive_results):
        opened = crypto_ns["_nx_license_decrypt_response"](
            bytes.fromhex(trial["sessionToken"]),
            bytes.fromhex(item["responseHex"]),
            bytes.fromhex(trial["ntruBlob"]),
        )
        assert opened == final_key.encode("utf-8")
    assert len(negative_results) == len(negative_specs)
    assert all(item["status"] == 403 for item in negative_results), negative_results


def test_rate_limited_deploy_worker_is_same_crypto_with_rate_block():
    """The two historical worker copies are now one renderer plus one option."""
    plain = PHANTOM_NODE_JS
    rate_limited = _license_worker_js(rate_limited=True)
    for needle in ("nxLicenseV2DecryptSession", "additionalData",
                   "nx-ntru-v2-response", "centred -= NX_LICENSE_V2_Q"):
        assert needle in plain
        assert needle in rate_limited
    assert "CF-Connecting-IP" not in plain
    assert "CF-Connecting-IP" in rate_limited
