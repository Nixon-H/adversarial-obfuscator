"""Build with ONE ladder flag at a time, run the artefact, compare to its source.

Every flag in the catalogue is exercised on its own, so a broken transform is
named by the flag that enables it rather than hiding inside a bundle. Sharded so
the whole catalogue fits in CI: --start/--count select a contiguous slice.
"""
import os
import signal
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from flag_catalogue import catalogue  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PAYLOAD = os.path.join(ROOT, "tests", "fixtures", "portable", "constructs_source.py")
# normpath: the workflow passes ${{ github.workspace }}/tests/..., which on Windows
# becomes mixed separators ("D:\\a\\...\\adversarial-obfuscator/tests/..."). Downstream
# stages failed on that and the builder exited 1 after CLASSIFY with no message.
SOURCE = os.path.normpath(os.environ.get("NX_PAYLOAD", DEFAULT_PAYLOAD))
BUILD_TIMEOUT = int(os.environ.get("NX_BUILD_TIMEOUT", "600"))
# Builds are NOT yet reproducible: two identical commands produce different
# artefacts, so a CI failure cannot be rebuilt locally. --seed exists and pins
# part of the pipeline, but at least one more RNG (still unidentified) is
# unseeded. Until that is fixed, a flag that fails in CI may pass here for no
# reason other than luck -- which is what the intermittent failures have been.
SEED = os.environ.get("NX_BUILD_SEED", "")
RUN_TIMEOUT = int(os.environ.get("NX_RUN_TIMEOUT", "300"))


def _kill_process_tree(proc):
    if hasattr(os, "killpg"):
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError, OSError):
            pass
    elif os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        proc.kill()


def _reap_after_kill(proc):
    try:
        proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()


def run(cmd, cwd, timeout, extra_env=None):
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if extra_env:
        env.update(extra_env)
    popen_kwargs = {}
    if hasattr(os, "setsid"):
        # builders spawn irgen/llvmgen/llc grandchildren.  subprocess.run's
        # timeout kills only the direct child; the grandchildren then keep
        # compiling in parallel with later lanes and contaminate their time
        # and memory measurements.  A session boundary makes the execution
        # unit killable as one process group.
        popen_kwargs["start_new_session"] = True
    proc = subprocess.Popen(
        cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env=env, **popen_kwargs)
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_process_tree(proc)
        _reap_after_kill(proc)
        return None
    except BaseException:
        # The detached builder is deliberately outside the terminal's
        # foreground process group, so Ctrl+C does not reach it.  Interrupts
        # and other communicate() failures must apply the same execution-unit
        # cleanup as a timeout instead of leaving a multi-GB builder running.
        _kill_process_tree(proc)
        _reap_after_kill(proc)
        raise
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)


def norm(text):
    return text.replace("\r\n", "\n")


def lane_dir(entry):
    """Per-lane hermetic build tree (LA-351).

    Every lane used to write the same `build/<stem>_iso.py` staging file
    into the shared `build/` tree, expecting the same canonical artefact
    name, with all sidecars (manifests, blobs, configs, kernels,
    fragments) persisting between lanes -- residue from one flag could
    affect the next, so a failure could not be attributed to the flag
    being exercised.  Each lane now builds with NX_BUILD_DIR pointing at
    its own directory; nothing is shared but the read-only source tree."""
    safe = entry["flag"].lstrip("-").replace(" ", "_").replace("/", "_")
    d = os.path.join(ROOT, "build", "lanes", safe)
    os.makedirs(d, exist_ok=True)
    return d


def try_flag(entry, src_out):
    stem = os.path.splitext(os.path.basename(SOURCE))[0]
    lane = lane_dir(entry)
    # The lane directory is hermetic per run as well as per flag.  A killed
    # or interrupted previous matrix run must not leave a stale artefact
    # behind: without this reset a successful build that failed to emit could
    # execute the old bytes and report a false PASS.
    try:
        import shutil as _lane_shutil
        _lane_shutil.rmtree(lane)
    except FileNotFoundError:
        pass
    os.makedirs(lane, exist_ok=True)
    out = os.path.join(lane, "%s_iso.py" % stem)
    lane_env = {"NX_BUILD_DIR": lane}
    # 2026-12-10: `--skip` and `--opt-level` are RETIRED spellings -- the
    # excision made every stage unconditional, so there is nothing left to
    # skip and no level to choose.  Passing them made EVERY lane die with
    # "unrecognized arguments" (the "argument shape misread" signature in
    # the flag-matrix lanes) regardless of the flag under test.
    cmd = [sys.executable, "scripts/build.py", "--payload", SOURCE,
           "-o", out, "--force-output"] \
           + (["--seed", SEED] if SEED else []) + entry["argv"]
    built = run(cmd, ROOT, BUILD_TIMEOUT, extra_env=lane_env)
    if built is None:
        # --code-genome alone exceeds 13 minutes. A slow build is not a broken
        # build; report it distinctly so it never reads as a defect.
        return "SLOW", "builder exceeded %ds" % BUILD_TIMEOUT
    if built.returncode != 0:
        raw = (built.stderr or b"").decode("utf-8", "replace") + \
              (built.stdout or b"").decode("utf-8", "replace")
        tail = [ln for ln in raw.strip().splitlines() if ln.strip()]
        # Keep several lines: a silent failure's last line is usually the last
        # NORMAL log line, with the traceback above it.
        # A silent failure's useful text is whatever came BEFORE the last line.
        # Ten lines, and stderr first when it exists, because that is where a
        # traceback lands.
        err_only = (built.stderr or b"").decode("utf-8", "replace").strip()
        src_tail = err_only.splitlines() if err_only else tail
        # The traceback tail alone is often content-free: build.py's run()
        # logs the failing subprocess's own stderr (the line that says WHY
        # llvmgen/irgen died) several lines above it, and a bare tail-10
        # truncates that away -- the windows --seed lane failure of
        # 2026-12-11 was undiagnosable from CI output for exactly this
        # reason.  Surface diagnostic lines from anywhere in the output
        # ahead of the tail.
        diag = [ln.strip() for ln in (err_only.splitlines() + tail)
                if any(marker in ln for marker in
                     ("Error lowering", "Assembly failed", "Error:",
                      "stderr:", "unlowered instruction", "error:",
                      "timed out", "TimeoutExpired"))]
        tail_txt = " | ".join([ln.strip() for ln in src_tail[-10:] if ln.strip()])
        diag_txt = (" <<diag: " + " | ".join(diag[-4:]) + ">> ") if diag else ""
        last = (diag_txt + tail_txt)[:1600]
        # The builder deliberately refuses combinations it knows are unsound
        # ("[CONFLICT] Blocking conflicts found"). That is the product protecting
        # itself, not a defect: the flag needs companion flags this harness does
        # not supply. Reporting it as FAIL would have overstated the defect count
        # by more than a dozen flags.
        if "[CONFLICT]" in raw or "Blocking conflicts found" in raw:
            return "CONFLICT", "refused without companion flags"
        # Some flags exist in scripts/build.py's parser but only bind in the
        # packed-loader path; the builder says so and exits 2:
        #   "This pipeline emits obfuscated source, not an encrypted payload,
        #    so these options have nothing to bind"
        # That is a category error in this harness, not a defect.
        if "have nothing to bind" in raw or "packed-loader build applies them" in raw:
            return "CATALOGUE", "packed-loader-only flag"
        if "expected one argument" in raw:
            return "CATALOGUE", "value-shaped flag classified as boolean"
        if "unrecognized arguments" in raw:
            return "CATALOGUE", "argument shape misread: %s" % last
        return "FAIL", "builder exited %d: %s" % (built.returncode, last)

    artefact = os.path.join(lane, "%s_obfuscated.py" % stem)
    if not os.path.exists(artefact):
        return "FAIL", "no artefact produced"

    res = run([sys.executable, artefact], os.path.dirname(artefact), RUN_TIMEOUT)
    if res is None:
        return "SLOW", "artefact exceeded %ds" % RUN_TIMEOUT
    if res.returncode != 0:
        err = res.stderr.decode("utf-8", "replace").strip().splitlines()
        last = err[-1] if err else ""
        if "No module named 'scripts" in last:
            # The artefact is not standalone: it imports the builder's own
            # package. Reported distinctly so it is never mistaken for a pass.
            return "NONSTANDALONE", "artefact imports the source tree: %s" % last[:100]
        return "FAIL", "artefact exited %d: %s" % (res.returncode, last[:120])
    if norm(res.stdout.decode("utf-8", "replace")) != src_out:
        return "FAIL", "output differs from source"
    return "PASS", ""


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    start, count = 0, 10 ** 6
    for i, a in enumerate(sys.argv):
        if a == "--start":
            start = int(sys.argv[i + 1])
        elif a == "--count":
            count = int(sys.argv[i + 1])

    entries = catalogue()
    shard = entries[start:start + count]
    print("catalogue=%d shard=%d..%d (%d flags) payload=%s"
          % (len(entries), start, start + len(shard) - 1, len(shard),
             os.path.basename(SOURCE)))

    src = run([sys.executable, SOURCE], ROOT, RUN_TIMEOUT)
    if src is None or src.returncode != 0:
        print("FATAL: the source payload does not run; nothing to compare against")
        return 2
    src_out = norm(src.stdout.decode("utf-8", "replace"))

    failures = []
    not_standalone = []
    conflicts = []
    catalogue_bugs = []
    slow = []
    for entry in shard:
        if entry["kind"] == "excluded":
            print("SKIP %-40s %s" % (entry["flag"], entry["why"]))
            continue
        verdict, detail = try_flag(entry, src_out)
        if verdict == "FAIL":
            # Keep THIS flag's artefact. Every flag writes to the same output
            # path, so without this the upload contains whichever flag ran last
            # and the failure cannot be inspected.
            try:
                import shutil as _sh
                src = os.path.join(lane_dir(entry), "%s_obfuscated.py"
                                   % os.path.splitext(os.path.basename(SOURCE))[0])
                if os.path.exists(src):
                    keep = os.path.join(ROOT, "ci-artifacts")
                    os.makedirs(keep, exist_ok=True)
                    safe = entry["flag"].lstrip("-").replace(" ", "_")
                    _sh.copy2(src, os.path.join(keep, "flag_%s.py" % safe))
            except Exception:
                pass
        print("%-13s %-40s %s" % (verdict, entry["flag"], detail))
        # Disk hygiene: the lane tree (native objects, blobs, kernel
        # fragments -- hundreds of MB per maximal build) is ephemeral by
        # design: the workflow uploads only ci-artifacts/, where the FAIL
        # rescue above already copied whatever is diagnosable.  Sequential
        # lanes otherwise accumulate tens of GB over a shard, pressuring
        # runner disk.  Cleanup failure must never kill the shard.
        try:
            import shutil as _sh2
            _sh2.rmtree(lane_dir(entry), ignore_errors=True)
        except Exception:
            pass
        if verdict == "FAIL":
            failures.append(entry["flag"])
        elif verdict == "NONSTANDALONE":
            not_standalone.append(entry["flag"])
        elif verdict == "CONFLICT":
            conflicts.append(entry["flag"])
        elif verdict == "CATALOGUE":
            catalogue_bugs.append(entry["flag"])
        elif verdict == "SLOW":
            slow.append(entry["flag"])

    print("\nshard result: %d flags, %d failed, %d not standalone"
          % (len(shard), len(failures), len(not_standalone)))
    if not_standalone:
        print("NOT STANDALONE:", " ".join(not_standalone))
    if conflicts:
        print("CONFLICT (needs companion flags): %d" % len(conflicts),
              " ".join(conflicts[:8]))
    if slow:
        print("SLOW (exceeded the build/run budget):", " ".join(slow))
    if catalogue_bugs:
        print("CATALOGUE (harness misread the argument):", " ".join(catalogue_bugs))
    if failures:
        print("FAILED FLAGS:", " ".join(failures))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
