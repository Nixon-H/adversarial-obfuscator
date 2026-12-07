//! Runtime event ledger (in-artifact append-only log).
//! TWIN: scripts/ledger_proof.py (offline integrity proofs over built
//! artifacts) — that script proves artifacts; this module records runtime
//! events inside the protected binary. Do not merge.
use std::fs;

const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

fn sha256_pad(data: &[u8]) -> Vec<u8> {
    let bit_len = data.len() as u64 * 8;
    let mut padded = data.to_vec();
    padded.push(0x80);
    while (padded.len() * 8) % 512 != 448 {
        padded.push(0);
    }
    padded.extend_from_slice(&bit_len.to_be_bytes());
    padded
}

fn sha256_compress(state: &mut [u32; 8], block: &[u8; 64]) {
    let mut w = [0u32; 64];
    for i in 0..16 {
        w[i] = u32::from_be_bytes([
            block[4 * i], block[4 * i + 1], block[4 * i + 2], block[4 * i + 3],
        ]);
    }
    for i in 16..64 {
        let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
        let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
        w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
    }
    let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut h) =
        (state[0], state[1], state[2], state[3], state[4], state[5], state[6], state[7]);
    for i in 0..64 {
        let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
        let ch = (e & f) ^ ((!e) & g);
        let temp1 = h.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
        let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
        let maj = (a & b) ^ (a & c) ^ (b & c);
        let temp2 = s0.wrapping_add(maj);
        h = g; g = f; f = e;
        e = d.wrapping_add(temp1); d = c; c = b; b = a;
        a = temp1.wrapping_add(temp2);
    }
    state[0] = state[0].wrapping_add(a);
    state[1] = state[1].wrapping_add(b);
    state[2] = state[2].wrapping_add(c);
    state[3] = state[3].wrapping_add(d);
    state[4] = state[4].wrapping_add(e);
    state[5] = state[5].wrapping_add(f);
    state[6] = state[6].wrapping_add(g);
    state[7] = state[7].wrapping_add(h);
}

pub(crate) fn sha256(data: &[u8]) -> [u8; 32] {
    let padded = sha256_pad(data);
    let mut state: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
        0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    for chunk in padded.chunks_exact(64) {
        sha256_compress(&mut state, chunk.try_into().unwrap());
    }
    let mut out = [0u8; 32];
    for i in 0..8 {
        out[4 * i..4 * i + 4].copy_from_slice(&state[i].to_be_bytes());
    }
    out
}

fn merkle_root(data: &[u8], block_size: usize) -> [u8; 32] {
    if data.is_empty() {
        return sha256(b"");
    }
    let mut hashes: Vec<[u8; 32]> = data.chunks(block_size).map(|b| sha256(b)).collect();
    while hashes.len() > 1 {
        let mut next = Vec::with_capacity((hashes.len() + 1) / 2);
        for i in (0..hashes.len()).step_by(2) {
            let mut combined = Vec::with_capacity(64);
            combined.extend_from_slice(&hashes[i]);
            combined.extend_from_slice(if i + 1 < hashes.len() { &hashes[i + 1] } else { &hashes[i] });
            next.push(sha256(&combined));
        }
        hashes = next;
    }
    hashes[0]
}

fn constant_time_eq(a: &[u8; 32], b: &[u8; 32]) -> bool {
    let mut diff = 0u8;
    for i in 0..32 {
        diff |= a[i] ^ b[i];
    }
    diff == 0
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IntegrityProof {
    pub text_hash: [u8; 32],
    pub merkle_root: [u8; 32],
    pub memory_layout_hash: [u8; 32],
    pub timestamp: u64,
    pub nonce: [u8; 16],
}

pub fn compute_text_proof(text_section: &[u8]) -> IntegrityProof {
    IntegrityProof {
        text_hash: sha256(text_section),
        merkle_root: merkle_root(text_section, 64),
        memory_layout_hash: [0u8; 32],
        timestamp: 0,
        nonce: [0u8; 16],
    }
}

pub fn verify_merkle_proof(text_section: &[u8], expected_root: &[u8; 32]) -> bool {
    let actual_root = merkle_root(text_section, 64);
    constant_time_eq(&actual_root, expected_root)
}

fn read_u16_le(data: &[u8], off: usize) -> Option<u16> {
    Some(u16::from_le_bytes(data.get(off..off.checked_add(2)?)?.try_into().ok()?))
}
fn read_u32_le(data: &[u8], off: usize) -> Option<u32> {
    Some(u32::from_le_bytes(data.get(off..off.checked_add(4)?)?.try_into().ok()?))
}
fn read_u64_le(data: &[u8], off: usize) -> Option<u64> {
    Some(u64::from_le_bytes(data.get(off..off.checked_add(8)?)?.try_into().ok()?))
}

#[derive(Debug, Clone, Copy)]
struct ElfProgramHeader {
    p_type: u32,
    flags: u32,
    offset: u64,
    vaddr: u64,
    paddr: u64,
    filesz: u64,
    memsz: u64,
    align: u64,
}

/// Parse the complete program-header layout and `.text` bytes from an ELF image.
///
/// The layout intentionally matches scripts/ledger_proof.py byte-for-byte:
/// a domain separator and count followed, for every program header in file
/// order, by type/flags as little-endian u32 and offset/vaddr/paddr/filesz/
/// memsz/align as little-endian u64. Non-load headers are included because
/// they can carry loader layout semantics; this static ELF property remains
/// meaningful under ASLR, unlike live /proc/self/maps addresses.
fn parse_elf_layout_and_text(data: &[u8]) -> Option<(Vec<ElfProgramHeader>, Vec<u8>)> {
    if data.len() < 52 || data.get(..4)? != b"\x7fELF" {
        return None;
    }
    let is64 = data[4] == 2;
    if data[4] != 1 && data[4] != 2 || data[5] != 1 {
        return None;
    }
    let (phoff, phentsize, phnum, shoff, shentsize, shnum, shstrndx) = if is64 {
        if data.len() < 64 { return None; }
        (
            read_u64_le(data, 32)? as usize,
            read_u16_le(data, 54)? as usize,
            read_u16_le(data, 56)? as usize,
            read_u64_le(data, 40)? as usize,
            read_u16_le(data, 58)? as usize,
            read_u16_le(data, 60)? as usize,
            read_u16_le(data, 62)? as usize,
        )
    } else {
        (
            read_u32_le(data, 28)? as usize,
            read_u16_le(data, 42)? as usize,
            read_u16_le(data, 44)? as usize,
            read_u32_le(data, 32)? as usize,
            read_u16_le(data, 46)? as usize,
            read_u16_le(data, 48)? as usize,
            read_u16_le(data, 50)? as usize,
        )
    };
    let min_phentsize = if is64 { 56 } else { 32 };
    let min_shentsize = if is64 { 64 } else { 40 };
    if phentsize < min_phentsize || shentsize < min_shentsize || shstrndx >= shnum {
        return None;
    }

    let mut segments = Vec::new();
    for i in 0..phnum {
        let off = phoff.checked_add(i.checked_mul(phentsize)?)?;
        if is64 {
            segments.push(ElfProgramHeader {
                p_type: read_u32_le(data, off)?,
                flags: read_u32_le(data, off.checked_add(4)?)?,
                offset: read_u64_le(data, off.checked_add(8)?)?,
                vaddr: read_u64_le(data, off.checked_add(16)?)?,
                paddr: read_u64_le(data, off.checked_add(24)?)?,
                filesz: read_u64_le(data, off.checked_add(32)?)?,
                memsz: read_u64_le(data, off.checked_add(40)?)?,
                align: read_u64_le(data, off.checked_add(48)?)?,
            });
        } else {
            segments.push(ElfProgramHeader {
                p_type: read_u32_le(data, off)?,
                offset: read_u32_le(data, off.checked_add(4)?)? as u64,
                vaddr: read_u32_le(data, off.checked_add(8)?)? as u64,
                paddr: read_u32_le(data, off.checked_add(12)?)? as u64,
                filesz: read_u32_le(data, off.checked_add(16)?)? as u64,
                memsz: read_u32_le(data, off.checked_add(20)?)? as u64,
                flags: read_u32_le(data, off.checked_add(24)?)?,
                align: read_u32_le(data, off.checked_add(28)?)? as u64,
            });
        }
    }

    let strtab_hdr = shoff.checked_add(shstrndx.checked_mul(shentsize)?)?;
    let (strtab_off, strtab_size) = if is64 {
        (
            read_u64_le(data, strtab_hdr.checked_add(24)?)? as usize,
            read_u64_le(data, strtab_hdr.checked_add(32)?)? as usize,
        )
    } else {
        (
            read_u32_le(data, strtab_hdr.checked_add(16)?)? as usize,
            read_u32_le(data, strtab_hdr.checked_add(20)?)? as usize,
        )
    };
    let strtab = data.get(strtab_off..strtab_off.checked_add(strtab_size)?)?;

    let mut text = None;
    for i in 0..shnum {
        let sh = shoff.checked_add(i.checked_mul(shentsize)?)?;
        let name_off = read_u32_le(data, sh)? as usize;
        let name_bytes = strtab.get(name_off..)?;
        let nul = name_bytes.iter().position(|b| *b == 0)?;
        if &name_bytes[..nul] != b".text" {
            continue;
        }
        let (text_off, text_size) = if is64 {
            (
                read_u64_le(data, sh.checked_add(24)?)? as usize,
                read_u64_le(data, sh.checked_add(32)?)? as usize,
            )
        } else {
            (
                read_u32_le(data, sh.checked_add(16)?)? as usize,
                read_u32_le(data, sh.checked_add(20)?)? as usize,
            )
        };
        text = Some(data.get(text_off..text_off.checked_add(text_size)?)?.to_vec());
        break;
    }
    Some((segments, text?))
}

fn hash_program_layout(segments: &[ElfProgramHeader]) -> [u8; 32] {
    let mut layout = Vec::with_capacity(25 + 4 + segments.len() * 56);
    layout.extend_from_slice(b"NX-ELF-PROGRAM-LAYOUT-v2\0");
    layout.extend_from_slice(&(segments.len() as u32).to_le_bytes());
    for segment in segments {
        layout.extend_from_slice(&segment.p_type.to_le_bytes());
        layout.extend_from_slice(&segment.flags.to_le_bytes());
        layout.extend_from_slice(&segment.offset.to_le_bytes());
        layout.extend_from_slice(&segment.vaddr.to_le_bytes());
        layout.extend_from_slice(&segment.paddr.to_le_bytes());
        layout.extend_from_slice(&segment.filesz.to_le_bytes());
        layout.extend_from_slice(&segment.memsz.to_le_bytes());
        layout.extend_from_slice(&segment.align.to_le_bytes());
    }
    sha256(&layout)
}

fn memory_layout_hash_for_image(data: &[u8]) -> Option<[u8; 32]> {
    let (segments, _) = parse_elf_layout_and_text(data)?;
    Some(hash_program_layout(&segments))
}

/// Extract the first executable PT_LOAD segment's (p_offset, p_filesz).
fn exe_segment_offsets(data: &[u8]) -> Option<(u64, u64)> {
    if data.len() < 52 || data.get(..4)? != b"\x7fELF" {
        return None;
    }
    let is64 = data[4] == 2;
    let (phoff, phentsize, phnum) = if is64 {
        if data.len() < 64 { return None; }
        (
            read_u64_le(data, 32)? as usize,
            read_u16_le(data, 54)? as usize,
            read_u16_le(data, 56)? as usize,
        )
    } else {
        (
            read_u32_le(data, 28)? as usize,
            read_u16_le(data, 42)? as usize,
            read_u16_le(data, 44)? as usize,
        )
    };
    for i in 0..phnum {
        let off = phoff.checked_add(i.checked_mul(phentsize)?)?;
        if is64 {
            let p_type = read_u32_le(data, off)?;
            let p_flags = read_u32_le(data, off + 4)?;
            if p_type == 1 && (p_flags & 1) != 0 {
                let p_offset = read_u64_le(data, off + 8)?;
                let p_filesz = read_u64_le(data, off + 32)?;
                return Some((p_offset, p_filesz));
            }
        } else {
            let p_type = read_u32_le(data, off)?;
            if p_type != 1 {
                continue;
            }
            let p_flags = read_u32_le(data, off + 24)?;
            if (p_flags & 1) == 0 {
                continue;
            }
            let p_offset = read_u32_le(data, off + 4)? as u64;
            let p_filesz = read_u32_le(data, off + 16)? as u64;
            return Some((p_offset, p_filesz));
        }
    }
    None
}

/// Line audit LA-088: integrity verification used to hash bytes reread
/// from `/proc/self/exe` — the pristine DISK image. Patching the running
/// process's memory (ptrace, /proc/pid/mem, injected shellcode overwriting
/// text) changed nothing the verifier looked at: the check verified an
/// object the attacker never needed to touch. The meaningful property is
/// memory-versus-disk consistency: the executable segment bytes in memory
/// must equal the bytes the loader originally mapped. Any divergence is
/// in-memory tampering by definition.
///
/// Memory layout reasoning: for a PT_LOAD, p_vaddr ≡ p_offset (mod page),
/// and the kernel places file page `align_down(p_offset)` at the start of
/// the r-xp mapping. The segment content therefore lives at
/// `map_start + (p_offset - align_down(p_offset))` for p_filesz bytes.
/// Text relocations (the one thing that could legitimately rewrite these
/// bytes) are effectively extinct in modern linked output and would fail
/// closed here — which is the correct posture for a build that never
/// produces them.
pub fn verify_memory_text_matches_disk() -> bool {
    let image = match fs::read("/proc/self/exe") {
        Ok(image) => image,
        Err(_) => return false,
    };
    let Some((p_offset, p_filesz)) = exe_segment_offsets(&image) else {
        return false;
    };
    if p_filesz == 0 || p_filesz > 512 * 1024 * 1024 {
        return false;
    }
    let Some((map_start, map_end)) = crate::integrity::find_text_bounds() else {
        return false;
    };
    let page = 4096u64;
    let aligned = p_offset & !(page - 1);
    let in_page = p_offset - aligned;
    let Some(mem_off) = usize::try_from(in_page).ok() else {
        return false;
    };
    let Some(len) = usize::try_from(p_filesz).ok() else {
        return false;
    };
    let Some(content_start) = map_start.checked_add(mem_off) else {
        return false;
    };
    let Some(content_end) = content_start.checked_add(len) else {
        return false;
    };
    if content_end > map_end || content_start < map_start {
        return false;
    }
    let file_off = match usize::try_from(p_offset).ok() {
        Some(v) => v,
        None => return false,
    };
    if file_off.checked_add(len).map_or(true, |e| e > image.len()) {
        return false;
    }
    let disk_bytes = &image[file_off..file_off + len];
    let mem_bytes: &[u8] = unsafe {
        // Reading our own r-xp text bytes in-process: the pages are mapped
        // for the process lifetime and the range is validated against the
        // mapping bounds above.
        core::slice::from_raw_parts(content_start as *const u8, len)
    };
    if mem_bytes.len() != disk_bytes.len() {
        return false;
    }
    crate::timing::timing_safe_compare(mem_bytes, disk_bytes)
}

pub fn verify_memory_layout(proof: &IntegrityProof) -> bool {
    let image = match fs::read("/proc/self/exe") {
        Ok(image) => image,
        Err(_) => return false,
    };
    let Some(actual_hash) = memory_layout_hash_for_image(&image) else {
        return false;
    };
    constant_time_eq(&actual_hash, &proof.memory_layout_hash)
}

pub fn full_integrity_check(text_section: &[u8], proof: &IntegrityProof) -> bool {
    if !verify_merkle_proof(text_section, &proof.merkle_root) {
        return false;
    }
    if !verify_memory_layout(proof) {
        return false;
    }
    // LA-088: the disk-backed proofs above establish identity; this check
    // establishes that the EXECUTING memory still matches it. Without it
    // the running image is outside the verified object entirely.
    if !verify_memory_text_matches_disk() {
        return false;
    }
    let text_hash = sha256(text_section);
    constant_time_eq(&text_hash, &proof.text_hash)
}

pub fn load_text_section() -> Option<Vec<u8>> {
    let image = fs::read("/proc/self/exe").ok()?;
    let (_, text) = parse_elf_layout_and_text(&image)?;
    Some(text)
}

pub fn derive_decryption_key(key: &[u8; 32], proof: &IntegrityProof) -> [u8; 32] {
    let mut binding = Vec::with_capacity(64);
    binding.extend_from_slice(key);
    binding.extend_from_slice(&proof.text_hash);
    sha256(&binding)
}

#[cfg(test)]
mod tests {
    #[test]
    fn memory_text_matches_disk_on_unmodified_process() {
        // LA-088 core property: in a normal unmodified process, the
        // executing memory image MUST equal the disk bytes — otherwise the
        // check fail-closes every genuine run. This exercises the real
        // /proc/self parsing, ELF offsets, and memory read end to end.
        #[cfg(target_os = "linux")]
        assert!(verify_memory_text_matches_disk());
    }

    use super::*;

    #[test]
    fn test_sha256_known_value() {
        let input = b"hello";
        let result = sha256(input);
        let expected: [u8; 32] = [
            0x2c, 0xf2, 0x4d, 0xba, 0x5f, 0xb0, 0xa3, 0x0e,
            0x26, 0xe8, 0x3b, 0x2a, 0xc5, 0xb9, 0xe2, 0x9e,
            0x1b, 0x16, 0x1e, 0x5c, 0x1f, 0xa7, 0x42, 0x5e,
            0x73, 0x04, 0x33, 0x62, 0x93, 0x8b, 0x98, 0x24,
        ];
        assert_eq!(result, expected);
    }

    #[test]
    fn test_sha256_empty() {
        let result = sha256(b"");
        let expected: [u8; 32] = [
            0xe3, 0xb0, 0xc4, 0x42, 0x98, 0xfc, 0x1c, 0x14,
            0x9a, 0xfb, 0xf4, 0xc8, 0x99, 0x6f, 0xb9, 0x24,
            0x27, 0xae, 0x41, 0xe4, 0x64, 0x9b, 0x93, 0x4c,
            0xa4, 0x95, 0x99, 0x1b, 0x78, 0x52, 0xb8, 0x55,
        ];
        assert_eq!(result, expected);
    }

    #[test]
    fn test_merkle_root_single_block() {
        let data = [0x42u8; 64];
        let root = merkle_root(&data, 64);
        let expected = sha256(&data);
        assert_eq!(root, expected);
    }

    #[test]
    fn test_merkle_root_two_blocks() {
        let data = [0xABu8; 128];
        let root = merkle_root(&data, 64);
        let block0 = sha256(&[0xABu8; 64]);
        let block1 = sha256(&[0xABu8; 64]);
        let mut combined = Vec::with_capacity(64);
        combined.extend_from_slice(&block0);
        combined.extend_from_slice(&block1);
        let expected = sha256(&combined);
        assert_eq!(root, expected);
    }

    #[test]
    fn test_verify_merkle_proof_valid() {
        let data = b"hello world, this is a test of the merkle tree verification system";
        let root = merkle_root(data, 64);
        assert!(verify_merkle_proof(data, &root));
    }

    #[test]
    fn test_verify_merkle_proof_tampered() {
        let data = b"hello world, this is a test of the merkle tree verification system";
        let root = merkle_root(data, 64);
        let mut tampered = data.to_vec();
        tampered[0] ^= 0xFF;
        assert!(!verify_merkle_proof(&tampered, &root));
    }

    #[test]
    fn test_program_layout_hash_matches_python_v2_vector() {
        // Same fixed vector as tests/test_ledger_proof.py.  It pins the
        // cross-language byte format: domain, count, then complete
        // type/flags/offset/vaddr/paddr/filesz/memsz/align tuples in order.
        let segments = vec![
            ElfProgramHeader {
                p_type: 1,
                flags: 5,
                offset: 0x100,
                vaddr: 0x400000,
                paddr: 0x400000,
                filesz: 96,
                memsz: 100,
                align: 0x1000,
            },
            ElfProgramHeader {
                p_type: 1,
                flags: 7,
                offset: 0x200,
                vaddr: 0x500000,
                paddr: 0x500000,
                filesz: 192,
                memsz: 200,
                align: 0x2000,
            },
            ElfProgramHeader {
                p_type: 2,
                flags: 0,
                offset: 0x300,
                vaddr: 0,
                paddr: 0,
                filesz: 17,
                memsz: 0,
                align: 4,
            },
        ];
        let expected: [u8; 32] = [
            0x60, 0x2f, 0x92, 0xe8, 0xc8, 0x22, 0x9b, 0xae,
            0x77, 0xa8, 0xd3, 0xa5, 0x6c, 0x85, 0xa6, 0x1b,
            0x78, 0x06, 0x50, 0xa9, 0x24, 0x6c, 0x62, 0xd8,
            0xbf, 0x38, 0xf2, 0x1b, 0xcb, 0xb8, 0x7f, 0x5d,
        ];
        assert_eq!(hash_program_layout(&segments), expected);
    }

    #[test]
    fn test_full_integrity_check_components() {
        let data = b"test text section content for integrity check";
        let proof = compute_text_proof(data);
        assert!(verify_merkle_proof(data, &proof.merkle_root));
        assert!(constant_time_eq(&sha256(data), &proof.text_hash));
    }

    #[cfg(target_os = "linux")]
    #[test]
    fn test_full_integrity_check_current_exe_matches_static_elf_proof() {
        // Regression: the old implementation hashed live ASLR addresses and
        // the first executable mapping, so a correct build-time proof could
        // never verify. The proof format is static ELF data and must match
        // bytes parsed from /proc/self/exe.
        let text = load_text_section().expect("current test executable has .text");
        let image = fs::read("/proc/self/exe").expect("read current executable");
        let mut proof = compute_text_proof(&text);
        proof.memory_layout_hash =
            memory_layout_hash_for_image(&image).expect("parse ELF layout");
        assert!(verify_memory_layout(&proof));
        assert!(full_integrity_check(&text, &proof));

        let mut tampered = text.clone();
        tampered[0] ^= 1;
        assert!(!full_integrity_check(&tampered, &proof));
    }

    #[test]
    fn test_derive_decryption_key_deterministic() {
        let key = [0xAB; 32];
        let proof = IntegrityProof {
            text_hash: [0x01; 32],
            merkle_root: [0x02; 32],
            memory_layout_hash: [0x03; 32],
            timestamp: 100,
            nonce: [0x04; 16],
        };
        let k1 = derive_decryption_key(&key, &proof);
        let k2 = derive_decryption_key(&key, &proof);
        assert_eq!(k1, k2);
    }

    #[test]
    fn test_derive_decryption_key_different_text_hash() {
        let key = [0xAB; 32];
        let proof_a = IntegrityProof {
            text_hash: [0x01; 32],
            merkle_root: [0x02; 32],
            memory_layout_hash: [0x03; 32],
            timestamp: 100,
            nonce: [0x04; 16],
        };
        let proof_b = IntegrityProof {
            text_hash: [0xFF; 32],
            merkle_root: [0x02; 32],
            memory_layout_hash: [0x03; 32],
            timestamp: 100,
            nonce: [0x04; 16],
        };
        assert_ne!(derive_decryption_key(&key, &proof_a), derive_decryption_key(&key, &proof_b));
    }
}
