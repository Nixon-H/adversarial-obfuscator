"""Verify PR_SET_DUMPABLE=0 actually blocks a parent reading /proc/<pid>/mem.

This is the empirical question behind the "process inspection" row of the
runtime-memory work: if the prctl does not stop the read, adding it to the
loader would be decoration and must not be claimed as a control.

Run as: python3 -I verify_dumpable.py
"""
import os
import subprocess
import sys
import tempfile

PR_SET_DUMPABLE = 4


def _child_source():
    """Child program text. Built here so no path is interpolated into code."""
    lines = [
        "import ctypes, time",
        "libc = ctypes.CDLL('libc.so.6', use_errno=True)",
        # argv[1] is the interval to stay alive, passed as a plain integer
        "stay = int(__import__('sys').argv[1])",
        # LA-1030: the secret must actually be resident and referenced so
        # the parent probe can test whether it is readable.
        "SECRET = b'DUMPABLE_TEST_SECRET_9f3a2b'",
        "_keepalive = [SECRET]",
        "rc = libc.prctl(%d, 0, 0, 0, 0)" % PR_SET_DUMPABLE,
        "__import__('sys').stdout.write(str(rc) + '\\n')",
        "__import__('sys').stdout.flush()",
        "time.sleep(stay)",
    ]
    return "\n".join(lines) + "\n"


def _write_child(directory):
    """Create the child script inside ``directory`` and return its path."""
    name = "child.py"
    if os.path.basename(name) != name:
        raise ValueError("bare filename required")
    target = os.path.join(directory, name)
    if os.path.dirname(os.path.realpath(target)) != os.path.realpath(directory):
        raise ValueError("path escaped its directory")
    with open(target, "w", encoding="utf-8") as fh:
        fh.write(_child_source())
    return target


def main():
    # LA-1030 root fix: (1) guaranteed tempdir cleanup via context manager;
    # (2) child kill in a finally block so an exception mid-probe cannot
    # leave the child running; (3) readiness comes from the child's own
    # handshake line rather than a fixed sleep race; (4) the decisive test
    # is whether the embedded SECRET BYTES can actually be read out of
    # /proc/<pid>/mem -- merely opening the fd proves nothing about the
    # protection, since open can succeed while reads are blocked.
    secret = b"DUMPABLE_TEST_SECRET_9f3a2b"
    with tempfile.TemporaryDirectory(prefix="dumpable-") as workdir:
        script = _write_child(workdir)
        # List argv, no shell: a path with spaces or metacharacters stays a path.
        proc = subprocess.Popen([sys.executable, script, "5"],
                                stdout=subprocess.PIPE, text=True)
        try:
            # readiness handshake: the child prints its prctl rc when the
            # secret is in memory -- no fixed sleep race.
            prctl_rc = proc.stdout.readline().strip() if proc.stdout else "?"
            if not prctl_rc:
                print("RESULT: error (child produced no handshake)")
                return
            print("child prctl() returned: %s (0 = success)" % prctl_rc)
            try:
                fd = os.open("/proc/%d/mem" % proc.pid, os.O_RDONLY)
            except PermissionError as exc:
                print("RESULT: BLOCKED (%s)" % (exc,))
                return
            except OSError as exc:
                print("RESULT: error %s" % (exc,))
                return
            with os.fdopen(fd, "rb") as mem:
                # scan readable memory regions for the secret bytes --
                # the real question the probe exists to answer.
                found = False
                read_any = False
                try:
                    with open("/proc/%d/maps" % proc.pid, "r") as maps:
                        regions = []
                        for line in maps:
                            parts = line.split()
                            if len(parts) >= 2 and "r" in parts[1]:
                                lo, hi = (int(x, 16) for x in parts[0].split("-"))
                                regions.append((lo, hi))
                    for lo, hi in regions:
                        if hi - lo > 64 * 1024 * 1024:
                            continue
                        try:
                            mem.seek(lo)
                            chunk = mem.read(hi - lo)
                            read_any = True
                            if secret in chunk:
                                found = True
                                break
                        except OSError:
                            continue
                except OSError as exc:
                    print("RESULT: BLOCKED at read stage (%s)" % (exc,))
                    return
                if found:
                    print("RESULT: NOT BLOCKED - secret bytes readable from /proc/pid/mem")
                elif not read_any:
                    print("RESULT: BLOCKED (no memory region readable)")
                else:
                    # regions readable but the secret not found in scanned
                    # space -- an honest indeterminate, not a pass.
                    print("RESULT: INDETERMINATE - memory readable but secret not located in scanned regions")
        finally:
            proc.kill()
            proc.wait()


if __name__ == "__main__":
    main()
