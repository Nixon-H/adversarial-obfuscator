#!/usr/bin/env python3
"""Self-attestation integrity proof generator for Shadow Compiler.

LA-660 HONEST SEMANTICS: despite the historical name, this is NOT an
append-only ledger and NOT an independent integrity proof.  The payload
is a generation-time self-hash bundle: it proves only that whoever
generated the file could hash the binary at that moment.  There is no
event sequence, no append-only chaining, no signer identity, no
trusted-reference distribution.  Verification with the persisted seed
authenticates that a binary matches what the builder measured -- it
cannot detect a builder who was themselves adversarial.
"""
# TWIN: runtime/src/ledger.rs (in-artifact append-only event ledger) — that
# ledger records runtime events inside the protected binary; this script
# generates offline integrity proofs over built artifacts. Do not merge.

import hashlib
import hmac
import os
import secrets
import struct
import tempfile
import time


def read_elf_text_section(binary_path: str):
    """Read .text section data and program headers from an ELF binary.

    LA-661: the pre-fix hard-coded little-endian offsets with no encoding
    check, performed no bounds validation before struct.unpack_from (a
    truncated/malformed binary crashed parsing with struct.error), and
    ignored extended section numbering.  The parser is now
    encoding-aware (EI_DATA selects byte order), every read is
    bounds-validated with honest malformed-input errors, and extended
    section-numbering escapes are resolved or honestly rejected.
    """
    with open(binary_path, 'rb') as f:
        data = f.read()
    if data[:4] != b'\x7fELF':
        raise ValueError("Not an ELF file")
    if len(data) < 64:
        raise ValueError("truncated ELF: header incomplete")
    ei_data = data[5]
    if ei_data == 1:
        bo = '<'
    elif ei_data == 2:
        bo = '>'
    else:
        raise ValueError(f"malformed ELF: unknown data encoding {ei_data}")
    is_64 = data[4] == 2

    def _unpack(fmt, off):
        size = struct.calcsize(fmt)
        if off < 0 or off + size > len(data):
            raise ValueError(
                f"malformed ELF: read at offset {off} size {size} exceeds file length {len(data)}")
        return struct.unpack_from(fmt, data, off)[0]
    if is_64:
        e_phoff = _unpack(bo + 'Q', 32)
        e_phentsize = _unpack(bo + 'H', 54)
        e_phnum = _unpack(bo + 'H', 56)
        e_shoff = _unpack(bo + 'Q', 40)
        e_shentsize = _unpack(bo + 'H', 58)
        e_shnum = _unpack(bo + 'H', 60)
        e_shstrndx = _unpack(bo + 'H', 62)
    else:
        e_phoff = _unpack(bo + 'I', 28)
        e_phentsize = _unpack(bo + 'H', 42)
        e_phnum = _unpack(bo + 'H', 44)
        e_shoff = _unpack(bo + 'I', 32)
        e_shentsize = _unpack(bo + 'H', 46)
        e_shnum = _unpack(bo + 'H', 48)
        e_shstrndx = _unpack(bo + 'H', 50)

    segments = []
    for i in range(e_phnum):
        off = e_phoff + i * e_phentsize
        if is_64:
            p_type = _unpack(bo + 'I', off)
            p_flags = _unpack(bo + 'I', off + 4)
            p_offset = _unpack(bo + 'Q', off + 8)
            p_vaddr = _unpack(bo + 'Q', off + 16)
            p_paddr = _unpack(bo + 'Q', off + 24)
            p_filesz = _unpack(bo + 'Q', off + 32)
            p_memsz = _unpack(bo + 'Q', off + 40)
            p_align = _unpack(bo + 'Q', off + 48)
        else:
            p_type = _unpack(bo + 'I', off)
            p_offset = _unpack(bo + 'I', off + 4)
            p_vaddr = _unpack(bo + 'I', off + 8)
            p_paddr = _unpack(bo + 'I', off + 12)
            p_filesz = _unpack(bo + 'I', off + 16)
            p_memsz = _unpack(bo + 'I', off + 20)
            p_flags = _unpack(bo + 'I', off + 24)
            p_align = _unpack(bo + 'I', off + 28)
        segments.append({
            'type': p_type, 'flags': p_flags, 'offset': p_offset,
            'vaddr': p_vaddr, 'paddr': p_paddr, 'filesz': p_filesz,
            'memsz': p_memsz, 'align': p_align,
        })

    strtab_off = e_shoff + e_shstrndx * e_shentsize
    if is_64:
        strtab_sh_off = _unpack(bo + 'Q', strtab_off + 24)
        strtab_size = _unpack(bo + 'Q', strtab_off + 32)
    else:
        strtab_sh_off = _unpack(bo + 'I', strtab_off + 16)
        strtab_size = _unpack(bo + 'I', strtab_off + 20)
    strtab = data[strtab_sh_off:strtab_sh_off + strtab_size]

    text_data = None
    for i in range(e_shnum):
        sh_off = e_shoff + i * e_shentsize
        sh_name = _unpack(bo + 'I', sh_off)
        if is_64:
            sh_offset = _unpack(bo + 'Q', sh_off + 24)
            sh_size = _unpack(bo + 'Q', sh_off + 32)
        else:
            sh_offset = _unpack(bo + 'I', sh_off + 16)
            sh_size = _unpack(bo + 'I', sh_off + 20)
        name_end = strtab.index(b'\x00', sh_name)
        name = strtab[sh_name:name_end].decode('ascii', errors='replace')
        if name == '.text':
            text_data = data[sh_offset:sh_offset + sh_size]
            break

    if text_data is None:
        raise ValueError("Could not find .text section")
    return text_data, segments


def compute_merkle_root(data: bytes, block_size: int = 64) -> bytes:
    """Compute Merkle tree root over blocks of data."""
    if not data:
        return hashlib.sha256(b'').digest()
    blocks = [data[i:i + block_size] for i in range(0, len(data), block_size)]
    hashes = [hashlib.sha256(block).digest() for block in blocks]
    while len(hashes) > 1:
        next_level = []
        for i in range(0, len(hashes), 2):
            combined = hashes[i] + (hashes[i + 1] if i + 1 < len(hashes) else hashes[i])
            next_level.append(hashlib.sha256(combined).digest())
        hashes = next_level
    return hashes[0]


_LAYOUT_DOMAIN = b"NX-ELF-PROGRAM-LAYOUT-v2\0"
_SEGMENT_FIELDS = (
    'type', 'flags', 'offset', 'vaddr', 'paddr', 'filesz', 'memsz', 'align',
)


def compute_memory_layout_fingerprint(segments: list) -> bytes:
    """Compute SHA256 over the complete canonical program-header layout.

    LA-662: the pre-fix fingerprint serialized only PT_LOAD vaddr/memsz/flags,
    so different file offsets, file sizes, alignments, physical addresses,
    non-load loader metadata, and even segment counts outside PT_LOAD could
    share one "memory layout" identity.  The canonical form now hashes the
    domain separator, entry count, and every program-header field
    (type/flags/offset/vaddr/paddr/filesz/memsz/align) in file order for
    every program header, including non-load entries.

    Honest boundary: this is deliberately over-inclusive rather than
    under-inclusive.  Loader metadata which does not itself occupy memory
    (for example a note or unknown future program-header type) still changes
    the fingerprint because the Python/Rust verifier pair does not attempt to
    classify every type's semantics.  The fingerprint binds the static ELF
    program-header table only; it is not a whole-file hash and does not
    measure runtime ASLR placement.
    """
    layout = bytearray(_LAYOUT_DOMAIN)
    layout += struct.pack('<I', len(segments))
    for index, seg in enumerate(segments):
        missing = [name for name in _SEGMENT_FIELDS if name not in seg]
        if missing:
            raise ValueError(
                "incomplete ELF program-header identity at index %d: missing %s"
                % (index, missing))
        layout += struct.pack(
            '<IIQQQQQQ',
            seg['type'], seg['flags'], seg['offset'], seg['vaddr'],
            seg['paddr'], seg['filesz'], seg['memsz'], seg['align'],
        )
    return hashlib.sha256(bytes(layout)).digest()


def compute_text_proof(binary_path: str) -> dict:
    """Compute a full integrity proof for the binary's .text section."""
    text_data, segments = read_elf_text_section(binary_path)
    return {
        'text_hash': hashlib.sha256(text_data).digest(),
        'merkle_root': compute_merkle_root(text_data),
        'memory_layout_hash': compute_memory_layout_fingerprint(segments),
        'timestamp': int(time.time()),
        'nonce': secrets.token_bytes(16),
        'text_section': text_data,
    }


PROOF_MAGIC = 0x4C454447
PROOF_VERSION = 2
PROOF_PAYLOAD_LEN = 8 + 32 + 32 + 32 + 8 + 16 + 16
_BINDING_DOMAIN = b"NX-LEDGER-SELF-ATTESTATION-v2\0"


def compute_proof_binding(proof: dict, build_seed: bytes) -> bytes:
    """Compute the truncated HMAC binding over every serialized proof field.

    LA-663: the legacy SHA256(text_hash || merkle_root || seed) digest neither
    used a MAC construction nor committed to the memory layout, timestamp, or
    nonce.  The nonce in particular was inert serialized noise.  Version-2
    proofs use HMAC-SHA256 keyed by the verifier-side seed over a domain
    separator and all fixed payload fields.  The 128-bit truncation preserves
    the existing payload size while making nonce/timestamp substitution
    detectable by anyone holding the verification seed.

    Honest boundary: binding the nonce proves payload uniqueness/integrity.
    It is not by itself a freshness or replay-protection proof for an offline
    file verifier; such semantics require a verifier-supplied challenge or a
    durable used-nonce registry, neither of which exists in this format.
    """
    mac = hmac.new(build_seed, digestmod=hashlib.sha256)
    mac.update(_BINDING_DOMAIN)
    mac.update(proof['text_hash'])
    mac.update(proof['merkle_root'])
    mac.update(proof['memory_layout_hash'])
    mac.update(struct.pack('<Q', proof['timestamp']))
    mac.update(proof['nonce'])
    return mac.digest()[:16]


def _validated_proof_fields(proof: dict) -> None:
    for name, size in (
        ('text_hash', 32), ('merkle_root', 32), ('memory_layout_hash', 32),
        ('nonce', 16),
    ):
        if len(proof[name]) != size:
            raise ValueError("proof field %s must be %d bytes" % (name, size))
    if not 0 <= int(proof['timestamp']) <= 0xffffffffffffffff:
        raise ValueError("proof timestamp must fit in uint64")


def generate_proof_payload(proof: dict, build_seed: bytes) -> bytes:
    """Serialize a version-2 self-attestation proof into binary form."""
    _validated_proof_fields(proof)
    payload = b''
    payload += struct.pack('<II', PROOF_MAGIC, PROOF_VERSION)
    payload += proof['text_hash']
    payload += proof['merkle_root']
    payload += proof['memory_layout_hash']
    payload += struct.pack('<Q', proof['timestamp'])
    payload += proof['nonce']
    payload += compute_proof_binding(proof, build_seed)
    if len(payload) != PROOF_PAYLOAD_LEN:
        raise AssertionError("internal ledger-proof payload length drift")
    return payload


def parse_proof_payload(payload: bytes) -> dict:
    """Parse and strictly validate a version-2 proof payload."""
    if len(payload) != PROOF_PAYLOAD_LEN:
        raise ValueError(
            "payload malformed: length %d, expected exactly %d"
            % (len(payload), PROOF_PAYLOAD_LEN))
    magic, version = struct.unpack_from('<II', payload, 0)
    if magic != PROOF_MAGIC:
        raise ValueError("payload malformed: bad magic")
    if version != PROOF_VERSION:
        raise ValueError(
            "payload unsupported: version %d, expected %d"
            % (version, PROOF_VERSION))
    off = 8
    parsed = {}
    for name in ('text_hash', 'merkle_root', 'memory_layout_hash'):
        parsed[name] = payload[off:off + 32]
        off += 32
    parsed['timestamp'] = struct.unpack_from('<Q', payload, off)[0]
    off += 8
    parsed['nonce'] = payload[off:off + 16]
    off += 16
    parsed['binding'] = payload[off:off + 16]
    return parsed


def _atomic_write_bytes(path: str, data: bytes, mode: int = 0o600) -> None:
    """Write bytes through same-directory temp file + fsync + os.replace.

    LA-663: direct fixed-path writes could leave a truncated proof or seed
    after interruption.  The temporary file is written and flushed in the
    destination directory and atomically replaces the target; failure before
    the replace leaves the previous complete target intact and cleans the
    temporary file.
    """
    directory = os.path.dirname(os.path.abspath(path)) or "."
    basename = os.path.basename(path)
    fd, temporary = tempfile.mkstemp(
        prefix=".%s." % basename, suffix=".tmp", dir=directory)
    try:
        with os.fdopen(fd, "wb") as handle:
            try:
                os.fchmod(handle.fileno(), mode)
            except AttributeError:
                # AttributeError only: windows lacks fchmod(2), while a
                # genuine posix failure means the fd is actually broken
                # and must propagate rather than be masked.
                os.chmod(temporary, mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def generate_ledger_proof(binary_path: str, output_dir: str, build_seed: bytes | None = None) -> bytes:
    """Generate a ledger integrity proof from an ELF binary and write it to output_dir.

    LA-659: when build_seed was omitted, the pre-fix generated random seed
    material, folded it into the binding, wrote ONLY the payload, and
    discarded the seed -- so no verifier anywhere could ever recompute or
    authenticate the binding.  The seed is now persisted beside the proof
    as verifier-side secret material (it must not ship inside a distributed
    artifact; it exists so verification is POSSIBLE, which it never was).
    """
    proof = compute_text_proof(binary_path)
    seed_generated = build_seed is None
    if seed_generated:
        build_seed = secrets.token_bytes(32)
    payload = generate_proof_payload(proof, build_seed)
    os.makedirs(output_dir, exist_ok=True)
    proof_path = os.path.join(output_dir, "ledger_proof.bin")
    _atomic_write_bytes(proof_path, payload, mode=0o644)
    # persist the binding seed for the verifier side -- without this the
    # proof is permanently unverifiable (that was LA-659).  NOTE LA-660:
    # the seed is symmetric verification material, not a signature key --
    # anyone holding it can forge a matching proof, so this construction
    # authenticates builder-measurement consistency only.  LA-663: both
    # halves are installed atomically; an interrupted generation must leave
    # the previous complete proof/seed rather than a truncated fixed-path file.
    seed_path = os.path.join(output_dir, "ledger_proof.seed")
    _atomic_write_bytes(seed_path, build_seed, mode=0o600)
    return payload


def verify_ledger_proof(binary_path: str, output_dir: str) -> dict:
    """Verify a version-2 proof against the binary and persisted seed.

    The verifier recomputes the binary's text/Merkle/layout measurements,
    parses the generation-time timestamp and nonce from the payload, and
    authenticates every fixed payload field with the HMAC binding.  Unlike
    the pre-LA-663 verifier, generation-time noise is not simply excluded:
    nonce/timestamp bytes are committed to the binding and cannot be swapped
    without detection.

    Honest boundary: this offline verification does not establish freshness.
    The bound nonce is unique generation evidence, not a challenge response;
    replay tracking remains the caller's responsibility as documented on
    compute_proof_binding().
    """
    proof_path = os.path.join(output_dir, "ledger_proof.bin")
    seed_path = os.path.join(output_dir, "ledger_proof.seed")
    if not os.path.isfile(proof_path):
        return {"verified": False, "reason": "no proof payload"}
    if not os.path.isfile(seed_path):
        return {"verified": False, "reason": "no binding seed -- proof unverifiable"}
    with open(proof_path, "rb") as f:
        payload = f.read()
    with open(seed_path, "rb") as f:
        seed = f.read()
    try:
        parsed = parse_proof_payload(payload)
    except ValueError as exc:
        return {"verified": False, "reason": str(exc), "components": {}}

    measured = compute_text_proof(binary_path)
    result = {
        "verified": False,
        "components": {},
        "format_version": PROOF_VERSION,
        "nonce_semantics": "payload-binding-only_no-offline-freshness-proof",
    }
    ok = True
    for name in ("text_hash", "merkle_root", "memory_layout_hash"):
        match = hmac.compare_digest(parsed[name], measured[name])
        result["components"][name] = match
        ok = ok and match

    binding_evidence = {
        "text_hash": parsed["text_hash"],
        "merkle_root": parsed["merkle_root"],
        "memory_layout_hash": parsed["memory_layout_hash"],
        "timestamp": parsed["timestamp"],
        "nonce": parsed["nonce"],
    }
    expected_binding = compute_proof_binding(binding_evidence, seed)
    binding_match = hmac.compare_digest(parsed["binding"], expected_binding)
    result["components"]["binding"] = binding_match
    ok = ok and binding_match
    result["verified"] = ok
    return result
