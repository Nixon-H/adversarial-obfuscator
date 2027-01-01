//! Family-2 protected artifact: a statically-linked Rust launcher embedding
//! the benchmark payload as an XChaCha20-Poly1305-encrypted executable image.
//!
//! Protection semantics (the invariant shared with family-1):
//!  - the payload decryption key is NOT artifact-resident and is not derivable
//!    from artifact-resident material;
//!  - the key derives at runtime from provisioned factors (signed licence key
//!    material, release pin, seal shard) under an all-factors-required
//!    HKDF-SHA512 combiner with per-factor domain separation;
//!  - the ed25519 licence-signature gate is client-side enforcement friction,
//!    patchable in principle — it is not the confidentiality boundary;
//!  - correct provisioning yields legitimate execution of the embedded payload
//!    via memfd_create + fexecve: plaintext never touches disk.
//!
//! Embedded build-time constants are injected by the protector driver into
//! blob.rs (generated); see protector/.
use chacha20poly1305::aead::{Aead, KeyInit};
use chacha20poly1305::{XChaCha20Poly1305, XNonce};
use ed25519_dalek::{Signature, Verifier, VerifyingKey};
use hkdf::Hkdf;
use sha2::Sha512;
use std::io::Write;

mod blob;

fn hex_decode(s: &str) -> Option<Vec<u8>> {
    let s = s.trim();
    if s.len() % 2 != 0 || s.is_empty() {
        return None;
    }
    (0..s.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&s[i..i + 2], 16).ok())
        .collect()
}

fn read_trimmed(path: &str) -> Option<Vec<u8>> {
    std::fs::read_to_string(path).ok().map(|s| s.trim().as_bytes().to_vec())
}

/// Anti-analysis friction: refuse when a tracer is already attached.
/// Deliberately minimal — documented in the paper as patchable enforcement,
/// not part of the confidentiality boundary.
fn tracer_attached() -> bool {
    // Non-destructive TracerPid probe rather than PTRACE_TRACEME: TRACEME
    // state persists across the memfd execve and would freeze the payload
    // waiting for a tracer that does not exist (verified in first smoke).
    std::fs::read_to_string("/proc/self/status")
        .ok()
        .and_then(|s| {
            s.lines()
                .find(|l| l.starts_with("TracerPid:"))
                .and_then(|l| l.split(':').nth(1).map(|v| v.trim().to_string()))
        })
        .map(|v| v != "0")
        .unwrap_or(false)
}

struct Factors {
    licence_key_material: Vec<u8>,
    pin: Vec<u8>,
    shard: Vec<u8>,
}

fn load_factors() -> Result<Factors, String> {
    let licence_path = std::env::var("FAM2_LICENCE").unwrap_or_else(|_| "licence.json".into());
    let licence_raw = std::fs::read(&licence_path)
        .map_err(|_| format!("licence not readable at {}", licence_path))?;
    // Licence container: hex(ed25519 signature) newline canonical licence body.
    // The body is compact JSON containing a "key_material" hex field. We parse
    // minimally and verify the signature over the exact body bytes.
    let text = String::from_utf8(licence_raw).map_err(|_| "licence not utf8".to_string())?;
    let mut parts = text.splitn(2, '\n');
    let sig_hex = parts.next().unwrap_or("");
    let body = parts.next().ok_or("licence body missing")?;
    let verify_key = VerifyingKey::from_bytes(&blob::LICENCE_VERIFY_KEY)
        .map_err(|_| "embedded verify key invalid".to_string())?;
    let sig_bytes = hex_decode(sig_hex).ok_or("licence signature not hex")?;
    let sig_arr: [u8; 64] = sig_bytes.try_into().map_err(|_| "licence signature length")?;
    let signature = Signature::from_bytes(&sig_arr);
    verify_key
        .verify(body.as_bytes(), &signature)
        .map_err(|_| "licence signature verification failed".to_string())?;
    let km_hex = extract_json_hex(body, "key_material").ok_or("key_material missing in licence")?;
    let licence_key_material = hex_decode(&km_hex).ok_or("key_material not hex")?;

    let pin_path = std::env::var("FAM2_PIN_FILE").unwrap_or_else(|_| "release.pin.hex".into());
    let shard_path = std::env::var("FAM2_SHARD_FILE").unwrap_or_else(|_| "nx_seal_shard.hex".into());
    let pin = read_trimmed(&pin_path).ok_or(format!("pin not readable at {}", pin_path))?;
    let shard = read_trimmed(&shard_path).ok_or(format!("shard not readable at {}", shard_path))?;
    Ok(Factors { licence_key_material, pin, shard })
}

fn extract_json_hex(body: &str, field: &str) -> Option<String> {
    let needle = format!("\"{}\":\"", field);
    let start = body.find(&needle)? + needle.len();
    let rest = &body[start..];
    let end = rest.find('"')?;
    Some(rest[..end].to_string())
}

fn derive_key(f: &Factors) -> [u8; 32] {
    // All-factors-required KDF combiner: ordered concatenated factor
    // transcripts with per-factor domain-separation labels, HKDF-SHA512.
    let mut ikm = Vec::new();
    for (label, value) in [
        ("fam2-factor-v1:licence", &f.licence_key_material),
        ("fam2-factor-v1:pin", &f.pin),
        ("fam2-factor-v1:shard", &f.shard),
    ] {
        ikm.extend_from_slice(label.as_bytes());
        ikm.push(0u8);
        ikm.extend_from_slice(value);
        ikm.push(0xffu8);
    }
    let hk = Hkdf::<Sha512>::new(Some(&blob::KDF_SALT), &ikm);
    let mut key = [0u8; 32];
    hk.expand(b"fam2-payload-key-v1", &mut key).expect("hkdf expand");
    key
}

fn execute_payload(image: &[u8]) -> ! {
    unsafe {
        let fd = libc::memfd_create(b"fam2-payload\0".as_ptr() as *const libc::c_char, 0);
        if fd < 0 {
            eprintln!("memfd_create failed");
            std::process::exit(70);
        }
        let mut written = 0usize;
        while written < image.len() {
            let n = libc::write(fd, image[written..].as_ptr() as *const libc::c_void, image.len() - written);
            if n <= 0 {
                eprintln!("memfd write failed");
                std::process::exit(70);
            }
            written += n as usize;
        }
        let path = format!("/proc/self/fd/{}", fd);
        let cpath = std::ffi::CString::new(path).unwrap();
        let argv0 = std::ffi::CString::new("fam2-payload").unwrap();
        let null_env = std::ffi::CString::new("FAM2_EXEC=1").unwrap();
        let argv = [argv0.as_ptr(), std::ptr::null()];
        let envp = [null_env.as_ptr(), std::ptr::null()];
        libc::execve(cpath.as_ptr(), argv.as_ptr(), envp.as_ptr());
        eprintln!("execve failed");
        std::process::exit(70);
    }
}

fn main() {
    if tracer_attached() {
        eprintln!("execution environment refused");
        std::process::exit(78);
    }
    let factors = match load_factors() {
        Ok(f) => f,
        Err(e) => {
            eprintln!("provisioning refused: {}", e);
            std::process::exit(78);
        }
    };
    let key = derive_key(&factors);
    let cipher = XChaCha20Poly1305::new((&key).into());
    let nonce = XNonce::from_slice(&blob::PAYLOAD_NONCE);
    let image = match cipher.decrypt(nonce, blob::PAYLOAD_CIPHERTEXT.as_ref()) {
        Ok(pt) => pt,
        Err(_) => {
            eprintln!("provisioning refused: factor mismatch");
            std::process::exit(78);
        }
    };
    // Best-effort erasure of the derived key before exec replaces the image.
    let mut k = key;
    for b in k.iter_mut() {
        unsafe { std::ptr::write_volatile(b, 0) };
    }
    std::io::stderr().flush().ok();
    execute_payload(&image);
}
