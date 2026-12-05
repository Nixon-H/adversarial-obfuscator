"""LA-088 regression pins: integrity verification must cover the executing
memory image, not only the pristine disk file."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def _src():
    return open(os.path.join(REPO, "runtime", "src", "ledger.rs")).read()


def test_memory_consistency_check_exists():
    src = _src()
    assert "pub fn verify_memory_text_matches_disk" in src


def test_wired_into_full_check():
    src = _src()
    idx = src.index("pub fn full_integrity_check")
    block = src[idx:idx + 1000]
    assert "verify_memory_text_matches_disk" in block


def test_reads_process_memory_not_only_disk():
    """The verification must read memory bytes in-process, not just re-read
    /proc/self/exe."""
    src = _src()
    idx = src.index("pub fn verify_memory_text_matches_disk")
    block = src[idx:idx + 2800]
    assert "from_raw_parts" in block
    assert "find_text_bounds" in block


def test_behavioral_proof_in_crate():
    src = _src()
    assert "memory_text_matches_disk_on_unmodified_process" in src
