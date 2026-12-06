"""LA-509/510/511 regression pins: structural survivability measurement."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.survivability_probes import (
    probe_watermark, probe_vm_opcodes, probe_fragments)


def test_la509_comments_not_evidence():
    fake = "# watermark here\n# WM: yes\n# __watermark__\nx = 1\n"
    assert probe_watermark(fake) == 0.0, "comments must not create survival evidence"


def test_la509_real_slots_measured():
    real = '_nx_wm_ab12 = "aGVsbG8gd29ybGQgc2lnbmF0dXJl"\n__watermark__ = "real-payload-content-here"\n'
    assert probe_watermark(real) >= 0.6


def test_la509_positive_control_plain_code():
    assert probe_watermark("x = 1\nprint(x)\n") == 0.0


def test_la510_static_dispatch_low_resistance():
    static_vm = "OP_LOAD = 1\nOP_ADD = 2\nOP_JMP = 3\ntbl = {1: h1, 2: h2, 3: h3, 4: h4}\n"
    assert probe_vm_opcodes(static_vm) < 0.5


def test_la510_computed_dispatch_high_resistance():
    computed_vm = "opcode = stream[i]\nhandler = tbl[(opcode * 7 + key) % 16]\nx = t[k + 1]\ny = u[v]\n"
    assert probe_vm_opcodes(computed_vm) > 0.5


def test_la510_no_structure_not_evidence():
    assert probe_vm_opcodes("x = 1\n") == 0.0


def test_la511_isolated_fragments_detected():
    iso = "def _frag_a():\n    return 1\ndef _frag_b():\n    return 2\n"
    assert probe_fragments(iso) == 1.0


def test_la511_cross_linked_not_isolated():
    linked = "def _frag_a():\n    return _frag_b()\ndef _frag_b():\n    return 2\n"
    iso = "def _frag_a():\n    return 1\ndef _frag_b():\n    return 2\n"
    assert probe_fragments(linked) < probe_fragments(iso)


def test_la511_no_fragments_zero():
    assert probe_fragments("x = 1\nprint(x)\n") == 0.0
