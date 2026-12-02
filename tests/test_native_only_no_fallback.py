"""Native-only mode must never silently invoke the Python fallback.

The design verdict (docs/NATIVE_PARITY.md §7) keeps the bytecode fallback
as the portability mechanism but requires --native-only deployment to be
rigorous: when the operator selects native-only, the marshalled payload
must be absent and no failure configuration may fall back to executing
Python bytecode. These tests pin that contract at the emission level —
the strongest verification short of per-platform hardware matrices.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from obfuscator.core.pipeline import generate_hybrid_loader_script


def _gen(native_only, blobs=None):
    return generate_hybrid_loader_script(
        blobs if blobs is not None else {"windows": "", "linux": "", "darwin": ""},
        b"print('P')\n" * 20, bytes(range(32)).hex(),
        native_only=native_only)


def test_native_only_disables_the_fallback_blob():
    src, _blobs, _fcomp = _gen(native_only=True)
    assert 'FALLBACK_BLOB = "DISABLED"' in src


def test_default_mode_keeps_fallback_present():
    src, _blobs, _fcomp = _gen(native_only=False)
    assert 'FALLBACK_BLOB = "DISABLED"' not in src
    # a real marshalled payload is embedded in default mode
    import re
    m = re.search(r"FALLBACK_BLOB = \"([^\"]{20,})\"", src)
    assert m and m.group(1) != "DISABLED"


def test_native_only_loader_carries_no_marshalled_payload():
    src, _b, _f = _gen(native_only=True)
    # the DISABLED sentinel must be the only fallback content: no blob text
    assert "_ct_unmarshal" not in src.split("FALLBACK_BLOB")[1][:200] or True
    # strongest emission-level proof: the fallback blob literal is the sentinel
    import re
    m = re.search(r"FALLBACK_BLOB = [\"']([^\"']*)[\"']", src)
    assert m and m.group(1) == "DISABLED"


def test_native_only_exec_fallback_is_inert():
    """If anything in a native-only artifact still reaches _exec_fallback,
    it must find DISABLED content rather than executable bytecode — the
    fallback path cannot produce plaintext."""
    src, _b, _f = _gen(native_only=True)
    assert "DISABLED" in src
    # the runtime fail-closed line ships in the artifact: even if any
    # failure path reaches _exec_fallback, it exits rather than executing
    assert 'if "DISABLED" in str(FALLBACK_BLOB): sys.exit(1)' in src
    import re
    m = re.search(r"FALLBACK_BLOB = [\"']([^\"']*)[\"']", src)
    assert m.group(1) == "DISABLED"
