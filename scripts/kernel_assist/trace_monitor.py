from __future__ import annotations

import ctypes
import ctypes.util
import logging
import os
import sys
from types import TracebackType
from typing import Optional

from .detector import detect_kernel_capabilities, KernelCapabilities

log = logging.getLogger(__name__)

_libc: Optional[ctypes.CDLL] = None
_libc_path = ctypes.util.find_library("c")
if _libc_path:
    try:
        _libc = ctypes.CDLL(_libc_path, use_errno=True)
    except Exception:
        _libc = None


class IntrospectionUnavailableError(RuntimeError):
    """Raised when process introspection cannot answer on this platform."""


class TraceMonitor:
    """Process introspection through kernel facilities.

    Reads Linux ``/proc`` for memory maps, process status and debugger
    detection.  Syscall tracing through ptrace is deliberately not offered
    in-process: PTRACE_TRACEME would make the *caller* the tracee and freeze
    it on its next exec or signal (see :meth:`trace_syscalls`).

    LA-642 truth-in-capability: procfs introspection is Linux-specific.  The
    query methods raise :class:`IntrospectionUnavailableError` when the
    platform or procfs files cannot answer; they never encode that condition
    as a false debugger verdict, an empty map, or an empty status dict.
    :meth:`introspection_capability` is the non-raising discovery API for
    callers that want to gate the probes in advance.  Context-manager safe.
    """

    def __init__(
        self,
        capabilities: Optional[KernelCapabilities] = None,
        *,
        proc_root: str = "/proc",
        platform_system: Optional[str] = None,
    ) -> None:
        self._caps = capabilities or detect_kernel_capabilities()
        self._proc_root = os.fspath(proc_root)
        self._platform_system = platform_system if platform_system is not None else sys.platform
        self._tracing = False
        self._closed = False

    @property
    def features(self) -> KernelCapabilities:
        return self._caps

    def _linux_procfs_platform(self) -> bool:
        """True only for Linux, the platform this /proc layout describes."""
        return self._platform_system.lower().startswith("linux")

    def _proc_self_path(self, leaf: str) -> str:
        return os.path.join(self._proc_root, "self", leaf)

    def introspection_capability(self) -> dict[str, object]:
        """Describe platform/procfs support without changing process state.

        ``supported`` means every procfs-backed query in this class can be
        attempted.  The per-operation map is granular because debugger/status
        introspection needs only ``status`` while memory-map introspection
        needs ``maps``.  On non-Linux platforms the answer is explicitly
        unsupported even if a lookalike /proc tree happens to exist.
        """
        status_path = self._proc_self_path("status")
        maps_path = self._proc_self_path("maps")
        status_exists = os.path.isfile(status_path)
        maps_exists = os.path.isfile(maps_path)
        platform_supported = self._linux_procfs_platform()
        operations = {
            "detect_debugger": bool(platform_supported and status_exists),
            "get_process_status": bool(platform_supported and status_exists),
            "read_memory_maps": bool(platform_supported and maps_exists),
        }
        if not platform_supported:
            detail = (
                "Linux procfs introspection unsupported on platform %r"
                % (self._platform_system,)
            )
        elif not (status_exists and maps_exists):
            missing = []
            if not status_exists:
                missing.append(status_path)
            if not maps_exists:
                missing.append(maps_path)
            detail = "Linux procfs introspection files missing: " + ", ".join(missing)
        else:
            detail = "Linux procfs introspection available"
        return {
            "supported": bool(all(operations.values())),
            "platform_supported": platform_supported,
            "platform": self._platform_system,
            "proc_root": self._proc_root,
            "status_path": status_path,
            "maps_path": maps_path,
            "status_present": status_exists,
            "maps_present": maps_exists,
            "operations": operations,
            "detail": detail,
        }

    def _open_proc_self(self, leaf: str, operation: str):
        """Open a Linux procfs file or raise a capability diagnostic.

        This helper deliberately has no silent fallback: platform absence,
        missing procfs, and permission errors are all distinct exceptional
        diagnostics rather than false/empty measurement values.
        """
        if not self._linux_procfs_platform():
            raise IntrospectionUnavailableError(
                "%s unsupported on platform %r: Linux /proc introspection required"
                % (operation, self._platform_system)
            )
        path = self._proc_self_path(leaf)
        try:
            return open(path, encoding="utf-8", errors="replace")
        except OSError as exc:
            raise IntrospectionUnavailableError(
                "%s unavailable: cannot read %s: %s" % (operation, path, exc)
            ) from exc

    def _check_ptrace_available(self) -> bool:
        """Report whether the ptrace entry point exists, without calling it.

        This used to probe with ptrace(PTRACE_TRACEME).  TRACEME names the
        CALLING process as the tracee: on success the caller stops at its
        next exec or signal, and with no tracer waiting to resume it the
        process hangs.  In a test run that froze the interpreter mid-suite
        (CI reported it as exit 145) -- the same footgun already removed
        from obfuscator/core/sources.py.  A symbol check answers the
        question with no side effect.
        """
        return _libc is not None and hasattr(_libc, "ptrace")

    def trace_syscalls(self) -> bool:
        """Report that in-process syscall tracing is unavailable.

        ptrace cannot trace the process that calls it.  PTRACE_TRACEME
        makes the CALLER the tracee and leaves it to stop on its next
        exec or signal; whatever process runs this -- pytest included --
        then hangs at an arbitrary point instead of being traced.  CI
        spent weeks red on exactly that (128 + the stop signal, exit
        145).  Tracing a child needs fork(), TRACEME in the child, then
        exec, which this in-process monitor does not model, so callers
        get the documented graceful no-op.

        Returns:
            Always False: no tracing is activated and no process state
            changes.
        """
        log.info(
            "TraceMonitor: in-process syscall tracing unavailable; "
            "PTRACE_TRACEME would stop the caller, not trace it"
        )
        return False

    def stop_tracing(self) -> bool:
        """Stop ptrace tracing.

        Returns:
            True if stopped or not tracing, False on error.
        """
        if not self._tracing:
            return True
        self._tracing = False
        return True

    def detect_debugger(self) -> bool:
        """Detect debugger attachment through Linux ``/proc/self/status``.

        Returns True only for a nonzero numeric TracerPid and False only for a
        numeric zero.  Unsupported platforms, unreadable procfs, malformed
        TracerPid data, and a missing TracerPid field all raise
        :class:`IntrospectionUnavailableError` because none of them is evidence
        that no debugger exists.
        """
        with self._open_proc_self("status", "debugger detection") as f:
            for line in f:
                if line.startswith("TracerPid:"):
                    pid_str = line.split(":", 1)[1].strip()
                    try:
                        pid = int(pid_str, 10)
                    except ValueError as exc:
                        raise IntrospectionUnavailableError(
                            "debugger detection unavailable: malformed TracerPid %r in %s"
                            % (pid_str, self._proc_self_path("status"))
                        ) from exc
                    return pid != 0
        raise IntrospectionUnavailableError(
            "debugger detection unavailable: TracerPid missing from %s"
            % self._proc_self_path("status")
        )

    def read_memory_maps(self) -> list[dict[str, str]]:
        """Read Linux ``/proc/self/maps`` for memory-map introspection.

        Returns parsed mapping rows.  Unsupported/unreadable procfs raises
        :class:`IntrospectionUnavailableError`; it is never reported as an
        empty list, which callers could mistake for a process with no maps.
        """
        maps: list[dict[str, str]] = []
        with self._open_proc_self("maps", "memory-map introspection") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                parts = line.split(None, 5)
                if len(parts) < 5:
                    continue
                addr_range = parts[0]
                perms = parts[1]
                offset = parts[2]
                dev = parts[3]
                inode = parts[4]
                pathname = parts[5] if len(parts) > 5 else ""
                if "-" in addr_range:
                    start, end = addr_range.split("-", 1)
                else:
                    start, end = addr_range, ""
                maps.append({
                    "addr_start": start,
                    "addr_end": end,
                    "perms": perms,
                    "offset": offset,
                    "dev": dev,
                    "inode": inode,
                    "pathname": pathname,
                })
        if not maps:
            raise IntrospectionUnavailableError(
                "memory-map introspection unavailable: no parseable mappings in %s"
                % self._proc_self_path("maps")
            )
        return maps

    def get_process_status(self) -> dict[str, str]:
        """Read Linux ``/proc/self/status`` for process-state monitoring.

        Returns parsed key/value rows.  Unsupported/unreadable or empty procfs
        data raises :class:`IntrospectionUnavailableError` rather than an empty
        dict that callers could mistake for a measured negative/absent field.
        """
        status: dict[str, str] = {}
        with self._open_proc_self("status", "process-status introspection") as f:
            for line in f:
                if ":" in line:
                    key, val = line.split(":", 1)
                    status[key.strip()] = val.strip()
        if not status:
            raise IntrospectionUnavailableError(
                "process-status introspection unavailable: no key/value rows in %s"
                % self._proc_self_path("status")
            )
        return status

    def close(self) -> None:
        """Clean up tracing resources."""
        if self._closed:
            return
        self._closed = True
        self.stop_tracing()

    def __enter__(self) -> TraceMonitor:
        return self

    def __exit__(
        self,
        exc_type: Optional[type[BaseException]],
        exc_val: Optional[BaseException],
        exc_tb: Optional[TracebackType],
    ) -> Optional[bool]:
        self.close()
        return None
