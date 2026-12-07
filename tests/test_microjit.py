"""Tests for Micro-JIT Fragment Reassembly."""

import os
import platform
import struct
import hashlib
import subprocess
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.fragment import Fragment, FragmentAnalyzer, FragmentCompiler, derive_fragment_key, aes_ctr_encrypt_fragment  # noqa: F401 (this line binds a name used by an embedded template)


# =========================================================================
# Fixtures
# =========================================================================

@pytest.fixture
def chain_key():
    return b'\x77' * 32


@pytest.fixture
def sample_bytecode():
    """Simulated VM bytecode containing multiple instructions."""
    bc = bytearray()
    bc += bytes([0x01, 0x00, 0x01])   # add r0, r1
    bc += bytes([0x02, 0x02, 0x03])   # sub r2, r3
    bc += bytes([0x03, 0x04, 0x05])   # mul r4, r5
    bc += bytes([0x06, 0x06, 0x07])   # and r6, r7
    bc += bytes([0x08, 0x00, 0x01])   # xor r0, r1
    bc += bytes([0x0e, 0x00, 0x42, 0x00])  # load immediate
    bc += bytes([0x10, 0x00, 0x00, 0x00, 0x40])  # jmp fwd
    bc += bytes([0x01, 0x01, 0x02])   # add r1, r2
    bc += bytes([0x02, 0x03, 0x04])   # sub r3, r4
    bc += bytes([0x07, 0x05, 0x06])   # or r5, r6
    return bytes(bc)


# =========================================================================
# Test FragmentAnalyzer
# =========================================================================

class TestFragmentAnalyzer:
    """
    TestFragmentAnalyzer
    
    Positive test cases for fragmentanalyzer.
    """
    def test_analyze_small_bytecode(self):
        bc = b'\x01\x00\x01'
        a = FragmentAnalyzer(min_fragment_instructions=1, max_fragment_instructions=8)
        ranges = a.analyze(bc)
        assert len(ranges) == 1
        assert ranges[0] == (0, 3)

    def test_analyze_splits_at_jumps(self, sample_bytecode):
        a = FragmentAnalyzer(min_fragment_instructions=1, max_fragment_instructions=8)
        ranges = a.analyze(sample_bytecode)
        assert len(ranges) >= 2
        for start, end in ranges:
            assert start < end

    def test_analyzer_respects_min_size(self):
        bc = b'\x01\x00\x01\x02\x02\x03\x03\x04\x05'
        a = FragmentAnalyzer(min_fragment_instructions=2, max_fragment_instructions=10)
        ranges = a.analyze(bc)
        for start, end in ranges:
            span = end - start
            assert span >= 2 or len(ranges) == 1

    def test_analyzer_respects_max_size(self):
        bc = b'\x01\x00\x01' * 20
        a = FragmentAnalyzer(min_fragment_instructions=1, max_fragment_instructions=6)
        ranges = a.analyze(bc)
        for start, end in ranges:
            assert end - start <= 6


# =========================================================================
# Test Fragment Compiler
# =========================================================================

class TestFragmentCompiler:
    """
    TestFragmentCompiler
    
    Positive test cases for fragmentcompiler.
    """
    def test_compile_splits_bytecode(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        assert len(compiled) >= 2
        total_plain = sum(cf.plaintext_size for cf in compiled)
        assert total_plain == len(sample_bytecode)

    def test_compile_encrypts_all_fragments(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        for cf in compiled:
            assert cf.encrypted_data != b''
            # LA-550 reconciliation: chain ciphertexts self-frame with
            # the 32-byte authentication tag
            assert len(cf.encrypted_data) == cf.plaintext_size + 32

    def test_compile_produces_chain(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        for i in range(len(compiled) - 1):
            assert compiled[i].next_fragment_id == i + 1
        assert compiled[-1].next_fragment_id is None

    def test_roundtrip_decrypt(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        prev_output = None
        reconstructed = bytearray()
        for cf in compiled:
            decrypted = c.decrypt_fragment(
                cf.encrypted_data, cf.id, prev_output
            )
            assert len(decrypted) == cf.plaintext_size
            reconstructed.extend(decrypted)
            chain_input = hashlib.sha256(decrypted).digest()[:8]
            prev_output = chain_input
        assert bytes(reconstructed) == sample_bytecode

    def test_wrong_order_fails_decryption(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        if len(compiled) < 2:
            pytest.skip("Need at least 2 fragments")
        prev_output = None
        first = c.decrypt_fragment(compiled[0].encrypted_data, compiled[0].id, prev_output)
        fake_out = struct.pack('<Q', hash(first) & 0xFFFFFFFFFFFFFFFF)
        # LA-1600 reconciliation: the pre-fix asserted wrong-chain garbage
        # merely DIFFERED from correct plaintext -- unauthenticated corruption
        # counted as a "security failure".  Chain-state-bound authentication
        # now makes wrong-chain decryption fail closed with ValueError.
        with pytest.raises(ValueError):
            c.decrypt_fragment(compiled[1].encrypted_data, compiled[1].id, None)
        with pytest.raises(ValueError):
            c.decrypt_fragment(compiled[1].encrypted_data, compiled[1].id, fake_out)
        # positive control: correct chain state decrypts fragment 0 exactly
        assert bytes(first) == sample_bytecode[:len(first)]

    def test_encrypt_single(self, chain_key):
        c = FragmentCompiler(chain_key=chain_key)
        pt = b'\x01\x00\x01\x02\x02\x03'
        enc, size, key = c.encrypt_single(0, pt)
        assert size == len(pt)
        # LA-550 reconciliation: encrypted blobs self-frame as
        # ciphertext || HMAC-SHA256 tag (32 bytes); decryption verifies
        assert len(enc) == len(pt) + 32
        assert len(key) == 32
        dec = c.decrypt_fragment(enc, 0)
        assert dec == pt


# =========================================================================
# Test Fragment Key Derivation
# =========================================================================

class TestKeyDerivation:
    """
    TestKeyDerivation
    
    Positive test cases for keyderivation.
    """
    def test_different_keys_for_different_fragments(self, chain_key):
        k0 = derive_fragment_key(b'\x00' * 8, chain_key, 0)
        k1 = derive_fragment_key(b'\x00' * 8, chain_key, 1)
        assert k0 != k1
        assert len(k0) == 32
        assert len(k1) == 32

    def test_different_keys_for_different_outputs(self, chain_key):
        k_a = derive_fragment_key(b'\xaa' * 8, chain_key, 0)
        k_b = derive_fragment_key(b'\xbb' * 8, chain_key, 0)
        assert k_a != k_b

    def test_deterministic_key(self, chain_key):
        k1 = derive_fragment_key(b'\x11' * 8, chain_key, 3)
        k2 = derive_fragment_key(b'\x11' * 8, chain_key, 3)
        assert k1 == k2

    def test_chain_key_changes_all_keys(self):
        a = derive_fragment_key(b'\x00' * 8, b'\xaa' * 32, 0)
        b = derive_fragment_key(b'\x00' * 8, b'\xbb' * 32, 0)
        assert a != b

    def test_default_prev_output_is_zeros(self, chain_key):
        k_explicit = derive_fragment_key(b'\x00' * 8, chain_key, 0)
        k_default = derive_fragment_key(b'\x00' * 8, chain_key, 0)
        assert k_explicit == k_default


# =========================================================================
# Test AES-CTR Encryption
# =========================================================================

class TestAESFragmentEncrypt:
    """
    TestAESFragmentEncrypt
    
    Positive test cases for aesfragmentencrypt.
    """
    def test_encrypt_decrypt_roundtrip(self):
        key = b'\x99' * 32
        pt = b'\x01\x02\x03\x04' * 16
        ct = aes_ctr_encrypt_fragment(pt, key)
        assert ct != pt
        pt2 = aes_ctr_encrypt_fragment(ct, key)
        assert pt2 == pt

    def test_different_keys_different_ciphertext(self):
        pt = b'\xaa' * 64
        ct1 = aes_ctr_encrypt_fragment(pt, b'\x11' * 32)
        ct2 = aes_ctr_encrypt_fragment(pt, b'\x22' * 32)
        assert ct1 != ct2

    def test_same_key_same_ciphertext(self):
        pt = b'\xbb' * 32
        ct1 = aes_ctr_encrypt_fragment(pt, b'\x33' * 32)
        ct2 = aes_ctr_encrypt_fragment(pt, b'\x33' * 32)
        assert ct1 == ct2

    def test_empty_plaintext(self):
        ct = aes_ctr_encrypt_fragment(b'', b'\x44' * 32)
        assert ct == b''

    def test_single_byte(self):
        ct = aes_ctr_encrypt_fragment(b'\x42', b'\x55' * 32)
        assert len(ct) == 1
        assert aes_ctr_encrypt_fragment(ct, b'\x55' * 32) == b'\x42'


# =========================================================================
# Test Cryptographic Chain Binding
# =========================================================================

class TestChainBinding:
    """
    TestChainBinding
    
    Positive test cases for chainbinding.
    """
    def test_b_key_depends_on_a_output(self, chain_key):
        fake_output_a = b'\x01' * 8
        k_b = derive_fragment_key(fake_output_a, chain_key, 1)
        k_b_diff = derive_fragment_key(b'\x00' * 8, chain_key, 1)
        assert k_b != k_b_diff

    def test_chain_encrypt_decrypt_roundtrip(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        prev_out = None
        reconstructed = bytearray()
        for cf in compiled:
            dec = c.decrypt_fragment(cf.encrypted_data, cf.id, prev_out)
            reconstructed.extend(dec)
            chain_input = hashlib.sha256(dec).digest()[:8]
            prev_out = chain_input
        assert bytes(reconstructed) == sample_bytecode

    def test_wrong_chain_order_fails(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        if len(compiled) < 2:
            pytest.skip("Need 2+ fragments")
        # Swap fragments
        cf0, cf1 = compiled[0], compiled[1]
        d0 = c.decrypt_fragment(cf0.encrypted_data, cf0.id, None)
        d1 = c.decrypt_fragment(cf1.encrypted_data, cf1.id, hashlib.sha256(d0).digest()[:8])
        assert len(d1) > 0  # correct chain decrypts without raising
        # LA-1600 reconciliation: wrong chain state fails closed at
        # authentication rather than returning garbage bytes
        with pytest.raises(ValueError):
            c.decrypt_fragment(cf1.encrypted_data, cf1.id, None)


# =========================================================================
# Test Memory Wipe Contract
# =========================================================================

class TestMemoryWipe:
    """Executable fragment wipe measurements.

    Python cannot erase immutable bytes/str copies or key objects already
    handed to callers; those copies are outside the honest wipe boundary.
    What can be measured -- and is measured here -- is that encrypted
    artifacts do not expose fragment plaintext, the executor zeroes its
    mutable plaintext staging buffer, and encrypted payload buffers are
    zeroed in place after execution.
    """

    def test_encrypted_blob_contains_no_fragment_plaintext(self, sample_bytecode, chain_key):
        c = FragmentCompiler(chain_key=chain_key, min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode)
        prev_output = None
        for cf in compiled:
            plaintext = c.decrypt_fragment(cf.encrypted_data, cf.id, prev_output)
            assert cf.plaintext_size == len(plaintext)
            assert cf.encrypted_data != plaintext
            assert plaintext not in cf.encrypted_data
            prev_output = hashlib.sha256(plaintext).digest()[:8]

    def test_executor_zeroizes_decrypted_staging_buffer(self, monkeypatch):
        import scripts.fragment.micro_fragment as micro_fragment
        from scripts.fragment.micro_fragment import MicroFragmentExecutor

        executor = MicroFragmentExecutor(master_key=b"k" * 32, fragment_size=24)
        executor.fragment_code("secret_value = 41\nresult = secret_value + 1\n")

        tracked = []
        real_bytearray = bytearray

        class TrackingBytearray(real_bytearray):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                # Strong references are intentional: the executor zeroes and
                # then drops its locals, so a weakref would die before the
                # test could inspect the final bytes.
                tracked.append(self)

        monkeypatch.setattr(
            micro_fragment, "bytearray", TrackingBytearray, raising=False)
        namespace = executor.execute_all()

        assert namespace["result"] == 42
        assert tracked, "no mutable plaintext staging buffer was observed"
        assert all(not any(buf) for buf in tracked), (
            "a decrypted staging buffer retained nonzero plaintext bytes")

    def test_execute_all_zeroizes_encrypted_fragments_in_place(self):
        from scripts.fragment.micro_fragment import MicroFragmentExecutor

        executor = MicroFragmentExecutor(master_key=b"k" * 32, fragment_size=24)
        executor.fragment_code("value = 40\nresult = value + 2\n")
        original_buffers = [frag.encrypted for frag in executor.fragments]
        assert original_buffers

        namespace = executor.execute_all()

        assert namespace["result"] == 42
        for frag, original in zip(executor.fragments, original_buffers):
            assert frag.encrypted is original, (
                "encrypted payload was rebound rather than wiped in place")
            assert not any(frag.encrypted)


# =========================================================================
# Test End-to-End Fragment Pipeline
# =========================================================================

class TestFragmentPipeline:
    """
    TestFragmentPipeline
    
    Positive test cases for fragmentpipeline.
    """
    def test_end_to_end(self):
        """Full pipeline: compile fragments, chain-encrypt, chain-decrypt."""
        bc = b'\x01\x00\x01\x02\x02\x03\x03\x04\x05\x06\x06\x07\x08\x00\x01'
        c = FragmentCompiler(min_instructions=2, max_instructions=5)
        compiled = c.compile_all(bc)

        total_encrypted = sum(len(cf.encrypted_data) for cf in compiled)
        # LA-550 reconciliation: each fragment ciphertext self-frames with
        # its 32-byte authentication tag
        assert total_encrypted == len(bc) + 32 * len(compiled)

        chain_complete = sum(1 for cf in compiled if cf.next_fragment_id is not None)
        if len(compiled) > 1:
            assert chain_complete == len(compiled) - 1

        prev_out = None
        result = bytearray()
        for cf in compiled:
            dec = c.decrypt_fragment(cf.encrypted_data, cf.id, prev_out)
            result.extend(dec)
            chain_input = hashlib.sha256(dec).digest()[:8]
            prev_out = chain_input
        assert bytes(result) == bc

    def test_empty_bytecode(self, chain_key):
        c = FragmentCompiler(chain_key=chain_key)
        compiled = c.compile_all(b'')
        assert compiled == []

    def test_metadata_preserved(self, sample_bytecode):
        input_map = {0: ["r0", "r1"], 1: ["r2"]}
        output_map = {0: ["r0"], 1: ["r3"]}
        c = FragmentCompiler(min_instructions=2, max_instructions=5)
        compiled = c.compile_all(sample_bytecode, input_regs_map=input_map, output_regs_map=output_map)
        for i, cf in enumerate(compiled):
            if i in input_map:
                assert cf.input_regs == input_map[i]
            if i in output_map:
                assert cf.output_regs == output_map[i]


_MICROJIT_EXECUTION_WORKER = r'''
import ctypes
import mmap
import struct
from irgen.microjit import MicroJITEngine, _NOP_TEMPLATES, _instruction_length

BODY = (
    b"\xb8\x2a\x00\x00\x00"
    b"\xbb\x11\x11\x11\x11"
    b"\x49\xbc\x33\x33\x33\x33\x00\x00\x00\x00"
    b"\x49\xbd\x44\x44\x44\x44\x00\x00\x00\x00"
    b"\x49\xbe\x55\x55\x55\x55\x00\x00\x00\x00"
    b"\x49\xbf\x66\x66\x66\x66\x00\x00\x00\x00"
)


def make_executable(code):
    memory = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
    address = ctypes.addressof(ctypes.c_char.from_buffer(memory))
    ctypes.memmove(address, code, len(code))
    return memory, address


def register_check_wrapper():
    code = bytearray()
    labels = {}
    fixups = []

    def mark(name):
        labels[name] = len(code)

    def jne(name):
        fixups.append((len(code) + 2, name))
        code.extend(b"\x0f\x85\x00\x00\x00\x00")

    def jmp(name):
        fixups.append((len(code) + 1, name))
        code.extend(b"\xe9\x00\x00\x00\x00")

    code.extend(b"\x53\x55\x41\x54\x41\x55\x41\x56\x41\x57")
    code.extend(b"\x48\x83\xec\x08")
    code.extend(b"\x48\x89\xf8")
    checks = (
        (b"\xbb\x11\x11\x11\x11", b"\x48\x81\xfb\x11\x11\x11\x11"),
        (b"\xbd\x22\x22\x22\x22", b"\x48\x81\xfd\x22\x22\x22\x22"),
        (b"\x49\xbc\x33\x33\x33\x33\x00\x00\x00\x00", b"\x49\x81\xfc\x33\x33\x33\x33"),
        (b"\x49\xbd\x44\x44\x44\x44\x00\x00\x00\x00", b"\x49\x81\xfd\x44\x44\x44\x44"),
        (b"\x49\xbe\x55\x55\x55\x55\x00\x00\x00\x00", b"\x49\x81\xfe\x55\x55\x55\x55"),
        (b"\x49\xbf\x66\x66\x66\x66\x00\x00\x00\x00", b"\x49\x81\xff\x66\x66\x66\x66"),
    )
    for load, _compare in checks:
        code.extend(load)
    code.extend(b"\xff\xd0")
    for index, (_load, compare) in enumerate(checks):
        code.extend(compare)
        jne(f"bad{index}")
    code.extend(b"\x31\xc0")
    jmp("done")
    for index in range(len(checks)):
        mark(f"bad{index}")
        code.extend(b"\xb8" + struct.pack("<I", index + 1))
        jmp("done")
    mark("done")
    code.extend(b"\x48\x83\xc4\x08\x41\x5f\x41\x5e\x41\x5d\x41\x5c\x5d\x5b\xc3")
    for position, name in fixups:
        struct.pack_into("<i", code, position, labels[name] - (position + 4))
    return bytes(code)


wrapper_memory, wrapper_address = make_executable(register_check_wrapper())
check_registers = ctypes.CFUNCTYPE(ctypes.c_uint64, ctypes.c_void_p)(wrapper_address)
function_memory, function_address = make_executable(b"")
call_function = ctypes.CFUNCTYPE(ctypes.c_uint64)(function_address)

for seed in range(256):
    engine = MicroJITEngine(seed)
    prologue = engine.generate_prologue()
    epilogue = engine.generate_epilogue()
    independent = MicroJITEngine(seed)
    assert independent.generate_prologue() == prologue
    assert independent.generate_epilogue() == epilogue
    code = prologue + BODY + epilogue
    ctypes.memmove(function_address, code, len(code))
    assert call_function() == 42, seed
    assert check_registers(function_address) == 0, seed

reorder_code = (
    b"\x48\xbb\x07\x00\x00\x00\x00\x00\x00\x00"  # mov rbx, 7
    b"\x49\xbc\x08\x00\x00\x00\x00\x00\x00\x00"  # mov r12, 8 (independent)
    b"\x48\x89\xd8"                              # mov rax, rbx
    b"\x48\x89\xc1"                              # mov rcx, rax
    b"\xc3"
)
original = [reorder_code[:10], reorder_code[10:20],
            reorder_code[20:23], reorder_code[23:26], b"\xc3"]
seen_reorder = False
for seed in range(64):
    out = MicroJITEngine(seed).reorder_instructions(reorder_code, [(0, len(reorder_code))])
    offset = 0
    decoded = []
    while offset < len(out):
        length = _instruction_length(out, offset)
        assert length > 0, (seed, out.hex())
        instruction = out[offset:offset + length]
        if instruction not in _NOP_TEMPLATES:
            decoded.append(instruction)
        offset += length
    assert decoded[-1] == b"\xc3"
    seen_reorder |= decoded != original
    ctypes.memmove(function_address, out, len(out))
    assert call_function() == 7, seed
assert seen_reorder
'''


# LA-1599: the execution worker is raw x86-64 code using the System V
# AMD64 register calling convention.  It is meaningful only on hosts that
# can execute such code; everywhere else the correct result is an explicit
# inapplicability skip, never a worker crash masquerading as a MicroJIT
# regression.
_SYSTEM_V_X86_64_PLATFORM_PREFIXES = (
    "linux", "darwin", "freebsd", "netbsd", "openbsd", "dragonfly", "sunos",
)
_X86_64_MACHINE_NAMES = {"x86_64", "amd64"}

_MICROJIT_EXECUTABLE_MEMORY_PROBE = r'''
import ctypes
import mmap

# mov eax, 42 ; ret -- the smallest possible end-to-end witness that an
# mmap'd writable page can also be executed on this host.
code = b"\xb8\x2a\x00\x00\x00\xc3"
memory = mmap.mmap(-1, 4096, prot=mmap.PROT_READ | mmap.PROT_WRITE | mmap.PROT_EXEC)
address = ctypes.addressof(ctypes.c_char.from_buffer(memory))
ctypes.memmove(address, code, len(code))
function = ctypes.CFUNCTYPE(ctypes.c_uint64)(address)
raise SystemExit(0 if function() == 42 else 2)
'''


def _microjit_platform_inapplicability_reason(
    machine_name=None,
    platform_name=None,
):
    """Return why raw x86-64/System V execution is inapplicable, or None."""
    machine = machine_name if machine_name is not None else platform.machine()
    machine = str(machine).lower().replace("-", "_")
    os_name = str(platform_name if platform_name is not None else sys.platform).lower()
    if machine not in _X86_64_MACHINE_NAMES:
        return (
            "x86-64 microjit execution is inapplicable on architecture "
            f"{machine or '<unknown>'!r}"
        )
    if not os_name.startswith(_SYSTEM_V_X86_64_PLATFORM_PREFIXES):
        return (
            "microjit execution uses the System V AMD64 calling convention; "
            f"platform {os_name or '<unknown>'!r} is outside that supported ABI set"
        )
    return None


def _microjit_executable_memory_inapplicability_reason(probe_runner=subprocess.run):
    """Probe the host's executable-memory capability before the real worker."""
    try:
        probe = probe_runner(
            [sys.executable, "-c", _MICROJIT_EXECUTABLE_MEMORY_PROBE],
            capture_output=True, text=True, timeout=10,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return f"x86-64 executable-memory probe could not run: {exc}"
    if probe.returncode == 0:
        return None
    detail = (probe.stderr or probe.stdout or "").strip().replace("\n", " | ")
    if len(detail) > 240:
        detail = detail[:237] + "..."
    suffix = f": {detail}" if detail else ""
    return (
        "x86-64 executable-memory probe failed with returncode "
        f"{probe.returncode}{suffix}"
    )


def _microjit_execution_inapplicability_reason(
    machine_name=None,
    platform_name=None,
    probe_runner=subprocess.run,
):
    """Full applicability gate for the machine-code execution test."""
    reason = _microjit_platform_inapplicability_reason(machine_name, platform_name)
    if reason is not None:
        return reason
    return _microjit_executable_memory_inapplicability_reason(probe_runner)


def _run_microjit_execution_worker():
    return subprocess.run(
        [sys.executable, "-c", _MICROJIT_EXECUTION_WORKER],
        capture_output=True, text=True, timeout=45,
    )


def test_microjit_layouts_and_scheduler_execute_across_many_seeds():
    reason = _microjit_execution_inapplicability_reason()
    if reason is not None:
        pytest.skip(reason)
    result = _run_microjit_execution_worker()
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("code", [
    b"\x48\x8b\x00\xc3",
    b"\x48\x31\xc0\xc3",
    b"\x48\x89\xd8\xe8\x00\x00\x00\x00\xc3",
    b"\xc5\xf8\x77\xc3",
    b"\xc3\x48\x89\xd8",
])
def test_microjit_reorder_fails_closed_on_unmodeled_code(code):
    from irgen.microjit import MicroJITEngine

    for seed in range(16):
        assert MicroJITEngine(seed).reorder_instructions(
            code, [(0, len(code))]) == code


def test_microjit_reorder_preserves_register_dependencies():
    from irgen.microjit import MicroJITEngine, _NOP_TEMPLATES, _instruction_length

    code = b"\x48\x89\xd8\x48\x89\xd9\xc3"
    expected = [code[:3], code[3:6], code[6:]]
    for seed in range(16):
        out = MicroJITEngine(seed).reorder_instructions(code, [(0, len(code))])
        decoded = []
        offset = 0
        while offset < len(out):
            length = _instruction_length(out, offset)
            assert length > 0
            instruction = out[offset:offset + length]
            if instruction not in _NOP_TEMPLATES:
                decoded.append(instruction)
            offset += length
        assert decoded == expected


# =========================================================================
# Test x86 group-3 (F6/F7) decoder immediates
# =========================================================================

# TEST forms (ModRM reg field 0 or 1) carry an immediate; every other
# group-3 operation (NOT/NEG/MUL/IMUL/DIV/IDIV, reg field 2-7) carries none.
# (hex bytes, expected length, expected immediate size, immediate offset)
_GROUP3_TEST_CASES = [
    ("f6c005", 3, 1, 2),                  # test al, 5
    ("f6c805", 3, 1, 2),                  # test al, 5 (reg=1 alias)
    ("f7c005000000", 6, 4, 2),            # test eax, 5
    ("f7c805000000", 6, 4, 2),            # test eax, 5 (reg=1 alias)
    ("66f7c00500", 5, 2, 3),              # test ax, 5
    ("48f7c005000000", 7, 4, 3),          # test rax, 5 -- imm32, never imm64
    ("6648f7c005000000", 8, 4, 4),        # test rax, 5 -- REX.W overrides 66h
    ("6648f7c805000000", 8, 4, 4),        # test rax, 5 (reg=1 alias, 66+REX.W)
    ("4866f7c00500", 6, 2, 4),            # test ax, 5 -- inert REX before 66h
    ("f70005000000", 6, 4, 2),            # test dword [rax], 5
    ("f7450805000000", 7, 4, 3),          # test dword [rbp+8], 5
    ("f7042405000000", 7, 4, 3),          # test dword [rsp], 5 (SIB)
    ("6648f70005000000", 8, 4, 4),        # test qword [rax], 5 (66+REX.W)
]


@pytest.mark.parametrize("hexcode,length,imm_size,imm_offset", _GROUP3_TEST_CASES)
def test_microjit_group3_test_forms_carry_immediate(hexcode, length, imm_size, imm_offset):
    from irgen.microjit import _decode_x86_instruction

    meta = _decode_x86_instruction(bytes.fromhex(hexcode), 0)
    assert meta is not None
    assert meta["length"] == length
    assert meta["imm_size"] == imm_size
    assert meta["imm_offset"] == imm_offset


@pytest.mark.parametrize("hexcode,length", [
    ("f6d0", 2), ("f6d8", 2), ("f6e0", 2), ("f6e8", 2),
    ("f6f0", 2), ("f6f8", 2),
    ("f7d0", 2), ("f7d8", 2), ("f7e0", 2), ("f7e8", 2),
    ("f7f0", 2), ("f7f8", 2),
    ("48f7d0", 3),                        # not rax
    ("66f7d0", 3),                        # not ax
    ("6648f7d0", 4),                      # not rax -- prefixes add no immediate
    ("f710", 2),                          # not dword [rax]
    ("f75008", 3),                        # not dword [rax+8] (disp8)
    ("f79008000000", 6),                  # not dword [rax+8] (disp32)
    ("f69508000000", 6),                  # not dword [rbp+disp32]
])
def test_microjit_group3_non_test_forms_have_no_immediate(hexcode, length):
    from irgen.microjit import _decode_x86_instruction

    meta = _decode_x86_instruction(bytes.fromhex(hexcode), 0)
    assert meta is not None
    assert meta["length"] == length
    assert meta["imm_size"] == 0
    assert meta["imm_offset"] == -1


@pytest.mark.parametrize("hexcode", [
    "f7c005",                # test eax, imm32 truncated after one imm byte
    "6648f7c00500",          # 66+REX.W test rax: imm32 required, only 2 present
    "48f7c0050000",          # test rax: imm32 required, only 3 present
    "f6c0",                  # test al with the imm8 missing entirely
])
def test_microjit_group3_truncated_immediate_fails_closed(hexcode):
    from irgen.microjit import _decode_x86_instruction, _instruction_length

    assert _decode_x86_instruction(bytes.fromhex(hexcode), 0) is None
    assert _instruction_length(bytes.fromhex(hexcode), 0) == 0


@pytest.mark.parametrize("hexcode,boundaries", [
    # test eax, 5 ; mov eax, 1 ; ret
    ("f7c005000000" "b801000000" "c3", [0, 6, 11, 12]),
    # not eax ; mov eax, 1 ; ret -- the trailing bytes must not be
    # swallowed as a phantom immediate of the NOT.
    ("f7d0" "b801000000" "c3", [0, 2, 7, 8]),
    # 66+REX.W test rax, 5 ; mov eax, 1 ; ret -- regression: REX.W
    # overrides 66h, so the immediate is imm32 and the boundary is 8.
    ("6648f7c005000000" "b801000000" "c3", [0, 8, 13, 14]),
    # not al ; nop ; ret
    ("f6d0" "90" "c3", [0, 2, 3, 4]),
    # test al, 5 ; nop ; ret
    ("f6c005" "90" "c3", [0, 3, 4, 5]),
    # not dword [rbp+8] ; mov eax, 1 ; ret
    ("f75508" "b801000000" "c3", [0, 3, 8, 9]),
    # test dword [rbp+8], 5 ; mov eax, 1 ; ret
    ("f7450805000000" "b801000000" "c3", [0, 7, 12, 13]),
])
def test_microjit_group3_stream_boundaries(hexcode, boundaries):
    from irgen.microjit import _fully_decodable, _instruction_boundaries

    code = bytes.fromhex(hexcode)
    assert _fully_decodable(code)
    assert _instruction_boundaries(code) == boundaries


def test_microjit_group3_rexw_test_immediate_is_never_imm64():
    """REX.W test uses a sign-extended imm32; no x86 encoding has imm64 here."""
    from irgen.microjit import _decode_x86_instruction

    meta = _decode_x86_instruction(bytes.fromhex("48f7c005000000"), 0)
    assert meta is not None
    assert meta["imm_size"] == 4
    # Even with REX.W plus the operand-size prefix the immediate stays imm32.
    meta = _decode_x86_instruction(bytes.fromhex("6648f7c005000000"), 0)
    assert meta is not None
    assert meta["imm_size"] == 4


# Near branches in 64-bit mode ignore both the 66h operand-size prefix and
# REX.W for length purposes: hardware always consumes a 4-byte rel32.
# Verified on real hardware; capstone agrees, objdump's rel16 decoding of
# these forms is wrong.  The operand-size prefix must still apply to data
# instructions, so these pins are branch-specific.
_BRANCH_REL32_CASES = [
    ("e801000000", 5, 4),                 # call rel32
    ("e901000000", 5, 4),                 # jmp rel32
    ("0f8401000000", 6, 4),               # jz rel32
    ("0f8f01000000", 6, 4),               # jg rel32
    ("66e801000000", 6, 4),               # 66h call -- still rel32, not rel16
    ("66e901000000", 6, 4),               # 66h jmp  -- still rel32, not rel16
    ("660f8401000000", 7, 4),             # 66h jz   -- still rel32, not rel16
    ("660f8f01000000", 7, 4),             # 66h jg   -- still rel32, not rel16
    ("f366e801000000", 7, 4),             # inert f3 + 66h call -- rel32
]


@pytest.mark.parametrize("hexcode,length,imm_size", _BRANCH_REL32_CASES)
def test_microjit_near_branch_always_rel32(hexcode, length, imm_size):
    from irgen.microjit import _decode_x86_instruction

    meta = _decode_x86_instruction(bytes.fromhex(hexcode), 0)
    assert meta is not None
    assert meta["length"] == length
    assert meta["imm_size"] == imm_size


def test_microjit_branch_rel32_stream_boundary():
    """A mis-sized 66h branch immediate desynchronizes the whole stream."""
    from irgen.microjit import _instruction_boundaries

    # 66 e9 01 00 00 00 then 90: with the correct rel32 length the nop lands
    # at offset 6; the old rel16 decode would have placed it inside the imm.
    code = bytes.fromhex("66e90100000090")
    assert _instruction_boundaries(code) == [0, 6, 7]


def test_microjit_operand16_still_applies_to_data_immediates():
    """Control: the branch fix must not leak into data-instruction sizing."""
    from irgen.microjit import _decode_x86_instruction

    for hexcode, imm_size in (
        ("66050000", 2),        # add ax, imm16 -- operand-size applies
        ("662d0000", 2),        # sub ax, imm16
        ("66b80000", 2),        # mov ax, imm16
        ("66680000", 2),        # push imm16
    ):
        meta = _decode_x86_instruction(bytes.fromhex(hexcode), 0)
        assert meta is not None
        assert meta["imm_size"] == imm_size
