"""LA-059 regression pins: FHE batch operations must never read past
caller-declared buffers — short inputs fail honestly."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.join(os.path.dirname(__file__), "..")


def test_c_add_batch_no_longer_discards_n():
    """The root defect: (void)n then unconditional batch_size iteration."""
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    add_fn = src.split("FHE_add_batch", 1)[1][:900]
    assert "(void)n" not in add_fn, "add_batch still discards n"


def test_c_dec_batch_no_longer_discards_n():
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    dec_fn = src.split("FHE_dec_batch", 1)[1][:900]
    assert "(void)n" not in dec_fn, "dec_batch still discards n"


def test_c_batch_functions_validate_capacity():
    src = open(os.path.join(REPO, "native", "core.cpp")).read()
    add_fn = src.split("FHE_add_batch", 1)[1][:900]
    dec_fn = src.split("FHE_dec_batch", 1)[1][:900]
    assert "n < h->batch_size" in add_fn
    assert "n < h->batch_size" in dec_fn


def test_python_wrapper_validates_lengths_before_ffi():
    """The wrapper must not fabricate batch_size for short inputs —
    that manufactures the out-of-bounds read the C guard cannot see."""
    src = open(os.path.join(REPO, "obfuscator", "core", "sources.py")).read()
    add_fn = src.split("def add_batch", 1)[1][:900]
    dec_fn = src.split("def dec_batch", 1)[1][:700]
    assert "len(c1) < self.batch_size" in add_fn
    assert "len(c_enc) < self.batch_size" in dec_fn


def test_python_wrapper_handles_nullptr():
    """A failed FFI call must raise, not crash on null-pointer indexing."""
    src = open(os.path.join(REPO, "obfuscator", "core", "sources.py")).read()
    add_fn = src.split("def add_batch", 1)[1][:1100]
    assert "if not ptr" in add_fn
