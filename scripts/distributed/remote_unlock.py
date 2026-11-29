import hashlib
import hmac
import json
import os
import socket
import struct
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional

try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag
except ImportError:  # pragma: no cover - environment without cryptography
    AESGCM = None
    InvalidTag = ValueError

_AAD = b"nixon-remote-unlock/1"


def _as_bytes(value) -> Optional[bytes]:
    if value is None:
        return None
    if isinstance(value, bytes):
        return value
    return str(value).encode("utf-8")


def _seal_message(obj: dict, key: bytes) -> bytes:
    if AESGCM is None:
        raise RuntimeError(
            "remote unlock network transport requires cryptography (AES-GCM); "
            "refusing to send a plaintext secret")
    nonce = os.urandom(12)
    body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
    return nonce + AESGCM(key).encrypt(nonce, body, _AAD)


def _open_message(blob: bytes, key: bytes) -> dict:
    if AESGCM is None:
        raise RuntimeError("remote unlock network transport requires cryptography")
    if len(blob) < 13:
        raise ValueError("short sealed message")
    nonce, ciphertext = blob[:12], blob[12:]
    body = AESGCM(key).decrypt(nonce, ciphertext, _AAD)
    return json.loads(body.decode("utf-8"))


@dataclass
class UnlockToken:
    fragment_id: int
    token: bytes
    expires_at: float
    signature: bytes

    def to_dict(self) -> dict:
        return {
            "fragment_id": self.fragment_id,
            "token": self.token.hex(),
            "expires_at": self.expires_at,
            "signature": self.signature.hex(),
        }

    @classmethod
    def from_dict(cls, d: dict) -> "UnlockToken":
        return cls(
            fragment_id=d["fragment_id"],
            token=bytes.fromhex(d["token"]),
            expires_at=d["expires_at"],
            signature=bytes.fromhex(d["signature"]),
        )


class RemoteUnlockServer:
    def __init__(self, server_secret: Optional[bytes] = None, token_ttl: float = 30.0,
                 enrollment_token: Optional[bytes] = None,
                 transport_key: Optional[bytes] = None):
        self.server_secret = server_secret or os.urandom(32)
        self.token_ttl = token_ttl
        # The enrollment token authenticates a registration. The transport key
        # encrypts every network message. Both are configuration inputs; the
        # defaults are ephemeral so a local server/client pair still works, and
        # a real deployment must supply them through the environment.
        self.enrollment_token = (
            _as_bytes(enrollment_token)
            or _as_bytes(os.environ.get("NIXON_REMOTE_UNLOCK_ENROLL"))
            or os.urandom(32)
        )
        self.transport_key = (
            _as_bytes(transport_key)
            or _as_bytes(os.environ.get("NIXON_REMOTE_UNLOCK_TRANSPORT"))
            or os.urandom(32)
        )
        self._issued_tokens: Dict[int, UnlockToken] = {}
        self._client_secrets: Dict[bytes, bytes] = {}
        self._lock = threading.Lock()
        self._server_socket: Optional[socket.socket] = None
        self._running = False
        self._port: int = 0

    def register_client(self, client_id: bytes, client_secret: bytes):
        with self._lock:
            self._client_secrets[client_id] = client_secret

    def validate_request(self, fragment_id: int, client_id: bytes, request_sig: bytes) -> bool:
        client_secret = self._client_secrets.get(client_id)
        if client_secret is None:
            return False
        data = struct.pack(">I", fragment_id) + client_id
        expected = hmac.new(client_secret, data, hashlib.sha256).digest()
        return hmac.compare_digest(request_sig, expected)

    def issue_token(self, fragment_id: int, client_id: bytes) -> Optional[UnlockToken]:
        token_data = struct.pack(">I", fragment_id) + client_id + struct.pack(">d", time.time())
        token = hashlib.sha256(self.server_secret + token_data).digest()
        expires_at = time.time() + self.token_ttl
        sig_data = struct.pack(">I", fragment_id) + token + struct.pack(">d", expires_at)
        signature = hmac.new(self.server_secret, sig_data, hashlib.sha256).digest()
        ut = UnlockToken(
            fragment_id=fragment_id,
            token=token,
            expires_at=expires_at,
            signature=signature,
        )
        with self._lock:
            self._issued_tokens[fragment_id] = ut
        return ut

    def verify_token(self, token: UnlockToken) -> bool:
        if time.time() > token.expires_at:
            return False
        sig_data = struct.pack(">I", token.fragment_id) + token.token + struct.pack(">d", token.expires_at)
        expected = hmac.new(self.server_secret, sig_data, hashlib.sha256).digest()
        return hmac.compare_digest(token.signature, expected)

    def get_token(self, fragment_id: int) -> Optional[UnlockToken]:
        with self._lock:
            return self._issued_tokens.get(fragment_id)

    def _handle_client(self, conn: socket.socket):
        try:
            data = b""
            while True:
                chunk = conn.recv(4096)
                if not chunk:
                    break
                data += chunk
                if len(data) > 65536:
                    break
            if not data:
                return
            msg = _open_message(data, self.transport_key)
            action = msg.get("action")
            if action == "register":
                client_id = bytes.fromhex(msg["client_id"])
                expected_auth = hmac.new(
                    self.enrollment_token, client_id, hashlib.sha256).hexdigest()
                if not hmac.compare_digest(str(msg.get("auth", "")), expected_auth):
                    response = {"status": "error", "reason": "enrollment_auth_failed"}
                else:
                    client_secret = bytes.fromhex(msg["client_secret"])
                    self.register_client(client_id, client_secret)
                    response = {"status": "ok"}
            elif action == "request_token":
                fragment_id = msg["fragment_id"]
                client_id = bytes.fromhex(msg["client_id"])
                request_sig = bytes.fromhex(msg["signature"])
                if not self.validate_request(fragment_id, client_id, request_sig):
                    response = {"status": "error", "reason": "validation_failed"}
                else:
                    token = self.issue_token(fragment_id, client_id)
                    if token is None:
                        response = {"status": "error", "reason": "token_issuance_failed"}
                    else:
                        response = {"status": "ok", "token": token.to_dict()}
            else:
                response = {"status": "error", "reason": "unknown_action"}
            conn.sendall(_seal_message(response, self.transport_key))
        except Exception:
            pass
        finally:
            conn.close()

    def start(self, host: str = "127.0.0.1", port: int = 0) -> int:
        self._server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server_socket.bind((host, port))
        self._server_socket.listen(5)
        self._server_socket.settimeout(1.0)
        self._port = self._server_socket.getsockname()[1]
        self._running = True

        def accept_loop():
            while self._running:
                try:
                    conn, addr = self._server_socket.accept()
                    t = threading.Thread(target=self._handle_client, args=(conn,), daemon=True)
                    t.start()
                except socket.timeout:
                    continue
                except OSError:
                    break

        t = threading.Thread(target=accept_loop, daemon=True)
        t.start()
        return self._port

    def stop(self):
        self._running = False
        if self._server_socket is not None:
            try:
                self._server_socket.close()
            except OSError:
                pass
            self._server_socket = None


class RemoteUnlockClient:
    def __init__(self, local_secret: Optional[bytes] = None):
        self.local_secret = local_secret or os.urandom(32)
        self._cached_tokens: Dict[int, UnlockToken] = {}
        self._cached_keys: Dict[int, bytes] = {}
        self._server: Optional[RemoteUnlockServer] = None
        self._client_id: bytes = os.urandom(16)
        self._host: Optional[str] = None
        self._port: Optional[int] = None

    def bind_server(self, server: RemoteUnlockServer):
        self._server = server
        server.register_client(self._client_id, self.local_secret)

    def connect(self, host: str, port: int, server: RemoteUnlockServer):
        self._host = host
        self._port = port
        self._server = server
        # Registration must be ACKNOWLEDGED before connect() returns.
        #
        # The previous version sent the register message and closed the socket
        # immediately, without reading the reply. The server dispatches each
        # connection to a daemon thread, so the client could open its
        # request_token connection BEFORE the registration had been applied to
        # self._client_secrets. validate_request then found no secret, answered
        # "validation_failed", and unlock_fragment returned None -- a failure
        # that only appeared under load and looked like flakiness. Waiting for
        # the acknowledgement makes connect() mean what callers assume it
        # means: after it returns, the client is registered.
        last_exc = None
        for _attempt in range(3):
            try:
                self._register_once(host, port, server)
                return
            except (socket.error, OSError, json.JSONDecodeError,
                    ValueError, InvalidTag) as exc:
                last_exc = exc
                if _attempt < 2:
                    time.sleep(0.05 * (2 ** _attempt))
        if last_exc is not None:
            raise last_exc

    def _register_once(self, host, port, server):
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            sock.settimeout(5.0)
            sock.connect((host, port))
            auth = hmac.new(
                server.enrollment_token, self._client_id,
                hashlib.sha256).hexdigest()
            reg_msg = _seal_message({
                "action": "register",
                "client_id": self._client_id.hex(),
                "client_secret": self.local_secret.hex(),
                "auth": auth,
            }, server.transport_key)
            sock.sendall(reg_msg)
            sock.shutdown(socket.SHUT_WR)
            ack = b""
            while True:
                chunk = sock.recv(4096)
                if not chunk:
                    break
                ack += chunk
            if not ack:
                raise ValueError("registration was not acknowledged")
            response = _open_message(ack, server.transport_key)
            if response.get("status") != "ok":
                raise ValueError(
                    "registration refused: %s"
                    % (response.get("reason", "unknown"),))
        finally:
            sock.close()

    def _make_request_sig(self, fragment_id: int) -> bytes:
        data = struct.pack(">I", fragment_id) + self._client_id
        return hmac.new(self.local_secret, data, hashlib.sha256).digest()

    def request_unlock(self, fragment_id: int) -> Optional[UnlockToken]:
        if self._server is None:
            return self._fallback(fragment_id)

        if self._host is not None and self._port is not None:
            # A bounded retry around the single transport attempt. The
            # previous version made ONE attempt with a 5 s timeout and fell
            # back to None on any failure, which made the integration test
            # flaky under load: the server's accept loop runs in a daemon
            # thread with a 1 s socket timeout and a listen(5) backlog, so
            # when the machine is saturated (the release gate runs ten shards
            # concurrently, one collecting 25,059 tests) the accept thread can
            # be scheduled late enough that the connection is refused. That is
            # a real robustness bug in a retryable operation, not a test
            # artefact: a client that gives up after one scheduling hiccup and
            # silently returns no key is worse than one that retries.
            for _attempt in range(3):
                try:
                    return self._request_unlock_once(fragment_id)
                except (socket.error, OSError, json.JSONDecodeError,
                        ValueError, InvalidTag):
                    if _attempt < 2:
                        time.sleep(0.05 * (2 ** _attempt))
                        continue
                    return self._fallback(fragment_id)

        if self._server is not None:
            sig = self._make_request_sig(fragment_id)
            if not self._server.validate_request(fragment_id, self._client_id, sig):
                return self._fallback(fragment_id)

            token = self._server.issue_token(fragment_id, self._client_id)
            if token is None:
                return self._fallback(fragment_id)

            self._cached_tokens[fragment_id] = token
            return token

        return self._fallback(fragment_id)

    def _request_unlock_once(self, fragment_id: int) -> Optional[UnlockToken]:
        """One transport attempt. Raises on a transport or decode failure."""
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.settimeout(5.0)
        sock.connect((self._host, self._port))
        sig = self._make_request_sig(fragment_id)
        req_msg = _seal_message({
            "action": "request_token",
            "fragment_id": fragment_id,
            "client_id": self._client_id.hex(),
            "signature": sig.hex(),
        }, self._server.transport_key)
        sock.sendall(req_msg)
        sock.shutdown(socket.SHUT_WR)
        response_data = b""
        while True:
            chunk = sock.recv(4096)
            if not chunk:
                break
            response_data += chunk
        sock.close()
        if not response_data:
            return self._fallback(fragment_id)
        response = _open_message(response_data, self._server.transport_key)
        if response.get("status") == "ok" and "token" in response:
            token = UnlockToken.from_dict(response["token"])
            self._cached_tokens[fragment_id] = token
            return token
        return self._fallback(fragment_id)

    def _fallback(self, fragment_id: int) -> Optional[UnlockToken]:
        if fragment_id in self._cached_tokens:
            cached = self._cached_tokens[fragment_id]
            # No grace window: an expired token is an expired token. The
            # old +300 s fallback honored stale tokens past their validity.
            if time.time() <= cached.expires_at:
                return cached
        return None

    def derive_key(self, fragment_id: int, token: UnlockToken) -> Optional[bytes]:
        if time.time() > token.expires_at:
            if fragment_id in self._cached_keys:
                return self._cached_keys[fragment_id]
            return None

        key_material = token.token + self.local_secret + struct.pack(">I", fragment_id)
        key = hashlib.sha256(key_material).digest()
        self._cached_keys[fragment_id] = key
        return key

    def simulate_network_failure(self, fragment_id: int) -> Optional[bytes]:
        if fragment_id in self._cached_tokens:
            cached = self._cached_tokens[fragment_id]
            if time.time() <= cached.expires_at:
                return self.derive_key(fragment_id, cached)
        return None

    def unlock_fragment(self, fragment_id: int, encrypted_data: bytes) -> Optional[bytes]:
        token = self.request_unlock(fragment_id)
        if token is None:
            return None
        key = self.derive_key(fragment_id, token)
        if key is None:
            return None
        # Counter-mode keystream: a single 32-byte digest cannot cover
        # payloads longer than 32 bytes -- zip() silently truncated the
        # output and the re-hash fallback replaced rather than extended
        # the keystream.  sha256(key || counter64) blocks extend to any
        # length, matching the construction in dispersal/payload_dispersal.
        keystream = b""
        counter = 0
        while len(keystream) < len(encrypted_data):
            keystream += hashlib.sha256(
                key + struct.pack(">Q", counter)
            ).digest()
            counter += 1
        return bytes(a ^ b for a, b in zip(encrypted_data, keystream[:len(encrypted_data)]))
