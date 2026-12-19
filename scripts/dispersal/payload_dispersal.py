"""Item 69: Payload dispersal execution model.

Splits the payload into N shares using Shamir's Secret Sharing. Each share
is independently decryptable with a partial key. Each share's ciphertext
lives in its OWN anonymous operating-system memory mapping (one mmap per
share, at the ASLR-assigned base address the kernel chooses) rather than
in the Python object heap; the recorded mmap_addr is the real address of
the live mapping, read back through ctypes.  Reconstruction requires a
quorum of shares (threshold-based).
"""

import ctypes
import hashlib
import mmap
import os
import secrets as _secrets
import struct
from typing import Any, Dict, List, Optional, Tuple


class ShamirSharing:
    """Shamir's Secret Sharing over GF(256)."""

    PRIME = 251

    @staticmethod
    def _eval_poly(coeffs: List[int], x: int) -> int:
        result = 0
        for c in reversed(coeffs):
            result = (result * x + c) % ShamirSharing.PRIME
        return result

    @staticmethod
    def _lagrange_interpolate(shares: List[Tuple[int, int]], x: int) -> int:
        result = 0
        for i, (xi, yi) in enumerate(shares):
            numerator = 1
            denominator = 1
            for j, (xj, _) in enumerate(shares):
                if i == j:
                    continue
                numerator = (numerator * (x - xj)) % ShamirSharing.PRIME
                denominator = (denominator * (xi - xj)) % ShamirSharing.PRIME
            result = (result + yi * numerator * pow(denominator, -1,
                      ShamirSharing.PRIME)) % ShamirSharing.PRIME
        return result

    @staticmethod
    def split_secret(secret: bytes, num_shares: int,
                     threshold: int, randbelow=None) -> List[Tuple[int, bytes]]:
        if threshold > num_shares:
            raise ValueError("Threshold cannot exceed number of shares")
        if threshold < 2:
            raise ValueError("Threshold must be at least 2")
        # Shamir x-coordinates must be DISTINCT NONZERO field elements.
        # Coordinates are share_idx + 1 over GF(251): num_shares=251 puts
        # x=251 == 0 (mod 251) on the last share, and evaluating the
        # polynomial at zero yields the constant term -- the secret byte
        # itself, so one share directly leaks the secret.  num_shares=252
        # wraps to x=1, duplicating the first share's coordinate, which
        # zeroes the Lagrange denominator and crashes reconstruction.
        # Valid nonzero coordinates are 1..250, hence the hard bound.
        if num_shares > ShamirSharing.PRIME - 1:
            raise ValueError(
                "num_shares %d exceeds field capacity %d: x-coordinates "
                "must be distinct nonzero elements of GF(%d)"
                % (num_shares, ShamirSharing.PRIME - 1, ShamirSharing.PRIME))
        # GF(251) field: byte values >= PRIME do NOT roundtrip (251->0,
        # 255->4, ...). Fail LOUD, never corrupt silently — callers with
        # arbitrary binary must hex-encode first (see
        # obfuscator/split_bootstrap._to_splittable for the pattern).
        for _b in bytes(secret):
            if _b >= ShamirSharing.PRIME:
                raise ValueError(
                    "split_secret: byte value %d >= field prime %d; "
                    "hex-encode binary secrets first" % (_b, ShamirSharing.PRIME))
        secret_ints = list(secret)
        _randbelow = randbelow or _secrets.randbelow
        share_bytes: List[bytearray] = [
            bytearray(len(secret_ints)) for _ in range(num_shares)
        ]
        for byte_idx, byte_val in enumerate(secret_ints):
            # Coefficients are the entire secrecy of the share: a
            # non-cryptographic PRNG makes them predictable from output
            # observation, collapsing the threshold scheme (audit F10).
            coeffs = [byte_val] + [
                _randbelow(ShamirSharing.PRIME)
                for _ in range(threshold - 1)
            ]
            for share_idx in range(num_shares):
                x = share_idx + 1
                val = ShamirSharing._eval_poly(coeffs, x)
                share_bytes[share_idx][byte_idx] = val & 0xFF
        return [(i + 1, bytes(share_bytes[i])) for i in range(num_shares)]

    @staticmethod
    def recover_secret(shares: List[Tuple[int, bytes]],
                       threshold: int) -> bytes:
        if len(shares) < threshold:
            raise ValueError(
                f"Not enough shares: need {threshold}, got {len(shares)}"
            )
        shares = shares[:threshold]
        num_bytes = len(shares[0][1])
        result = bytearray(num_bytes)
        for byte_idx in range(num_bytes):
            byte_shares = [
                (x, y[byte_idx]) for x, y in shares
            ]
            val = ShamirSharing._lagrange_interpolate(byte_shares, 0)
            result[byte_idx] = val & 0xFF
        return bytes(result)


class PayloadShare:
    """One dispersed share whose ciphertext occupies its own OS memory
    mapping (LA-390).

    Pre-fix, "mmap placement" never created any mapping: the share bytes
    were ordinary Python byte strings and mmap_addr was arithmetic noise.
    Now the ciphertext is written into a dedicated anonymous mmap at
    construction time and mmap_addr is the real base address of that live
    mapping.  ``data`` reads through to the mapping, so wiping/destroying
    the region invalidates the share content rather than a detached copy.
    """

    __slots__ = ("index", "partial_key", "mmap_addr", "_region", "_size")

    def __init__(self, index: int, data: bytes,
                 partial_key: bytes, mmap_addr: Optional[int] = None):
        self.index = index
        self.partial_key = partial_key
        # Anonymous private mapping: kernel-selected (ASLR-randomized in
        # practice) base address, one per share, outside the Python heap.
        # Length zero is not a legal mapping size anywhere.
        self._size = len(data)
        self._region = mmap.mmap(-1, max(1, len(data)))
        if data:
            self._region[0:len(data)] = data
        self.mmap_addr = ctypes.addressof(
            ctypes.c_char.from_buffer(self._region))

    @property
    def data(self) -> bytes:
        if self._region is None:
            raise ValueError(
                "share %r memory has been destroyed" % (self.index,))
        return bytes(self._region[0:self._size])

    def destroy(self) -> None:
        """Zero the mapping and release it; the share is unusable after."""
        if self._region is not None:
            try:
                if self._size:
                    self._region[0:self._size] = b"\x00" * self._size
            finally:
                self._region.close()
                self._region = None
                self.mmap_addr = None


class PayloadDispersal:
    """Splits payload into shares using Shamir's Secret Sharing with
    threshold-based reconstruction."""

    def __init__(self, seed: Optional[int] = None):
        self.seed = seed or int.from_bytes(os.urandom(4), "big")
        self.shares: List[PayloadShare] = []
        self.threshold: int = 0
        # (the old layout-jitter PRNG died with the fake mmap addresses)

    def disperse(self, payload: bytes, num_shares: int = 5,
                 threshold: Optional[int] = None) -> List[PayloadShare]:
        if threshold is None:
            threshold = (num_shares // 2) + 1
        self.threshold = threshold

        # GF(251) cannot represent byte values >= 251, which occur in
        # every real binary payload.  Hex-encode first (hex digits are
        # all < 251) so arbitrary binary roundtrips losslessly;
        # reconstruct() hex-decodes symmetrically.  Same pattern as
        # obfuscator/split_bootstrap._to_splittable.
        raw_shares = ShamirSharing.split_secret(
            payload.hex().encode("ascii"), num_shares, threshold
        )

        self.shares = []
        for idx, share_data in raw_shares:
            # Line audit LA-389: partial keys were derived from one
            # instance-wide master key and then IGNORED at reconstruction
            # (which rederived them), so removing or corrupting the
            # advertised partial key changed nothing and the documented
            # partial-key execution model was not implemented.  Each
            # share now carries an independent random partial key, and
            # reconstruction decrypts with the key the share actually
            # carries -- the key is a real input, not decorative
            # metadata.
            partial_key = os.urandom(16)
            encrypted = self._xor_encrypt(share_data, partial_key)
            self.shares.append(
                PayloadShare(idx, encrypted, partial_key)
            )
        return self.shares

    def _xor_encrypt(self, data: bytes, key: bytes) -> bytes:
        keystream = b""
        counter = 0
        while len(keystream) < len(data):
            block = struct.pack(">Q", counter)
            keystream += hashlib.sha256(key + block).digest()
            counter += 1
        keystream = keystream[:len(data)]
        return bytes(p ^ k for p, k in zip(data, keystream))

    def reconstruct(self, shares: Optional[List[PayloadShare]] = None,
                    threshold: Optional[int] = None) -> bytes:
        if shares is None:
            shares = self.shares
        if threshold is None:
            threshold = self.threshold
        if len(shares) < threshold:
            raise ValueError(
                f"Not enough shares for reconstruction: "
                f"need {threshold}, have {len(shares)}"
            )

        decrypted = []
        for s in shares[:threshold]:
            # Reconstruction uses the key the share carries (LA-389).
            # A share without its partial key cannot be decrypted, so a
            # missing or corrupt key is a loud failure, not a silent
            # bypass back to instance state.
            partial_key = getattr(s, "partial_key", None)
            if not partial_key or len(partial_key) != 16:
                raise ValueError(
                    "share %r has no usable partial key; reconstruction "
                    "requires the key each share carries"
                    % (getattr(s, "index", "?"),))
            dec = self._xor_encrypt(s.data, partial_key)
            decrypted.append((s.index, dec))

        recovered = ShamirSharing.recover_secret(decrypted, threshold)
        try:
            return bytes.fromhex(recovered.decode("ascii"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise ValueError(
                "share reconstruction did not yield valid hex; "
                "shares are corrupt or from inconsistent dispersal runs"
            ) from exc

    def get_dispersal_summary(self) -> Dict[str, Any]:
        return {
            "num_shares": len(self.shares),
            "threshold": self.threshold,
            "share_indices": [s.index for s in self.shares],
            "mmap_addresses": [hex(s.mmap_addr) for s in self.shares
                               if s.mmap_addr is not None],
            "seed": self.seed,
        }
