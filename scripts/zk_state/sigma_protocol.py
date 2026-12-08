"""
sigma_protocol.py

Purpose:
Implements the Schnorr sigma protocol for zero-knowledge proofs of
knowledge. Includes safe-prime group parameter generation, the prover
(3-move commit-challenge-response), and the verifier (verification
equation g^s = t * y^c mod p).

Architectural Role:
Cryptographic foundation for the ZK state-bound execution module.
SigmaProver generates proofs of secret knowledge; SigmaVerifier checks
them. The protocol is a standard honest-verifier zero-knowledge (HVZK)
proof of knowledge based on the discrete-log assumption.

Execution Context:
Group parameters are generated once (by generate_parameters()) and
shared between prover and verifier. The prover creates proofs via
prove_state(); the verifier checks via verify_state().

Dependencies:
- gmpy2 (optional, for fast modular arithmetic)
- Standard library (hashlib, os, secrets, dataclasses, typing)

Security Relevance:
This is a real cryptographic protocol, not a simulation. The security
rests on the computational hardness of the discrete-log problem.

# Why this algorithm was chosen:
# Schnorr sigma protocol is the simplest efficient HVZK proof of
# knowledge. It requires only modular exponentiation (no pairings)
# and produces short proofs (3 integers).

# Threat addressed:
# An attacker must prove knowledge of the secret state to execute
# protected code. Without the secret, they cannot produce a valid
# proof, even if they can observe previous proofs.

# Assumptions:
# - Discrete-log problem is hard in the chosen safe-prime group.
# - The Fiat-Shamir heuristic (H(t||m) for challenge) produces
#   a random oracle; cryptographic hash functions approximate this.
# - 2048-bit safe primes provide ~112 bits of security.

# Failure consequences:
# - Weak prime (not safe prime): discrete-log may be tractable.
# - Weak hash: challenge may be predictable, breaking ZK property.
# - Poor randomness: secret may be recoverable from multiple proofs.

Maintenance Notes:
- Security classification: MEASURED (standard Schnorr identification
  scheme, honest-verifier zero-knowledge proof of knowledge).
- THEORETICAL: no formal UC-security proof; HVZK only, does not
  provide post-quantum security.
- If gmpy2 is installed, modular exponentiation uses gmpy2.powmod()
  for ~10x speedup. Falls back to Python's built-in pow().
- Miller-Rabin primality test uses 20 rounds (error probability < 2^-40)
  with trial division pre-screening against small primes.
"""

from __future__ import annotations

import hashlib
import os  # noqa: F401 (this line binds a name used by an embedded template)
import secrets
from dataclasses import dataclass
from typing import Optional, Tuple

try:
    import gmpy2
    _HAS_GMPY = True
except ImportError:
    _HAS_GMPY = False

try:
    import gmpy2
    _HAS_GMPY = True
except ImportError:
    _HAS_GMPY = False


@dataclass
class GroupParameters:
    """Safe-prime group parameters for the sigma protocol."""
    p: int
    q: int
    g: int

    def serialize(self) -> dict:
        return {"p": self.p, "q": self.q, "g": self.g}

    @classmethod
    def deserialize(cls, data: dict) -> GroupParameters:
        return cls(p=data["p"], q=data["q"], g=data["g"])


@dataclass
class Proof:
    """A complete sigma-protocol proof (commit-challenge-response)."""
    commitment: int
    challenge: int
    response: int
    public_key: int


def _mod_inv(a: int, m: int) -> int:
    """Modular inverse using extended Euclidean algorithm."""
    g, x, _ = _extended_gcd(a % m, m)
    if g != 1:
        raise ValueError(f"{a} has no inverse mod {m}")
    return x % m


def _extended_gcd(a: int, b: int) -> Tuple[int, int, int]:
    if b == 0:
        return a, 1, 0
    g, x1, y1 = _extended_gcd(b, a % b)
    return g, y1, x1 - (a // b) * y1


def _mod_pow(base: int, exp: int, mod: int) -> int:
    """Modular exponentiation."""
    if _HAS_GMPY:
        return int(gmpy2.powmod(base, exp, mod))
    return pow(base, exp, mod)


def _hash_to_challenge(*values: int, mod: int) -> int:
    """Hash a sequence of integers into a challenge in [0, q).

    The Fiat-Shamir transform requires a collision-resistant encoding of
    the transcript, not just a collision-resistant hash.  Concatenated
    decimal strings are not injective -- (1, 23, y) and (12, 3, y) hash
    identically -- so each integer is length-prefixed big-endian, which
    unambiguously delimits the fields for any values.
    """
    h = hashlib.sha256()
    h.update(b"zk-sigma-challenge-v2\x00")
    for v in values:
        vb = v.to_bytes(max(1, (v.bit_length() + 7) // 8), "big")
        h.update(len(vb).to_bytes(4, "big"))
        h.update(vb)
    digest = h.digest()
    challenge = int.from_bytes(digest, "big") % mod
    return challenge


_SMALL_PRIMES = [
    2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47,
    53, 59, 61, 67, 71, 73, 79, 83, 89, 97, 101, 103, 107,
    109, 113, 127, 131, 137, 139, 149, 151, 157, 163, 167,
    173, 179, 181, 191, 193, 197, 199, 211, 223, 227, 229,
    233, 239, 241, 251, 257, 263, 269, 271, 277, 281, 283,
    293, 307, 311, 313, 317, 331, 337, 347, 349, 353, 359,
    367, 373, 379, 383, 389, 397, 401, 409, 419, 421, 431,
    433, 439, 443, 449, 457, 461, 463, 467, 479, 487, 491,
    499, 503, 509, 521, 523, 541,
]


_MILLER_RABIN_ROUNDS = 20


def _is_probable_prime(n: int, rounds: int = _MILLER_RABIN_ROUNDS) -> bool:
    """Miller-Rabin primality test with trial division pre-screening.

    Uses GMP (if available) for fast modular arithmetic, falling back to
    Python's built-in pow().
    """
    if n < 2:
        return False
    if n in (2, 3):
        return True
    if n % 2 == 0:
        return False

    for p in _SMALL_PRIMES[1:]:
        if n % p == 0:
            return False

    if _HAS_GMPY:
        if gmpy2.is_prime(n):
            return True
        return False

    r, d = 0, n - 1
    while d % 2 == 0:
        r += 1
        d //= 2

    for _ in range(rounds):
        a = secrets.randbelow(n - 3) + 2
        x = _mod_pow(a, d, n)
        if x == 1 or x == n - 1:
            continue
        for _ in range(r - 1):
            x = _mod_pow(x, 2, n)
            if x == n - 1:
                break
        else:
            return False
    return True


# RFC 3526 MODP groups 14 (2048-bit) and 15 (3072-bit).  Both are safe
# primes p = 2q + 1, publicly scrutinised, and used by SSH/TLS/IKE for
# exactly this purpose: discrete-log security depends on the group order,
# not on secrecy of the parameters, so a standard group is strictly as
# strong as a freshly generated one.  g = 4 is a generator of the order-q
# subgroup for any safe prime (4 is a quadratic residue, and its order is
# q since q is prime and 4 != 1 mod p); the construction contract
# pow(g, q, p) == 1 holds identically.
#
# Fresh runtime generation of a 2048-bit safe prime is computationally
# infeasible in pure Python: both q and 2q+1 must be prime, so the search
# space costs hours-to-days even in optimised C (openssl) and effectively
# never completes here -- every default StateBoundProver() construction
# hung indefinitely inside Miller-Rabin.  The standardised groups restore
# the documented security baseline without that infeasibility.
_RFC3526_GROUP14_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AACAA68FFFFFFFFFFFFFFFF",
    16,
)
_RFC3526_GROUP15_P = int(
    "FFFFFFFFFFFFFFFFC90FDAA22168C234C4C6628B80DC1CD1"
    "29024E088A67CC74020BBEA63B139B22514A08798E3404DD"
    "EF9519B3CD3A431B302B0A6DF25F14374FE1356D6D51C245"
    "E485B576625E7EC6F44C42E9A637ED6B0BFF5CB6F406B7ED"
    "EE386BFB5A899FA5AE9F24117C4B1FE649286651ECE45B3D"
    "C2007CB8A163BF0598DA48361C55D39A69163FA8FD24CF5F"
    "83655D23DCA3AD961C62F356208552BB9ED529077096966D"
    "670C354E4ABC9804F1746C08CA18217C32905E462E36CE3B"
    "E39E772C180E86039B2783A2EC07A28FB5C55DF06F4C52C9"
    "DE2BCBF6955817183995497CEA956AE515D2261898FA0510"
    "15728E5A8AAAC42DAD33170D04507A33A85521ABDF1CBA64"
    "ECFB850458DBEF0A8AEA71575D060C7DB3970F85A6E1E4C7"
    "ABF5AE8CDB0933D71E8C94E04A25619DCEE3D2261AD2EE6B"
    "F12FFA06D98A0864D87602733EC86A64521F2B18177B200C"
    "BBE117577A615D6C770988C0BAD946E208E24FA074E5AB31"
    "43DB5BFCE0FD108E4B82D120A93AD2CAFFFFFFFFFFFFFFFF",
    16,
)


def _rfc3526_group(p: int) -> GroupParameters:
    q = (p - 1) // 2
    # g = 4 generates the order-q subgroup (see note above); verify
    # rather than assume, since a malformed constant must never ship.
    # This invariant is security-critical and must survive python -O, so
    # it is an explicit fail-closed check rather than a strippable assert.
    if pow(4, q, p) != 1:
        raise ValueError("RFC 3526 constant corrupted: g not order-q")
    return GroupParameters(p=p, q=q, g=4)


def generate_parameters(bits: int = 2048) -> GroupParameters:
    """Generate safe-prime group parameters for the sigma protocol.

    Returns a GroupParameters instance with p = 2q + 1 (safe prime).
    For bit sizes covered by RFC 3526 (2048, 3072) the corresponding
    publicly verified MODP group is returned immediately -- a standard
    group is exactly as strong as a fresh one because discrete-log
    security depends on group order, not parameter secrecy.  Sizes above
    3072 fall back to the incremental safe-prime search, which is
    documented expensive (infeasible in practice at these sizes in pure
    Python); callers needing exotic sizes should supply their own
    pre-generated GroupParameters instead.

    Security classification: MEASURED
      - 2048-bit safe prime provides ~112 bits of security
      - THEORETICAL: larger parameters (3072+) recommended for post-2030
    """
    if bits <= 2048:
        return _rfc3526_group(_RFC3526_GROUP14_P)
    if bits <= 3072:
        return _rfc3526_group(_RFC3526_GROUP15_P)

    candidate = secrets.randbits(bits - 1)
    candidate |= (1 << (bits - 2))
    if candidate % 2 == 0:
        candidate += 1

    while True:
        q = candidate
        p_candidate = 2 * q + 1
        try:
            if not _is_probable_prime(p_candidate):
                candidate += 2
                continue
            if not _is_probable_prime(q):
                # p = 2q + 1 being prime is not enough: a composite q is not
                # a safe-prime subgroup order and can make discrete logs
                # tractable.  The previous branch still returned such a group
                # (with g=4), so almost every generated "safe prime" was not
                # actually a safe prime.
                candidate += 2
                continue
            g = 4
            if pow(g, q, p_candidate) != 1:
                candidate += 2
                continue
            return GroupParameters(p=p_candidate, q=q, g=g)
        except Exception:
            candidate += 2


class SigmaProver:
    """Prover in the sigma protocol.

    Generates proofs of knowledge of a secret scalar corresponding to
    a given public key, using a three-move commit-challenge-response
    protocol.

    Security classification: MEASURED
      - Standard Schnorr proof of knowledge
      - THEORETICAL: honest-verifier zero-knowledge only; malicious
        verifier may extract bounded information
    """

    def __init__(self, group: GroupParameters):
        self.group = group
        self._secret: Optional[int] = None
        self._public_key: Optional[int] = None

    def generate_keypair(self) -> Tuple[int, int]:
        q = self.group.q
        x = secrets.randbelow(q - 1) + 1
        y = _mod_pow(self.group.g, x, self.group.p)
        self._secret = x
        self._public_key = y
        return x, y

    def get_public_key(self) -> Optional[int]:
        return self._public_key

    def set_secret(self, secret: int, public_key: int) -> None:
        """Set the secret and public key externally."""
        self._secret = secret
        self._public_key = public_key

    def prove_state(self, state_commitment: int, secret: Optional[int] = None) -> Proof:
        """Generate a sigma protocol proof for the given state commitment.

        Three-move protocol:
          1. Prover picks random r, computes commitment t = g^r mod p
          2. Challenge c = H(t || state_commitment) mod q
          3. Response s = r + c * secret mod q

        Args:
            state_commitment: integer representing the committed state
            secret: private key (if None, uses internally generated)

        Returns:
            Proof with commitment, challenge, response, public_key
        """
        if secret is not None:
            x = secret
            y = _mod_pow(self.group.g, x, self.group.p)
        elif self._secret is not None:
            x = self._secret
            y = self._public_key
        else:
            x, y = self.generate_keypair()

        p = self.group.p
        q = self.group.q
        g = self.group.g

        r = secrets.randbelow(q - 1) + 1
        t = _mod_pow(g, r, p)

        c = _hash_to_challenge(t, state_commitment, y, mod=q)

        s = (r + c * x) % q

        return Proof(commitment=t, challenge=c, response=s, public_key=y)


class SigmaVerifier:
    """Verifier in the sigma protocol.

    Verifies sigma protocol proofs against a state commitment.

    Security classification: MEASURED
      - Standard Schnorr verification equation g^s = t * y^c (mod p)
      - THEORETICAL: completeness holds with probability 1; soundness
        holds with probability 1 - 1/q (negligible for 2048-bit groups)
    """

    def __init__(self, group: GroupParameters):
        self.group = group

    def verify_state(self, proof: Proof, state_commitment: int,
                     expected_public_key: Optional[int] = None) -> bool:
        """Verify a sigma protocol proof against a state commitment.

        Checks: g^response = commitment * public_key^challenge (mod p)
        and verifies the challenge is correctly derived.

        Args:
            proof: Proof from SigmaProver.prove_state()
            state_commitment: the state commitment the proof is bound to
            expected_public_key: LA-1054 -- when supplied, the proof's
                embedded public key must equal it.  The pre-fix verified
                whatever attacker-controlled key the proof carried, so
                anyone could generate a fresh keypair and a valid proof
                for any commitment.  Callers performing identity-sensitive
                verification MUST pass the trusted key; omitting it verifies
                only algebraic consistency, not prover identity.

        Returns:
            True if the proof is valid, False otherwise
        """
        if expected_public_key is not None and proof.public_key != expected_public_key:
            return False
        p = self.group.p
        q = self.group.q
        g = self.group.g

        if proof.commitment <= 0 or proof.commitment >= p:
            return False
        if proof.public_key <= 0 or proof.public_key >= p:
            return False
        # Subgroup membership: in a safe-prime group p = 2q + 1 the range
        # check alone accepts elements of order 2 (or 2q) outside the
        # order-q subgroup.  y^q == 1 iff y is in the order-q subgroup.
        if _mod_pow(proof.commitment, q, p) != 1:
            return False
        if _mod_pow(proof.public_key, q, p) != 1:
            return False
        if proof.response < 0 or proof.response >= q:
            return False
        if proof.challenge < 0 or proof.challenge >= q:
            return False

        expected_c = _hash_to_challenge(
            proof.commitment, state_commitment, proof.public_key, mod=q
        )
        if proof.challenge != expected_c:
            return False

        lhs = _mod_pow(g, proof.response, p)

        pk_c = _mod_pow(proof.public_key, proof.challenge, p)
        rhs = (proof.commitment * pk_c) % p

        return lhs == rhs


class SigmaProtocol:
    """Unified three-move interactive sigma protocol (Schnorr).

    In cryptography, Sigma (Σ) protocols are three-move interactive
    zero-knowledge proofs of knowledge: a prover convinces a verifier
    that they know a secret witness without revealing the witness itself.
    The canonical flow:

      1. Commitment  -- prover picks random r, sends t = g^r mod p
      2. Challenge   -- verifier picks a random c, sends it back
      3. Response    -- prover sends s = r + c*x mod q

    The verifier accepts iff g^s == t * y^c (mod p), where y = g^x is the
    public key.  Correctness: g^s = g^(r+c*x) = g^r * (g^x)^c = t * y^c.

    This class exposes the interactive moves explicitly (the definitional
    form of the protocol).  For the non-interactive Fiat-Shamir form --
    where the challenge is derived from a hash instead of a live verifier
    -- use SigmaProver/SigmaVerifier, which this class composes.

    Security notes:
      - The interactive challenge MUST be verifier-generated randomness;
        accepting a prover-supplied challenge destroys soundness.
      - Subgroup validation is applied to t and y exactly as in
        SigmaVerifier: in the safe-prime group p = 2q + 1 the range check
        alone accepts order-2 elements outside the order-q subgroup.
    """

    def __init__(self, group: GroupParameters):
        self.group = group

    # -- Move 1 (prover): commitment -------------------------------------
    def commit(self) -> Tuple[int, int]:
        """Return (commitment t, secret nonce r).  The caller MUST keep r
        secret and must never reuse it across sessions: nonce reuse across
        two challenges leaks the witness directly (s1 - s2 = (c1-c2)*x)."""
        q = self.group.q
        r = secrets.randbelow(q - 1) + 1
        t = _mod_pow(self.group.g, r, self.group.p)
        return t, r

    # -- Move 2 (verifier): challenge ------------------------------------
    def challenge(self) -> int:
        """Return a uniform random challenge in [1, q-1]."""
        return secrets.randbelow(self.group.q - 1) + 1

    # -- Move 3 (prover): response ---------------------------------------
    def respond(self, nonce: int, challenge: int, witness: int) -> int:
        """Response s = r + c*x mod q for witness x and round nonce r."""
        return (nonce + challenge * witness) % self.group.q

    # -- Verifier decision ------------------------------------------------
    def verify(self, commitment: int, challenge: int, response: int,
               public_key: int) -> bool:
        """Verify one interactive transcript against the public key."""
        p, q, g = self.group.p, self.group.q, self.group.g
        if not (0 < commitment < p) or not (0 < public_key < p):
            return False
        if _mod_pow(commitment, q, p) != 1:
            return False
        if _mod_pow(public_key, q, p) != 1:
            return False
        if not (0 <= challenge < q) or not (0 <= response < q):
            return False
        lhs = _mod_pow(g, response, p)
        rhs = (commitment * _mod_pow(public_key, challenge, p)) % p
        return lhs == rhs

    # -- Convenience: one-shot interactive round --------------------------
    def prove_interactive(self, witness: int, challenge: Optional[int] = None) -> Tuple[int, int, int]:
        """Run all three prover moves for one round.  Returns
        (commitment, challenge, response).  A challenge may be supplied
        to simulate the verifier's move in tests; in a real exchange the
        verifier MUST generate it after seeing the commitment."""
        t, r = self.commit()
        c = challenge if challenge is not None else self.challenge()
        s = self.respond(r, c, witness)
        return t, c, s

    # -- Non-interactive composition (Fiat-Shamir) ------------------------
    def prove(self, state_commitment: int, secret: Optional[int] = None) -> Proof:
        """Non-interactive proof via the Fiat-Shamir transform, delegated
        to SigmaProver so both forms share one transcript encoding."""
        return SigmaProver(self.group).prove_state(state_commitment, secret)

    def verify_proof(self, proof: Proof, state_commitment: int) -> bool:
        """Verify a Fiat-Shamir proof via SigmaVerifier."""
        return SigmaVerifier(self.group).verify_state(proof, state_commitment)


def bind_nonce_to_transcript(value: int, nonce: int) -> int:
    """Bind a replay-protection nonce into the sigma-proven value.

    LA-1583: the nonce used for replay detection was metadata OUTSIDE
    the Fiat-Shamir transcript -- copying a valid proof with nonce+1
    verified, because nothing cryptographic covered the nonce.  Proving
    over H(value || nonce) instead of the bare value means an
    incremented nonce yields a different proven value and the copied
    proof fails verification.  All inputs are public, so verifier and
    prover compute the identical binding.
    """
    h = hashlib.sha256()
    h.update(b"zk-nonce-bind-v1\x00")
    h.update(value.to_bytes((value.bit_length() + 8) // 8 or 1, "big"))
    h.update(b"\x00")
    h.update(nonce.to_bytes(8, "big"))
    return int.from_bytes(h.digest(), "big")
