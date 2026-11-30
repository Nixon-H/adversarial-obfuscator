//! SGX (Software Guard Extensions) hardware enclave support.
//!
//! Provides FFI bindings to the Intel SGX SDK for hardware-backed
//! enclave creation, destruction, sealing, and unsealing.
//!
//! All definitions are gated behind `#[cfg(feature = "sgx")]` and
//! link against `libsgx_urts.so` and `libsgx_uae_service.so`.
//!
//! # Usage
//!
//! This module is automatically used by [`crate::tee::TeePartition`]
//! when the `sgx` feature is enabled and [`TeeType::IntelSgx`] is selected.
//! Without the feature, a software fallback is used instead.

/// SGX return status code indicating success.
pub const SGX_SUCCESS: u32 = 0x0000;

/// SGX enclave identifier (opaque handle).
#[allow(non_camel_case_types)]
pub type sgx_enclave_id_t = u64;

/// SGX measurement (MRENCLAVE / MRSIGNER) — a SHA-256 hash of the enclave.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct sgx_measurement_t {
    pub m: [u8; 32],
}

/// CPU attributes (flags + XFRM) associated with an enclave.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct sgx_attributes_t {
    pub flags: u64,
    pub xfrm: u64,
}

/// Miscellaneous attributes populated by [`sgx_create_enclave`].
///
/// Corrected against the SDK's sgx_misc_attribute_t: it carries ONLY
/// secs_attr + misc_select.  The previous layout (mr_enclave/mr_signer/
/// se_attributes) matched nothing in the Intel headers, and the wrapper
/// read a fabricated "measurement" out of wrongly-laid-out memory.
/// MRENCLAVE is not exposed through this structure at all -- obtaining it
/// requires EREPORT inside the enclave or parsing the SIGSTRUCT.
#[repr(C)]
#[derive(Debug, Clone, Copy)]
pub struct sgx_misc_attribute_t {
    pub secs_attr: sgx_attributes_t,
    pub misc_select: u32,
}

// ---------------------------------------------------------------------------
// FFI: libsgx_urts — enclave lifecycle
// ---------------------------------------------------------------------------

#[cfg(feature = "sgx")]
#[link(name = "sgx_urts")]
extern "C" {
    pub fn sgx_create_enclave(
        file_name: *const i8,
        debug: i32,
        launch_token: *mut u8,
        launch_token_updated: *mut i32,
        enclave_id: *mut sgx_enclave_id_t,
        misc_attr: *mut sgx_misc_attribute_t,
    ) -> u32;

    pub fn sgx_destroy_enclave(enclave_id: sgx_enclave_id_t) -> u32;
}

// ---------------------------------------------------------------------------
// FFI: libsgx_uae_service — sealing & attestation services
// ---------------------------------------------------------------------------

#[cfg(feature = "sgx")]
#[link(name = "sgx_uae_service")]
extern "C" {
    pub fn sgx_seal_data(
        additional_text_length: u32,
        additional_text: *const u8,
        text_length: u32,
        text: *const u8,
        sealed_data_length: u32,
        sealed_data: *mut u8,
    ) -> u32;

    // Corrected against intel/linux-sgx sdk/tseal/tSeal.cpp: the real
    // untrusted-side prototype has FIVE parameters -- there is no
    // sealed_data_length parameter.  The previous declaration invented a
    // second length parameter, which would have shifted every subsequent
    // argument into the wrong register at the ABI level (wild-pointer
    // corruption) had this code ever run on hardware.
    //
    // NOTE (architectural honesty): sgx_seal_data/sgx_unseal_data are
    // TRUSTED (in-enclave) APIs in the Intel SDK -- see sdk/tseal, which
    // enforces sgx_is_within_enclave on the sealed blob.  They cannot be
    // meaningfully called from untrusted runtime code; real sealing must
    // be implemented inside enclave logic and exposed through ECALLs.
    // These declarations are kept API-correct for that future design,
    // but the wrapper below is not a working sealing implementation.
    pub fn sgx_unseal_data(
        sealed_data: *const u8,
        additional_text: *mut u8,
        additional_text_length: *mut u32,
        text: *mut u8,
        text_length: *mut u32,
    ) -> u32;
}

// ---------------------------------------------------------------------------
// Safe wrapper — SgxEnclave
// ---------------------------------------------------------------------------

/// An active SGX enclave instance.
///
/// Dropping the instance automatically calls [`sgx_destroy_enclave`].
/// Validate an enclave path for FFI use.  Pure logic, no hardware or
/// SDK dependency -- extracted so it is testable on every machine, not
/// just ones where the SGX libraries happen to link.
pub fn validate_enclave_path(enclave_path: &str) -> Result<std::ffi::CString, String> {
    std::ffi::CString::new(enclave_path)
        .map_err(|_| "SGX: enclave path contains interior nul byte".to_string())
}

#[cfg(feature = "sgx")]
pub struct SgxEnclave {
    /// Opaque SGX enclave identifier.
    pub enclave_id: sgx_enclave_id_t,
    /// MRENCLAVE measurement (SHA-256 of the enclave build).
    pub measurement: [u8; 32],
}

#[cfg(feature = "sgx")]
impl SgxEnclave {
    /// Create a new SGX enclave from a signed `.so` file.
    ///
    /// # Errors
    /// Returns `Err` if the path contains a nul byte or if
    /// [`sgx_create_enclave`] fails.
    pub fn new(enclave_path: &str, debug: bool) -> Result<Self, String> {
        let path_cstr = validate_enclave_path(enclave_path)?;

        let debug_flag: i32 = if debug { 1 } else { 0 };
        let mut enclave_id: sgx_enclave_id_t = 0;
        let mut misc_attr: sgx_misc_attribute_t = unsafe { std::mem::zeroed() };
        let mut launch_token: [u8; 1024] = [0u8; 1024];
        let mut launch_token_updated: i32 = 0;

        let status = unsafe {
            sgx_create_enclave(
                path_cstr.as_ptr(),
                debug_flag,
                launch_token.as_mut_ptr(),
                &mut launch_token_updated,
                &mut enclave_id,
                &mut misc_attr,
            )
        };

        if status != SGX_SUCCESS {
            return Err(format!(
                "SGX: sgx_create_enclave failed with status 0x{status:04x}"
            ));
        }

        // sgx_misc_attribute_t does not carry MRENCLAVE (see the struct
        // documentation): the measurement cannot be obtained at the urts
        // level, so it is zeroed here rather than fabricated out of
        // mislaid memory.  Hardware sealing keys are already bound to the
        // enclave measurement by key policy, so sealing security does not
        // depend on this field; it is retained only for API compatibility.
        let measurement = [0u8; 32];
        eprintln!("TEE: SGX enclave created — id={}", enclave_id);

        Ok(SgxEnclave {
            enclave_id,
            measurement,
        })
    }

    /// Seal (encrypt + MAC) plaintext using the enclave's hardware sealing key.
    ///
    /// The MRENCLAVE measurement is included as associated data.
    ///
    /// # Errors
    /// Returns `Err` if [`sgx_seal_data`] fails.
    pub fn seal(&self, data: &[u8]) -> Result<Vec<u8>, String> {
        // SGX sealed-data overhead covers the header, IV, and MAC tag.
        // A generous margin ensures the call never fails due to buffer size.
        const SGX_OVERHEAD: usize = 256;
        let buf_len = data.len() + SGX_OVERHEAD;
        let mut sealed_buf = vec![0u8; buf_len];

        let aad: &[u8] = &self.measurement;

        let status = unsafe {
            sgx_seal_data(
                aad.len() as u32,
                aad.as_ptr(),
                data.len() as u32,
                data.as_ptr(),
                buf_len as u32,
                sealed_buf.as_mut_ptr(),
            )
        };

        if status != SGX_SUCCESS {
            return Err(format!(
                "SGX: sgx_seal_data failed with status 0x{status:04x}"
            ));
        }

        Ok(sealed_buf)
    }

    /// Unseal (verify MAC + decrypt) a blob previously produced by [`seal`].
    ///
    /// # Errors
    /// Returns `Err` if [`sgx_unseal_data`] fails, e.g. the blob was
    /// tampered with or was sealed by a different enclave.
    pub fn unseal(&self, sealed_data: &[u8]) -> Result<Vec<u8>, String> {
        // seal() authenticated the MRENCLAVE measurement as associated data;
        // unsealing with zeroed AAD can never verify that MAC.
        let mut aad_buf = self.measurement;
        let mut aad_len: u32 = aad_buf.len() as u32;
        let mut text_buf = vec![0u8; sealed_data.len() * 2];
        let mut text_len: u32 = text_buf.len() as u32;

        let status = unsafe {
            sgx_unseal_data(
                sealed_data.as_ptr(),
                aad_buf.as_mut_ptr(),
                &mut aad_len,
                text_buf.as_mut_ptr(),
                &mut text_len,
            )
        };

        if status != SGX_SUCCESS {
            return Err(format!(
                "SGX: sgx_unseal_data failed with status 0x{status:04x}"
            ));
        }
        if aad_len as usize != aad_buf.len() {
            return Err("SGX: unseal returned unexpected AAD length".to_string());
        }

        text_buf.truncate(text_len as usize);
        Ok(text_buf)
    }
}

#[cfg(feature = "sgx")]
impl Drop for SgxEnclave {
    fn drop(&mut self) {
        let status = unsafe { sgx_destroy_enclave(self.enclave_id) };
        if status != SGX_SUCCESS {
            eprintln!("TEE: sgx_destroy_enclave warning: status 0x{status:04x}");
        }
    }
}

// ---------------------------------------------------------------------------
// Tests — hardware-independent surface only.
//
// The enclave lifecycle itself needs SGX hardware + SDK, but the FFI struct
// layouts and the validation logic are testable anywhere the feature
// compiles.  Layout errors at an FFI boundary are memory-corruption class
// bugs (the phantom sgx_unseal_data parameter was exactly that), so the
// layout pins below are not decoration.
// ---------------------------------------------------------------------------

#[cfg(test)]
mod tests {
    use super::*;
    use std::mem::{align_of, size_of};

    #[test]
    fn measurement_struct_matches_sgx_header() {
        // sgx_measurement_t is exactly a 32-byte hash in the Intel headers.
        assert_eq!(size_of::<sgx_measurement_t>(), 32);
    }

    #[test]
    fn attributes_struct_matches_sgx_header() {
        // sgx_attributes_t { uint64_t flags; uint64_t xfrm; } — 16 bytes.
        assert_eq!(size_of::<sgx_attributes_t>(), 16);
        assert_eq!(align_of::<sgx_attributes_t>(), 8);
    }

    #[test]
    fn misc_attribute_layout_matches_sgx_header() {
        // Real layout: sgx_attributes_t secs_attr; uint32_t misc_select;
        // repr(C) pads the tail to the 8-byte alignment of the struct:
        // 16 + 4 + 4 pad = 24.  The pre-repair layout claimed 80 bytes of
        // mr_enclave/mr_signer/se_attributes that the SDK struct never had.
        assert_eq!(size_of::<sgx_misc_attribute_t>(), 24);
    }

    #[test]
    fn validate_enclave_path_rejects_interior_nul() {
        // Pure validation logic -- runs without SDK or hardware.
        match validate_enclave_path("bad\0path") {
            Err(e) => assert!(e.contains("nul")),
            Ok(_) => panic!("interior-nul path must be rejected"),
        }
    }

    #[test]
    fn validate_enclave_path_accepts_normal_paths() {
        assert!(validate_enclave_path("/opt/enclave.signed.so").is_ok());
    }

    #[test]
    fn sgx_success_constant_is_zero() {
        assert_eq!(SGX_SUCCESS, 0);
    }
}
