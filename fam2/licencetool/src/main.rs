//! Family-2 licence tooling: ed25519 keypair generation and licence signing.
//! Operator-side only. Licence container format (byte-exact):
//!   line 1: hex(ed25519 signature over body bytes)
//!   line 2+: canonical licence body (compact JSON, UTF-8, no trailing newline)
use ed25519_dalek::{Signer, SigningKey};
use rand::RngCore;

fn hex_encode(b: &[u8]) -> String {
    b.iter().map(|x| format!("{:02x}", x)).collect()
}

fn main() {
    let args: Vec<String> = std::env::args().collect();
    match args.get(1).map(|s| s.as_str()) {
        Some("keygen") => {
            // usage: keygen <out-secret-hex-file> <out-verify-hex-file>
            let mut seed = [0u8; 32];
            rand::rngs::OsRng.fill_bytes(&mut seed);
            let sk = SigningKey::from_bytes(&seed);
            let vk = sk.verifying_key();
            std::fs::write(&args[2], hex_encode(&seed)).expect("write secret");
            std::fs::write(&args[3], hex_encode(&vk.to_bytes())).expect("write verify");
            eprintln!("licencetool keygen: keypair written (secret mode 0600 expected of driver)");
        }
        Some("sign") => {
            // usage: sign <secret-hex-file> <body-file> <out-licence-file>
            let secret_hex = std::fs::read_to_string(&args[2]).expect("read secret");
            let mut seed = [0u8; 32];
            let bytes: Vec<u8> = (0..secret_hex.trim().len())
                .step_by(2)
                .map(|i| u8::from_str_radix(&secret_hex.trim()[i..i + 2], 16).expect("hex"))
                .collect();
            seed.copy_from_slice(&bytes);
            let sk = SigningKey::from_bytes(&seed);
            let body = std::fs::read(&args[3]).expect("read body");
            let sig = sk.sign(&body);
            let mut out = hex_encode(&sig.to_bytes());
            out.push('\n');
            out.push_str(std::str::from_utf8(&body).expect("body utf8"));
            std::fs::write(&args[4], out).expect("write licence");
            eprintln!("licencetool sign: licence written");
        }
        _ => {
            eprintln!("usage: licencetool keygen|sign ...");
            std::process::exit(2);
        }
    }
}
