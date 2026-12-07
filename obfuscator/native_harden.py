"""§3 native hardening for Windows and macOS: emit, then VERIFY on the runner.

The review is explicit: *"Don't blindly enable every flag. Verify the resulting
binary using platform-native inspection tools"*. That constraint shapes this
module. This machine is Linux, so it cannot compile or inspect a PE or a Mach-O
object; therefore the only honest design is:

  1. the build emits the platform hardening flags (done in the drivers), and
  2. the RUNNER proves, with platform-native tools, what actually landed, and
     that proof travels in the run attestation (§7.9).

Nothing here claims a flag was applied. ``verify_pe_bytes`` and
``verify_macho_bytes`` parse the produced object and report what the header
ACTUALLY says, so a compiler that ignored a flag shows up as ``applied: False``
rather than as a reassuring log line.

Flags emitted
-------------
Windows (MSVC ``/`` and mingw ``-`` spellings both listed because the farm's
windows runner may be either):

    /DYNAMICBASE      ASLR
    /NXCOMPAT         DEP
    /GUARD:CF         Control Flow Guard
    /CETCOMPAT        CET shadow stack (where the toolchain knows it)
    /HIGHENTROPYVA    64-bit ASLR entropy
    /GS               stack canaries
    /guard:ehcont     EH continuation metadata (CFG for EH)
    Authenticode: NOT emitted -- it needs a code-signing certificate, and
    signing with a throwaway key would be worse than not signing. Recorded as
    a required operator step instead of a fake pass.

macOS (clang):

    -fPIE -pie                MH_PIE
    -Wl,-no_pie  is NOT used; -pie is
    -Wl,-dead_strip
    -fstack-protector-strong
    -mmacosx-version-min=...  required for Hardened Runtime
    Hardened Runtime / library validation / code signing: these are applied by
    ``codesign``, not by the compiler, so they are checked from the signature
    rather than assumed. ``codesign --options runtime`` is the operator step;
    this module verifies the resulting CodeDirectory flags when a signature
    exists.

Honest limits, stated once and not softened below: an unsigned Mach-O has no
Hardened Runtime regardless of the compiler flags, and a PE without a
certificate has no Authenticode. Both are reported as "not present", never as
"enabled".
"""
from __future__ import annotations

import struct

#: PE DllCharacteristics bits that matter here.
PE_DYNAMIC_BASE = 0x0040      # ASLR
PE_HIGH_ENTROPY_VA = 0x0020   # 64-bit ASLR entropy
PE_NX_COMPAT = 0x0100         # DEP
PE_GUARD_CF = 0x4000          # Control Flow Guard
PE_NO_ISOLATION = 0x0200
PE_NO_SEH = 0x0400
PE_TERMINAL_SERVER_AWARE = 0x8000

#: Mach-O header flags.
MH_PIE = 0x200000
MH_NO_HEAP_EXECUTION = 0x01000000
MH_ALLOW_STACK_EXECUTION = 0x00020000

#: Mach-O filetype field values that matter for hardening claims. An
#: MH_OBJECT is a relocatable .o: it has no LC_MAIN and is never code-signed,
#: so a FALSE `pie`/`signed` there is expected rather than a defect.
_MACHO_FILETYPES = {
    1: "object",        # MH_OBJECT
    2: "execute",       # MH_EXECUTE
    6: "dylib",         # MH_DYLIB
    8: "bundle",        # MH_BUNDLE
    9: "dylib_stub",    # MH_DYLIB_STUB
    10: "dsym",         # MH_DSYM
    11: "kext_bundle",  # MH_KEXT_BUNDLE
}

#: CodeDirectory / cs_blob flags relevant to Hardened Runtime.
CS_RESTRICT = 0x00000800
CS_RUNTIME = 0x00010000

#: IMAGE_LOAD_CONFIG_DIRECTORY64 GuardFlags bits that decide whether CFG is a
#: real control or a declaration. Measured 2026-11-19 (lld-link 19, real object
#: with a supplied `_load_config_used`): GuardFlags came out 0x100 — instrumented
#: but with NO function table, so indirect calls cannot be validated.
PE_GUARD_CF_INSTRUMENTED = 0x00000100
PE_GUARD_CFW_INSTRUMENTED = 0x00000200
PE_GUARD_CF_FUNCTION_TABLE_PRESENT = 0x00000400

#: THE REST OF THE GUARD-FLAG WORD, named from llvm-readobj
#: (--coff-load-config), verified bit by bit with per-bit probe PEs
#: (tests/test_native_harden.py::test_guard_flag_bit_names_match_the_authoritative_parser).
#:
#: CORRECTION 2026-11-21 (second pass, reviewer-flagged): the correction
#: above was ITSELF wrong about where CET lives. It replaced "CET bits in
#: GuardFlags" with "CET's image opt-in is DllCharacteristics 0x8000" — and
#: 0x8000 in the OPTIONAL HEADER's DllCharacteristics is
#: TERMINAL_SERVER_AWARE, not CET. The real CET compatibility opt-in is an
#: EXTENDED DLL-characteristics record in the PE DEBUG DIRECTORY:
#:
#:   * Debug directory entry Type = IMAGE_DEBUG_TYPE_EX_DLLCHARACTERISTICS
#:     (20, 0x14)
#:   * its 4-byte data holds the extended characteristics word
#:   * IMAGE_DLLCHARACTERISTICS_EX_CET_COMPAT = 0x0001 in that word
#:
#: Verified against the REAL farm .pyd with llvm-readobj --coff-debug-directory:
#: the record exists, its ExtendedCharacteristics are 0x1, and llvm names the
#: bit IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT. The first "correction"
#: therefore reported a CET-compatible artefact as non-CET (it read bit 0x8000
#: of the optional header and found Terminal-Server-Aware instead), and the
#: "EXE-only linker behaviour" conclusion built on that field was unsupported.
#: The parser below reads the debug-directory record; `cet_compat` is
#: populated from THAT, and the optional-header word is reported with its
#: correct names.
#:
#:   0x00001000  PROTECT_DELAYLOAD_IAT
#:   0x00002000  DELAYLOAD_IAT_IN_ITS_OWN_SECTION
#:   0x00004000  CF_EXPORT_SUPPRESSION_INFO_PRESENT
#:   0x00008000  CF_ENABLE_EXPORT_SUPPRESSION
#:   0x00010000  CF_LONGJUMP_TABLE_PRESENT
#:   0x40000000? EH_CONTINUATION_TABLE_PRESENT (llvm names 0x00400000 this)
PE_GUARD_EXPORT_SUPPRESSION_INFO_PRESENT = 0x00004000
PE_GUARD_ENABLE_EXPORT_SUPPRESSION = 0x00008000
PE_GUARD_LONGJUMP_TABLE_PRESENT = 0x00010000
PE_GUARD_EH_CONTINUATION_TABLE_PRESENT = 0x00400000

#: DllCharacteristics CET opt-in (what /CETCOMPAT asks the linker for).
#: THE CET OPT-IN, WHERE IT ACTUALLY LIVES (2026-11-21, second correction).
#: The Debug Directory's extended DLL-characteristics record replaces the
#: earlier (wrong) "DllCharacteristics 0x8000" claim: 0x8000 in the optional
#: header is TERMINAL_SERVER_AWARE. Verified with llvm-readobj
#: --coff-debug-directory over the real farm .pyd, which carries
#: ExtendedCharacteristics 0x1 named IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT.
DEBUG_TYPE_EX_DLLCHARACTERISTICS = 20
IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT = 0x0001

#: Optional-header DllCharacteristics names (for reporting; 0x8000 here is
#: Terminal-Server-Aware, NOT CET).
DLL_CHARS_TERMINAL_SERVER_AWARE = 0x00008000
DLL_CHARS_GUARD_CF = 0x00004000

#: Offset of GuardFlags inside IMAGE_LOAD_CONFIG_DIRECTORY64, computed from the
#: field layout rather than assumed: the naive 0x70 this module first used is
#: the CFCheckFunctionPointer, so it read zero and would have reported every
#: object's GuardFlags as 0. Verified against the windows-sys binding layout.
#: The 32-bit structure uses 32-bit address fields, so its GuardFlags sit at
#: 0x58 instead (llvm/Object/COFF.h coff_load_configuration32).
LOAD_CONFIG_GUARD_FLAGS_OFFSET = 0x90
LOAD_CONFIG_GUARD_FLAGS_OFFSET32 = 0x58


def _read_guard_flags(data, num_sections, section_table, lc_va, lc_size,
                      guard_flags_offset=LOAD_CONFIG_GUARD_FLAGS_OFFSET):
    """GuardFlags from the load config, or 0 when it cannot be located.

    The data directory stores an RVA, so it must be translated through the
    section table before reading. Returning 0 on any failure is deliberate: an
    unreadable table is reported as "no guard flags", never as a pass.

    ``section_table`` is passed in rather than derived here: the first version
    re-derived it as ``opt - 16 + 2``, which reads the wrong offset and produced
    a garbage GuardFlags (0xE020B) that looked plausible.
    """
    if lc_size < guard_flags_offset + 4:
        return 0
    try:
        for index in range(min(num_sections, 96)):
            entry = section_table + index * 40
            # Section header layout: name(8) vsize(4) vaddr(4) rawsize(4)
            # rawptr(4). So +8 gives (vsize, vaddr) and +16 gives
            # (raw_size, raw_ptr). Reading +20 returns (raw_ptr, 0) and made
            # every lookup land at file offset 0 — measured, and it produced a
            # garbage GuardFlags (0xE020B) that looked plausible enough to
            # nearly be reported as fact.
            vsize, vaddr = struct.unpack_from("<II", data, entry + 8)
            raw_size, raw_ptr = struct.unpack_from("<II", data, entry + 16)
            if vaddr <= lc_va < vaddr + max(vsize, raw_size):
                file_offset = raw_ptr + (lc_va - vaddr)
                return struct.unpack_from(
                    "<I", data, file_offset + guard_flags_offset)[0]
    except (struct.error, IndexError):
        return 0
    return 0

#: The flags the drivers pass, per platform, for the record and for tests.
#:
#: These are NOT interchangeable with the mingw spellings, and getting this
#: wrong is worse than not emitting the flag at all -- measured 2026-11-19 on
#: x86_64-w64-mingw32-gcc 14.2:
#:
#:     $ x86_64-w64-mingw32-gcc -shared -o x.dll t.c -NXCOMPAT
#:     gcc: error: unrecognized command-line option '-NXCOMPAT'
#:
#: The build FAILS. An earlier version of the driver emitted ``-`` + the MSVC
#: name for every Windows runner, which would have turned "harden the Windows
#: build" into "the Windows build does not compile". The ``/`` names are MSVC
#: only; ``MINGW_*`` below are what a gcc front end accepts.
WINDOWS_COMPILE_FLAGS = (
    "/DYNAMICBASE", "/NXCOMPAT", "/GUARD:CF", "/CETCOMPAT",
    "/HIGHENTROPYVA", "/GS", "/guard:ehcont",
)
WINDOWS_LINK_FLAGS = ("/DYNAMICBASE", "/NXCOMPAT", "/GUARD:CF", "/CETCOMPAT")

#: mingw (gcc front end). GNU ld 2.44 has NO Control Flow Guard support --
#: ``--guard:cf`` is an lld-link option and ``/guard:cf`` passed through
#: ``-Wl,`` is read as a file name ("cannot find /guard:cf"). So CFG is simply
#: not reachable from a mingw toolchain, and claiming it would be a lie. The
#: three that ARE reachable are emitted here.
MINGW_LINK_FLAGS = (
    "-Wl,--dynamicbase", "-Wl,--high-entropy-va", "-Wl,--nxcompat",
)
MINGW_COMPILE_FLAGS = ("-fstack-protector-strong",)

MACOS_COMPILE_FLAGS = (
    "-fPIE", "-fstack-protector-strong", "-mmacosx-version-min=10.15",
)
MACOS_LINK_FLAGS = ("-pie", "-Wl,-dead_strip")


def elf_note():
    """Placeholder report for an ELF object on a non-Linux runner.

    ELF hardening (RELRO/NX/canaries/stripped/single export) is verified by
    pydeobsbench on Linux, where the platform tools exist. Recorded here so an
    attestation always carries a hardening entry rather than an absent field,
    which would read as "not checked".
    """
    return {"kind": "elf", "valid": True,
            "note": "ELF hardening verified on the linux runner by pydeobsbench"}


def unknown_note():
    """Report for an object whose magic is not recognised."""
    return {"kind": "unknown", "valid": False,
            "note": "object magic not recognised; hardening not verifiable"}


def _rva_to_offset(data, num_sections, section_table, rva):
    """Translate an RVA to a file offset, or None.

    One helper for every enumeration below. The section header gives
    ``(vsize, vaddr)`` at +8 and ``(raw_size, raw_ptr)`` at +16 — reading +20
    returns ``(raw_ptr, 0)`` and lands every lookup at file offset 0, which is a
    mistake that was actually made in this module and is now pinned by a test.
    """
    try:
        for index in range(min(num_sections, 96)):
            entry = section_table + index * 40
            vsize, vaddr = struct.unpack_from("<II", data, entry + 8)
            raw_size, raw_ptr = struct.unpack_from("<II", data, entry + 16)
            if vaddr <= rva < vaddr + max(vsize, raw_size):
                return raw_ptr + (rva - vaddr)
    except (struct.error, IndexError):
        return None
    return None


def _read_cstring(data, offset, limit=256):
    if offset is None or offset < 0 or offset >= len(data):
        return ""
    end = data.find(b"\x00", offset, min(offset + limit, len(data)))
    if end < 0:
        end = min(offset + limit, len(data))
    return data[offset:end].decode("ascii", "replace")


def _read_extended_dllcharacteristics(data, num_sections, section_table,
                                      dbg_rva, dbg_size):
    """(cet_compat, extended_word) from the Debug Directory's type-20 record.

    WHERE CET COMPATIBILITY ACTUALLY LIVES (2026-11-21, reviewer-flagged
    second correction). The optional header's DllCharacteristics 0x8000 is
    TERMINAL_SERVER_AWARE; the CET opt-in is a Debug Directory entry of type
    IMAGE_DEBUG_TYPE_EX_DLLCHARACTERISTICS (20) whose 4-byte payload is the
    extended characteristics word, with bit 0x1 =
    IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT.

    Returns ``(False, 0)`` on any failure — an unreadable record is reported
    as "not CET-compatible" rather than as a pass, mirroring the fail-closed
    convention of _read_guard_flags. Verified against the REAL farm .pyd with
    llvm-readobj --coff-debug-directory: the record exists there, its
    ExtendedCharacteristics are 0x1, and this parser must agree with llvm.
    """
    if not dbg_rva or not dbg_size:
        return False, 0
    base = _rva_to_offset(data, num_sections, section_table, dbg_rva)
    if base is None:
        return False, 0
    # IMAGE_DEBUG_DIRECTORY entries are 28 bytes:
    #   0x00 Characteristics (4)
    #   0x04 TimeDateStamp (4)
    #   0x08 MajorVersion (2)  0x0A MinorVersion (2)
    #   0x0C Type (4)
    #   0x10 SizeOfData (4)
    #   0x14 AddressOfRawData (4)
    #   0x18 PointerToRawData (4)
    try:
        entries = dbg_size // 28
        for index in range(min(entries, 64)):
            entry = base + index * 28
            dtype = struct.unpack_from("<I", data, entry + 0x0C)[0]
            if dtype != DEBUG_TYPE_EX_DLLCHARACTERISTICS:
                continue
            size_of_data = struct.unpack_from("<I", data, entry + 0x10)[0]
            raw_ptr = struct.unpack_from("<I", data, entry + 0x18)[0]
            if size_of_data < 4 or not raw_ptr:
                continue
            if raw_ptr + 4 > len(data):
                continue
            extended = struct.unpack_from("<I", data, raw_ptr)[0]
            return (bool(extended & IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT),
                    extended)
    except (struct.error, IndexError):
        return False, 0
    return False, 0


def enumerate_pe_exports(data):
    """Names the object EXPORTS, read from the export directory (index 0).

    §3 asks for "PE import/export inspection", and on Windows the export table is
    the analogue of ``nm -D`` on ELF: it is what an analyst reads first, without
    reversing anything. For a Python extension the only export a correct build
    needs is ``PyInit_<module>``; anything more is a readable name surface.

    Returns ``{"present": bool, "names": [...], "dll_name": str}``. An
    unparseable table reports ``present: True, error: ...`` rather than an empty
    list, because "no exports" and "could not read the exports" are different
    findings and only one of them is good news.
    """
    out = {"present": False, "names": [], "dll_name": ""}
    try:
        if data[:2] != b"MZ":
            return out
        e = struct.unpack_from("<I", data, 0x3C)[0]
        if data[e:e + 4] != b"PE\0\0":
            return out
        coff = e + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt = coff + 20
        magic = struct.unpack_from("<H", data, opt)[0]
        dirs_off = opt + (112 if magic == 0x20B else 96)
        section_table = opt + opt_size
        exp_rva, exp_size = struct.unpack_from("<II", data, dirs_off)
        if not exp_rva or not exp_size:
            return out
        out["present"] = True
        base = _rva_to_offset(data, num_sections, section_table, exp_rva)
        if base is None:
            out["error"] = "export directory RVA not mapped by any section"
            return out
        # IMAGE_EXPORT_DIRECTORY: Name(4) Base(4) NumberOfFunctions(4)
        # NumberOfNames(4) AddressOfFunctions(4) AddressOfNames(4)
        # AddressOfNameOrdinals(4)
        name_rva = struct.unpack_from("<I", data, base + 12)[0]
        num_names = struct.unpack_from("<I", data, base + 24)[0]
        names_rva = struct.unpack_from("<I", data, base + 32)[0]
        out["dll_name"] = _read_cstring(
            data, _rva_to_offset(data, num_sections, section_table, name_rva))
        table = _rva_to_offset(data, num_sections, section_table, names_rva)
        if table is None:
            out["error"] = "export name table RVA not mapped"
            return out
        names = []
        for index in range(min(num_names, 4096)):
            rva = struct.unpack_from("<I", data, table + index * 4)[0]
            names.append(_read_cstring(
                data, _rva_to_offset(data, num_sections, section_table, rva)))
        out["names"] = [n for n in names if n]
    except (struct.error, IndexError) as exc:
        out["error"] = "export parse failed: %s" % (str(exc)[:80],)
    return out


def enumerate_pe_imports(data):
    """DLLs and symbols the object IMPORTS (import directory, index 1).

    The import surface is the other half of "PE import inspection": it names the
    libraries the artefact depends on, which is both a provenance signal (does a
    "self-contained" payload pull in unusual DLLs?) and an analysis aid (an
    analyst reads the import list to guess behaviour).

    Returns ``{"present": bool, "dlls": [...], "symbols": {dll: [...]}}``.
    """
    out = {"present": False, "dlls": [], "symbols": {}}
    try:
        if data[:2] != b"MZ":
            return out
        e = struct.unpack_from("<I", data, 0x3C)[0]
        if data[e:e + 4] != b"PE\0\0":
            return out
        coff = e + 4
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt = coff + 20
        magic = struct.unpack_from("<H", data, opt)[0]
        dirs_off = opt + (112 if magic == 0x20B else 96)
        is64 = magic == 0x20B
        section_table = opt + opt_size
        imp_rva, imp_size = struct.unpack_from("<II", data, dirs_off + 8)
        if not imp_rva or not imp_size:
            return out
        out["present"] = True
        cursor = _rva_to_offset(data, num_sections, section_table, imp_rva)
        if cursor is None:
            out["error"] = "import directory RVA not mapped"
            return out
        # IMAGE_IMPORT_DESCRIPTOR: OriginalFirstThunk(4) TimeDateStamp(4)
        # ForwarderChain(4) Name(4) FirstThunk(4) -- terminated by an all-zero
        # entry. 20 bytes each.
        for index in range(min(512, imp_size // 20 or 512)):
            entry = cursor + index * 20
            if entry + 20 > len(data):
                break
            oft, _ts, _fwd, name_rva, ft = struct.unpack_from("<IIIII",
                                                              data, entry)
            if not (oft or name_rva or ft):
                break
            dll = _read_cstring(
                data, _rva_to_offset(data, num_sections, section_table,
                                     name_rva))
            if dll:
                out["dlls"].append(dll)
                out["symbols"].setdefault(dll, [])
            thunk = oft or ft
            thunk_off = _rva_to_offset(data, num_sections, section_table, thunk)
            if thunk_off is None:
                continue
            width = 8 if is64 else 4
            for slot in range(512):
                pos = thunk_off + slot * width
                if pos + width > len(data):
                    break
                value = (struct.unpack_from("<Q", data, pos)[0] if is64
                         else struct.unpack_from("<I", data, pos)[0])
                if not value:
                    break
                # High bit set = import by ordinal; the low bits are then an
                # ordinal, not a name offset. Record it so the surface is not
                # silently under-reported.
                if value & (1 << (63 if is64 else 31)):
                    if dll:
                        out["symbols"][dll].append(
                            "#%d" % (value & 0xFFFF,))
                    continue
                off = _rva_to_offset(data, num_sections, section_table,
                                     value & 0x7FFFFFFF)
                # IMAGE_IMPORT_BY_NAME: Hint(2) then the ASCII name.
                name = _read_cstring(data, (off + 2) if off is not None else None)
                if name and dll:
                    out["symbols"][dll].append(name)
    except (struct.error, IndexError) as exc:
        out["error"] = "import parse failed: %s" % (str(exc)[:80],)
    return out


def verify_pe_bytes(data):
    """Report the PE hardening the object ACTUALLY carries.

    Parses the DOS header, the PE signature, the COFF header and
    ``OptionalHeader.DllCharacteristics``. Returns a dict of booleans plus the
    raw value, and ``valid: False`` when the bytes are not a PE at all -- an
    unparseable object must never read as "hardened".

    **CFG needs more than its flag bit.** Measured 2026-11-19 on lld-link 19
    with ``-guard:cf``: the linker sets ``DllCharacteristics`` bit 0x4000 and
    prints

        warning: Control Flow Guard is enabled but '_load_config_used' is
        missing

    and the resulting object has an EMPTY load-config data directory, so no
    guard function table, no guard flags, nothing for the loader to enforce.
    The bit alone is a declaration. ``cfg_data`` therefore reports whether the
    load-config directory actually carries a payload, and ``check`` treats a
    declared-but-empty CFG as NOT satisfied. A verifier that accepted the bit
    would be reporting exactly the kind of reassurance this project keeps
    having to retract.
    """
    out = {"kind": "pe", "valid": False, "dll_characteristics": None,
           "aslr": False, "high_entropy_va": False, "dep": False,
           "cfg": False, "cfg_data": False, "authenticode": False,
           "authenticode_verified": False, "authenticode_reason": "not checked",
           "debug_directory": False, "load_config_size": 0,
           "sections": 0, "opt_size": 0,
           # Load-config-derived keys are present from the start so the
           # report's SHAPE never depends on what the object turned out to
           # contain. A caller iterating the report must not get KeyError for
           # an object that happens to declare no load config.
           "cfg_guard_flags": 0, "cfg_instrumented": False,
           "cfg_function_table": False,
           "guard_export_suppression_info": False,
           "guard_longjump_table": False,
           "guard_eh_continuation_table": False,
           "cet_compat": False,
           "ex_dllcharacteristics": 0, "terminal_server_aware": False,
           "dll_guard_cf": False}
    if not data or data[:2] != b"MZ":
        return out
    try:
        # Structural length validation comes before ANY field-driven parse.
        # ``struct.unpack_from`` only proves that the exact bytes this parser
        # reads are present.  That is not enough for a PE: a buffer missing the
        # tail of the declared optional header still contains Magic,
        # DllCharacteristics and the low data-directory entries, so the old
        # parser accepted a structurally truncated image whenever the missing
        # byte was past the last field it happened to consume.  A verifier for
        # a security feature must fail closed unless every byte the COFF header
        # declares as part of those headers is actually in the buffer.
        if len(data) < 0x40:
            out["error"] = "PE parse failed: truncated DOS header"
            return out
        e_lfanew = struct.unpack_from("<I", data, 0x3C)[0]
        if e_lfanew < 0x40:
            out["error"] = "PE parse failed: PE header overlaps the DOS header"
            return out
        if e_lfanew + 4 > len(data):
            out["error"] = "PE parse failed: truncated PE signature"
            return out
        if data[e_lfanew:e_lfanew + 4] != b"PE\0\0":
            return out
        coff = e_lfanew + 4
        coff_end = coff + 20
        if coff_end > len(data):
            out["error"] = "PE parse failed: truncated COFF header"
            return out
        num_sections = struct.unpack_from("<H", data, coff + 2)[0]
        opt_size = struct.unpack_from("<H", data, coff + 16)[0]
        opt = coff_end
        opt_end = opt + opt_size
        if opt_size < 2:
            out["error"] = "PE parse failed: optional header too small for magic"
            return out
        if opt_end > len(data):
            out["error"] = "PE parse failed: truncated optional header"
            return out
        magic = struct.unpack_from("<H", data, opt)[0]
        if magic == 0x20B:      # PE32+
            dll_off = opt + 70
            num_dirs_off = opt + 108
            dirs_off = opt + 112
            fixed_opt_size = 112
            dirs_rel_off = 112
        elif magic == 0x10B:    # PE32
            dll_off = opt + 70
            num_dirs_off = opt + 92
            dirs_off = opt + 96
            fixed_opt_size = 96
            dirs_rel_off = 96
        else:
            return out
        if opt_size < fixed_opt_size:
            out["error"] = "PE parse failed: optional header too small for fixed fields"
            return out
        num_dirs = struct.unpack_from("<I", data, num_dirs_off)[0]
        if num_dirs and opt_size < dirs_rel_off + num_dirs * 8:
            out["error"] = "PE parse failed: optional header too small for data directories"
            return out
        dll = struct.unpack_from("<H", data, dll_off)[0]
        out.update({
            "valid": True,
            "dll_characteristics": dll,
            "aslr": bool(dll & PE_DYNAMIC_BASE),
            "high_entropy_va": bool(dll & PE_HIGH_ENTROPY_VA),
            "dep": bool(dll & PE_NX_COMPAT),
            "cfg": bool(dll & PE_GUARD_CF),
        })
        # Security directory (index 4) = Authenticode; debug directory = 6;
        # load config = 10 (the one that makes CFG real).
        if num_dirs > 4:
            sec_size = struct.unpack_from("<I", data, dirs_off + 4 * 8 + 4)[0]
            # A certificate table EXISTING is not a signature that VERIFIES
            # (measured 2026-11-20: the build emitted a valid generic PKCS#7
            # blob that was not Windows-Authenticode at all, and this field
            # said True throughout). Report both: the directory presence, and
            # -- when a table exists -- whether the image's digest actually
            # appears in the signed content.
            out["authenticode"] = sec_size > 0
            if sec_size > 0:
                try:
                    from obfuscator.authenticode_verify import (
                        verify_pe_signature)
                    _sig = verify_pe_signature(data)
                    verified = (
                        _sig.get("ok") is True
                        and _sig.get("message_digest_matches") is True
                        and _sig.get("signer_signature_verified") is True
                        and bool(_sig.get("cms_backend"))
                    )
                    out["authenticode_verified"] = verified
                    out["authenticode_reason"] = _sig.get("reason", "") or (
                        "CMS verifier did not return required evidence")
                except Exception as _sig_exc:
                    out["authenticode_verified"] = False
                    out["authenticode_reason"] = (
                        "signature could not be checked (%s)"
                        % (type(_sig_exc).__name__,))
            else:
                out["authenticode_verified"] = False
                out["authenticode_reason"] = "no certificate table"
        if num_dirs > 6:
            dbg_size = struct.unpack_from("<I", data, dirs_off + 6 * 8 + 4)[0]
            out["debug_directory"] = dbg_size > 0
        if num_dirs > 10:
            lc_va, lc_size = struct.unpack_from("<II", data,
                                                dirs_off + 10 * 8)
            out["load_config_size"] = lc_size
            # CFG metadata lives in the load config; an empty directory means
            # the flag is a declaration with nothing behind it.
            out["cfg_data"] = lc_size > 0
            if lc_size > 0:
                # Read GuardFlags from the load config itself. Being present is
                # NOT the same as being effective: measured 2026-11-19 on
                # lld-link 19 with a supplied `_load_config_used`, the table is
                # emitted with GuardFlags = 0x100 (IMAGE_GUARD_CF_INSTRUMENTED)
                # and no CF_FUNCTION_TABLE_PRESENT bit — CFG checks were
                # compiled in, but there is no function table for the loader to
                # validate indirect calls against. That is a weaker state than
                # full CFG, and reporting only "cfg_data present" would hide it.
                out["cfg_guard_flags"] = _read_guard_flags(
                    data, num_sections, opt + opt_size, lc_va, lc_size,
                    LOAD_CONFIG_GUARD_FLAGS_OFFSET if magic == 0x20B
                    else LOAD_CONFIG_GUARD_FLAGS_OFFSET32)
                flags = out["cfg_guard_flags"]
                out["cfg_instrumented"] = bool(flags & PE_GUARD_CF_INSTRUMENTED)
                out["cfg_function_table"] = bool(
                    flags & PE_GUARD_CF_FUNCTION_TABLE_PRESENT)
                # THE GUARD-FLAG WORD HAS NO CET BITS (measured 2026-11-21,
                # llvm-readobj --coff-load-config over per-bit probes and over
                # the real farm .pyd). This module used to name 0x4000
                # "XFG_ENABLED", 0x40000 "CET_SHADOW_STACK" and 0x100000
                # "CET_USER_COMPAT" and reported a 0x4000-bearing object as
                # "CET verified reachable". LLVM names those bits
                # CF_EXPORT_SUPPRESSION_INFO_PRESENT, an unnamed word and
                # CF_LONGJUMP-adjacent metadata, and names 0x400000 — the
                # value some SDKs call IMAGE_GUARD_XFG_ENABLED —
                # EH_CONTINUATION_TABLE_PRESENT. Every CET label in this word
                # was measuring export-suppression and longjump metadata.
                # The authoritative names are now recorded, and CET's real
                # opt-in is read where it lives: DllCharacteristics 0x8000
                # (IMAGE_DLLCHARACTERISTICS_CET_COMPAT, what /CETCOMPAT sets).
                out["guard_export_suppression_info"] = bool(
                    flags & PE_GUARD_EXPORT_SUPPRESSION_INFO_PRESENT)
                out["guard_longjump_table"] = bool(
                    flags & PE_GUARD_LONGJUMP_TABLE_PRESENT)
                out["guard_eh_continuation_table"] = bool(
                    flags & PE_GUARD_EH_CONTINUATION_TABLE_PRESENT)
        # CET's image-level opt-in is the DEBUG DIRECTORY's extended
        # DLL-characteristics record — NOT the optional header's
        # DllCharacteristics word, whose 0x8000 bit is TERMINAL_SERVER_AWARE.
        # CORRECTION HISTORY (2026-11-21, two passes): this parser first read
        # CET bits from GuardFlags (wrong — they are export-suppression and
        # longjump metadata), then from DllCharacteristics 0x8000 (wrong —
        # that is Terminal-Server-Aware). The reviewer caught the second
        # error; llvm-readobj --coff-debug-directory over the REAL farm .pyd
        # settles it: the object carries a type-20 record whose
        # ExtendedCharacteristics are 0x1
        # (IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT) — i.e. the farm .pyd IS
        # CET-compatible, and the first correction had reported a
        # CET-compatible artefact as non-CET.
        if num_dirs > 6:
            dbg_rva, dbg_size = struct.unpack_from(
                "<II", data, dirs_off + 6 * 8)
            out["debug_directory"] = dbg_size > 0
            out["cet_compat"], out["ex_dllcharacteristics"] = \
                _read_extended_dllcharacteristics(
                    data, num_sections, opt + opt_size, dbg_rva, dbg_size)
        if num_dirs > 0:
            _dll_chars = struct.unpack_from("<H", data, opt + 70)[0]
            out["dll_characteristics"] = _dll_chars
            # NAMED CORRECTLY (second correction, 2026-11-21): 0x8000 in the
            # optional header is TERMINAL_SERVER_AWARE; the CET bit is NOT in
            # this word. Reported with its right name so no consumer can
            # mistake it for CET again.
            out["terminal_server_aware"] = bool(
                _dll_chars & DLL_CHARS_TERMINAL_SERVER_AWARE)
            out["dll_guard_cf"] = bool(_dll_chars & DLL_CHARS_GUARD_CF)
        #
        # EVERY load-config-derived key is defaulted, not just the CET ones.
        # Measured 2026-11-19: an object with no load-config directory raised
        # KeyError on `cfg_function_table` in a consumer that iterated the
        # report, because that key was only created inside the `lc_size > 0`
        # branch. A report whose shape depends on the object is a trap for
        # every caller; the parser now always returns the same keys and lets
        # the VALUES say "absent".
        out.setdefault("cfg_guard_flags", 0)
        out.setdefault("cfg_instrumented", False)
        out.setdefault("cfg_function_table", False)
        out.setdefault("guard_export_suppression_info", False)
        out.setdefault("guard_longjump_table", False)
        out.setdefault("guard_eh_continuation_table", False)
        out.setdefault("dll_characteristics", None)
        out.setdefault("cet_compat", False)
        out.setdefault("ex_dllcharacteristics", 0)
        out.setdefault("terminal_server_aware", False)
        out.setdefault("debug_directory", False)
        out.setdefault("dll_guard_cf", False)
        out["sections"] = num_sections
        out["opt_size"] = opt_size
    except (struct.error, IndexError) as exc:
        out["valid"] = False
        out["error"] = "PE parse failed: %s" % (str(exc)[:120],)
        return out
    return out


def verify_macho_bytes(data):
    """Report the Mach-O hardening the object ACTUALLY carries.

    Handles 64-bit little-endian Mach-O (what clang emits on x86_64/arm64) and
    FAT binaries (first slice). ``hardened_runtime`` and ``library_validation``
    come from a code signature, which a freshly compiled object does NOT have:
    they are reported False and the caller must treat that as "not enabled",
    not as unknown.

    ``filetype`` (added 2026-11-20) distinguishes the cases, because a FALSE
    ``pie``/``signed`` means different things for different images: an MH_OBJECT
    has no LC_MAIN and is never signed, so False is EXPECTED; an MH_DYLIB or
    MH_EXECUTE with those False is a hardening defect. Without the field a
    report cannot tell "not applicable" from "missing", which is how an
    object measured on a build host reads as an unsigned artefact.
    """
    out = {"kind": "macho", "valid": False, "flags": None, "pie": False,
           "no_heap_exec": False, "stack_exec": False,
           "hardened_runtime": False, "library_validation": False,
           "signed": False, "filetype": None, "filetype_name": None,
           "signature_expected": None}
    if not data or len(data) < 32:
        return out
    try:
        # FAT headers are BIG-endian (the magic reads 0xCAFEBABE, not
        # 0xBEB0FECA), so the magic must be compared in ">I". The first version
        # of this function unpacked it little-endian and therefore never
        # recognised a universal binary: `clang -arch arm64 -arch x86_64`
        # output reported valid=False and failed its own §3 check. Caught by
        # tests/test_native_harden.py.
        magic_be = struct.unpack_from(">I", data, 0)[0]
        if magic_be == 0xCAFEBABE:   # FAT
            # LA-1564: the pre-fix verifier silently replaced the FAT
            # input with its FIRST slice only -- a universal binary
            # passed hardening verification on a hardened first
            # architecture while the architecture that actually
            # executed was unhardened or unsigned. Verify every slice
            # and aggregate worst-case: a universal binary is only as
            # hardened as its weakest architecture.
            nfat = struct.unpack_from(">I", data, 4)[0]
            if nfat < 1:
                return out
            slices = []
            for i in range(min(nfat, 64)):
                ent = 8 + i * 20
                if ent + 20 > len(data):
                    break
                offset, size = struct.unpack_from(">II", data, ent + 8)
                if offset + 4 <= len(data) and size >= 4:
                    slices.append(data[offset:offset + size])
            if not slices:
                return out
            reports = [verify_macho_bytes(s) for s in slices]
            valid = [r for r in reports if r.get("valid")]
            if not valid:
                return out
            out["slices"] = reports
            out["slice_count"] = len(reports)
            # worst-case aggregation: every boolean hardening property is
            # only as strong as the weakest valid slice
            out.update({
                "valid": True,
                "flags": valid[0].get("flags"),
                "filetype": valid[0].get("filetype"),
                "filetype_name": valid[0].get("filetype_name"),
                "signature_expected": any(
                    r.get("signature_expected") for r in valid),
                "pie": all(r.get("pie") for r in valid),
                "no_heap_exec": all(r.get("no_heap_exec") for r in valid),
                "stack_exec": any(r.get("stack_exec") for r in valid),
                "signed": all(
                    r.get("signed") or not r.get("signature_expected")
                    for r in valid),
                "hardened_runtime": all(
                    r.get("hardened_runtime") or not r.get("signature_expected")
                    for r in valid),
                "library_validation": all(
                    r.get("library_validation") or not r.get("signature_expected")
                    for r in valid),
            })
            return out
        magic = struct.unpack_from("<I", data, 0)[0]
        if magic != 0xFEEDFACF:       # MH_MAGIC_64
            return out
        flags = struct.unpack_from("<I", data, 24)[0]
        filetype = struct.unpack_from("<I", data, 12)[0]
        out.update({
            "valid": True,
            "flags": flags,
            "filetype": filetype,
            "filetype_name": _MACHO_FILETYPES.get(filetype,
                                                  "type_%d" % filetype),
            # A signature is only MEANINGFUL for a linked image. Reporting the
            # expectation separately is what keeps "object" from reading as
            # "unsigned artefact".
            "signature_expected": filetype in (2, 6, 8),  # EXECUTE, DYLIB, BUNDLE
            "pie": bool(flags & MH_PIE),
            "no_heap_exec": bool(flags & MH_NO_HEAP_EXECUTION),
            "stack_exec": bool(flags & MH_ALLOW_STACK_EXECUTION),
        })
        # A code signature is an LC_CODE_SIGNATURE (0x1D) load command. The
        # CodeDirectory's flags then say whether Hardened Runtime (CS_RUNTIME)
        # and library validation (CS_RESTRICT) are set.
        ncmds = struct.unpack_from("<I", data, 16)[0]
        sizeofcmds = struct.unpack_from("<I", data, 20)[0]
        # LA-1565: the pre-fix parser ignored sizeofcmds entirely and
        # walked commands until the buffer edge -- malformed metadata
        # (declared region smaller than the walk, overlapping or
        # out-of-region commands) was silently accepted. The load
        # commands must live inside [32, 32+sizeofcmds); a command that
        # escapes the declared region is structural corruption and ends
        # the walk instead of being trusted.
        if ncmds > 0 and sizeofcmds < 8:
            # declared commands with no declared region: structural
            # corruption -- trust nothing past the header
            return out
        region_end = min(32 + sizeofcmds, len(data)) if sizeofcmds >= 8 \
            else 32
        off = 32
        for _ in range(min(ncmds, 256)):
            if off + 8 > region_end:
                break
            cmd, cmdsize = struct.unpack_from("<II", data, off)
            if cmdsize < 8 or off + cmdsize > region_end:
                # truncated or region-escaping command: structural
                # corruption -- do not trust anything at or past it
                break
            if cmd == 0x1D:           # LC_CODE_SIGNATURE
                # LA-1565: mere presence of the load command is not
                # signature evidence -- validate the blob actually
                # parses as a CodeDirectory before reporting signed.
                if off + 16 <= len(data):
                    dataoff, datasize = struct.unpack_from("<II", data, off + 8)
                    blob = data[dataoff:dataoff + datasize]
                    # only a genuine embedded-signature superblob counts
                    # as signed -- a dangling LC_CODE_SIGNATURE pointing
                    # at garbage is structural corruption, not a signature
                    if len(blob) >= 12 and \
                            struct.unpack_from(">I", blob, 0)[0] == 0xFADE0CC0:
                        out["signed"] = True
                        out["hardened_runtime"], out["library_validation"] = \
                            _codesign_flags(blob)
                break
            off += cmdsize
    except (struct.error, IndexError):
        return {"kind": "macho", "valid": False, "flags": None, "pie": False,
                "no_heap_exec": False, "stack_exec": False,
                "hardened_runtime": False, "library_validation": False,
                "signed": False}
    return out


def _codesign_flags(superblob):
    """Return (hardened_runtime, library_validation) from a cs superblob.

    The superblob is big-endian: magic|length|count, then
    (type|offset) pairs. Type 0 is the CodeDirectory, whose `flags` field is
    the fourth uint32 (offset 0x0C) in every structure version.
    """
    try:
        if len(superblob) < 12:
            return False, False
        magic, _length, count = struct.unpack_from(">III", superblob, 0)
        if magic != 0xFADE0CC0:       # CSMAGIC_EMBEDDED_SIGNATURE
            return False, False
        for i in range(min(count, 32)):
            base = 12 + i * 8
            if base + 8 > len(superblob):
                break
            ctype, coff = struct.unpack_from(">II", superblob, base)
            if ctype != 0:            # 0 = CodeDirectory
                continue
            if coff + 0x30 > len(superblob):
                break
            cd_magic = struct.unpack_from(">I", superblob, coff)[0]
            if cd_magic != 0xFADE0C02:   # CSMAGIC_CODEDIRECTORY
                break
            # Line audit LA-196: flags is the CodeDirectory's FOURTH field —
            # magic(0x00) length(0x04) version(0x08) flags(0x0C) in every
            # version since the structure exists (cs_blobs.h). The 0x28 read
            # landed in hash fields and reported hardened-runtime=False for
            # genuinely signed objects — verification inverted.
            flags = struct.unpack_from(">I", superblob, coff + 0x0C)[0]
            return bool(flags & CS_RUNTIME), bool(flags & CS_RESTRICT)
    except (struct.error, IndexError):
        pass
    return False, False


#: What each platform MUST report, as (field, required_value) pairs.
#: A False requirement is as important as a True one: stack_exec must be ABSENT,
#: and expressing that as `stack_exec: False` in the same mapping as
#: `pie: True` is how the first version of this module got it backwards -- it
#: demanded stack execution on macOS. Tests caught it because a genuinely
#: hardened object then failed its own check.
REQUIRED = {
    "windows": (("aslr", True), ("dep", True), ("cfg", True)),
    "darwin": (("pie", True), ("no_heap_exec", True), ("stack_exec", False)),
}

#: Flags a toolchain physically cannot emit. Demanding them would make every
#: build from that toolchain fail forever, which trains an operator to ignore
#: the check -- the opposite of what §3 asks for. Reported as ``unavailable``
#: so the gap is visible rather than dropped.
#:
#: Measured 2026-11-19: GNU ld 2.44 (mingw) has no CFG option; CFG needs
#: MSVC's link.exe or lld-link. A real mingw PE reports 0x160
#: (ASLR|DEP|HIGH_ENTROPY_VA) and no CFG bit, whatever we pass.
TOOLCHAIN_UNAVAILABLE = {
    ("windows", "mingw"): ("cfg",),
    ("windows", "gcc"): ("cfg",),
}


def signing_readiness(platform_name):
    """Can this HOST produce a *trusted* signature for the artefact?

    The review asks for Authenticode on Windows and Hardened Runtime / code
    signing on macOS. Both are properties of a SIGNATURE, not of a compiler
    flag, and a signature is only worth anything if the platform trusts its
    issuer.

    Measured on this host 2026-11-19:

      * Linux: no ``codesign``, no ``rcodesign``, no ``ldid``, no
        ``osslsigncode``. ``signtool`` exists but is the NSS build and fails
        with ``SEC_ERROR_BAD_DATABASE``. There is no Windows certificate store.
      * A self-signed certificate CAN be generated here (OpenSSL 3.5 is
        present) and PKCS#7 signing is available via ``cryptography``. But a
        self-signed Authenticode signature is not trusted by Windows and a
        self-signed Mach-O signature is not accepted by Gatekeeper, so
        producing one would make the artefact *look* signed while changing
        nothing an attacker or the OS cares about.

    This function returns what is actually possible, so the build reports the
    truth instead of either claiming a signature it does not have or silently
    skipping one it was asked for. It is a capability probe, not a policy
    decision: an operator with a real certificate and a real signing tool can
    sign out of band, and this module will verify the result from the bytes.

    Returns ``{"platform", "signing_tool", "trusted_issuer_possible",
    "reason"}``.
    """
    import shutil as _shutil

    canonical = canonical_platform(platform_name)
    out = {"platform": canonical, "signing_tool": None,
           "trusted_issuer_possible": False, "reason": ""}
    if canonical == "windows":
        # osslsigncode and a working signtool are the two ways to produce an
        # Authenticode signature on a non-Windows host.
        if _shutil.which("osslsigncode"):
            out["signing_tool"] = "osslsigncode"
            out["trusted_issuer_possible"] = True
            out["reason"] = ("osslsigncode present; supply a CA-issued "
                             "certificate to sign")
        elif _shutil.which("signtool"):
            out["signing_tool"] = "signtool"
            out["reason"] = ("signtool present but no certificate store on a "
                             "POSIX host; verify with `signtool verify` once a "
                             "certificate is installed")
        else:
            out["reason"] = ("no Authenticode signing tool on this host; "
                             "Authenticode is an OPERATOR step, not a build flag")
    elif canonical == "darwin":
        for tool in ("codesign", "rcodesign"):
            if _shutil.which(tool):
                out["signing_tool"] = tool
                out["trusted_issuer_possible"] = True
                out["reason"] = ("%s present; supply an Apple Developer ID to "
                                 "sign with Hardened Runtime" % (tool,))
                break
        else:
            out["reason"] = ("no codesign/rcodesign on this host; Hardened "
                             "Runtime and library validation are OPERATOR "
                             "steps, not compiler flags")
    else:
        out["reason"] = "ELF: code signing is not part of the platform model"
    return out


def _normalise_toolchain(toolchain):
    """Map a compiler string to the key used in :data:`TOOLCHAIN_UNAVAILABLE`."""
    name = (toolchain or "").lower()
    if not name:
        return None
    if "mingw" in name:
        return "mingw"
    if "clang" in name or "lld" in name:
        return "clang"
    if "gcc" in name or name in ("cc", "g++"):
        return "gcc"
    if "msvc" in name or "cl.exe" in name or "link.exe" in name:
        return "msvc"
    return name


#: Canonical platform names, so the normalisation happens in ONE place instead
#: of being re-derived in every function (an earlier draft re-derived it three
#: times with three different spellings).
PLATFORM_ALIASES = {
    "windows": "windows", "win32": "windows", "win": "windows", "win64": "windows",
    "darwin": "darwin", "macos": "darwin", "mac": "darwin", "osx": "darwin",
}


def canonical_platform(platform_name):
    """"windows" / "darwin" / the lowercased input / ""."""
    name = (platform_name or "").lower()
    return PLATFORM_ALIASES.get(name, name)


def expected_for(platform_name, toolchain=None):
    """The hardening this project requires, as ``{field: required_value}``.

    With ``toolchain`` given, flags that toolchain cannot emit are removed from
    the requirement set; :func:`check` reports them under ``unavailable``.
    """
    canonical = canonical_platform(platform_name)
    if canonical not in REQUIRED:
        return {}
    want = dict(REQUIRED[canonical])
    for field in TOOLCHAIN_UNAVAILABLE.get(
            (canonical, _normalise_toolchain(toolchain)), ()):
        want.pop(field, None)
    return want


def check(object_report, platform_name, toolchain=None):
    """Compare what the object carries against what the build requires.

    Returns ``{"ok", "missing", "wrong", "unavailable", "inert", "report"}``.
    ``missing`` lists a required-True field that is not True; ``wrong`` lists a
    required-False field that IS set. Both fail. An unparseable object fails
    before either list is considered, because "the parser did not look" is not
    evidence of safety.

    ``inert`` lists flags that are SET but have nothing behind them — measured
    2026-11-19: lld-link sets the CFG bit while leaving the load-config
    directory empty, so no guard table exists and the loader has nothing to
    enforce. A flag with no data is the "blindly enable every flag" failure the
    review warns about, so it FAILS the check rather than passing it.

    ``unavailable`` lists flags this toolchain cannot emit (see
    :data:`TOOLCHAIN_UNAVAILABLE`). They are excluded from the verdict because
    no flag would change them, but they are named so the gap is recorded rather
    than silently treated as satisfied.
    """
    canonical = canonical_platform(platform_name)
    want = expected_for(platform_name, toolchain)
    object_type_unavailable = []
    if (canonical == "darwin" and object_report.get("kind") == "macho"
            and object_report.get("filetype") in (6, 8)):
        # MH_DYLIB/MH_BUNDLE are library images, not executables. MH_PIE and
        # MH_NO_HEAP_EXECUTION are executable-image flags; requiring them
        # from a Python extension bundle makes a correct macOS runner fail
        # without adding any enforcement. Stack execution remains forbidden.
        for _field in ("pie", "no_heap_exec"):
            if _field in want:
                want.pop(_field, None)
                object_type_unavailable.append(_field)
    missing = [field for field, value in want.items()
               if value is True and not object_report.get(field)]
    wrong = [field for field, value in want.items()
             if value is False and object_report.get(field)]
    unavailable = [field for field, _value in REQUIRED.get(canonical, ())
                   if field not in want]
    # SET but unsupported by metadata. Only CFG has a data directory today, so
    # the pairing is explicit rather than a general rule that could misfire.
    inert = []
    if object_report.get("cfg") and not object_report.get("cfg_data"):
        inert.append("cfg")
    # PARTIAL CFG, reported rather than hidden. Measured 2026-11-19: an object
    # with a supplied `_load_config_used` carries GuardFlags 0x100
    # (CF_INSTRUMENTED) but NOT 0x400 (CF_FUNCTION_TABLE_PRESENT). Checks were
    # compiled in, so indirect-call sites do verify against the guard check
    # pointer — that is real protection, and `ok` stays True. But there is no
    # function table, so calls to addresses that are not statically valid
    # targets cannot be rejected at load time. A reader deciding whether to
    # trust the object needs both facts, so the weaker one is named instead of
    # being collapsed into a boolean.
    partial = []
    if object_report.get("cfg") and object_report.get("cfg_data"):
        if not object_report.get("cfg_instrumented"):
            # Line audit LA-197: CF_INSTRUMENTED absent means the guard
            # checks were never COMPILED IN — indirect calls verify against
            # nothing at all and the GUARD_CF bit is decorative. That is not
            # a weaker-but-real protection (the function-table case below);
            # it is no protection, so it belongs with the inert verdicts
            # that fail the check, not the partial notes that don't.
            inert.append("cfg_not_instrumented")
        if not object_report.get("cfg_function_table"):
            partial.append("cfg_no_function_table")
    # CET COMPAT IS A DEBUG-DIRECTORY TYPE-20 CHARACTERISTIC (corrected
    # 2026-11-21 against llvm-readobj): IMAGE_DEBUG_TYPE_EX_DLLCHARACTERISTICS
    # carries IMAGE_DLL_CHARACTERISTICS_EX_CET_COMPAT in its payload. The
    # optional-header DllCharacteristics 0x8000 bit is TERMINAL_SERVER_AWARE,
    # not CET, and the GuardFlags word has no CET bits at all. When the image
    # claims CFG without CET compat, that is a recorded `partial` — a request
    # (/CETCOMPAT) is not a result.
    if object_report.get("cfg") and not object_report.get("cet_compat"):
        partial.append("cet_not_instrumented")
    return {"ok": (not missing and not wrong and not inert
                   and bool(object_report.get("valid"))),
            "missing": missing, "wrong": wrong,
            "unavailable": unavailable, "inert": inert,
            "partial": partial,
            "report": object_report}


def cfg_function_table_gate(object_report, toolchain):
    """The hard gate behind NIXON_REQUIRE_CFG=1, as a callable.

    Returns None when the build may proceed, or a reason string when it must
    fail. Living here rather than inline in the farm driver means the same
    code the runner executes is unit-testable on a machine without MSVC, and
    the driver stays a thin call into it.

    Enforcement is scoped to the MSVC toolchain on purpose: GNU ld has no CFG
    at all, so demanding a guard table from a mingw build would fail every
    such build forever while adding nothing. For that toolchain the verdict
    stays a recorded `partial` (see check()), which the controller surfaces.
    """
    if not isinstance(object_report, dict):
        return None
    if str(toolchain or "").lower() != "msvc":
        return None
    if not object_report.get("cfg_function_table"):
        return (
            "CFG function table MISSING: GuardFlags=%s "
            "(CF_INSTRUMENTED=%s, CF_FUNCTION_TABLE_PRESENT=False). The "
            "linker did not reserve a guard table, so indirect calls have "
            "nothing to validate against at load time. NIXON_REQUIRE_CFG=1 "
            "refuses to ship that as hardened."
            % (object_report.get("cfg_guard_flags"),
               bool(object_report.get("cfg_instrumented"))))
    return None
