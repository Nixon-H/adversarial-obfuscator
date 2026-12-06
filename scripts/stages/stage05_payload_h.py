"""
stage05_payload_h.py

Purpose:
Generates the native C/C++ header (payload.h) that embeds the obfuscated
Python payload as a byte array for the orbital-relay runtime.  Optionally
embeds crypto fragment binding data and generates the runtime manifest.

Architectural Role:
Bridge between the Python obfuscation pipeline and the Rust native runtime.
Produces payload.h consumed by the Rust build.

Execution Context:
Called from build.py after obfuscation and before native compilation.

Dependencies:
os, struct, sys, ..common, scripts.generate_payload_h, runtime.gen_manifest

Security Relevance:
Embedding the payload as a header prevents trivial file-based extraction;
crypto bindings tie execution to specific fragment hashes.
"""

import os
import struct
import sys

from ..common import log, run, ROOT, BUILD_DIR


def stage_generate_payload_h(obfuscated_py_path, opts):
    """
    Generate payload.h from the obfuscated Python payload.

    Delegates to scripts/generate_payload_h.py.  Optionally embeds
    crypto binding data if --crypto-binding is set.

    Args:
        obfuscated_py_path: path to the obfuscated .py file
        opts: argparse.Namespace with options like --crypto-binding
    """
    log("PAYLOAD_H", "Generating payload.h from obfuscated payload...")
    cmd = [sys.executable, os.path.join(ROOT, "scripts", "generate_payload_h.py"),
           "--obfuscated-py", obfuscated_py_path,
           "--output", os.path.join(ROOT, "native", "payload.h")]
    # An explicitly requested input that does not exist must abort the
    # build, not silently vanish: forwarding nothing makes generate_payload_h
    # embed a zero-length placeholder and the build "succeeds" without the
    # artifact the user asked for.
    for _flag, _attr in (("--python-dll", "python_dll"), ("--rust-exe", "rust_exe")):
        _val = getattr(opts, _attr, None)
        if not _val:
            continue
        if not os.path.exists(_val):
            raise SystemExit(
                "--package %s=%r: file does not exist -- refusing to embed "
                "a zero-length placeholder" % (_flag, _val))
        cmd.extend([_flag, _val])
    run(cmd)
    payload_h_path = os.path.join(ROOT, "native", "payload.h")
    if os.path.exists(payload_h_path):
        size = os.path.getsize(payload_h_path)
        log("PAYLOAD_H", f"Done: {payload_h_path} ({size/1024:.1f}KB)")

    # Line audit LA-270: the crypto-binding embed used to run HERE -- but
    # at payload.h generation time the current build's fragments cannot
    # exist yet, so a persistent build/ directory supplied STALE fragments
    # from a previous build.  The embed now happens only after fresh
    # fragment generation (the late pass in build.py), and is idempotent
    # so re-runs replace rather than duplicate the symbol definitions.
    if getattr(opts, 'crypto_binding', False):
        log("PAYLOAD_H",
            "crypto-binding embed deferred until after fragment generation "
            "(embedding now would bind stale or absent fragments)")


def stage_embed_crypto_binding(payload_h_path: str):
    """
    Embed crypto fragment binding data into payload.h.

    Reads the bound fragments binary from BUILD_DIR and appends C constant
    arrays to the header. The chain secret is not read from disk: it stays in
    the builder's memory and is never written beside the ciphertext.

    Args:
        payload_h_path: path to payload.h to modify in-place
    """
    crypto_binding_path = os.path.join(BUILD_DIR, "crypto_bound_fragments.bin")

    if not os.path.exists(crypto_binding_path):
        log("CRYPTO_BINDING", f"Bound fragments not found: {crypto_binding_path}")
        return

    log("CRYPTO_BINDING", "Embedding crypto binding data into payload.h...")

    with open(crypto_binding_path, "rb") as f:
        bound_data = f.read()

    if len(bound_data) < 4:
        log("ERROR", f"Bound fragments file too short ({len(bound_data)} bytes), skipping embed")
        return

    # Idempotency (LA-270): the pipeline can legitimately re-run this embed
    # after regenerating fragments.  Appending unconditionally wrote a second
    # copy of the same constexpr/const symbol definitions -- duplicate C++
    # symbols.  Strip any previously embedded block first so the header always
    # carries exactly one copy, bound to the freshest fragments.
    _begin = "// ============================================================\n// Crypto Fragment Binding"
    try:
        with open(payload_h_path, encoding='utf-8') as _rf:
            _existing = _rf.read()
        _idx = _existing.find(_begin)
        if _idx != -1:
            _existing = _existing[:_idx].rstrip() + "\n"
            with open(payload_h_path, "w", encoding='utf-8') as _wf:
                _wf.write(_existing)
            log("CRYPTO_BINDING", "Replaced previously embedded binding block")
    except OSError:
        pass

    with open(payload_h_path, "a", encoding='utf-8') as f:
        f.write("\n// ============================================================\n")
        f.write("// Crypto Fragment Binding — execution-derived cryptographic chain\n")
        f.write("// ============================================================\n\n")

        f.write(f"constexpr size_t NIXON_CRYPTO_BOUND_DATA_LEN = {len(bound_data)};\n")
        f.write(f"constexpr size_t NIXON_NUM_BOUND_FRAGMENTS = {struct.unpack('>I', bound_data[:4])[0]};\n\n")

        f.write("const uint8_t NIXON_CRYPTO_BOUND_DATA[NIXON_CRYPTO_BOUND_DATA_LEN] = {\n")
        indent = "    "
        cols = 16
        for i in range(0, len(bound_data), cols):
            chunk = bound_data[i:i + cols]
            f.write(indent + ", ".join(f"0x{b:02X}" for b in chunk) + ",\n")
        f.write("};\n\n")

        # NIXON_CHAIN_SECRET is deliberately NOT emitted.
        #
        # It used to be written here: the 32-byte secret the fragment keys are
        # derived from, as plaintext C constants, immediately after the
        # ciphertext it decrypts. That is the key taped to the lock, and it
        # bought nothing -- grep for NIXON_CHAIN_SECRET across native/*.c,
        # *.h and *.cpp finds no consumer, so the value only ever sat in a
        # shipped header waiting to be read out of the binary.
        #
        # Nothing is removed from the artefact by dropping it: the symbol was
        # never referenced. If a C-side consumer is ever written, it must get
        # the secret at run time from a source the attacker does not already
        # hold -- not from the payload it is protecting.
        log("CRYPTO_BINDING",
            "chain secret is never written to disk or emitted in payload.h")

    log("CRYPTO_BINDING", f"Embedded {len(bound_data)} bytes of bound fragment data")


def stage_runtime_manifest(output_manifest):
    """
    Generate the runtime manifest via runtime/gen_manifest.py.

    Args:
        output_manifest: path for the generated manifest
    """
    log("RUNTIME", f"Generating {output_manifest}")
    script = os.path.join(ROOT, "runtime", "gen_manifest.py")
    if not os.path.exists(script):
        # Same fail-open shape as stage_encrypt_binary: the manifest is a
        # requested pipeline output, and silently omitting it leaves the
        # downstream reality-scoring/verification chain reading stale or
        # absent data while the build reports success.
        raise SystemExit(
            "runtime/gen_manifest.py not found -- refusing to continue "
            "without the requested runtime manifest")
    run([sys.executable, script, "--output", output_manifest])
