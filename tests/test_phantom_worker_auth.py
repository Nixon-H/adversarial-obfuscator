"""Cloudflare worker authentication and licence-key generation regressions."""
import ast
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from obfuscator.core.pipeline import PHANTOM_NODE_JS
from obfuscator.core.sources import LICENSE_NETWORK_CRYPTO_SOURCE


def _node_executable():
    """Return a usable Node.js runtime or fail the environment explicitly.

    Silently skipping this test removes the strongest authentication
    regression on minimal hosts.  Node is therefore a declared requirement of
    this security test, not an optional convenience.  The operator's nvm
    installation is accepted when PATH is not configured.
    """
    candidates = [shutil.which("node"),
                  "/home/nixon/.config/nvm/versions/node/v22.23.2/bin/node"]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            probe = subprocess.run([candidate, "--version"], capture_output=True, text=True)
            if probe.returncode == 0:
                return candidate
    raise AssertionError(
        "Node.js is required for the AES-GCM worker authentication regression; "
        "install it or fix PATH instead of losing this security coverage")


def _artifact_crypto_namespace():
    ns = {}
    exec(compile(LICENSE_NETWORK_CRYPTO_SOURCE, "<license-network>", "exec"), ns)
    return ns


def test_gcm_authentication_failure_cannot_use_fallback(tmp_path):
    """Valid NTRU plus a tampered AES-GCM tag must fail, never fall back.

    Positive control first: the exact artifact encryption path reaches the
    exact worker JavaScript with status 200.  The negative control then flips
    one tag bit.  If the worker still contains any unauthenticated fallback it
    reaches the licence lookup and returns 200; a correct worker returns 403.
    """
    from obfuscator.core.pipeline import _generate_sparse_ntru_keypair

    node = _node_executable()
    crypto_ns = _artifact_crypto_namespace()
    private, public_text = _generate_sparse_ntru_keypair()
    public_key = ast.literal_eval(public_text)
    session_token = os.urandom(32)
    hwid = "phantom-auth-probe"
    envelope, _ntru_blob = crypto_ns["_nx_license_encrypt_request"](
        session_token, public_key, hwid)
    tampered = bytearray(envelope)
    tampered[-1] ^= 1
    input_json = tmp_path / "input.json"
    input_json.write_text(json.dumps({
        "keyMaterial": private,
        "hw": hwid,
        "finalKey": "FINALKEY-phantom",
        "goodEnvelope": envelope.hex(),
        "tamperedEnvelope": bytes(tampered).hex(),
    }), encoding="utf-8")
    worker = tmp_path / "worker.mjs"
    worker.write_text(PHANTOM_NODE_JS, encoding="utf-8")
    probe = tmp_path / "probe.mjs"
    probe.write_text(r'''
import { webcrypto } from "node:crypto";
import { readFile } from "node:fs/promises";
if (!globalThis.crypto || !globalThis.crypto.subtle || !globalThis.crypto.getRandomValues) {
  Object.defineProperty(globalThis, "crypto", {
    value: webcrypto, configurable: true, writable: true,
  });
}
const { default: worker } = await import("./worker.mjs");
const input = JSON.parse(await readFile("./input.json", "utf8"));
function bytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}
function hex(data) {
  return Array.from(data).map((b) => b.toString(16).padStart(2, "0")).join("");
}
const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(input.hw));
const licenceKey = hex(new Uint8Array(digest));
const store = new Map([[licenceKey, input.finalKey]]);
const env = {
  NTRU_PRIV: JSON.stringify(input.keyMaterial),
  LICENSES: {
    get: async (key) => store.get(key),
    put: async (key, value) => store.set(key, String(value)),
  },
};
async function post(envelopeHex) {
  const response = await worker.fetch(new Request("https://worker.test", {
    method: "POST", body: bytes(envelopeHex),
  }), env);
  await response.arrayBuffer();
  return response.status;
}
console.log(JSON.stringify({good: await post(input.goodEnvelope),
                            tampered: await post(input.tamperedEnvelope)}));
''', encoding="utf-8")
    result = subprocess.run([node, str(probe)], cwd=tmp_path,
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, (result.stdout, result.stderr)
    statuses = json.loads(result.stdout)
    assert statuses["good"] == 200, statuses
    assert statuses["tampered"] == 403, statuses


def test_cloudflare_worker_bindings_use_secret_text(monkeypatch):
    """Private worker key material must not be deployed as visible plain_text."""
    import obfuscator.core.pipeline as pipeline

    captured = {}

    class DummyResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"{}"

    def fake_checked_urlopen(*args, **kwargs):
        captured["data"] = kwargs.get("data", b"")
        return DummyResponse()

    deployer = pipeline.CloudflareDeployer("token", "account")
    deployer.get_kv_id = lambda: "kv-id"
    deployer._req = lambda method, endpoint, data=None: {
        "result": {"subdomain": "example"}, "success": True}
    monkeypatch.setattr(pipeline, "checked_urlopen", fake_checked_urlopen)

    private, _public = pipeline._generate_sparse_ntru_keypair()
    url = deployer.deploy_master("x" * 64, ntru_priv=private)
    assert url == "https://nixon-master-node.example.workers.dev"
    match = re.search(rb'\r\n\r\n(\{.*?\})\r\n--', captured["data"], re.S)
    assert match, "multipart metadata not found in worker upload"
    metadata = json.loads(match.group(1).decode("utf-8"))
    bindings = {item["name"]: item for item in metadata["bindings"]}
    assert bindings["SECRET_KEY"]["type"] == "secret_text"
    assert bindings["NTRU_PRIV"]["type"] == "secret_text"
    deployed_key = json.loads(bindings["NTRU_PRIV"]["text"])
    assert deployed_key["scheme"] == "nx-ntru-v2"
    assert len(deployed_key["f"]) == 509
    assert len(deployed_key["fp"]) == 509
    assert all(item["type"] != "plain_text"
               for item in bindings.values() if item["name"] != "LICENSES")


def test_cloudflare_worker_deployment_refuses_legacy_or_missing_key():
    """A missing fp is a permanently broken edge, not a degraded deployment."""
    import obfuscator.core.pipeline as pipeline

    deployer = pipeline.CloudflareDeployer("token", "account")
    deployer.get_kv_id = lambda: "kv-id"
    assert deployer.deploy_master("x" * 64, ntru_priv=None) is None
    assert deployer.deploy_master("x" * 64, ntru_priv=[1, -1, 0]) is None


def test_cloud_licence_private_key_generation_is_not_seed_reduced(monkeypatch):
    """Runtime control: real v2 keys differ; seeded draws do not.

    Positive control: two production helper invocations produce distinct,
    correctly weighted fixed-trinary private keys.  Negative control: when
    SystemRandom is replaced by a fixed-seed PRNG the same invocation pattern
    collides, showing this test discriminates the audited defect rather than
    merely matching source text.
    """
    import ast
    import random
    from obfuscator.core import pipeline
    from obfuscator.core.license_ntru import validate_private_key_object

    real_system_random = pipeline.secrets.SystemRandom
    monkeypatch.setattr(pipeline.secrets, "SystemRandom", lambda: random.Random(7))
    seeded_a, _ = pipeline._generate_sparse_ntru_keypair()
    seeded_b, _ = pipeline._generate_sparse_ntru_keypair()
    assert seeded_a == seeded_b, "negative-control seeded sampler must collide"
    monkeypatch.setattr(pipeline.secrets, "SystemRandom", real_system_random)

    priv_a, pub_a_text = pipeline._generate_sparse_ntru_keypair()
    priv_b, _ = pipeline._generate_sparse_ntru_keypair()
    assert priv_a["scheme"] == "nx-ntru-v2"
    assert validate_private_key_object(priv_a)
    f_poly = priv_a["f"]
    assert len(f_poly) == 509
    assert sorted(set(f_poly)) == [-1, 0, 1]
    assert f_poly.count(1) == 127
    assert f_poly.count(-1) == 126
    assert priv_a != priv_b, "production key draws must be independent OS-backed samples"
    pub_a = ast.literal_eval(pub_a_text)
    assert len(pub_a) == 509
    assert all(0 <= coeff < 2048 for coeff in pub_a)


def test_local_master_key_write_is_atomic_private_and_symlink_safe(tmp_path):
    import stat
    from obfuscator.core.pipeline import _write_private_key_file

    victim = tmp_path / "victim"
    victim.write_text("keep", encoding="utf-8")
    target = tmp_path / ".nixon_key_test"
    target.symlink_to(victim)
    _write_private_key_file(str(target), "test-secret")
    assert victim.read_text(encoding="utf-8") == "keep"
    assert not target.is_symlink()
    assert target.read_text(encoding="utf-8") == "test-secret"
    mode = stat.S_IMODE(os.stat(str(target)).st_mode)
    assert mode & 0o077 == 0, oct(mode)
