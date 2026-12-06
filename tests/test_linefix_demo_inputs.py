"""LA-266 regression pin: distributed-protection research phases must run
inputs derived from the real payload — not hard-coded toy inputs — and
their outputs must carry honest machinery-simulation scope."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts import build as build_mod  # noqa: E402

PAYLOAD = """\
TIMEOUT = 30
RETRIES = 3

def connect(host):
    return open_conn(host)

def open_conn(h):
    x = 1
    y = 2
    z = x + y
    return h

def main():
    connect("example.com")
"""


@pytest.fixture
def payload_file(tmp_path):
    p = tmp_path / "payload.py"
    p.write_text(PAYLOAD)
    return str(p)


def test_fragments_are_real_payload_bytes(payload_file):
    out = build_mod._payload_demo_inputs(payload_file)
    assert len(out["fragments"]) == 3
    reassembled = b"".join(out["fragments"])
    original = open(payload_file, "rb").read()
    # ceil-chunking tiles the real payload completely
    assert reassembled == original


def test_functions_and_edges_are_payload_derived(payload_file):
    out = build_mod._payload_demo_inputs(payload_file)
    names = [n for n, _ in out["functions"]]
    assert names == ["connect", "open_conn", "main"]
    # connect calls open_conn; main calls connect
    assert (0, 1) in out["call_edges"]
    assert (2, 0) in out["call_edges"]
    assert (1, 0) not in out["call_edges"]


def test_arith_instructions_use_payload_constants(payload_file):
    out = build_mod._payload_demo_inputs(payload_file)
    vals = [i["val"] for i in out["arith_instructions"] if i["op"] == "loadi"]
    assert 30 in vals and 3 in vals, "payload constants absent"
    assert 42 not in vals, "the canned demo constant must not appear"


def test_op_strings_reflect_payload_structure(payload_file):
    out = build_mod._payload_demo_inputs(payload_file)
    assert "def:connect" in out["op_strings"]
    assert not any(s.startswith("instruction_") for s in out["op_strings"])


def test_empty_payload_degrades_honestly(tmp_path):
    p = tmp_path / "empty.py"
    p.write_text("")
    out = build_mod._payload_demo_inputs(str(p))
    assert out["functions"] == []
    assert out["arith_instructions"] == []
    # no canned fallback materializes
    assert out["op_strings"] == []


def test_missing_payload_degrades_honestly(tmp_path):
    out = build_mod._payload_demo_inputs(str(tmp_path / "absent.py"))
    assert all(not v for v in out.values())


def test_hardcoded_demo_inputs_gone_from_build():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    assert 'b"fragment_"' not in src
    assert '("func_a", "x = 1")' not in src
    assert 'f"instruction_{i}" for i in range(20)' not in src
    # the canned 42+10 arithmetic demo is gone
    assert '{"op": "loadi", "rd": "r0", "val": 42}' not in src


def test_vm_manifest_carries_honest_scope():
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "scripts", "build.py")).read()
    vm_block = src.split('if opts.distributed_vm:', 1)[1]
    vm_block = vm_block.split("atomic_write", 1)[1][:900]
    assert '"integrated": False' in vm_block
    assert "machinery_demo" in vm_block
