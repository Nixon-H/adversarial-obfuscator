//! Family-2 benchmark target payload: the keystream/seal semantic contract
//! re-implemented in Rust. Byte-identical contract to the family-1 target:
//!   keystream(seed, n) = SHA256(KEY || seed || counter_be32) stream
//!   seal(data, nonce)  = HMAC-SHA256(KEY||nonce, body)[:16] || (data XOR ks)
//!   main prints "SEALED <hex>" of seal(b"plugin-payload", b"n"*16)[:32 hex chars]
//! The target key is injected at build time by the protector driver through
//! the FAM2_TARGET_KEY_HEX environment variable (compile-time env), so no key
//! material ever lives in this source tree.
use hmac::{Hmac, Mac};
use sha2::{Digest, Sha256};

const KEY_HEX: &str = env!("FAM2_TARGET_KEY_HEX");

fn key() -> Vec<u8> {
    (0..KEY_HEX.len())
        .step_by(2)
        .map(|i| u8::from_str_radix(&KEY_HEX[i..i + 2], 16).expect("key hex"))
        .collect()
}

fn keystream(seed: &[u8], n: usize) -> Vec<u8> {
    let k = key();
    let mut out = Vec::with_capacity(n + 32);
    let mut counter: u32 = 0;
    while out.len() < n {
        let mut h = Sha256::new();
        h.update(&k);
        h.update(seed);
        h.update(counter.to_be_bytes());
        out.extend_from_slice(&h.finalize());
        counter += 1;
    }
    out.truncate(n);
    out
}

fn seal(data: &[u8], nonce: &[u8]) -> Vec<u8> {
    let ks = keystream(nonce, data.len() + 32);
    let body: Vec<u8> = data.iter().zip(ks.iter()).map(|(a, b)| a ^ b).collect();
    let k = key();
    let mut mac_material = k.clone();
    mac_material.extend_from_slice(nonce);
    let mut mac = <Hmac<Sha256> as Mac>::new_from_slice(&mac_material).expect("hmac");
    mac.update(&body);
    let tag = mac.finalize().into_bytes();
    let mut out = Vec::with_capacity(16 + body.len());
    out.extend_from_slice(&tag[..16]);
    out.extend_from_slice(&body);
    out
}

fn hex_encode(b: &[u8]) -> String {
    b.iter().map(|x| format!("{:02x}", x)).collect()
}

fn main() {
    let sealed = seal(b"plugin-payload", &[b'n'; 16]);
    let hexed = hex_encode(&sealed);
    println!("SEALED {}", &hexed[..32]);
}
