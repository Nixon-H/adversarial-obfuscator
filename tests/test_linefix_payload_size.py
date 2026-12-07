"""LA-596/597 regression pins: payload compression and fail-closed inputs."""
import os
import re
import sys
import tempfile

import pytest

sys.path.insert(0, ".")
from scripts.generate_payload_h import generate_payload_h


def test_la596_payload_compressed_before_encoding():
    with tempfile.TemporaryDirectory() as td:
        pay = os.path.join(td, "p.py")
        open(pay, "wb").write(b"print(1)\n" * 500)
        out = os.path.join(td, "payload.h")
        generate_payload_h(pay, output_path=out)
        content = open(out).read()
        mlen = int(re.search(r"NIXON_PAYLOAD_LEN = (\d+)", content).group(1))
        morig = int(re.search(r"NIXON_PAYLOAD_ORIGINAL_LEN = (\d+)", content).group(1))
        assert mlen < morig, "compressible payload must shrink through compression"
        assert morig == 4500


def test_la596_roundtrip_validation_covers_decompression():
    src = open("scripts/generate_payload_h.py").read()
    assert "zlib.decompress" in src, \
        "round-trip validation must cover the full decode spec incl. decompression"
    assert "compressed_len" in src


def test_la596_contract_documents_compression():
    contract = open("native/PAYLOAD_CONTRACT.md").read()
    assert "NIXON_PAYLOAD_ORIGINAL_LEN" in contract
    assert "zlib-decompress" in contract or "zlib-compressed before encryption" in contract


def test_la597_missing_supplied_dll_refused():
    with tempfile.TemporaryDirectory() as td:
        pay = os.path.join(td, "p.py")
        open(pay, "wb").write(b"print(1)\n")
        with pytest.raises(FileNotFoundError):
            generate_payload_h(pay, python_dll_path=os.path.join(td, "nope.dll"),
                               output_path=os.path.join(td, "payload.h"))


def test_la597_missing_supplied_rust_refused():
    with tempfile.TemporaryDirectory() as td:
        pay = os.path.join(td, "p.py")
        open(pay, "wb").write(b"print(1)\n")
        with pytest.raises(FileNotFoundError):
            generate_payload_h(pay, rust_exe_path=os.path.join(td, "nope.exe"),
                               output_path=os.path.join(td, "payload.h"))


def test_la597_none_paths_positive_control():
    with tempfile.TemporaryDirectory() as td:
        pay = os.path.join(td, "p.py")
        open(pay, "wb").write(b"print(1)\n")
        out = os.path.join(td, "payload.h")
        generate_payload_h(pay, output_path=out)
        assert os.path.exists(out)
