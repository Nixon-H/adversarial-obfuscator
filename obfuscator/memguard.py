"""Runtime memory hardening (§4): anti-dump policy for the protected process.

The measured problem (PyDeObsBench memory probe, 2026-11-18): a running
protected artefact leaves its payload secrets readable in `rw-p [anon]` pages
for 91% of its lifetime. 4/4 secrets were recovered from the `inventory`
target, including a production database password. Section sealing and moving
decryption do not help, because the payload must eventually hold its own
constants as ordinary Python objects to run.

This module cannot fix that -- CPython gives no guaranteed erasure, and the
review says so explicitly. What it CAN do is remove the cheap channels an
attacker uses to reach those objects, and each control below is verified
rather than assumed:

  * ``PR_SET_DUMPABLE=0`` -- measured: it makes ``os.open("/proc/<pid>/mem")``
    fail with EACCES even for the parent process (scripts/verify_dumpable.py).
    This is the channel the memory probe itself uses, so it is the one that
    matters most.
  * core dumps disabled (``RLIMIT_CORE=0``) -- a crash cannot leave a full
    heap image on disk. Verified by reading the limit back.
  * ``MADV_DONTDUMP`` on the interpreter heap is NOT attempted: Python does
    not expose the heap range portably, and a guess would be a false claim.
  * swap: not addressable from userspace without mlock of every object, which
    would also have to be applied by the payload. Documented as a limit, not
    silently skipped.

The snippet is deliberately defensive: every step is wrapped, and a kernel
that refuses a control leaves the process running rather than crashing it.
It also self-reports what actually took effect under
``NIXON_MEM_REPORT=<path>``, so a benchmark can check the control instead of
trusting the build log.
"""
from __future__ import annotations



def _strip_shipped_comments(text):
    """Drop full-line comments from emitted artefact code.

    The emitted enforcement is intentionally readable (operator decision
    2026-11-30), but the artefact does not need to ship a tutorial on its own
    mechanism: full-line comments exist for the repository reader, not for
    whoever is analysing the artefact. Code tokens are untouched -- lines are
    dropped only when the first non-space character is '#', so behaviour is
    identical by construction. Measured exposure reduction, 2026-12-01: the
    artefact head carried 8 mechanism-explaining comments, including the
    exact syscall semantics and the /proc/<pid>/mem channel description.
    """
    out = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        out.append(line)
    return "\n".join(out)

def emit_snippet(native_enforced: bool = False) -> str:
    """Return the runtime anti-dump snippet (Python source, no placeholders).

    ``native_enforced=True`` (2026-11-19) is for native-only builds, where the
    anti-dump syscalls themselves live in the stripped blob
    (native/enforcement.c, called fail-closed by the loader BEFORE any payload
    code runs). DS 4.1 Flash reconstructed the Python form verbatim from
    artefact text (§5l), so for those builds the snippet keeps only the
    NIXON_MEM_REPORT diagnostic and reads the enforcement bitmask
    (``_NX_NATIVE_ENF``, set by the loader from the native entry's return:
    1 = dumpable off, 2 = core limit zero, 4 = deny-attach) instead of naming
    or calling any syscall. Default False keeps the historical Python form for
    every build that can still reach payload plaintext through Python.
    """
    if not native_enforced:
        return _strip_shipped_comments(r'''
def _nx_mem_harden():
    """Harden this process against the cheap memory-recovery channels.

    Each control is verified after it is applied and the outcome is recorded,
    because a hardening call that silently no-ops is indistinguishable from
    one that works unless you look.
    """
    _nx_result = {}
    try:
        import ctypes as _nx_ct
        import ctypes.util as _nx_ctu
        # PR_SET_DUMPABLE = 4: clears the suid_dumpable flag, which makes
        # /proc/<pid>/mem unreadable to OTHER processes (including the parent)
        # and disables core dumps for this process. Measured 2026-11-18:
        # os.open("/proc/<pid>/mem") fails EACCES after this call.
        _nx_libc = _nx_ct.CDLL(_nx_ctu.find_library("c") or "libc.so.6",
                              use_errno=True)
        _nx_rc = _nx_libc.prctl(4, 0, 0, 0, 0)
        _nx_result["dumpable"] = ("ok" if _nx_rc == 0
                                  else "failed(errno=%d)" % _nx_ct.get_errno())
    except Exception as _nx_e:
        _nx_result["dumpable"] = "unavailable(%s)" % (type(_nx_e).__name__,)
    try:
        import resource as _nx_res
        _nx_soft, _nx_hard = _nx_res.getrlimit(_nx_res.RLIMIT_CORE)
        _nx_res.setrlimit(_nx_res.RLIMIT_CORE, (0, _nx_hard))
        _nx_now, _ = _nx_res.getrlimit(_nx_res.RLIMIT_CORE)
        _nx_result["core_limit"] = ("0" if _nx_now == 0
                                    else "still %d" % (_nx_now,))
    except Exception as _nx_e:
        _nx_result["core_limit"] = "unavailable(%s)" % (type(_nx_e).__name__,)
    try:
        # A crash dump can also be produced by an explicit SIGQUIT handler;
        # Python's default already kills, so nothing to do beyond the limit.
        _nx_result["core_policy"] = "rlimit_only"
    except Exception:
        pass
    try:
        import os as _nx_os
        _nx_report = _nx_os.environ.get("NIXON_MEM_REPORT")
        if _nx_report:
            with open(_nx_report, "a", encoding="utf-8") as _nx_fh:
                _nx_fh.write("mem_harden " + " ".join(
                    "%s=%s" % (k, v) for k, v in sorted(_nx_result.items())
                ) + "\n")
    except Exception:
        pass
    return _nx_result


try:
    _NX_MEM_HARDENING = _nx_mem_harden()
except Exception:
    _NX_MEM_HARDENING = {}
''')
    return _strip_shipped_comments(r'''
def _nx_mem_harden():
    """Record what the NATIVE enforcement applied at load time.

    The syscalls live in the stripped blob (native/enforcement.c); the loader
    captured the entry's return bitmask in _NX_NATIVE_ENF. This reports it so
    the NIXON_MEM_REPORT diagnostic stays meaningful without re-deriving any
    syscall constant in artefact text.
    """
    _nx_result = {}
    _nx_mask = globals().get("_NX_NATIVE_ENF", 0)
    _nx_result["dumpable"] = "native(mask=%d)" % (_nx_mask,)
    _nx_result["core_limit"] = "native(mask=%d)" % (_nx_mask,)
    _nx_result["core_policy"] = "native_enforcement"
    try:
        import os as _nx_os
        _nx_report = _nx_os.environ.get("NIXON_MEM_REPORT")
        if _nx_report:
            with open(_nx_report, "a", encoding="utf-8") as _nx_fh:
                _nx_fh.write("mem_harden " + " ".join(
                    "%s=%s" % (k, v) for k, v in sorted(_nx_result.items())
                ) + "\n")
    except Exception:
        pass
    return _nx_result


try:
    _NX_MEM_HARDENING = _nx_mem_harden()
except Exception:
    _NX_MEM_HARDENING = {}
''')


def emit_fork_guard() -> str:
    """Return the fork-guard snippet: plaintext is only ever materialised in a
    process that is non-dumpable from birth.

    Measured 2026-12-01 on this project's own probe mechanics:

      * a ``/proc/<pid>/mem`` fd opened BEFORE ``PR_SET_DUMPABLE=0`` lands
        keeps reading memory AFTER it lands -- the kernel checks ptrace
        access at open() only (4/4 preads succeeded post-hardening, canary
        recovered);
      * self-enforcement therefore leaves a structural race: the interpreter
        must boot before any Python (or even any native constructor) can run,
        and a parent-process attacker opens the fd during that boot -- in
        practice the open wins at ~0 ms, every time;
      * ``execve`` RESETS dumpability (measured: PR_GET_DUMPABLE == 1 after a
        hardened process re-execs), so re-exec cannot carry the protection;
      * ``fork()`` is the one mechanism that inherits it (measured:
        PR_GET_DUMPABLE == 0 in the child's first instructions, and opening
        its mem fd fails EACCES immediately -- the child is born protected,
        with no window at any point in its existence).

    The stage-0 process the user launched only ever holds ciphertext -- the
    same ciphertext the artefact file itself contains -- so the fd an
    attacker opened on it yields nothing a static analyst does not already
    have.  The fork child, which is never memory-readable at any moment of
    its life, is the only place plaintext ever exists.

    Cost: one fork per artefact run.  Exit semantics are preserved exactly:
    the parent propagates the child's exit code, or re-kills itself with the
    same signal so kill-ladder deaths (137/SIGKILL) present identically.

    Fail-closed: if the platform has fork but the call itself fails, the
    protection cannot be established, so the artefact dies rather than run
    the payload in a dumpable-window process.  Platforms without fork
    (Windows) keep the in-process enforcement only -- the same guarantee they
    always had; the /proc channel does not exist there in this form.
    """
    return _strip_shipped_comments(r'''
def _nx_fork_guard():
    """Re-exec the payload-bearing half of this process inside a fork child
    that inherited non-dumpability, so no /proc/<pid>/mem fd can ever be
    opened on the process that holds plaintext. See obfuscator/memguard.py
    for the kernel measurements behind this design."""
    import os as _nx_fg_os
    if not hasattr(_nx_fg_os, "fork"):
        return None  # non-POSIX: in-process enforcement only
    try:
        _nx_fg_pid = _nx_fg_os.fork()
    except Exception:
        # fork failed on a platform that has it: the protection cannot be
        # established, so this artefact must not materialise the payload.
        _nx_fg_os._exit(137)
    if _nx_fg_pid and _nx_fg_pid > 0:
        # Parent (stage 0): only ciphertext ever exists here. Wait for the
        # child and mirror its exit exactly.
        while True:
            try:
                _, _nx_fg_status = _nx_fg_os.waitpid(_nx_fg_pid, 0)
                break
            except InterruptedError:
                continue
            except Exception:
                _nx_fg_os._exit(1)
        if _nx_fg_os.WIFEXITED(_nx_fg_status):
            _nx_fg_os._exit(_nx_fg_os.WEXITSTATUS(_nx_fg_status))
        if _nx_fg_os.WIFSIGNALED(_nx_fg_status):
            _nx_fg_sig = _nx_fg_os.WTERMSIG(_nx_fg_status)
            try:
                _nx_fg_os.kill(_nx_fg_os.getpid(), _nx_fg_sig)
            except Exception:
                pass
            _nx_fg_os._exit(128 + _nx_fg_sig)
        _nx_fg_os._exit(1)
    # Child first: dying with the stage-0 parent keeps the artefact a single
    # kill unit. Before this, proc.kill() on the artefact pid orphaned the
    # payload-bearing child -- tests and operators reasonably expect that
    # killing the process they launched kills the artefact. PR_SET_PDEATHSIG
    # delivers SIGKILL when the parent dies; the getppid re-check closes the
    # race where the parent died between fork and prctl. Linux-only prctl:
    # absent elsewhere, the fork-guard itself still stands.
    try:
        import ctypes as _nx_fg_pd
        import ctypes.util as _nx_fg_pdu
        import signal as _nx_fg_sigmod
        _nx_fg_libc_pd = _nx_fg_pd.CDLL(
            _nx_fg_pdu.find_library("c") or "libc.so.6", use_errno=True)
        _nx_fg_libc_pd.prctl(1, _nx_fg_sigmod.SIGKILL, 0, 0, 0)
        if _nx_fg_os.getppid() in (0, 1):
            _nx_fg_os._exit(137)
    except Exception:
        pass
    # Child: verify the birth-protection and record it for the diagnostic.
    try:
        import ctypes as _nx_fg_ct
        import ctypes.util as _nx_fg_ctu
        _nx_fg_libc = _nx_fg_ct.CDLL(_nx_fg_ctu.find_library("c") or "libc.so.6",
                                    use_errno=True)
        _nx_fg_d = _nx_fg_libc.prctl(3, 0, 0, 0, 0)  # PR_GET_DUMPABLE
        import os as _nx_fg_os2
        _nx_fg_rep = _nx_fg_os2.environ.get("NIXON_MEM_REPORT")
        if _nx_fg_rep:
            with open(_nx_fg_rep, "a", encoding="utf-8") as _nx_fg_fh:
                _nx_fg_fh.write("fork_guard child_dumpable=%s\n" % (_nx_fg_d,))
    except Exception:
        pass
    return True


_NX_FORK_GUARD = _nx_fork_guard()
''')
