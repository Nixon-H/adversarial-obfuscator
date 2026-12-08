"""Spec-directed attacker: uses the task definition, not the shape.

Shape-based ranking fails on sibling functions because siblings have the same
shape (round 11: 0/1 plain and 0/1 obfuscated). A real analyst is not working
from shape alone -- they are told what the function should do. That is the
task definition the protocol grants every attacker, and it is the only
information that can separate `total += v` from `total += v * 2`.

The spec here is executable: a set of properties the correct function must
satisfy, written from the task description, with inputs the attacker chooses.
The attacker runs each candidate against them and keeps the ones that pass.

LA-976 honesty correction: the earlier text claimed "no reference outputs and
no ground-truth labels -- properties, not answers".  That claim was FALSE.
Properties like ``f([1, 2, 3], 0, 10) == 6`` encode the expected return value
for a chosen input -- operationally they ARE oracle input-output vectors,
whatever their provenance.  Being specification-derived does not change what
they ARE: the attacker model is oracle-assisted, strictly stronger than
artifact-only reverse engineering, because the analyst is assumed to evaluate
candidates against known input-output behavior.  Results from this attacker
must be read with that model, never as artifact-only evidence.
"""

ATTACKER_MODEL = {
    "model": "oracle_assisted_spec_derived",
    "properties_encode_expected_outputs": True,
    "stronger_than_artifact_only": True,
    "interpretation_boundary": (
        "results measure resistance to an attacker who knows input-output "
        "pairs from the specification -- not resistance to artifact-only "
        "reverse engineering"),
}

import importlib.util
import json
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)



def _load(path, ns):
    spec = importlib.util.spec_from_file_location(ns, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# Properties per task, written from the specification only. Each returns True
# when the candidate behaves as the specification requires on that case.
PROPS = {
    "sumselected": [
        # sum of the values in [lo, hi); empty range sums to 0
        lambda f: f([1, 2, 3], 0, 10) == 6,
        lambda f: f([], 0, 10) == 0,
        lambda f: f([5, 5], 0, 10) == 10,
        lambda f: f([1, 2, 3], 2, 2) == 0,
        lambda f: f([-1, 1], 0, 10) == 1,
        # hi is EXCLUSIVE: a value equal to hi must not be counted. Without
        # this probe sibling_b (which uses lo < v <= hi) passes every other
        # property and the spec attacker reports two candidates.
        lambda f: f([5], 0, 5) == 0,
        lambda f: f([0], 0, 5) == 0,
        # lo is INCLUSIVE
        lambda f: f([5], 5, 6) == 5,
    ],
}


# Mechanical spec-informed calling-convention controls.  Properties are
# opaque callables, so the benchmark records the arities they probe instead
# of pretending that every module callable is a candidate.
SPEC_INPUT_ARITIES = {"sumselected": (3,)}


class SpecAttackError(RuntimeError):
    """Invalid spec-attack measurement evidence (timeout/import/crash)."""


def _props_task_name(props, task_name=None):
    if task_name:
        if task_name not in PROPS:
            raise SpecAttackError("unknown spec task %r" % task_name)
        if PROPS[task_name] is not props:
            # The child cannot receive live lambdas.  Requiring the named
            # table entry makes the cross-process boundary explicit instead
            # of silently probing a different property set.
            raise SpecAttackError(
                "props must be PROPS[%r] or omitted through task_name; "
                "arbitrary live callables cannot cross the isolation boundary" % task_name)
        return task_name
    for name, table_props in PROPS.items():
        if table_props is props:
            return name
    raise SpecAttackError(
        "spec properties are not serializable; use a PROPS table entry "
        "and pass task_name so probes execute in the isolated child")


def _child_worker():
    """Execute artifact + probes in the child; emit inert JSON only."""
    spec = json.loads(sys.stdin.read())
    out = {"ok": False, "stage": "setup"}
    try:
        path = spec["artifact_path"]
        task_name = spec["task_name"]
        props = PROPS[task_name]
        with open(path, encoding="utf-8") as fh:
            source = fh.read()
        out["stage"] = "artifact-import"
        try:
            mod = _load(path, spec.get("namespace") or "nxk_spec_child")
        except BaseException as exc:
            out.update({"error": "%s: %s" % (type(exc).__name__, exc),
                        "invalid_reason": "artifact-import-failed"})
            print(json.dumps(out))
            return
        from scripts.transfer.candidate_universe import enumerate_universe
        module_ns = vars(mod)
        uni = enumerate_universe(source, module_ns,
                                 input_arities=spec.get("input_arities") or ())
        candidates = uni.pop("candidates")
        all_callables = {n for n, v in module_ns.items()
                         if callable(v) and not n.startswith("__")}
        accounted = (set(candidates) | set(uni["excluded_not_defined_names"])
                     | set(uni["arity_excluded_names"]))
        noncandidate_callables = sorted(all_callables - accounted)
        passing, failing, probe_errors = [], [], {}
        out["stage"] = "candidate-probes"
        for name, fn in sorted(candidates.items()):
            try:
                ok = all(bool(pr(fn)) for pr in props)
            except Exception as exc:
                ok = False
                probe_errors[name] = "%s: %s" % (type(exc).__name__, str(exc)[:160])
            (passing if ok else failing).append(name)
        out.update({
            "ok": True, "stage": "done",
            "passing": passing, "failing": failing,
            "probe_errors": probe_errors,
            "candidate_universe": {
                "candidates_count": len(candidates),
                "defined_in_artifact": uni["defined_in_artifact"],
                "excluded_not_defined_names": uni["excluded_not_defined_names"],
                "aliases_deduped": uni["aliases_deduped"],
                "arity_excluded": uni["arity_excluded"],
                "arity_excluded_names": uni["arity_excluded_names"],
                "arity_controlled": uni["arity_controlled"],
                "noncandidate_callables_excluded": len(noncandidate_callables),
                "noncandidate_callable_names": noncandidate_callables,
            },
        })
    except BaseException as exc:
        out.update({"error": "%s: %s" % (type(exc).__name__, exc),
                    "invalid_reason": "child-measurement-failed"})
    print(json.dumps(out))


def spec_rank_detailed(path, props=None, ns="nxk_spec", task_name=None, timeout=30):
    """Rank candidates in a fresh subprocess with a controlled universe.

    LA-977: module import and probes never execute in the caller.  The
    child filters the universe to artifact-defined, alias-deduped functions
    compatible with the task's specified input arity before any probe is
    charged.  Timeout, import failure, child crash, and malformed output
    are invalid measurement evidence surfaced as data; they are not neutral
    pass/fail outcomes.  This is a process/time/state boundary, not a
    privilege sandbox.
    """
    if props is None and task_name:
        props = PROPS[task_name]
    task = _props_task_name(props, task_name)
    spec = {"artifact_path": os.path.abspath(path), "task_name": task,
            "namespace": ns,
            "input_arities": list(SPEC_INPUT_ARITIES.get(task, ())) }
    cmd = [sys.executable, "-c",
           "import sys; sys.path.insert(0, %r); "
           "from scripts.transfer.spec_attack import _child_worker; "
           "_child_worker()" % ROOT]
    try:
        proc = subprocess.run(cmd, input=json.dumps(spec), capture_output=True,
                              text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "status": "invalid", "invalid_reason": "timeout",
                "passing": [], "failing": [], "timeout": True}
    try:
        row = json.loads((proc.stdout or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        row = {"ok": False, "invalid_reason": "child-crash",
               "error": (proc.stderr or "").strip()[-300:]}
    row["child_returncode"] = proc.returncode
    row["status"] = "ok" if row.get("ok") else "invalid"
    row.setdefault("passing", [])
    row.setdefault("failing", [])
    return row


def spec_rank(path, props, ns):
    """Compatibility wrapper returning (passing, failing).

    Invalid measurements fail closed with SpecAttackError rather than
    masquerading as ordinary candidate failure.  Valid measurements return
    the same tuple shape the pre-isolation API returned.
    """
    row = spec_rank_detailed(path, props, ns)
    if row.get("status") != "ok":
        raise SpecAttackError("invalid spec-attack measurement: %s (%s)" % (
            row.get("invalid_reason", "unknown"), row.get("error", "")))
    return list(row["passing"]), list(row["failing"])


if __name__ == "__main__":
    src = (
        "def sumselected(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v\n"
        "    return total\n"
        "\n"
        "def sibling_a(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v * 2\n"
        "    return total\n"
        "\n"
        "def sibling_b(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo < v <= hi:\n"
        "            total += v\n"
        "    return total\n"
        "\n"
        "def sibling_c(values, lo, hi):\n"
        "    total = 1\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v\n"
        "    return total\n"
    )
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "m.py")
        open(p, "w", encoding="utf-8").write(src)
        passing, failing = spec_rank(p, PROPS["sumselected"], "spec_plain")
        print("plain   spec-passing: %d of %d" % (len(passing), len(passing) + len(failing)))
        print("  target present:", "sumselected" in passing)

        from scripts.diversity.generator import generate_variant
        obf = generate_variant(src, 0, {"master_seed": 90210})
        op = os.path.join(td, "o.py")
        open(op, "w", encoding="utf-8").write(obf)
        passing_o, failing_o = spec_rank(op, PROPS["sumselected"], "spec_obf")
        print("obf     spec-passing: %d of %d" % (len(passing_o), len(passing_o) + len(failing_o)))
        print("  target present:", bool(passing_o))
