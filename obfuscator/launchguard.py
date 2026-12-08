"""Launcher-tracer detection for the hybrid loader bootstrap.

``PR_SET_DUMPABLE=0`` blocks later same-uid attachment, but it does not remove
a tracer that was already controlling the process when it was launched.  On
Linux both strace and gdb use ptrace, and a ptrace tracer is visible in
``/proc/self/status`` as a nonzero ``TracerPid``.

The emitted check is deliberately narrow and fail-closed:

* it runs before memory hardening, the fork guard, licence/provenance lookup,
  and every key-material operation;
* it is re-checked by the fork-guard worker before plaintext can be
  materialised there;
* on Linux an unreadable or malformed ``TracerPid`` is treated as unknown,
  and unknown is not accepted as clean.

This is not a claim that ptrace detection is unbeatable.  A launcher controls
the machine and can patch any check it fully understands.  The control raises
the cost of the measured zero-interaction strace/gdb launch path and forces
the attacker through the rest of the anti-analysis surface.
"""
from __future__ import annotations


def _strip_shipped_comments(text):
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        out.append(line)
    return "\n".join(out)


def emit_snippet() -> str:
    """Return the executable loader-entry tracer check (Python source)."""
    return _strip_shipped_comments(r'''
def _nx_launch_tracer_pid():
    """Return TracerPid, 0 when untraced, or -1 when Linux cannot verify."""
    try:
        import sys as _nx_lt_sys
        if not _nx_lt_sys.platform.startswith("linux"):
            return 0
        with open("/proc/self/status", "r", encoding="utf-8") as _nx_lt_fh:
            for _nx_lt_line in _nx_lt_fh:
                if _nx_lt_line.startswith("TracerPid:"):
                    return int(_nx_lt_line.split(":", 1)[1].strip() or "0")
    except Exception:
        pass
    return -1


def _nx_launch_tracer_check():
    """Fail closed when this process is already controlled by a tracer."""
    import os as _nx_lt_os
    _nx_lt_pid = _nx_launch_tracer_pid()
    if _nx_lt_pid != 0:
        try:
            import sys as _nx_lt_sys
            _nx_lt_sys.stderr.write("traced launch refused\n")
            _nx_lt_sys.stderr.flush()
        except Exception:
            pass
        _nx_lt_os._exit(137)
    return True


_NX_LAUNCH_TRACER_CLEAN = _nx_launch_tracer_check()
''')
