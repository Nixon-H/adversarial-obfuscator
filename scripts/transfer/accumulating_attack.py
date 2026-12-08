"""An accumulating attacker: state persists across builds.

The retraction (`retraction-cost-curve.md`) established that the previous
endpoint was vacuous because the attacker was memoryless in k: `develop()`
took one build, nothing was carried forward, and a frozen property set applied
N times must cost the same N times.

This attacker carries state. After each build it records what it learned --
which transforms appear to have fired, and which candidate properties
discriminated -- and it applies that state to the NEXT build. Cost at build
k+1 is therefore a function of k, and the curve can rise, fall or stay flat.

The state is the attacker's own observations. It never contains evaluator
information: no ground truth, no test vectors, no original source. What is
accumulated is what any analyst would keep in a notebook.

Two questions the design can answer:

  1. Does accumulated knowledge make the next build cheaper? (utilisation)
  2. Does the accumulated state transfer at all, or is every build a
     cold start wearing a warm label? (transfer)
"""

import ast
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.transfer.attack import module_functions  # noqa: E402,F401


class AccumulatingAttack:
    """An attacker whose cost on build k depends on what it saw in 0..k-1."""

    def __init__(self, reset_ordering_each_build=False):
        # reset_ordering_each_build=True re-learns the property ranking within
        # each build instead of carrying it forward. It is the control for the
        # claim that the degradation comes from a stale ranking.
        self.reset_ordering_each_build = reset_ordering_each_build
        self.state = {
            "builds_seen": 0,
            "fingerprints": [],     # per-build transform traces it inferred
            "useful_props": [],     # property shapes that discriminated before
            "candidates_seen": 0,
        }

    # ---- observation -------------------------------------------------
    def _fingerprint(self, src):
        """Crude AST transform fingerprint: shapes that survive renaming.

        LA-975: lexical substring counts measured comments, string data,
        and formatting as though they were program structure.  Control-flow
        markers are now parsed AST nodes.  String constants are still
        observable payload data (so long hex-like constants can count as
        blobs), but their text never counts as an ``if``, loop, or handler.
        Unparseable source is explicit invalid evidence rather than a
        plausible all-zero fingerprint.
        """
        marks = {"opaque_if": 0, "loops": 0, "try": 0,
                 "hexblobs": 0, "underscore_names": 0,
                 "parse_error": 0,
                 "basis": "ast_structure_not_lexical_substrings"}
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            marks["parse_error"] = 1
            marks["basis"] = "invalid_unparseable_source"
            return marks
        for node in ast.walk(tree):
            if isinstance(node, ast.If):
                marks["opaque_if"] += 1
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                marks["loops"] += 1
            elif isinstance(node, ast.Try):
                marks["try"] += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.startswith("_"):
                    marks["underscore_names"] += 1
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                text = node.value
                if len(text) >= 32 and all(c in "0123456789abcdefABCDEF"
                                           for c in text):
                    marks["hexblobs"] += 1
        return marks

    def observe(self, path):
        """Learn from one build without scoring it."""
        t0 = time.monotonic()
        with open(path, encoding="utf-8") as f:
            src = f.read()
        fp = self._fingerprint(src)
        self.state["fingerprints"].append(fp)
        self.state["builds_seen"] += 1
        n_funcs = len(module_functions(src))
        self.state["candidates_seen"] += n_funcs
        return {
            "builds_seen": self.state["builds_seen"],
            "cpu_s": round(time.monotonic() - t0, 4),
            "n_functions": n_funcs,
        }

    # ---- application -------------------------------------------------
    def predict_family(self):
        """From accumulated fingerprints, guess which family the next build is."""
        if not self.state["fingerprints"]:
            return "unknown"
        last = self.state["fingerprints"][-1]
        # a build with many `if` blocks and few loops looks flattening-heavy
        if last["opaque_if"] > 2 * max(1, last["loops"]):
            return "opaque_heavy"
        return "loop_heavy"

    def _active_props(self, props):
        """Props worth running given what earlier builds taught us.

        A property that has never eliminated any candidate carries no
        information and is skipped. This is the mechanism by which cost can
        fall with k: the state decides what the next build needs, instead of
        re-running everything.
        """
        if not self.state["useful_props"]:
            return list(range(len(props))), len(props)
        active = [i for i, _ in enumerate(props)
                  if i in self.state["useful_props"] or not self.state["useful_props"]]
        return active, len(props) - len(active)

    def apply(self, path, props, input_arities=None):
        """Score a build, ordered by learned property power, with early stop.

        The accumulated state ranks properties by how many candidates they
        eliminated on earlier builds. Running the strongest first means the
        next build usually needs fewer probes than the first one did -- which
        is the mechanism the retracted endpoint lacked.
        """
        t0 = time.monotonic()
        with open(path, encoding="utf-8") as f:
            src = f.read()
        tree_mod = {}
        exec(compile(src, path, "exec"), tree_mod)
        return self.apply_namespace(tree_mod, src, props,
                                    input_arities=input_arities, _started=t0)

    def apply_namespace(self, tree_mod, src, props, input_arities=None,
                        _started=None):
        """Probe one already-executed artifact namespace.

        LA-989/994: the candidate universe is the SHARED construction in
        scripts.transfer.candidate_universe -- artifact-defined functions,
        alias-deduped, and (when input_arities is given) filtered to the
        spec-compatible calling convention.  Evaluator and attacker probe
        the same universe, and probe counts measure spec-plausible
        discrimination work rather than namespace accidents.  The universe
        accounting is surfaced in the result either way.
        """
        t0 = time.monotonic() if _started is None else _started
        from scripts.transfer.candidate_universe import enumerate_universe
        uni = enumerate_universe(src, tree_mod,
                                 input_arities=input_arities or ())
        funcs = uni["candidates"]
        excluded_candidates = sorted(
            set(uni["excluded_not_defined_names"]) | set(uni["arity_excluded_names"]))

        power = [] if self.reset_ordering_each_build else self.state.get("prop_power", [])
        order = sorted(range(len(props)),
                       key=lambda i: -(power[i] if i < len(power) else 0))
        # LA-973: the advertised skip mechanism genuinely wired -- once
        # evidence exists, properties that have never eliminated any
        # candidate on earlier builds are dead weight and skipped.
        if any(power):
            useful = {i for i, p in enumerate(power) if p > 0}
            self.state["useful_props"] = sorted(useful)
            order = [i for i in order if i in useful or i >= len(power)]
        # keep the naturally strongest property last as a confirmation step
        remaining = list(funcs.items())
        probes = 0
        for i in order:
            if len(remaining) <= 1:
                break
            kept = []
            for name, fn in remaining:
                probes += 1
                try:
                    ok = bool(props[i](fn))
                except Exception:
                    ok = False
                if ok:
                    kept.append((name, fn))
            # credit the property for what it eliminated
            eliminated = len(remaining) - len(kept)
            while len(power) <= i:
                power.append(0)
            power[i] += eliminated
            # LA-972: remaining must update even when kept is empty --
            # a property that eliminates every candidate is decisive
            # evidence, and the old guard let eliminated candidates
            # falsely survive as 'passing'.
            remaining = kept
        self.state["prop_power"] = power

        cpu = round(time.monotonic() - t0, 4)
        return {"passing": [n for n, _ in remaining], "cpu_s": cpu,
                "family_guess": self.predict_family(), "probes": probes,
                "candidate_universe": {
                    "defined_in_artifact": uni["defined_in_artifact"],
                    "candidates_probed": uni["candidates_count"],
                    "excluded_imported_or_aliased": len(excluded_candidates),
                    "excluded_names": excluded_candidates[:10],
                    "arity_controlled": uni["arity_controlled"],
                    "arity_excluded": uni["arity_excluded"],
                    "aliases_deduped": uni["aliases_deduped"],
                }}


# --------------------------------------------------------------------------
# LA-974: isolated execution -- artefacts never run in the attacker process
# --------------------------------------------------------------------------
def _child_worker():
    """Child-side attack execution: read spec on stdin, write JSON on stdout.

    The spec carries the artifact path, an importable property reference
    (module path + task key), and the attacker's serialized state.  The
    artifact executes ONLY here, in a short-lived subprocess, so hostile
    or broken artifacts cannot contaminate, hang indefinitely, or crash
    the measurement process.
    """
    import json as _json
    import sys as _sys
    spec = _json.loads(_sys.stdin.read())
    import importlib.util as _ilu
    mspec = _ilu.spec_from_file_location("nxk_taskmod", spec["task_module"])
    mod = _ilu.module_from_spec(mspec)
    mspec.loader.exec_module(mod)
    if spec.get("blind_props_count"):
        props = [(lambda f: True) for _ in range(spec["blind_props_count"])]
    else:
        table = getattr(mod, spec["table_name"])
        props = table[spec["task_name"]]["props"]
    atk = AccumulatingAttack()
    atk.state.update(spec.get("state") or {})
    result = atk.apply(spec["artifact_path"], props)
    result["state"] = atk.state
    _sys.stdout.write(_json.dumps(result))
    _sys.stdout.write("\n")


def apply_isolated(attack, path, task_module, table_name, task_name,
                   timeout=120):
    """Run one attack measurement in a subprocess; update attacker's state.

    LA-974: the artifact executes in the child, never in the attacker
    process -- this is the sandbox the pre-fix lacked.  The subprocess
    boundary also bounds execution: a hanging artifact hits ``timeout``
    and the parent survives with an honest error rather than hanging.
    State is plain data and round-trips, so the accumulating learning
    mechanism is preserved across isolation.
    """
    import json as _json
    import subprocess as _sp
    spec = {"artifact_path": os.path.abspath(path),
            "task_module": os.path.abspath(task_module) if task_module else "",
            "table_name": table_name,
            "task_name": task_name,
            "state": attack.state}
    if isinstance(task_name, dict):
        spec.update(task_name)  # {"blind_props_count": N} extension path
    cmd = [sys.executable,
           "-c", "from scripts.transfer.accumulating_attack import _child_worker; _child_worker()"]
    proc = _sp.run(cmd, input=_json.dumps(spec), capture_output=True,
                   text=True, timeout=timeout)
    if proc.returncode != 0:
        raise RuntimeError("isolated attack failed: %s"
                           % proc.stderr.strip()[:200])
    out = _json.loads(proc.stdout.strip())
    attack.state.clear()
    attack.state.update(out.pop("state", {}))
    return out
