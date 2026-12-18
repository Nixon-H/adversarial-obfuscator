"""Batch-2: 4-backend compression contest + fallback envelope."""

import os
import sys
import zlib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.compress_contest import (
    BACKEND_IDS,
    best_compress,
    decompress_auto,
    pack,
    unpack_and_decompress,
)

PAYLOAD = (b"def hello():\n    return 42\n" * 64) + bytes(range(256)) * 4


def test_roundtrip_zlib():
    import zlib as _z

    blob = _z.compress(PAYLOAD, 9)
    assert decompress_auto("zlib", blob) == PAYLOAD


def test_roundtrip_bz2():
    import bz2

    blob = bz2.compress(PAYLOAD, 9)
    assert decompress_auto("bz2", blob) == PAYLOAD


def test_roundtrip_lzma():
    import lzma

    blob = lzma.compress(PAYLOAD)
    assert decompress_auto("lzma", blob) == PAYLOAD


def test_best_of_picks_smallest():
    import bz2
    import lzma

    name, blob = best_compress(PAYLOAD)
    assert name in BACKEND_IDS
    candidates = [
        len(zlib.compress(PAYLOAD, 9)),
        len(bz2.compress(PAYLOAD, 9)),
        len(lzma.compress(PAYLOAD)),
    ]
    try:
        import pyzstd  # type: ignore
    except ImportError:
        pass
    else:
        candidates.append(len(pyzstd.compress(PAYLOAD)))
    assert len(blob) == min(candidates)
    assert decompress_auto(name, blob) == PAYLOAD


def test_loader_prefix_roundtrip():
    for name in ("zlib", "bz2", "lzma"):
        raw = PAYLOAD + name.encode()
        blob = {"zlib": zlib.compress, "bz2": __import__("bz2").compress,
                "lzma": __import__("lzma").compress}[name](
            raw, 9) if name != "lzma" else __import__("lzma").compress(raw)
        assert unpack_and_decompress(pack(name, blob)) == raw


def test_legacy_no_prefix_still_works():
    legacy = zlib.compress(PAYLOAD, 9)
    assert legacy[0] not in BACKEND_IDS.values()
    assert unpack_and_decompress(legacy) == PAYLOAD


def test_unknown_backend_rejected():
    import pytest

    with pytest.raises(ValueError):
        decompress_auto("rot13", b"xx")
    with pytest.raises(ValueError):
        pack("rot13", b"xx")


def test_core_backend_failure_propagates(monkeypatch):
    """A transient core-backend failure must NOT be swallowed silently.

    Swallowing made the contest winner depend on transient failure, so two
    seeded builds of identical input could embed different blobs.  The error
    must reach the pipeline retry loop, which replays with restored state.
    """
    import lzma as _lzma
    import pytest

    import obfuscator.compress_contest as _cc

    def _boom(data, *a, **k):
        raise MemoryError("simulated transient allocation failure")

    monkeypatch.setattr(_lzma, "compress", _boom)
    monkeypatch.setattr(_cc, "lzma", _lzma)
    with pytest.raises(MemoryError):
        best_compress(PAYLOAD)


def test_missing_pyzstd_still_tolerated(monkeypatch):
    """pyzstd absence is environment-deterministic: contest must still run.

    Simulate the ImportError path even on hosts where pyzstd is installed by
    breaking the import machinery for that one module.
    """
    import builtins

    real_import = builtins.__import__

    def _no_pyzstd(name, *args, **kwargs):
        if name == "pyzstd":
            raise ImportError("simulated pyzstd absence")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", _no_pyzstd)
    name, blob = best_compress(PAYLOAD)
    assert name in ("zlib", "bz2", "lzma")
    assert decompress_auto(name, blob) == PAYLOAD
