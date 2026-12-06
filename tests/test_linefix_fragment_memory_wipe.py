"""LA-1601 regression pins: fragment wipe claims must be measured honestly.

The vacuous tests iterated ciphertext with ``pass`` and rebound a local key
variable to None.  The measurable contract is narrower and honest: mutable
plaintext staging and encrypted payload buffers are zeroed in place, while
immutable Python copies are explicitly outside the wipe boundary.
"""

import hashlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_encrypted_fragments_do_not_embed_plaintext_and_roundtrip():
    from scripts.fragment import FragmentCompiler

    plaintext = bytes([
        0x01, 0x00, 0x01,
        0x02, 0x02, 0x03,
        0x03, 0x04, 0x05,
        0x06, 0x06, 0x07,
    ])
    compiler = FragmentCompiler(chain_key=b"c" * 32, min_instructions=2, max_instructions=4)
    compiled = compiler.compile_all(plaintext)
    assert compiled

    previous = None
    reconstructed = bytearray()
    for frag in compiled:
        plain = compiler.decrypt_fragment(frag.encrypted_data, frag.id, previous)
        assert frag.encrypted_data != plain
        assert plain not in frag.encrypted_data
        reconstructed.extend(plain)
        previous = hashlib.sha256(plain).digest()[:8]
    assert bytes(reconstructed) == plaintext


def test_executor_zeroizes_plaintext_staging_buffer(monkeypatch):
    import scripts.fragment.micro_fragment as micro_fragment
    from scripts.fragment.micro_fragment import MicroFragmentExecutor

    executor = MicroFragmentExecutor(master_key=b"k" * 32, fragment_size=24)
    executor.fragment_code("secret_value = 41\nresult = secret_value + 1\n")

    tracked = []
    real_bytearray = bytearray

    class TrackingBytearray(real_bytearray):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            tracked.append(self)

    monkeypatch.setattr(micro_fragment, "bytearray", TrackingBytearray, raising=False)
    namespace = executor.execute_all()
    assert namespace["result"] == 42
    assert tracked, "the wipe measurement observed no staging buffer"
    assert all(not any(buf) for buf in tracked)


def test_encrypted_payload_buffers_are_zeroed_in_place():
    from scripts.fragment.micro_fragment import MicroFragmentExecutor

    executor = MicroFragmentExecutor(master_key=b"k" * 32, fragment_size=24)
    executor.fragment_code("value = 40\nresult = value + 2\n")
    before = [frag.encrypted for frag in executor.fragments]
    assert before and all(isinstance(buf, bytearray) for buf in before)

    assert executor.execute_all()["result"] == 42
    for frag, original in zip(executor.fragments, before):
        assert frag.encrypted is original, "rebinding a name is not a memory wipe"
        assert not any(frag.encrypted)


def test_wipe_boundary_is_documented_in_executor_contract():
    from scripts.fragment.micro_fragment import MicroFragmentExecutor

    doc = MicroFragmentExecutor.__doc__ or ""
    assert "mutable decrypted staging buffer" in doc
    assert "immutable bytes/str copies" in doc
    assert "outside the wipe boundary" in doc
