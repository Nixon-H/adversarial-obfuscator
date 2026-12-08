"""Subprocess-isolated cell evaluation for the transfer experiments.

LA-990 / LA-993 root fix: the pre-fix evaluators executed vendored reference
source AND generated obfuscated artifacts in the measurement process -- raw
exec/import with no isolation, no timeout, and no state boundary, so module
import side effects, candidate mutations, hangs, and crashes all shared the
experiment process and could contaminate or exploit evaluator ordering.

Every cell now evaluates in a fresh short-lived subprocess:

  * the reference source executes only in the child (LA-990);
  * the obfuscated artifact executes only in the child, exactly once, with
    stdout redirected so artifact noise cannot corrupt the result channel
    (LA-993);
  * truth outcomes, candidate matching, and the attacker's property probes
    all happen inside that one child, so candidates never share state with
    the evaluator and cannot exploit evaluator ordering;
  * a hanging child is killed at the parent timeout and recorded as honest
    error evidence, never a silent zero;
  * the parent receives inert JSON only -- no live objects cross the
    boundary, so nothing the artifact does can reach the measurement
    process.

This is the same isolation boundary the repository established for attack
measurement in LA-974/LA-955, extended to cover evaluation itself.  It is a
process boundary with timeout and state isolation, not a privilege sandbox;
that scope is deliberate and documented.

The child is also where the LA-989 controlled universe and the LA-996
strengthened pointwise evidence are constructed, because both need the
executed artifact namespace.
"""

import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

_CHILD_SOURCE = r'''
import contextlib
import io
import json
import sys

spec = json.load(open(sys.argv[1], encoding="utf-8"))
result_path = sys.argv[2]
sys.path.insert(0, spec["repo_root"])

out = {"ok": False, "stage": "setup"}


def finish():
    with open(result_path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, default=repr)


def same_outcome(a, b):
    """Outcome equality: same tag, and same value or same exception type."""
    if a[0] != b[0]:
        return False
    if a[0] == "raise":
        return a[1] == b[1]
    try:
        return a[1] == b[1]
    except Exception:
        return False


def outcome(fn, args):
    """Behavioral outcome: a value, or the exception type raised.

    Raising is observable behavior: a correct candidate must reproduce the
    reference's exception type on inputs where the reference raises, not
    merely on inputs where it returns.
    """
    try:
        return ("value", fn(*args))
    except Exception as exc:
        return ("raise", type(exc).__name__)


try:
    from scripts.transfer.candidate_universe import (
        enumerate_universe, mutate_eval_inputs)

    eval_inputs = [tuple(a) for a in spec["eval_inputs"]]
    supplementary = []
    if spec.get("supplementary"):
        supplementary = mutate_eval_inputs(
            eval_inputs, cap=spec.get("supplementary_cap", 24))
    seen = {repr(t) for t in eval_inputs}
    extra = [t for t in supplementary if repr(t) not in seen]
    all_inputs = eval_inputs + extra

    # -- reference truth: vendored/hand-written source executes ONLY here --
    out["stage"] = "reference"
    ref_ns = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(spec["reference_source"], "<reference>", "exec"), ref_ns)
    target = spec["reference_target"]
    if target not in ref_ns or not callable(ref_ns[target]):
        out["error"] = "reference target %r not defined by reference source" % target
        finish()
        raise SystemExit(0)
    ref = ref_ns[target]
    truth = [outcome(ref, a) for a in all_inputs]

    # -- artifact: generated code executes ONLY here, exactly once --
    out["stage"] = "artifact"
    artifact_ns = {}
    with contextlib.redirect_stdout(io.StringIO()):
        exec(compile(spec["artifact_source"], "<artifact>", "exec"), artifact_ns)

    arities = {len(a) for a in eval_inputs}
    if not spec.get("arity_controlled", True):
        arities = ()
    uni = enumerate_universe(spec["artifact_source"], artifact_ns,
                             input_arities=arities)
    candidates = uni.pop("candidates")
    uni["candidates_count"] = len(candidates)

    # evaluator truth-matching: eval-only versus eval+supplementary, so the
    # strengthening the edge inputs buy is itself measured.
    n_eval = len(eval_inputs)
    matches_eval = []
    matches_full = []
    for name, fn in sorted(candidates.items()):
        outcomes = [outcome(fn, a) for a in all_inputs]
        if all(same_outcome(x, y)
               for x, y in zip(outcomes[:n_eval], truth[:n_eval])):
            matches_eval.append(name)
        if all(same_outcome(x, y) for x, y in zip(outcomes, truth)):
            matches_full.append(name)

    out.update({
        "ok": True,
        "stage": "done",
        "candidates": sorted(candidates),
        "universe": uni,
        "matches_eval_only": matches_eval,
        "matches_full": matches_full,
        "matches_count": len(matches_full),
        "unique": len(matches_full) == 1,
        "n_eval_inputs": n_eval,
        "n_supplementary_inputs": len(extra),
        "supplementary_eliminated": len(matches_eval) - len(matches_full),
        "identity_evidence": "finite-pointwise-equality",
    })

    # -- attacker: property probes inside the same isolated child --
    if spec.get("with_attack"):
        import importlib.util as ilu
        from scripts.transfer.accumulating_attack import AccumulatingAttack
        mspec = ilu.spec_from_file_location("nxk_taskmod", spec["task_module_path"])
        mod = ilu.module_from_spec(mspec)
        mspec.loader.exec_module(mod)
        table = getattr(mod, spec.get("table_name", "TASKS"))
        props = table[spec["task_name"]]["props"]
        atk = AccumulatingAttack()
        atk.state.update(spec.get("attack_state") or {})
        attack = atk.apply_namespace(
            artifact_ns, spec["artifact_source"], props,
            input_arities=arities or None)
        attack["state"] = atk.state
        out["attack"] = attack

    # -- props-on-original verdict, as data (LA-990 consumer contract) --
    if spec.get("props_check"):
        import importlib.util as ilu
        mspec = ilu.spec_from_file_location("nxk_taskmod", spec["task_module_path"])
        mod = ilu.module_from_spec(mspec)
        mspec.loader.exec_module(mod)
        table = getattr(mod, spec.get("table_name", "TASKS"))
        props = table[spec["task_name"]]["props"]
        verdicts = []
        for p in props:
            try:
                verdicts.append(bool(p(ref)))
            except Exception:
                verdicts.append(False)
        out["props_on_original"] = {
            "verdicts": verdicts,
            "all_hold": all(verdicts),
            "n_props": len(verdicts),
        }

    finish()
except SystemExit:
    raise
except BaseException as exc:
    out["ok"] = False
    out["error"] = "%s: %s" % (type(exc).__name__, exc)
    try:
        finish()
    except Exception:
        pass
'''


def evaluate_cell(spec, timeout=120):
    """Evaluate one cell in a fresh subprocess; return the row as a dict.

    spec keys: artifact_source, reference_source, reference_target,
    eval_inputs, supplementary, supplementary_cap, arity_controlled,
    with_attack, task_module_path, table_name, task_name, attack_state,
    props_check.

    Timeout, child crash, and malformed results are honest error evidence
    in the row -- never silent zeros and never exceptions escaping into the
    measurement process.
    """
    spec = dict(spec)
    spec["repo_root"] = ROOT
    # scratch is context-managed: per-cell leaked tempdirs were the LA-974
    # sibling defect class and must not re-enter through this boundary.
    with tempfile.TemporaryDirectory(prefix="nxk_evalcell_") as td:
        spec_path = os.path.join(td, "spec.json")
        result_path = os.path.join(td, "result.json")
        driver_path = os.path.join(td, "driver.py")
        with open(spec_path, "w", encoding="utf-8") as fh:
            json.dump(spec, fh)
        with open(driver_path, "w", encoding="utf-8") as fh:
            fh.write(_CHILD_SOURCE)
        try:
            proc = subprocess.run(
                [sys.executable, driver_path, spec_path, result_path],
                capture_output=True, text=True, timeout=timeout, cwd=ROOT)
        except subprocess.TimeoutExpired:
            return {"ok": False, "stage": "timeout",
                    "error": "isolated evaluation exceeded %ds and was killed" % timeout,
                    "timeout": True}
        try:
            with open(result_path, encoding="utf-8") as fh:
                row = json.load(fh)
        except (OSError, ValueError):
            row = {"ok": False, "stage": "child-crash",
                   "error": "child exited rc=%d without a result: %s"
                            % (proc.returncode, (proc.stderr or "").strip()[-300:])}
    row["child_returncode"] = proc.returncode
    return row


def reference_probe(reference_source, reference_target, eval_inputs,
                    task_module_path=None, table_name="TASKS", task_name=None,
                    timeout=60):
    """Isolated reference-module probe returning plain data.

    LA-990 consumer contract: callers that need to know whether the target
    exists as a module-level function and whether the property set holds on
    the original receive verdicts as data.  The vendored source executes
    only in the child; no live function objects cross into the caller.
    """
    spec = {
        "artifact_source": reference_source,
        "reference_source": reference_source,
        "reference_target": reference_target,
        "eval_inputs": eval_inputs or [(0,)],
        "supplementary": False,
        "arity_controlled": False,
        "with_attack": False,
        "props_check": bool(task_module_path and task_name),
        "task_module_path": task_module_path or "",
        "table_name": table_name,
        "task_name": task_name or "",
    }
    row = evaluate_cell(spec, timeout=timeout)
    probe = {"ok": row.get("ok", False),
             "stage": row.get("stage"),
             "error": row.get("error")}
    if row.get("ok"):
        probe["target_present"] = reference_target in row.get("candidates", [])
        probe["target_matches_truth"] = reference_target in row.get("matches_full", [])
        if "props_on_original" in row:
            probe["props_on_original"] = row["props_on_original"]
    else:
        probe["target_present"] = False
    return probe
