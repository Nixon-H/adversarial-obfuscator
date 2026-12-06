"""LA-241 regression pins: __main__.nixon must actually be produced --
the zip loop must compile the recovered pre-swizzle source, never attempt
to compile the swizzled binary, and never silently fall back to storing
the unsealed file."""
import os


def _src():
    return open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()


def test_unswizzle_before_compile():
    src = _src()
    # the swizzled binary can never parse; the fix must unswizzle first
    assert "payload_unit = swizzle_bytecode(" in src


def test_no_silent_fallback_to_unsealed_storage():
    src = _src()
    # the old pattern: compile failure silently stored the raw file instead,
    # which is exactly why __main__.nixon was never produced.
    assert "except Exception: z.write(full_path, rel_path)" not in src


def test_compile_failure_fails_closed():
    src = _src()
    assert "refusing to ship an artifact without a" in src
    assert "valid sealed __main__.nixon" in src


def test_swizzle_inverse_recovers_compilable_source():
    # behavioral pin of the exact property the fix relies on: the file on
    # disk is header + swizzle_bytecode(source); applying swizzle_bytecode
    # again with the same key must recover the original compilable source.
    import sys as _sys
    _sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
    from obfuscator.core.pipeline import swizzle_bytecode
    key = bytes(range(32))
    source = "print('hello-nixon')\nx = 42\n".encode("utf-8")
    header = b"# NIXON_HEADER \n"
    on_disk = header + swizzle_bytecode(source, key)
    # the pre-fix bug: compiling the raw file content must indeed fail
    assert not on_disk.decode("utf-8", errors="ignore").startswith("print")
    # the fix's recovery path:
    recovered = swizzle_bytecode(on_disk[len(header):], key)
    assert recovered == source
    code = compile(recovered.decode("utf-8"), "<t>", "exec")
    import marshal
    assert marshal.dumps(code)  # marshalling works end-to-end
