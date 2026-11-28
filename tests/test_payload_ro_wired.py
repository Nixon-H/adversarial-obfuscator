"""AI-BIN-001 follow-up: payload RO protection must be honest, not theatrical.

History, pinned so neither regression returns:

1. `section_split.py` documented a read-only-after-load capability and nothing
   in the shipped loader called it (the original AI-BIN-001).
2. The first wiring mprotect'ed pages derived from ``id(bytearray)+32`` --
   which is not the object data pointer on any supported Python.  When it
   "worked" it write-protected object headers and unrelated pymalloc pages
   and crashed the interpreter; when it did not, it only looked like a
   mitigation.  Audit shard A1 (commit fa47682) removed it as unsafe.
3. The correct contract, pinned here: the loader never page-protects
   addresses derived from ``id()``, ``_NX_PAYLOAD_RO`` records the truth
   (``False`` -- the mitigation is absent, and "absent" is distinguishable
   from "applied"), and the actually-safe API (a dedicated anonymous mmap
   that owns its pages, ``seal_joined`` / ``stream_join_sealed``) stays
   available in section_split for callers that can use it.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _loader_source():
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    src, _blobs, _fb = generate_hybrid_loader_script(
        {"linux": b""}, b"print('P')\n" * 20, bytes(range(32)).hex(),
        native_only=False, section_split=True, section_count=4)
    return src


def test_the_loader_never_mprotects_id_derived_addresses():
    """The unsafe wiring must not return: id() is not a data pointer."""
    src = _loader_source()
    # No non-comment emitted line may combine id() with a page-protection
    # call.  (The explanatory comment mentions both, which is fine -- it
    # is why the lines are filtered.)
    for line in src.splitlines():
        if "mprotect" in line and "id(" in line and not line.strip().startswith("#"):
            raise AssertionError(
                "id()-derived mprotect call reappeared in the loader: %r"
                % line.strip())


def test_no_live_mprotect_call_site_in_the_loader():
    """There is no safe way to page-protect one arbitrary CPython object.

    A call form (not the explanatory comment) must not exist: something
    like ``ctypes ...mprotect(`` reaching the joined payload is exactly
    the theatrical mitigation that either crashed the loader or did
    nothing.
    """
    src = _loader_source()
    code_lines = [ln for ln in src.splitlines()
                  if not ln.strip().startswith("#")]
    calls = [ln for ln in code_lines
             if "mprotect(" in ln and "mprotect'ed" not in ln]
    assert not calls, (
        "the loader grew a live mprotect call again; the safe contract is "
        "a dedicated mmap that owns its pages (seal_joined), never a "
        "heap-object page protect: %r" % (calls,))


def test_payload_ro_flag_records_the_truth():
    """``_NX_PAYLOAD_RO`` distinguishes 'applied' from 'not applied'.

    Since the in-place mitigation is unsafe, the honest value in the
    emitted loader is False -- a future safe wiring must set it True only
    when protection really took effect.
    """
    src = _loader_source()
    assert "_NX_PAYLOAD_RO" in src, (
        "the loader does not record whether RO protection took effect, so "
        "'not applied' cannot be distinguished from 'applied'")
    assert 'globals()["_NX_PAYLOAD_RO"] = False' in src, (
        "the loader must honestly record that in-place RO protection is "
        "absent rather than claiming a mitigation that does nothing")


def test_the_explanatory_comment_stays():
    """The next person must find the reasoning, not re-wire the bug."""
    src = _loader_source()
    assert "deliberately not attempted" in src, (
        "the comment explaining why RO-after-load is not wired in place "
        "was removed; without it the unsafe wiring gets re-added")


def test_the_safe_dedicated_mmap_api_exists():
    """The correct construction stays available: a dedicated anonymous
    mmap owns its pages, so protecting it cannot write-protect unrelated
    heap objects."""
    from obfuscator.section_split import seal_joined, stream_join_sealed  # noqa: F401
    import inspect
    from obfuscator import section_split as ss
    # seal_joined delegates the allocation to _alloc_private; the dedicated
    # mapping must come from mmap, not the shared object heap.
    alloc_src = inspect.getsource(ss._alloc_private)
    assert "mmap" in alloc_src, (
        "the sealed section no longer allocates a dedicated mapping; "
        "protecting a shared-heap buffer in place is the unsafe pattern")


def test_seal_joined_actually_seals(tmp_path):
    """Behavioral pin: sealing copies the plaintext into a dedicated
    mapping, keeps it readable, and reports the truth on .readonly."""
    from obfuscator import section_split as ss
    sealed = ss.seal_joined(bytearray(b"payload"))
    assert bytes(sealed) == b"payload"
    if ss.mprotect_available():
        # Linux/glibc: the dedicated mapping is really hardened, and the
        # flag says so -- never a silent no-op reported as a mitigation.
        assert sealed.readonly is True
    else:
        assert sealed.readonly is False
    # A join through the sealed path must round-trip the plaintext.
    key = bytes(range(32))
    payload = b"\x00" + b"z" * 2000
    from obfuscator.section_split import pack_json
    js, _ = pack_json(payload, sections=3, key=key)
    import json
    pack = json.loads(js.decode("utf-8"))
    joined = ss.stream_join_sealed(pack, key)
    assert bytes(joined) == payload
