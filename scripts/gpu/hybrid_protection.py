import ctypes
import errno
import hashlib
import mmap
import multiprocessing
import os
from typing import Any, Dict, List, Tuple

from scripts.gpu.gpu_execution import GPUExecutor, gpu_process_fragment, is_gpu_available

# Audit round 2: the hardcoded key constant was removed. Per-fragment
# keys derive from the run seed (store_gpu_code) instead.

CPU_OPERATIONS = {"control_flow", "branch", "jmp", "cmp", "loop", "data", "memory", "store", "load"}
GPU_OPERATIONS = {"crypto", "encrypt", "decrypt", "key_derive", "hash", "sensitive", "parallel"}

try:
    # CDLL(None) uses the already-loaded C library image.  In particular it
    # avoids ctypes.util.find_library(), which can spawn a toolchain probe.
    _libc = ctypes.CDLL(None, use_errno=True)
except Exception:
    _libc = None

_mprotect_fn = None
if _libc is not None:
    try:
        _mprotect_fn = _libc.mprotect
        _mprotect_fn.restype = ctypes.c_int
        _mprotect_fn.argtypes = (ctypes.c_void_p, ctypes.c_size_t, ctypes.c_int)
    except Exception:
        _mprotect_fn = None


def _mprotect_page_span(addr: int, size: int, page_size: int) -> Tuple[int, int]:
    """Return the exact page-granular span covering ``[addr, addr + size)``.

    ``mprotect`` cannot act on a sub-page byte range.  The correct raw span is
    therefore the smallest whole-page interval containing the request: the
    start rounds down *and* the end rounds up, so the leading offset is included
    in the length instead of silently displacing coverage backwards.  Inputs
    that cannot be represented exactly by the ctypes ABI are programmer errors
    and are rejected rather than truncated into a different memory range.
    """
    for name, value in (("addr", addr), ("size", size), ("page_size", page_size)):
        if isinstance(value, bool) or not isinstance(value, int):
            raise TypeError("%s must be an integer, got %r" % (name, value))
    if addr < 0:
        raise ValueError("addr must be non-negative")
    if size <= 0:
        raise ValueError("size must be positive")
    if page_size <= 0:
        raise ValueError("page_size must be positive")

    end = addr + size
    aligned_addr = (addr // page_size) * page_size
    aligned_end = ((end + page_size - 1) // page_size) * page_size
    aligned_size = aligned_end - aligned_addr

    ptr_max = (1 << (ctypes.sizeof(ctypes.c_void_p) * 8)) - 1
    size_max = (1 << (ctypes.sizeof(ctypes.c_size_t) * 8)) - 1
    if aligned_addr > ptr_max:
        raise ValueError("aligned address does not fit in void*: %#x" % aligned_addr)
    if aligned_size > size_max:
        raise ValueError("aligned size does not fit in size_t: %#x" % aligned_size)
    return aligned_addr, aligned_size


def cpu_obfuscation_pass(data: bytes, seed: int) -> bytes:
    MASK = 0xFFFFFFFFFFFFFFFF
    state = seed
    result = bytearray(len(data))
    for i in range(len(data)):
        state = (state * 0x9E3779B97F4A7C15 + 1) & MASK
        result[i] = data[i] ^ (state & 0xFF)
    return bytes(result)


def gpu_parallel_transform(data: List[int], seed: int) -> List[int]:
    MASK = 0xFFFFFFFFFFFFFFFF
    return [
        ((v * 0xC6A4A7935BD1E995 + seed + tid) ^ (tid * 0x9E3779B97F4A7C15)) & MASK
        for tid, v in enumerate(data)
    ]


def _process_memory_probe_worker(canary: bytes, shared_name: str,
                                 result_queue) -> None:
    """Probe memory visibility from a separate process.

    The positive control reads a shared-memory segment that was explicitly
    exported to the child.  The measurement then checks whether an executor
    created in that child can observe the parent executor's canary without
    such an export.  This is evidence only about process-local software
    memory — never about GPU device memory.
    """
    try:
        from multiprocessing import shared_memory

        executor = GPUExecutor(use_gpu=False)
        object_visible = (bytes(executor.global_mem[:len(canary)]) == canary)
        shm = shared_memory.SharedMemory(name=shared_name)
        try:
            control_visible = bytes(shm.buf[:len(canary)]) == canary
        finally:
            shm.close()
        result_queue.put({
            "object_visible": object_visible,
            "shared_control_visible": control_visible,
        })
    except BaseException as exc:  # child must report, never die silently
        try:
            result_queue.put({"error": "%s: %s" % (type(exc).__name__, exc)})
        except BaseException:
            pass


class HybridProtector:
    def __init__(self, seed: int = 0xDEADBEEF, secret: bytes = b""):
        self.seed = seed
        # LA-609: caller-supplied secret key material is the ONLY source
        # of actual secrecy.  Without it the transformation is keyed
        # obfuscation (public-seed derivation) -- honestly labeled via
        # secrecy_level, never represented as encryption-grade secrecy.
        self._key_material = secret if secret else b"public-seed:" + seed.to_bytes(8, "little")
        self.secrecy_level = "keyed" if secret else "obfuscation_only"
        self.gpu_executor = GPUExecutor(use_gpu=None)
        self.cpu_control_flow: List[str] = []
        self.gpu_crypto_ops: List[Dict[str, Any]] = []
        self.gpu_code_store: Dict[int, bytes] = {}
        self.gpu_key_store: Dict[str, bytes] = {}
        # Legacy summary key, fail-closed by construction: no device-memory
        # adversarial probe exists in this harness, so GPU memory isolation
        # is never claimed merely because two Python bytearrays differ.
        self.gpu_memory_isolation = False
        self.memory_isolation_evidence: Dict[str, Any] = {
            "measured": False,
            "isolated": False,
            "scope": "unmeasured",
            "detail": "call verify_memory_isolation() to run the explicit probe",
        }
        self._cpu_trace: List[str] = []
        self._gpu_trace: List[str] = []

    def partition(self, operations: List[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
        cpu_ops: List[Dict[str, Any]] = []
        gpu_ops: List[Dict[str, Any]] = []

        for op in operations:
            op_type = op.get("type", "")
            if op_type in GPU_OPERATIONS:
                gpu_ops.append(op)
            else:
                cpu_ops.append(op)

        self.cpu_control_flow = [o.get("name", str(o)) for o in cpu_ops]
        self.gpu_crypto_ops = gpu_ops
        return cpu_ops, gpu_ops

    @staticmethod
    def _keystream(key: bytes, length: int) -> bytes:
        """sha256-counter keystream expansion.

        LA-609: the pre-fix cipher was repeating-key XOR with a fixed
        0xA5 mask -- a 16-byte repeating key over structured code is
        trivially broken even WITHOUT key access.  The keystream now
        expands the key material with a counter-chained hash, so the
        effective key length spans the whole input.
        """
        out = bytearray()
        counter = 0
        while len(out) < length:
            out.extend(hashlib.sha256(key + counter.to_bytes(4, "little")).digest())
            counter += 1
        return bytes(out[:length])

    def encrypt_gpu_code(self, code: bytes, key: bytes) -> bytes:
        ks = self._keystream(key, len(code))
        return bytes(c ^ k for c, k in zip(code, ks))

    def decrypt_gpu_code(self, encrypted: bytes, key: bytes) -> bytes:
        ks = self._keystream(key, len(encrypted))
        return bytes(c ^ k for c, k in zip(encrypted, ks))

    def _fragment_key(self, fragment_id: int) -> bytes:
        """Derive the fragment key at use-time -- never persisted.

        LA-609: the pre-fix stored keys in gpu_key_store IN THE SAME
        OBJECT as the ciphertext, so anyone with the artifact held both
        -- zero secrecy regardless of cipher strength.  Keys are now
        re-derived from the protector's key material on each use.
        """
        return hashlib.sha256(
            b"gpu-frag-key:" + self._key_material + fragment_id.to_bytes(8, "little")
        ).digest()

    def store_gpu_code(self, fragment_id: int, code: bytes) -> Tuple[int, bytes]:
        # LA-609: the key is derived at use-time and NEVER written into
        # gpu_key_store beside the ciphertext.  gpu_key_store is retained
        # as a (now permanently empty) attribute for API compatibility.
        key = self._fragment_key(fragment_id)
        encrypted = self.encrypt_gpu_code(code, key)
        self.gpu_code_store[fragment_id] = encrypted
        return fragment_id, encrypted

    def load_gpu_code(self, fragment_id: int) -> bytes:
        # Fail-closed: a missing fragment used to return b"" silently,
        # which callers could mistake for empty (but valid) GPU code.
        # Raise so a bad fragment id surfaces immediately; the
        # store→load round-trip path is unaffected.
        if fragment_id not in self.gpu_code_store:
            raise KeyError("unknown gpu fragment id: %r" % (fragment_id,))
        encrypted = self.gpu_code_store[fragment_id]
        key = self._fragment_key(fragment_id)
        return self.decrypt_gpu_code(encrypted, key)

    def execute_gpu_crypto(self, data: bytes, kernel_type: str = "encrypt") -> bytes:
        self._gpu_trace.append(f"gpu_exec::{kernel_type}(len={len(data)})")
        kernel = self.gpu_executor.generate_kernel(kernel_type)
        kernel["args"] = [len(data)]
        self.gpu_executor.transfer_to_gpu(data)
        self.gpu_executor.execute_kernel(kernel)
        return self.gpu_executor.transfer_to_cpu(len(data))

    def execute_cpu_control(self, control_data: Dict[str, Any]) -> int:
        MASK = 0xFFFFFFFFFFFFFFFF
        # LA-611: the pre-fix never read control_data at all -- the
        # advertised CPU/GPU control binding did not exist, and identical
        # seeds produced identical state regardless of input.  The input
        # is now folded into the initial state so distinct control inputs
        # yield distinct execution state.
        state = self.seed
        if control_data:
            folded = hashlib.sha256(
                repr(sorted(control_data.items())).encode()).digest()
            state ^= int.from_bytes(folded[:8], "little") & MASK
        for op_name in self.cpu_control_flow:
            self._cpu_trace.append(f"cpu_exec::{op_name}")
            if "branch" in op_name or "jmp" in op_name:
                state = (state * 0x9E3779B97F4A7C15 + 1) & MASK
            elif "loop" in op_name:
                for _ in range(4):
                    state ^= state >> 17
                    state = (state * 0xC6A4A7935BD1E995) & MASK
            elif "cmp" in op_name:
                state ^= 0xDEADBEEF
        return state

    def hybrid_execute(self, control_input: Dict[str, Any], crypto_data: bytes) -> bytes:
        cpu_result = self.execute_cpu_control(control_input)
        crypto_key = hashlib.sha256(f"{cpu_result}:{self.seed}".encode()).digest()
        # LA-611: the pre-fix derived this key, encrypted key material into
        # a discarded `_`, and ran GPU kernels under their hard-coded keys
        # -- the advertised CPU/GPU binding never reached cryptographic
        # execution.  The derived key now threads into the GPU execution
        # path itself: control-flow state genuinely determines how the
        # payload bytes transform, so tampering with control input or seed
        # changes the crypto output.
        for op in self.gpu_crypto_ops:
            op_type = op.get("type", "")
            if op_type in ("encrypt", "crypto"):
                crypto_data = gpu_process_fragment(crypto_data, "encrypt", key_material=crypto_key)
            elif op_type == "decrypt":
                crypto_data = gpu_process_fragment(crypto_data, "decrypt", key_material=crypto_key)
            elif op_type == "key_derive":
                crypto_data = gpu_process_fragment(crypto_data, "mix", key_material=crypto_key)
        return crypto_data

    def execute_cpu_path(self, data: bytes) -> bytes:
        return cpu_obfuscation_pass(data, self.seed)

    def execute_gpu_path(self, data: bytes) -> bytes:
        """GPU-path byte transformation.

        LA-612: the pre-fix widened bytes to 64-bit ints, mixed them, then
        reduced with `b & 0xFF` -- discarding 56 of every 64 transformed
        bits, a nonlinearly mutilating one-way corruption rather than a
        reversible protected representation.  The path now uses the same
        keyed invertible transform as gpu_process_fragment (key derived
        from the instance seed), so every output byte is accounted for and
        the transformation is invertible under the key.  HONEST BOUNDARY:
        this remains a software-modeled GPU lane on this host regardless
        of use_gpu -- backend provenance is recorded per LA-606.
        """
        key_material = hashlib.sha256(
            b"hybrid-gpu-path:" + self.seed.to_bytes(8, "little")).digest()
        return gpu_process_fragment(data, "encrypt", key_material=key_material)

    def verify_memory_isolation(self) -> Dict[str, Any]:
        """Measure the memory-isolation boundary this harness can honestly
        measure, and label that boundary precisely.

        In software-fallback mode the executor memory is ordinary process
        memory.  The probe therefore uses a separate process plus an
        explicitly exported shared-memory positive control: the control must
        be visible across the process boundary, while the unexported
        executor canary must not be.  That is evidence about process-local
        software memory only.  It is not, and is never reported as, GPU
        device-memory isolation.  Real device isolation depends on the GPU
        driver, context, virtual memory mapping, and hardware; comparing
        Python bytearrays cannot measure it, so device mode fails closed as
        unmeasured instead of inheriting software evidence.
        """
        if self.gpu_executor.use_gpu:
            evidence = {
                "measured": False,
                "isolated": False,
                "scope": "gpu_device_memory",
                "gpu_device_tested": False,
                "detail": ("device-memory isolation is unmeasured: this "
                           "harness has no cross-context GPU adversarial probe"),
            }
            self.memory_isolation_evidence = dict(evidence)
            return dict(evidence)

        import os
        import queue
        from multiprocessing import shared_memory

        canary = os.urandom(64)
        if canary == b"\x00" * len(canary):
            # Astronomically unlikely, but an all-zero canary would be
            # indistinguishable from a freshly zeroed executor buffer.
            canary = bytes([1]) + canary[1:]

        original = bytes(self.gpu_executor.global_mem[:64])
        result: Dict[str, Any] = {}
        probe_error = None
        local_readback = False
        restored = False
        shm = None
        proc = None
        try:
            self.gpu_executor.global_mem[:64] = canary
            local_readback = bytes(self.gpu_executor.global_mem[:64]) == canary

            shm = shared_memory.SharedMemory(create=True, size=len(canary))
            shm.buf[:len(canary)] = canary
            ctx = multiprocessing.get_context("spawn")
            result_queue = ctx.Queue()
            proc = ctx.Process(
                target=_process_memory_probe_worker,
                args=(canary, shm.name, result_queue),
            )
            proc.start()
            try:
                result = result_queue.get(timeout=10)
            except queue.Empty:
                probe_error = "probe process produced no result within 10s"
            proc.join(timeout=2)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2)
                probe_error = probe_error or "probe process hung and was terminated"
        except Exception as exc:
            probe_error = "%s: %s" % (type(exc).__name__, exc)
        finally:
            self.gpu_executor.global_mem[:64] = original
            restored = bytes(self.gpu_executor.global_mem[:64]) == original
            if shm is not None:
                try:
                    shm.close()
                    shm.unlink()
                except Exception:
                    pass

        if probe_error is None:
            probe_error = result.get("error")
        control_visible = bool(result.get("shared_control_visible"))
        object_visible = bool(result.get("object_visible"))
        measured = bool(local_readback and control_visible and restored
                        and probe_error is None)
        evidence = {
            "measured": measured,
            "isolated": bool(measured and not object_visible),
            "scope": "software_fallback_process_memory",
            "gpu_device_tested": False,
            "process_boundary_tested": True,
            "positive_control_shared_memory_visible": control_visible,
            "cross_process_executor_canary_visible": object_visible,
            "local_readback": local_readback,
            "restored": restored,
            "security_boundary": ("process-local software fallback memory "
                                  "only; no GPU device-memory claim"),
        }
        if probe_error is not None:
            evidence["error"] = probe_error
        self.memory_isolation_evidence = dict(evidence)
        return dict(evidence)

    def verify_gpu_memory_isolation(self) -> bool:
        """Legacy boolean summary, fail-closed.

        Returns True only for measured GPU-device isolation.  Software
        fallback process isolation is useful evidence about that narrower
        boundary, but it is not GPU evidence and therefore cannot satisfy
        this legacy GPU claim.
        """
        evidence = self.verify_memory_isolation()
        return bool(evidence.get("scope") == "gpu_device_memory"
                    and evidence.get("measured")
                    and evidence.get("isolated"))

    def _mprotect_segment(self, addr: int, size: int, prot: int) -> bool:
        """Apply ``mprotect`` to the smallest page span covering the request.

        Returns ``True`` only when the kernel accepts the exact enclosing page
        range.  All failure classes are loud: malformed ranges raise
        ``TypeError``/``ValueError``, a missing platform entry point raises
        ``RuntimeError``, and a kernel rejection raises ``OSError`` carrying
        the captured errno.  There is no diagnostic-free ``False`` result for
        a caller to mistake for a controlled fallback.

        The syscall is intrinsically page-granular, so bytes in boundary pages
        outside ``[addr, addr + size)`` are necessarily included.  Callers must
        therefore pass memory that owns those pages (for example a dedicated
        anonymous mapping), never a suballocation inside a shared heap page.
        """
        if isinstance(prot, bool) or not isinstance(prot, int):
            raise TypeError("prot must be an integer, got %r" % (prot,))
        if prot < 0 or prot > 0x7FFFFFFF:
            raise ValueError("prot does not fit in a non-negative c_int: %r" % (prot,))
        if _mprotect_fn is None:
            raise RuntimeError("mprotect is unavailable on this platform")

        aligned_addr, aligned_size = _mprotect_page_span(addr, size, mmap.PAGESIZE)
        ctypes.set_errno(0)
        result = _mprotect_fn(
            ctypes.c_void_p(aligned_addr),
            ctypes.c_size_t(aligned_size),
            ctypes.c_int(prot),
        )
        if result == 0:
            return True

        err = ctypes.get_errno() or errno.EIO
        raise OSError(
            err,
            "mprotect failed for page range [%#x, %#x): %s"
            % (aligned_addr, aligned_addr + aligned_size, os.strerror(err)),
        )

    def _cpu_worker(self, control_input: Dict[str, Any], seed: int, result_queue: multiprocessing.Queue) -> None:
        MASK = 0xFFFFFFFFFFFFFFFF
        # LA-611: control_input must affect the worker state exactly as in
        # the in-process path
        state = seed
        if control_input:
            folded = hashlib.sha256(
                repr(sorted(control_input.items())).encode()).digest()
            state ^= int.from_bytes(folded[:8], "little") & MASK
        for op_name in self.cpu_control_flow:
            if "branch" in op_name or "jmp" in op_name:
                state = (state * 0x9E3779B97F4A7C15 + 1) & MASK
            elif "loop" in op_name:
                for _ in range(4):
                    state ^= state >> 17
                    state = (state * 0xC6A4A7935BD1E995) & MASK
            elif "cmp" in op_name:
                state ^= 0xDEADBEEF
        result_queue.put(("cpu", state))

    def _gpu_worker(self, crypto_data: bytes, kernel_type: str, seed: int, result_queue: multiprocessing.Queue) -> None:
        try:
            executor = GPUExecutor(use_gpu=self.gpu_executor.use_gpu)
            kernel = executor.generate_kernel(kernel_type)
            kernel["args"] = [len(crypto_data)]
            executor.transfer_to_gpu(crypto_data)
            executor.execute_kernel(kernel)
            result = executor.transfer_to_cpu(len(crypto_data))
            result_queue.put(("gpu", result))
        except Exception as e:
            result_queue.put(("gpu_error", str(e)))

    def hybrid_execute_multiprocess(self, control_input: Dict[str, Any], crypto_data: bytes) -> Tuple[int, bytes]:
        # "spawn", not the platform default: forking a multi-threaded
        # process is deprecated (Python 3.12+ warns) and may deadlock
        # in the child, and Python 3.14 changes the default on Linux.
        ctx = multiprocessing.get_context("spawn")
        result_queue = ctx.Queue()
        cpu_proc = ctx.Process(
            target=self._cpu_worker, args=(control_input, self.seed, result_queue)
        )
        gpu_proc = ctx.Process(
            target=self._gpu_worker, args=(crypto_data, "encrypt", self.seed, result_queue)
        )
        cpu_proc.start()
        gpu_proc.start()

        # Drain BEFORE joining: a worker whose result exceeds the pipe
        # buffer blocks inside result_queue.put and never exits, so the
        # previous join-then-drain order deadlocked the parent whenever
        # the GPU output was large. Each worker produces exactly one
        # tagged message; collect both, then reap.
        results = {}
        for _ in range(2):
            try:
                tag, val = result_queue.get(timeout=30)
                results[tag] = val
            except Exception:
                # A worker died without reporting (or exceeded the
                # timeout): stop waiting and clean up below.
                break

        for proc in (cpu_proc, gpu_proc):
            proc.join(timeout=5)
            if proc.is_alive():
                proc.terminate()
                proc.join(timeout=2)

        # FAIL CLOSED (audit 2026-12-04): the previous defaults returned the
        # ORIGINAL UNENCRYPTED crypto_data as the gpu result and a bare seed as
        # the cpu result whenever a worker errored, died, or timed out — silent
        # plaintext passthrough indistinguishable from successful encryption.
        # The gpu_error tag the worker reports was never even checked.
        if "gpu_error" in results:
            raise RuntimeError(
                "gpu crypto worker failed; refusing plaintext passthrough: %s"
                % results["gpu_error"])
        if "cpu" not in results or "gpu" not in results:
            missing = [t for t in ("cpu", "gpu") if t not in results]
            raise RuntimeError(
                "crypto worker(s) %s died or timed out without reporting; "
                "refusing plaintext passthrough" % ",".join(missing))
        cpu_result = results["cpu"]
        gpu_result = results["gpu"]
        return cpu_result, gpu_result

    def get_cpu_trace(self) -> List[str]:
        return list(self._cpu_trace)

    def get_gpu_trace(self) -> List[str]:
        return list(self._gpu_trace)

    def generate_protection_plan(self) -> Dict[str, Any]:
        return {
            "seed": self.seed,
            "gpu_crypto_ops": len(self.gpu_crypto_ops),
            "cpu_control_ops": len(self.cpu_control_flow),
            "gpu_code_fragments": len(self.gpu_code_store),
            "gpu_memory_isolation": self.gpu_memory_isolation,
            "memory_isolation": dict(self.memory_isolation_evidence),
            "gpu_available": is_gpu_available(),
            "encrypted_gpu_code": all(
                k in self.gpu_key_store for k in [f"frag_{f}" for f in self.gpu_code_store]
            ),
            "cpu_path_trace": self._cpu_trace,
            "gpu_path_trace": self._gpu_trace,
        }
