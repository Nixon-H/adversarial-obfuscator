use std::path::Path;
use std::process::Command;

/// `Path::canonicalize` on Windows yields verbatim paths (`\\?\D:\...`).
/// Those are correct for the Win32 API but unusable for the MinGW
/// toolchain: gcc re-serializes argv for cc1 through a POSIX-flavoured
/// quoting layer the verbatim prefix does not survive, surfacing as
/// `cc1.exe: fatal error: \\simd_vm.c: No such file or directory` — the
/// windows `make relay` failures of 2026-12-11/14.  Strip the prefix when
/// the path does not need verbatim semantics (the same rule the `dunce`
/// crate implements) and keep it otherwise, because stripping a path that
/// genuinely needs it would silently reparse to a different file.
#[cfg(windows)]
fn strip_verbatim_prefix(canon: std::path::PathBuf) -> std::path::PathBuf {
    let s = canon.to_string_lossy();
    let stripped = if let Some(rest) = s.strip_prefix(r"\\?\UNC\") {
        format!(r"\\{rest}")
    } else if let Some(rest) = s.strip_prefix(r"\\?\") {
        rest.to_string()
    } else {
        return canon;
    };
    // Verbatim semantics are load-bearing for overlong paths and for any
    // component ending in a dot or space — those reparse to different
    // files without the prefix, so keep them verbatim (and let the
    // toolchain fail loudly rather than compile the wrong file).
    let needs_verbatim = stripped.len() >= 240
        || stripped.split('\\').any(|comp| comp.ends_with(['.', ' ']));
    if needs_verbatim {
        return canon;
    }
    std::path::PathBuf::from(stripped)
}

fn main() {
    let native_dir = match Path::new("../native").canonicalize() {
        Ok(p) => {
            #[cfg(windows)]
            let p = strip_verbatim_prefix(p);
            p
        }
        Err(_) => return,
    };
    let simd_src = native_dir.join("simd_vm.c");
    if !simd_src.exists() {
        return;
    }

    println!("cargo:rerun-if-changed={}", simd_src.display());
    // Line audit LA-068: simd_vm.c includes simd_vm.h, but the header was
    // never declared a dependency — editing it left the stale object file
    // linked in with inconsistent ABI/layout assumptions.
    let simd_hdr = simd_src.with_extension("h");
    if simd_hdr.exists() {
        println!("cargo:rerun-if-changed={}", simd_hdr.display());
    }

    let out_dir = std::env::var("OUT_DIR").unwrap();
    let obj_path = Path::new(&out_dir).join("simd_vm.o");

    let target = std::env::var("TARGET").unwrap_or_default();
    let (default_cc, default_ar, x86_sse) = if target.starts_with("x86_64-pc-windows-gnu") {
        ("x86_64-w64-mingw32-gcc", "x86_64-w64-mingw32-ar", true)
    } else if target.starts_with("aarch64-unknown-linux-gnu") {
        ("aarch64-linux-gnu-gcc", "aarch64-linux-gnu-ar", false)
    } else if target.contains("musl") {
        ("musl-gcc", "ar", target.starts_with("x86_64"))
    } else {
        ("gcc", "ar", target.starts_with("x86_64"))
    };
    let cc = std::env::var("CC").unwrap_or_else(|_| default_cc.to_string());
    let ar = std::env::var("AR").unwrap_or_else(|_| default_ar.to_string());
    let mut compile = Command::new(&cc);
    compile.args(["-c", "-O2", "-fPIC"]);
    if x86_sse {
        compile.arg("-msse4.1");
    }
    let status = compile
        .args([
            "-o",
            &obj_path.to_string_lossy(),
            &simd_src.to_string_lossy(),
        ])
        .status()
        .expect("failed to compile simd_vm.c");

    if !status.success() {
        panic!("simd_vm.c compilation failed");
    }

    let lib_path = Path::new(&out_dir).join("libsimd_vm.a");
    let ar_status = Command::new(&ar)
        .args(["rcs", &lib_path.to_string_lossy(), &obj_path.to_string_lossy()])
        .status()
        .expect("failed to create static lib");

    if !ar_status.success() {
        panic!("ar failed");
    }

    println!("cargo:rustc-link-search=native={}", out_dir);
    println!("cargo:rustc-link-lib=static=simd_vm");
    println!("cargo:archive={}", lib_path.display());
}
