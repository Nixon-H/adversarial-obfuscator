import hashlib
import hmac
import os
import struct
from dataclasses import dataclass
from multiprocessing.shared_memory import SharedMemory
from typing import List, Optional, Tuple

from .process_ctx import process_context


@dataclass
class FragmentState:
    fragment_id: int
    data: bytes
    process_id: int
    process_entropy: int


@dataclass
class CrossProcessChain:
    fragments: List[FragmentState]
    shared_memory_key: bytes
    key_bindings: List[Tuple[int, int, bytes]]

    def serialize(self) -> bytes:
        buf = struct.pack(">I", len(self.fragments))
        for fs in self.fragments:
            buf += struct.pack(">IIQ", fs.fragment_id, fs.process_id, fs.process_entropy)
            buf += struct.pack(">I", len(fs.data)) + fs.data
        buf += struct.pack(">I", len(self.shared_memory_key)) + self.shared_memory_key
        buf += struct.pack(">I", len(self.key_bindings))
        for pid, fid, key in self.key_bindings:
            buf += struct.pack(">II", pid, fid)
            buf += struct.pack(">I", len(key)) + key
        return buf

    @classmethod
    def deserialize(cls, data: bytes) -> "CrossProcessChain":
        offset = 0
        nfrags = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        frags = []
        for _ in range(nfrags):
            fid, pid, pent = struct.unpack(">IIQ", data[offset:offset+16])
            offset += 16
            dlen = struct.unpack(">I", data[offset:offset+4])[0]
            offset += 4
            fdata = data[offset:offset+dlen]
            offset += dlen
            frags.append(FragmentState(fid, fdata, pid, pent))
        klen = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        smk = data[offset:offset+klen]
        offset += klen
        nbinds = struct.unpack(">I", data[offset:offset+4])[0]
        offset += 4
        binds = []
        for _ in range(nbinds):
            pid, fid = struct.unpack(">II", data[offset:offset+8])
            offset += 8
            klen2 = struct.unpack(">I", data[offset:offset+4])[0]
            offset += 4
            key = data[offset:offset+klen2]
            offset += klen2
            binds.append((pid, fid, key))
        return cls(frags, smk, binds)


class CrossProcessBinder:
    def __init__(self, shared_secret: Optional[bytes] = None):
        self.shared_secret = shared_secret or os.urandom(32)

    def _process_entropy(self) -> int:
        return int.from_bytes(os.urandom(8), "big")

    def _derive_process_key(self, pid: int, entropy: int, fragment_id: int) -> bytes:
        data = self.shared_secret + struct.pack(">IQQ", pid, entropy, fragment_id)
        return hashlib.sha256(data).digest()

    def _shared_memory_name(self, pid_a: int, pid_b: int) -> str:
        low = min(pid_a, pid_b)
        high = max(pid_a, pid_b)
        h = hashlib.sha256(struct.pack(">II", low, high)).hexdigest()[:16]
        return f"nx_shm_{h}"

    def bind_across_processes(self, fragments: List[Tuple[bytes, int]]) -> CrossProcessChain:
        if not fragments:
            raise ValueError("no fragments provided")

        chain_fragments = []
        key_bindings = []

        for fid, (data, pid) in enumerate(fragments):
            entropy = self._process_entropy()
            key = self._derive_process_key(pid, entropy, fid)
            fs = FragmentState(
                fragment_id=fid,
                data=data,
                process_id=pid,
                process_entropy=entropy,
            )
            chain_fragments.append(fs)
            key_bindings.append((pid, fid, key))

        transport_key = hashlib.sha256(self.shared_secret + b"SHARED_MEMORY").digest()

        return CrossProcessChain(
            fragments=chain_fragments,
            shared_memory_key=transport_key,
            key_bindings=key_bindings,
        )

    def verify_process_binding(self, chain: CrossProcessChain, pid: int, fragment_id: int) -> bool:
        for ps in chain.fragments:
            if ps.fragment_id == fragment_id:
                expected_pid = ps.process_id
                if expected_pid != pid:
                    return False
                expected_key = self._derive_process_key(pid, ps.process_entropy, fragment_id)
                for bind_pid, bind_fid, bind_key in chain.key_bindings:
                    if bind_pid == pid and bind_fid == fragment_id:
                        return bind_key == expected_key
                return False
        return False

    def _shm_name(self, tag: str) -> str:
        h = hashlib.sha256(self.shared_secret + tag.encode()).hexdigest()[:16]
        return f"nx_cross_{h}"

    def _write_shm(self, name: str, data: bytes) -> SharedMemory:
        size = len(data) + 8
        shm = SharedMemory(name=name, create=True, size=size)
        struct.pack_into(">Q", shm.buf, 0, len(data))
        shm.buf[8:8 + len(data)] = data
        return shm

    def _read_shm(self, name: str) -> Optional[bytes]:
        try:
            shm = SharedMemory(name=name, create=False)
            data_len = struct.unpack(">Q", shm.buf[:8])[0]
            data = bytes(shm.buf[8:8 + data_len])
            shm.close()
            return data
        except FileNotFoundError:
            return None

    def _close_shm(self, name: str, shm: SharedMemory):
        shm.close()
        try:
            shm.unlink()
        except FileNotFoundError:
            pass

    def _worker_process(self, shm_name: str, fragment_id: int, data: bytes,
                        pid_val: int, entropy: int, shared_secret_bytes: bytes,
                        result_shm_name: str):
        key_derived = hashlib.sha256(
            shared_secret_bytes + struct.pack(">IQQ", pid_val, entropy, fragment_id)
        ).digest()
        # LA-391: the digest is 32 bytes, so zip() silently truncated every
        # fragment longer than 32 bytes to a 32-byte output -- the rest of
        # the data was discarded.  Expand the digest into a stream of
        # counter-suffixed blocks covering the full fragment length.
        stream = bytearray()
        counter = 0
        while len(stream) < len(data):
            stream.extend(hashlib.sha256(key_derived + struct.pack(">I", counter)).digest())
            counter += 1
        xored = bytes(a ^ b for a, b in zip(data, stream))
        shm = SharedMemory(name=shm_name, create=False)
        stored_len = struct.unpack(">Q", shm.buf[:8])[0]
        stored_data = bytes(shm.buf[8:8 + stored_len])
        xored_size = len(xored)
        combined_size = 8 + stored_len + xored_size
        result_shm = SharedMemory(name=result_shm_name, create=True, size=combined_size + 8)
        struct.pack_into(">Q", result_shm.buf, 0, combined_size)
        struct.pack_into(">Q", result_shm.buf, 8, stored_len)
        result_shm.buf[16:16 + stored_len] = stored_data
        result_shm.buf[16 + stored_len:16 + stored_len + xored_size] = xored
        result_shm.close()
        shm.close()

    def bind_and_execute(self, fragments: List[Tuple[bytes, int]]) -> List[bytes]:
        chain = self.bind_across_processes(fragments)
        processes = []
        shm_names = []
        result_names = []
        # LA-393: segment names were deterministic per secret/fragment/process
        # tuple and created with create=True, so a crashed or concurrent prior
        # run left the segment allocated and every later execution failed at
        # creation before any binding happened.  A per-execution random
        # generation makes collision between runs cryptographically
        # negligible; the generation is mixed into the derived name, so the
        # secret-keyed nature of the name is unchanged.
        run_generation = os.urandom(8).hex()

        for fs in chain.fragments:
            shm_name = self._shm_name(
                f"{run_generation}_frag_{fs.fragment_id}_{fs.process_id}")
            shm_names.append(shm_name)
            shm = self._write_shm(shm_name, fs.data)
            shm.close()

            result_name = self._shm_name(
                f"{run_generation}_result_{fs.fragment_id}_{fs.process_id}")
            result_names.append(result_name)

            p = process_context().Process(
                target=self._worker_process,
                args=(
                    shm_name, fs.fragment_id, fs.data,
                    fs.process_id, fs.process_entropy,
                    self.shared_secret, result_name,
                ),
            )
            p.start()
            processes.append(p)

        try:
            for p in processes:
                p.join()

            results = []
            for i, fs in enumerate(chain.fragments):
                data = self._read_shm(result_names[i])
                if data is None:
                    raise RuntimeError(f"failed to read result for fragment {fs.fragment_id}")
                stored_len = struct.unpack(">Q", data[:8])[0]
                xored_start = 8 + stored_len
                results.append(data[xored_start:])
        finally:
            # Every segment this execution allocated is unlinked on ALL exit
            # paths -- success, worker failure, or a result-read error.
            # Leaked segments from a killed process no longer matter to
            # later runs (the generation makes names unique), but they still
            # cost kernel memory until reclaimed.
            for name in result_names + shm_names:
                try:
                    stale = SharedMemory(name=name, create=False)
                    stale.close()
                    stale.unlink()
                except FileNotFoundError:
                    pass
                except Exception:
                    pass

        return results

    def transfer_state(self, chain: CrossProcessChain, from_pid: int, to_pid: int, fragment_id: int) -> Optional[bytes]:
        source = None
        for ps in chain.fragments:
            if ps.fragment_id == fragment_id and ps.process_id == from_pid:
                source = ps.data
                break
        if source is None:
            return None

        if not self.verify_process_binding(chain, from_pid, fragment_id):
            return None

        sm_name = self._shared_memory_name(from_pid, to_pid)
        # LA-392: the fragment id must be inside the MAC input -- without
        # it the same MAC validated any fragment, so authenticated state
        # for fragment 0 could be replayed as fragment 1.
        state = struct.pack(">I", fragment_id) + source + sm_name.encode()
        key = hashlib.sha256(self.shared_secret + struct.pack(">II", from_pid, to_pid)).digest()
        h = hmac.new(key, state, hashlib.sha256).digest()
        return source + h

    def receive_state(self, chain: CrossProcessChain, from_pid: int, to_pid: int, fragment_id: int, state: bytes) -> Optional[bytes]:
        if not self.verify_process_binding(chain, from_pid, fragment_id):
            return None
        if len(state) < 32:
            return None
        data = state[:-32]
        received_mac = state[-32:]
        expected_sm_name = self._shared_memory_name(from_pid, to_pid)
        key = hashlib.sha256(self.shared_secret + struct.pack(">II", from_pid, to_pid)).digest()
        expected_mac = hmac.new(
            key, struct.pack(">I", fragment_id) + data + expected_sm_name.encode(),
            hashlib.sha256).digest()
        if not hmac.compare_digest(received_mac, expected_mac):
            return None
        return data
