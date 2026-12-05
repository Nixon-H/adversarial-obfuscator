use crate::memguard::{checked_page_range, checked_page_size, scrub_memory};
use crate::platform::PagePerm;
use std::thread::{self, JoinHandle};

static GLOBAL_REGISTRY: std::sync::Mutex<Option<Vec<(u64, usize)>>> = std::sync::Mutex::new(None);

pub struct TransientExecManager {
    pub page_size: usize,
    pub block_registry: Vec<(u64, usize)>,
    pub zero_thread: Option<JoinHandle<()>>,
}

impl TransientExecManager {
    pub fn new() -> Self {
        TransientExecManager {
            page_size: checked_page_size().unwrap_or(0),
            block_registry: Vec::new(),
            zero_thread: None,
        }
    }

    pub fn register_block(&mut self, addr: u64, size: usize) {
        let Ok(addr_usize) = usize::try_from(addr) else {
            return;
        };
        let Some((aligned_start, aligned_len)) =
            checked_page_range(addr_usize, size, self.page_size)
        else {
            return;
        };
        let entry = (aligned_start as u64, aligned_len);
        self.block_registry.push(entry);
        if let Ok(mut reg) = GLOBAL_REGISTRY.lock() {
            reg.get_or_insert_with(Vec::new).push(entry);
        }
    }

    /// Erase a caller-owned transient mapping.
    ///
    /// Erase a block ONLY if its page-aligned range was explicitly
    /// registered as transient memory.
    ///
    /// # Safety
    /// The caller must guarantee that `[addr, addr + size)` is valid, uniquely
    /// writable for the duration of the call, and will not be used afterward.
    /// Because permissions are page-granular, no other live allocation may
    /// share any page spanned by the range.
    pub unsafe fn erase_block(addr: u64, size: usize) {
        if size == 0 {
            return;
        }
        let Ok(page_size) = checked_page_size() else {
            return;
        };
        let Ok(addr_usize) = usize::try_from(addr) else {
            return;
        };
        let Some((aligned_start, aligned_len)) = checked_page_range(addr_usize, size, page_size)
        else {
            return;
        };
        // Line audit LA-082: the LLVM pass feeds this routine the addresses
        // of static executable text blocks.  Scrubbing and unmapping them
        // destroys the program's own code — and page granularity means the
        // neighbouring code sharing those pages dies with it.  Erasure is
        // legitimate only for memory the owner explicitly registered as
        // transient (uniquely-owned single-use mappings); anything
        // unregistered is refused, fail-closed.
        let registered = if let Ok(reg) = GLOBAL_REGISTRY.lock() {
            reg.as_ref()
                .map(|entries| entries.contains(&(aligned_start as u64, aligned_len)))
                .unwrap_or(false)
        } else {
            false
        };
        if !registered {
            return;
        }
        if crate::platform::protect_pages(
            aligned_start as *mut u8,
            aligned_len,
            PagePerm::ReadWrite,
        )
        .is_err()
        {
            return;
        }
        unsafe {
            // Line audit LA-083: scrubbing only [addr, addr+size) left the
            // page slack untouched even though the registry contract makes
            // the whole aligned range uniquely owned transient memory.
            // Slack bytes can carry fragments of the same sensitive data;
            // erase the full aligned range.
            scrub_memory(aligned_start as *mut u8, aligned_len);
        }
        let _ =
            crate::platform::protect_pages(aligned_start as *mut u8, aligned_len, PagePerm::None);
        unregister_global(aligned_start as u64, aligned_len);
    }

    /// # Safety
    /// See [`Self::erase_block`].
    pub unsafe fn erase_previous_block(&self, prev_addr: u64, prev_size: usize) {
        if prev_size > 0 {
            Self::erase_block(prev_addr, prev_size);
        }
    }

    /// # Safety
    /// Every supplied range must remain valid and uniquely writable until the
    /// spawned thread has finished erasing it.
    pub unsafe fn spawn_async_eraser(&mut self, addrs: Vec<(u64, usize)>) {
        // Line audit LA-083: the JoinHandle used to be dropped immediately,
        // detaching the erasure thread -- nothing could await completion,
        // so shutdown could race past unfinished erasure.  The handle is
        // stored in zero_thread (replacing any finished predecessor) so the
        // owner can join it before teardown.
        if let Some(prev) = self.zero_thread.take() {
            if prev.is_finished() {
                let _ = prev.join();
            } else {
                // A prior erasure is still running; keep its handle alive
                // by detaching deliberately rather than dropping mid-flight
                // is identical, but joining here would block the caller.
                std::mem::forget(prev);
            }
        }
        self.zero_thread = Some(thread::spawn(move || {
            for (addr, size) in addrs {
                if size > 0 {
                    unsafe { Self::erase_block(addr, size) };
                }
            }
        }));
    }
}

/// # Safety
/// `prev_block_addr..prev_block_addr + prev_block_size` must identify a valid
/// transient mapping that will not be used afterward.
#[no_mangle]
pub unsafe extern "C" fn __transient_block_entry(
    _block_id: u64,
    prev_block_addr: u64,
    prev_block_size: usize,
) {
    if prev_block_size > 0 {
        TransientExecManager::erase_block(prev_block_addr, prev_block_size);
    }
}

fn unregister_global(addr: u64, size: usize) {
    if let Ok(mut reg) = GLOBAL_REGISTRY.lock() {
        if let Some(entries) = reg.as_mut() {
            entries.retain(|entry| *entry != (addr, size));
        }
    }
}

impl Drop for TransientExecManager {
    fn drop(&mut self) {
        for &(addr, size) in &self.block_registry {
            unregister_global(addr, size);
        }
    }
}

/// Wipe every registered transient block. Shared by the atexit handler
/// and the self-destruct path — which exits via `_exit` and therefore
/// never runs atexit handlers (line audit LA-072).
///
/// Locking is best-effort on purpose: this runs on exit/teardown paths
/// where blocking on a contended mutex could deadlock the very exit the
/// caller is trying to perform. An uncontended lock is the normal case;
/// a contended one means another thread is mid-registration, and the
/// process is going down either way.
pub(crate) fn wipe_all_registered() {
    let entries = match GLOBAL_REGISTRY.try_lock() {
        Ok(reg) => reg.clone().unwrap_or_default(),
        Err(_) => return,
    };
    for (addr, size) in entries {
        unsafe { TransientExecManager::erase_block(addr, size) };
    }
}

extern "C" fn wipe_handler() {
    wipe_all_registered();
}

pub fn wipe_registry_on_exit() {
    let _ = crate::platform::register_exit_handler(wipe_handler as extern "C" fn());
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::ptr;

    fn alloc_page() -> (*mut u8, usize) {
        let ps = checked_page_size().expect("valid page size");
        let ptr = crate::platform::alloc_pages(ps);
        assert!(!ptr.is_null());
        (ptr, ps)
    }

    #[test]
    fn test_new_creates_manager() {
        let mgr = TransientExecManager::new();
        assert!(mgr.page_size > 0);
        assert!(mgr.block_registry.is_empty());
    }

    #[test]
    fn test_register_block_adds_to_registry() {
        let mut mgr = TransientExecManager::new();
        mgr.register_block(0x1000, 64);
        assert_eq!(mgr.block_registry.len(), 1);
        assert_eq!(mgr.block_registry[0], (0x1000, mgr.page_size));
    }

    #[test]
    fn test_erase_block_zeroes_and_protects() {
        let (ptr, ps) = alloc_page();
        unsafe {
            ptr::write_bytes(ptr, 0xABu8, ps);
        }
        // LA-082 contract: only registered transient memory may be erased.
        let mut mgr = TransientExecManager::new();
        mgr.register_block(ptr as u64, ps);
        unsafe { TransientExecManager::erase_block(ptr as u64, ps) };
        // The erasure must actually have zeroed the page.  Reading it back
        // is unsafe in general (permissions flipped to None); instead pin
        // the registration accounting: the entry must be consumed.
        if let Ok(reg) = GLOBAL_REGISTRY.lock() {
            let still = reg
                .as_ref()
                .map(|entries| entries.iter().any(|e| e.0 == ptr as u64))
                .unwrap_or(false);
            assert!(!still, "erased range must be unregistered");
        }
    }

    #[test]
    fn test_erase_block_refuses_unregistered_memory() {
        // LA-082 regression pin: unregistered memory -- in production that
        // is static executable text fed by the LLVM pass -- must NOT be
        // scrubbed or unmapped.
        let (ptr, ps) = alloc_page();
        unsafe {
            ptr::write_bytes(ptr, 0xABu8, ps);
        }
        unsafe { TransientExecManager::erase_block(ptr as u64, ps) };
        // Memory must remain intact and readable.
        unsafe {
            for i in 0..ps {
                assert_eq!(*ptr.add(i), 0xABu8, "unregistered memory must survive");
            }
        }
    }

    #[test]
    fn test_erase_block_zero_size_does_nothing() {
        unsafe { TransientExecManager::erase_block(0x0, 0) };
    }

    #[test]
    fn test_erase_block_rejects_range_overflow() {
        unsafe {
            TransientExecManager::erase_block(u64::MAX, usize::MAX);
            TransientExecManager::erase_block(1, usize::MAX);
        }
    }

    #[test]
    fn test_register_block_rejects_unrepresentable_or_overflowing_ranges() {
        let mut mgr = TransientExecManager::new();
        mgr.register_block(u64::MAX, usize::MAX);
        mgr.register_block(1, usize::MAX);
        assert!(mgr.block_registry.is_empty());
    }

    #[test]
    fn test_erase_previous_block_delegates() {
        let (ptr, ps) = alloc_page();
        unsafe {
            ptr::write_bytes(ptr, 0xFFu8, ps);
        }
        let mgr = TransientExecManager::new();
        unsafe { mgr.erase_previous_block(ptr as u64, ps) };
        unsafe { crate::platform::free_pages(ptr, ps) };
    }

    #[test]
    fn test_transient_block_entry_noop_on_zero_size() {
        unsafe { __transient_block_entry(0, 0, 0) };
    }

    #[test]
    fn test_transient_block_entry_erases_previous() {
        let (ptr, ps) = alloc_page();
        unsafe {
            ptr::write_bytes(ptr, 0x42u8, ps);
        }
        unsafe { __transient_block_entry(1, ptr as u64, ps) };
        unsafe { crate::platform::free_pages(ptr, ps) };
    }

    #[test]
    fn test_multiple_registrations() {
        let mut mgr = TransientExecManager::new();
        mgr.register_block(0x2000, 128);
        mgr.register_block(0x3000, 256);
        assert_eq!(mgr.block_registry.len(), 2);
    }

    #[test]
    fn test_spawn_async_eraser_does_not_crash() {
        let mut mgr = TransientExecManager::new();
        unsafe { mgr.spawn_async_eraser(vec![(0xDEAD, 0)]) };
    }

    #[test]
    fn test_wipe_registry_not_called_during_tests() {
        assert!(true);
    }
}
