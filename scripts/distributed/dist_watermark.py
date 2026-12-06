import hashlib
import hmac
import os
import struct
from dataclasses import dataclass
from typing import List, Optional, Tuple


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()


@dataclass
class WatermarkShare:
    share_id: int
    total_shares: int
    data: bytes
    checksum: bytes
    index: int

    def serialize(self) -> bytes:
        buf = struct.pack(">III", self.share_id, self.total_shares, self.index)
        buf += struct.pack(">I", len(self.data)) + self.data
        buf += struct.pack(">I", len(self.checksum)) + self.checksum
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "WatermarkShare":
        offset = 0
        sid, total, idx = struct.unpack(">III", data[offset:offset+12])
        offset += 12
        dlen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        raw = data[offset:offset+dlen]
        offset += dlen
        clen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        cksum = data[offset:offset+clen]
        return cls(sid, total, raw, cksum, idx)


# GF(256) arithmetic for Shamir's Secret Sharing
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256


def _gf_mult_no_table(a: int, b: int) -> int:
    result = 0
    for _ in range(8):
        if b & 1:
            result ^= a
        high_bit = a & 0x80
        a = (a << 1) & 0xFF
        if high_bit:
            a ^= 0x1D
        b >>= 1
    return result


def _gf_init():
    x = 1
    for i in range(255):
        _GF_EXP[i] = x
        _GF_LOG[x] = i
        x = _gf_mult_no_table(x, 2)
    _GF_EXP[255] = 1
    for i in range(255, 512):
        _GF_EXP[i] = _GF_EXP[i - 255]
    return True


_gf_init()


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF_EXP[_GF_LOG[a] + _GF_LOG[b]]


def _gf_add(a: int, b: int) -> int:
    return a ^ b


def _gf_inv(a: int) -> int:
    if a == 0:
        return 0
    return _GF_EXP[255 - _GF_LOG[a]]


def _eval_poly(poly: List[int], x: int) -> int:
    result = poly[-1]
    for i in range(len(poly) - 2, -1, -1):
        result = _gf_add(_gf_mul(result, x), poly[i])
    return result


def _lagrange_interpolate(shares: List[Tuple[int, int]], x: int) -> int:
    result = 0
    for i, (xi, yi) in enumerate(shares):
        num = 1
        den = 1
        for j, (xj, _) in enumerate(shares):
            if i == j:
                continue
            num = _gf_mul(num, _gf_add(x, xj))
            den = _gf_mul(den, _gf_add(xi, xj))
        term = _gf_mul(yi, _gf_mul(num, _gf_inv(den)))
        result = _gf_add(result, term)
    return result


def _split_byte(byte_val: int, threshold: int, num_shares: int) -> List[int]:
    poly = [byte_val] + [os.urandom(1)[0] for _ in range(threshold - 1)]
    return [_eval_poly(poly, s + 1) for s in range(num_shares)]


def _reconstruct_byte(shares: List[Tuple[int, int]], threshold: int) -> int:
    return _lagrange_interpolate(shares[:threshold], 0)


def _shamir_split(secret: bytes, threshold: int, num_shares: int) -> List[bytes]:
    if threshold < 2:
        raise ValueError("threshold must be >= 2")
    if num_shares < threshold:
        raise ValueError("num_shares must be >= threshold")
    if num_shares > 255:
        raise ValueError("num_shares must be <= 255")

    share_bytes = [bytearray(len(secret)) for _ in range(num_shares)]
    for i, b in enumerate(secret):
        vals = _split_byte(b, threshold, num_shares)
        for s in range(num_shares):
            share_bytes[s][i] = vals[s]

    return [bytes(sb) for sb in share_bytes]


def _shamir_reconstruct(shares: List[Tuple[int, bytes]], threshold: int) -> bytes:
    if len(shares) < threshold:
        raise ValueError("not enough shares")

    # LA-431: every share is one evaluation of the SAME polynomials, so
    # mixed lengths are corruption, not a valid input -- the old code
    # indexed every share at the first share's length, crashing on
    # shorter shares and silently discarding the trailing bytes of
    # longer ones.
    ref_len = len(shares[0][1])
    for sid, sdata in shares:
        if len(sdata) != ref_len:
            raise ValueError(
                f"inconsistent share lengths: share {sid} has "
                f"{len(sdata)} bytes, expected {ref_len}; shares are "
                "corrupt or from inconsistent splitting runs")
    result = bytearray(ref_len)
    for i in range(ref_len):
        points = [(sid + 1, sdata[i]) for sid, sdata in shares]
        result[i] = _reconstruct_byte(points, threshold)
    return bytes(result)


class DistributedWatermark:
    def __init__(self, watermark_secret: Optional[bytes] = None, mode: str = "simulation", threshold: int = 2):
        self.watermark_secret = watermark_secret or os.urandom(32)
        self.mode = mode
        self.threshold = threshold

    def _compute_share_checksum(self, share_id: int, data: bytes, index: int, nonce: bytes, total_shares: int = 0) -> bytes:
        h = hashlib.sha256()
        h.update(self.watermark_secret)
        # LA-428: total_shares must be inside the checksum -- it was
        # unauthenticated metadata, so a tampered/mixed share set could
        # alter how many shards count as the complete watermark.
        h.update(struct.pack(">III", share_id, index, total_shares))
        h.update(nonce)
        h.update(data)
        return h.digest()

    def _encrypt_share_data(self, share_id: int, data: bytes, nonce: bytes = b"") -> bytes:
        # LA-427: this repeated a single 32-byte digest -- shares longer
        # than 32 bytes reused key bytes and re-sharding the same
        # watermark produced identical ciphertext.  Counter-expanded
        # keystream bound to the per-share nonce.
        key = hashlib.sha256(self.watermark_secret + struct.pack(">I", share_id)).digest()
        stream = bytearray()
        counter = 0
        while len(stream) < len(data):
            stream.extend(hashlib.sha256(key + nonce + struct.pack(">I", counter)).digest())
            counter += 1
        return bytes(a ^ b for a, b in zip(data, stream))

    def shard_watermark(self, watermark: bytes, num_shares: int) -> List[WatermarkShare]:
        if num_shares < 2:
            raise ValueError("num_shares must be >= 2")
        if self.threshold > num_shares:
            raise ValueError("threshold cannot exceed num_shares")
        if self.threshold < 2:
            raise ValueError("threshold must be >= 2")

        if self.mode == "shamir":
            share_plaintexts = _shamir_split(watermark, self.threshold, num_shares)
        else:
            total_len = len(watermark)
            base_size = total_len // num_shares
            remainder = total_len % num_shares
            share_plaintexts = []
            offset = 0
            for i in range(num_shares):
                size = base_size + (1 if i < remainder else 0)
                share_plaintexts.append(watermark[offset:offset+size])
                offset += size

        shares = []
        for i in range(num_shares):
            nonce = os.urandom(8)
            encrypted_data = self._encrypt_share_data(i, share_plaintexts[i], nonce)
            cksum = self._compute_share_checksum(i, encrypted_data, i, nonce, num_shares)
            ws = WatermarkShare(
                share_id=i,
                total_shares=num_shares,
                data=encrypted_data + nonce,
                checksum=cksum,
                index=i,
            )
            shares.append(ws)

        return shares

    def verify_share(self, share: WatermarkShare) -> bool:
        nonce = share.data[-8:]
        encrypted_data = share.data[:-8]
        expected_cksum = self._compute_share_checksum(
            share.share_id, encrypted_data, share.index, nonce, share.total_shares)
        return hmac.compare_digest(share.checksum, expected_cksum)

    def _decrypt_share_data(self, share_id: int, encrypted_data: bytes, nonce: bytes = b"") -> bytes:
        key = hashlib.sha256(self.watermark_secret + struct.pack(">I", share_id)).digest()
        stream = bytearray()
        counter = 0
        while len(stream) < len(encrypted_data):
            stream.extend(hashlib.sha256(key + nonce + struct.pack(">I", counter)).digest())
            counter += 1
        return bytes(a ^ b for a, b in zip(encrypted_data, stream))

    def extract_from_shares(self, shares: List[WatermarkShare]) -> Optional[bytes]:
        if not shares:
            return None

        # Shamir reconstruction requires DISTINCT x-coordinates: duplicate
        # shares are not independent equations.  Before this check, every
        # Lagrange denominator was zero, _gf_inv(0) returned zero, and the
        # interpolation silently yielded a zero-filled watermark.
        ids = [s.share_id for s in shares]
        if len(set(ids)) != len(ids):
            raise ValueError(
                "extract_from_shares: duplicate share ids -- shares are not "
                "independent equations and reconstruction would be meaningless")

        # LA-428: total_shares is now authenticated per-share; extraction
        # must enforce that every share AGREES on it.  A mixed or tampered
        # metadata set used to silently reshape how many shards counted
        # as the complete watermark.
        totals = {s.total_shares for s in shares}
        if len(totals) != 1:
            return None

        valid = []
        for s in shares:
            if not self.verify_share(s):
                return None
            decrypted = self._decrypt_share_data(s.share_id, s.data[:-8], s.data[-8:])
            valid.append((s.share_id, decrypted))

        if self.mode == "shamir":
            if len(valid) < self.threshold:
                return None
            return _shamir_reconstruct(valid, self.threshold)
        else:
            if len(valid) < 2:
                return None
            sorted_shares = sorted(valid, key=lambda s: s[0])
            total = shares[0].total_shares
            if len(sorted_shares) < total:
                return None
            return b"".join(s[1] for s in sorted_shares)

    def extract_partial(self, shares: List[WatermarkShare]) -> Optional[List[bytes]]:
        results = []
        for s in shares:
            if not self.verify_share(s):
                return None
            decrypted = self._decrypt_share_data(s.share_id, s.data[:-8], s.data[-8:])
            results.append(decrypted)
        if not results:
            return None
        return results

    def extract_full(self, shares: List[WatermarkShare]) -> Optional[bytes]:
        return self.extract_from_shares(shares)

    def split_with_threshold(self, watermark: bytes, num_shares: int, threshold: int) -> List[WatermarkShare]:
        saved = self.threshold
        self.threshold = threshold
        saved_mode = self.mode
        self.mode = "shamir"
        try:
            return self.shard_watermark(watermark, num_shares)
        finally:
            self.threshold = saved
            self.mode = saved_mode

    def shard_and_distribute(self, watermark: bytes, num_shares: int) -> List[WatermarkShare]:
        shares = self.shard_watermark(watermark, num_shares)
        if self.mode != "multiprocess":
            return shares
        processes = []
        queues = []
        for s in shares:
            q = _ctx().Queue()
            p = _ctx().Process(target=_watermark_holder, args=(s, q))
            p.start()
            processes.append(p)
            queues.append(q)
        # LA-429: joining children before draining their queues is the
        # classic multiprocessing deadlock -- a child blocked in put()
        # (pipe buffer full or flush thread not yet drained) never exits,
        # so join() hangs forever.  Drain first, then join with a bounded
        # wait and terminate stragglers.
        for q in queues:
            try:
                q.get(timeout=5)
            except Exception:
                pass
        for p in processes:
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()
                p.join(timeout=1)
        return shares

    def extract_multiprocess(self, shares: List[WatermarkShare]) -> Optional[bytes]:
        queues = []
        processes = []
        for s in shares:
            q = _ctx().Queue()
            p = _ctx().Process(target=_watermark_holder, args=(s, q))
            p.start()
            processes.append(p)
            queues.append(q)
        collected = []
        # Collect with a longer per-queue budget and a retry, rather than one
        # 5 s wait followed by `except: pass`.
        #
        # That silent drop was a data-integrity bug, not just a slow test: a
        # child process that had not been scheduled yet when the timeout fired
        # meant its share was DISCARDED, extract_full then reconstructed from a
        # short list and returned None, and the caller could not tell "the
        # watermark is absent" from "a worker was slow". Under load -- forty
        # concurrent test processes each forking four children -- that happened
        # roughly one run in twenty.
        #
        # A dropped share is now only tolerated if it happens for EVERY share
        # (in which case there is genuinely nothing to reconstruct); a partial
        # collection raises, because half a watermark set must never be
        # silently treated as a whole one.
        for idx, q in enumerate(queues):
            share_data = None
            for _attempt in range(4):
                try:
                    share_data = q.get(timeout=15)
                    break
                except Exception:
                    if _attempt == 3:
                        break
            if share_data is not None:
                collected.append(share_data)
        for p in processes:
            if p.is_alive():
                p.terminate()
            p.join(timeout=1)
        if not collected:
            return None
        if len(collected) != len(queues):
            raise RuntimeError(
                "extract_multiprocess lost %d of %d shares; refusing to "
                "reconstruct a watermark from an incomplete share set"
                % (len(queues) - len(collected), len(queues)))
        return self.extract_full(collected)


def _watermark_holder(share: WatermarkShare, queue):
    queue.put(share)
