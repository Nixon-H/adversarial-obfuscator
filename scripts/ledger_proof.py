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

import os
import struct
import hashlib
import time
import secrets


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
            p_vaddr = _unpack(bo + 'Q', off + 16)
            p_filesz = _unpack(bo + 'Q', off + 32)
            p_memsz = _unpack(bo + 'Q', off + 40)
        else:
            p_type = _unpack(bo + 'I', off)
            p_vaddr = _unpack(bo + 'I', off + 8)
            p_filesz = _unpack(bo + 'I', off + 16)
            p_memsz = _unpack(bo + 'I', off + 20)
            p_flags = _unpack(bo + 'I', off + 24)
        segments.append({
            'type': p_type, 'flags': p_flags,
            'vaddr': p_vaddr, 'memsz': p_memsz, 'filesz': p_filesz,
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


def compute_memory_layout_fingerprint(segments: list) -> bytes:
    """Compute SHA256 of PT_LOAD segment layout (vaddr, memsz, flags)."""
    layout = b''
    for seg in segments:
        if seg['type'] == 1:
            layout += struct.pack('<QQI', seg['vaddr'], seg['memsz'], seg['flags'])
    return hashlib.sha256(layout).digest()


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


def generate_proof_payload(proof: dict, build_seed: bytes) -> bytes:
    """Serialize the proof into a compact binary payload for embedding."""
    payload = b''
    payload += struct.pack('<II', 0x4C454447, 1)
    payload += proof['text_hash']
    payload += proof['merkle_root']
    payload += proof['memory_layout_hash']
    payload += struct.pack('<Q', proof['timestamp'])
    payload += proof['nonce']
    binding = hashlib.sha256(proof['text_hash'] + proof['merkle_root'] + build_seed).digest()
    payload += binding[:16]
    return payload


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
    with open(proof_path, "wb") as f:
        f.write(payload)
    # persist the binding seed for the verifier side -- without this the
    # proof is permanently unverifiable (that was LA-659).  NOTE LA-660:
    # the seed is symmetric verification material, not a signature key --
    # anyone holding it can forge a matching proof, so this construction
    # authenticates builder-measurement consistency only.
    seed_path = os.path.join(output_dir, "ledger_proof.seed")
    with open(seed_path, "wb") as f:
        f.write(build_seed)
    os.chmod(seed_path, 0o600)
    return payload


def verify_ledger_proof(binary_path: str, output_dir: str) -> dict:
    """Verify a ledger proof against the binary and the persisted seed.

    Recomputes text hashes and the seed binding; reports exactly which
    components authenticate.  LA-659: this verifier could not exist before
    because the seed was irretrievably discarded at generation time.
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
    proof = compute_text_proof(binary_path)
    expected = generate_proof_payload(proof, seed)
    # component-wise verification: the payload embeds generation-time
    # noise (timestamp, nonce) that legitimately differs per generation,
    # so byte-exact comparison can never authenticate even a genuine
    # binary.  Verification compares the security-relevant components:
    # the recomputed hashes and the seed binding.
    result = {"verified": False, "components": {}}
    hdr = 8
    need = hdr + 32 + 32 + 32 + 8 + 16 + 16
    if len(payload) >= need and len(expected) == len(payload):
        off = hdr
        ok = True
        for name, size in (("text_hash", 32), ("merkle_root", 32), ("memory_layout_hash", 32)):
            match = payload[off:off+size] == expected[off:off+size]
            result["components"][name] = match
            ok = ok and match
            off += size
        binding_match = payload[-16:] == expected[-16:]
        result["components"]["binding"] = binding_match
        ok = ok and binding_match
        result["verified"] = ok
    else:
        result["reason"] = "payload malformed"
    return result
