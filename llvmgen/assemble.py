import os
import shutil
import subprocess
import time
import sys
import tempfile
from functools import lru_cache


@lru_cache(maxsize=8)
def _llc_opaque_pointer_flags(llc_cmd):
    """Return the opaque-pointer mode flag when this llc needs it.

    llvmgen emits opaque `ptr` IR unconditionally.  LLVM 14 accepts that IR
    only with `--opaque-pointers`; newer LLVM releases enable opaque pointers
    unconditionally and may remove the transition flag.  Probe the installed
    binary once rather than keying correctness to a version-number table.
    """
    probe = "define ptr @f(ptr %p) {\n  ret ptr %p\n}\n"
    try:
        result = subprocess.run(
            [llc_cmd, "--opaque-pointers", "-filetype=obj",
             "-o", os.devnull, "-"],
            input=probe,
            capture_output=True,
            text=True,
            timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return ["--opaque-pointers"] if result.returncode == 0 else []


def assemble(llvm_ir: str, output_path: str) -> str:
    llc_cmd = os.environ.get("LLC", "llc")

    # Intermediates for full-size builds reach hundreds of MB (pass inflation
    # plus the integrity blob); the system temp dir is a small tmpfs on many
    # machines, where the write dies ENOSPC and the failure surfaces as an
    # llvmgen error nowhere near its cause.  Write beside the output instead:
    # the operator chose that filesystem for the artefact, so it is at least
    # as big as the artefact itself.
    _tmp_dir = os.path.dirname(os.path.abspath(output_path)) or None
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".ll", delete=False, prefix="nixon_", encoding="utf-8",
        dir=_tmp_dir,
    ) as f:
        ir_path = f.name
        f.write(llvm_ir)

    try:
        # Scale the timeout to the IR text size: the integrity blob and the
        # obfuscation passes inflate full-size builds to hundreds of MB of
        # assembly input, and llc parse+compile cost grows superlinearly --
        # a flat 120s was enough for small inputs but structuraly timed out
        # correct full-size builds on shared CI runners (the tier-B shard-2
        # failure class of 2026-12-11).  The timeout bounds hangs, it is not
        # a performance budget: 3s/MB is the measured-cost curve with margin
        # on a 2-vCPU shared runner; the floor stays 120s.
        try:
            _ll_mb = os.path.getsize(ir_path) / (1024 * 1024)
        except OSError:
            _ll_mb = 0.0
        # Measured 2026-12-12: the seed=2 lane input (42MB IR, inflated to
        # ~200MB of post-pass assembly) compiles in 285s wall on a fast local
        # host, and shared 2-vCPU CI runners run 2-5x slower.  The timeout
        # exists to bound genuine hangs, never to budget legitimate work, so
        # the slope must sit beyond the slowest plausible legitimate compile:
        # 10s/MB with a 300s floor.  Duration is logged so future failures
        # carry quantitative evidence instead of guesses.
        _llc_timeout = max(300, int(120 + 10 * _ll_mb))
        _llc_start = time.monotonic()
        # -filetype=obj: llc writes the ELF object itself instead of
        # emitting assembly text for `as`.  The two-step path was not
        # portable: the IR deliberately targets x86_64-pc-linux-gnu (the
        # pipeline extracts .text machine code, so the ELF container is
        # load-bearing), but the host assembler on Windows/macOS targets
        # COFF/Mach-O and rejected the ELF-flavoured assembly outright --
        # the windows/macos seed-lane failures of 2026-12-11 ("junk at end
        # of line" inside the .s).  llc is a cross-compiler: the x86 ELF
        # object writer is registered in every stock LLVM build regardless
        # of host, so direct emission produces the identical object format
        # on every platform AND removes the assembler round-trip (the .s
        # write plus a full re-parse of hundreds of MB) from the compile.
        llc_result = subprocess.run(
            [llc_cmd, *_llc_opaque_pointer_flags(llc_cmd),
             "-filetype=obj", ir_path, "-o", output_path],
            capture_output=True,
            text=True,
            timeout=_llc_timeout,
        )
        sys.stderr.write(
            "llvmgen: llc completed rc=%d in %.1fs (%.1fMB input, timeout %ds)\n"
            % (llc_result.returncode, time.monotonic() - _llc_start,
               _ll_mb, _llc_timeout))

        if llc_result.returncode != 0:
            error_msg = llc_result.stderr.strip()
            raise RuntimeError(
                f"LLVM assembly failed (llc):\n{error_msg}"
            )

        return output_path

    except FileNotFoundError as e:
        missing = llc_cmd
        raise RuntimeError(
            f"Required tool not found: {missing}. "
            f"Install LLVM toolchain: apt install llvm-dev"
        ) from e

    except subprocess.TimeoutExpired:
        raise RuntimeError("Compilation timed out (%ds)" % _llc_timeout)

    finally:
        # On failure the .ll is the only thing that says WHICH construct llc
        # rejected -- and it used to be deleted, so the error named a file
        # that no longer existed.  Keep it for any non-zero exit, and say
        # where it went.
        _failed = sys.exc_info()[0] is not None
        _kept = []
        if _failed:
            try:
                if os.path.exists(ir_path):
                    _dest = os.path.join(tempfile.gettempdir(),
                                         "nixon_failed_" + os.path.basename(ir_path))
                    shutil.copyfile(ir_path, _dest)
                    _kept.append(_dest)
            except OSError:
                pass
            if _kept:
                sys.stderr.write("preserved IR: %s\n" % ", ".join(_kept))
        try:
            if os.path.exists(ir_path):
                os.unlink(ir_path)
        except OSError:
            pass
