//! Software attestation core (in-artifact challenge/response).
//! TWIN: scripts/distributed/dist_attestation.py (cross-host attestation
//! orchestration) — that module coordinates challenges BETWEEN hosts; this
//! module answers them INSIDE one artifact. Do not merge.
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Mutex;

const HASH_CAPACITY: usize = 32;

static CHALLENGE_COUNTER: AtomicU64 = AtomicU64::new(0);

pub struct ChallengeHandler {
    key: [u8; 32],
    last_challenge: Mutex<[u8; 32]>,
    last_response: Mutex<[u8; 32]>,
}

/// HMAC-SHA256 over the runtime's SHA-256 (ledger::sha256), RFC 2104.
fn hmac_sha256(key: &[u8; 32], data: &[u8]) -> [u8; 32] {
    const BLOCK: usize = 64;
    let mut k = [0u8; BLOCK];
    k[..32].copy_from_slice(key);
    let mut inner = Vec::with_capacity(BLOCK + data.len());
    for b in k.iter() {
        inner.push(b ^ 0x36);
    }
    inner.extend_from_slice(data);
    let inner_hash = crate::ledger::sha256(&inner);
    let mut outer = Vec::with_capacity(BLOCK + 32);
    for b in k.iter() {
        outer.push(b ^ 0x5c);
    }
    outer.extend_from_slice(&inner_hash);
    crate::ledger::sha256(&outer)
}

impl ChallengeHandler {
    pub fn new(key: [u8; 32]) -> Self {
        ChallengeHandler {
            key,
            last_challenge: Mutex::new([0u8; 32]),
            last_response: Mutex::new([0u8; 32]),
        }
    }

    pub fn handle_challenge(&self, challenge: &[u8]) -> Vec<u8> {
        let counter = CHALLENGE_COUNTER.fetch_add(1, Ordering::SeqCst);

        // Line audit LA-092: the old response was counter || sha256(challenge)
        // || xor-fold -- no secret key anywhere, so any attacker or emulator
        // could mint valid-looking responses without running the protected
        // artifact at all.  The response is now bound to the artifact's
        // embedded per-build attestation key through HMAC-SHA256 over the
        // counter and challenge; forging requires reversing the artifact.
        let mut response = Vec::with_capacity(64);
        response.extend_from_slice(&counter.to_le_bytes());

        let mut mac_input = Vec::with_capacity(8 + challenge.len());
        mac_input.extend_from_slice(&counter.to_le_bytes());
        mac_input.extend_from_slice(challenge);
        let mac = hmac_sha256(&self.key, &mac_input);
        response.extend_from_slice(&mac);

        if let Ok(mut lc) = self.last_challenge.lock() {
            let len = challenge.len().min(32);
            lc[..len].copy_from_slice(&challenge[..len]);
        }
        if let Ok(mut lr) = self.last_response.lock() {
            let len = response.len().min(32);
            lr[..len].copy_from_slice(&response[..len]);
        }

        response
    }

    fn fast_region_hash(data: &[u8]) -> [u8; 32] {
        let mut hash = [0u8; 32];
        let mut h = [
            0x6a09e667u32, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a,
            0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
        ];
        let k = [
            0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5,
            0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
            0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3,
            0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
            0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc,
            0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
            0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7,
            0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
            0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13,
            0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
            0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
            0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
            0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5,
            0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
            0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208,
            0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
        ];

        let msg_len_bits = (data.len() as u64) * 8;
        let mut padded = data.to_vec();
        padded.push(0x80);
        while (padded.len() + 8) % 64 != 0 {
            padded.push(0);
        }
        padded.extend_from_slice(&msg_len_bits.to_be_bytes());

        for chunk in padded.chunks(64) {
            let mut w = [0u32; 64];
            for t in 0..16 {
                w[t] = u32::from_be_bytes([
                    chunk[t * 4], chunk[t * 4 + 1], chunk[t * 4 + 2], chunk[t * 4 + 3],
                ]);
            }
            for t in 16..64 {
                let s0 = w[t - 15].rotate_right(7) ^ w[t - 15].rotate_right(18) ^ (w[t - 15] >> 3);
                let s1 = w[t - 2].rotate_right(17) ^ w[t - 2].rotate_right(19) ^ (w[t - 2] >> 10);
                w[t] = w[t - 16].wrapping_add(s0).wrapping_add(w[t - 7]).wrapping_add(s1);
            }

            let (mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh) =
                (h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7]);

            for t in 0..64 {
                let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
                let ch = (e & f) ^ ((!e) & g);
                let temp1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(k[t]).wrapping_add(w[t]);
                let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
                let maj = (a & b) ^ (a & c) ^ (b & c);
                let temp2 = s0.wrapping_add(maj);

                hh = g; g = f; f = e;
                e = d.wrapping_add(temp1);
                d = c; c = b; b = a;
                a = temp1.wrapping_add(temp2);
            }

            h[0] = h[0].wrapping_add(a);
            h[1] = h[1].wrapping_add(b);
            h[2] = h[2].wrapping_add(c);
            h[3] = h[3].wrapping_add(d);
            h[4] = h[4].wrapping_add(e);
            h[5] = h[5].wrapping_add(f);
            h[6] = h[6].wrapping_add(g);
            h[7] = h[7].wrapping_add(hh);
        }

        for (i, val) in h.iter().enumerate() {
            hash[i * 4..(i + 1) * 4].copy_from_slice(&val.to_be_bytes());
        }
        hash
    }

}

pub struct MemoryWatch {
    critical_regions: Mutex<Vec<CriticalRegion>>,
    integrity_failed: AtomicBool,
}

struct CriticalRegion {
    addr: usize,
    size: usize,
    expected_hash: [u8; 32],
}

impl MemoryWatch {
    pub fn new() -> Self {
        MemoryWatch {
            critical_regions: Mutex::new(Vec::with_capacity(HASH_CAPACITY)),
            integrity_failed: AtomicBool::new(false),
        }
    }

    /// Register a readable memory region for later integrity checks.
    ///
    /// # Safety
    /// `addr` must point to `size` readable bytes that remain allocated and
    /// unchanged in address until this `MemoryWatch` is dropped. The caller
    /// must also ensure concurrent mutation cannot create a data race.
    pub unsafe fn register_region(&self, addr: *const u8, size: usize) {
        let hash = ChallengeHandler::fast_region_hash(unsafe {
            std::slice::from_raw_parts(addr, size)
        });
        if let Ok(mut regions) = self.critical_regions.lock() {
            regions.push(CriticalRegion {
                addr: addr as usize,
                size,
                expected_hash: hash,
            });
        }
    }

    pub fn verify_all(&self) -> bool {
        if self.integrity_failed.load(Ordering::SeqCst) {
            return false;
        }
        let regions = match self.critical_regions.lock() {
            Ok(r) => r,
            Err(_) => return false,
        };
        for region in regions.iter() {
            let slice = unsafe {
                std::slice::from_raw_parts(region.addr as *const u8, region.size)
            };
            let current_hash = ChallengeHandler::fast_region_hash(slice);
            if current_hash != region.expected_hash {
                self.integrity_failed.store(true, Ordering::SeqCst);
                return false;
            }
        }
        true
    }
}

pub struct AttestationEngine {
    challenge_handler: ChallengeHandler,
    memory_watch: MemoryWatch,
    running: AtomicBool,
}

impl AttestationEngine {
    pub fn new(attestation_key: [u8; 32]) -> Self {
        AttestationEngine {
            challenge_handler: ChallengeHandler::new(attestation_key),
            memory_watch: MemoryWatch::new(),
            running: AtomicBool::new(false),
        }
    }

    pub fn start(self: &std::sync::Arc<Self>) {
        // At most one monitor thread. A repeated start must not spawn
        // additional loops that all share the same MemoryWatch.
        if self
            .running
            .compare_exchange(false, true, Ordering::SeqCst, Ordering::SeqCst)
            .is_err()
        {
            return;
        }
        // Capture a Weak, not an Arc. Holding a strong reference in the thread
        // creates a reference cycle: the engine can never be dropped, so Drop
        // can never clear `running` and the thread lives until process exit.
        let weak_engine = std::sync::Arc::downgrade(self);
        std::thread::spawn(move || {
            while let Some(engine) = weak_engine.upgrade() {
                if !engine.running.load(Ordering::Relaxed) {
                    break;
                }
                let delay_ms = {
                    let t = std::time::SystemTime::now()
                        .duration_since(std::time::UNIX_EPOCH)
                        .unwrap_or_default()
                        .as_nanos();
                    ((t % 4000) + 1000) as u64
                };
                drop(engine);
                std::thread::sleep(std::time::Duration::from_micros(delay_ms));

                let Some(engine) = weak_engine.upgrade() else {
                    break;
                };
                if !engine.running.load(Ordering::Relaxed) {
                    break;
                }
                if !engine.memory_watch.verify_all() {
                    crate::selfdestruct::scrub_and_exit(1);
                }
            }
        });
    }

    /// Combined measurement of every registered critical region's CURRENT
    /// contents.  Empty when no regions are registered — callers that need
    /// a meaningful attestation must check region coverage first.
    pub fn memory_measurement(&self) -> [u8; 32] {
        let mut combined = Vec::new();
        if let Ok(regions) = self.memory_watch.critical_regions.lock() {
            for region in regions.iter() {
                let slice = unsafe {
                    std::slice::from_raw_parts(region.addr as *const u8, region.size)
                };
                let h = ChallengeHandler::fast_region_hash(slice);
                combined.extend_from_slice(&h);
            }
        }
        crate::ledger::sha256(&combined)
    }

    pub fn registered_region_count(&self) -> usize {
        self.memory_watch
            .critical_regions
            .lock()
            .map(|r| r.len())
            .unwrap_or(0)
    }

    pub fn handle_challenge(&self, challenge: &[u8]) -> Vec<u8> {
        // Line audit LA-095: a keyed-but-unmeasured response proves only
        // possession of the artifact key, nothing about memory integrity.
        // The HMAC input now binds the CURRENT measurement of registered
        // critical regions, so a valid response attests the regions matched
        // their registered hashes at response time.
        let measurement = self.memory_measurement();
        let counter = CHALLENGE_COUNTER.fetch_add(1, Ordering::SeqCst);
        let mut response = Vec::with_capacity(64);
        response.extend_from_slice(&counter.to_le_bytes());
        let mut mac_input = Vec::with_capacity(8 + challenge.len() + 32);
        mac_input.extend_from_slice(&counter.to_le_bytes());
        mac_input.extend_from_slice(challenge);
        mac_input.extend_from_slice(&measurement);
        let mac = hmac_sha256(&self.challenge_handler.key, &mac_input);
        response.extend_from_slice(&mac);
        response
    }

    pub fn verify_integrity(&self) -> bool {
        self.memory_watch.verify_all()
    }

    /// Register a readable memory region for later integrity checks.
    ///
    /// # Safety
    /// See [`MemoryWatch::register_region`]. The region must remain valid and
    /// readable for the lifetime of this engine.
    pub unsafe fn register_critical_region(&self, addr: *const u8, size: usize) {
        unsafe { self.memory_watch.register_region(addr, size) };
    }
}

impl Drop for AttestationEngine {
    fn drop(&mut self) {
        self.running.store(false, Ordering::SeqCst);
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn test_challenge_response_roundtrip() {
        let handler = ChallengeHandler::new([0x42u8; 32]);
        let challenge = b"test challenge data";
        let response = handler.handle_challenge(challenge);
        assert!(response.len() >= 8);
        assert_ne!(response, vec![0u8; response.len()]);
    }

    #[test]
    fn test_challenge_counter_increments() {
        let handler = ChallengeHandler::new([0x42u8; 32]);
        let r1 = handler.handle_challenge(b"data");
        let r2 = handler.handle_challenge(b"data");
        assert_ne!(r1[..8], r2[..8]);
    }

    #[test]
    fn test_challenge_unique_per_input() {
        let handler = ChallengeHandler::new([0x42u8; 32]);
        let r1 = handler.handle_challenge(b"input1");
        let r2 = handler.handle_challenge(b"input2");
        assert_ne!(r1, r2);
    }

    #[test]
    fn test_fast_region_hash_deterministic() {
        let data = b"hello attestation";
        let h1 = ChallengeHandler::fast_region_hash(data);
        let h2 = ChallengeHandler::fast_region_hash(data);
        assert_eq!(h1, h2);
    }

    #[test]
    fn test_fast_region_hash_different() {
        let h1 = ChallengeHandler::fast_region_hash(b"data1");
        let h2 = ChallengeHandler::fast_region_hash(b"data2");
        assert_ne!(h1, h2);
    }

    #[test]
    fn test_memory_watch_register_and_verify() {
        let watch = MemoryWatch::new();
        let data = vec![0x42u8; 64];
        unsafe { watch.register_region(data.as_ptr(), data.len()) };
        assert!(watch.verify_all());
    }

    #[test]
    fn test_memory_watch_detects_tamper() {
        let watch = MemoryWatch::new();
        let mut data = vec![0x42u8; 64];
        unsafe { watch.register_region(data.as_ptr(), data.len()) };
        data[0] = 0xFF;
        assert!(!watch.verify_all());
    }

    #[test]
    fn test_attestation_engine_create() {
        let engine = AttestationEngine::new([0x42u8; 32]);
        assert!(!engine.running.load(Ordering::SeqCst));
    }

    #[test]
    fn test_attestation_engine_handle_challenge() {
        let engine = AttestationEngine::new([0x42u8; 32]);
        let response = engine.handle_challenge(b"test challenge");
        assert!(!response.is_empty());
    }

    #[test]
    fn test_attestation_engine_verify_integrity() {
        let engine = AttestationEngine::new([0x42u8; 32]);
        let data = 0x42u8;
        unsafe { engine.register_critical_region(&data, 1) };
        let result = engine.verify_integrity();
        assert!(result);
    }

    #[test]
    fn la095_response_binds_memory_measurement() {
        // Regression pin: responses must change when measured memory changes.
        // Two engines over regions with DIFFERENT contents produce different
        // responses to the same challenge.
        let mut region_a = [0x11u8; 32];
        let mut region_b = [0x22u8; 32];
        let e1 = AttestationEngine::new([0x42u8; 32]);
        let e2 = AttestationEngine::new([0x42u8; 32]);
        unsafe {
            e1.register_critical_region(region_a.as_ptr(), region_a.len());
            e2.register_critical_region(region_b.as_ptr(), region_b.len());
        }
        let r1 = e1.handle_challenge(b"same-challenge");
        let r2 = e2.handle_challenge(b"same-challenge");
        assert_ne!(r1, r2, "identical responses over different memory — measurement not bound");
        // keep regions alive and materialized for the duration -- the
        // engine reads them through raw pointers the compiler cannot see,
        // so an opaque barrier is required instead of a dead self-write
        std::hint::black_box(&region_a);
        std::hint::black_box(&region_b);
    }

    #[test]
    fn la095_same_memory_same_measurement() {
        // The measurement itself is deterministic for unchanged memory:
        // same region contents → same measurement.
        let region = [0x77u8; 16];
        let e = AttestationEngine::new([0x42u8; 32]);
        unsafe {
            e.register_critical_region(region.as_ptr(), region.len());
        }
        let m1 = e.memory_measurement();
        let m2 = e.memory_measurement();
        assert_eq!(m1, m2);
        assert_ne!(m1, [0u8; 32], "measurement must cover region content");
    }

    #[test]
    fn la095_verify_detects_region_tampering() {
        // The pre-existing memory-watch contract: mutating a registered
        // region flips verify_integrity to false.  Pinned here because
        // LA-095 makes attestation depend on it end-to-end.
        let mut region = [0x33u8; 16];
        let e = AttestationEngine::new([0x42u8; 32]);
        unsafe {
            e.register_critical_region(region.as_ptr(), region.len());
        }
        assert!(e.verify_integrity());
        region[0] ^= 0xFF;
        // the mutation is read by the engine through a raw pointer; the
        // barrier keeps the compiler from treating the write as dead
        std::hint::black_box(&region);
        assert!(!e.verify_integrity(), "tampered region must fail verification");
    }

    #[test]
    fn la095_region_count_reported() {
        let region = [0x44u8; 8];
        let e = AttestationEngine::new([0x42u8; 32]);
        assert_eq!(e.registered_region_count(), 0);
        unsafe {
            e.register_critical_region(region.as_ptr(), region.len());
        }
        assert_eq!(e.registered_region_count(), 1);
    }

}


// ---------------------------------------------------------------------------
// Global engine registry (Line audit LA-095)
//
// lib.rs installs the initialized engine here at runtime init.  The registry
// is what makes attestation honest: challenges answered through the global
// engine cover the regions registered at startup, not an ephemeral engine
// with zero regions.  OnceLock never releases the Arc, so the monitor thread
// keeps upgrading its Weak for the process lifetime (the LA-093 semantics).
// ---------------------------------------------------------------------------

static GLOBAL_ENGINE: std::sync::OnceLock<std::sync::Arc<AttestationEngine>> =
    std::sync::OnceLock::new();

pub fn install_global_engine(engine: std::sync::Arc<AttestationEngine>) -> bool {
    GLOBAL_ENGINE.set(engine).is_ok()
}

pub fn global_engine() -> Option<std::sync::Arc<AttestationEngine>> {
    GLOBAL_ENGINE.get().cloned()
}
