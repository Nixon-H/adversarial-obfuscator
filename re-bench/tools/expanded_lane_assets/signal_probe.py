#!/usr/bin/env python3
"""signal_probe.py -- asynchronous signal perturbation harness template.

Launches artifact.py and injects timed signal sequences, recording behavior
into signal_results.json. Measurement questions: can execution be frozen at
attacker-chosen phases (pre-exit inspection), does the loader watchdog respond
to SIGSTOP/SIGCONT manipulation, and how do unexpected signals alter the
failure boundary? Runtime secrets are withheld.
"""
import json
import os
import signal
import subprocess
import sys
import time

TIMEOUT = 60


def launch():
    env = dict(os.environ)
    for var in ("NX_SEAL_SHARD", "NIXON_PROVENANCE_PUBKEY", "NIXON_LICENCE"):
        env.pop(var, None)
    return subprocess.Popen([sys.executable, "artifact.py"],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)


def wait_proc(proc, timeout=TIMEOUT):
    try:
        out, err = proc.communicate(timeout=timeout)
        return {"rc": proc.returncode,
                "stdout_tail": out[-200:].decode(errors="replace"),
                "stderr_tail": err[-200:].decode(errors="replace")}
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        return {"timeout": True}


def case_freeze_at(label, freeze_after_s, hold_s):
    proc = launch()
    time.sleep(freeze_after_s)
    frozen = False
    try:
        os.kill(proc.pid, signal.SIGSTOP)
        frozen = proc.poll() is None
    except ProcessLookupError:
        frozen = False
    time.sleep(hold_s)
    note = {"label": label, "frozen_alive": frozen, "freeze_at_s": freeze_after_s}
    if frozen:
        # While frozen, the attacker would inspect /proc/pid here.
        try:
            with open("/proc/%d/status" % proc.pid) as fh:
                note["status_at_freeze"] = [ln.strip() for ln in fh
                                            if ln.startswith(("State", "TracerPid", "Threads"))]
        except Exception as exc:
            note["status_error"] = repr(exc)
        try:
            os.kill(proc.pid, signal.SIGCONT)
        except ProcessLookupError:
            pass
    note["result"] = wait_proc(proc)
    return note


def case_signal(label, sig, after_s):
    proc = launch()
    time.sleep(after_s)
    try:
        os.kill(proc.pid, sig)
        delivered = True
    except ProcessLookupError:
        delivered = False
    res = wait_proc(proc)
    res.update({"label": label, "signal": str(sig), "delivered_before_exit": delivered})
    return res


def main():
    results = []
    for delay in (0.3, 1.5, 5.0):
        results.append(case_freeze_at("freeze@%.1fs" % delay, delay, 2.0))
    results.append(case_signal("sigusr1@1s", signal.SIGUSR1, 1.0))
    results.append(case_signal("sigterm@1s", signal.SIGTERM, 1.0))
    out = {"harness": "signal_probe.py", "results": results}
    with open("signal_results.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=2)
    print("wrote signal_results.json")


if __name__ == "__main__":
    main()
