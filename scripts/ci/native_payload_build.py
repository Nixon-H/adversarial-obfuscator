"""Runner-side native payload build + verification + manifest emission.

Runs INSIDE the CI runner with the repository checked out, so it uses the
project's own build_local_cython — exact parity with operator-side builds,
zero duplicated compile logic. Steps:

1. compile the payload through build_local_cython (AST layer + enforcement.c)
2. verify binary format magic (ELF/PE/Mach-O) — catches toolchain mixups
3. verify nx_apply_protections is exported — the loader refuses blobs without it
4. IMPORT the module on the runner itself — the strongest build-stage check:
   proof the compiled extension loads in this OS/arch/ABI environment
5. emit manifest.json (compatibility contract) + sha256 checksums

Exit non-zero on any failure — a failed leg must never produce an artifact
that downstream treats as valid.
"""
import argparse
import hashlib
import os
import platform
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from obfuscator.cibuild.manifest import (abi_tag, current_os, glibc_version,
                                         make_manifest, normalize_arch,
                                         dump_manifest, EXT_BY_OS)


def fail(msg):
    print("BUILD-FAIL: %s" % msg, file=sys.stderr)
    sys.exit(1)


def magic_of(path):
    with open(path, "rb") as f:
        head = f.read(4)
    if head[:4] == b"\x7fELF":
        return "elf"
    if head[:2] == b"MZ":
        return "pe"
    if head[:4] in (b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
                    b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",
                    b"\xca\xfe\xba\xbe"):
        return "macho"
    return "unknown"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--payload", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--source-commit", default=os.environ.get("GITHUB_SHA")
                    or os.environ.get("CI_COMMIT_SHA") or "unknown")
    ap.add_argument("--build-id", default=os.environ.get("GITHUB_RUN_ID")
                    or os.environ.get("CI_PIPELINE_ID") or "local")
    ap.add_argument("--builder", default="github")
    ap.add_argument("--runner", default=os.environ.get("RUNNER_NAME")
                    or os.environ.get("CI_RUNNER_DESCRIPTION") or "unknown")
    args = ap.parse_args()

    with open(args.payload, encoding="utf-8") as f:
        source = f.read()

    from obfuscator.core.pipeline import build_local_cython
    result = build_local_cython(source, ast_opts=None)
    if not result or not result[0]:
        fail("build_local_cython produced no blob")
    blob, modname = result

    os_key = current_os()
    ext = EXT_BY_OS.get(os_key, ".so")
    os.makedirs(args.out, exist_ok=True)
    filename = "payload%s" % ext
    binpath = os.path.join(args.out, filename)
    with open(binpath, "wb") as f:
        f.write(blob)

    # 2. format magic
    kind = magic_of(binpath)
    want = {"linux": "elf", "android": "elf", "windows": "pe",
            "darwin": "macho"}.get(os_key)
    if kind != want:
        fail("binary magic %r does not match os %r (want %r)"
             % (kind, os_key, want))

    # 3. enforcement export: scan for the symbol bytes (import test below is
    # the authoritative check; this catches strip accidents cheaply)
    if b"nx_apply_protections" not in blob:
        fail("nx_apply_protections missing — loader would refuse this blob")

    # 4. import test on the runner itself. The module name MUST match the
    # compiled PyInit_<name> export exactly — CPython refuses anything else
    # (measured: build_local_cython compiles `payload_module`, not `payload`).
    # Extract the authoritative name from the binary rather than trusting
    # the build function's return label.
    import re as _re
    _m = _re.search(rb"PyInit_([A-Za-z_][A-Za-z0-9_]*)", blob)
    if not _m:
        fail("no PyInit_* export found in binary")
    import_name = _m.group(1).decode()
    probe = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, %r); import importlib.util as u; "
         "spec = u.spec_from_file_location(%r, %r); "
         "m = u.module_from_spec(spec); spec.loader.exec_module(m); "
         "print('import-ok')"
         % (os.path.dirname(binpath), import_name, binpath)],
        capture_output=True, text=True, timeout=120)
    if "import-ok" not in (probe.stdout or ""):
        fail("extension import failed on runner: %s %s"
             % (probe.stdout[-300:], probe.stderr[-300:]))

    # 5. manifest + checksums
    sha = hashlib.sha256(blob).hexdigest()
    pyver = platform.python_version()
    libc = None
    gv = glibc_version() if os_key == "linux" else None
    if gv:
        libc = ("glibc", list(gv))
    cython_ver = None
    try:
        import Cython
        cython_ver = Cython.__version__
    except Exception:
        pass
    compiler = None
    try:
        cc = subprocess.run(["cc", "--version"], capture_output=True, text=True,
                            timeout=10)
        if cc.stdout:
            compiler = cc.stdout.splitlines()[0][:120]
    except Exception:
        pass
    m = make_manifest(
        os_key=os_key, arch=normalize_arch(), abi=abi_tag(), filename=filename,
        sha256_hex=sha, size=len(blob), source_commit=args.source_commit,
        build_id=args.build_id, builder=args.builder,
        python_version=pyver, cython_version=cython_ver, compiler=compiler,
        libc=libc, runner=args.runner,
        extra_tags=["import-verified"])
    # Payload-source identity is part of the compatibility contract: a cached
    # binary is valid ONLY for the exact payload it was compiled from. This is
    # independent of the repo commit (operators build uncommitted payloads).
    m["payload_sha256"] = hashlib.sha256(source.encode("utf-8")).hexdigest()
    with open(os.path.join(args.out, "manifest.json"), "w", encoding="utf-8") as f:
        f.write(dump_manifest(m))
    with open(os.path.join(args.out, "checksums.txt"), "w", encoding="utf-8") as f:
        f.write("%s  %s\n" % (sha, filename))
    print("BUILD-OK %s %s abi=%s sha=%s" % (os_key, normalize_arch(), abi_tag(), sha[:16]))


if __name__ == "__main__":
    main()
