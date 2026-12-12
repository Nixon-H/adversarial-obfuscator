"""x86-64 authenticated decryption stub generator.

The only supported artifact stub is the compiled ChaCha20-Poly1305 AEAD
stub in ``stub_aead_template.c``.  It authenticates the canonical header and
ciphertext before decrypting and carries no key or keystream.

The legacy XOR/masked-keystream generator was removed during the AEAD
migration: known plaintext exposed its keystream and it had no keyed
authentication.  The compatibility function names below remain only as
fail-closed migration errors so accidental legacy callers cannot silently
produce unauthenticated artifacts.

Public API:
    - make_aead_header(...) -> bytes
    - make_stub_aead(...) -> bytes
    - aead_header_offset(built, key_path_len) -> int
    - stub_size(text_size, key_path_len, rodata_size=0) -> int

Dependencies:
    - GCC/binutils at artifact-build time for the invariant C stub template
"""

import functools
import struct


def _legacy_removed():
    return ValueError(
        "legacy masked-keystream stubs were removed; use make_stub_aead "
        "so newly produced artifacts are authenticated"
    )


def make_stub_with_keystream(text_size: int, original_entry: int,
                             keystream: bytes,
                             text_base_delta: int | None = None,
                             key_path: str | None = None,
                             rodata_size: int = 0,
                             rodata_base_delta: int = 0,
                             rodata_keystream: bytes = b"") -> bytes:
    """Fail closed: the unauthenticated masked-keystream format is removed."""
    raise _legacy_removed()


def make_stub_xor_decrypt(text_size: int, original_entry: int,
                          text_base_delta: int = 0,
                          keystream: bytes | None = None,
                          key_path: str | None = None) -> bytes:
    """Fail closed: the unauthenticated XOR-stub format is removed."""
    raise _legacy_removed()


STUB_HEADER_SIZE_AEAD = 64
STUB_MAGIC = b"NXAEAD1\0"
STUB_VERSION = 1
_AEAD_HEADER = struct.Struct("<8sIIIIqqIqIII")


def make_aead_header(text_size: int, original_entry: int, nonce: bytes,
                     text_base_delta: int, rodata_size: int = 0,
                     rodata_base_delta: int = 0, block_index: int = 0) -> bytes:
    """Canonical 64-byte authenticated header for the compiled ELF stub."""
    if len(nonce) != 12:
        raise ValueError("AEAD nonce must be 12 bytes")
    return _AEAD_HEADER.pack(
        STUB_MAGIC, STUB_VERSION, STUB_HEADER_SIZE_AEAD, text_size, 0,
        text_base_delta, original_entry, rodata_size, rodata_base_delta,
        block_index, 0, 0,
    )


def _c_array(data: bytes) -> str:
    return ",".join(str(value) for value in data)


def _select_stub_toolchain(platform=None, which=None):
    """Pick the compile/extract toolchain for the freestanding stub.

    Returns (use_gnu, clang, ld_lld, llvm_objcopy); the caller consults
    use_gnu first and falls to the LLVM cross path otherwise.  Pure
    function of (platform, which) so tests can exercise every host shape
    without patching interpreter state.
    """
    import shutil
    import sys
    if platform is None:
        platform = sys.platform
    if which is None:
        which = shutil.which
    gnu_cc = which("gcc")
    gnu_objcopy = which("objcopy")
    clang = which("clang")
    lld = which("ld.lld")
    llvm_objcopy = which("llvm-objcopy")
    use_gnu = (
        platform.startswith("linux")
        and gnu_cc is not None
        and gnu_objcopy is not None
    )
    return use_gnu, clang, lld, llvm_objcopy


@functools.lru_cache(maxsize=128)
def _compile_aead_template(text_size: int, path_len: int,
                           rodata_size: int) -> tuple[bytes, int]:
    """Compile one invariant stub layout and return its header offset.

    Header/nonce/tag/path bytes are data only. Compiling a canonical layout
    once per structural shape avoids invoking GCC for every encrypted block.
    """
    import os
    from pathlib import Path
    import subprocess
    import tempfile

    if text_size <= 0 or path_len <= 1 or rodata_size < 0:
        raise ValueError("invalid AEAD stub layout")
    nonce = b"\0" * 12
    tag = b"\0" * 16
    path = b"A" * (path_len - 1) + b"\0"
    header = make_aead_header(
        text_size, 0, nonce, -(text_size + 6), rodata_size, 0, 0,
    )
    template = Path(__file__).with_name("stub_aead_template.c").read_text()
    source = template.replace("@HEADER@", _c_array(header))
    source = source.replace("@NONCE@", _c_array(nonce))
    source = source.replace("@TAG@", _c_array(tag))
    source = source.replace("@PATHLEN@", str(path_len))
    source = source.replace("@KEYPATH@", _c_array(path))
    scratch = Path(tempfile.mkdtemp(prefix="nix-aead-", dir=os.environ.get("TMPDIR")))
    try:
        c_path = scratch / "stub.c"
        elf_path = scratch / "stub.elf"
        bin_path = scratch / "stub.bin"
        script_path = scratch / "stub.ld"
        c_path.write_text(source, encoding="ascii")
        script_path.write_text(
            "ENTRY(stub_main)\n"
            "SECTIONS {\n"
            "  . = 0; .text.stub_main : { *(.text.stub_main) }\n"
            "  .text : { *(.text*) }\n"
            "  .rodata : { *(.rodata.aead.0) *(.rodata.aead.1) "
            "*(.rodata.aead.2) *(.rodata.aead.3) *(.rodata*) }\n"
            "  /DISCARD/ : { *(.comment) *(.note*) *(.eh_frame*) "
            "*(.got*) *(.plt*) *(.dynamic) *(.dyn*) }\n"
            "}\n",
            encoding="ascii",
        )
        # The stub ELF is never executed on the build host: objcopy extracts
        # the raw x86-64 machine code bytes and those bytes are what ship.
        # The Linux ELF container is therefore load-bearing (exactly as in
        # llvmgen) while the host platform is irrelevant -- which means the
        # host-native gcc/objcopy pair only works on Linux.  On Windows the
        # MinGW gcc targets PE and on macOS the `gcc` shim is clang targeting
        # Mach-O; both reject or mis-handle the ELF linker-script invocation.
        # clang/ld.lld/llvm-objcopy are cross tools by design and produce the
        # same x86-64 ELF on every host, so they are the portable path.
        _use_gnu, _clang, _lld, _llvm_objcopy = _select_stub_toolchain()
        if _use_gnu:
            compile_cmd = [
                "gcc", "-Os", "-fPIE", "-pie", "-nostdlib", "-static",
                "-fno-stack-protector", "-fno-builtin", "-Wl,--build-id=none",
                "-Wl,-z,noseparate-code", "-Wl,-T", str(script_path),
                "-o", str(elf_path), str(c_path),
            ]
            objcopy_cmd = [
                "objcopy", "-O", "binary", "--only-section=.text.stub_main",
                "--only-section=.text", "--only-section=.rodata",
                str(elf_path), str(bin_path),
            ]
            dump_cmd = "objcopy"
        elif _clang is not None and _lld is not None and _llvm_objcopy is not None:
            # Two-step compile+link with ld.lld invoked DIRECTLY.  Do not go
            # through `clang -fuse-ld=lld`: on Windows the clang driver maps
            # that flag to a bare `ld.lld` executable lookup that does not try
            # the .exe suffix (the LLVM D43621 defect class), so the link dies
            # with "invalid linker name in argument" even when ld.lld.exe is
            # present on PATH -- which is exactly the configuration the
            # selector above verified with shutil.which.  Compile-only cannot
            # fail for linker reasons, and the explicit ld.lld invocation is
            # byte-identical to what the driver would have run.
            obj_path = scratch / "stub.o"
            compile_cmds = [
                [_clang, "--target=x86_64-linux-gnu", "-Os", "-fPIE",
                 "-nostdlib", "-fno-stack-protector", "-fno-builtin",
                 "-c", "-o", str(obj_path), str(c_path)],
                [_lld, "--build-id=none", "-z", "noseparate-code", "-static",
                 "-T", str(script_path), "-o", str(elf_path), str(obj_path)],
            ]
            objcopy_cmd = [
                "llvm-objcopy", "-O", "binary", "--only-section=.text.stub_main",
                "--only-section=.text", "--only-section=.rodata",
                str(elf_path), str(bin_path),
            ]
            dump_cmd = "llvm-objcopy"
        else:
            raise SystemExit(
                "AEAD stub compile needs either gcc+objcopy on Linux or "
                "clang+ld.lld+llvm-objcopy (the LLVM toolchain already required "
                "for the llc lowering stage); neither pair is on PATH.  "
                "Refusing to ship an artifact without its decryptor."
            )
        if _use_gnu:
            compile_cmds = [compile_cmd]

        def _run_stub_step(cmd, step_timeout):
            proc = subprocess.run(cmd, capture_output=True, timeout=step_timeout)
            if proc.returncode != 0:
                err = proc.stderr.decode("utf-8", "replace")[:600]
                raise SystemExit(
                    "AEAD stub toolchain step failed rc=%d: %s\n%s"
                    % (proc.returncode,
                       " ".join(str(c) for c in cmd)[:240], err)
                )

        for _cmd in compile_cmds:
            _run_stub_step(_cmd, 60)
        _run_stub_step(objcopy_cmd, 30)
        blob = bin_path.read_bytes()
        rodata_path = scratch / "rodata.bin"
        _run_stub_step([
            dump_cmd, "--dump-section", f".rodata={rodata_path}", str(elf_path),
        ], 30)
        if not blob or not rodata_path.exists():
            raise RuntimeError("compiled AEAD stub is empty")
        rodata = rodata_path.read_bytes()
        header_in_rodata = rodata.find(header)
        metadata = header + nonce + tag + path
        if header_in_rodata < 0 or rodata[
                header_in_rodata:header_in_rodata + len(metadata)] != metadata:
            raise RuntimeError("compiled AEAD stub metadata layout is not contiguous")
        header_offset = len(blob) - len(rodata) + header_in_rodata
        return blob, header_offset
    finally:
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)


def _compile_aead_stub(header: bytes, nonce: bytes, tag: bytes,
                       key_path: str) -> bytes:
    """Patch an invariant compiled stub with authenticated artifact metadata."""
    import os

    if len(header) != 64 or len(nonce) != 12 or len(tag) != 16:
        raise ValueError("invalid AEAD stub metadata lengths")
    fields = _AEAD_HEADER.unpack(header)
    if fields[0] != STUB_MAGIC or fields[1] != STUB_VERSION \
            or fields[2] != STUB_HEADER_SIZE_AEAD:
        raise ValueError("invalid AEAD stub header")
    path_bytes = os.fsencode(key_path) + b"\0"
    if not path_bytes or b"\0" in path_bytes[:-1]:
        raise ValueError("key path must be a non-empty NUL-free path")
    template, offset = _compile_aead_template(
        fields[3], len(path_bytes), fields[7],
    )
    built = bytearray(template)
    built[offset:offset + 64] = header
    built[offset + 64:offset + 76] = nonce
    built[offset + 76:offset + 92] = tag
    built[offset + 92:offset + 92 + len(path_bytes)] = path_bytes
    return bytes(built)


def make_stub_aead(text_size: int, original_entry: int, key_path: str,
                   nonce: bytes, tag: bytes, text_base_delta: int,
                   rodata_size: int = 0, rodata_base_delta: int = 0,
                   block_index: int = 0) -> bytes:
    """Build a standalone authenticated ELF stub with no embedded key."""
    if text_size <= 0 or original_entry < 0 or rodata_size < 0:
        raise ValueError("invalid AEAD stub sizes")
    header = make_aead_header(
        text_size, original_entry, nonce, text_base_delta,
        rodata_size, rodata_base_delta, block_index,
    )
    return _compile_aead_stub(header, nonce, tag, key_path)


def aead_header_offset(built: bytes, key_path_len: int) -> int:
    """Offset of the canonical header in a compiled AEAD stub."""
    del key_path_len
    start = 0
    while True:
        offset = built.find(STUB_MAGIC, start)
        if offset < 0:
            raise ValueError("compiled AEAD stub has no canonical header")
        if offset + STUB_HEADER_SIZE_AEAD <= len(built):
            fields = _AEAD_HEADER.unpack_from(built, offset)
            if fields[1] == STUB_VERSION and fields[2] == STUB_HEADER_SIZE_AEAD:
                return offset
        start = offset + 1



def stub_size(text_size: int, key_path_len: int = 0,
              rodata_size: int = 0, aead: bool = True) -> int:
    """Return the compiled AEAD stub size for a structural layout.

    ``aead`` remains as a migration keyword only.  Passing ``False`` asks for
    the removed masked-keystream format and is therefore an error rather than
    a silent downgrade.
    """
    if not aead:
        raise _legacy_removed()
    if not key_path_len:
        raise ValueError("AEAD stub requires a sidecar key path")
    template, _ = _compile_aead_template(
        max(text_size, 1), key_path_len, rodata_size,
    )
    return len(template)
