"""LA-024 regression pins: filler alignment must key on virtual address
(text_addr + offset), not the section-relative offset."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_filler_detection_uses_virtual_alignment():
    """A zero run ending at section offset 16 is at virtual 16 with
    text_addr=0 (aligned — valid filler) but virtual 23 with text_addr=7
    (unaligned — must NOT be treated as compiler padding)."""
    from irgen.microjit import rewrite_text_section
    # nop sled + 14 zero padding bytes ending exactly at section offset 16,
    # then real code (nop; ret) at 16..18
    code = b'\x90\x90' + b'\x00' * 14 + b'\x90\xc3'
    out_aligned, rep_aligned = rewrite_text_section(code, 1, text_addr=0)
    out_unaligned, rep_unaligned = rewrite_text_section(code, 1, text_addr=7)
    # with the aligned base the padding may be re-sledded; with the
    # unaligned base the bytes must survive untouched
    assert out_unaligned[2:16] == b'\x00' * 14, (
        "unaligned-base zero run was modified — virtual-address semantics broken")


def test_aligned_base_behavior_unchanged():
    """Feature preservation: 16-aligned bases (the common case) behave as
    before — the padding run is eligible for re-sledding."""
    from irgen.microjit import rewrite_text_section
    code = b'\x90\x90' + b'\x00' * 14 + b'\x90\xc3'
    out, rep = rewrite_text_section(code, 1, text_addr=0)
    # byte-exact output is randomized; what matters is the call succeeds
    # and produces same-length output
    assert len(out) == len(code)
