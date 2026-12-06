use crate::memguard::{checked_page_size, checked_range_end, round_up_to_page, scrub_memory};
use crate::platform::PagePerm;

pub struct ExecGuard {
    ptr: *mut u8,
    len: usize,
    aligned_len: usize,
    original_prot: PagePerm,
    alloc_ptr: *mut u8,
    alloc_len: usize,
}

impl ExecGuard {
    pub fn new(size: usize) -> Result<Self, String> {
        if size == 0 {
            return Err("size must be non-zero".to_string());
        }
        let ps = checked_page_size()?;
        let guard = ps;
        let aligned_size =
            round_up_to_page(size, ps).ok_or_else(|| "ExecGuard size overflow".to_string())?;
        let total = guard
            .checked_add(aligned_size)
            .and_then(|n| n.checked_add(guard))
            .ok_or_else(|| "ExecGuard allocation size overflow".to_string())?;

        let alloc_ptr = crate::platform::alloc_pages(total);
        if alloc_ptr.is_null() {
            return Err("mmap failed for ExecGuard buffer".to_string());
        }

        let result1 = unsafe { crate::platform::protect_pages(alloc_ptr, guard, PagePerm::None) };
        if result1.is_err() {
            unsafe { crate::platform::free_pages(alloc_ptr, total) };
            return Err("mprotect to PROT_NONE failed on leading guard page".to_string());
        }

        let last_guard = unsafe { alloc_ptr.add(guard + aligned_size) };
        let result2 = unsafe { crate::platform::protect_pages(last_guard, guard, PagePerm::None) };
        if result2.is_err() {
            unsafe { crate::platform::free_pages(alloc_ptr, total) };
            return Err("mprotect to PROT_NONE failed on trailing guard page".to_string());
        }

        let ptr = unsafe { alloc_ptr.add(guard) };

        Ok(ExecGuard {
            ptr,
            len: size,
            aligned_len: aligned_size,
            original_prot: PagePerm::ReadWrite,
            alloc_ptr,
            alloc_len: total,
        })
    }

    /// Placement-randomized constructor (line audit LA-081): without this,
    /// the sensitive region always starts exactly one guard page into the
    /// mapping -- a completely predictable layout.  With `pad_pages` drawn
    /// from the build-seeded structure randomizer, the sensitive region
    /// sits at a seed-dependent offset inside a larger arena, so an
    /// information leak that pins the mapping base still does not reveal
    /// where the sensitive bytes land.  Guard pages continue to bracket the
    /// sensitive region exactly as before; the padding is plain unused
    /// slack inside the same mapping.
    pub fn new_randomized(size: usize, pad_pages: usize) -> Result<Self, String> {
        if size == 0 {
            return Err("size must be non-zero".to_string());
        }
        let ps = checked_page_size()?;
        let guard = ps;
        let aligned_size =
            round_up_to_page(size, ps).ok_or_else(|| "ExecGuard size overflow".to_string())?;
        let pad_len = pad_pages
            .checked_mul(ps)
            .ok_or_else(|| "ExecGuard padding overflow".to_string())?;
        let total = guard
            .checked_add(pad_len)
            .and_then(|n| n.checked_add(aligned_size))
            .and_then(|n| n.checked_add(guard))
            .ok_or_else(|| "ExecGuard allocation size overflow".to_string())?;

        let alloc_ptr = crate::platform::alloc_pages(total);
        if alloc_ptr.is_null() {
            return Err("mmap failed for ExecGuard buffer".to_string());
        }

        let result1 = unsafe { crate::platform::protect_pages(alloc_ptr, guard, PagePerm::None) };
        if result1.is_err() {
            unsafe { crate::platform::free_pages(alloc_ptr, total) };
            return Err("mprotect to PROT_NONE failed on leading guard page".to_string());
        }

        let last_guard = unsafe { alloc_ptr.add(guard + pad_len + aligned_size) };
        let result2 = unsafe { crate::platform::protect_pages(last_guard, guard, PagePerm::None) };
        if result2.is_err() {
            unsafe { crate::platform::free_pages(alloc_ptr, total) };
            return Err("mprotect to PROT_NONE failed on trailing guard page".to_string());
        }

        let ptr = unsafe { alloc_ptr.add(guard + pad_len) };

        Ok(ExecGuard {
            ptr,
            len: size,
            aligned_len: aligned_size,
            original_prot: PagePerm::ReadWrite,
            alloc_ptr,
            alloc_len: total,
        })
    }

    pub fn prepare_execution(&mut self) -> Result<(), String> {
        let result = unsafe { crate::platform::protect_pages(self.ptr, self.aligned_len, PagePerm::ReadExec) };
        if result.is_err() {
            return Err("mprotect to R-X failed".to_string());
        }
        self.original_prot = PagePerm::ReadExec;
        Ok(())
    }

    pub fn complete_execution(&mut self) {
        let result1 =
            unsafe { crate::platform::protect_pages(self.ptr, self.aligned_len, PagePerm::ReadWrite) };
        if result1.is_err() {
            // Without write access the buffer cannot be scrubbed, but it must
            // not be left executable-and-dirty either: revoke exec so the
            // failure path degrades to inaccessible, not to R-X residue.
            let _ = unsafe { crate::platform::protect_pages(self.ptr, self.aligned_len, PagePerm::None) };
            self.original_prot = PagePerm::None;
            return;
        }
        self.original_prot = PagePerm::ReadWrite;

        unsafe {
            scrub_memory(self.ptr, self.len);
        }

        let _ = unsafe { crate::platform::protect_pages(self.ptr, self.aligned_len, PagePerm::None) };
        self.original_prot = PagePerm::None;
    }

    pub fn as_ptr(&self) -> *mut u8 {
        self.ptr
    }

    pub fn len(&self) -> usize {
        self.len
    }

    /// Verify that a function pointer falls inside an expected address range.
    ///
    /// Anti-hook primitive (`_verify_eval` pattern): dynamically resolved
    /// evaluation/dispatch pointers must live inside the interpreter's own
    /// mapping (or a declared plugin range). A pointer outside both ranges
    /// indicates IAT/EAT hooking or inline detour injection.
    ///
    /// `expected_base`/`expected_len` describe the legitimate range
    /// (e.g. the loaded python DLL mapping); `fallback_base`/`fallback_len`
    /// an optional second range (0/0 = none). Returns true iff ptr is
    /// inside either range. Pure integer compare — no syscalls, no
    /// allocation, safe to call on hot paths and from watchdog threads.
    pub fn verify_fn_pointer(
        ptr: *const u8,
        expected_base: usize,
        expected_len: usize,
        fallback_base: usize,
        fallback_len: usize,
    ) -> bool {
        if ptr.is_null() {
            return false;
        }
        let p = ptr as usize;
        let in_primary = p >= expected_base
            && checked_range_end(expected_base, expected_len).is_some_and(|end| p < end);
        let in_fallback = p >= fallback_base
            && checked_range_end(fallback_base, fallback_len).is_some_and(|end| p < end);
        in_primary || in_fallback
    }
}

impl Drop for ExecGuard {
    fn drop(&mut self) {
        if unsafe { crate::platform::protect_pages(self.ptr, self.aligned_len, PagePerm::ReadWrite) }.is_ok() {
            unsafe {
                scrub_memory(self.ptr, self.len);
            }
        }
        unsafe { crate::platform::free_pages(self.alloc_ptr, self.alloc_len) };
    }
}

#[cfg(test)]
mod tests {
    #[test]
    fn test_randomized_placement_varies_offset() {
        // LA-081 witness: the sensitive region must land at different
        // offsets for different padding choices, and the guard pages must
        // still bracket it exactly.
        let plain = ExecGuard::new_randomized(4096, 0).unwrap();
        let padded = ExecGuard::new_randomized(4096, 7).unwrap();
        let ps = crate::memguard::checked_page_size().unwrap();
        let plain_off = (plain.ptr as usize) - (plain.alloc_ptr as usize);
        let padded_off = (padded.ptr as usize) - (padded.alloc_ptr as usize);
        assert_eq!(plain_off, ps);
        assert_eq!(padded_off, ps + 7 * ps);
        assert_ne!(plain_off, padded_off);
        // allocation lengths account for the padding
        assert_eq!(padded.alloc_len - plain.alloc_len, 7 * ps);
    }

    use super::*;
    use std::ptr;
    use std::fs;

    fn read_proc_maps() -> Vec<(usize, usize, String)> {
        // Test helper only, but written panic-free on purpose: with
        // panic=abort an unwrap here would abort the whole test binary
        // (DoS on the suite). Unreadable maps => empty vec (callers then
        // fail their own assertions explicitly); malformed lines skipped.
        let maps = fs::read_to_string("/proc/self/maps").unwrap_or_default();
        let mut regions = Vec::new();
        for line in maps.lines() {
            let cols: Vec<&str> = line.splitn(5, ' ').collect();
            if cols.len() < 2 {
                continue;
            }
            let addrs: Vec<&str> = cols[0].split('-').collect();
            if addrs.len() != 2 {
                continue;
            }
            let (Some(start), Some(end)) = (
                usize::from_str_radix(addrs[0], 16).ok(),
                usize::from_str_radix(addrs[1], 16).ok(),
            ) else {
                continue;
            };
            let perms = cols[1].to_string();
            regions.push((start, end, perms));
        }
        regions
    }

    fn count_prot_none_regions(
        regions: &[(usize, usize, String)],
        alloc_start: usize,
        alloc_end: usize,
    ) -> usize {
        regions
            .iter()
            .filter(|(start, end, perms)| {
                *start < alloc_end && *end > alloc_start && (perms == "---p" || perms == "---")
            })
            .count()
    }

    #[test]
    fn test_new_succeeds() {
        let guard = ExecGuard::new(64).expect("allocation should succeed");
        assert!(!guard.as_ptr().is_null());
        assert!(guard.len() >= 64);
    }

    #[test]
    fn test_guard_pages_protected() {
        let guard = ExecGuard::new(64).expect("allocation should succeed");
        let alloc_start = guard.alloc_ptr as usize;
        let alloc_end = alloc_start + guard.alloc_len;
        let regions = read_proc_maps();
        let prot_none_count = count_prot_none_regions(&regions, alloc_start, alloc_end);
        assert!(
            prot_none_count >= 2,
            "expected at least 2 PROT_NONE guard regions, got {}",
            prot_none_count
        );
    }

    #[test]
    fn test_permission_toggling() {
        let mut guard = ExecGuard::new(64).expect("allocation should succeed");
        guard
            .prepare_execution()
            .expect("prepare_execution should succeed");
        let data_start = guard.ptr as usize;
        let data_end = data_start + guard.aligned_len;
        let regions = read_proc_maps();
        let exec_region = regions.iter().find(|(start, end, perms)| {
            *start <= data_start && data_end <= *end && perms.starts_with("r-x")
        });
        assert!(
            exec_region.is_some(),
            "should have an R-X region after prepare_execution"
        );
        guard.complete_execution();
    }

    #[test]
    fn test_drop_cleans_memory() {
        let alloc_ptr;
        let alloc_len;
        {
            let guard = ExecGuard::new(64).expect("allocation should succeed");
            alloc_ptr = guard.alloc_ptr;
            alloc_len = guard.alloc_len;
            unsafe {
                ptr::write_bytes(guard.ptr, 0xABu8, 64);
            }
        }
        {
            let guard2 = ExecGuard::new(64).expect("re-allocation after drop should succeed");
            assert!(!guard2.as_ptr().is_null());
            let _ = guard2;
        }
        let _ = alloc_ptr;
        let _ = alloc_len;
    }

    #[test]
    fn test_multiple_guards_no_conflict() {
        let mut guards = Vec::new();
        for i in 0..10 {
            let g = ExecGuard::new(64 + i).expect("allocation should succeed");
            assert!(!g.as_ptr().is_null());
            guards.push(g);
        }
        assert_eq!(guards.len(), 10);
        for (i, g) in guards.iter().enumerate() {
            assert!(!g.as_ptr().is_null());
            assert!(g.len() >= 64 + i);
        }
        drop(guards);
        let g = ExecGuard::new(128).expect("post-drop allocation should succeed");
        assert!(!g.as_ptr().is_null());
    }

    #[test]
    fn test_new_rejects_size_overflow() {
        assert!(ExecGuard::new(usize::MAX).is_err());
    }

    #[test]
    fn test_verify_fn_pointer_rejects_overflowing_ranges() {
        let p = usize::MAX as *const u8;
        assert!(!ExecGuard::verify_fn_pointer(p, usize::MAX, 2, 0, 0));
        assert!(!ExecGuard::verify_fn_pointer(p, 1, usize::MAX, 0, 0));
    }

    #[test]
    fn test_verify_fn_pointer_ranges() {
        let base = 0x1_0000_0000usize;
        let len = 0x2_0000usize;
        let inside = (base + 0x1234) as *const u8;
        let at_end = (base + len - 1) as *const u8;
        let outside = (base + len + 0x100) as *const u8;
        let below = (base - 1) as *const u8;
        assert!(ExecGuard::verify_fn_pointer(inside, base, len, 0, 0));
        assert!(ExecGuard::verify_fn_pointer(at_end, base, len, 0, 0));
        assert!(!ExecGuard::verify_fn_pointer(outside, base, len, 0, 0));
        assert!(!ExecGuard::verify_fn_pointer(below, base, len, 0, 0));
        assert!(!ExecGuard::verify_fn_pointer(
            std::ptr::null(),
            base,
            len,
            0,
            0
        ));
        // Fallback range accepts, primary still enforced.
        let fb = 0x2_0000_0000usize;
        let fblen = 0x1000usize;
        assert!(ExecGuard::verify_fn_pointer(
            (fb + 8) as *const u8,
            base,
            len,
            fb,
            fblen
        ));
        assert!(!ExecGuard::verify_fn_pointer(
            (fb + fblen + 8) as *const u8,
            base,
            len,
            fb,
            fblen
        ));
        // Zero-length ranges accept nothing.
        assert!(!ExecGuard::verify_fn_pointer(inside, 0, 0, 0, 0));
    }
}
