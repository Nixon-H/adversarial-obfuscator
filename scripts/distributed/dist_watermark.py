"""Distributed watermark splitting and process-backed share custody.

``multiprocess`` mode is deliberately narrow and honest about its
boundary: spawned worker processes write encrypted, serialized shares to
private local custody files and extraction later re-reads, digests, and
cryptographically verifies those independent copies.  This provides real
process-separated storage and recovery behaviour on one host.  It is not
network distribution, and it is not a confidentiality boundary against a
same-user or root adversary who can inspect the coordinator or temporary
filesystem.
"""

import hashlib
import hmac
import os
import shutil
import struct
import tempfile
import weakref
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple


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
    # Local, in-process custody locator.  It is intentionally NOT part of
    # the serialized representation: custody is a live local distribution
    # relationship, not portable share metadata.
    distribution_id: Optional[str] = None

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


def _compute_share_checksum_with_secret(
    secret: bytes,
    share_id: int,
    data: bytes,
    index: int,
    nonce: bytes,
    total_shares: int,
) -> bytes:
    h = hashlib.sha256()
    h.update(secret)
    # LA-428: total_shares must be inside the checksum -- it was
    # unauthenticated metadata, so a tampered/mixed share set could
    # alter how many shards count as the complete watermark.
    h.update(struct.pack(">III", share_id, index, total_shares))
    h.update(nonce)
    h.update(data)
    return h.digest()


def _verify_share_with_secret(secret: bytes, share: WatermarkShare) -> bool:
    if len(share.data) < 8 or len(share.checksum) != hashlib.sha256().digest_size:
        return False
    nonce = share.data[-8:]
    encrypted_data = share.data[:-8]
    expected = _compute_share_checksum_with_secret(
        secret, share.share_id, encrypted_data, share.index, nonce, share.total_shares)
    return hmac.compare_digest(share.checksum, expected)


def _cleanup_distribution_storage(distributions: Dict[str, Dict[str, object]]) -> None:
    """Best-effort removal of live custody directories.

    A weakref finalizer owns this function at interpreter exit.  It must
    therefore avoid touching the DistributedWatermark instance itself.
    """
    for dist in list(distributions.values()):
        path = dist.get("storage_dir")
        if isinstance(path, str):
            shutil.rmtree(path, ignore_errors=True)
    distributions.clear()


class DistributedWatermark:
    def __init__(self, watermark_secret: Optional[bytes] = None, mode: str = "simulation", threshold: int = 2):
        self.watermark_secret = watermark_secret or os.urandom(32)
        self.mode = mode
        self.threshold = threshold
        self._distributions: Dict[str, Dict[str, object]] = {}
        self._last_recovery_report: Optional[Dict[str, object]] = None
        self._custody_finalizer = weakref.finalize(
            self, _cleanup_distribution_storage, self._distributions)

    def _compute_share_checksum(self, share_id: int, data: bytes, index: int, nonce: bytes, total_shares: int = 0) -> bytes:
        return _compute_share_checksum_with_secret(
            self.watermark_secret, share_id, data, index, nonce, total_shares)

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
        return _verify_share_with_secret(self.watermark_secret, share)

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

    @staticmethod
    def _share_structure(share: WatermarkShare) -> Tuple[int, int, int]:
        return (share.share_id, share.index, share.total_shares)

    def _locate_distribution(self, shares: List[WatermarkShare]) -> Optional[str]:
        """Locate live custody for ``shares`` without trusting their bytes.

        The caller-supplied objects are only a locator.  Extraction below
        never reads their encrypted payload or checksum; it re-reads the
        process-written custody copies instead.  Untagged serialized copies
        may locate a uniquely matching live distribution by structural
        identity, but ambiguity or absence is an error rather than an echo.
        """
        if not shares:
            return None
        tagged = {s.distribution_id for s in shares if s.distribution_id is not None}
        if len(tagged) == 1:
            distribution_id = next(iter(tagged))
            return distribution_id if distribution_id in self._distributions else None
        if len(tagged) > 1:
            return None

        wanted = {self._share_structure(s) for s in shares}
        matches = []
        for distribution_id, dist in self._distributions.items():
            records = dist.get("records", [])
            structures = {
                (int(record["share_id"]), int(record["index"]), int(dist["total_shares"]))
                for record in records  # type: ignore[union-attr]
            }
            if wanted and wanted <= structures:
                matches.append(distribution_id)
        return matches[0] if len(matches) == 1 else None

    def shard_and_distribute(self, watermark: bytes, num_shares: int) -> List[WatermarkShare]:
        shares = self.shard_watermark(watermark, num_shares)
        if self.mode != "multiprocess":
            return shares

        distribution_id = os.urandom(8).hex()
        storage_dir = tempfile.mkdtemp(prefix="nxwm-%s-" % distribution_id)
        os.chmod(storage_dir, 0o700)
        ctx = _ctx()
        workers = []
        try:
            for share in shares:
                queue = ctx.Queue()
                process = ctx.Process(
                    target=_watermark_holder,
                    args=(share, queue, storage_dir, distribution_id, self.watermark_secret),
                )
                process.start()
                workers.append((share, queue, process))

            acknowledgements = []
            collection_errors = []
            # LA-429: drain the result queues before joining children.  The
            # acknowledgements are small, but ordering the operations this way
            # keeps a blocked writer from turning join() into an unbounded hang.
            for share, queue, _process in workers:
                try:
                    acknowledgements.append((share, queue.get(timeout=10)))
                except Exception as exc:
                    collection_errors.append((share.share_id, type(exc).__name__))

            for _share, _queue, process in workers:
                process.join(timeout=5)
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=1)

            if collection_errors or len(acknowledgements) != len(workers):
                raise RuntimeError(
                    "multiprocess watermark distribution failed: missing worker "
                    "acknowledgements for %d of %d shares"
                    % (len(workers) - len(acknowledgements), len(workers)))

            records = []
            distributed_shares = []
            worker_failures = []
            for original, ack in acknowledgements:
                if not isinstance(ack, dict) or not ack.get("ok"):
                    worker_failures.append((original.share_id, ack))
                    continue
                if ack.get("distribution_id") != distribution_id:
                    raise RuntimeError("watermark worker acknowledged the wrong distribution")
                if ack.get("share_id") != original.share_id or ack.get("index") != original.index:
                    raise RuntimeError("watermark worker acknowledged the wrong share")

                path = ack.get("path")
                if not isinstance(path, str) or os.path.dirname(os.path.abspath(path)) != os.path.abspath(storage_dir):
                    raise RuntimeError("watermark worker returned a custody path outside the distribution directory")
                with open(path, "rb") as fh:
                    stored = fh.read()
                digest = hashlib.sha256(stored).hexdigest()
                if digest != ack.get("sha256") or len(stored) != ack.get("size"):
                    raise RuntimeError("watermark custody digest/size does not match the worker attestation")

                recovered = WatermarkShare.deserialize(stored)
                if self._share_structure(recovered) != self._share_structure(original):
                    raise RuntimeError("watermark custody contains structurally wrong share metadata")
                if recovered.serialize() != stored:
                    raise RuntimeError("watermark custody serialization is not canonical")
                if not self.verify_share(recovered):
                    raise RuntimeError("watermark custody failed cryptographic verification")

                recovered.distribution_id = distribution_id
                distributed_shares.append(recovered)
                records.append({
                    "share_id": recovered.share_id,
                    "index": recovered.index,
                    "path": path,
                    "size": len(stored),
                    "sha256": digest,
                    "worker_pid": int(ack.get("pid", 0)),
                    "worker_validated": True,
                })

            if worker_failures or len(distributed_shares) != len(shares):
                raise RuntimeError(
                    "multiprocess watermark distribution failed worker validation "
                    "for %d of %d shares"
                    % (len(shares) - len(distributed_shares), len(shares)))

            self._distributions[distribution_id] = {
                "storage_dir": storage_dir,
                "records": records,
                "total_shares": num_shares,
                "boundary": "local process-separated custody; not network distribution or same-user isolation",
            }
            return distributed_shares
        except Exception:
            shutil.rmtree(storage_dir, ignore_errors=True)
            raise
        finally:
            for _share, queue, process in workers:
                if process.is_alive():
                    process.terminate()
                    process.join(timeout=1)
                queue.close()
                queue.join_thread()

    def extract_multiprocess(self, shares: List[WatermarkShare]) -> Optional[bytes]:
        """Recover a watermark from live process-written custody.

        ``shares`` selects which custody distribution to use.  Their in-memory
        payload bytes are intentionally ignored, so tampering with the caller's
        copy cannot substitute different share material.  Supplying shares that
        were never distributed is an error; this method no longer spawns echo
        workers to pretend that local arguments were distributed.
        """
        if not shares:
            return None
        distribution_id = self._locate_distribution(shares)
        if distribution_id is None:
            raise RuntimeError(
                "extract_multiprocess requires live custody created by "
                "shard_and_distribute(); refusing to echo caller-supplied shares")

        dist = self._distributions[distribution_id]
        recovered = []
        storage_errors = []
        records = dist["records"]
        for record in records:  # type: ignore[union-attr]
            share_id = int(record["share_id"])
            try:
                path = str(record["path"])
                with open(path, "rb") as fh:
                    stored = fh.read()
                if len(stored) != int(record["size"]):
                    raise ValueError("custody size mismatch")
                if hashlib.sha256(stored).hexdigest() != record["sha256"]:
                    raise ValueError("custody digest mismatch")
                share = WatermarkShare.deserialize(stored)
                if (share.share_id, share.index) != (share_id, int(record["index"])):
                    raise ValueError("custody metadata mismatch")
                if share.serialize() != stored:
                    raise ValueError("custody serialization mismatch")
                if not self.verify_share(share):
                    raise ValueError("custody cryptographic verification failed")
                share.distribution_id = distribution_id
                recovered.append(share)
            except Exception as exc:
                storage_errors.append({"share_id": share_id, "error": type(exc).__name__})

        required = self.threshold if self.mode == "shamir" else int(dist["total_shares"])
        report = {
            "distribution_id": distribution_id,
            "custody_backend": "process-written local files",
            "security_boundary": dist["boundary"],
            "shares_requested": len(shares),
            "shares_recovered": len(recovered),
            "shares_required": required,
            "storage_errors": storage_errors,
        }
        self._last_recovery_report = report

        if len(recovered) < required:
            report["reconstruction"] = "insufficient_valid_custody"
            return None
        result = self.extract_full(recovered)
        report["reconstruction"] = "recovered" if result is not None else "cryptographic_rejection"
        return result

    def get_last_recovery_report(self) -> Optional[Dict[str, object]]:
        if self._last_recovery_report is None:
            return None
        report = dict(self._last_recovery_report)
        report["storage_errors"] = [dict(e) for e in self._last_recovery_report.get("storage_errors", [])]
        return report

    def close_distribution(self, distribution_id: str) -> bool:
        dist = self._distributions.pop(distribution_id, None)
        if dist is None:
            return False
        shutil.rmtree(str(dist["storage_dir"]), ignore_errors=True)
        return True

    def close(self) -> None:
        _cleanup_distribution_storage(self._distributions)

    def __enter__(self) -> "DistributedWatermark":
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()


def _watermark_holder(
    share: WatermarkShare,
    queue,
    storage_dir: str,
    distribution_id: str,
    watermark_secret: bytes,
):
    """Store one serialized share in private custody and attest metadata only.

    The worker deliberately does not echo the share object.  Its queue result
    is a validation attestation (path, digest, size, pid); the parent then
    independently re-reads and verifies the custody bytes before accepting the
    distribution.
    """
    path = None
    try:
        payload = share.serialize()
        filename = "share_%d_%d.bin" % (share.share_id, share.index)
        path = os.path.join(storage_dir, filename)
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(payload)
            fh.flush()
            os.fsync(fh.fileno())
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

        with open(path, "rb") as fh:
            stored = fh.read()
        if stored != payload:
            raise ValueError("custody readback mismatch")
        recovered = WatermarkShare.deserialize(stored)
        if (recovered.share_id, recovered.total_shares, recovered.index) != (
            share.share_id, share.total_shares, share.index
        ):
            raise ValueError("custody structural metadata mismatch")
        if not _verify_share_with_secret(watermark_secret, recovered):
            raise ValueError("custody cryptographic verification failed")

        queue.put({
            "ok": True,
            "distribution_id": distribution_id,
            "share_id": share.share_id,
            "index": share.index,
            "path": path,
            "size": len(stored),
            "sha256": hashlib.sha256(stored).hexdigest(),
            "pid": os.getpid(),
        })
    except Exception as exc:
        if path:
            try:
                os.unlink(path)
            except OSError:
                pass
        queue.put({
            "ok": False,
            "distribution_id": distribution_id,
            "share_id": getattr(share, "share_id", -1),
            "index": getattr(share, "index", -1),
            "error": type(exc).__name__,
            "pid": os.getpid(),
        })
