"""
Distributed attestation orchestration (cross-host challenges).

TWIN: runtime/src/sw_attestation.rs (in-artifact challenge/response core)
— that module answers challenges inside one artifact; this module
coordinates them between hosts. Do not merge.
"""
import hashlib
import hmac
import os
import random
import struct
import threading
import time
from dataclasses import dataclass
from typing import Dict, Optional, Tuple

try:
    from cryptography.hazmat.primitives.asymmetric.x25519 import (
        X25519PrivateKey, X25519PublicKey)
    from cryptography.hazmat.primitives.serialization import (
        Encoding, PrivateFormat, PublicFormat, NoEncryption)
    _HAVE_X25519 = True
except ImportError:  # pragma: no cover - environment without cryptography
    _HAVE_X25519 = False


def _x25519_generate_secret() -> bytes:
    """A node secret IS an X25519 private key (raw 32 bytes)."""
    priv = X25519PrivateKey.generate()
    return priv.private_bytes(
        Encoding.Raw, PrivateFormat.Raw, NoEncryption())


def _x25519_public(secret: bytes) -> bytes:
    priv = X25519PrivateKey.from_private_bytes(secret)
    return priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)


def _x25519_exchange(secret: bytes, peer_public: bytes) -> bytes:
    priv = X25519PrivateKey.from_private_bytes(secret)
    pub = X25519PublicKey.from_public_bytes(peer_public)
    return priv.exchange(pub)


def _pair_secret_from_exchange(shared: bytes, pub_a: bytes, pub_b: bytes) -> bytes:
    """Bind the raw X25519 shared secret to the pair's public transcript.

    The binding input is order-independent (sorted), so both sides of the
    pair derive the identical pair secret from their own private key --
    that is the whole point of the key exchange (LA-423).
    """
    lo, hi = sorted((pub_a, pub_b))
    return hashlib.sha256(b"nx-pair/1" + shared + lo + hi).digest()


def _derive_pair_secret_distributed(own_secret: bytes, own_id: int,
                                    peer_public: bytes, peer_id: int) -> bytes:
    """Derive the pair secret locally, the way a real node does: from the
    node's OWN private key and the peer's PUBLIC key.  No party ever needs
    both private keys, so nothing has to be centralized or transmitted."""
    shared = _x25519_exchange(own_secret, peer_public)
    return _pair_secret_from_exchange(
        shared, _x25519_public(own_secret), peer_public)


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()


def _sign_response(pair_secret: bytes, response_data: bytes, ts: float) -> bytes:
    """Single source of truth for response signatures -- the timestamp is
    inside the authenticated bytes (LA-420).  Shared by the in-process
    path and the subprocess workers; duplicated signing logic across the
    process boundary is how the worker drifted to the pre-fix shape.

    LA-424: HMAC, not raw prefix SHA-256 -- sha256(secret || data) is
    length-extension-prone, so a captured valid MAC could be extended
    into valid-looking forgeries by anyone who quits knowing the secret.
    """
    return hmac.new(
        pair_secret, response_data + struct.pack(">d", ts) + b"OK",
        hashlib.sha256).digest()


#: challenge_data layout: ids (8) + nonce (16) + sig (32)
CHALLENGE_BODY_LEN = 8 + 16
CHALLENGE_TOTAL_LEN = CHALLENGE_BODY_LEN + 32


def _split_signed(blob: bytes, sig_len: int = 32) -> Tuple[bytes, bytes]:
    """Split trailing-signature blobs with STRICT length validation
    (LA-424): the old parsers sliced blob[:-32] / blob[-32:] without
    checking length, so a short blob parsed as empty-body-plus-garbage
    instead of failing."""
    if len(blob) < sig_len + 1:
        raise ValueError(
            f"signed blob too short: {len(blob)} bytes")
    return blob[:-sig_len], blob[-sig_len:]



@dataclass
class AttestationChallenge:
    challenger_id: int
    challenge_data: bytes
    timestamp: float
    deadline: float


@dataclass
class AttestationResponse:
    responder_id: int
    response_data: bytes
    timestamp: float
    success: bool


@dataclass
class NodeState:
    node_id: int
    secret: bytes
    alive: bool
    attestation_count: int
    failed_attestations: int


class DistributedAttestation:
    def __init__(self, num_nodes: int = 5, challenge_timeout: float = 5.0, max_failures: int = 3, mode: str = "simulation"):
        if num_nodes < 2:
            raise ValueError("num_nodes must be >= 2")
        self.num_nodes = num_nodes
        self.challenge_timeout = challenge_timeout
        self.max_failures = max_failures
        self.mode = mode
        self._nodes: Dict[int, NodeState] = {}
        self._lock = threading.Lock()
        self._pending: Dict[Tuple[int, int], list] = {}
        self._self_destructed = False
        self._self_destruct_reason: Optional[str] = None

        if not _HAVE_X25519:
            raise RuntimeError(
                "distributed attestation requires cryptography (X25519); "
                "there is no secure fallback for the key exchange")
        for nid in range(num_nodes):
            self._nodes[nid] = NodeState(
                node_id=nid,
                secret=_x25519_generate_secret(),
                alive=True,
                attestation_count=0,
                failed_attestations=0,
            )

    def node_public_keys(self) -> Dict[int, bytes]:
        """Public keys are public: freely distributable to every peer."""
        return {nid: _x25519_public(n.secret)
                for nid, n in self._nodes.items()}

    def _derive_pair_secret(self, node_a: int, node_b: int) -> bytes:
        """Derive the pair secret from node_a's own key material.

        LA-423: the old construction concatenated BOTH node secrets, so
        every derivation required centralized knowledge of all secrets --
        and the coordinator then HANDED the derived pair secret to the
        worker, which therefore never had to possess anything.  The pair
        secret is now the output of an X25519 exchange bound to the
        pair's public transcript: node_a derives it from its own private
        key and node_b's public key, node_b vice versa, and neither side
        -- nor any central party -- needs both private keys.  (In
        simulation mode this orchestrator holds every key because one
        process plays all nodes; that is a property of simulating, not
        of the protocol.)
        """
        secret_a = self._nodes.get(node_a)
        node_b = self._nodes.get(node_b)
        if secret_a is None or node_b is None:
            return b""
        return _derive_pair_secret_distributed(
            secret_a.secret, node_a, _x25519_public(node_b.secret), node_b)

    def _prune_pending(self, now: float) -> None:
        """Drop expired challenges from the pending map (LA-425).

        Entries were removed only when a valid response verified, so every
        unanswered, malformed, expired, or node-failure challenge stayed in
        memory for the lifetime of the object -- unbounded growth under
        repeated challenge creation.  An expired challenge can never verify
        (verify_response requires time <= deadline), so pruning it loses
        nothing.  Called with the lock held.
        """
        empty_keys = []
        for key, entries in self._pending.items():
            live = [c for c in entries if now <= c.deadline]
            if live:
                self._pending[key] = live
            else:
                empty_keys.append(key)
        for key in empty_keys:
            del self._pending[key]

    def create_challenge(self, challenger_id: int, responder_id: int) -> Optional[AttestationChallenge]:
        if self._self_destructed:
            return None
        with self._lock:
            challenger = self._nodes.get(challenger_id)
            responder = self._nodes.get(responder_id)
            if challenger is None or responder is None:
                return None
            if not challenger.alive or not responder.alive:
                return None

            pair_secret = self._derive_pair_secret(challenger_id, responder_id)
            if not pair_secret:
                return None

            nonce = os.urandom(16)
            challenge_data = struct.pack(">II", challenger_id, responder_id) + nonce
            challenge_sig = hmac.new(pair_secret, challenge_data,
                                     hashlib.sha256).digest()
            full_challenge = challenge_data + challenge_sig

            jitter = random.uniform(0, max(0.001, self.challenge_timeout * 0.1))
            deadline = time.time() + self.challenge_timeout + jitter

            challenge = AttestationChallenge(
                challenger_id=challenger_id,
                challenge_data=full_challenge,
                timestamp=time.time(),
                deadline=deadline,
            )
            self._prune_pending(time.time())
            self._pending.setdefault((challenger_id, responder_id), []).append(challenge)
            return challenge

    def respond_to_challenge(self, responder_id: int, challenge: AttestationChallenge) -> Optional[AttestationResponse]:
        if self._self_destructed:
            return None
        jitter = random.uniform(0, 0.01)
        time.sleep(jitter)

        with self._lock:
            responder = self._nodes.get(responder_id)
            challenger = self._nodes.get(challenge.challenger_id)
            if responder is None or challenger is None:
                return AttestationResponse(responder_id, b"", time.time(), False)

            if time.time() > challenge.deadline:
                responder.failed_attestations += 1
                self._check_self_destruct(responder_id)
                return AttestationResponse(responder_id, b"", time.time(), False)

            pair_secret = self._derive_pair_secret(challenge.challenger_id, responder_id)
            if not pair_secret:
                responder.failed_attestations += 1
                self._check_self_destruct(responder_id)
                return AttestationResponse(responder_id, b"", time.time(), False)

            try:
                challenge_data, challenge_sig = _split_signed(
                    challenge.challenge_data)
            except ValueError:
                responder.failed_attestations += 1
                self._check_self_destruct(responder_id)
                return AttestationResponse(responder_id, b"", time.time(), False)
            expected_sig = hmac.new(pair_secret, challenge_data,
                                    hashlib.sha256).digest()
            if not hmac.compare_digest(challenge_sig, expected_sig):
                responder.failed_attestations += 1
                self._check_self_destruct(responder_id)
                return AttestationResponse(responder_id, b"", time.time(), False)

            response_nonce = os.urandom(16)
            response_data = challenge_data + response_nonce
            # LA-420: the timestamp must be inside the authenticated
            # bytes -- outside the MAC it was attacker-controlled, so a
            # replayed response could carry a fabricated fresh timestamp.
            ts = time.time()
            response_sig = _sign_response(pair_secret, response_data, ts)

            responder.attestation_count += 1
            return AttestationResponse(
                responder_id=responder_id,
                response_data=response_data + response_sig,
                timestamp=ts,
                success=True,
            )

    def verify_response(self, challenger_id: int, response: AttestationResponse) -> bool:
        if self._self_destructed:
            return False
        with self._lock:
            challenger = self._nodes.get(challenger_id)
            if challenger is None or not challenger.alive:
                return False

            # LA-422: a captured valid response must not verify after the
            # responder has been marked failed -- failure isolation means
            # exactly that the failed node's evidence stops counting.
            responder = self._nodes.get(response.responder_id)
            if responder is None or not responder.alive:
                return False

            if time.time() > response.timestamp + self.challenge_timeout:
                return False

            if not response.success:
                return False

            pair_secret = self._derive_pair_secret(challenger_id, response.responder_id)
            if not pair_secret:
                return False

            try:
                response_data, response_sig = _split_signed(
                    response.response_data)
            except ValueError:
                return False

            # Bind the response to a challenge this node actually issued.
            # A MAC alone proves possession of the pair secret; it does not
            # prove the response belongs to the current challenge, so a
            # captured response would otherwise replay until the timeout.
            challenge = None
            self._prune_pending(time.time())
            pending = self._pending.get((challenger_id, response.responder_id), [])
            for candidate in reversed(pending):
                try:
                    expected_challenge, _sig = _split_signed(
                        candidate.challenge_data)
                except ValueError:
                    continue
                if (time.time() <= candidate.deadline
                        and hmac.compare_digest(
                            response_data[:len(expected_challenge)],
                            expected_challenge)):
                    challenge = candidate
                    break
            if challenge is None:
                return False

            expected_sig = _sign_response(pair_secret, response_data, response.timestamp)
            if not hmac.compare_digest(response_sig, expected_sig):
                return False

            # One response per challenge.
            try:
                pending.remove(challenge)
            except ValueError:
                pass
            return True

    def run_pairwise_attestation(self) -> Dict[Tuple[int, int], bool]:
        if self.mode == "multiprocess":
            return self._run_multiprocess()
        results = {}
        for i in range(self.num_nodes):
            for j in range(i + 1, self.num_nodes):
                if self._self_destructed:
                    break
                challenge = self.create_challenge(i, j)
                if challenge is None:
                    results[(i, j)] = False
                    continue
                response = self.respond_to_challenge(j, challenge)
                if response is None:
                    results[(i, j)] = False
                    continue
                verified = self.verify_response(i, response)
                results[(i, j)] = verified
        return results

    def _run_multiprocess(self) -> Dict[Tuple[int, int], bool]:
        processes = []
        in_queues = {}
        out_queues = {}
        for nid in range(self.num_nodes):
            in_queues[nid] = _ctx().Queue()
            out_queues[nid] = _ctx().Queue()

        # LA-423: each worker receives ONLY its own private key plus the
        # PUBLIC keys of its peers.  The pair secret is never derived
        # centrally nor transmitted: the worker derives it locally from
        # its own key -- producing valid MACs is now proof of possessing
        # the node secret, which is the entire point of attestation.
        pubkeys = self.node_public_keys()
        for nid in range(self.num_nodes):
            secret = self._nodes[nid].secret
            p = _ctx().Process(
                target=_attest_node,
                args=(nid, secret, pubkeys, in_queues[nid], out_queues[nid],
                      self.challenge_timeout, self.max_failures),
            )
            processes.append(p)
            p.start()

        results = {}
        try:
            for i in range(self.num_nodes):
                for j in range(i + 1, self.num_nodes):
                    if self._self_destructed:
                        results[(i, j)] = False
                        continue

                    challenge = self.create_challenge(i, j)
                    if challenge is None:
                        results[(i, j)] = False
                        continue

                    in_queues[j].put((challenge, j, i))

                    try:
                        response = out_queues[j].get(timeout=self.challenge_timeout + 2)
                        verified = self.verify_response(i, response)
                        results[(i, j)] = verified
                    except Exception:
                        results[(i, j)] = False
        finally:
            # Shut the workers down explicitly: they block on their
            # input queue until the None sentinel arrives (an idle
            # timeout would race with pairs scheduled later — a worker
            # whose first challenge arrives after the timeout would
            # already have exited, cascading false attestation failures).
            for nid in range(self.num_nodes):
                try:
                    in_queues[nid].put(None)
                except Exception:
                    pass
            for p in processes:
                p.join(timeout=self.challenge_timeout + 2)
                if p.is_alive():
                    # Cleanup fallback only: a worker that failed to
                    # consume its sentinel is force-terminated.
                    p.terminate()
                    p.join(timeout=1)

        any_failed = not all(results.values())
        if any_failed:
            self._self_destruct("multiprocess attestation failed")
        return results

    def run_consensus_protocol(self) -> bool:
        results = self.run_pairwise_attestation()
        all_passed = all(results.values())
        if not all_passed:
            self._self_destruct("consensus protocol: pairwise attestation failed")
        return all_passed

    def _check_self_destruct(self, node_id: int):
        node = self._nodes.get(node_id)
        if node and node.failed_attestations >= self.max_failures:
            self._self_destruct(f"node {node_id} exceeded max failed attestations")

    def _self_destruct(self, reason: str):
        self._self_destructed = True
        self._self_destruct_reason = reason
        for node in self._nodes.values():
            node.alive = False
            # LA-421: self-destruct that leaves the secrets intact is not
            # self-destruct -- every NodeState.secret remained retrievable
            # through self._nodes after the event meant to destroy it.
            # Overwrite the key material; reassigning drops the reference
            # so the original bytes become unreachable in this process.
            # (Language-level erasure caveat: bytes copies made before
            # this point are outside any implementation's reach.)
            if node.secret:
                node.secret = b"\x00" * len(node.secret)

    def is_self_destructed(self) -> bool:
        return self._self_destructed

    def get_self_destruct_reason(self) -> Optional[str]:
        return self._self_destruct_reason

    def simulate_node_failure(self, node_id: int):
        with self._lock:
            node = self._nodes.get(node_id)
            if node:
                node.alive = False

    def recover_node(self, node_id: int):
        with self._lock:
            node = self._nodes.get(node_id)
            if node:
                node.alive = True
                node.failed_attestations = 0


def _attest_node(node_id: int, secret: bytes, pubkeys: dict, in_queue,
                 out_queue, challenge_timeout: float, max_failures: int):
    import hashlib
    import hmac as _hmac
    import os
    import random
    import time

    failed = 0
    while True:
        # Block indefinitely: the coordinator owns worker lifetime via
        # the None sentinel. Timing out idle workers is unsound — pairs
        # are processed sequentially, so a worker's next challenge can
        # legitimately arrive long after challenge_timeout + 1 seconds
        # of idleness, and an exited worker silently fails every later
        # valid attestation for its node.
        try:
            msg = in_queue.get()
        except Exception:
            return

        if msg is None:
            return

        challenge, expected_id, challenger_id = msg

        if expected_id != node_id:
            resp = AttestationResponse(node_id, b"", time.time(), False)
            out_queue.put(resp)
            continue

        # Local derivation from this node's own private key and the
        # challenger's public key -- the worker is never handed the pair
        # secret (LA-423).
        peer_pub = pubkeys.get(challenger_id)
        if peer_pub is None:
            resp = AttestationResponse(node_id, b"", time.time(), False)
            out_queue.put(resp)
            continue
        pair_secret = _derive_pair_secret_distributed(
            secret, node_id, peer_pub, challenger_id)

        jitter = random.uniform(0, 0.01)
        time.sleep(jitter)

        now = time.time()
        if now > challenge.deadline:
            failed += 1
            resp = AttestationResponse(node_id, b"", now, False)
            out_queue.put(resp)
            if failed >= max_failures:
                return
            continue

        try:
            challenge_data, challenge_sig = _split_signed(
                challenge.challenge_data)
        except ValueError:
            failed += 1
            resp = AttestationResponse(node_id, b"", time.time(), False)
            out_queue.put(resp)
            if failed >= max_failures:
                return
            continue
        expected_sig = _hmac.new(pair_secret, challenge_data,
                                 hashlib.sha256).digest()

        if not _hmac.compare_digest(challenge_sig, expected_sig):
            failed += 1
            resp = AttestationResponse(node_id, b"", time.time(), False)
            out_queue.put(resp)
            if failed >= max_failures:
                return
            continue

        response_nonce = os.urandom(16)
        response_data = challenge_data + response_nonce
        # LA-420: share the signing implementation with the in-process
        # path -- this worker drifted to the pre-fix shape once already.
        ts = time.time()
        response_sig = _sign_response(pair_secret, response_data, ts)

        resp = AttestationResponse(
            responder_id=node_id,
            response_data=response_data + response_sig,
            timestamp=ts,
            success=True,
        )
        out_queue.put(resp)
