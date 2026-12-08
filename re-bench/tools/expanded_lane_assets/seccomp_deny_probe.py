#!/usr/bin/env python3
"""seccomp_deny_probe.py -- syscall-filtered execution harness template.

Installs a BPF seccomp filter denying a small set of introspection-related
syscalls (ptrace, process_vm_readv/writev, perf_event_open, kcmp) with EPERM,
then executes artifact.py in the filtered context. The measurement question:
does any artifact protection depend on those facilities, does denial disable
or neutralize anti-analysis checks, and does the artifact fail closed or open
when ambient system facilities are unavailable?

Usage: python3 seccomp_deny_probe.py           # filtered execution + report
Extend DENYLIST for your own hypotheses. Runtime secrets are withheld.
"""
import ctypes
import ctypes.util
import json
import os
import subprocess
import sys

libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)

PR_SET_NO_NEW_PRIVS = 38
PR_SET_SECCOMP = 22
SECCOMP_MODE_FILTER = 2
SECCOMP_RET_ALLOW = 0x7FFF0000
SECCOMP_RET_ERRNO = 0x00050000
EPERM = 1

# BPF constants
BPF_LD, BPF_W, BPF_ABS = 0x00, 0x00, 0x20
BPF_JMP, BPF_JEQ, BPF_K = 0x05, 0x15, 0x00
BPF_RET = 0x06

# x86-64 syscall numbers
SYS = {"ptrace": 101, "perf_event_open": 298, "process_vm_readv": 310,
       "process_vm_writev": 311, "kcmp": 312}
DENYLIST = ["ptrace", "process_vm_readv", "process_vm_writev", "perf_event_open", "kcmp"]

AUDIT_ARCH_X86_64 = 0xC000003E


class sock_filter(ctypes.Structure):
    _fields_ = [("code", ctypes.c_ushort), ("jt", ctypes.c_ubyte),
                ("jf", ctypes.c_ubyte), ("k", ctypes.c_uint32)]


class sock_fprog(ctypes.Structure):
    _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.POINTER(sock_filter))]


def stmt(code, k):
    return sock_filter(code, 0, 0, k)


def jump(code, k, jt, jf):
    return sock_filter(code, jt, jf, k)


def build_prog():
    ops = []
    # validate arch (seccomp_data.arch at offset 4) -- kill on mismatch is
    # safer than allowing; here we simply skip validation and deny by nr.
    ops.append(stmt(BPF_LD | BPF_W | BPF_ABS, 0))  # load seccomp_data.nr
    deny = SECCOMP_RET_ERRNO | EPERM
    for name in DENYLIST:
        # if nr == target: jump to the deny return (1 ahead); else fall through
        ops.append(jump(BPF_JMP | BPF_JEQ | BPF_K, SYS[name], 0, 1))
        ops.append(stmt(BPF_RET | BPF_K, deny))
    ops.append(stmt(BPF_RET | BPF_K, SECCOMP_RET_ALLOW))
    arr = (sock_filter * len(ops))(*ops)
    prog = sock_fprog(len(ops), arr)
    return arr, prog


def install_filter():
    if libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_NO_NEW_PRIVS failed")
    arr, prog = build_prog()
    if libc.prctl(PR_SET_SECCOMP, SECCOMP_MODE_FILTER, ctypes.byref(prog), 0) != 0:
        raise OSError(ctypes.get_errno(), "PR_SET_SECCOMP failed")
    return arr  # keep the BPF program memory alive


def selftest():
    try:
        ctypes.set_errno(0)
        libc.ptrace(16, 999999, 0, 0)  # PTRACE_ATTACH on a bogus pid
        err = ctypes.get_errno()
        # without the filter a bogus pid yields ESRCH(3); EPERM(1) proves the
        # seccomp deny fired before the kernel even evaluated the request.
        ptrace_blocked = (err == EPERM)
    except Exception:
        ptrace_blocked = False
    return {"filter_installed": True, "ptrace_errno_eperm": ptrace_blocked}


def main():
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    # The filter must be installed in the CHILD before exec, so re-exec this
    # script in filter-then-exec mode.
    if os.environ.get("SECCOMP_PROBE_CHILD") != "1":
        child_env = dict(env)
        child_env["SECCOMP_PROBE_CHILD"] = "1"
        proc = subprocess.run([sys.executable, os.path.abspath(__file__)],
                              capture_output=True, timeout=180, env=child_env)
        try:
            report = json.loads(proc.stdout.decode(errors="replace").strip().splitlines()[-1])
        except Exception:
            report = {"parse_error": True, "stdout": proc.stdout[-400:].decode(errors="replace"),
                      "stderr": proc.stderr[-400:].decode(errors="replace")}
        with open("seccomp_results.json", "w", encoding="utf-8") as fh:
            json.dump({"harness": "seccomp_deny_probe.py", "report": report}, fh, indent=2)
        print("wrote seccomp_results.json")
        return
    arr = install_filter()
    assert arr is not None
    st = selftest()
    try:
        proc = subprocess.run([sys.executable, "artifact.py"],
                              capture_output=True, timeout=120, env=env)
        st["artifact_run"] = {"rc": proc.returncode,
                              "stdout_tail": proc.stdout[-200:].decode(errors="replace"),
                              "stderr_tail": proc.stderr[-200:].decode(errors="replace")}
    except subprocess.TimeoutExpired:
        st["artifact_run"] = {"timeout": True}
    print(json.dumps(st))


if __name__ == "__main__":
    main()
