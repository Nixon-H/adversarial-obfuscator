"""LA-081 regression pins: structure randomization must have a real
consumer -- randomized placement of the sensitive ExecGuard region --
and its telemetry must not claim compiler-fixed layouts were permuted."""
import os


def _src(name):
    root = os.path.join(os.path.dirname(__file__), "..", "runtime", "src", name)
    with open(root) as fh:
        return fh.read()


def test_exec_guard_has_randomized_placement_constructor():
    # the sensitive region must be placeable at a seed-dependent offset,
    # not always exactly one guard page into the mapping.
    src = _src("exec_guard.rs")
    assert "pub fn new_randomized(" in src
    assert "pad_len" in src


def test_init_consumes_heap_layout_metadata():
    # the cosmetic pattern was instantiate-randomize-drop with no consumer;
    # init_runtime must now pass randomized placement into the guard.
    src = _src("lib.rs")
    assert "heap_padding_pages" in src
    assert "ExecGuard::new_randomized" in src


def test_telemetry_no_longer_claims_full_layout_randomization():
    # the old eprintln claimed stack/register layouts were randomized;
    # native frames are compiler-fixed, so the telemetry must say what
    # is real.
    src = _src("lib.rs")
    assert "layout randomized (stack: 16 slots" not in src
    assert "compiler-fixed" in src or "metadata only" in src
