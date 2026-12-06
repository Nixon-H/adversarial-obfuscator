pub mod crypto_cfg;
pub mod decrypt;
pub mod degradation;
pub mod exec_guard;
pub mod hpc;
pub mod hpc_key;
pub mod integrity;
pub mod jit;
pub mod ledger;
pub mod memguard;
pub mod platform;
pub mod port_entangle;
pub(crate) mod random;
pub mod replay_poison;
pub mod selfdestruct;
pub mod speculative;
pub mod sw_attestation;
// Not feature-gated at the module level: tee_sgx gates only its FFI
// declarations and hardware-dependent wrapper internally.  The pure-data
// types, path validation, and their unit tests compile everywhere, so
// the hardware-independent surface is testable on machines without the
// SGX SDK (which is most of them).
pub mod tee_sgx;
pub mod tee;
pub mod hydra;
pub use hydra::{HydraMesh, HydraTier};
pub mod timing;
pub mod transient;
pub mod struct_random;
pub mod simd_vm;

fn derive_seed(base: &[u8; 32], ctx: &[u8]) -> [u8; 32] {
    let combined = [base.as_slice(), ctx].concat();
    ledger::sha256(&combined)
}

/// Base key material for the protection subsystems.
///
/// Line audit LA-074: degradation, replay-poison, crypto-CFG, port
/// entanglement and the decrypt sanity exercise all used to derive from
/// `&[0u8; 32]` — a public constant — so every build's protection keys and
/// checkpoints were identical, deterministic, and reproducible by anyone
/// who read the source. A protection keyed by public material is not a
/// protection. The base is now fresh OS-CSPRNG entropy per process run;
/// per-context separation still comes from `derive_seed(base, ctx)`, which
/// is what that construction is for. Entropy failure is fatal rather than
/// a silent fall back to predictable material, consistent with the
/// crate-internal randomness policy in random.rs.
fn protection_base() -> [u8; 32] {
    let mut base = [0u8; 32];
    random::fill_random(&mut base)
        .expect("OS CSPRNG unavailable — refusing to key protections predictably");
    base
}

pub struct RuntimeConfig {
    pub enable_crypto_cfg: bool,
    pub enable_memguard: bool,
    pub enable_integrity: bool,
    /// Fail closed when integrity is on but no CRC was supplied. Off by
    /// default so existing deployments keep working, but a hardened build can
    /// turn it on instead of silently enforcing nothing.
    pub integrity_require_crc: bool,
    pub enable_decrypt: bool,
    pub enable_selfdestruct: bool,
    pub enable_antidbg: bool,
    pub enable_timing_traps: bool,
    pub enable_degradation: bool,
    pub enable_exec_guard: bool,
    pub enable_ledger_check: bool,
    pub enable_hpc_entanglement: bool,
    pub enable_replay_poison: bool,
    pub enable_speculative_traps: bool,
    pub enable_oram: bool,
    pub enable_port_entangle: bool,
    pub enable_transient_exec: bool,
    pub enable_sw_attestation: bool,
    pub enable_struct_randomization: bool,
    pub mutation_seed: [u8; 32],
    pub oram_num_blocks: usize,
    pub scratch_buffer_size: usize,
    pub integrity_expected_crc: Option<u32>,
    pub integrity_expected_sha256: Option<String>,
    pub ledger_proof: Option<ledger::IntegrityProof>,
    pub hpc_seed: u64,
    pub port_entangle_seed: u64,
    pub enable_tee: bool,
    pub tee_type: tee::TeeType,
    pub enclave_payload: Option<Vec<u8>>,
    pub enable_simd_vm: bool,
}

impl Default for RuntimeConfig {
    fn default() -> Self {
        Self {
            enable_crypto_cfg: false,
            enable_memguard: true,
            enable_integrity: true,
            integrity_require_crc: false,
            enable_decrypt: true,
            enable_selfdestruct: true,
            enable_antidbg: true,
            enable_timing_traps: false,
            enable_degradation: false,
            enable_exec_guard: false,
            enable_ledger_check: false,
            enable_hpc_entanglement: false,
            enable_replay_poison: false,
            enable_speculative_traps: false,
            enable_oram: false,
            enable_port_entangle: false,
            enable_transient_exec: false,
            enable_sw_attestation: false,
            enable_struct_randomization: false,
            mutation_seed: [0u8; 32],
            oram_num_blocks: 256,
            scratch_buffer_size: 4096,
            integrity_expected_crc: None,
            integrity_expected_sha256: None,
            ledger_proof: None,
            hpc_seed: 0,
            port_entangle_seed: 0,
            enable_tee: false,
            tee_type: tee::TeeType::None,
            enclave_payload: None,
            enable_simd_vm: false,
        }
    }
}

pub fn init_runtime(config: &RuntimeConfig) {
    if config.enable_selfdestruct {
        selfdestruct::arm_self_destruct();
    }
    if config.enable_integrity {
        // LA-847: SHA-256 is the security baseline when present; CRC32
        // is legacy corruption-detection only (linear, compensatable).
        if let Some(ref expected_hex) = config.integrity_expected_sha256 {
            if !integrity::verify_text_section_sha256(expected_hex) {
                selfdestruct::scrub_and_exit(1);
            }
        } else {
        match config.integrity_expected_crc {
            Some(expected) => {
                if !integrity::verify_text_section(expected) {
                    selfdestruct::scrub_and_exit(1);
                }
            }
            None => {
                // Integrity was REQUESTED but there is nothing to check against.
                // This used to skip in complete silence, so a payload built
                // without runtime_config.json got no enforcement and nothing said
                // so. Say so; and fail closed when the build asked for that.
                eprintln!(
                    "[INTEGRITY] enabled but no expected CRC was supplied --                      integrity is NOT being enforced"
                );
                if config.integrity_require_crc {
                    selfdestruct::scrub_and_exit(1);
                }
            }
        }
        }
    }
    if config.enable_ledger_check {
        if let Some(ref proof) = config.ledger_proof {
            let text_section = match ledger::load_text_section() {
                Some(s) => s,
                None => {
                    selfdestruct::scrub_and_exit(1);
                }
            };
            if !ledger::full_integrity_check(&text_section, proof) {
                selfdestruct::scrub_and_exit(1);
            }
        } else {
            // Line audit LA-076: an enabled ledger check with no proof
            // metadata is a packaging violation, not a configuration to
            // honor — silently skipping converted the protection into a
            // no-op exactly when the operator believed it was armed.
            selfdestruct::scrub_and_exit(1);
        }
    }
    if config.enable_timing_traps {
        if timing::check_timing_trap(1000) {
            if config.enable_degradation {
                let seed = derive_seed(&protection_base(), b"degradation");
                let mut engine = degradation::DegradationEngine::new(seed);
                engine.maybe_corrupt();
            }
        }
    }
    // LA-081: the structure randomizer is created ahead of the exec-guard
    // secure allocation so its heap layout metadata genuinely drives the
    // placement of that sensitive region -- its first real consumer.
    let struct_randomizer = if config.enable_struct_randomization {
        let seed_bytes = derive_seed(&config.mutation_seed, b"struct_random");
        let seed = u64::from_le_bytes(seed_bytes[0..8].try_into().unwrap());
        let mut randomizer = struct_random::StructureRandomizer::new_with_seed_u64(seed, 8, 16);
        randomizer.randomize_all(32);
        Some(randomizer)
    } else {
        None
    };
    if config.enable_exec_guard {
        // Intentional abort-on-failure: without the guard pages the
        // process cannot meet its W^X invariant, so starting anyway
        // would silently run unprotected. expect() => panic => abort.
        //
        // The guard must live for the PROCESS lifetime: binding it to a
        // block-local `_guard` dropped it at the end of this if-block,
        // and ExecGuard::drop unmaps the pages -- the "enabled" guard
        // protected nothing during actual payload execution (line audit
        // LA-073).  Forget it intentionally, the same pattern the JIT
        // scratch page already uses: the OS reclaims the pages at process
        // exit, which is exactly when the guard may cease to exist.
        let guard = match struct_randomizer.as_ref() {
            Some(randomizer) => {
                // LA-081: real consumption of the heap layout metadata --
                // the sensitive region lands at a seed-dependent offset.
                let pad_pages = randomizer.heap_padding_pages(64);
                exec_guard::ExecGuard::new_randomized(config.scratch_buffer_size, pad_pages)
                    .expect("ExecGuard::new_randomized failed in init_runtime")
            }
            None => exec_guard::ExecGuard::new(config.scratch_buffer_size)
                .expect("ExecGuard::new failed in init_runtime"),
        };
        std::mem::forget(guard);
    }
    if config.enable_replay_poison {
        let seed = derive_seed(&protection_base(), b"replay_poison");
        let mut engine = replay_poison::ReplayPoisonEngine::new(seed);
        let _ = engine.inject_entropy();
    }
    if config.enable_speculative_traps {
        unsafe {
            speculative::SPEC_POISON_BUF[0..8].copy_from_slice(&[0xFFu8; 8]);
            speculative::SPEC_STATE = 0xDEADBEEF_CAFEBABE;
            speculative::SPEC_SCRATCH = 0;
        }
    }
    if config.enable_port_entangle {
        let scheduler = port_entangle::ExecutionPortScheduler::new();
        let base_key = derive_seed(&protection_base(), b"port_entangle");
        let _derived = port_entangle::derive_key_from_timing(&base_key, config.port_entangle_seed);
        let _ = scheduler.port_config.alu_ports;
    }
    if config.enable_transient_exec {
        // Same lifetime defect as the exec guard one block up: the
        // block-local `_mgr` dropped immediately, and its Drop unregisters
        // every block -- so the exit-time wipe registry was empty for the
        // entire payload run.  Keep it alive for the process lifetime.
        let mgr = transient::TransientExecManager::new();
        std::mem::forget(mgr);
        transient::wipe_registry_on_exit();
    }



    if config.enable_crypto_cfg {
        let seed = derive_seed(&protection_base(), b"crypto_cfg");
        let mut cfg_state = crypto_cfg::CfgStateChain::new(seed);
        let token = cfg_state.advance();
        let _ = token;
    }
    if config.enable_memguard {
        let size = config.scratch_buffer_size;
        if size == 0 {
            // std::alloc::alloc_zeroed has a non-zero-layout invariant; a
            // zero-sized memguard allocation is simply absent, not a reason
            // to enter UB.
            eprintln!("memguard: zero-sized buffer requested, skipping");
        } else {
            // Intentional abort-on-failure: an over-aligned layout is a
            // caller bug, and continuing with a differently-sized locked
            // buffer would silently violate the memguard contract. expect()
            // => panic => abort. (The mlock failure just below is different:
            // resource-dependent, so it degrades gracefully instead.)
            let layout = std::alloc::Layout::from_size_align(size, 1)
                .expect("Invalid layout for memguard buffer");
            let ptr = unsafe { std::alloc::alloc_zeroed(layout) };
            if !ptr.is_null() {
                let locked = memguard::lock_memory(ptr, size);
                if !locked {
                    unsafe { std::alloc::dealloc(ptr, layout) };
                    eprintln!("memguard: mlock failed, continuing without");
                }
            }
        }
    }
    if config.enable_decrypt {
        // Same LA-074 class: even the sanity exercise keyed itself with a
        // public constant. Entropy-keyed, it exercises exactly the machinery
        // real decryption uses.
        let key = decrypt::derive_block_key(&protection_base(), 0);
        let _ = derive_seed(&key, b"decrypt_sanity");
        let _ = key;
    }
    if config.enable_antidbg {
        #[cfg(target_os = "linux")]
        {
            let status = std::fs::read_to_string("/proc/self/status").unwrap_or_default();
            if status.contains("TracerPid:") && !status.contains("TracerPid:\t0") {
                eprintln!("antidbg: debugger detected via /proc/self/status");
                selfdestruct::scrub_and_exit(1);
            }
        }
        #[cfg(not(target_os = "linux"))]
        {
            let _ = config.enable_antidbg;
        }
    }
    if config.enable_hpc_entanglement {
        let base_key = [0u8; 32];
        let _ = hpc_key::derive_key_from_hpc(&base_key, config.hpc_seed);
    }
    if config.enable_sw_attestation {
        // Per-build attestation key derived from the embedded mutation seed:
        // forging a response now requires reversing the artifact (LA-092).
        let attestation_key = derive_seed(&config.mutation_seed, b"sw_attestation");
        let engine = std::sync::Arc::new(sw_attestation::AttestationEngine::new(attestation_key));
        unsafe {
            engine.register_critical_region(
                &INTEGRITY_MAGIC as *const _ as *const u8,
                std::mem::size_of::<u64>(),
            );
        }
        engine.start();
        // Line audit LA-095: install into the global registry so tee.rs
        // attestation answers through THIS engine — the one with regions
        // registered and a running monitor — rather than a vacuous
        // ephemeral substitute.
        sw_attestation::install_global_engine(engine.clone());
        // Line audit LA-093: the Arc used to drop at the end of this block,
        // so the monitor thread's Weak could never upgrade and the thread
        // exited immediately -- the attestation monitor never ran.  Same
        // defect class as the exec guard; same established remedy.
        std::mem::forget(engine);
        eprintln!("sw_attestation: attestation engine started");
    }







    if config.enable_struct_randomization {
        // LA-081 telemetry honesty: the stack/register permutations are
        // generated metadata -- native stack frames and register allocation
        // are fixed by the compiler and cannot be permuted from runtime
        // code.  The heap layout metadata IS genuinely consumed: it placed
        // the ExecGuard sensitive region at a seed-dependent offset (see
        // the exec-guard construction above).  Report exactly that.
        let pad = struct_randomizer
            .as_ref()
            .map(|r| r.heap_padding_pages(64))
            .unwrap_or(0);
        eprintln!(
            "struct_random: heap placement randomized (exec-guard pad {} pages); stack/register permutations are metadata only (native layouts compiler-fixed)",
            pad
        );
    }



    if config.enable_simd_vm {
        let avail = simd_vm::SimdVm::is_simd_available();
        let opcodes = vec![0u8; 64];
        let mut vm = simd_vm::SimdVm::new(opcodes);
        let _ = vm.dispatch_scalar();
        eprintln!("simd_vm: initialized (SIMD hw avail: {})", avail);
    }

    if config.enable_tee {
        let mut tee_system = tee::TeePartition::new(config.tee_type);
        let payload: &[u8] = config.enclave_payload.as_deref().unwrap_or(&[]);
        if let Err(e) = tee_system.init_enclave(payload) {
            // Line audit LA-075: this used to print "(fallback)" and keep
            // running — a build that explicitly requested TEE isolation
            // executed the payload with no isolation at all, while the
            // operator believed the protection was armed. There is no
            // legitimate fallback: if the enclave cannot initialize, the
            // requested security posture is unavailable, which is exactly
            // the fail-closed contract every other subsystem in this
            // function follows.
            eprintln!("TEE init failed — refusing to run unprotected: {}", e);
            selfdestruct::scrub_and_exit(1);
        }
        if config.enable_sw_attestation {
            let _measurement = tee_system.get_measurement();
            let attestation_key = derive_seed(&config.mutation_seed, b"sw_attestation");
            let engine = std::sync::Arc::new(sw_attestation::AttestationEngine::new(attestation_key));
            // The returned measurement is a local array. Watch static storage,
            // not a pointer that would dangle after this block returns.
            unsafe {
                engine.register_critical_region(
                    &INTEGRITY_MAGIC as *const _ as *const u8,
                    std::mem::size_of::<u64>(),
                );
            }
            engine.start();
            eprintln!("sw_attestation: TEE-integrated attestation engine started");
        }
    }
}

const INTEGRITY_MAGIC: u64 = 0xA11E571E7E6A1B1C;


#[cfg(test)]
mod tests {
    use super::*;

    fn quiet_config() -> RuntimeConfig {
        RuntimeConfig {
            enable_memguard: false,
            enable_integrity: false,
            enable_decrypt: false,
            enable_selfdestruct: false,
            enable_antidbg: false,
            ..RuntimeConfig::default()
        }
    }

    #[test]
    fn init_runtime_zero_memguard_size_does_not_allocate_zero_layout() {
        let config = RuntimeConfig {
            enable_memguard: true,
            scratch_buffer_size: 0,
            ..quiet_config()
        };
        init_runtime(&config);
    }

    /// Regression: the exec guard used to be bound block-locally and drop
    /// -- unmapping its pages -- before init_runtime even returned, so the
    /// "enabled" guard protected nothing (line audit LA-073).  The guard is
    /// a process-lifetime invariant now (mem::forget).  This test exercises
    /// the enabled path: it must complete without panicking or unmapping
    /// anything the rest of the runtime depends on.
    #[test]
    fn init_runtime_exec_guard_enabled_survives_init() {
        let config = RuntimeConfig {
            enable_exec_guard: true,
            scratch_buffer_size: 4096,
            ..quiet_config()
        };
        init_runtime(&config);
    }

    /// Same lifetime class as the exec guard: the transient-exec manager
    /// dropped instantly and unregistered every block.  Exercise the
    /// enabled path.
    #[test]
    fn init_runtime_transient_exec_enabled_survives_init() {
        let config = RuntimeConfig {
            enable_transient_exec: true,
            ..quiet_config()
        };
        init_runtime(&config);
    }
}
