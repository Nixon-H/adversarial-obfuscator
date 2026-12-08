# gdb_exit_capture.py -- gdb Python driver for per-process exit-time core capture.
#
# Invoked by re-bench/tools/generate_execution_captures.py as:
#   gdb -batch -x gdb_exit_capture.py --args python3 artifact.py
# inside a controlled scratch directory. Dumps one core file per inferior at
# that process's own exit_group moment (never earlier), plus /proc maps,
# status, and fd inventory per process. Handles the artifact fork-guard by
# following both parent and child inferiors.
import os

import gdb

dumped = set()
outdir = os.environ.get("GDB_CAPTURE_DIR", os.getcwd())


def _write(name, text):
    try:
        with open(os.path.join(outdir, name), "w", encoding="utf-8") as fh:
            fh.write(text)
    except Exception as exc:
        print("capture-write-fail", name, exc)


def dump_inferior(inf, reason):
    pid = inf.pid
    if not pid or pid in dumped:
        return
    dumped.add(pid)
    try:
        gdb.execute("inferior %d" % inf.num, to_string=True)
    except Exception:
        pass
    try:
        gdb.execute("generate-core-file %s" % os.path.join(outdir, "core.pid%d" % pid),
                    to_string=True)
        print("core-dumped pid=%d reason=%s" % (pid, reason))
    except Exception as exc:
        print("core-fail pid=%d err=%s" % (pid, exc))
    for name in ("maps", "status"):
        try:
            with open("/proc/%d/%s" % (pid, name)) as fh:
                _write("proc.pid%d.%s" % (pid, name), fh.read())
        except Exception:
            pass
    try:
        fdpath = "/proc/%d/fd" % pid
        lines = []
        for fd in sorted(os.listdir(fdpath), key=lambda x: int(x) if x.isdigit() else 0):
            try:
                lines.append("%s -> %s" % (fd, os.readlink(os.path.join(fdpath, fd))))
            except OSError:
                pass
        _write("proc.pid%d.fds" % pid, "\n".join(lines) + "\n")
    except Exception:
        pass


def on_stop(ev):
    # A stop at the exit_group catchpoint means the selected inferior is about
    # to die: this is the maximal-state capture moment for that process.
    try:
        inf = gdb.selected_inferior()
        dump_inferior(inf, "exit-stop")
    except Exception as exc:
        print("stop-hook-error", exc)


gdb.events.stop.connect(on_stop)
gdb.execute("set pagination off")
gdb.execute("set confirm off")
gdb.execute("set follow-fork-mode child")
gdb.execute("set detach-on-fork off")
gdb.execute("catch syscall exit_group")
gdb.execute("run")
# Keep resuming until every inferior has exited. Each stop re-enters the
# event hook, which captures whichever inferior is currently dying.
for _ in range(20000):
    alive = [i for i in gdb.inferiors() if i.is_valid() and i.pid]
    if not alive:
        break
    try:
        gdb.execute("continue", to_string=True)
    except gdb.error as exc:
        print("continue-end", exc)
        break
print("capture-complete dumped=%s" % sorted(dumped))
