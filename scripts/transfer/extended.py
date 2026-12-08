"""Extended experiment metrics (H0-H5): D_VM, VM coverage, cost.

D_VM (execution-model structural distance between two builds):
- neither build contains VM code -> 0.0
- exactly one contains VM code -> 1.0
- both VM but different families (A vs B) -> 1.0
- both VM, same family -> opcode-permutation distance: fraction of
  code-table positions whose opcodes differ (0 = identical encoding).
  Table unextractable -> None (unmeasured, excluded from means).

Family detection (markers): VM-A emits `elif _op` chains + `while _pc`;
VM-B emits `_handlers` table. Detection is syntactic and documented;
a hand-written lookalike would spoof it (accepted: corpus builds are
machine-generated, never adversarial to the measurer).

VM coverage per build: virtualized / eligible, where eligible =
module-level FunctionDefs passing vm_dispatch._eligible, virtualized =
defs whose emitted body contains VM markers. Unparseable output ->
(None, reason).

Cost per build: build_time_s (generation wall time), size_bytes,
startup_s (import in subprocess), runtime_s + peak_kb (demo argv
execution in subprocess reporting its own ru_maxrss), gate summary
from the matrix record.
"""
import ast
import os
import subprocess
import sys

_VM_A_MARKERS = ("while _pc", "elif _op")
_VM_B_MARKERS = ("_handlers", "_h_cmp")


def _name_in(node, name):
    return any(isinstance(n, ast.Name) and n.id == name for n in ast.walk(node))


def detect_vm_family(source):
    """Return 'a', 'b', 'both', or None. PARSED-structure marker detection.

    LA-1320: the substring version of this detector counted markers inside
    comments, docstrings, string literals and dead code as VM families,
    which invalidates any experiment measurement built on it. Detection
    now requires the markers in executable syntax: a `while` loop whose
    test references `_pc` plus a branch whose test references `_op`
    (family a), or real assignments binding `_handlers` / `_h_cmp`
    (family b). Unparseable source yields no detection.
    """
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return None
    has_a_loop = False
    has_a_branch = False
    has_b_handlers = False
    has_b_cmp = False
    for node in ast.walk(tree):
        if isinstance(node, ast.While) and _name_in(node.test, "_pc"):
            has_a_loop = True
        elif isinstance(node, ast.If) and _name_in(node.test, "_op"):
            has_a_branch = True
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "_handlers":
                    has_b_handlers = True
                elif isinstance(t, ast.Name) and t.id == "_h_cmp":
                    has_b_cmp = True
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name):
                if node.target.id == "_handlers":
                    has_b_handlers = True
                elif node.target.id == "_h_cmp":
                    has_b_cmp = True
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            # real VM-B emission binds _h_cmp as a nested handler function
            # (def _h_cmp(st, _w): ...), not an assignment
            if node.name == "_h_cmp":
                has_b_cmp = True
            elif node.name == "_handlers":
                has_b_handlers = True
    has_a = has_a_loop and has_a_branch
    has_b = has_b_handlers and has_b_cmp
    if has_a and has_b:
        return "both"
    if has_a:
        return "a"
    if has_b:
        return "b"
    return None


def extract_code_tables(source):
    """Extract _code opcode-number sequences from emitted VM functions.

    Returns list of tuples. Unparseable/absent -> [].
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    tables = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for sub in ast.walk(node):
            if (isinstance(sub, ast.Assign)
                    and any(isinstance(t, ast.Name) and t.id == "_code"
                            for t in sub.targets)
                    and isinstance(sub.value, ast.Tuple)):
                nums = []
                ok = True
                for elt in sub.value.elts:
                    if (isinstance(elt, ast.Tuple) and len(elt.elts) == 2
                            and isinstance(elt.elts[0], ast.Constant)
                            and isinstance(elt.elts[0].value, int)):
                        nums.append(elt.elts[0].value)
                    else:
                        ok = False
                        break
                if ok and nums:
                    tables.append(tuple(nums))
    return tables


def vm_distance(path_a, path_b):
    """D_VM in [0,1] or None (unmeasured). See module docstring."""
    try:
        with open(path_a, encoding="utf-8") as f:
            sa = f.read()
        with open(path_b, encoding="utf-8") as f:
            sb = f.read()
    except OSError:
        return None
    fa, fb = detect_vm_family(sa), detect_vm_family(sb)
    if fa is None and fb is None:
        return 0.0
    if (fa is None) != (fb is None):
        return 1.0
    if fa == "both" or fb == "both" or fa != fb:
        return 1.0
    ta, tb = extract_code_tables(sa), extract_code_tables(sb)
    if not ta or not tb or len(ta) != len(tb):
        return None
    # LA-930: the pre-fix zipped tables by OCCURRENCE ORDER -- when
    # function ordering or extraction order differed between variants,
    # unrelated opcode sequences were compared and the resulting
    # "distance" measured positional accident, not permutation of the
    # same function.  Tables are now paired by greedy minimum-distance
    # matching (each table used at most once), and the measurement
    # basis is declared machine-readably: even best-match pairing is a
    # structural heuristic, not identity-verified correspondence.
    def _pairwise_diff(qa, qb):
        n = max(len(qa), len(qb))
        if n == 0:
            return 0, 0
        d = sum(1 for x, y in zip(qa, qb) if x != y) + abs(len(qa) - len(qb))
        return d, n

    remaining = list(tb)
    diffs, total = 0, 0
    for qa in ta:
        if not remaining:
            break
        best_idx, best_score = 0, None
        for idx, qb in enumerate(remaining):
            d, n = _pairwise_diff(qa, qb)
            rel = d / max(n, 1)
            if best_score is None or rel < best_score:
                best_score = rel
                best_idx = idx
        qb = remaining.pop(best_idx)
        d, n = _pairwise_diff(qa, qb)
        diffs += d
        total += n
    if total == 0:
        return None
    VM_DISTANCE_BASIS["pairing"] = "greedy_minimum_distance"
    return diffs / total


# LA-930 measurement basis: best-match pairing is a structural
# heuristic -- tables carry no function identity, so the distance is
# an estimate of permutation difference, never confirmed per-function
# correspondence.
VM_DISTANCE_BASIS = {
    "basis": "structural_heuristic_not_identity_verified",
    "pairing": "greedy_minimum_distance",
}


def vm_coverage(original_source, variant_path):
    """(n_virtualized, n_eligible) or (None, reason)."""
    try:
        from obfuscator.vm_dispatch import _eligible
    except Exception as e:
        return None, "vm_dispatch unavailable: %s" % e
    try:
        tree = ast.parse(original_source)
    except SyntaxError as e:
        return None, "original unparseable: %s" % e
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if not funcs:
        return (0, 0)
    eligible = []
    for fn in funcs:
        try:
            if _eligible(fn):
                eligible.append(fn.name)
        except Exception as exc:
            return None, ("eligibility-classifier-error on %s: %s: %s" %
                          (fn.name, type(exc).__name__, str(exc)[:120]))
    try:
        with open(variant_path, encoding="utf-8") as f:
            vsrc = f.read()
        vtree = ast.parse(vsrc)
    except Exception as e:
        return None, "variant unreadable: %s" % e
    # LA-929: the pre-fix counted ANY function whose text contains VM
    # markers -- dispatchers, helpers, and marker-mentioning unrelated
    # functions inflated the numerator, and there was no mapping back
    # to eligible originals.  Counting now: (a) excludes functions
    # whose names mark them as dispatcher/runtime infrastructure;
    # (b) caps the numerator at the eligible count with the excess
    # reported as structural surplus rather than hidden; (c) declares
    # the measurement basis machine-readably since renames prevent a
    # perfect static identity mapping.
    _DISPATCHER_HINTS = ("dispatch", "vm_exec", "vm_run", "interpreter",
                         "handler", "_vm", "runtime", "bootstrap")
    virt = 0
    surplus = 0
    for node in vtree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        try:
            seg = ast.get_source_segment(vsrc, node) or ""
        except Exception:
            seg = ""
        if detect_vm_family(seg) in ("a", "b"):
            name_lower = node.name.lower()
            if any(hint in name_lower for hint in _DISPATCHER_HINTS):
                surplus += 1
                continue
            virt += 1
    capped = min(virt, len(eligible)) if eligible else virt
    VM_COVERAGE_BASIS["surplus_marker_functions"] = surplus
    VM_COVERAGE_BASIS["uncapped_count"] = virt
    return capped, len(eligible)


# LA-929 measurement basis: marker-text counting cannot establish
# WHICH original function was virtualized when variants rename them --
# the numerator is a structural estimate, not identity-verified
# coverage.  Consumers must not read it as confirmed per-function
# virtualization.
VM_COVERAGE_BASIS = {
    "basis": "marker_text_estimate_not_identity_verified",
    "note": ("renames prevent static identity mapping; dispatcher-named "
             "functions excluded; numerator capped at eligible count"),
    "surplus_marker_functions": 0,
    "uncapped_count": 0,
}


_IMPORT_ONE_LINER = (
    "import importlib.util as _u; _s=_u.spec_from_file_location('m', %r);"
    " _m=_u.module_from_spec(_s); _s.loader.exec_module(_m)"
)


def _linux_process_group_rss_kb(pgid):
    """Best-effort summed RSS (kB) of one Linux process group.

    LA-932: wait4/ru_maxrss describes the direct child and is blind to
    grandchildren still inside the artifact's process tree.  Scanning
    /proc by process-group id measures the execution unit the timeout
    actually enforces.  This is a Linux/procfs sampling approximation:
    shared pages are counted once per process and short-lived processes
    can be missed, so it is combined with the direct-child wait4 value
    rather than treated as laboratory-perfect memory accounting.
    """
    proc_root = "/proc"
    try:
        entries = os.listdir(proc_root)
    except OSError:
        return None
    total = 0
    seen = False
    for pid_s in entries:
        if not pid_s.isdigit():
            continue
        base = os.path.join(proc_root, pid_s)
        try:
            with open(os.path.join(base, "stat"), encoding="ascii",
                      errors="replace") as fh:
                stat = fh.read()
            close = stat.rfind(")")
            if close < 0:
                continue
            fields = stat[close + 2:].split()
            # After comm: state, ppid, pgrp is fields[2] in this slice.
            if len(fields) < 3 or int(fields[2]) != pgid:
                continue
            rss = 0
            with open(os.path.join(base, "status"), encoding="ascii",
                      errors="replace") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        rss = int(line.split()[1])
                        break
            total += rss
            seen = True
        except (OSError, ValueError, IndexError):
            continue
    return total if seen else 0


def _spawn_timed(cmd, timeout):
    """Run cmd, return (rc, wall_s, peak_kb_or_None, stdout, stderr).

    LA-932 process-boundary contract: on POSIX the child is started in a
    new session/process group and timeout enforcement kills the whole
    group, not merely the direct child.  Peak memory is the maximum of
    the direct child's wait4 ru_maxrss and the largest sampled aggregate
    RSS of that process group (Linux /proc); the latter includes
    grandchildren.  On platforms without process groups/procfs the
    fallback remains direct-child measurement and is explicitly a lower
    fidelity measurement.

    Timeout and deadlock discipline: stdout/stderr go to temporary
    files, not pipes — a child can write unlimited output without
    needing a reader, so the pipe-fill deadlock is impossible by
    construction. The blocking os.wait4 runs in a daemon reaper
    thread; the parent samples/joins it with the timeout. A child that
    never exits is killed and reported as a timeout instead of hanging
    the parent forever in wait4.
    """
    import signal
    import tempfile
    import threading
    import time as _t
    t0 = _t.perf_counter()
    out_f = tempfile.TemporaryFile()
    err_f = tempfile.TemporaryFile()
    use_pgroup = hasattr(os, "killpg") and hasattr(os, "setsid")
    try:
        kwargs = {"stdout": out_f, "stderr": err_f}
        if use_pgroup:
            kwargs["start_new_session"] = True
        proc = subprocess.Popen(cmd, **kwargs)
    except Exception:
        out_f.close()
        err_f.close()
        raise
    reaped = {}

    def _reap():
        try:
            _, status, rusage = os.wait4(proc.pid, 0)
            reaped["status"] = status
            reaped["rusage"] = rusage
            reaped["dt"] = _t.perf_counter() - t0
        except Exception as exc:  # pathological; re-raised in parent
            reaped["error"] = exc

    reaper = threading.Thread(target=_reap, daemon=True)
    reaper.start()
    group_peak = 0
    deadline = t0 + timeout
    timed_out = False
    while reaper.is_alive():
        if use_pgroup:
            sampled = _linux_process_group_rss_kb(proc.pid)
            if sampled is not None:
                group_peak = max(group_peak, sampled)
        remaining = deadline - _t.perf_counter()
        if remaining <= 0:
            timed_out = True
            break
        reaper.join(min(0.05, remaining))
    if timed_out:
        # Child outlived the deadline: kill the execution unit.  The
        # process-group kill is the security/measurement boundary; the
        # direct-child kill is only the non-POSIX fallback.
        if use_pgroup:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        else:
            try:
                proc.kill()
            except Exception:
                pass
        reaper.join(min(5.0, max(timeout, 1.0)))
        out_f.close()
        err_f.close()
        return None, None, None, b"", b"timeout"
    if "error" in reaped:
        out_f.close()
        err_f.close()
        raise reaped["error"]
    dt = reaped["dt"]
    rc = os.waitstatus_to_exitcode(reaped["status"])
    peak = getattr(reaped["rusage"], "ru_maxrss", None)
    try:
        peak = int(peak) if peak is not None else None
    except Exception:
        peak = None
    if use_pgroup and group_peak:
        peak = max(peak or 0, group_peak)
    out_f.seek(0)
    err_f.seek(0)
    out = out_f.read()
    err = err_f.read()
    out_f.close()
    err_f.close()
    return rc, dt, peak, out, err

def perf_probe(module_path, demo_argv_sets, timeout=120, repeats=2):
    """Startup + runtime + peak-RSS probe (parent-side, name-agnostic).

    Runs the variant as a black box (import for startup, script runs
    for runtime), so renamed identifiers don't matter. Returns dict;
    never raises (all failures become ok=False entries).
    """
    best_start, peaks = None, []
    for _ in range(max(repeats, 1)):
        rc, dt, peak, _, _ = _spawn_timed(
            [sys.executable, "-c", _IMPORT_ONE_LINER % (module_path,)],
            timeout)
        if rc == 0 and dt is not None:
            best_start = dt if best_start is None else min(best_start, dt)
        if peak is not None:
            peaks.append(peak)
    runs = []
    for argv in demo_argv_sets:
        # LA-931: the pre-fix kept only the BEST time (hiding worst-case
        # overhead and noise) and the LAST return code (intermittent
        # failures vanished depending on ordering).  All timings are
        # now retained with mean/worst spread and a failure count, so
        # intermittent breakage is visible evidence, never hidden.
        dts, rcs, pk = [], [], None
        for _ in range(max(repeats, 1)):
            rc, dt, peak, out, _ = _spawn_timed(
                [sys.executable, module_path] + list(argv), timeout)
            if dt is not None:
                dts.append(dt)
            rcs.append(rc)
            if peak is not None:
                peaks.append(peak)
                pk = peak if pk is None else max(pk, peak)
        best = min(dts) if dts else None
        worst = max(dts) if dts else None
        mean = sum(dts) / len(dts) if dts else None
        failures = sum(1 for r in rcs if r != 0)
        runs.append({"argv": list(argv), "dt_best": best,
                     "dt_worst": worst, "dt_mean": mean,
                     "ok": failures == 0 and bool(rcs),
                     "failure_count": failures,
                     "repeat_count": len(rcs),
                     "rc": rcs[-1] if rcs else None, "peak_kb": pk})
    return {"startup_s": best_start,
            "runs": runs,
            "peak_kb": max(peaks) if peaks else None,
            "measurement_note": "LA-931: dt_best/dt_worst/dt_mean + failure_count over all repeats; pre-fix best-only timings hid worst-case overhead and intermittent failures"}
