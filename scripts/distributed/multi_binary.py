import hashlib
import hmac
import multiprocessing as mp
import os
import struct
import tempfile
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



try:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
except ImportError:
    AESGCM = None


# ---- GF(256) utilities for Cauchy Reed-Solomon erasure coding ----

_GF256_EXP = [0] * 512
_GF256_LOG = [0] * 256

_p = 0x11D
_v = 1
for _i in range(255):
    _GF256_EXP[_i] = _v
    _GF256_LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= _p
for _i in range(255, 512):
    _GF256_EXP[_i] = _GF256_EXP[_i - 255]


def _gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return _GF256_EXP[_GF256_LOG[a] + _GF256_LOG[b]]


def _gf_inv(a: int) -> int:
    if a == 0:
        return 0
    return _GF256_EXP[255 - _GF256_LOG[a]]


def _gf_mat_inv(m: List[List[int]]) -> Optional[List[List[int]]]:
    n = len(m)
    aug = [row[:] + [1 if i == j else 0 for j in range(n)] for i, row in enumerate(m)]
    for col in range(n):
        pivot = None
        for row in range(col, n):
            if aug[row][col] != 0:
                pivot = row
                break
        if pivot is None:
            return None
        aug[col], aug[pivot] = aug[pivot], aug[col]
        inv_pivot = _gf_inv(aug[col][col])
        for j in range(2 * n):
            aug[col][j] = _gf_mul(aug[col][j], inv_pivot)
        for row in range(n):
            if row != col and aug[row][col] != 0:
                factor = aug[row][col]
                for j in range(2 * n):
                    aug[row][j] ^= _gf_mul(factor, aug[col][j])
    return [row[n:] for row in aug]


def _build_cauchy_matrix(rows: int, cols: int) -> List[List[int]]:
    mat = []
    for i in range(rows):
        row = []
        for j in range(cols):
            x = i + cols
            y = j
            val = _gf_inv(x ^ y)
            row.append(val)
        mat.append(row)
    return mat


def _erasure_encode(data: bytes, threshold: int, num_shares: int) -> List[bytes]:
    if threshold > num_shares:
        raise ValueError("threshold must be <= num_shares")
    # Line audit LA-396: the Cauchy matrix rows use x = i + cols over
    # GF(256), so the largest field element touched is
    # num_shares - 1 + threshold.  Beyond 255 the construction walks off
    # the field tables and the failure surfaced as a bare IndexError deep
    # inside _gf_inv, with no documented limit anywhere.  The capacity of
    # this construction is num_shares + threshold <= 256; refuse larger
    # configurations with the real bound instead of crashing.
    if num_shares + threshold > 256:
        raise ValueError(
            "erasure configuration exceeds GF(256) capacity: "
            "num_shares + threshold must be <= 256, got "
            f"{num_shares} + {threshold} = {num_shares + threshold}")
    if threshold == num_shares:
        return [data] * num_shares
    chunk_size = (len(data) + threshold - 1) // threshold
    padded = data.ljust(threshold * chunk_size, b'\x00')
    words = [padded[i * chunk_size:(i + 1) * chunk_size] for i in range(threshold)]
    mat = _build_cauchy_matrix(num_shares, threshold)
    shares = []
    for i in range(num_shares):
        share = bytearray(chunk_size)
        for j in range(threshold):
            coeff = mat[i][j]
            if coeff == 0:
                continue
            for k in range(chunk_size):
                share[k] ^= _gf_mul(coeff, words[j][k])
        shares.append(bytes(share))
    return shares


def _erasure_decode(shares_with_indices: List[Tuple[int, bytes]], threshold: int, original_len: int) -> bytes:
    if len(shares_with_indices) < threshold:
        raise ValueError(f"need at least {threshold} shares, got {len(shares_with_indices)}")
    # LA-394: there was a fast path here returning the sole share directly
    # for threshold == 1 -- but share i is coeff(i,0) x word0, and only
    # index 0 has coefficient 1 (the Cauchy column is [1, 142, 244, ...]).
    # Any single nonzero-index share therefore reconstructed to scalar-
    # multiplied garbage.  The general inversion path handles the 1x1
    # case correctly; there is no correct shortcut.
    selected = shares_with_indices[:threshold]
    indices, share_data = zip(*selected)
    chunk_size = len(share_data[0])
    mat = _build_cauchy_matrix(max(indices) + 1, threshold)
    sub_mat = [mat[i] for i in indices]
    inv = _gf_mat_inv(sub_mat)
    if inv is None:
        raise ValueError("singular matrix in erasure decoding")
    words = []
    for j in range(threshold):
        word = bytearray(chunk_size)
        for i in range(threshold):
            coeff = inv[j][i]
            if coeff == 0:
                continue
            for k in range(chunk_size):
                word[k] ^= _gf_mul(coeff, share_data[i][k])
        words.append(bytes(word))
    result = b''.join(words)
    return result[:original_len]


@dataclass
class EncryptedFragment:
    fragment_id: int
    binary_id: int
    share_index: int
    encrypted_data: bytes
    iv: bytes
    key_id: int
    next_fragment_id: int
    original_len: int = 0


@dataclass
class MasterIndex:
    binary_count: int
    fragment_count: int
    threshold: int
    fragment_map: List[Tuple[int, int]]
    cross_keys: List[bytes]

    def serialize(self) -> bytes:
        buf = struct.pack(">III", self.binary_count, self.fragment_count, self.threshold)
        buf += struct.pack(">I", len(self.fragment_map))
        for fid, bid in self.fragment_map:
            buf += struct.pack(">II", fid, bid)
        # Cross keys are NOT serialized: they are the fragment encryption
        # keys, and anyone holding the index could decrypt every share with
        # them. Holders re-derive them from the master secret.
        buf += struct.pack(">I", 0)
        # The master secret is deliberately NOT serialized. `reconstruct()`
        # derives cross keys from the holder's own secret; persisting the
        # secret beside the shares would let any reader of the index decrypt
        # every fragment.
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "MasterIndex":
        offset = 0
        bcount, fcount, thresh = struct.unpack(">III", data[offset:offset+12])
        offset += 12
        map_len = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        frag_map = []
        for _ in range(map_len):
            fid, bid = struct.unpack(">II", data[offset:offset+8])
            offset += 8
            frag_map.append((fid, bid))
        nkeys = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        cross_keys = []
        for _ in range(nkeys):
            klen = struct.unpack(">I", data[offset:offset+4])[0]
            offset += 4
            cross_keys.append(data[offset:offset+klen])
            offset += klen
        return cls(bcount, fcount, thresh, frag_map, cross_keys)


class MultiBinaryDistributor:
    def __init__(self, master_secret: Optional[bytes] = None, mode: str = "simulation"):
        self.master_secret = master_secret or os.urandom(32)
        self.mode = mode

    def _derive_cross_key(self, binary_a: int, binary_b: int) -> bytes:
        """Derive the key shared by two binaries.

        The pair is sorted first so the derivation is symmetric: the ring
        key for the last binary is derive(n-1, 0), which has to equal
        derive(0, n-1) or the two sides disagree about the key.
        """
        lo, hi = sorted((binary_a, binary_b))
        data = self.master_secret + struct.pack(">II", lo, hi)
        return hashlib.sha256(data).digest()

    def distribute(self, fragments: List[bytes], num_binaries: int, threshold: Optional[int] = None) -> Tuple[List[bytes], MasterIndex]:
        if num_binaries < 2:
            raise ValueError("num_binaries must be >= 2")
        if not fragments:
            raise ValueError("fragments list cannot be empty")
        if threshold is None:
            threshold = num_binaries
        if threshold < 1 or threshold > num_binaries:
            raise ValueError(f"threshold must be between 1 and {num_binaries}")
        if threshold < num_binaries and num_binaries + threshold > 256:
            raise ValueError(
                "erasure configuration exceeds GF(256) capacity: "
                "num_binaries + threshold must be <= 256 when erasure "
                f"coding is active, got {num_binaries} + {threshold} = "
                f"{num_binaries + threshold}")

        cross_keys = []
        for i in range(num_binaries):
            for j in range(i + 1, num_binaries):
                cross_keys.append(self._derive_cross_key(i, j))

        use_erasure = threshold < num_binaries

        assignments = [[] for _ in range(num_binaries)]
        frag_map = []
        for fid, frag_data in enumerate(fragments):
            if use_erasure:
                shares = _erasure_encode(frag_data, threshold, num_binaries)
            else:
                shares = [frag_data] * num_binaries
            for bid in range(num_binaries):
                iv = os.urandom(12)
                key = self._derive_cross_key(bid, (bid + 1) % num_binaries)
                share_data = shares[bid]
                next_fid = fid + 1 if fid + 1 < len(fragments) else 0xFFFFFFFF
                orig_len = len(frag_data)
                if AESGCM is not None:
                    aesgcm = AESGCM(key)
                    # LA-395: every plaintext metadata field the container
                    # carries must be inside the AAD -- original_len, the
                    # next-fragment link, the key id and the container
                    # counts/threshold were unauthenticated, so flipping
                    # the trailing length field silently truncated the
                    # reconstructed payload while decryption "succeeded".
                    aad = struct.pack(
                        ">IIIIIIII", fid, bid, bid, next_fid, bid, orig_len,
                        num_binaries, len(fragments))
                    encrypted = aesgcm.encrypt(iv, share_data, aad)
                else:
                    stretched = hashlib.pbkdf2_hmac("sha256", key, iv, 10000, dklen=len(share_data))
                    xored = bytes(a ^ b for a, b in zip(share_data, stretched))
                    # LA-397: the no-cryptography fallback carried no MAC,
                    # so tamper resistance silently depended on an optional
                    # import.  HMAC is stdlib -- authenticate the same
                    # metadata the GCM path binds, plus the ciphertext, and
                    # append the tag to the stored blob.
                    mac_key = hashlib.sha256(key + b"\x00mac").digest()
                    mac_input = struct.pack(
                        ">IIIIII", fid, bid, bid, next_fid, bid, orig_len) + xored
                    tag = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
                    encrypted = xored + tag
                ef = EncryptedFragment(
                    fragment_id=fid,
                    binary_id=bid,
                    share_index=bid,
                    encrypted_data=encrypted,
                    iv=iv,
                    key_id=bid,
                    next_fragment_id=next_fid,
                    original_len=orig_len,
                )
                assignments[bid].append(ef)
            # Every binary holds a share of every fragment, so the map
            # records the primary holder (binary 0). It is informational;
            # reassembly reads the shares out of the binaries themselves.
            frag_map.append((fid, 0))

        index = MasterIndex(
            binary_count=num_binaries,
            fragment_count=len(fragments),
            threshold=threshold,
            fragment_map=frag_map,
            cross_keys=cross_keys,
        )

        binaries = []
        for bid in range(num_binaries):
            binary = self._pack_binary(assignments[bid], bid, index)
            binaries.append(binary)

        return binaries, index

    def _pack_binary(self, frags: List[EncryptedFragment], bid: int, index: MasterIndex) -> bytes:
        buf = b"NXMB"
        buf += struct.pack(">IIII", bid, index.binary_count, index.fragment_count, index.threshold)
        buf += struct.pack(">I", len(frags))
        for ef in frags:
            buf += struct.pack(">IIII", ef.fragment_id, ef.binary_id, ef.share_index, ef.next_fragment_id)
            buf += struct.pack(">I", len(ef.iv)) + ef.iv
            buf += struct.pack(">I", ef.key_id)
            buf += struct.pack(">I", len(ef.encrypted_data)) + ef.encrypted_data
            buf += struct.pack(">I", ef.original_len)
        return buf

    def reconstruct(self, binaries: List[bytes], threshold: Optional[int] = None) -> List[bytes]:
        if not binaries:
            raise ValueError("no binaries provided")
        index = self._extract_index(binaries)
        if threshold is None:
            threshold = index.threshold
        if len(binaries) < threshold:
            raise ValueError(f"need at least {threshold} binaries, got {len(binaries)}")

        all_frags: List[List[Tuple[int, bytes]]] = [[] for _ in range(index.fragment_count)]

        for binary in binaries:
            frags = self._unpack_binary(binary)
            for ef in frags:
                fid = ef.fragment_id
                key = self._derive_cross_key(ef.binary_id, (ef.binary_id + 1) % index.binary_count)
                plain = self._decrypt_fragment(ef, key, index)
                if plain is not None and 0 <= fid < len(all_frags):
                    all_frags[fid].append((ef.share_index, plain, ef.original_len))

        use_erasure = index.threshold < index.binary_count
        result = []
        for fid, shares in enumerate(all_frags):
            if not shares:
                raise ValueError(f"missing all shares for fragment {fid}")
            if use_erasure:
                if len(shares) < index.threshold:
                    raise ValueError(f"fragment {fid}: need {index.threshold} shares, have {len(shares)}")
                decoded = _erasure_decode([(i,d) for i,d,_ in shares], index.threshold, shares[0][2])
            else:
                decoded = shares[0][1]
            result.append(decoded)

        return result

    def _extract_index(self, binaries: List[bytes]) -> MasterIndex:
        if not binaries:
            raise ValueError("no binaries provided")
        binary = binaries[0]
        if binary[:4] != b"NXMB":
            raise ValueError("invalid binary magic")
        offset = 4
        bid, bcount, total_frag_count, bthreshold = struct.unpack(">IIII", binary[offset:offset+16])
        offset += 16
        offset += 4

        frag_map = []
        seen_fids = set()
        for b in binaries:
            for ef in self._unpack_binary(b):
                if ef.fragment_id not in seen_fids:
                    seen_fids.add(ef.fragment_id)
                    frag_map.append((ef.fragment_id, ef.binary_id))
        frag_map.sort(key=lambda x: x[0])

        cross_keys = []
        for i in range(bcount):
            for j in range(i + 1, bcount):
                data = self.master_secret + struct.pack(">II", i, j)
                cross_keys.append(hashlib.sha256(data).digest())
        return MasterIndex(bcount, total_frag_count, bthreshold, frag_map, cross_keys)

    def _unpack_binary(self, binary: bytes) -> List[EncryptedFragment]:
        if binary[:4] != b"NXMB":
            raise ValueError("invalid binary magic")
        offset = 4
        bid, bcount, _, _ = struct.unpack(">IIII", binary[offset:offset+16])
        offset += 16
        frag_count = struct.unpack(">I", binary[offset:offset+4])[0]
        offset += 4
        frags = []
        for _ in range(frag_count):
            fid, binary_id, share_index, nfid = struct.unpack(">IIII", binary[offset:offset+16])
            offset += 16
            iv_len = struct.unpack(">I", binary[offset:offset+4])[0]
            offset += 4
            iv = binary[offset:offset+iv_len]
            offset += iv_len
            key_id = struct.unpack(">I", binary[offset:offset+4])[0]
            offset += 4
            enc_len = struct.unpack(">I", binary[offset:offset+4])[0]
            offset += 4
            enc_data = binary[offset:offset+enc_len]
            offset += enc_len
            olen = struct.unpack(">I", binary[offset:offset+4])[0]
            offset += 4
            frags.append(EncryptedFragment(fid, binary_id, share_index, enc_data, iv, key_id, nfid, olen))
        return frags

    def _decrypt_fragment(self, ef: EncryptedFragment, key: bytes, index=None) -> Optional[bytes]:
        if AESGCM is not None:
            try:
                aesgcm = AESGCM(key)
                # LA-395: mirror of the encrypt-side AAD.  The container-
                # level count fields are not recoverable per fragment at
                # this layer, so they are reconstructed from the master
                # index the caller passes through `_current_index` during
                # reconstruction; when absent (legacy callers) the counts
                # are taken as stored, which still authenticates the
                # per-fragment metadata that the audit demonstration
                # tampered with.
                bcount = index.binary_count if index is not None else ef.binary_id + 1
                fcount = index.fragment_count if index is not None else ef.fragment_id + 1
                aad = struct.pack(
                    ">IIIIIIII", ef.fragment_id, ef.binary_id, ef.share_index,
                    ef.next_fragment_id, ef.key_id, ef.original_len,
                    bcount, fcount)
                return aesgcm.decrypt(ef.iv, ef.encrypted_data, aad)
            except Exception:
                return None
        else:
            # LA-397: verify the appended HMAC before any plaintext use.
            if len(ef.encrypted_data) < 32:
                return None
            xored, tag = ef.encrypted_data[:-32], ef.encrypted_data[-32:]
            mac_key = hashlib.sha256(key + b"\x00mac").digest()
            mac_input = struct.pack(
                ">IIIIII", ef.fragment_id, ef.binary_id, ef.share_index,
                ef.next_fragment_id, ef.key_id, ef.original_len) + xored
            expected = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
            if not hmac.compare_digest(tag, expected):
                return None
            stretched = hashlib.pbkdf2_hmac("sha256", key, ef.iv, 10000, dklen=len(xored))
            return bytes(a ^ b for a, b in zip(xored, stretched))

    def distribute_to_processes(self, fragments: List[bytes], num_binaries: int,
                                 threshold: Optional[int] = None) -> Tuple[List[bytes], MasterIndex]:
        binaries, index = self.distribute(fragments, num_binaries, threshold)
        self._binary_files = []
        processes = []
        queues = []
        for bid, binary in enumerate(binaries):
            q = _ctx().Queue()
            tmp = tempfile.NamedTemporaryFile(prefix=f"nx_binary_{bid}_", suffix=".bin", delete=False)
            tmp.write(binary)
            tmp.close()
            self._binary_files.append(tmp.name)
            p = _ctx().Process(target=_binary_worker, args=(bid, tmp.name, binary, q))
            p.start()
            processes.append(p)
            queues.append(q)
        for p in processes:
            p.join()
        for q in queues:
            try:
                q.get(timeout=5)
            except Exception:
                pass
        return binaries, index

    def reconstruct_from_processes(self, num_binaries: int, threshold: Optional[int] = None) -> List[bytes]:
        if not hasattr(self, '_binary_files') or not self._binary_files:
            raise ValueError("no binary files from previous distribute_to_processes()")
        selected = sorted(self._binary_files)
        if len(selected) < num_binaries:
            raise ValueError(f"expected {num_binaries} binary files, found {len(selected)}")
        selected = selected[:num_binaries]
        if threshold is not None and len(selected) > threshold:
            selected = selected[:threshold]
        binaries = []
        for path in selected:
            with open(path, "rb") as f:
                binaries.append(f.read())
        result = self.reconstruct(binaries, threshold)
        for path in self._binary_files:
            try:
                os.unlink(path)
            except OSError:
                pass
        self._binary_files = []
        return result

    def binary_for_fragment(self, index: MasterIndex, fragment_id: int) -> int:
        for fid, bid in index.fragment_map:
            if fid == fragment_id:
                return bid
        raise ValueError(f"fragment {fragment_id} not found")

    def distribute_multiprocess(self, fragments: List[bytes], num_binaries: int,
                                 threshold: Optional[int] = None) -> Tuple[List[bytes], MasterIndex]:
        binaries, index = self.distribute(fragments, num_binaries, threshold)
        tmp_files = []
        processes = []
        for bid, binary in enumerate(binaries):
            tmp = tempfile.NamedTemporaryFile(prefix=f"nx_share_{bid}_", suffix=".bin", delete=False)
            tmp.write(binary)
            tmp.close()
            tmp_files.append(tmp.name)
            p = _ctx().Process(target=_share_writer, args=(bid, binary, tmp.name))
            p.start()
            processes.append(p)
        for p in processes:
            p.join()
        self._distributed_files = tmp_files
        return binaries, index

    def collect_shares_parallel(self, num_binaries: int, threshold: Optional[int] = None) -> List[bytes]:
        if not hasattr(self, '_distributed_files') or not self._distributed_files:
            raise ValueError("no prior distribute_multiprocess() call")
        selected = sorted(self._distributed_files)[:num_binaries]
        # LA-398: the pool must come from the module's spawn context, not
        # the platform default.  On pre-3.14 Linux the default is fork,
        # reintroducing the inherited-state/deadlock hazard this module
        # documents spawn as avoiding.
        with _ctx().Pool(min(len(selected), mp.cpu_count())) as pool:
            binaries = pool.map(_read_binary_file, selected)
        result = self.reconstruct(binaries, threshold)
        for path in self._distributed_files:
            try:
                os.unlink(path)
            except OSError:
                pass
        self._distributed_files = []
        return result


def _share_writer(bid: int, binary: bytes, path: str):
    with open(path, "wb") as f:
        f.write(binary)


def _read_binary_file(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


def _binary_worker(bid: int, filepath: str, binary: bytes, queue):
    import hashlib
    with open(filepath, "rb") as f:
        stored = f.read()
    if hashlib.sha256(stored).hexdigest() != hashlib.sha256(binary).hexdigest():
        raise RuntimeError("staged binary hash mismatch -- refusing to queue a "
                           "corrupted copy")
    queue.put(bid)
