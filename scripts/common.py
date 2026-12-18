"""
common.py

Purpose:
Shared infrastructure for the Nixon build pipeline. Provides path constants,
atomic file I/O, structured logging, and subprocess execution primitives used
by every stage of the pipeline.

Architectural Role:
Foundation layer — all pipeline scripts (build.py, phases, metrics) import
from this module rather than duplicating path logic or I/O helpers. Centralising
these utilities here enforces consistent error handling and a uniform logging
format across the entire codebase.

Execution Context:
Imported at module load time by build.py and phase files. Path constants are
evaluated once relative to this file's location on disk.

Dependencies:
- os, sys, json: standard library path/module resolution
- shutil: file copy operations
- subprocess: external tool execution
- time: log timestamp formatting

Security Relevance:
atomic_write prevents partial-file-read races by writing to a temp path then
renaming atomically. run() surfaces command output for auditability.
"""
import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
import shutil  # noqa: F401 (this line binds a name used by an embedded template)
import subprocess
import sys  # noqa: F401 (this line binds a name used by an embedded template)
import time

# Root of the project repository — derived from this file's location
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Primary output directory for all build artifacts.  NX_BUILD_DIR
# overrides it: the flag-isolation harness (and any consumer that needs
# hermetic per-lane sidecars) points each lane at its own tree so cached
# manifests/blobs/kernels/fragments from one build can never leak into
# the next (LA-351).
BUILD_DIR = os.path.abspath(
    os.environ.get("NX_BUILD_DIR") or os.path.join(ROOT, "build"))

# Directory containing Rust relay source code
RELAY_DIR = os.path.join(ROOT, "relay")

# Path to the obfuscator entry point.  The pipeline is a package, not a
# single module, so the fallback invocation is a module run:
#   python3 -m obfuscator.core.pipeline obfuscate <src> -o <dst>
# The old value (obfuscator/core.py) named a file that does not exist, so
# the ImportError fallback it guarded would itself have crashed.
OBFUSCATOR = ["-m", "obfuscator.core.pipeline"]

# JSON configuration for the Rust relay build
CONFIG_FILE = os.path.join(ROOT, "config", "relay.json")

# Fallback configuration file with default settings
DEFAULT_CONFIG = os.path.join(ROOT, "config", "default.json")


def atomic_write(path, data, mode="w"):
    """
    atomic_write

    Purpose:
    Write data to a file atomically: content is first written to a temporary
    sibling file, then renamed over the target. This prevents partial reads
    by other processes and leaves no half-written files on crash.

    Inputs:
    - path (str): destination file path
    - data (str | bytes): content to write
    - mode (str): file open mode, default "w" (text), "wb" for binary

    Outputs:
    - None. On failure the temp file is cleaned up before the exception
      propagates.

    Security:
    Atomic rename guarantees readers see either the old content or the new
    content, never a partial write. Temp file is removed on error to avoid
    leaking sensitive data to disk.
    """
    # The temp name must be unique per writer.  A fixed "path + .tmp"
    # meant two concurrent builds of the same target wrote to the SAME
    # temporary file: one build's content could win the rename, and a
    # reader could see the other's bytes.  The pid plus random suffix
    # makes the temp file private to this writer.
    unique = "%s.%d.%s" % (path, os.getpid(), os.urandom(6).hex())
    try:
        # Always UTF-8 for text. Windows defaults to cp1252, and every artefact
        # this project writes contains non-ASCII identifiers by design, so an
        # unqualified open here fails on Windows with UnicodeEncodeError.
        _kw = {} if "b" in mode else {"encoding": "utf-8"}
        with open(unique, mode, **_kw) as f:
            f.write(data)
        # os.replace, not os.rename: on Windows rename FAILS when the target
        # already exists (WinError 183), while on POSIX it silently replaces.
        # Every second build in the same directory therefore failed on Windows --
        # masked in CI because one build per job was the norm until the flag
        # matrices started running twenty sequentially.
        os.replace(unique, path)
    except BaseException:
        if os.path.exists(unique):
            os.remove(unique)
        raise


ERROR_COUNT = 0


def refuse_success_after_phase_errors():
    """Fail the build driver when any guarded phase logged an error.

    This is executable behaviour rather than a textual end-of-main idiom: a
    phase can print ERROR and still otherwise reach the completion path, so
    the success/failure decision must be made in one narrow helper that tests
    can exercise directly with both polarities.
    """
    if ERROR_COUNT:
        log("ERROR", f"Pipeline incomplete: {ERROR_COUNT} phase error(s); refusing successful exit")
        raise SystemExit(1)


def log(phase, msg):
    """
    log

    Purpose:
    Emit a timestamped, phase-labelled message to stdout. Every pipeline stage
    uses this for a consistent, grep-able log format.

    Inputs:
    - phase (str): short label identifying the pipeline stage (padded to 12
      characters in output)
    - msg (str): informative message

    Outputs:
    - None. Prints to stdout.
    """
    global ERROR_COUNT
    if phase == "ERROR":
        ERROR_COUNT += 1
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] [{phase:>12}] {msg}")


def run(cmd, cwd=None, check=True, timeout=900):
    """
    run

    Purpose:
    Execute an external command, log it, and return the completed process.
    Centralised here so every pipeline stage logs commands uniformly and
    errors are handled consistently.

    Inputs:
    - cmd (list[str] | str): command to execute
    - cwd (str | None): working directory (defaults to ROOT)
    - check (bool): if True, raise CalledProcessError on non-zero exit
    - timeout (float | None): seconds before the child is killed
      (default 900; None disables). Callers with tighter budgets pass
      their own value through.

    Outputs:
    - subprocess.CompletedProcess: result with stdout, stderr, returncode

    Security:
    The command is logged before execution, providing an audit trail of
    every external tool invocation. The caller must validate command
    arguments as this function does not perform input sanitisation.
    """
    log("CMD", " ".join(cmd) if isinstance(cmd, list) else cmd)
    result = subprocess.run(cmd, cwd=cwd or ROOT, check=False, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if check and result.returncode != 0:
        # Failure output lives at the END: a cargo/make sequence prints
        # pages of "Compiling ..." progress before the error that matters,
        # so head-truncation kept the noise and dropped the cause -- the
        # windows `make relay` lane failure of 2026-12-13 carried only the
        # outer CalledProcessError traceback and was undiagnosable for
        # exactly this reason.  Log the tail, and persist the untruncated
        # streams beside the build log so CI artifact uploads capture
        # everything regardless of truncation.
        for stream_name, stream in (("stdout", result.stdout),
                                    ("stderr", result.stderr)):
            if stream:
                try:
                    import os as _os
                    _tail = stream[-4000:]
                    log("CMD", f"{stream_name} (tail):\n{_tail}")
                    _dump = _os.path.join(
                        _os.environ.get("NIXON_BUILD_LOG_DIR", _os.getcwd()),
                        "failed-cmd-%d-%s.log" % (_os.getpid(), stream_name))
                    with open(_dump, "w", encoding="utf-8") as _fh:
                        _fh.write("cmd: %s\n\n" % (
                            " ".join(cmd) if isinstance(cmd, list) else cmd))
                        _fh.write(stream)
                    log("CMD", f"full {stream_name} written to {_dump}")
                except Exception:
                    pass
        result.check_returncode()
    return result
