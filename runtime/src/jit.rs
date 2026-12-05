use crate::memguard::{checked_page_size, round_up_to_page, scrub_memory, ScrubOnDrop};
use crate::platform::PagePerm;
use std::collections::HashMap;
use std::ptr;
use std::sync::{LazyLock, Mutex};

const JIT_MAGIC: u32 = 0x4A4954;

#[repr(C)]
struct JitHeader {
    magic: u32,
    version: u32,
    template_ir_len: u32,
    slot_map_len: u32,
    specializer_ir_len: u32,
    metadata_hash: [u8; 32],
}

/// Registered allocation sizes are the sole source for raw-pointer cleanup.
static ALLOC_REGISTRY: LazyLock<Mutex<HashMap<usize, usize>>> =
    LazyLock::new(|| Mutex::new(HashMap::new()));

fn register_alloc(ptr: *mut u8, size: usize) -> Result<(), String> {
    let mut registry = ALLOC_REGISTRY
        .lock()
        .map_err(|_| "JIT allocation registry poisoned".to_string())?;
    if registry.contains_key(&(ptr as usize)) {
        return Err("duplicate JIT allocation address".to_string());
    }
    registry.insert(ptr as usize, size);
    Ok(())
}

fn lookup_alloc_size(ptr: *mut u8) -> Option<usize> {
    ALLOC_REGISTRY
        .lock()
        .ok()
        .and_then(|registry| registry.get(&(ptr as usize)).copied())
}

fn unregister_alloc(ptr: *mut u8) -> Option<usize> {
    let mut registry = ALLOC_REGISTRY
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    registry.remove(&(ptr as usize))
}

fn wipe_and_unmap(ptr: *mut u8, size: usize) {
    unsafe {
        scrub_memory(ptr, size);
        crate::platform::free_pages(ptr, size);
    }
}

fn allocate_executable(size: usize) -> Result<(*mut u8, usize), String> {
    if size == 0 {
        return Err("JIT allocation size must be non-zero".to_string());
    }
    let page_size = checked_page_size()?;
    let alloc_size = round_up_to_page(size, page_size)
        .filter(|size| *size > 0)
        .ok_or_else(|| "JIT allocation size overflow".to_string())?;
    let ptr = crate::platform::alloc_pages(alloc_size);
    if ptr.is_null() {
        return Err("mmap failed for JIT page".to_string());
    }
    // Line audit LA-101: these pages are write-then-execute, never RWX.
    // mmap already delivers RW; the copy happens while writable, and the
    // transition to read-execute happens exactly once in JitCode::new or
    // JitMemoryManager::seal_executable after the code is fully written.
    // A memory-write primitive anywhere else in the process can no longer
    // overwrite live executable JIT pages.
    if let Err(error) = register_alloc(ptr, alloc_size) {
        unsafe { crate::platform::free_pages(ptr, alloc_size) };
        return Err(error);
    }
    Ok((ptr, alloc_size))
}

/// Legacy manager for callers that explicitly manage raw executable pointers.
pub struct JitMemoryManager {
    allocated_pages: Vec<(*mut u8, usize)>,
}

impl Default for JitMemoryManager {
    fn default() -> Self {
        Self::new()
    }
}

impl JitMemoryManager {
    pub fn new() -> Self {
        JitMemoryManager {
            allocated_pages: Vec::new(),
        }
    }

    pub fn allocate_executable(&mut self, size: usize) -> Result<*mut u8, String> {
        let (ptr, alloc_size) = allocate_executable(size)?;
        self.allocated_pages.push((ptr, alloc_size));
        Ok(ptr)
    }

    /// Seal a manager-owned allocation read-execute after the caller has
    /// finished writing code into it. LA-101: allocations start RW so the
    /// code copy can happen; execution requires this explicit transition.
    /// The pages are never writable and executable at the same time.
    pub fn seal_executable(&mut self, ptr: *mut u8) -> Result<(), String> {
        let Some(entry) = self.allocated_pages.iter().find(|entry| entry.0 == ptr) else {
            return Err("seal_executable: unknown manager pointer".to_string());
        };
        if unsafe { crate::platform::protect_pages(ptr, entry.1, PagePerm::ReadExec) }.is_err() {
            return Err("mprotect failed to seal pages as read-execute".to_string());
        }
        Ok(())
    }

    /// Restore a sealed allocation to writable so new code can be written.
    /// Write and execute permissions never coexist: this revokes execution
    /// entirely rather than adding write alongside it.
    pub fn unseal_executable(&mut self, ptr: *mut u8) -> Result<(), String> {
        let Some(entry) = self.allocated_pages.iter().find(|entry| entry.0 == ptr) else {
            return Err("unseal_executable: unknown manager pointer".to_string());
        };
        if unsafe { crate::platform::protect_pages(ptr, entry.1, PagePerm::ReadWrite) }.is_err() {
            return Err("mprotect failed to restore pages to writable".to_string());
        }
        Ok(())
    }

    /// Free a manager-owned allocation using its registered size.
    ///
    /// # Safety
    /// `ptr` must have been returned by this manager and must no longer be used.
    /// The legacy `size` argument is intentionally ignored.
    pub unsafe fn free_executable(&mut self, ptr: *mut u8, _size: usize) {
        let Some(index) = self.allocated_pages.iter().position(|entry| entry.0 == ptr) else {
            return;
        };
        let Some(registered_size) = lookup_alloc_size(ptr) else {
            return;
        };
        if self.allocated_pages[index].1 != registered_size {
            return;
        }
        self.allocated_pages.remove(index);
        let _ = unregister_alloc(ptr);
        // Sealed pages are read-execute; scrubbing requires write access.
        // The unmap destroys contents even if the transition fails.
        let _ = crate::platform::protect_pages(ptr, registered_size, PagePerm::ReadWrite);
        wipe_and_unmap(ptr, registered_size);
    }

    pub fn wipe_all(&mut self) {
        for (ptr, size) in self.allocated_pages.drain(..) {
            let _ = unregister_alloc(ptr);
            let _ = unsafe { crate::platform::protect_pages(ptr, size, PagePerm::ReadWrite) };
            wipe_and_unmap(ptr, size);
        }
    }
}

impl Drop for JitMemoryManager {
    fn drop(&mut self) {
        self.wipe_all();
    }
}

/// Owning executable allocation. Dropping it wipes and unmaps the allocation.
pub struct JitCode {
    ptr: *mut u8,
    alloc_size: usize,
}

impl JitCode {
    pub fn new(code: &[u8]) -> Result<Self, String> {
        let (ptr, alloc_size) = allocate_executable(code.len())?;
        unsafe {
            ptr::copy_nonoverlapping(code.as_ptr(), ptr, code.len());
        }
        #[cfg(target_arch = "x86_64")]
        unsafe {
            core::arch::asm!("mfence", options(nostack, nomem));
        }
        #[cfg(target_arch = "aarch64")]
        unsafe {
            core::arch::asm!("dmb sy", options(nostack, nomem));
        }
        // LA-101: write-then-execute — the code is complete, so the pages
        // become read-execute and never writable again while live.
        if unsafe { crate::platform::protect_pages(ptr, alloc_size, PagePerm::ReadExec) }.is_err() {
            let _ = unregister_alloc(ptr);
            unsafe { crate::platform::free_pages(ptr, alloc_size) };
            return Err("mprotect failed to seal JIT pages as read-execute".to_string());
        }
        Ok(Self { ptr, alloc_size })
    }

    pub fn as_ptr(&self) -> *mut u8 {
        self.ptr
    }

    /// Execute using the C ABI entry `fn(*const u64, usize) -> u64`.
    ///
    /// # Safety
    /// The allocation must contain valid executable code for the current CPU
    /// and that C ABI. Machine code is never validated by Rust.
    pub unsafe fn execute(&self, args: &[u64]) -> Result<u64, String> {
        execute_template(self.ptr, args, false)
    }

    /// Reclaim a pointer previously released with [`JitCode::into_raw`].
    ///
    /// # Safety
    /// The caller must be the sole owner of the registered allocation.
    pub unsafe fn from_raw(ptr: *mut u8) -> Result<Self, String> {
        let alloc_size =
            lookup_alloc_size(ptr).ok_or_else(|| "unknown JIT function pointer".to_string())?;
        Ok(Self { ptr, alloc_size })
    }

    /// Transfer cleanup responsibility to the caller.
    pub fn into_raw(self) -> *mut u8 {
        let this = std::mem::ManuallyDrop::new(self);
        this.ptr
    }
}

impl Drop for JitCode {
    fn drop(&mut self) {
        let _ = unregister_alloc(self.ptr);
        // The pages are read-execute while live; scrubbing requires write
        // access. If the transition fails the unmap still destroys the
        // contents — leakage is impossible through unmapped memory.
        let _ = unsafe {
            crate::platform::protect_pages(self.ptr, self.alloc_size, PagePerm::ReadWrite)
        };
        wipe_and_unmap(self.ptr, self.alloc_size);
    }
}

// Reference implementation of direct machine-code emission, retained for
// the future template-IR compiler; no production path uses it after LA-099.
#[allow(dead_code)]
fn template_machine_code(class_id: u32, runtime_values: &[u64]) -> Result<Vec<u8>, String> {
    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    {
        let extra = runtime_values
            .len()
            .checked_mul(13)
            .and_then(|n| n.checked_add(32))
            .ok_or_else(|| "JIT template code size overflow".to_string())?;
        let mut code = Vec::new();
        code.try_reserve(extra)
            .map_err(|_| "JIT template code allocation failed".to_string())?;

        // System V AMD64 C ABI: RDI = args pointer, RSI = arg count, RAX = result.
        code.extend_from_slice(&[0x48, 0x31, 0xC0]); // xor rax, rax
        code.push(0xB8); // mov eax, class_id (zero-extends into RAX)
        code.extend_from_slice(&class_id.to_le_bytes());
        for value in runtime_values {
            code.extend_from_slice(&[0x48, 0xBA]); // movabs rdx, imm64
            code.extend_from_slice(&value.to_le_bytes());
            code.extend_from_slice(&[0x48, 0x01, 0xD0]); // add rax, rdx
        }

        code.extend_from_slice(&[0x48, 0x85, 0xF6]); // test rsi, rsi
        let jump_zero = code.len();
        code.extend_from_slice(&[0x74, 0x00]); // jz done
        code.extend_from_slice(&[0x48, 0x31, 0xD2]); // xor rdx, rdx
        let loop_start = code.len();
        code.extend_from_slice(&[0x48, 0x8B, 0x0C, 0xD7]); // mov rcx, [rdi + rdx*8]
        code.extend_from_slice(&[0x48, 0x01, 0xC8]); // add rax, rcx
        code.extend_from_slice(&[0x48, 0xFF, 0xC2]); // inc rdx
        code.extend_from_slice(&[0x48, 0x39, 0xF2]); // cmp rdx, rsi
        let jump_loop = code.len();
        code.extend_from_slice(&[0x75, 0x00]); // jne loop
        let done = code.len();
        code.push(0xC3); // ret

        let zero_disp = i8::try_from(done as isize - (jump_zero + 2) as isize)
            .map_err(|_| "JIT template branch out of range".to_string())?;
        let loop_disp = i8::try_from(loop_start as isize - (jump_loop + 2) as isize)
            .map_err(|_| "JIT template branch out of range".to_string())?;
        code[jump_zero + 1] = zero_disp as u8;
        code[jump_loop + 1] = loop_disp as u8;
        Ok(code)
    }
    #[cfg(not(all(target_arch = "x86_64", not(target_os = "windows"))))]
    {
        let _ = class_id;
        let _ = runtime_values;
        Err("template JIT requires a non-Windows x86_64 System V host".to_string())
    }
}

pub fn specialize_template(
    encrypted_template: &[u8],
    template_key: &[u8; 32],
    runtime_values: &[u64],
) -> Result<JitCode, String> {
    specialize_template_with_class(encrypted_template, template_key, runtime_values, 0)
}

pub fn specialize_template_with_class(
    encrypted_template: &[u8],
    template_key: &[u8; 32],
    runtime_values: &[u64],
    class_id: u32,
) -> Result<JitCode, String> {
    let header_len = std::mem::size_of::<JitHeader>();
    if encrypted_template.len() < header_len {
        return Err("encrypted template too short".to_string());
    }
    let magic = u32::from_le_bytes([
        encrypted_template[0],
        encrypted_template[1],
        encrypted_template[2],
        encrypted_template[3],
    ]);
    if magic != JIT_MAGIC {
        return Err("invalid JIT template magic".to_string());
    }

    // The byte slice need not satisfy the header's 4-byte alignment.
    let header = unsafe { ptr::read_unaligned(encrypted_template.as_ptr() as *const JitHeader) };
    let payload = &encrypted_template[header_len..];
    // Line audit LA-100: the payload was "decrypted" with a repeating-key
    // XOR loop — known plaintext recovered key bytes directly and every
    // template reused the same keystream. The payload now uses the crate's
    // authenticated container: AES-256-CTR with a random per-message IV,
    // verified magic and digest before any plaintext is accepted. There is
    // no pre-existing producer for the XOR wire format (this path is the
    // only consumer), so correcting the format breaks no legitimate flow.
    let mut decrypted = crate::decrypt::decrypt_authenticated_blob(payload, template_key)
        .map_err(|e| format!("template payload authentication failed: {e}"))?;
    // Scrub the verified plaintext on every exit path. The Vec is never
    // resized below, so the buffer pointer stays valid for the guard.
    let decrypted_guard = unsafe { ScrubOnDrop::new(decrypted.as_mut_ptr(), decrypted.len()) };
    if header.template_ir_len as usize > decrypted.len() {
        return Err("template_ir_len exceeds decrypted payload".to_string());
    }

    // Line audit LA-099: the decrypted template was validated for length
    // and then IGNORED -- machine code came from a hardcoded argument-sum
    // generator, so every template with the right magic compiled to the
    // same function regardless of its actual content.  Correct template
    // execution requires compiling the template IR with its slot map, and
    // this runtime has no IR compiler.  Until one exists there is no
    // honest execution; fabricating template-independent code is semantic
    // corruption of exactly the class this artifact exists to prevent.
    let _ = (class_id, runtime_values, decrypted_guard);
    Err("specialize_template: runtime template-IR compilation is not \
         implemented; refusing to execute template-independent stand-in \
         code (LA-099)"
        .to_string())
}

/// Execute a registered raw JIT pointer.
///
/// # Safety
/// `func_ptr` must be the base of a live registered JIT allocation containing
/// valid code for `extern "C" fn(*const u64, usize) -> u64`. If `wipe_after`
/// is true, the caller transfers sole cleanup ownership to this function.
pub unsafe fn execute_template(
    func_ptr: *mut u8,
    args: &[u64],
    wipe_after: bool,
) -> Result<u64, String> {
    if func_ptr.is_null() {
        return Err("null function pointer".to_string());
    }
    let size =
        lookup_alloc_size(func_ptr).ok_or_else(|| "unknown JIT function pointer".to_string())?;
    let jit_fn: extern "C" fn(*const u64, usize) -> u64 = std::mem::transmute(func_ptr);
    let result = jit_fn(args.as_ptr(), args.len());

    if wipe_after {
        let registered_size = unregister_alloc(func_ptr)
            .ok_or_else(|| "JIT allocation disappeared during execution".to_string())?;
        if registered_size != size {
            return Err("JIT allocation size mismatch".to_string());
        }
        // LA-101: live JIT pages are read-execute; scrubbing requires
        // restoring write access first. Execution is already complete, so
        // revoking it is safe; the unmap destroys contents regardless.
        let _ = crate::platform::protect_pages(func_ptr, registered_size, PagePerm::ReadWrite);
        wipe_and_unmap(func_ptr, registered_size);
    }
    Ok(result)
}

/// Randomize register allocation inside a machine-code block, in place and
/// length-preserving, using a seed-deterministic permutation.
///
/// Correctness contract (conservative subset — see the implementation notes
/// above [`PERM_POOL`] for the full model):
///
/// * Rewriting happens only inside the maximal exactly-decodable
///   straight-line prefix that ends at a clean `ret` with no earlier
///   control transfer. Any other shape — undecodable bytes, VEX/EVEX,
///   branches, calls, fall-through — leaves the block unchanged.
/// * No instruction at or after the first control-transfer instruction is
///   ever rewritten.
/// * RSP and RBP are never in the permutation pool, neither as source nor
///   as target; RAX, RSI, RDI, RBX and R12-R15 are excluded too.
/// * Only exactly-decoded ModRM/SIB/opcode register fields are rewritten.
///   Immediates and displacements are never touched. REX bytes are never
///   added or removed, only their R/X/B bits are recomputed, so the rewrite
///   is length-preserving and byte-register semantics cannot change.
/// * Registers with implicit uses (shift-by-CL, mul/div RD:AX, cpuid, …),
///   entry-dependent values, or high-byte encodings are pinned.
///
/// The permutation is a deterministic function of `seed` and the block
/// contents: same seed and same input bytes always produce the same output.
pub fn randomize_register_allocation(block: &mut [u8], seed: u64) {
    let region = scan_region(block);
    let Some(perm) = plan_permutation(&region, seed) else {
        return;
    };
    // Snapshot the decode metadata before mutating: positions are stable
    // because the rewrite never changes any instruction length.
    let insns = region.insns.clone();
    for insn in &insns {
        rewrite_instruction(block, insn, &perm.map);
    }
}

/// Insert diverse functional NOP sequences at safe positions.
///
/// Safety model:
///
/// * Offset zero is universally safe: every original byte shifts by the
///   same amount, so all relative displacements inside the block are
///   preserved exactly. This is always one of the candidate positions.
/// * Interior instruction boundaries are safe only when the block is a
///   fully-decodable straight-line prefix closed by a clean `ret` with no
///   RIP-relative operands: then no relative branch or position-dependent
///   reference can cross the insertion point (any bytes after the ret are
///   unreachable, so they cannot observe the shift either). Interior
///   positions are the exactly-decoded boundaries of that prefix, and the
///   position list is recomputed after every insertion.
/// * In every other shape — undecodable tail, branches, RIP-relative
///   operands — interior insertion cannot be proven safe, so insertion
///   falls back to prepending at offset zero only.
pub fn insert_functional_nops(block: &mut Vec<u8>, count: usize, seed: u64) {
    let nop_templates: &[&[u8]] = &[
        b"\x90",
        b"\x66\x90",
        b"\x0f\x1f\x00",
        b"\x0f\x1f\x40\x00",
        b"\x0f\x1f\x44\x00\x00",
        b"\x66\x0f\x1f\x44\x00\x00",
        b"\x0f\x1f\x80\x00\x00\x00\x00",
        b"\x0f\x1f\x84\x00\x00\x00\x00\x00",
        b"\x66\x0f\x1f\x84\x00\x00\x00\x00\x00",
        b"\x48\x89\xff",
        b"\x48\x89\xc0",
        b"\x48\x89\xdb",
        b"\x48\x89\xc9",
        b"\x48\x89\xd2",
        b"\x48\x89\xf6",
        b"\x48\x89\xed",
        b"\x48\x8d\x00",
        b"\x48\x87\xc0",
        b"\x48\x87\xdb",
        b"\x48\x87\xc9",
        b"\x48\x87\xd2",
        b"\x48\x87\xf6",
        b"\x48\x87\xff",
    ];

    let mut rng = seed;
    for _ in 0..count {
        if block.is_empty() {
            break;
        }
        // Recompute safe insertion positions after every insertion: each
        // splice shifts every later byte offset.
        let positions = safe_nop_positions(block);
        if positions.is_empty() {
            break;
        }
        let pos_idx = (rng as usize) % positions.len();
        rng = rng
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let tmpl_idx = (rng as usize) % nop_templates.len();
        rng = rng
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let position = positions[pos_idx];
        let nop_bytes = nop_templates[tmpl_idx];
        block.splice(position..position, nop_bytes.iter().cloned());
        if block.len() > 65536 {
            break;
        }
    }
}

/// Candidate byte offsets where a NOP may be inserted without corrupting
/// the block. See the safety model on [`insert_functional_nops`].
fn safe_nop_positions(block: &[u8]) -> Vec<usize> {
    let region = scan_region(block);
    if !region.closed_by_ret || region.has_rip_rel {
        // Only offset zero is universally displacement-preserving.
        return vec![0];
    }
    // Every instruction boundary in the ret-closed prefix, plus the
    // position of the ret itself. Offset zero is included here as well.
    let mut positions: Vec<usize> = region.insns.iter().map(|insn| insn.start).collect();
    positions.push(region.end);
    positions
}

/// Apply polymorphic transformations to a PLAINTEXT block and return an
/// owning executable allocation that wipes and unmaps itself on drop.
///
/// Line audit LA-098: this function used to xor-decrypt its input, but its
/// only caller (decrypt_and_jit) had already AES-CTR-decrypted the block --
/// the plaintext was "decrypted" a second time into garbage and the garbage
/// was executed.  Decryption happens exactly once, in the caller, with the
/// real cipher; this function transforms plaintext.
pub fn polymorphic_jit_compile(
    plaintext_block: &[u8],
    key: &[u8; 32],
    seed: u64,
) -> Result<JitCode, String> {
    let _ = key; // transformations are seeded, not keyed; plaintext input
    let mut decrypted = plaintext_block.to_vec();
    let decrypted_guard = unsafe { ScrubOnDrop::new(decrypted.as_mut_ptr(), decrypted.len()) };
    randomize_register_allocation(&mut decrypted, seed);

    let mut block_vec = decrypted.to_vec();
    let nop_count = ((seed as usize) % 8) + 2;
    insert_functional_nops(&mut block_vec, nop_count, seed.wrapping_add(1));
    let block_guard = unsafe { ScrubOnDrop::new(block_vec.as_mut_ptr(), block_vec.len()) };

    let code = JitCode::new(&block_vec)?;
    drop(block_guard);
    drop(decrypted_guard);
    Ok(code)
}

// ==========================================================================
// Exact x86-64 instruction decoder
// ==========================================================================

#[allow(dead_code)] // the decoder is a complete exact model; some metadata
                     // is documentation-grade even when not read in production
mod x86 {
    // Exact x86-64 instruction-length decoder.
    //
    // This is a Rust port of the audited hand decoder in `irgen/microjit.py`.
    // It is deliberately small, but it is exact for every instruction it
    // accepts: legacy/REX prefixes, primary/0F/0F38/0F3A opcode maps, ModRM,
    // SIB, displacement, immediates, group immediates (F6/F7), and the 15-byte
    // architectural limit. Unsupported, invalid, truncated, VEX, or EVEX
    // encodings return `None` rather than a guessed length, so callers fail
    // closed instead of splitting instructions.
    //
    // Everything the decoder refuses must be treated as opaque by consumers:
    // decoding stops at the first refusal and no byte at or past that point
    // may be rewritten.

    /// One exactly-decoded x86-64 instruction.
    #[derive(Debug, Clone, Copy, PartialEq, Eq)]
    pub struct Insn {
        /// Total instruction length in bytes (1..=15).
        pub length: usize,
        /// Absolute offset of the instruction start within the decoded slice.
        pub start: usize,
        /// Absolute offset of the first opcode byte (after prefixes).
        pub opcode_pos: usize,
        /// Opcode map: 0 = primary, 0x0F = two-byte, 0x0F38 / 0x0F3A escapes.
        pub map: u16,
        /// Final opcode byte within its map.
        pub opcode: u8,
        /// REX prefix byte in effect (0 when absent or inert).
        pub rex: u8,
        /// Absolute offset of the REX byte, or -1 when absent/inert.
        pub rex_pos: i64,
        /// True when a 0x66 operand-size prefix is present.
        pub operand_16: bool,
        /// True when a 0x67 address-size prefix is present.
        pub address_32: bool,
        /// True when the instruction has a ModRM byte.
        pub has_modrm: bool,
        /// Absolute offset of the ModRM byte, or -1.
        pub modrm_pos: i64,
        /// ModRM byte value.
        pub modrm: u8,
        /// Absolute offset of the SIB byte, or -1.
        pub sib_pos: i64,
        /// SIB byte value.
        pub sib: u8,
        /// Absolute offset of the displacement, or -1.
        pub disp_offset: i64,
        /// Displacement size in bytes (0, 1, or 4).
        pub disp_size: usize,
        /// Absolute offset of the immediate, or -1.
        pub imm_offset: i64,
        /// Immediate size in bytes.
        pub imm_size: usize,
    }

    impl Insn {
        /// ModRM reg field (low 3 bits; extend with REX.R when it is a register).
        pub fn modrm_reg(&self) -> u8 {
            (self.modrm >> 3) & 7
        }

        /// ModRM mod bits.
        pub fn modrm_mod(&self) -> u8 {
            self.modrm >> 6
        }

        /// ModRM rm field (low 3 bits).
        pub fn modrm_rm(&self) -> u8 {
            self.modrm & 7
        }

        /// True when the effective REX byte is present in the encoding.
        pub fn has_rex(&self) -> bool {
            self.rex_pos >= 0
        }

        pub fn rex_w(&self) -> bool {
            self.rex & 0x08 != 0
        }
        pub fn rex_r(&self) -> bool {
            self.rex & 0x04 != 0
        }
        pub fn rex_x(&self) -> bool {
            self.rex & 0x02 != 0
        }
        pub fn rex_b(&self) -> bool {
            self.rex & 0x01 != 0
        }
    }

    fn is_legacy_prefix(b: u8) -> bool {
        matches!(
            b,
            0x66 | 0x67 | 0xF0 | 0xF2 | 0xF3 | 0x2E | 0x36 | 0x3E | 0x26 | 0x64 | 0x65
        )
    }

    fn is_rex_prefix(b: u8) -> bool {
        (b & 0xF0) == 0x40
    }

    /// Opcodes in the primary x86-64 map that have a ModRM byte.
    fn one_byte_has_modrm(op: u8) -> bool {
        // Integer ALU register/memory forms (the accumulator-immediate forms
        // at +4/+5 do not have ModRM).
        for base in [0x00u8, 0x08, 0x10, 0x18, 0x20, 0x28, 0x30, 0x38] {
            if op >= base && op < base + 4 {
                return true;
            }
        }
        matches!(
            op,
            0x63 | 0x69 | 0x6B
                | 0x80 | 0x81 | 0x83
                | 0x84 | 0x85 | 0x86 | 0x87
                | 0x88 | 0x89 | 0x8A | 0x8B | 0x8C | 0x8D | 0x8E | 0x8F
                | 0xC0 | 0xC1 | 0xC6 | 0xC7
                | 0xD0 | 0xD1 | 0xD2 | 0xD3
                | 0xD8 | 0xD9 | 0xDA | 0xDB | 0xDC | 0xDD | 0xDE | 0xDF
                | 0xF6 | 0xF7 | 0xFE | 0xFF
        )
    }

    /// Valid no-ModRM primary-map instructions this decoder accepts. Opcodes
    /// that are invalid in 64-bit mode (pusha/popa, most segment pushes, BOUND,
    /// LES/LDS aliases of VEX, INTO, etc.) are deliberately absent.
    fn one_byte_no_modrm(op: u8) -> bool {
        if (0x50..0x60).contains(&op)            // push/pop r64
            || (0x70..0x80).contains(&op)        // Jcc rel8
            || (0x90..0x98).contains(&op)        // nop / xchg rAX,rAX
            || (0xA0..0xB0).contains(&op)        // moffs/string/test/imm8 ops
            || (0xB0..0xC0).contains(&op)        // mov r*,imm*
            || (0xE0..0xEA).contains(&op)
        // loop/jrcxz/in/out/call/jmp
        {
            return true;
        }
        matches!(
            op,
            0x04 | 0x05 | 0x0C | 0x0D | 0x14 | 0x15 | 0x1C | 0x1D
                | 0x24 | 0x25 | 0x2C | 0x2D | 0x34 | 0x35 | 0x3C | 0x3D
                | 0x68 | 0x6A | 0x98 | 0x99 | 0x9B | 0x9C | 0x9D | 0x9E | 0x9F
                | 0xC2 | 0xC3 | 0xC8 | 0xC9 | 0xCA | 0xCB | 0xCC | 0xCD | 0xCF
                | 0xD7 | 0xEB | 0xF1 | 0xF4 | 0xF5
                | 0xF8 | 0xF9 | 0xFA | 0xFB | 0xFC | 0xFD
        )
    }

    fn two_byte_no_modrm(op: u8) -> bool {
        if matches!(
            op,
            0x05 | 0x07 | 0x0B | 0x31 | 0x32 | 0x33 | 0x34 | 0x35 | 0x37 | 0x77 | 0xA0 | 0xA1 | 0xA2
                | 0xA8 | 0xA9
        ) {
            return true;
        }
        (0x80..0x90).contains(&op) // Jcc rel16/rel32
            || (0xC8..0xD0).contains(&op) // bswap r32/r64
    }

    /// Conservative ModRM table for the 0F map.
    fn two_byte_has_modrm(op: u8) -> bool {
        if matches!(
            op,
            0x00 | 0x01 | 0x02 | 0x03 | 0x0D
                | 0xA3 | 0xA4 | 0xA5 | 0xAB | 0xAC | 0xAD | 0xAE | 0xAF
                | 0xB0 | 0xB1 | 0xB3 | 0xB6 | 0xB7 | 0xBA | 0xBB | 0xBC | 0xBD | 0xBE | 0xBF
                | 0xC0 | 0xC1 | 0xC2 | 0xC3 | 0xC4 | 0xC5 | 0xC6 | 0xC7
        ) {
            return true;
        }
        (0x10..=0x24).contains(&op)
            || op == 0x26
            || (0x28..=0x2F).contains(&op)
            || (0x40..=0x56).contains(&op)
            || (0x58..=0x6F).contains(&op)
            || (0x70..=0x76).contains(&op)
            || (0x78..=0x7F).contains(&op)
            || (0x90..=0x9F).contains(&op)
            || (0xD0..=0xFF).contains(&op)
    }

    #[derive(PartialEq, Clone, Copy, Debug)]
    enum ImmKind {
        Imm8,
        ImmZ,
        ImmV,
        Imm16,
        Imm16Plus8,
        Moffs,
        Group8,
        GroupZ,
    }

    /// Decode one x86-64 instruction boundary conservatively.
    ///
    /// Returns `None` for unsupported, invalid, truncated, VEX, or EVEX
    /// encodings. Callers must treat `None` as a refusal boundary, never as a
    /// one-byte instruction.
    pub fn decode(code: &[u8], offset: usize) -> Option<Insn> {
        if offset >= code.len() {
            return None;
        }

        let start = offset;
        let mut pos = offset;
        let mut rex: u8 = 0;
        let mut rex_pos: i64 = -1;
        let mut last_legacy_pos: i64 = -1;
        let mut operand_16 = false;
        let mut address_32 = false;

        while pos < code.len() {
            let b = code[pos];
            if is_legacy_prefix(b) {
                if b == 0x66 {
                    operand_16 = true;
                } else if b == 0x67 {
                    address_32 = true;
                }
                last_legacy_pos = pos as i64;
                pos += 1;
            } else if is_rex_prefix(b) {
                rex = b;
                rex_pos = pos as i64;
                pos += 1;
            } else {
                break;
            }
            if pos - start > 15 {
                return None;
            }
        }

        // In valid x86-64 a REX prefix must be the byte immediately before the
        // opcode. A legacy prefix after a REX makes that REX inert.
        if rex_pos >= 0 && last_legacy_pos > rex_pos {
            rex = 0;
            rex_pos = -1;
        }

        if pos >= code.len() {
            return None;
        }
        let opcode_pos = pos;
        let first = code[pos];

        // In 64-bit mode these bytes are VEX/EVEX prefixes or invalid opcodes;
        // this hand decoder does not model either opcode space.
        if matches!(first, 0x62 | 0xC4 | 0xC5) {
            return None;
        }

        pos += 1;
        let mut map_id: u16 = 0;
        let mut opcode = first;
        if first == 0x0F {
            if pos >= code.len() {
                return None;
            }
            opcode = code[pos];
            pos += 1;
            map_id = 0x0F;
            if opcode == 0x38 || opcode == 0x3A {
                if pos >= code.len() {
                    return None;
                }
                map_id = 0x0F00 | opcode as u16;
                opcode = code[pos];
                pos += 1;
            }
        }

        let mut has_modrm = false;
        let mut imm_kind: Option<ImmKind> = None;
        let rex_w = rex & 0x08 != 0;
        let zsize = if operand_16 { 2usize } else { 4usize };

        if map_id == 0 {
            if one_byte_has_modrm(opcode) {
                has_modrm = true;
                if opcode == 0x69 {
                    imm_kind = Some(ImmKind::ImmZ);
                } else if matches!(opcode, 0x6B | 0x80 | 0x83 | 0xC0 | 0xC1 | 0xC6) {
                    imm_kind = Some(ImmKind::Imm8);
                } else if matches!(opcode, 0x81 | 0xC7) {
                    imm_kind = Some(ImmKind::ImmZ);
                } else if opcode == 0xF6 {
                    imm_kind = Some(ImmKind::Group8);
                } else if opcode == 0xF7 {
                    imm_kind = Some(ImmKind::GroupZ);
                }
            } else if !one_byte_no_modrm(opcode) {
                return None;
            }

            if matches!(
                opcode,
                0x04 | 0x0C | 0x14 | 0x1C | 0x24 | 0x2C | 0x34 | 0x3C | 0xA8
            ) {
                imm_kind = Some(ImmKind::Imm8);
            } else if matches!(
                opcode,
                0x05 | 0x0D | 0x15 | 0x1D | 0x25 | 0x2D | 0x35 | 0x3D | 0x68 | 0xA9 | 0xE8 | 0xE9
            ) {
                imm_kind = Some(ImmKind::ImmZ);
            } else if opcode == 0x6A
                || (0x70..=0x7F).contains(&opcode)
                || (0xE0..=0xE7).contains(&opcode)
                || (0xB0..=0xB7).contains(&opcode)
                || matches!(opcode, 0xEB | 0xCD)
            {
                imm_kind = Some(ImmKind::Imm8);
            } else if (0xB8..=0xBF).contains(&opcode) {
                imm_kind = Some(ImmKind::ImmV);
            } else if matches!(opcode, 0xC2 | 0xCA) {
                imm_kind = Some(ImmKind::Imm16);
            } else if opcode == 0xC8 {
                imm_kind = Some(ImmKind::Imm16Plus8);
            } else if (0xA0..=0xA3).contains(&opcode) {
                imm_kind = Some(ImmKind::Moffs);
            }
        } else if map_id == 0x0F {
            if two_byte_no_modrm(opcode) {
                if (0x80..=0x8F).contains(&opcode) {
                    imm_kind = Some(ImmKind::ImmZ);
                }
            } else if two_byte_has_modrm(opcode) {
                has_modrm = true;
                if matches!(
                    opcode,
                    0x70 | 0x71 | 0x72 | 0x73 | 0xA4 | 0xAC | 0xBA | 0xC2 | 0xC4 | 0xC5 | 0xC6
                ) {
                    imm_kind = Some(ImmKind::Imm8);
                }
            } else {
                return None;
            }
        } else if map_id == 0x0F38 {
            // Every defined opcode in the 0F38 map uses ModRM and has no
            // immediate. Reserved encodings are still length-decodable; unknown
            // opcode spaces (VEX/EVEX) are rejected above.
            has_modrm = true;
        } else if map_id == 0x0F3A {
            // Defined 0F3A opcodes use ModRM and end with an imm8.
            has_modrm = true;
            imm_kind = Some(ImmKind::Imm8);
        } else {
            return None;
        }

        let mut modrm_pos: i64 = -1;
        let mut sib_pos: i64 = -1;
        let mut disp_offset: i64 = -1;
        let mut disp_size = 0usize;
        let mut modrm: u8 = 0;
        let mut sib: u8 = 0;
        let mut modrm_reg: Option<u8> = None;

        if has_modrm {
            if pos >= code.len() {
                return None;
            }
            modrm_pos = pos as i64;
            modrm = code[pos];
            modrm_reg = Some((modrm >> 3) & 7);
            pos += 1;
            let mod_bits = modrm >> 6;
            let rm = modrm & 7;
            if mod_bits != 3 && rm == 4 {
                if pos >= code.len() {
                    return None;
                }
                sib_pos = pos as i64;
                sib = code[pos];
                pos += 1;
            }
            if mod_bits == 1 {
                disp_size = 1;
            } else if mod_bits == 2
                || (mod_bits == 0 && (rm == 5 || (rm == 4 && (sib & 7) == 5)))
            {
                disp_size = 4;
            }
            if disp_size != 0 {
                if pos + disp_size > code.len() {
                    return None;
                }
                disp_offset = pos as i64;
                pos += disp_size;
            }

            // Validate opcode-extension fields whose spare encodings are not
            // instructions at all. Otherwise random data can look decodable and
            // later rewriters would slice it at invented boundaries.
            if map_id == 0 {
                let reg = modrm_reg.unwrap_or(0);
                if matches!(opcode, 0x8F | 0xC6 | 0xC7) && reg != 0 {
                    return None;
                }
                if opcode == 0xFE && reg != 0 && reg != 1 {
                    return None;
                }
                if opcode == 0xFF && reg == 7 {
                    return None;
                }
            } else if map_id == 0x0F {
                let reg = modrm_reg.unwrap_or(0);
                let mod_bits = modrm >> 6;
                if opcode == 0xBA && reg < 4 {
                    return None;
                }
                if (0x71..=0x73).contains(&opcode) && matches!(reg, 0..=1) {
                    return None;
                }
                if opcode == 0xC3 && mod_bits == 3 {
                    // movnti is memory-only
                    return None;
                }
            }
        }

        let mut imm_size = 0usize;
        match imm_kind {
            Some(ImmKind::Imm8) => imm_size = 1,
            Some(ImmKind::ImmZ) => imm_size = zsize,
            Some(ImmKind::ImmV) => imm_size = if rex_w { 8 } else { zsize },
            Some(ImmKind::Imm16) => imm_size = 2,
            Some(ImmKind::Imm16Plus8) => imm_size = 3,
            Some(ImmKind::Moffs) => imm_size = if address_32 { 4 } else { 8 },
            Some(ImmKind::Group8) => {
                imm_size = if matches!(modrm_reg, Some(0) | Some(1)) {
                    1
                } else {
                    0
                }
            }
            Some(ImmKind::GroupZ) => {
                imm_size = if matches!(modrm_reg, Some(0) | Some(1)) {
                    zsize
                } else {
                    0
                }
            }
            None => {}
        }

        let mut imm_offset: i64 = -1;
        if imm_size != 0 {
            if pos + imm_size > code.len() {
                return None;
            }
            imm_offset = pos as i64;
            pos += imm_size;
        }

        let length = pos - start;
        if length == 0 || length > 15 {
            return None;
        }
        Some(Insn {
            length,
            start,
            opcode_pos,
            map: map_id,
            opcode,
            rex,
            rex_pos,
            operand_16,
            address_32,
            has_modrm,
            modrm_pos,
            modrm,
            sib_pos,
            sib,
            disp_offset,
            disp_size,
            imm_offset,
            imm_size,
        })
    }

    /// Exact length of a supported x86-64 instruction at `offset`, or 0 for
    /// unknown, invalid, truncated, VEX, or EVEX encodings. Callers must treat
    /// 0 as a refusal boundary, never as a one-byte instruction.
    pub fn instruction_length(code: &[u8], offset: usize) -> usize {
        decode(code, offset).map_or(0, |insn| insn.length)
    }

    #[cfg(test)]
    mod tests {
        use super::*;

        /// Length vectors ported verbatim from
        /// `tests/test_compiler_correctness.py::test_microjit_instruction_lengths_are_exact`.
        #[test]
        fn instruction_lengths_are_exact() {
            let cases: &[(&str, usize)] = &[
                ("4883c001", 4),              // add rax, 1
                ("0501000000", 5),            // add eax, 1
                ("7402", 2),                  // je +2
                ("0f8401000000", 6),          // jz near +1
                ("0f94c0", 3),                // sete al
                ("48c7c001000000", 7),        // mov rax, 1 (C7 /0)
                ("48b80100000000000000", 10), // mov rax, imm64
                ("0f1f00", 3),                // multibyte nop
                ("488b0488", 4),              // mov rax, [rax+rcx*4]
                ("4050", 2),                  // bare REX 0x40 is a valid prefix
                ("c5f877", 0),                // VEX remains fail-closed
            ];
            for (hexcode, expected) in cases {
                let bytes = unhex(hexcode);
                assert_eq!(
                    instruction_length(&bytes, 0),
                    *expected,
                    "length of {hexcode}"
                );
            }
        }

        fn unhex(s: &str) -> Vec<u8> {
            (0..s.len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&s[i..i + 2], 16).expect("hex"))
                .collect()
        }

        #[test]
        fn f6_f7_group_immediates_depend_on_reg_field() {
            // F6 /0 (test r/m8, imm8) has a trailing immediate.
            assert_eq!(instruction_length(&unhex("f6c005"), 0), 3);
            // F6 /2 (not r/m8) has no immediate.
            assert_eq!(instruction_length(&unhex("f6d0"), 0), 2);
            // F7 /0 (test r/m32, imm32) has a 4-byte immediate.
            assert_eq!(instruction_length(&unhex("f7c001000000"), 0), 6);
            // F7 /6 (div) has no immediate; the trailing zero byte starts a new
            // instruction, so only the 2-byte div is measured.
            assert_eq!(instruction_length(&unhex("f7f0"), 0), 2);
            // 66 F7 /0: 16-bit operand immediate halves the immediate width.
            assert_eq!(instruction_length(&unhex("66f7c00100"), 0), 5);
        }

        #[test]
        fn rex_widens_mov_immediate_to_imm64() {
            // B8 without REX.W: imm32.
            assert_eq!(instruction_length(&unhex("b801000000"), 0), 5);
            // REX.W + B8: imm64.
            assert_eq!(instruction_length(&unhex("48b80100000000000000"), 0), 10);
            // 66 B8: imm16.
            assert_eq!(instruction_length(&unhex("66b80100"), 0), 4);
        }

        #[test]
        fn sib_and_displacement_widths() {
            // mod=01 rm=100: SIB + disp8.
            assert_eq!(instruction_length(&unhex("488b448800"), 0), 5);
            // mod=10 rm=100: SIB + disp32.
            assert_eq!(instruction_length(&unhex("488b848800000000"), 0), 8);
            // mod=00 rm=101: RIP-relative disp32.
            assert_eq!(instruction_length(&unhex("488b0500000000"), 0), 7);
            // mod=00 rm=100 with SIB base=101: disp32 despite mod=00.
            assert_eq!(instruction_length(&unhex("488b042500000000"), 0), 8);
            // mod=00 rm=100 with SIB base!=101: no displacement.
            assert_eq!(instruction_length(&unhex("488b0488"), 0), 4);
        }

        #[test]
        fn invalid_extension_encodings_refuse() {
            // C7 /1 is not an instruction.
            assert_eq!(instruction_length(&unhex("c7c801000000"), 0), 0);
            // 8F /1 is not an instruction.
            assert_eq!(instruction_length(&unhex("8fc8"), 0), 0);
            // FE /2 is not an instruction.
            assert_eq!(instruction_length(&unhex("fed0"), 0), 0);
            // FF /7 is not an instruction.
            assert_eq!(instruction_length(&unhex("fff8"), 0), 0);
            // 0F BA /3 with reg<4 is reserved.
            assert_eq!(instruction_length(&unhex("0fba18ff"), 0), 0);
            // 0F C3 with mod=11 is not movnti.
            assert_eq!(instruction_length(&unhex("0fc3c0"), 0), 0);
        }

        #[test]
        fn truncated_instructions_refuse() {
            // mov rax, imm64 needs 10 bytes; 5 is truncation, not length 5.
            assert_eq!(instruction_length(&unhex("48b8010000"), 0), 0);
            // disp32 cut short.
            assert_eq!(instruction_length(&unhex("488b0500"), 0), 0);
            // lone prefix.
            assert_eq!(instruction_length(&unhex("66"), 0), 0);
            // lone 0F.
            assert_eq!(instruction_length(&unhex("0f"), 0), 0);
            // lone REX.
            assert_eq!(instruction_length(&unhex("48"), 0), 0);
        }

        #[test]
        fn fifteen_byte_limit_enforced() {
            // 15 redundant prefixes + opcode: exactly 16 bytes, must refuse.
            let mut code = vec![0x66u8; 15];
            code.push(0x90);
            assert_eq!(instruction_length(&code, 0), 0);
            // 13 prefixes + REX + opcode = 15 bytes: accepted.
            let mut ok = vec![0x66u8; 13];
            ok.push(0x40);
            ok.push(0x90);
            assert_eq!(instruction_length(&ok, 0), 15);
        }

        #[test]
        fn vex_and_evex_fail_closed() {
            for first in [0x62u8, 0xC4, 0xC5] {
                assert_eq!(instruction_length(&[first, 0xC0, 0xC3], 0), 0);
            }
        }

        #[test]
        fn legacy_prefix_after_rex_makes_rex_inert() {
            // REX then 0x66: the REX is inert; decoded as 16-bit operand form.
            // bytes: 48 66 b8 01 00 -> mov ax, 1 (REX inert) length 5
            assert_eq!(instruction_length(&unhex("4866b80100"), 0), 5);
            let insn = decode(&unhex("4866b80100"), 0).expect("decodable");
            assert!(!insn.has_rex());
            assert!(insn.operand_16);
        }

        #[test]
        fn two_byte_map_immediates() {
            // 0F 70 (pshufw-style) has ModRM + imm8.
            assert_eq!(instruction_length(&unhex("0f70c000"), 0), 4);
            // 0F BA /4 (bt) has ModRM + imm8.
            assert_eq!(instruction_length(&unhex("0fbae001"), 0), 4);
            // 0F AF (imul) has ModRM, no immediate.
            assert_eq!(instruction_length(&unhex("0fafc1"), 0), 3);
            // 0F 84 jz rel32.
            assert_eq!(instruction_length(&unhex("0f8400000000"), 0), 6);
            // 0F C8 bswap rax-size register: no modrm.
            assert_eq!(instruction_length(&unhex("0fc8"), 0), 2);
        }

        #[test]
        fn threebyte_maps_decode() {
            // 0F 38 00 (pshufb-like): ModRM, no immediate.
            assert_eq!(instruction_length(&unhex("0f3800c1"), 0), 4);
            // 0F 3A 0F (palignr-like): ModRM + imm8.
            assert_eq!(instruction_length(&unhex("0f3a0fc100"), 0), 5);
        }

        #[test]
        fn moffs_width_depends_on_address_size() {
            // A0: mov al, [moffs64]
            assert_eq!(instruction_length(&unhex("a00000000000000000"), 0), 9);
            // 67 A0: moffs32
            assert_eq!(instruction_length(&unhex("67a000000000"), 0), 6);
        }

        #[test]
        fn decode_positions_are_absolute() {
            let code = unhex("905048c7c001000000");
            let insn = decode(&code, 2).expect("decodable at 2");
            assert_eq!(insn.start, 2);
            assert_eq!(insn.length, 7);
            assert_eq!(insn.modrm_pos, 4);
            assert_eq!(insn.imm_offset, 5);
            assert_eq!(insn.imm_size, 4);
        }
    }

}


// ============================================================================
// Correct register randomization on exactly-decoded machine code
// ----------------------------------------------------------------------------
//
// Correctness model (conservative subset — documented limits):
//
// * The block is an opaque blob of arbitrary provenance. The only contract
//   is the execution ABI used by `execute_template`:
//   `extern "C" fn(*const u64, usize) -> u64` — arguments arrive in
//   RDI/RSI, the result leaves in RAX, and RBX/RSP/RBP/R12-R15 are
//   callee-saved.
// * Instructions are rewritten ONLY inside the maximal exactly-decodable
//   straight-line prefix that ends at a clean `ret` (0xC3/0xC2) with no
//   earlier control transfer. Inside such a region every caller-saved
//   scratch register is provably dead at the boundary, so a consistent
//   permutation of the scratch pool is invisible outside the region.
//   Anything else — undecodable bytes, VEX/EVEX, branches, calls,
//   fall-through past the block end — makes the whole randomization a
//   no-op (fail closed). No instruction at or after the first
//   control-transfer instruction is ever rewritten.
// * Permutation pool: RCX, RDX, R8, R9, R10, R11 — the registers that are
//   caller-saved AND not argument registers AND not structural. RSP/RBP are
//   never in the pool, neither as source nor as target; RAX (the return
//   value channel), RBX/R12-R15 (callee-saved) and RSI/RDI (the argument
//   registers) are excluded categorically as well.
// * A pool register is additionally PINNED (forced to map to itself) when:
//   - it is implicitly used by an instruction in the region (shift by CL,
//     mul/div RD:AX pairs, cpuid, rdtsc/rdmsr/rdpmc, string ops, in/out DX,
//     shld/shrd by CL);
//   - its first access in the region is a read or a partial-width access
//     before any full-width write (then its value depends on entry state,
//     and renaming it would change behavior of even ill-formed blobs);
//   - it is accessed through a high-byte encoding (CH/DH without REX),
//     which has no consistent encoding under renaming.
// * Rewrites are length-preserving: REX bytes are never added or removed;
//   only their R/X/B bits are recomputed (W preserved). An operand in an
//   instruction without a REX byte may therefore only map to a target
//   below R8; permutations violating this are rejected by the solver.
//   Byte-register semantics never change because the presence or absence
//   of REX is invariant.
// * Non-GPR register fields (x87/MMX/XMM register operands, segment
//   registers, opcode-extension fields) are never rewritten; the pool
//   numbers have no meaning in those namespaces. Memory base/index
//   registers are GPRs and remain rewritable even then. NOP hints
//   (0F 18-1F) carry no semantic operand value and are left untouched.
// * If any instruction in the region has a GPR operand the analysis does
//   not model, the whole randomization fails closed rather than risking a
//   partially inconsistent rename.
// ============================================================================

const REG_RCX: u8 = 1;
const REG_RDX: u8 = 2;

/// Permutation pool: caller-saved, non-argument, non-structural registers.
/// RSP (4) and RBP (5) are never present, neither as source nor as target.
const PERM_POOL: [u8; 6] = [REG_RCX, REG_RDX, 8, 9, 10, 11];

fn bit(reg: u8) -> u16 {
    1u16 << reg
}

/// True when the instruction is a control-transfer instruction (or one
/// whose execution never falls through, such as UD2/HLT/INT). Decoding and
/// all rewriting stop at the first such instruction.
fn is_control_transfer(insn: &x86::Insn) -> bool {
    if insn.map == 0 {
        match insn.opcode {
            0x70..=0x7F => return true,        // jcc rel8
            0xE0..=0xE3 => return true,        // loopne/loope/loop/jrcxz
            0xE8 | 0xE9 | 0xEB => return true, // call/jmp rel
            0xC2 | 0xC3 | 0xCA | 0xCB => return true, // ret / retf
            0xCC | 0xCD | 0xCF => return true, // int / iret
            0xF4 => return true,               // hlt
            // FF /2,/3 indirect call; /4,/5 indirect jmp
            0xFF if (2..=5).contains(&insn.modrm_reg()) => return true,
            _ => {}
        }
    } else if insn.map == 0x0F {
        match insn.opcode {
            0x80..=0x8F => return true, // jcc rel16/32
            0x05 | 0x07 | 0x34 | 0x35 => return true, // syscall/sysret/sysenter/sysexit
            0x0B => return true,        // ud2: execution never falls through
            _ => {}
        }
    }
    false
}

fn is_clean_ret(insn: &x86::Insn) -> bool {
    insn.map == 0 && matches!(insn.opcode, 0xC2 | 0xC3)
}

/// The maximal exactly-decodable straight-line prefix of the block, ending
/// at the first control transfer, the first undecodable byte, or end of
/// block — whichever comes first.
struct Region {
    /// Exactly decoded instructions BEFORE the stopping point. The control
    /// transfer instruction itself (when present) is never included and is
    /// never rewritten.
    insns: Vec<x86::Insn>,
    /// Offset of the stopping point (control transfer / undecodable / end).
    end: usize,
    /// True when the region ends exactly at a clean near `ret` — the only
    /// closure under which permutation is provably invisible outside.
    closed_by_ret: bool,
    /// True when some instruction in the region uses RIP-relative
    /// addressing. Such regions must not admit interior NOP insertion,
    /// because shifting bytes can alter RIP-relative distances.
    has_rip_rel: bool,
}

fn scan_region(code: &[u8]) -> Region {
    let mut insns = Vec::new();
    let mut pos = 0usize;
    let mut closed_by_ret = false;
    let mut has_rip_rel = false;
    while pos < code.len() {
        let Some(insn) = x86::decode(code, pos) else {
            break;
        };
        if is_control_transfer(&insn) {
            closed_by_ret = is_clean_ret(&insn);
            break;
        }
        if insn.has_modrm && insn.modrm_mod() == 0 && insn.modrm_rm() == 5 {
            has_rip_rel = true;
        }
        insns.push(insn);
        pos += insn.length;
    }
    Region {
        insns,
        end: pos,
        closed_by_ret,
        has_rip_rel,
    }
}

/// Which operand-encoding slot of an instruction a register access uses.
/// The slot determines which byte/bits a rewrite edits and which REX bit
/// extends it.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Slot {
    /// ModRM.reg (extended by REX.R).
    ModrmReg,
    /// ModRM.rm as a register or memory base (extended by REX.B).
    ModrmRm,
    /// SIB base (extended by REX.B).
    SibBase,
    /// SIB index (extended by REX.X).
    SibIndex,
    /// Register embedded in the opcode byte low bits (extended by REX.B).
    OpcodeEmbedded,
}

/// One general-purpose-register access by an instruction. Non-GPR operands
/// (x87/MMX/XMM/segment/opcode-extension fields) never produce accesses.
#[derive(Clone, Copy, Debug)]
struct Access {
    /// Full register number 0-15 in GPR namespace. For high-byte encodings
    /// this is the parent register of AH/CH/DH/BH (RAX/RCX/RDX/RBX).
    reg: u8,
    slot: Slot,
    /// True when the access reads the register value (any width).
    reads: bool,
    /// True when the access overwrites the full register (32/64-bit writes
    /// zero-extend; 8/16-bit writes never count as full).
    writes_full: bool,
    /// True when the access uses a high-byte encoding (AH/CH/DH/BH), which
    /// only exists in byte context without a REX prefix.
    high_byte: bool,
}

#[derive(Clone, Copy, PartialEq, Eq)]
enum Role {
    /// No data access through this slot.
    Na,
    /// Read-only.
    R,
    /// Write-only.
    W,
    /// Read-modify-write.
    Rw,
}

/// True when the ModRM reg field of this instruction is a general-purpose
/// register operand (not an opcode extension, segment register, or
/// x87/MMX/XMM register).
fn modrm_reg_is_gpr(insn: &x86::Insn) -> bool {
    if !insn.has_modrm {
        return false;
    }
    if insn.map == 0 {
        if (0xD8..=0xDF).contains(&insn.opcode) {
            return false; // x87: opcode extension / no GPR
        }
        if matches!(insn.opcode, 0x8C | 0x8E) {
            return false; // segment register namespace
        }
        // Opcode-extension groups: the reg field encodes extra opcode bits.
        return !matches!(
            insn.opcode,
            0x80 | 0x81 | 0x83 | 0x8F
                | 0xC0 | 0xC1 | 0xC6 | 0xC7
                | 0xD0 | 0xD1 | 0xD2 | 0xD3
                | 0xF6 | 0xF7 | 0xFE | 0xFF
        );
    }
    if insn.map == 0x0F {
        // Whitelist of 0F-map instructions whose reg field is a GPR.
        return matches!(
            insn.opcode,
            0x40..=0x4F // cmovcc
            | 0xA3 | 0xA4 | 0xA5 | 0xAB | 0xAC | 0xAD // bt/bts/shld/shrd
            | 0xAF // imul
            | 0xB0 | 0xB1 // cmpxchg
            | 0xB3 | 0xBB | 0xBC | 0xBD // btr/btc/bsf/bsr
            | 0xB6 | 0xB7 | 0xBE | 0xBF // movzx/movsx
            | 0xC0 | 0xC1 // xadd
            | 0xC3 // movnti
        );
    }
    false
}

/// True when ModRM.rm with mod=11b denotes a general-purpose register for
/// this instruction (same namespace analysis as [`modrm_reg_is_gpr`]).
fn modrm_rm_is_gpr_when_mod3(insn: &x86::Insn) -> bool {
    if !insn.has_modrm {
        return false;
    }
    if insn.map == 0 {
        if (0xD8..=0xDF).contains(&insn.opcode) {
            return false; // x87 stack register ST(i), not a GPR
        }
        return true;
    }
    if insn.map == 0x0F {
        return matches!(
            insn.opcode,
            0x40..=0x4F
            | 0x90..=0x9F // setcc byte destination
            | 0xA3 | 0xA4 | 0xA5 | 0xAB | 0xAC | 0xAD
            | 0xAF
            | 0xB0 | 0xB1
            | 0xB3 | 0xBA | 0xBB | 0xBC | 0xBD
            | 0xB6 | 0xB7 | 0xBE | 0xBF
            | 0xC0 | 0xC1
        );
    }
    false
}

/// True when the primary-map opcode operates on byte operands for its
/// ModRM data slots.
fn primary_byte_operand(opcode: u8) -> bool {
    matches!(
        opcode,
        0x00 | 0x02 | 0x08 | 0x0A | 0x10 | 0x12 | 0x18 | 0x1A | 0x20 | 0x22 | 0x28 | 0x2A | 0x30
            | 0x32 | 0x38 | 0x3A | 0x80 | 0x84 | 0x86 | 0x88 | 0x8A | 0xC0 | 0xC6 | 0xD0 | 0xD2
            | 0xF6 | 0xFE
    )
}

/// Data-access roles of the ModRM reg/rm slots. The rm role applies only
/// when mod=11b (register-direct); memory forms access no register through
/// the rm data slot.
fn data_roles(insn: &x86::Insn) -> (Role, Role) {
    let op = insn.opcode;
    if insn.map == 0 {
        // ALU families: base + 0..3 for bases 00,08,10,18,20,28,30,38.
        for base in [0x00u8, 0x08, 0x10, 0x18, 0x20, 0x28, 0x30, 0x38] {
            if op >= base && op < base + 4 {
                if base == 0x38 {
                    return (Role::R, Role::R); // cmp: pure reads
                }
                if op & 2 != 0 {
                    return (Role::Rw, Role::R); // op reg, r/m
                }
                return (Role::R, Role::Rw); // op r/m, reg
            }
        }
        return match op {
            0x84 | 0x85 => (Role::R, Role::R), // test
            0x86 | 0x87 => (Role::Rw, Role::Rw), // xchg
            0x88 | 0x89 => (Role::R, Role::W),   // mov r/m, reg
            0x8A | 0x8B => (Role::W, Role::R),   // mov reg, r/m
            0x8C => (Role::Na, Role::W),         // mov r/m, sreg
            0x8E => (Role::Na, Role::R),         // mov sreg, r/m
            0x8D => (Role::W, Role::R),          // lea
            0x8F => (Role::Na, Role::W),         // pop r/m
            0x63 => (Role::W, Role::R),          // movsxd
            0x69 | 0x6B => (Role::W, Role::R),   // imul reg, r/m, imm
            0x80 | 0x81 | 0x83 => {
                if insn.modrm_reg() == 7 {
                    (Role::Na, Role::R) // cmp r/m, imm
                } else {
                    (Role::Na, Role::Rw) // alu r/m, imm
                }
            }
            0xC0 | 0xC1 | 0xD0 | 0xD1 | 0xD2 | 0xD3 => (Role::Na, Role::Rw), // shifts
            0xC6 | 0xC7 => (Role::Na, Role::W), // mov r/m, imm
            0xF6 | 0xF7 => match insn.modrm_reg() {
                0 | 1 => (Role::Na, Role::R),  // test
                2 | 3 => (Role::Na, Role::Rw), // not/neg
                _ => (Role::Na, Role::R),      // mul/imul/div/idiv read operand
            },
            0xFE => (Role::Na, Role::Rw), // inc/dec r/m8
            0xFF => match insn.modrm_reg() {
                0 | 1 => (Role::Na, Role::Rw), // inc/dec
                6 => (Role::Na, Role::R),      // push r/m
                _ => (Role::Na, Role::Rw),
            },
            _ => (Role::Na, Role::Na),
        };
    }
    if insn.map == 0x0F {
        if (0x40..=0x4F).contains(&op) {
            return (Role::Rw, Role::R); // cmovcc reads its destination
        }
        if (0x90..=0x9F).contains(&op) {
            return (Role::Na, Role::W); // setcc byte destination
        }
        return match op {
            0xA3 => (Role::R, Role::R),          // bt
            0xAB | 0xB3 | 0xBB => (Role::R, Role::Rw), // bts/btr/btc
            0xBC | 0xBD => (Role::W, Role::R),   // bsf/bsr
            0xAF => (Role::Rw, Role::R),         // imul reg, r/m
            0xB0 | 0xB1 => (Role::R, Role::Rw),  // cmpxchg
            0xB6 | 0xB7 | 0xBE | 0xBF => (Role::W, Role::R), // movzx/movsx
            0xC0 | 0xC1 => (Role::Rw, Role::Rw), // xadd
            0xC3 => (Role::R, Role::Na),         // movnti (memory-only)
            0xA4 | 0xA5 | 0xAC | 0xAD => (Role::R, Role::Rw), // shld/shrd
            0xBA => (Role::Na, Role::Rw),        // bt* group
            _ => (Role::Na, Role::Na),
        };
    }
    (Role::Na, Role::Na)
}

/// True when the rm-slot data operand is byte-sized for this instruction.
fn rm_operand_is_byte(insn: &x86::Insn) -> bool {
    if insn.map == 0 {
        return primary_byte_operand(insn.opcode);
    }
    if insn.map == 0x0F {
        return matches!(insn.opcode, 0xB0 | 0xC0)
            || (0x90..=0x9F).contains(&insn.opcode)
            || matches!(insn.opcode, 0xB6 | 0xBE);
    }
    false
}

/// True when the reg-slot data operand is byte-sized.
fn reg_operand_is_byte(insn: &x86::Insn) -> bool {
    if insn.map == 0 {
        return primary_byte_operand(insn.opcode);
    }
    if insn.map == 0x0F {
        return matches!(insn.opcode, 0xB0 | 0xC0);
    }
    false
}

/// Attribute a byte-context operand field to its architectural register.
/// Without REX, fields 4-7 are the high bytes AH/CH/DH/BH of
/// RAX/RCX/RDX/RBX — the parent shares the low two bits. With REX they are
/// SPL/BPL/SIL/DIL, attributed normally.
fn byte_field_register(raw_field: u8, extension: u8, has_rex: bool) -> (u8, bool) {
    if !has_rex && raw_field >= 4 {
        (raw_field & 3, true)
    } else {
        (raw_field + extension, false)
    }
}

/// Extract every GPR-namespace register access of the instruction, with
/// read/write roles. This is the single source of truth for both the
/// constraint analysis and the rewriting pass.
fn operand_accesses(insn: &x86::Insn) -> Vec<Access> {
    let mut out = Vec::new();
    let rex_r = if insn.rex_r() { 8u8 } else { 0 };
    let rex_x = if insn.rex_x() { 8u8 } else { 0 };
    let rex_b = if insn.rex_b() { 8u8 } else { 0 };

    // NOP hints (0F 18-1F, including the multi-byte NOP forms): operand
    // fields carry no semantic value at all — no access, and they are
    // never rewritten either.
    if insn.map == 0x0F && (0x18..=0x1F).contains(&insn.opcode) {
        return out;
    }

    // Opcode-embedded register operands (no ModRM).
    if !insn.has_modrm {
        let op = insn.opcode;
        if insn.map == 0 {
            if (0x50..=0x57).contains(&op) {
                out.push(Access {
                    reg: (op - 0x50) + rex_b,
                    slot: Slot::OpcodeEmbedded,
                    reads: true,
                    writes_full: false,
                    high_byte: false,
                });
                return out;
            }
            if (0x58..=0x5F).contains(&op) {
                out.push(Access {
                    reg: (op - 0x58) + rex_b,
                    slot: Slot::OpcodeEmbedded,
                    reads: false,
                    writes_full: true,
                    high_byte: false,
                });
                return out;
            }
            if (0x91..=0x97).contains(&op) {
                // xchg rAX, r: read-modify-write of the explicit operand.
                out.push(Access {
                    reg: (op - 0x90) + rex_b,
                    slot: Slot::OpcodeEmbedded,
                    reads: true,
                    writes_full: false,
                    high_byte: false,
                });
                return out;
            }
            if (0xB0..=0xB7).contains(&op) {
                // mov r8, imm8: partial write; byte-context attribution.
                let raw = op - 0xB0;
                let (reg, high_byte) = byte_field_register(raw, rex_b, insn.has_rex());
                out.push(Access {
                    reg,
                    slot: Slot::OpcodeEmbedded,
                    reads: false,
                    writes_full: false,
                    high_byte,
                });
                return out;
            }
            if (0xB8..=0xBF).contains(&op) {
                out.push(Access {
                    reg: (op - 0xB8) + rex_b,
                    slot: Slot::OpcodeEmbedded,
                    reads: false,
                    writes_full: !insn.operand_16,
                    high_byte: false,
                });
                return out;
            }
        } else if insn.map == 0x0F && (0xC8..=0xCF).contains(&op) {
            // bswap r: read-modify-write.
            out.push(Access {
                reg: (op - 0xC8) + rex_b,
                slot: Slot::OpcodeEmbedded,
                reads: true,
                writes_full: false,
                high_byte: false,
            });
        }
        return out;
    }

    // Memory-addressing registers: reads through the address.
    let mod_bits = insn.modrm_mod();
    let rm_low = insn.modrm_rm();
    if mod_bits != 3 {
        if rm_low == 4 {
            let sib = insn.sib;
            let base_low = sib & 7;
            let index_low = (sib >> 3) & 7;
            if !(mod_bits == 0 && base_low == 5) {
                out.push(Access {
                    reg: base_low + rex_b,
                    slot: Slot::SibBase,
                    reads: true,
                    writes_full: false,
                    high_byte: false,
                });
            }
            if index_low != 4 || insn.rex_x() {
                out.push(Access {
                    reg: index_low + rex_x,
                    slot: Slot::SibIndex,
                    reads: true,
                    writes_full: false,
                    high_byte: false,
                });
            }
        } else if !(mod_bits == 0 && rm_low == 5) {
            out.push(Access {
                reg: rm_low + rex_b,
                slot: Slot::ModrmRm,
                reads: true,
                writes_full: false,
                high_byte: false,
            });
        }
    }

    // Data operands.
    let (reg_role, rm_role) = data_roles(insn);
    if reg_role != Role::Na && modrm_reg_is_gpr(insn) {
        let byte_ctx = reg_operand_is_byte(insn);
        let raw = insn.modrm_reg();
        let (reg, high_byte) = if byte_ctx {
            byte_field_register(raw, rex_r, insn.has_rex())
        } else {
            (raw + rex_r, false)
        };
        out.push(Access {
            reg,
            slot: Slot::ModrmReg,
            reads: matches!(reg_role, Role::R | Role::Rw),
            writes_full: matches!(reg_role, Role::W) && !byte_ctx && !insn.operand_16,
            high_byte,
        });
    }
    if rm_role != Role::Na && mod_bits == 3 && modrm_rm_is_gpr_when_mod3(insn) {
        let byte_ctx = rm_operand_is_byte(insn);
        let (reg, high_byte) = if byte_ctx {
            byte_field_register(rm_low, rex_b, insn.has_rex())
        } else {
            (rm_low + rex_b, false)
        };
        out.push(Access {
            reg,
            slot: Slot::ModrmRm,
            reads: matches!(rm_role, Role::R | Role::Rw),
            writes_full: matches!(rm_role, Role::W) && !byte_ctx && !insn.operand_16,
            high_byte,
        });
    }
    out
}

/// Bitmask of pool registers that must be pinned because the instruction
/// uses them implicitly (hard-coded in the opcode semantics rather than
/// encoded in operand fields).
fn implicit_pool_pins(insn: &x86::Insn) -> u16 {
    let mut pins = 0u16;
    if insn.map == 0 {
        match insn.opcode {
            0x99 => pins |= bit(REG_RDX), // cwd/cdq/cqo writes DX:AX
            0xA4..=0xAF => pins |= bit(REG_RCX), // string ops (rep count)
            0xD2 | 0xD3 => pins |= bit(REG_RCX), // shift/rotate by CL
            // mul/imul/div/idiv write the DX:AX pair
            0xF6 | 0xF7 if insn.modrm_reg() >= 4 => pins |= bit(REG_RDX),
            0xEC..=0xEF => pins |= bit(REG_RDX), // in/out DX
            _ => {}
        }
    } else if insn.map == 0x0F {
        match insn.opcode {
            0x31 => pins |= bit(REG_RDX), // rdtsc
            0x32 | 0x33 => pins |= bit(REG_RCX) | bit(REG_RDX), // rdmsr/rdpmc
            0xA2 => pins |= bit(REG_RCX) | bit(REG_RDX), // cpuid
            0x01 => pins |= bit(REG_RCX) | bit(REG_RDX), // xgetbv & friends
            0xA5 | 0xAD => pins |= bit(REG_RCX),  // shld/shrd by CL
            _ => {}
        }
    }
    pins
}

/// True when the instruction is the register-clearing idiom
/// `xor reg, reg` / `sub reg, reg` at full operand width with mod=11b.
fn is_zeroing_idiom(insn: &x86::Insn) -> bool {
    if insn.map != 0 || !matches!(insn.opcode, 0x29 | 0x2B | 0x31 | 0x33) {
        return false;
    }
    if insn.modrm_mod() != 3 || insn.operand_16 {
        return false;
    }
    let rex_r = if insn.rex_r() { 8u8 } else { 0 };
    let rex_b = if insn.rex_b() { 8u8 } else { 0 };
    insn.modrm_reg() + rex_r == insn.modrm_rm() + rex_b
}

/// Completeness safety net: true when every GPR operand of this instruction
/// is modeled by [`data_roles`]. Otherwise a silent partial rename could
/// occur, so the whole randomization must fail closed.
fn instruction_fully_modeled(insn: &x86::Insn) -> bool {
    if !insn.has_modrm {
        return true;
    }
    let (reg_role, rm_role) = data_roles(insn);
    if modrm_reg_is_gpr(insn) && reg_role == Role::Na {
        return false;
    }
    if insn.modrm_mod() == 3 && modrm_rm_is_gpr_when_mod3(insn) && rm_role == Role::Na {
        return false;
    }
    true
}

/// The selected permutation as a full 16-entry lookup; identity outside
/// the pool. `active` is false when no constraint-satisfying non-identity
/// permutation exists.
struct Permutation {
    map: [u8; 16],
    active: bool,
}

fn identity_permutation() -> Permutation {
    let mut map = [0u8; 16];
    for (i, entry) in map.iter_mut().enumerate() {
        *entry = i as u8;
    }
    Permutation {
        map,
        active: false,
    }
}

fn factorial(n: usize) -> u64 {
    (1..=n as u64).product()
}

/// Unrank the lexicographic permutation of `n` elements at position `rank`
/// (factoradic number system). Deterministic by construction.
fn unrank_permutation(n: usize, mut rank: u64) -> Vec<usize> {
    let mut elements: Vec<usize> = (0..n).collect();
    let mut out = Vec::with_capacity(n);
    for i in (1..=n).rev() {
        let f = factorial(i - 1);
        let idx = ((rank / f) as usize).min(elements.len() - 1);
        rank %= f;
        out.push(elements.remove(idx));
    }
    out
}

/// Choose a seed-deterministic permutation of the unpinned pool registers
/// satisfying every encoding constraint. `used` marks the pool registers
/// the region actually accesses: at least one of those must move, or the
/// rewrite would be invisible busywork. Falls back to the identity
/// (inactive) when nothing non-trivial is possible.
fn select_permutation(pool: &[u8], used: u16, forbid_high: u16, seed: u64) -> Permutation {
    let m = pool.len();
    if m < 2 {
        return identity_permutation();
    }
    let total = factorial(m);
    // Disperse the seed first: raw small seeds otherwise cluster on the
    // same low lexicographic ranks and produce near-identical permutations.
    let mut z = seed
        .wrapping_add(0x9E37_79B9_7F4A_7C15)
        .wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
    z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
    z ^= z >> 31;
    let start = z % total;
    for step in 0..total {
        let rank = (start + step) % total;
        let order = unrank_permutation(m, rank);
        let mut ok = true;
        let mut any_used_moved = false;
        for (src_idx, &dst_idx) in order.iter().enumerate() {
            let target = pool[dst_idx];
            if target != pool[src_idx] && (used & bit(pool[src_idx])) != 0 {
                any_used_moved = true;
            }
            if target >= 8 && (forbid_high & bit(pool[src_idx])) != 0 {
                ok = false;
                break;
            }
        }
        if !ok || !any_used_moved {
            continue;
        }
        let mut map = [0u8; 16];
        for (i, entry) in map.iter_mut().enumerate() {
            *entry = i as u8;
        }
        for (src_idx, &dst_idx) in order.iter().enumerate() {
            map[pool[src_idx] as usize] = pool[dst_idx];
        }
        return Permutation { map, active: true };
    }
    identity_permutation()
}

/// Apply the permutation to one exactly-decoded instruction in place.
/// Length-preserving: only ModRM/SIB/opcode low bits and existing REX
/// R/X/B bits are edited. REX bytes are never added or removed; REX.W is
/// preserved verbatim.
fn rewrite_instruction(code: &mut [u8], insn: &x86::Insn, map: &[u8; 16]) {
    let accesses = operand_accesses(insn);
    let mut need_r = false;
    let mut need_x = false;
    let mut need_b = false;
    let mut clear_r = false;
    let mut clear_x = false;
    let mut clear_b = false;

    for access in &accesses {
        let new_reg = map[access.reg as usize];
        if new_reg == access.reg {
            continue;
        }
        // Defensive: a high-byte-encoded access must never be renamed.
        // The constraint solver pins those registers; if that ever failed,
        // skipping the rewrite of this operand is wrong too — so the solver
        // guarantee is asserted in tests, and production behavior stays
        // conservative by construction.
        debug_assert!(!access.high_byte);
        match access.slot {
            Slot::ModrmReg => {
                let pos = insn.modrm_pos as usize;
                code[pos] = (code[pos] & !(7 << 3)) | ((new_reg & 7) << 3);
                clear_r = true;
                if new_reg >= 8 {
                    need_r = true;
                }
            }
            Slot::ModrmRm => {
                let pos = insn.modrm_pos as usize;
                code[pos] = (code[pos] & !7) | (new_reg & 7);
                clear_b = true;
                if new_reg >= 8 {
                    need_b = true;
                }
            }
            Slot::SibBase => {
                let pos = insn.sib_pos as usize;
                code[pos] = (code[pos] & !7) | (new_reg & 7);
                clear_b = true;
                if new_reg >= 8 {
                    need_b = true;
                }
            }
            Slot::SibIndex => {
                let pos = insn.sib_pos as usize;
                code[pos] = (code[pos] & !(7 << 3)) | ((new_reg & 7) << 3);
                clear_x = true;
                if new_reg >= 8 {
                    need_x = true;
                }
            }
            Slot::OpcodeEmbedded => {
                // For two-byte opcodes the register-carrying opcode byte is
                // the byte after 0x0F; for primary opcodes it is the first.
                let pos = if insn.map == 0 {
                    insn.opcode_pos
                } else {
                    insn.opcode_pos + 1
                };
                code[pos] = (code[pos] & 0xF8) | (new_reg & 7);
                clear_b = true;
                if new_reg >= 8 {
                    need_b = true;
                }
            }
        }
    }

    if insn.rex_pos >= 0 {
        let pos = insn.rex_pos as usize;
        let mut rex = code[pos];
        // REX bits of roles untouched by renaming are preserved exactly;
        // bits for renamed roles are recomputed. REX.W is never touched.
        if clear_r {
            rex &= !0x04;
            if need_r {
                rex |= 0x04;
            }
        }
        if clear_x {
            rex &= !0x02;
            if need_x {
                rex |= 0x02;
            }
        }
        if clear_b {
            rex &= !0x01;
            if need_b {
                rex |= 0x01;
            }
        }
        code[pos] = rex;
    }
}

/// Analyze the region and produce the selected permutation, or `None`
/// when randomization must fail closed.
fn plan_permutation(region: &Region, seed: u64) -> Option<Permutation> {
    if !region.closed_by_ret || region.insns.is_empty() {
        return None;
    }

    let mut pinned: u16 = 0;
    let mut written_full: u16 = 0;
    let mut forbid_high: u16 = 0;
    let mut used: u16 = 0;

    for insn in &region.insns {
        if !instruction_fully_modeled(insn) {
            return None;
        }
        pinned |= implicit_pool_pins(insn);
        let accesses = operand_accesses(insn);

        for access in &accesses {
            if !PERM_POOL.contains(&access.reg) {
                continue;
            }
            used |= bit(access.reg);
            // Encoding constraint: without a REX byte the target must fit
            // in three bits.
            if !insn.has_rex() {
                forbid_high |= bit(access.reg);
            }
            // High-byte hazard: CH/DH accesses have no consistent encoding
            // under renaming; pin the parent register.
            if access.high_byte {
                pinned |= bit(access.reg);
            }
        }

        // Liveness: a pool register whose first access is a read (any
        // width) or a partial-width access before any full write depends
        // on entry state; pin it so even ill-formed blobs keep exact
        // behavior. The zeroing idioms count as full writes.
        if is_zeroing_idiom(insn) {
            if let Some(reg) = accesses
                .iter()
                .find(|a| matches!(a.slot, Slot::ModrmReg | Slot::ModrmRm))
                .map(|a| a.reg)
            {
                written_full |= bit(reg);
            }
            continue;
        }
        for access in &accesses {
            if access.reads && (written_full & bit(access.reg)) == 0 {
                pinned |= bit(access.reg);
            }
        }
        for access in &accesses {
            if access.writes_full {
                written_full |= bit(access.reg);
            }
        }
    }

    let pool: Vec<u8> = PERM_POOL
        .iter()
        .copied()
        .filter(|r| pinned & bit(*r) == 0)
        .collect();
    if used & pool.iter().fold(0u16, |acc, r| acc | bit(*r)) == 0 {
        // No unpinned pool register is ever accessed: no rewrite can be
        // visible, so do nothing at all.
        return None;
    }
    let perm = select_permutation(&pool, used, forbid_high, seed);
    if perm.active {
        Some(perm)
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    /// Serializes tests that allocate or free executable pages. The global
    /// allocation registry is keyed by raw page address, so a page freed by
    /// one test can be recycled by the kernel into a concurrent allocation in
    /// another test. Holding this lock for the whole body of every
    /// page-allocating test keeps registry assertions race-free within this
    /// module. (The leak-once exec scratch page is immune: it never frees.)
    static ALLOC_SERIAL: std::sync::Mutex<()> = std::sync::Mutex::new(());

    fn alloc_serial() -> std::sync::MutexGuard<'static, ()> {
        ALLOC_SERIAL
            .lock()
            .unwrap_or_else(std::sync::PoisonError::into_inner)
    }

    use super::*;


    fn make_template(payload: &[u8], key: &[u8; 32]) -> Vec<u8> {
        let mut tpl = Vec::with_capacity(52 + payload.len());
        tpl.extend_from_slice(&JIT_MAGIC.to_le_bytes());
        tpl.extend_from_slice(&1u32.to_le_bytes()); // version
        tpl.extend_from_slice(&0u32.to_le_bytes()); // template_ir_len (no zlib)
        tpl.extend_from_slice(&0u32.to_le_bytes()); // slot_map_len
        tpl.extend_from_slice(&0u32.to_le_bytes()); // specializer_ir_len
        tpl.extend_from_slice(&[0u8; 32]); // metadata_hash
        // LA-100: templates are produced in the authenticated container
        // format — repeating XOR is no longer part of any wire format.
        let enc = crate::decrypt::encrypt_authenticated_blob(key, payload)
            .expect("test encryption must succeed");
        tpl.extend_from_slice(&enc);
        tpl
    }

    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    #[test]
    fn specialize_template_keeps_pages_mapped() {
            let _serial = alloc_serial();
        // The returned owner must keep the allocation live until it is dropped.
        let key = [0x42u8; 32];
        let tpl = make_template(&[0xC3], &key);
        // LA-099 contract: specialization must refuse rather than execute
        // template-independent stand-in code.
        let result = specialize_template(&tpl, &key, &[]);
        assert!(result.is_err(), "template-independent execution must fail closed");
        assert!(result.err().unwrap().contains("LA-099"));
    }

    #[test]
    fn specialize_template_rejects_truncated_ir_len() {
            let _serial = alloc_serial();
        let key = [0x42u8; 32];
        let mut tpl = make_template(&[0xC3], &key);
        // Claim a template_ir_len far beyond the payload: must Err, not panic.
        tpl[8..12].copy_from_slice(&u32::MAX.to_le_bytes());
        assert!(specialize_template(&tpl, &key, &[]).is_err());
    }

    #[cfg(not(all(target_arch = "x86_64", not(target_os = "windows"))))]
    #[test]
    fn specialize_template_fails_closed_on_unsupported_abi() {
            let _serial = alloc_serial();
        let key = [0x42u8; 32];
        let tpl = make_template(&[0xC3], &key);
        assert!(specialize_template(&tpl, &key, &[]).is_err());
    }

    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    #[test]
    fn specialized_template_executes_arguments_and_drop_unregisters() {
            let _serial = alloc_serial();
        let key = [0x42u8; 32];
        // Fixture migrated to the plaintext compile path (LA-099): the
        // template route fails closed, and the lifecycle accounting under
        // test here never depended on template semantics.  mov eax, 26; ret.
        let blob = vec![0xB8, 26, 0, 0, 0, 0xC3];
        let code = polymorphic_jit_compile(&blob, &key, 0).expect("compile");
        let ptr = code.as_ptr();
        assert!(lookup_alloc_size(ptr).is_some());
        let result = unsafe { code.execute(&[5, 7]) }.expect("execute generated code");
        assert_eq!(result, 26);
        drop(code);
        assert!(lookup_alloc_size(ptr).is_none());
    }

    #[test]
    fn execute_template_rejects_unknown_pointer_without_touching_it() {
            let _serial = alloc_serial();
        let mut fake_code = [0xCCu8; 64];
        let before = fake_code;
        let result = unsafe { execute_template(fake_code.as_mut_ptr(), &[1, 2], true) };
        assert!(result.is_err());
        assert_eq!(fake_code, before);
    }

    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    #[test]
    fn raw_execute_uses_registered_size_and_unregisters() {
            let _serial = alloc_serial();
        let key = [0x42u8; 32];
        // Fixture migrated to plaintext compile (LA-099); the lifecycle
        // accounting is the contract under test.  mov eax, 11; ret.
        let blob = vec![0xB8, 11, 0, 0, 0, 0xC3];
        let code = polymorphic_jit_compile(&blob, &key, 0).expect("compile");
        let ptr = code.into_raw();
        let result = unsafe { execute_template(ptr, &[11], true) }.expect("execute");
        assert_eq!(result, 11);
        assert!(lookup_alloc_size(ptr).is_none());
    }

    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    #[test]
    fn raw_owner_can_be_reclaimed_and_dropped() {
            let _serial = alloc_serial();
        let key = [0x42u8; 32];
        // Fixture migrated to plaintext compile (LA-099).  mov eax, 4; ret.
        let blob = vec![0xB8, 4, 0, 0, 0, 0xC3];
        let ptr = polymorphic_jit_compile(&blob, &key, 0)
            .expect("compile")
            .into_raw();
        let code = unsafe { JitCode::from_raw(ptr) }.expect("reclaim");
        assert_eq!(unsafe { code.execute(&[4]) }.expect("execute"), 4);
        drop(code);
        assert!(lookup_alloc_size(ptr).is_none());
        let mut fake = [0u8; 8];
        assert!(unsafe { JitCode::from_raw(fake.as_mut_ptr()) }.is_err());
    }

    #[test]
    fn manager_cleanup_uses_registered_size_and_unregisters() {
            let _serial = alloc_serial();
        let mut mgr = JitMemoryManager::new();
        let ptr = mgr.allocate_executable(8192).expect("allocate");
        assert!(lookup_alloc_size(ptr).is_some());
        // The legacy size argument must not control the cleanup range.
        unsafe { mgr.free_executable(ptr, 1) };
        assert!(lookup_alloc_size(ptr).is_none());
    }

    #[test]
    fn manager_cleanup_rejects_unknown_pointer_without_touching_it() {
            let _serial = alloc_serial();
        let mut mgr = JitMemoryManager::new();
        let mut fake = [0xA5u8; 64];
        let before = fake;
        unsafe { mgr.free_executable(fake.as_mut_ptr(), usize::MAX) };
        assert_eq!(fake, before);
    }

    #[test]
    fn manager_wipe_all_and_drop_unregister() {
            let _serial = alloc_serial();
        let mut mgr = JitMemoryManager::new();
        let p1 = mgr.allocate_executable(1).expect("allocate");
        let p2 = mgr.allocate_executable(1).expect("allocate");
        mgr.wipe_all();
        assert!(lookup_alloc_size(p1).is_none());
        assert!(lookup_alloc_size(p2).is_none());

        let p3 = mgr.allocate_executable(1).expect("allocate after wipe");
        drop(mgr);
        assert!(lookup_alloc_size(p3).is_none());
    }

    #[test]
    fn manager_rejects_size_overflow() {
            let _serial = alloc_serial();
        let mut mgr = JitMemoryManager::new();
        assert!(mgr.allocate_executable(usize::MAX).is_err());
    }

    #[test]
    fn test_randomize_register_allocation_is_conservative() {
            let _serial = alloc_serial();
        let mut code = vec![0x48, 0x89, 0xd0]; // mov rax, rdx
        let original = code.clone();
        randomize_register_allocation(&mut code, 0);
        assert_eq!(code.len(), original.len());
        assert_eq!(code, original);
    }

    #[test]
    fn test_randomize_register_allocation_deterministic() {
            let _serial = alloc_serial();
        let mut code1 = vec![0x48, 0x89, 0xd0];
        let mut code2 = vec![0x48, 0x89, 0xd0];
        randomize_register_allocation(&mut code1, 42);
        randomize_register_allocation(&mut code2, 42);
        assert_eq!(code1, code2);
    }

    #[test]
    fn test_insert_functional_nops_increases_length() {
            let _serial = alloc_serial();
        let mut block = vec![0x48, 0x31, 0xc0, 0xc3];
        let original_len = block.len();
        insert_functional_nops(&mut block, 3, 1234);
        assert!(block.len() > original_len);
    }

    #[test]
    fn test_insert_functional_nops_preserves_original_suffix() {
            let _serial = alloc_serial();
        // Regression: random insertion used to land inside instructions or
        // immediates. All original bytes must remain contiguous at the tail.
        let original = vec![0x48, 0xc7, 0xc0, 0x50, 0x89, 0x48, 0x31, 0xc3];
        let mut block = original.clone();
        insert_functional_nops(&mut block, 4, 1234);
        assert!(block.len() > original.len());
        assert_eq!(&block[block.len() - original.len()..], &original[..]);
    }

    #[test]
    fn test_insert_functional_nops_deterministic() {
            let _serial = alloc_serial();
        let mut block1 = vec![0xc3];
        let mut block2 = vec![0xc3];
        insert_functional_nops(&mut block1, 2, 999);
        insert_functional_nops(&mut block2, 2, 999);
        assert_eq!(block1, block2);
    }

    #[test]
    fn test_insert_functional_nops_different_seeds() {
            let _serial = alloc_serial();
        let mut block1 = vec![0xc3];
        let mut block2 = vec![0xc3];
        insert_functional_nops(&mut block1, 2, 100);
        insert_functional_nops(&mut block2, 2, 200);
        assert_ne!(block1, block2);
    }

    #[cfg(target_arch = "x86_64")]
    #[test]
    fn test_polymorphic_jit_compile_runs() {
            let _serial = alloc_serial();
        let key: [u8; 32] = [0xAB; 32];
        let original = vec![0x48, 0x31, 0xc0, 0xc3];
                let code = polymorphic_jit_compile(&original, &key, 0).expect("compile");
        assert!(!code.as_ptr().is_null());
        let _ = unsafe { code.execute(&[]) }.expect("execute");
    }

    #[test]
    fn test_polymorphic_jit_compile_different_seeds() {
            let _serial = alloc_serial();
        let key: [u8; 32] = [0xCD; 32];
        let original = vec![0x48, 0x31, 0xc0, 0xc3];
        
        let r1 = polymorphic_jit_compile(&original, &key, 1).unwrap();
        let r2 = polymorphic_jit_compile(&original, &key, 2).unwrap();

        let mut buf1 = [0u8; 4];
        let mut buf2 = [0u8; 4];
        unsafe {
            std::ptr::copy_nonoverlapping(r1.as_ptr(), buf1.as_mut_ptr(), 4);
            std::ptr::copy_nonoverlapping(r2.as_ptr(), buf2.as_mut_ptr(), 4);
        }
        assert_ne!(buf1, buf2);
    }

    // ------------------------------------------------------------------
    // Execution-verified register randomization tests (x86-64 hosts only)
    // ------------------------------------------------------------------

    #[cfg(all(target_arch = "x86_64", not(target_os = "windows")))]
    mod exec {
        use super::*;

        /// Execute a blob through the crate's own execution machinery.
        ///
        /// All execution tests share one long-lived scratch page instead of
        /// allocating a fresh one per execution: the allocation registry is
        /// keyed by raw address, and hundreds of parallel allocate/free
        /// cycles would constantly recycle just-freed page addresses into
        /// the other tests' lookup windows. One leaked page keeps the
        /// execution coverage identical while adding zero allocation
        /// traffic. The mutex also serializes execution, so scratch
        /// contents never race.
        fn exec_bytes(code: &[u8], args: &[u64]) -> u64 {
            static EXEC_PAGE: std::sync::Mutex<usize> = std::sync::Mutex::new(0);
            let mut guard = EXEC_PAGE.lock().expect("exec page mutex");
            let mut addr = *guard;
            if addr == 0 {
                let mut mgr = JitMemoryManager::new();
                let ptr = mgr.allocate_executable(4096).expect("exec page");
                std::mem::forget(mgr); // shared scratch page lives for the whole test binary
                addr = ptr as usize;
                *guard = addr;
            }
            assert!(code.len() <= 4096, "test blob too large for scratch page");
            let ptr = addr as *mut u8;
            // LA-101 discipline: the scratch page obeys write-then-execute.
            // Each rewrite unseals to writable, copies, reseals read-execute,
            // then runs — write and execute permissions never coexist.
            unsafe {
                crate::platform::protect_pages(ptr, 4096, crate::platform::PagePerm::ReadWrite)
                    .expect("unseal scratch page");
                ptr::copy_nonoverlapping(code.as_ptr(), ptr, code.len());
                #[cfg(target_arch = "x86_64")]
                core::arch::asm!("mfence", options(nostack, nomem));
                crate::platform::protect_pages(ptr, 4096, crate::platform::PagePerm::ReadExec)
                    .expect("seal scratch page");
                execute_template(ptr, args, false).expect("exec")
            }
        }

        fn randomized(code: &[u8], seed: u64) -> Vec<u8> {
            let mut copy = code.to_vec();
            randomize_register_allocation(&mut copy, seed);
            copy
        }

        /// mov rcx,5; mov rdx,7; add rcx,rdx; mov rax,rcx; ret  == 12
        fn blob_simple_arith() -> Vec<u8> {
            vec![
                0x48, 0xc7, 0xc1, 0x05, 0x00, 0x00, 0x00, // mov rcx, 5
                0x48, 0xc7, 0xc2, 0x07, 0x00, 0x00, 0x00, // mov rdx, 7
                0x48, 0x01, 0xd1, // add rcx, rdx
                0x48, 0x89, 0xc8, // mov rax, rcx
                0xc3, // ret
            ]
        }

        /// mov r8,11; mov r9,31; add r8,r9; mov rax,r8; ret  == 42
        fn blob_extended_regs() -> Vec<u8> {
            vec![
                0x49, 0xc7, 0xc0, 0x0b, 0x00, 0x00, 0x00, // mov r8, 11
                0x49, 0xc7, 0xc1, 0x1f, 0x00, 0x00, 0x00, // mov r9, 31
                0x4d, 0x01, 0xc8, // add r8, r9
                0x4c, 0x89, 0xc0, // mov rax, r8
                0xc3, // ret
            ]
        }

        /// Frame-pointer blob using RSP/RBP plus scratch registers == 42.
        fn blob_frame_pointer() -> Vec<u8> {
            vec![
                0x55, // push rbp
                0x48, 0x89, 0xe5, // mov rbp, rsp
                0x48, 0x83, 0xec, 0x18, // sub rsp, 24
                0x48, 0xc7, 0xc1, 0x2a, 0x00, 0x00, 0x00, // mov rcx, 42
                0x48, 0x89, 0x4d, 0xf8, // mov [rbp-8], rcx
                0x48, 0x8b, 0x55, 0xf8, // mov rdx, [rbp-8]
                0x48, 0x89, 0xd0, // mov rax, rdx
                0xc9, // leave
                0xc3, // ret
            ]
        }

        /// mov rcx, imm64; mov rax, rcx; ret — the immediate bytes contain
        /// byte patterns (0x89, 0x48, 0xc3) that a byte scanner would
        /// misread as ModRM/register encodings.
        fn blob_immediate_probe() -> (Vec<u8>, u64) {
            let imm: u64 = 0x00c3c08948ff8948;
            let mut v = vec![0x48, 0xb9]; // movabs rcx, imm64
            v.extend_from_slice(&imm.to_le_bytes());
            v.extend_from_slice(&[0x48, 0x89, 0xc8]); // mov rax, rcx
            v.push(0xc3); // ret
            (v, imm)
        }

        /// shift-by-CL blob: rcx must be pinned, result must be exact == 6.
        fn blob_shift_by_cl() -> Vec<u8> {
            vec![
                0x48, 0xc7, 0xc2, 0x03, 0x00, 0x00, 0x00, // mov rdx, 3
                0x48, 0xc7, 0xc1, 0x01, 0x00, 0x00, 0x00, // mov rcx, 1
                0x48, 0xd3, 0xe2, // shl rdx, cl
                0x48, 0x89, 0xd0, // mov rax, rdx
                0xc3, // ret
            ]
        }

        /// lea rcx, [rdx*4+8] — SIB index renaming probe == 24.
        fn blob_sib_index() -> Vec<u8> {
            vec![
                0x48, 0xc7, 0xc2, 0x04, 0x00, 0x00, 0x00, // mov rdx, 4
                0x48, 0x8d, 0x0c, 0x95, 0x08, 0x00, 0x00, 0x00, // lea rcx, [rdx*4+8]
                0x48, 0x89, 0xc8, // mov rax, rcx
                0xc3, // ret
            ]
        }

        /// movzx rdx, cl — byte-context low-byte access probe.
        fn blob_movzx_byte() -> Vec<u8> {
            vec![
                0x48, 0xc7, 0xc1, 0x23, 0x01, 0x00, 0x00, // mov rcx, 0x123
                0x48, 0x0f, 0xb6, 0xd1, // movzx rdx, cl
                0x48, 0x89, 0xd0, // mov rax, rdx
                0xc3, // ret
            ]
        }

        /// High-byte hazard blob: mov ch, 5 after full-width writes == 0x500.
        fn blob_high_byte() -> Vec<u8> {
            vec![
                0x48, 0xc7, 0xc1, 0x01, 0x00, 0x00, 0x00, // mov rcx, 1
                0x48, 0xc1, 0xe1, 0x08, // shl rcx, 8
                0xb5, 0x05, // mov ch, 5
                0x48, 0x89, 0xc8, // mov rax, rcx
                0xc3, // ret
            ]
        }

        /// Loop blob with backward/forward branches — randomization must
        /// fail closed entirely. Sums the first `args[0]` integers starting
        /// at 1: sum = n*(n+1)/2 for args[0] iterations of adding rcx.
        fn blob_branching() -> Vec<u8> {
            // Sum rcx for rcx in 0..rsi, where rsi is the ABI arg count:
            // xor rax,rax; test rsi,rsi; jz done; xor rcx,rcx;
            // loop: add rax,rcx; inc rcx; cmp rcx,rsi; jne loop; done: ret
            let mut v = Vec::new();
            v.extend_from_slice(&[0x48, 0x31, 0xc0]); // xor rax, rax
            v.extend_from_slice(&[0x48, 0x85, 0xf6]); // test rsi, rsi
            let jz_pos = v.len();
            v.extend_from_slice(&[0x74, 0x00]); // jz done (patched below)
            v.extend_from_slice(&[0x48, 0x31, 0xc9]); // xor rcx, rcx
            let loop_start = v.len();
            v.extend_from_slice(&[0x48, 0x01, 0xc8]); // add rax, rcx
            v.extend_from_slice(&[0x48, 0xff, 0xc1]); // inc rcx
            v.extend_from_slice(&[0x48, 0x39, 0xf1]); // cmp rcx, rsi
            let jne_pos = v.len();
            v.extend_from_slice(&[0x75, 0x00]); // jne loop (patched below)
            let done = v.len();
            v.push(0xc3); // ret
            v[jz_pos + 1] = i8::try_from(done as isize - (jz_pos + 2) as isize)
                .expect("jz in range") as u8;
            v[jne_pos + 1] = i8::try_from(loop_start as isize - (jne_pos + 2) as isize)
                .expect("jne in range") as u8;
            v
        }

        #[test]
        fn branching_blob_executes_correctly_baseline() {
            let blob = blob_branching();
            // count in rsi = args.len() is not what we want; the ABI passes
            // args.len() in rsi. Craft: pass 4 args — loop runs 4 times,
            // adding rcx (0,1,2,3) = 6.
            assert_eq!(exec_bytes(&blob, &[10, 20, 30, 40]), 6);
            assert_eq!(exec_bytes(&blob, &[]), 0);
        }

        #[test]
        fn randomization_fails_closed_on_branching_blob() {
            let blob = blob_branching();
            for seed in 0..16u64 {
                let out = randomized(&blob, seed);
                assert_eq!(
                    out, blob,
                    "branching blob must be left untouched (seed {seed})"
                );
            }
        }

        #[test]
        fn simple_arith_identical_across_seeds() {
            let blob = blob_simple_arith();
            assert_eq!(exec_bytes(&blob, &[]), 12, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(out.len(), blob.len(), "length must be preserved");
                assert_eq!(
                    exec_bytes(&out, &[]),
                    12,
                    "seed {seed} changed behavior"
                );
            }
        }

        #[test]
        fn extended_regs_identical_across_seeds() {
            let blob = blob_extended_regs();
            assert_eq!(exec_bytes(&blob, &[]), 42, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 42, "seed {seed} changed behavior");
            }
        }

        #[test]
        fn frame_pointer_identical_across_seeds() {
            let blob = blob_frame_pointer();
            assert_eq!(exec_bytes(&blob, &[]), 42, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(
                    exec_bytes(&out, &[]),
                    42,
                    "seed {seed} changed behavior (frame pointer blob)"
                );
            }
        }

        #[test]
        fn immediate_probe_survives() {
            let (blob, imm) = blob_immediate_probe();
            assert_eq!(exec_bytes(&blob, &[]), imm, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(
                    exec_bytes(&out, &[]),
                    imm,
                    "seed {seed}: immediate bytes corrupted"
                );
                // The immediate bytes must be bit-identical: they are never
                // operand encodings, so no correct rewrite may touch them.
                assert_eq!(
                    &out[2..10],
                    &imm.to_le_bytes()[..],
                    "seed {seed}: immediate bytes were modified"
                );
            }
        }

        #[test]
        fn shift_by_cl_identical_across_seeds() {
            let blob = blob_shift_by_cl();
            assert_eq!(exec_bytes(&blob, &[]), 6, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 6, "seed {seed} changed behavior");
            }
        }

        #[test]
        fn sib_index_identical_across_seeds() {
            let blob = blob_sib_index();
            assert_eq!(exec_bytes(&blob, &[]), 24, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 24, "seed {seed} changed behavior");
            }
        }

        #[test]
        fn movzx_byte_identical_across_seeds() {
            let blob = blob_movzx_byte();
            assert_eq!(exec_bytes(&blob, &[]), 0x23, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 0x23, "seed {seed} changed behavior");
            }
        }

        #[test]
        fn high_byte_blob_identical_across_seeds() {
            let blob = blob_high_byte();
            assert_eq!(exec_bytes(&blob, &[]), 0x500, "baseline encoding broken");
            for seed in 0..32u64 {
                let out = randomized(&blob, seed);
                assert_eq!(
                    exec_bytes(&out, &[]),
                    0x500,
                    "seed {seed} changed behavior (high-byte blob)"
                );
            }
        }

        #[test]
        fn randomization_is_non_vacuous_for_rewritable_blob() {
            // The whole point of the feature: for a rich rewritable blob at
            // least some seeds must actually change the bytes — otherwise
            // the execution-identical tests prove nothing.
            let blob = blob_simple_arith();
            let mut changed = 0usize;
            for seed in 0..32u64 {
                if randomized(&blob, seed) != blob {
                    changed += 1;
                }
            }
            assert!(
                changed > 0,
                "no seed produced a different encoding — randomization is vacuous"
            );
        }

        #[test]
        fn randomization_is_deterministic_per_seed() {
            let blob = blob_simple_arith();
            for seed in [0u64, 1, 7, 42, 999, u64::MAX] {
                assert_eq!(randomized(&blob, seed), randomized(&blob, seed));
            }
        }

        #[test]
        fn randomization_produces_diverse_outputs() {
            let blob = blob_simple_arith();
            let mut outputs = std::collections::HashSet::new();
            for seed in 0..32u64 {
                outputs.insert(randomized(&blob, seed));
            }
            assert!(
                outputs.len() > 1,
                "all seeds produced identical output — no polymorphism"
            );
        }

        #[test]
        fn vex_blob_fails_closed() {
            // vzeroupper (VEX) bytes inside an otherwise rewritable region
            // must stop decoding: the whole randomization fails closed.
            let mut blob = vec![
                0x48, 0xc7, 0xc1, 0x05, 0x00, 0x00, 0x00, // mov rcx, 5
                0xc5, 0xf8, 0x77, // vzeroupper (VEX — undecodable)
                0x48, 0x89, 0xc8, // mov rax, rcx
                0xc3,
            ];
            let original = blob.clone();
            randomize_register_allocation(&mut blob, 7);
            assert_eq!(blob, original);
        }

        #[test]
        fn undecodable_tail_after_ret_does_not_block_rewriting() {
            // Bytes after the ret are unreachable; the region is still
            // closed. Randomization may proceed — execution must match.
            let mut blob = blob_simple_arith();
            blob.extend_from_slice(&[0xc5, 0xf8, 0x77]); // dead VEX bytes after ret
            assert_eq!(exec_bytes(&blob, &[]), 12);
            for seed in 0..8u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 12, "seed {seed}");
            }
        }

        #[test]
        fn push_pop_scratch_blob() {
            // pop-before-push pattern using the red zone-free stack.
            let blob = vec![
                0x55, // push rbp
                0x48, 0x89, 0xe5, // mov rbp, rsp
                0x48, 0xc7, 0xc1, 0x2a, 0x00, 0x00, 0x00, // mov rcx, 42
                0x51, // push rcx
                0x48, 0x31, 0xc9, // xor rcx, rcx  (zeroing idiom)
                0x59, // pop rcx
                0x48, 0x89, 0xc8, // mov rax, rcx
                0xc9, // leave
                0xc3, // ret
            ];
            assert_eq!(exec_bytes(&blob, &[]), 42, "baseline encoding broken");
            for seed in 0..16u64 {
                let out = randomized(&blob, seed);
                assert_eq!(exec_bytes(&out, &[]), 42, "seed {seed} changed behavior");
            }
        }

        #[test]
        fn nop_insertion_preserves_execution() {
            let blob = blob_simple_arith();
            for seed in [1u64, 3, 5, 17, 42, 1000] {
                for count in [1usize, 3, 6] {
                    let mut inserted = blob.clone();
                    insert_functional_nops(&mut inserted, count, seed);
                    assert_eq!(
                        exec_bytes(&inserted, &[]),
                        12,
                        "seed {seed} count {count}: NOP insertion changed behavior"
                    );
                }
            }
        }

        #[test]
        fn nop_insertion_frame_blob() {
            let blob = blob_frame_pointer();
            for seed in [2u64, 9, 77] {
                let mut inserted = blob.clone();
                insert_functional_nops(&mut inserted, 4, seed);
                assert_eq!(exec_bytes(&inserted, &[]), 42, "seed {seed}");
            }
        }

        #[test]
        fn nop_insertion_uses_interior_boundaries_for_closed_blobs() {
            // For a ret-closed blob without RIP-relative operands, at least
            // one seed must insert at an interior boundary (i.e. the
            // original bytes are not a contiguous suffix).
            let blob = blob_simple_arith();
            let mut interior = false;
            for seed in 0..40u64 {
                let mut inserted = blob.clone();
                insert_functional_nops(&mut inserted, 5, seed);
                if inserted.len() > blob.len()
                    && inserted[inserted.len() - blob.len()..] != blob[..]
                {
                    interior = true;
                    break;
                }
            }
            assert!(interior, "no seed used an interior insertion position");
        }

        #[test]
        fn nop_insertion_falls_back_to_prepend_for_branching() {
            let blob = blob_branching();
            for seed in 0..12u64 {
                let mut inserted = blob.clone();
                insert_functional_nops(&mut inserted, 3, seed);
                assert!(
                    inserted.len() > blob.len(),
                    "insertion should still happen at offset zero"
                );
                assert_eq!(
                    inserted[inserted.len() - blob.len()..],
                    blob[..],
                    "branching blob: original bytes must remain a contiguous suffix"
                );
                assert_eq!(exec_bytes(&inserted, &[1, 2, 3, 4]), 6, "seed {seed}");
            }
        }

        #[test]
        fn polymorphic_compile_execute_identical_across_seeds() {
            let _serial = alloc_serial();
            let key: [u8; 32] = [0x5A; 32];
            let blob = blob_simple_arith();
            for seed in [0u64, 1, 42, 1337] {
                let code = polymorphic_jit_compile(&blob, &key, seed).expect("compile");
                let result = unsafe { code.execute(&[]) }.expect("execute");
                assert_eq!(result, 12, "seed {seed} changed behavior");
            }
        }


        // ---- randomized semantic fuzz: generated well-formed blobs ----

        /// Tiny deterministic RNG for blob generation.
        struct FuzzRng(u64);

        impl FuzzRng {
            fn next(&mut self) -> u64 {
                self.0 = self
                    .0
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                self.0 >> 11
            }
            fn below(&mut self, n: u64) -> usize {
                (self.next() % n) as usize
            }
        }

        /// Generate a well-formed straight-line blob ending in `mov rax, rcx`;
        /// `ret`. Uses only pool registers (rcx/rdx/r8-r11) with strict
        /// write-before-read discipline plus the System V red zone for
        /// memory traffic. Every generated blob is decodable, has no
        /// control transfer before the final ret, and computes its result
        /// entirely inside the blob — the exact shape randomization must
        /// preserve.
        fn generate_blob(seed: u64) -> Vec<u8> {
            let mut rng = FuzzRng(seed.wrapping_mul(0x9E37_79B9) | 1);
            // Encoding helpers work on the low register numbers 0-7 of the
            // pool members; r8-r11 need REX extension bits.
            let pool: [u8; 6] = [1, 2, 8, 9, 10, 11];
            let mut code = Vec::new();
            // Initialize every register we will use with mov r, imm32
            // (full-width write, so nothing is live-in).
            let nregs = 2 + rng.below(4); // use 2..=5 of the pool registers
            let regs: Vec<u8> = pool[..nregs].to_vec();
            for &reg in &regs {
                let imm = rng.next() as u32;
                let rex = if reg >= 8 { 0x49 } else { 0x48 };
                code.extend_from_slice(&[rex, 0xc7, 0xc0 | (reg & 7)]);
                code.extend_from_slice(&imm.to_le_bytes());
            }
            // Random register-to-register operations. Every operand is
            // fully initialized, so any order is well-formed.
            let nops = 4 + rng.below(8);
            for _ in 0..nops {
                let dst = regs[rng.below(regs.len() as u64)];
                let src = regs[rng.below(regs.len() as u64)];
                let rex = 0x48
                    | if src >= 8 { 0x04 } else { 0 }
                    | if dst >= 8 { 0x01 } else { 0 };
                let modrm = 0xC0 | ((src & 7) << 3) | (dst & 7);
                match rng.below(6) {
                    // add/sub/xor/and/or dst, src — the /r forms where the
                    // ModRM reg field is the source.
                    0 => code.extend_from_slice(&[rex, 0x01, modrm]),
                    1 => code.extend_from_slice(&[rex, 0x29, modrm]),
                    2 => code.extend_from_slice(&[rex, 0x31, modrm]),
                    3 => code.extend_from_slice(&[rex, 0x21, modrm]),
                    4 => code.extend_from_slice(&[rex, 0x09, modrm]),
                    // mov dst, src (89: reg field is source)
                    _ => code.extend_from_slice(&[rex, 0x89, modrm]),
                }
            }
            // Round-trip one register through the red zone using SIB
            // addressing through rsp: mov [rsp-8], r; mov r2, [rsp-8].
            let store_reg = regs[rng.below(regs.len() as u64)];
            let load_reg = regs[rng.below(regs.len() as u64)];
            let rex_s = 0x48 | if store_reg >= 8 { 0x04 } else { 0 };
            // mov [rsp-8], store_reg: mod=01 reg=store rm=100 SIB(0x24) disp8
            code.extend_from_slice(&[
                rex_s,
                0x89,
                0x44 | ((store_reg & 7) << 3),
                0x24,
                0xf8,
            ]);
            let rex_l = 0x48 | if load_reg >= 8 { 0x04 } else { 0 };
            code.extend_from_slice(&[
                rex_l,
                0x8b,
                0x44 | ((load_reg & 7) << 3),
                0x24,
                0xf8,
            ]);
            // mov rax, rcx; ret — rcx always holds some defined value.
            code.extend_from_slice(&[0x48, 0x89, 0xc8]);
            code.push(0xc3);
            code
        }

        #[test]
        fn fuzz_generated_blobs_execute_identically_across_seeds() {
            let mut total = 0usize;
            let mut rewritten = 0usize;
            for gen in 0..24u64 {
                let blob = generate_blob(gen);
                let expected = exec_bytes(&blob, &[]);
                for seed in [0u64, 1, 5, 42, 1337] {
                    let out = randomized(&blob, seed);
                    total += 1;
                    if out != blob {
                        rewritten += 1;
                    }
                    assert_eq!(
                        out.len(),
                        blob.len(),
                        "gen {gen} seed {seed}: length changed"
                    );
                    assert_eq!(
                        exec_bytes(&out, &[]),
                        expected,
                        "gen {gen} seed {seed}: behavior changed"
                    );
                }
            }
            assert!(total > 0);
            assert!(
                rewritten > 0,
                "fuzz never produced a rewritten blob — randomization vacuous"
            );
        }

        #[test]
        fn polymorphic_compile_frame_blob() {
            let _serial = alloc_serial();
            let key: [u8; 32] = [0x77; 32];
            let blob = blob_frame_pointer();
            for seed in [0u64, 42] {
                let code = polymorphic_jit_compile(&blob, &key, seed).expect("compile");
                let result = unsafe { code.execute(&[]) }.expect("execute");
                assert_eq!(result, 42, "seed {seed}");
            }
        }
    }

}
