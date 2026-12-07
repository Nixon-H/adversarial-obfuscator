"""licensing.py

Purpose:
    A licence token you can sign, hand to a customer, and verify
    offline — the client half of "the client cannot do useful work
    without a server-issued key".

Design:
    A token is a small JSON document plus an Ed25519 signature over its
    canonical form::

        {"payload": {...}, "sig": "<hex>"}

    Canonical means ``json.dumps(payload, sort_keys=True,
    separators=(",", ":"))`` — the same bytes on both sides, no
    whitespace ambiguity.

    Signing is asymmetric on purpose. The build (or a licence server)
    holds the private key; the verifier holds only the public key. A
    customer who extracts the public key from an artefact can check a
    token but cannot mint one — which is the whole point, and the reason
    this does not use the shared HMAC key.

Why offline first:
    A server-issued token needs the customer to reach the server. A
    signed, expiring token works on an air-gapped machine today, and is
    the same token a server would issue later — only the issuer changes.

Not done here:
    * Issuing from a service, revocation lists, and per-customer
      accounts. Those need a deployment, not a module.
    * Checking the token *inside the artefact*. The emitted loader runs
      in the customer's interpreter with no third-party packages, so it
      cannot import ``cryptography``; the loader needs a small
      pure-Python Ed25519 verify (or the check stays build-side). Stated
      plainly rather than pretended.
"""

from __future__ import annotations

import argparse
import hashlib
import json

import os
import sys
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional

SCHEMA = "nixon-licence/1"

#: Env var holding the issuer's Ed25519 private key (hex 32-byte seed).
PRIVATE_KEY_ENV = "NIXON_LICENCE_PRIVATE_KEY"
#: Env var holding the pinned Ed25519 public key (hex 32 bytes).
PUBLIC_KEY_ENV = "NIXON_LICENCE_PUBLIC_KEY"


class LicenceError(Exception):
    """A token that must not be accepted, with the reason why."""


@dataclass(frozen=True)
class Licence:
    licence_id: str
    customer: str
    issued_at: float
    expires_at: float
    features: tuple = field(default_factory=tuple)
    hwid: Optional[str] = None
    watermark: Optional[str] = None
    notes: Optional[str] = None
    # Optional on-chain binding.  This is signed into the payload so the
    # loader can verify ownership without trusting runtime CLI flags.
    chain: Optional[dict] = None
    # Per-licence secret.  The payload key is bound to it at build time
    # (--licence-token) and re-derived from it at run time, so an artefact
    # without its token decrypts to garbage.  It is a *capability*, not a
    # claim: forging a token with other material just yields a key that
    # does not match the ciphertext, so the signature is what stops
    # re-issuing, not what stops decryption.
    key_material: Optional[str] = None
    # The artefact digest the ISSUER signed.  The build writes this value
    # into the artefact and the runtime compares its own self-hash against
    # it.  Because the expected value lives in the Ed25519-signed token and
    # not in the artefact, a patched artefact cannot re-stamp itself: the
    # attacker would have to forge the issuer's signature.
    artifact_digest: Optional[str] = None
    # §2 key versioning: which key generation sealed the builds this token is
    # valid for. SIGNED (it goes through to_payload/canonical), because an
    # unsigned version number would be an attacker-editable label rather than
    # a constraint. None = unversioned token (pre-versioning builds).
    key_version: Optional[int] = None
    # §2 replay protection: a per-token random value, signed, so every issued
    # token has a distinct identity the runtime can remember. Without it a
    # token's identity would have to be its whole body, which cannot
    # distinguish two legitimately identical re-issues.
    nonce: Optional[str] = None

    def to_payload(self) -> dict:
        payload = {
            "schema": SCHEMA,
            "licence_id": self.licence_id,
            "customer": self.customer,
            "issued_at": int(self.issued_at),
            "expires_at": int(self.expires_at),
            "features": sorted(self.features),
        }
        if self.hwid:
            payload["hwid"] = self.hwid
        if self.watermark:
            payload["watermark"] = self.watermark
        if self.notes:
            payload["notes"] = self.notes
        if self.chain:
            payload["chain"] = self.chain
        if self.key_material:
            payload["key_material"] = self.key_material
        if self.artifact_digest:
            payload["artifact_digest"] = self.artifact_digest
        if self.key_version is not None:
            payload["key_version"] = int(self.key_version)
        if self.nonce:
            payload["nonce"] = self.nonce
        return payload

    @classmethod
    def from_payload(cls, payload: dict) -> "Licence":
        try:
            return cls(
                licence_id=payload["licence_id"],
                customer=payload["customer"],
                issued_at=float(payload["issued_at"]),
                expires_at=float(payload["expires_at"]),
                features=tuple(payload.get("features", ())),
                hwid=payload.get("hwid"),
                watermark=payload.get("watermark"),
                notes=payload.get("notes"),
                chain=payload.get("chain"),
                key_material=payload.get("key_material"),
                artifact_digest=payload.get("artifact_digest"),
                key_version=(int(payload["key_version"])
                             if payload.get("key_version") is not None
                             else None),
                nonce=payload.get("nonce"),
            )
        except (KeyError, TypeError, ValueError) as e:
            raise LicenceError(f"malformed licence payload: {e}") from e

    def expired(self, now: Optional[float] = None) -> bool:
        return (now if now is not None else time.time()) >= self.expires_at


def canonical(payload: dict) -> bytes:
    """The exact bytes that get signed — same on both sides."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")


# ── keys ─────────────────────────────────────────────────────────────────

def _ed25519():
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
            Ed25519PublicKey,
        )
    except ImportError as e:  # pragma: no cover - dependency is pinned
        raise LicenceError(
            "licensing needs the 'cryptography' package (it is in requirements.lock)"
        ) from e
    return Ed25519PrivateKey, Ed25519PublicKey


def private_key_from_hex(seed_hex: str):
    Ed25519PrivateKey, _ = _ed25519()
    raw = bytes.fromhex(seed_hex.strip())
    if len(raw) != 32:
        raise LicenceError(f"private key must be 32 bytes, got {len(raw)}")
    return Ed25519PrivateKey.from_private_bytes(raw)


def public_key_from_hex(pub_hex: str):
    _, Ed25519PublicKey = _ed25519()
    raw = bytes.fromhex(pub_hex.strip())
    if len(raw) != 32:
        raise LicenceError(f"public key must be 32 bytes, got {len(raw)}")
    return Ed25519PublicKey.from_public_bytes(raw)


def public_key_hex(private_key) -> str:
    from cryptography.hazmat.primitives import serialization
    return private_key.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    ).hex()


def resolve_private_key(explicit: Optional[str] = None):
    raw = explicit or os.environ.get(PRIVATE_KEY_ENV, "")
    if not raw:
        raise LicenceError(
            f"no private key: pass --key-hex or set {PRIVATE_KEY_ENV}"
        )
    return private_key_from_hex(raw)


def _read_key_file(path: str) -> str:
    """Read a hex private key from a file (or '-' for stdin).

    LA-1428: the secure alternative to --key-hex, whose argument list is
    visible in process listings and shell history."""
    try:
        if path == "-":
            data = sys.stdin.read()
        else:
            with open(path, "r", encoding="utf-8") as fh:
                data = fh.read()
    except OSError as e:
        raise LicenceError(f"could not read key file {path!r}: {e}")
    return data.strip()


def resolve_private_key_cli(key_hex: Optional[str], key_file: Optional[str] = None):
    """CLI private-key resolution with the leakage warning.

    --key-hex keeps working (no breakage) but its use is loud: command
    lines are visible to other local users and land in shell history,
    so a private signing key must travel by file, stdin, or env var."""
    if key_file:
        return private_key_from_hex(_read_key_file(key_file))
    if key_hex:
        print(
            f"WARNING: --key-hex exposes the private signing key in process "
            f"lists and shell history -- use --key-file, stdin, or "
            f"${PRIVATE_KEY_ENV} instead",
            file=sys.stderr,
        )
    return resolve_private_key(key_hex)


def resolve_public_key(explicit: Optional[str] = None):
    raw = explicit or os.environ.get(PUBLIC_KEY_ENV, "")
    if not raw:
        raise LicenceError(
            f"no public key: pass --pubkey-hex or set {PUBLIC_KEY_ENV}"
        )
    return public_key_from_hex(raw)


# ── issue / verify ───────────────────────────────────────────────────────

def issue(licence: Licence, private_key) -> str:
    """Sign a licence and return the token.

    A licence without key material gets a fresh 32-byte secret here, so
    every issued token can bind a payload key.  Pass an explicit value
    only when re-issuing the same licence (the key material is what an
    already-shipped artefact was built against; changing it invalidates
    that build).
    """
    payload = licence.to_payload()
    if not payload.get("key_material"):
        # Derived, not random: issuing the same licence twice must produce the
        # same token (the documented property).
        #
        # Be precise about what is secret here, because an audit read the old
        # wording -- "the material has to stay secret" -- as a defect. The
        # ISSUER SEED stays secret: it is an input to sha256 and is not
        # recoverable from the digest, so a token leaks nothing about it. The
        # derived material itself ships in the signed payload, in the clear, by
        # design: it is the credential the licensee must present to unlock the
        # artefact (see pipeline.py, which masks the payload key with
        # sha256("nx-customer:" + key_material)). An artefact without its token
        # decrypts to garbage precisely because the mask is unavailable.
        # Licence is frozen, so the value lives in the payload we sign.
        try:
            seed = private_key.private_bytes_raw()
        except Exception:  # pragma: no cover - non-cryptography key objects
            seed = b""
        if not seed:  # pragma: no cover - keeps the derivation total
            raise LicenceError("issuer key exposes no raw seed to derive from")
        payload["key_material"] = hashlib.sha256(
            b"nx-licence-key:" + licence.licence_id.encode("utf-8")
            + b":" + licence.customer.encode("utf-8") + b":" + seed).hexdigest()
    signed = canonical(payload)
    signature = private_key.sign(signed)
    return json.dumps({
        "payload": payload,
        "sig": signature.hex(),
    }, separators=(",", ":"))


def verify(
    token: str,
    public_key,
    *,
    now: Optional[float] = None,
    hwid: Optional[str] = None,
    required_features: Iterable[str] = (),
    required_key_version: Optional[int] = None,
    replay_ledger=None,
    key_policy=None,
    revocation_list=None,
    previous_revocation_issued_at: int = 0,
) -> Licence:
    """Verify a token or raise LicenceError saying exactly why.

    ``required_key_version`` (§2 key versioning): when set, a token sealed for
    a different key generation is refused. The version lives in the SIGNED
    payload, so it cannot be edited to satisfy this check.

    ``replay_ledger`` (§2 replay protection): an object with
    ``check_and_record(identity) -> bool``. When supplied, a token whose
    identity was already presented inside the ledger's window is refused.
    Pass ``obfuscator.licence_replay.ReplayLedger()`` for the on-disk default.

    ``key_policy`` (§2 key rotation): a VERIFIED policy dict (as returned by
    ``key_lifecycle.read_key_policy``) naming the current and minimum accepted
    key generations. A token for a retired generation is refused even though
    its signature still verifies -- the difference between "validly signed" and
    "currently accepted".

    ``revocation_list`` (§2 licence revocation): a VERIFIED list dict (from
    ``read_revocation_list``). A token whose id or nonce appears is refused.
    ``previous_revocation_issued_at`` is the caller's locally persisted
    high-water mark for revocation lists. It is passed through to
    ``check_revoked`` so an older signed list cannot un-revoke a licence after
    a newer list has been seen. Client-side rollback protection still depends
    on the caller preserving that high-water state.

    All four are OPT-IN so existing callers keep their behaviour; the loader
    turns them on. None is a server-side guarantee -- see licence_replay and
    key_lifecycle for what a client-side check can and cannot do.
    """
    try:
        doc = json.loads(token)
        payload = doc["payload"]
        signature = bytes.fromhex(doc["sig"])
    except (ValueError, KeyError, TypeError) as e:
        raise LicenceError(f"not a licence token: {e}") from e
    if not isinstance(payload, dict):
        raise LicenceError(
            "malformed licence payload: expected an object, got "
            f"{type(payload).__name__}")

    if payload.get("schema") != SCHEMA:
        raise LicenceError(f"unsupported licence schema: {payload.get('schema')!r}")

    # A key in the wrong form (hex text, raw bytes, a private key) fails
    # closed either way, but as a misleading "signature does not verify".
    # Name the real defect so integration mistakes surface at the boundary.
    if not callable(getattr(public_key, "verify", None)):
        raise LicenceError(
            "public_key must be an Ed25519 public key object, got "
            f"{type(public_key).__name__} — use public_key_from_hex() for hex text")
    try:
        public_key.verify(signature, canonical(payload))
    except LicenceError:
        raise
    except Exception as e:  # InvalidSignature and friends
        raise LicenceError("signature does not verify") from e

    licence = Licence.from_payload(payload)
    moment = now if now is not None else time.time()

    if licence.issued_at > moment + 300:
        raise LicenceError(
            f"licence is not valid yet (issued {int(licence.issued_at)}, now {int(moment)})"
        )
    if licence.expired(moment):
        raise LicenceError(
            f"licence expired at {int(licence.expires_at)} (now {int(moment)})"
        )
    if licence.hwid:
        # FAIL CLOSED. The old condition also required `hwid is not None`, so
        # verifying without --hwid skipped the machine binding entirely: a
        # machine-locked licence validated on any host as long as the caller
        # simply did not supply one. A binding that disappears when the verifier
        # is lazy is not a binding.
        if hwid is None:
            raise LicenceError(
                f"licence is bound to a machine (want {licence.hwid!r}) but no "
                "hwid was supplied to the verifier"
            )
        if licence.hwid != hwid:
            raise LicenceError(
                f"licence is bound to a different machine (want {licence.hwid!r})"
            )
    missing = sorted(set(required_features) - set(licence.features))
    if missing:
        raise LicenceError(f"licence does not grant: {', '.join(missing)}")
    # §2 key versioning. Checked AFTER the signature so the value is trusted.
    if required_key_version is not None:
        from obfuscator.licence_replay import check_key_version
        try:
            check_key_version(licence.key_version, required_key_version)
        except ValueError as exc:
            raise LicenceError(str(exc)) from exc
    # §2 key rotation: a signed-but-retired generation is not accepted.
    if key_policy is not None:
        from obfuscator.key_lifecycle import KeyPolicyError, check_generation
        try:
            check_generation(licence.key_version, key_policy)
        except KeyPolicyError as exc:
            raise LicenceError(str(exc)) from exc
    # §2 licence revocation: checked before replay so a revoked token is
    # reported as revoked rather than as a replay on its second attempt.
    if revocation_list is not None:
        from obfuscator.key_lifecycle import RevocationError, check_revoked
        try:
            check_revoked(payload, revocation_list,
                           previous_issued_at=previous_revocation_issued_at)
        except RevocationError as exc:
            raise LicenceError(str(exc)) from exc
    # §2 replay protection. Identity is the signed nonce, so two distinct
    # tokens never collide; a re-presented token does.
    if replay_ledger is not None:
        from obfuscator.licence_replay import token_identity
        identity = token_identity(payload)
        try:
            fresh = replay_ledger.check_and_record(identity, now=moment)
        except TypeError:
            fresh = replay_ledger.check_and_record(identity)
        if not fresh:
            raise LicenceError(
                "licence token replayed: this token was already presented "
                "inside the ledger window")
    return licence


def _hex_address(value) -> bool:
    """True only for a canonical 20-byte hex address shape."""
    return (isinstance(value, str) and value.startswith("0x")
            and len(value) == 42
            and all(ch in "0123456789abcdefABCDEF" for ch in value[2:]))


def chain_owner_of(
    rpc_url: str,
    contract_address: str,
    token_id: int,
    expected_chain_id=None,
    *,
    ssl_context=None,
) -> str:
    """Read the current owner of an ERC-721 licence token.

    This is a read-only ``eth_call``.  It never sends a transaction and
    never requires a wallet key.  The RPC endpoint is taken from the
    signed licence payload, so a runtime caller cannot point the check at
    an arbitrary fake node.
    """
    import json as _json
    import urllib.request as _request

    # RPC TRANSPORT POLICY (2026-11-24, benchmark requirement).
    #
    # Production MUST be https: a plaintext RPC endpoint lets a network
    # attacker rewrite the eth_call result, which would make the on-chain
    # ownership check worthless.
    #
    # Development/simulation MUST be able to use a local node, and a local
    # node speaks plain HTTP (Anvil on http://127.0.0.1:8545). The previous
    # rule was `startswith("https://")`, so a local chain could NEVER be
    # exercised -- the whole on-chain licence path was untestable without
    # spending real gas, and therefore went unbenchmarked.
    #
    # The rule below admits plain HTTP ONLY for a loopback literal. Loopback
    # is not network-reachable, so the plaintext-interception argument does
    # not apply to it; anything else still has to be https. `localhost` is
    # deliberately NOT accepted as a hostname: it resolves through the
    # resolver and can be pointed elsewhere, whereas 127.0.0.0/8 and ::1 are
    # checked as literals.
    def _transport_ok(url):
        if url.startswith("https://"):
            return True
        if not url.startswith("http://"):
            return False
        try:
            from urllib.parse import urlsplit
            host = (urlsplit(url).hostname or "").strip().lower()
        except ValueError:
            return False
        if host in ("127.0.0.1", "::1"):
            return True
        # 127.0.0.0/8 -- parse the octets and require a valid dotted quad, so
        # "127.evil.com" and "127.0.0.1.example.com" fail the quad check
        # rather than passing a string-prefix test.
        parts = host.split(".")
        if len(parts) == 4 and parts[0] == "127":
            try:
                if all(0 <= int(p) <= 255 for p in parts):
                    return True
            except ValueError:
                return False
        return False

    if not _transport_ok(rpc_url):
        raise ValueError(
            "licence chain RPC must use HTTPS (plain HTTP is accepted only "
            "for a loopback literal, for local chain simulation)")
    if not _hex_address(contract_address):
        raise ValueError("licence chain contract must be a 20-byte hex address")

    # Build a per-call opener for HTTPS. urllib's module-level urlopen()
    # caches a global opener; once any earlier HTTPS call has constructed it,
    # changing SSL_CERT_FILE later in the process has no effect. Licence
    # verification must honor the CA bundle configured for this verification,
    # not whichever TLS context happened to be created first.
    _opener = None
    if rpc_url.startswith("https://"):
        import ssl as _ssl
        # Tests and embedding applications can pass a purpose-built context;
        # production default verification is unchanged when they do not.
        # This keeps trust roots request-scoped instead of requiring callers
        # to mutate process-global SSL_CERT_FILE state (LA-1360).
        _opener = _request.build_opener(
            _request.HTTPSHandler(context=ssl_context or _ssl.create_default_context()))

    def _rpc(method, params):
        body = _json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }, separators=(",", ":")).encode("utf-8")
        req = _request.Request(
            rpc_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "Nixon-H-Licence/1",
            },
            method="POST",
        )
        open_fn = _opener.open if _opener is not None else _request.urlopen
        with open_fn(req, timeout=20) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise RuntimeError("licence chain RPC response exceeds 1 MiB")
        try:
            document = _json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise RuntimeError("licence chain RPC returned malformed JSON") from exc
        if not isinstance(document, dict):
            raise RuntimeError("licence chain RPC returned a non-object response")
        if document.get("jsonrpc") != "2.0" or document.get("id") != 1:
            raise RuntimeError("licence chain RPC returned a mismatched JSON-RPC envelope")
        if document.get("error"):
            raise RuntimeError(str(document["error"]))
        return document.get("result")

    if expected_chain_id is not None:
        result = _rpc("eth_chainId", [])
        if not isinstance(result, str) or not result:
            raise RuntimeError(
                f"licence chain RPC returned no chain id: {result!r}")
        if int(result, 16) != int(expected_chain_id):
            raise RuntimeError(
                f"licence chain mismatch: want {int(expected_chain_id)}, got {int(result, 16)}"
            )

    calldata = "0x6352211e" + int(token_id).to_bytes(32, "big").hex()
    result = _rpc("eth_call", [{"to": contract_address, "data": calldata}, "latest"])
    if (not isinstance(result, str) or len(result) != 66
            or not result.startswith("0x")
            or any(ch not in "0123456789abcdefABCDEF" for ch in result[2:])):
        raise RuntimeError("licence ownerOf returned a malformed ABI address word")
    word = result[2:]
    if word[:24] != "0" * 24:
        raise RuntimeError("licence ownerOf returned a non-canonical ABI address word")
    return "0x" + word[-40:]


def parse_chain_spec(items: Iterable[str]) -> dict:
    """Parse ``--chain key=value ...`` into signed chain metadata."""
    chain: dict = {}
    for item in items:
        if "=" not in item:
            raise LicenceError(f"invalid --chain entry {item!r}: expected key=value")
        key, value = item.split("=", 1)
        key = key.strip().replace("-", "_")
        value = value.strip()
        if not key or not value:
            raise LicenceError(f"invalid --chain entry {item!r}")
        chain[key] = value
    for required in ("contract", "token_id", "owner", "chain_id"):
        if required not in chain:
            raise LicenceError(f"--chain is missing required field: {required}")
    chain.setdefault("rpc", "https://ethereum-rpc.publicnode.com")
    if not _hex_address(chain["contract"]):
        raise LicenceError("--chain contract must be a 20-byte hex address")
    if not _hex_address(chain["owner"]):
        raise LicenceError("--chain owner must be a 20-byte hex address")
    try:
        chain_id = int(str(chain["chain_id"]), 0)
        token_id = int(str(chain["token_id"]), 0)
    except (TypeError, ValueError) as exc:
        raise LicenceError("--chain chain-id and token-id must be integers") from exc
    if chain_id <= 0 or token_id < 0:
        raise LicenceError("--chain chain-id must be positive and token-id non-negative")
    return chain


# ── files ────────────────────────────────────────────────────────────────

def load_token(path: str) -> str:
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def save_token(token: str, path: str) -> str:
    # mkstemp creates a unique 0600 file in the destination directory, so
    # a pre-created predictable ".tmp" (or a symlink planted there) cannot
    # control the mode or the target.  os.replace is atomic on the same
    # filesystem.
    import tempfile
    directory = os.path.dirname(os.path.abspath(path)) or "."
    fd, tmp = tempfile.mkstemp(
        prefix=os.path.basename(path) + ".", dir=directory)
    try:
        try:
            os.fchmod(fd, 0o600)
        except (AttributeError, OSError):
            os.chmod(tmp, 0o600)
        data = memoryview((token + "\n").encode("utf-8"))
        while data:
            written = os.write(fd, data)
            if written <= 0:
                raise OSError("short write while saving licence token")
            data = data[written:]
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    return path


# ── CLI ──────────────────────────────────────────────────────────────────

def _parse_features(text: Optional[str]) -> tuple:
    if not text:
        return ()
    return tuple(sorted({f.strip() for f in text.split(",") if f.strip()}))


def _read_digest_arg(value: Optional[str]) -> Optional[str]:
    """Accept a literal digest or `@path` (read the digest from a file)."""
    if not value:
        return None
    v = value.strip()
    if v.startswith("@"):
        with open(v[1:], encoding="utf-8") as fh:
            v = fh.read().strip()
    if v and (len(v) != 64 or any(c not in "0123456789abcdef" for c in v.lower())):
        raise LicenceError(
            "--artifact-digest must be a 64-hex sha256 digest (got %r)" % (v[:20],))
    return v.lower() or None


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="python3 -m obfuscator.licensing",
        description="Issue and verify offline licence tokens (Ed25519).",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_issue = sub.add_parser("issue", help="sign a licence token")
    p_issue.add_argument("--key-hex", default=None, help=f"issuer seed (hex); default ${PRIVATE_KEY_ENV} -- WARNING: visible in process lists")
    p_issue.add_argument("--key-file", default=None, help="file holding the issuer seed hex ('-' for stdin); the secure alternative to --key-hex")
    p_issue.add_argument("--customer", required=True)
    p_issue.add_argument("--licence-id", default=None, help="default: generated from customer+time")
    p_issue.add_argument("--days", type=float, default=30.0, help="validity in days (default 30)")
    p_issue.add_argument("--features", default=None, help="comma-separated")
    p_issue.add_argument("--hwid", default=None, help="bind to this machine id")
    p_issue.add_argument("--watermark", default=None, help="per-customer watermark id")
    p_issue.add_argument("--notes", default=None)
    p_issue.add_argument(
        "--chain",
        nargs="+",
        default=None,
        metavar="KEY=VALUE",
        help=(
            "bind the licence to an ERC-721 token: contract=0x... "
            "token-id=1 owner=0x... chain-id=1 [rpc=https://...] "
            "[explorer=https://...]  (contract, token-id, owner and "
            "chain-id are required: the chain metadata is signed, so the "
            "chain id must be explicit rather than silently defaulted)"
        ),
    )
    p_issue.add_argument(
        "--artifact-digest", default=None,
        help=("pin the artefact's self-hash into the SIGNED token. The build "
              "writes this value into the artefact and the runtime compares "
              "its own self-hash against it, so a patched artefact cannot "
              "re-stamp itself without the issuer's key. Use "
              "`issue --artifact-digest @file` to read the digest from a file."))
    p_issue.add_argument("--out", default=None, help="write the token here")

    p_verify = sub.add_parser("verify", help="check a token")
    p_verify.add_argument("token", help="token file")
    p_verify.add_argument("--pubkey-hex", default=None, help=f"pinned public key; default ${PUBLIC_KEY_ENV}")
    p_verify.add_argument("--hwid", default=None)
    p_verify.add_argument("--require", default=None, help="comma-separated features required")

    p_show = sub.add_parser("pubkey", help="print the public key for a seed")
    p_show.add_argument("--key-hex", default=None)
    p_show.add_argument("--key-file", default=None, help="file holding the seed hex ('-' for stdin)")

    opts = parser.parse_args(argv)

    try:
        if opts.cmd == "issue":
            private_key = resolve_private_key_cli(opts.key_hex, getattr(opts, "key_file", None))
            now = time.time()
            licence_id = opts.licence_id or f"{opts.customer}-{int(now)}"
            licence = Licence(
                licence_id=licence_id,
                customer=opts.customer,
                issued_at=now,
                expires_at=now + opts.days * 86400,
                features=_parse_features(opts.features),
                hwid=opts.hwid,
                watermark=opts.watermark,
                notes=opts.notes,
                chain=parse_chain_spec(opts.chain) if opts.chain else None,
                artifact_digest=_read_digest_arg(opts.artifact_digest),
            )
            token = issue(licence, private_key)
            if opts.out:
                save_token(token, opts.out)
                print(f"wrote {opts.out} (licence {licence_id}, expires {int(licence.expires_at)})")
            else:
                print(token)
            return 0

        if opts.cmd == "verify":
            public_key = resolve_public_key(opts.pubkey_hex)
            licence = verify(
                load_token(opts.token),
                public_key,
                hwid=opts.hwid,
                required_features=_parse_features(opts.require),
            )
            print(
                f"OK licence={licence.licence_id} customer={licence.customer!r} "
                f"expires={int(licence.expires_at)} features={','.join(licence.features) or '-'}"
            )
            return 0

        if opts.cmd == "pubkey":
            print(public_key_hex(resolve_private_key_cli(opts.key_hex, getattr(opts, "key_file", None))))
            return 0
    except LicenceError as e:
        print(f"REJECTED: {e}", file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
