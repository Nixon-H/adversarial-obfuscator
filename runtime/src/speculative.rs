#[allow(static_mut_refs)]
pub static mut SPEC_POISON_BUF: [u8; 4096] = [0u8; 4096];

#[allow(static_mut_refs)]
pub static mut SPEC_STATE: u64 = 0;

#[allow(static_mut_refs)]
pub static mut SPEC_SCRATCH: u64 = 0;

#[cfg(test)]
#[allow(static_mut_refs)]
mod tests {
    use super::*;
    use std::sync::Mutex;

    // LA-077: cargo runs tests in parallel threads by default while every
    // test here mutates the SAME shared `static mut` state -- an init
    // assertion could observe another test's in-flight mutation and fail
    // depending purely on scheduling.  All critical sections are now
    // serialized behind one test mutex, and mutating tests restore the
    // zero state before releasing it so the initialized-state assertions
    // are deterministic under any interleaving.
    static SPEC_TEST_LOCK: Mutex<()> = Mutex::new(());

    #[test]
    fn test_spec_poison_buf_size() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            assert_eq!(SPEC_POISON_BUF.len(), 4096);
        }
    }

    #[test]
    fn test_spec_state_initialized() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            assert_eq!(SPEC_STATE, 0);
        }
    }

    #[test]
    fn test_spec_scratch_initialized() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            assert_eq!(SPEC_SCRATCH, 0);
        }
    }

    #[test]
    fn test_spec_poison_buf_mutable() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            SPEC_POISON_BUF[0] = 0xAB;
            assert_eq!(SPEC_POISON_BUF[0], 0xAB);
            SPEC_POISON_BUF[0] = 0;
        }
    }

    #[test]
    fn test_spec_state_mutable() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            SPEC_STATE = 0xDEADBEEF;
            assert_eq!(SPEC_STATE, 0xDEADBEEF);
            SPEC_STATE = 0;
        }
    }

    #[test]
    fn test_spec_scratch_mutable() {
        let _guard = SPEC_TEST_LOCK.lock().unwrap();
        unsafe {
            SPEC_SCRATCH = 0xCAFEBABE;
            assert_eq!(SPEC_SCRATCH, 0xCAFEBABE);
            SPEC_SCRATCH = 0;
        }
    }
}
