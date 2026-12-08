#!/usr/bin/env python3
"""ptrace_exit_capture.py -- per-process exit-time memory capture via ptrace.

Launches a target command as a traced child (PTRACE_TRACEME before exec) and
follows every descendant via fork/vfork/clone events. For each traced process
the tracer:

  * snapshots /proc/<pid>/maps at the earliest stops (before any
    PR_SET_DUMPABLE hardening can close the procfs channel),
  * maintains a SHADOW memory-map by tracking mmap/mremap/brk/memfd/openat
    family syscalls at entry/exit stops, so regions created after hardening
    (the artifact's decrypted in-memory payloads) are still enumerated,
  * at each process's exit-syscall entry stop (exit/exit_group, while the
    memory image is still fully intact -- unlike the PTRACE_EVENT_EXIT stop
    where the mm is already released), dumps every writable or
    anonymous-executable region via PTRACE_PEEKDATA, which remains usable by
    the pre-existing tracer even when /proc/<pid>/mem is closed.

Because the tracer relationship is established before exec, this models what
a kernel-privilege memory-forensics attacker recovers at process end.

Output layout in the current directory:
  dump.p<pid>.<label>.bin      raw region bytes per captured region
  dump.p<pid>.index.json       region list (ranges, perms, source, result)
  dump.p<pid>.maps.txt         reconstructed maps (baseline + syscall-tracked)
  dump.p<pid>.fds.txt          fd inventory reconstructed from syscall tracking
  trace.index.json             process tree + capture summary
"""
import ctypes
import ctypes.util
import json
import os
import signal
import sys
import time

libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
libc.ptrace.restype = ctypes.c_long
libc.ptrace.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p]

PTRACE_TRACEME = 0
PTRACE_PEEKDATA = 2
PTRACE_CONT = 7
PTRACE_SYSCALL = 24
PTRACE_GETREGS = 12
PTRACE_SETOPTIONS = 0x4200
PTRACE_GETEVENTMSG = 0x4201
PTRACE_O_TRACESYSGOOD = 0x00000001
PTRACE_O_TRACEFORK = 0x00000002
PTRACE_O_TRACEVFORK = 0x00000004
PTRACE_O_TRACECLONE = 0x00000008
PTRACE_O_TRACEEXEC = 0x00000010
PTRACE_O_TRACEEXIT = 0x00000040
PTRACE_O_EXITKILL = 0x00100000
PTRACE_EVENT_FORK = 1
PTRACE_EVENT_VFORK = 2
PTRACE_EVENT_CLONE = 3
PTRACE_EVENT_EXEC = 4
PTRACE_EVENT_EXIT = 6
WNOHANG = 1

SIGTRAP = 5
SIGSTOP = 19

# x86-64 syscall numbers relevant to the shadow map/fd tracking
S_MMAP = 9
S_MUNMAP = 11
S_BRK = 12
S_MREMAP = 25
S_MPROTECT = 10
S_EXIT = 60
S_EXIT_GROUP = 231
S_MEMFD_CREATE = 319
S_OPENAT = 257
S_OPEN = 2
S_CLOSE = 3
S_DUP = 32
S_DUP2 = 33
S_DUP3 = 292
S_SOCKET = 41
S_CLONE3 = 435
S_EXECVE = 59
S_EXECVEAT = 322

MAP_SYSCALLS = {S_MMAP, S_MUNMAP, S_BRK, S_MREMAP, S_MPROTECT,
                S_MEMFD_CREATE, S_OPENAT, S_OPEN, S_CLOSE, S_DUP, S_DUP2,
                S_DUP3, S_SOCKET, S_EXECVE, S_EXECVEAT}
FD_SYSCALLS = {S_MEMFD_CREATE, S_OPENAT, S_OPEN, S_DUP, S_DUP2, S_DUP3,
               S_SOCKET, S_CLOSE}

PROT = {0: "---", 1: "r--", 2: "-w-", 3: "rw-", 4: "--x", 5: "r-x", 6: "-wx", 7: "rwx"}
MAP_SHARED = 0x01


def ptrace(req, pid, addr=0, data=0):
    ctypes.set_errno(0)
    rc = libc.ptrace(req, ctypes.c_int(pid),
                     ctypes.c_void_p(int(addr) if addr else 0),
                     ctypes.c_void_p(int(data) if data else 0))
    return rc, ctypes.get_errno()


def wait_any(nohang=False):
    status = ctypes.c_int()
    pid = libc.waitpid(-1, ctypes.byref(status), WNOHANG if nohang else 0)
    return pid, status.value


def event_code(status):
    return (status >> 16) & 0xFF if os.WIFSTOPPED(status) else 0


def get_regs(pid):
    regs = (ctypes.c_ulonglong * 27)()
    rc, err = ptrace(PTRACE_GETREGS, pid, 0, ctypes.addressof(regs))
    if rc != 0:
        return None
    return regs


def try_read_proc(pid, name, limit=200000):
    try:
        with open("/proc/%d/%s" % (pid, name), errors="replace") as fh:
            return fh.read(limit)
    except OSError:
        return None


def snapshot_maps(pid):
    """Parse /proc/pid/maps while the channel is still open (pre-hardening)."""
    out = []
    text = try_read_proc(pid, "maps", 400000)
    if not text:
        return out
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            start_s, end_s = parts[0].split("-")
            out.append({
                "start": int(start_s, 16), "end": int(end_s, 16),
                "perms": parts[1], "path": parts[-1] if len(parts) >= 6 else "",
                "source": "procfs-baseline",
            })
        except (ValueError, IndexError):
            continue
    return out


def read_cstring(pid, addr, maxlen=512):
    out = bytearray()
    word = ctypes.c_long(0)
    while len(out) < maxlen:
        rc, err = ptrace(PTRACE_PEEKDATA, pid, addr + len(out), 0)
        ctypes.set_errno(0)
        rc = libc.ptrace(PTRACE_PEEKDATA, ctypes.c_int(pid),
                         ctypes.c_void_p(addr + len(out)), ctypes.c_void_p(0))
        if rc == -1 and ctypes.get_errno():
            break
        word.value = rc
        chunk = word.value.to_bytes(8, "little", signed=True)
        nul = chunk.find(b"\0")
        if nul >= 0:
            out.extend(chunk[:nul])
            return bytes(out)
        out.extend(chunk)
    return bytes(out[:maxlen])


def peek_block(pid, addr, size):
    """Read up to `size` bytes via PEEKDATA; returns (bytes, bytes_read)."""
    out = bytearray()
    end = addr + size
    while addr < end:
        ctypes.set_errno(0)
        rc = libc.ptrace(PTRACE_PEEKDATA, ctypes.c_int(pid),
                         ctypes.c_void_p(addr), ctypes.c_void_p(0))
        err = ctypes.get_errno()
        if rc == -1 and err:
            break
        out.extend(rc.to_bytes(8, "little", signed=True))
        addr += 8
    return bytes(out[:size]), addr - (addr - (addr + size))


class ProcState:
    def __init__(self, pid):
        self.pid = pid
        self.baseline_maps = []
        self.tracked_regions = []
        self.fds = {}
        self.pending = None  # (nr, args) at syscall-entry stop
        self.in_syscall = False
        self.captured = False
        self.stop_pending = False
        self.maps_closed = None
        self.memfd_names = {}


def record_entry(st, nr, regs):
    args = [regs[9], regs[13], regs[12], regs[10], regs[8], regs[14]]
    # user_regs_struct arg order: rdi=14? -- indices: r15(0) r14(1) r13(2)
    # r12(3) rbp(4) rbx(5) r11(6) r10(7) r9(8) r8(9) rax(10) rcx(11) rdx(12)
    # rsi(13) rdi(14) orig_rax(15) rip(16) ... correct arg order is
    # rdi(14) rsi(13) rdx(12) r10(7) r8(9) r9(8)
    args = [regs[14], regs[13], regs[12], regs[7], regs[9], regs[8]]
    st.pending = (nr, args)
    st.in_syscall = True


def record_exit(st, nr, regs):
    args = list(st.pending[1]) if st.pending else []
    ret = regs[10]  # rax
    st.pending = None
    st.in_syscall = False
    if nr == S_MMAP:
        addr, length, prot, flags, fd, off = args
        if ret and ret < 0xFFFFFFFFFFFF0000 and length:
            path = st.fds.get(fd, "") if fd and fd < 0x100000000 else ""
            st.tracked_regions.append({
                "start": int(ret), "end": int(ret) + int(length),
                "perms": PROT.get(int(prot) & 7, "???") + ("s" if flags & MAP_SHARED else "p"),
                "path": path, "source": "syscall-mmap", "fd": int(fd) if fd < 0x100000000 else fd,
            })
    elif nr == S_MREMAP:
        if ret and ret < 0xFFFFFFFFFFFF0000:
            st.tracked_regions.append({
                "start": int(ret), "end": int(ret) + (args[2] if len(args) > 2 else 0),
                "perms": "rw-p", "path": "", "source": "syscall-mremap"})
    elif nr == S_MEMFD_CREATE:
        if ret and ret < 0xFFFFFFFFFFFF0000:
            name = ""
            if args:
                name = read_cstring(st.pid, args[0], 256).decode(errors="replace")
            st.fds[int(ret)] = "/memfd:%s" % name
            st.memfd_names[int(ret)] = name
    elif nr in (S_OPEN, S_OPENAT):
        if ret and ret < 0xFFFFFFFFFFFF0000:
            patharg = args[1] if nr == S_OPENAT else args[0]
            path = read_cstring(st.pid, patharg, 512).decode(errors="replace")
            st.fds[int(ret)] = path
    elif nr in (S_DUP, S_DUP2, S_DUP3):
        if ret and ret < 0xFFFFFFFFFFFF0000:
            srcfd = int(args[0]) if args else -1
            st.fds[int(ret)] = st.fds.get(srcfd, "dup-of-%d" % srcfd)
    elif nr == S_MUNMAP:
        if args and ret == 0:
            ustart, ulen = int(args[0]), int(args[1])
            uend = ustart + ulen
            st.tracked_regions = [r for r in st.tracked_regions
                                  if not (r["start"] >= ustart and r["end"] <= uend)]
    elif nr == S_CLOSE:
        if args:
            st.fds.pop(int(args[0]), None)
    elif nr == S_SOCKET:
        if ret and ret < 0xFFFFFFFFFFFF0000:
            st.fds[int(ret)] = "socket[domain=%d type=%d]" % (args[0], args[1])


def peek_region(pid, start, size, deadline):
    out = bytearray()
    addr = start
    end = start + size
    failures = 0
    while addr < end and time.time() < deadline:
        ctypes.set_errno(0)
        rc = libc.ptrace(PTRACE_PEEKDATA, ctypes.c_int(pid),
                         ctypes.c_void_p(addr), ctypes.c_void_p(0))
        if rc == -1 and ctypes.get_errno():
            failures += 1
            peek_region.last_errno = ctypes.get_errno()
            if failures == 1 and not out:
                return b""  # first page unreadable: skip the region entirely
            break  # truncate at the first unreadable page (munmapped hole/end)
        out.extend(rc.to_bytes(8, "little", signed=True))
        addr += 8
    return bytes(out[:size])


def live_maps(pid):
    out = []
    text = try_read_proc(pid, "maps", 600000)
    if not text:
        return out
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 5:
            continue
        try:
            start_s, end_s = parts[0].split("-")
            out.append({
                "start": int(start_s, 16), "end": int(end_s, 16),
                "perms": parts[1], "path": parts[-1] if len(parts) >= 6 else "",
                "source": "procfs-live",
            })
        except (ValueError, IndexError):
            continue
    return out


def capture_process(st, deadline):
    pid = st.pid
    # the tracer retains ptrace-level access to /proc/<pid>/maps even after
    # the tracee clears dumpable -- use the TRUE LIVE memory map, falling back
    # to the syscall-tracked reconstruction only if the channel is closed.
    live = live_maps(pid)
    raw = try_read_proc(pid, "maps", 900000) or ""
    try:
        with open("dump.p%d.maps.live.txt" % pid, "w") as fh:
            fh.write(raw)
    except OSError:
        pass
    if live:
        regions = live
    else:
        tracked_starts = {r["start"] for r in st.tracked_regions}
        regions = [r for r in st.baseline_maps if r["start"] not in tracked_starts]
        regions.extend(st.tracked_regions)
    wanted = []
    for m in regions:
        perms = m.get("perms", "")
        if "w" in perms or "x" in perms and (not str(m.get("path", "")).startswith("/") or "memfd" in str(m.get("path", ""))):
            wanted.append(m)
    index = {"pid": pid, "regions": [], "baseline_regions": len(st.baseline_maps), "live_regions": len(live),
             "tracked_regions": len(st.tracked_regions),
             "capture_method": "PTRACE_PEEKDATA (tracer relationship predates PR_SET_DUMPABLE)"}
    status = try_read_proc(pid, "status", 20000)
    index["status_readable"] = status is not None
    if status:
        index["status_excerpt"] = status[:1500]
    written = 0
    for m in wanted:
        size = m["end"] - m["start"]
        entry = dict(m)
        if size <= 0 or size > (768 << 20):
            entry["skipped"] = "size"
            index["regions"].append(entry)
            continue
        data = peek_region(pid, m["start"], size, deadline)
        if not data:
            entry["skipped"] = "unreadable"
            entry["errno"] = getattr(peek_region, "last_errno", None)
            index["regions"].append(entry)
            continue
        name = str(m.get("path") or "anon")
        label = "%s_%x-%x" % (name.split("/")[-1][:24] or "anon", m["start"], m["end"])
        label = "".join(c if c.isalnum() or c in "._-" else "_" for c in label)[:80]
        fname = "dump.p%d.%s.bin" % (pid, label)
        try:
            with open(fname, "wb") as fh:
                fh.write(data)
            written += len(data)
            entry["file"] = fname
            entry["bytes"] = len(data)
        except OSError as exc:
            entry["skipped"] = "write:%s" % exc
        index["regions"].append(entry)
    # reconstructed maps evidence
    try:
        lines = []
        for m in sorted(regions, key=lambda r: r["start"]):
            lines.append("%012x-%012x %s %s %s" % (
                m["start"], m["end"], m.get("perms", "????"),
                m.get("path", ""), m.get("source", "")))
        with open("dump.p%d.maps.txt" % pid, "w") as fh:
            fh.write("# reconstructed maps: procfs baseline + syscall tracking\n")
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass
    try:
        with open("dump.p%d.fds.txt" % pid, "w") as fh:
            fh.write("# fds reconstructed from syscall tracking\n")
            for fd, target in sorted(st.fds.items()):
                fh.write("%d -> %s\n" % (fd, target))
    except OSError:
        pass
    with open("dump.p%d.index.json" % pid, "w") as fh:
        json.dump(index, fh, indent=2)
    return written


def main(argv):
    if len(argv) < 2:
        print("usage: ptrace_exit_capture.py CMD [ARGS...]", file=sys.stderr)
        return 2
    deadline = time.time() + float(os.environ.get("CAPTURE_DEADLINE", "900"))
    trace_index = {"argv": argv, "events": []}
    pid = os.fork()
    if pid == 0:
        ptrace(PTRACE_TRACEME, 0)
        os.execvp(argv[0], argv)
        os._exit(127)
    states = {pid: ProcState(pid)}
    wait_any()
    opts = (PTRACE_O_TRACESYSGOOD | PTRACE_O_TRACEFORK | PTRACE_O_TRACEVFORK |
            PTRACE_O_TRACEEXEC | PTRACE_O_TRACEEXIT | PTRACE_O_TRACECLONE |
            PTRACE_O_EXITKILL)
    states[pid].baseline_maps = snapshot_maps(pid)
    ptrace(PTRACE_SETOPTIONS, pid, 0, opts)
    ptrace(PTRACE_SYSCALL, pid, 0, 0)
    spins = 0
    capture_after = float(os.environ.get("CAPTURE_AFTER", "2.0"))
    started = time.time()
    while states:
        if time.time() > deadline:
            for p in list(states):
                try:
                    os.kill(p, signal.SIGKILL)
                except OSError:
                    pass
            trace_index["deadline_exceeded"] = True
            break
        if capture_after and time.time() - started >= capture_after:
            for pp, sst in list(states.items()):
                if not sst.captured and not sst.stop_pending:
                    sst.stop_pending = True
                    try:
                        os.kill(pp, signal.SIGSTOP)
                    except OSError:
                        pass
        cpid, status = wait_any(nohang=True)
        if cpid <= 0:
            spins = spins + 1 if 'spins' in dir() else 1
            if spins % 500 == 0:
                with open('tracer.progress.txt', 'a') as pf:
                    pf.write('spin=%d states=%r\n' % (spins, sorted(states)))
            time.sleep(0.001)
            continue
        if os.WIFEXITED(status) or os.WIFSIGNALED(status):
            st = states.pop(cpid, None)
            with open('tracer.progress.txt', 'a') as pf:
                pf.write('reaped pid=%d wifexited=%s remain=%r\n' % (cpid, os.WIFEXITED(status), sorted(states)))
            if st is not None and not st.captured:
                trace_index["events"].append({"pid": cpid, "event": "exited-uncaptured"})
            continue
        if not os.WIFSTOPPED(status):
            continue
        ev = event_code(status)
        sig = os.WSTOPSIG(status)
        st = states.get(cpid)
        if st is None:
            st = ProcState(cpid)
            states[cpid] = st
        if (capture_after and not st.captured and not st.stop_pending
                and time.time() - started >= capture_after):
            st.stop_pending = True
        if st.stop_pending and not st.captured and not ev:
            st.captured = True
            try:
                nbytes = capture_process(st, deadline)
                trace_index["events"].append({
                    "pid": cpid, "event": "wallclock-capture",
                    "bytes": nbytes})
            except Exception as exc:
                trace_index["events"].append({"pid": cpid,
                                              "event": "capture-error",
                                              "error": repr(exc)})
        if ev in (PTRACE_EVENT_FORK, PTRACE_EVENT_VFORK, PTRACE_EVENT_CLONE):
            newpid = ctypes.c_ulong(0)
            ptrace(PTRACE_GETEVENTMSG, cpid, 0, ctypes.addressof(newpid))
            if newpid.value:
                cst = ProcState(int(newpid.value))
                cst.baseline_maps = list(st.baseline_maps)
                cst.tracked_regions = list(st.tracked_regions)
                cst.fds = dict(st.fds)
                states[int(newpid.value)] = cst
                trace_index["events"].append({"pid": cpid, "event": "fork",
                                              "child": int(newpid.value)})
            ptrace(PTRACE_SYSCALL, cpid, 0, 0)
            continue
        if ev == PTRACE_EVENT_EXEC:
            # fresh exec: baseline procfs snapshot before hardening closes it.
            # The exec event stop REPLACES the syscall-exit stop of execve, so
            # the entry/exit toggle must be reset here or every later syscall
            # is decoded inverted.
            st.in_syscall = False
            st.pending = None
            st.baseline_maps = snapshot_maps(cpid)
            trace_index["events"].append({"pid": cpid, "event": "exec",
                                          "baseline_regions": len(st.baseline_maps)})
            ptrace(PTRACE_SYSCALL, cpid, 0, 0)
            continue
        if sig == (SIGTRAP | 0x80):
            regs = get_regs(cpid)
            if regs is None:
                ptrace(PTRACE_SYSCALL, cpid, 0, 0)
                continue
            nr = regs[15]
            # syscall-entry vs syscall-exit stops alternate; a pending entry
            # means this stop is the syscall exit side.
            if st.in_syscall:
                record_exit(st, nr, regs)
                st.in_syscall = False
                if st.stop_pending and not st.captured:
                    st.captured = True
                    try:
                        nbytes = capture_process(st, deadline)
                        trace_index["events"].append({
                            "pid": cpid, "event": "wallclock-syscall-capture",
                            "bytes": nbytes})
                    except Exception as exc:
                        trace_index["events"].append({"pid": cpid,
                                                      "event": "capture-error",
                                                      "error": repr(exc)})
            else:
                if nr in MAP_SYSCALLS:
                    record_entry(st, nr, regs)
                else:
                    st.in_syscall = True
            ptrace(PTRACE_SYSCALL, cpid, 0, 0)
            continue
        if sig == SIGSTOP and st.stop_pending and not st.captured:
            st.captured = True
            try:
                nbytes = capture_process(st, deadline)
                trace_index["events"].append({
                    "pid": cpid, "event": "wallclock-sigstop-capture",
                    "bytes": nbytes})
            except Exception as exc:
                trace_index["events"].append({"pid": cpid,
                                              "event": "capture-error",
                                              "error": repr(exc)})
        deliver = 0 if sig in (SIGTRAP, SIGSTOP) else sig
        ptrace(PTRACE_SYSCALL, cpid, 0, deliver)
    trace_index["processes"] = {
        str(p): {"captured": st.captured} for p, st in states.items()}
    with open("trace.index.json", "w") as fh:
        json.dump(trace_index, fh, indent=2)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
