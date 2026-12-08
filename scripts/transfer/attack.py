"""Attack interface + arms.

An attack is a two-phase procedure:
  develop(build, workdir) -> artifact (JSON-serializable dict)
  apply(artifact, target_build, workdir) -> recovery dict

develop() may use ground truth + tooling on the DEVELOPMENT build to
tune parameters. apply() must use ONLY the frozen artifact on the
target (no re-tuning) — otherwise the experiment measures analyst
skill twice, not transfer.

Arms:
- StaticRecoveryAttack (always available, deterministic): AST-level
  function mapping with A_i-calibrated weights + frozen marker rules,
  semantic confirmation via test vectors in subprocess.
- GhidraAttack (needs pytoc toolchain + headless Ghidra): same post
  script + params on compiled variants; graceful skip with reason.
"""
import ast
import json
import os
import subprocess
import sys
import tempfile
import time

from scripts.transfer import protocol

ARTIFACT_VERSION = "1.0.0"

_RUNNER_SRC = r"""
import importlib.util
import json
import sys

def _norm(v):
    try:
        return json.loads(json.dumps(v))
    except Exception:
        return repr(v)

def main():
    mod_path, vec_path, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
    with open(vec_path, encoding="utf-8") as f:
        vectors = json.load(f)
    spec = importlib.util.spec_from_file_location("_nxk_variant", mod_path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except BaseException as e:
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump({"import_error": "%s: %s" % (type(e).__name__, e)}, f)
        return
    results = []
    for v in vectors:
        fn = getattr(mod, v["func"], None)
        entry = {"func": v["func"], "ok": False}
        if callable(fn):
            try:
                got = fn(*v["args"])
                entry["ok"] = (_norm(got) == v["expected"])
                entry["got"] = _norm(got)
            except Exception as e:
                entry["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
        else:
            entry["error"] = "missing"
        results.append(entry)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"results": results}, f)

main()
"""


def run_vectors(module_path, vectors, timeout=60, name_map=None):
    """Execute vectors against a module file in a subprocess.

    name_map maps ground-truth function names to the candidate names to
    actually call (renamed variants); results are still keyed by the
    ground-truth name. Without a map, GT names are called directly.
    Returns {gt_func: {"ok": bool, ...}}. Never raises (import errors and
    timeouts become per-vector failures).
    """
    nm = name_map or {}
    with tempfile.TemporaryDirectory(prefix="nxk_vec_") as td:
        vec_path = os.path.join(td, "vectors.json")
        out_path = os.path.join(td, "out.json")
        run_path = os.path.join(td, "runner.py")
        with open(vec_path, "w", encoding="utf-8") as f:
            json.dump(vectors, f)
        with open(run_path, "w", encoding="utf-8") as f:
            f.write(_RUNNER_SRC.replace("_nxk_variant", "_nxk_v"))
        # Rewrite vector func names to mapped candidates for the call,
        # keeping GT names as result keys.
        with open(vec_path, encoding="utf-8") as f:
            loaded = json.load(f)
        mapped = [dict(v, func=nm.get(v["func"], v["func"]),
                       _gt=v["func"]) for v in loaded]
        with open(vec_path, "w", encoding="utf-8") as f:
            json.dump(mapped, f)
        try:
            proc = subprocess.run(
                [sys.executable, run_path, module_path, vec_path, out_path],
                capture_output=True, text=True, timeout=timeout,
            )
        except subprocess.TimeoutExpired:
            return {v["func"]: {"ok": False, "error": "timeout"} for v in vectors}
        try:
            with open(out_path, encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            return {v["func"]: {"ok": False, "error": "no-output rc=%s" % proc.returncode}
                    for v in vectors}
        if "import_error" in data:
            return {v["func"]: {"ok": False, "error": data["import_error"]} for v in vectors}
        # Results arrive keyed by called (mapped) name; translate back to
        # ground-truth keys via the inverse map.
        inv = {}
        for v in vectors:
            inv[nm.get(v["func"], v["func"])] = v["func"]
        out = {}
        for r in data.get("results", []):
            out[inv.get(r["func"], r["func"])] = r
        for v in vectors:
            out.setdefault(v["func"], {"func": v["func"], "ok": False,
                                       "error": "no-result"})
        return out


def module_functions(source):
    """All function defs as (identity, node), including methods and nesting.

    LA-910: the pre-fix inventory silently dropped class methods and nested
    implementations.  Identities are qualified AST paths (``Class.method``,
    ``outer.inner``) while ordinary module-level functions retain their
    simple historical names.  Duplicate qualified definitions receive a
    line suffix rather than collapsing into one candidate.  The nodes are
    annotated with ``_nx_transfer_scope``/``_nx_transfer_qualname`` for
    downstream accounting.  This is static extraction only; it does not
    assert that a non-module-local function is directly importable by name.
    """
    tree = ast.parse(source)
    parent = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parent[id(child)] = node

    def qualification(node):
        parts = [node.name]
        cur = node
        while id(cur) in parent:
            cur = parent[id(cur)]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                parts.append(cur.name)
        return ".".join(reversed(parts))

    def scope_of(node):
        cur = node
        while id(cur) in parent:
            cur = parent[id(cur)]
            if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
                return "nested"
            if isinstance(cur, ast.ClassDef):
                return "class"
        return "module"

    out = []
    used = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        qual = qualification(node)
        key = qual
        if key in used:
            key = "%s@L%d" % (qual, node.lineno)
        used.add(key)
        node._nx_transfer_scope = scope_of(node)
        node._nx_transfer_qualname = qual
        out.append((key, node))
    return out


def structural_features(func_node):
    """Cheap structural signature of one function (arity, size, shapes).

    LA-910: parameter-shape information is represented as finite numeric
    features rather than a binary exact-arity gate.  ``positional_min`` and
    ``positional_max`` describe the calling domain so wrappers with a
    compatible wider domain can be compared instead of disappearing behind
    an infinite distance.
    """
    args = func_node.args
    positional = len(getattr(args, "posonlyargs", ())) + len(args.args)
    arity = positional + len(args.kwonlyargs)
    has_var = args.vararg is not None or args.kwarg is not None
    n_stmts = len(func_node.body)
    hist = {}
    n_loops = n_try = n_str = 0
    for node in ast.walk(func_node):
        t = type(node).__name__
        hist[t] = hist.get(t, 0) + 1
        if isinstance(node, (ast.For, ast.While)):
            n_loops += 1
        if isinstance(node, ast.Try):
            n_try += 1
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            n_str += 1
    return {"arity": arity, "has_var": has_var, "n_stmts": n_stmts,
            "positional_min": positional - len(args.defaults),
            "positional_max": (None if args.vararg is not None else positional),
            "default_count": len(args.defaults),
            "kwonly_count": len(args.kwonlyargs),
            "scope": getattr(func_node, "_nx_transfer_scope", "unknown"),
            "qualname": getattr(func_node, "_nx_transfer_qualname", func_node.name),
            "hist": hist, "n_loops": n_loops, "n_try": n_try, "n_str": n_str}


def _positional_domains_overlap(fa, fb):
    """Whether two positional calling domains share at least one arity.

    Legacy synthetic feature dicts in tests may lack the detailed fields;
    for those, exact arity equality is the only overlap evidence.  Real
    structural_features output carries min/max and can recognize wrapper
    domains such as ``*args`` as overlapping the wrapped function's domain.
    """
    amin, amax = fa.get("positional_min"), fa.get("positional_max")
    bmin, bmax = fb.get("positional_min"), fb.get("positional_max")
    if None in (amin, bmin) or "positional_max" not in fa or "positional_max" not in fb:
        return fa.get("arity") == fb.get("arity")
    lo = max(amin, bmin)
    hi = None if amax is None or bmax is None else min(amax, bmax)
    return hi is None or lo <= hi


def _feat_distance(fa, fb, weights):
    """Finite structural distance between two feature signatures.

    LA-910: arity/parameter-shape transformations are penalties, not an
    infinite binary exclusion.  Incompatible calling domains receive a
    large finite penalty (normally still outside MAX_MAP_DISTANCE), while
    overlapping wrapper-style domains receive a smaller shape penalty that
    can be outweighed by strong structural similarity.  This removes the
    systematic blind spot without resurrecting forced recovery: the
    distance threshold remains the honesty gate.
    """
    score = 0.0
    arity_delta = abs(fa["arity"] - fb["arity"])
    if _positional_domains_overlap(fa, fb):
        score += 0.25 * arity_delta
    else:
        score += 4.0 + arity_delta
    score += 0.15 * abs(fa.get("default_count", 0) - fb.get("default_count", 0))
    score += 0.25 * abs(fa.get("kwonly_count", 0) - fb.get("kwonly_count", 0))
    if fa["has_var"] != fb["has_var"]:
        score += weights["var"] * 0.5
    score += weights["stmts"] * abs(fa["n_stmts"] - fb["n_stmts"])
    keys = set(fa["hist"]) | set(fb["hist"])
    score += weights["struct"] * sum(abs(fa["hist"].get(k, 0) - fb["hist"].get(k, 0)) for k in keys)
    score += weights["shape"] * (abs(fa["n_loops"] - fb["n_loops"])
                                  + abs(fa["n_try"] - fb["n_try"])
                                  + abs(fa["n_str"] - fb["n_str"]))
    return score


_WEIGHT_GRID = [
    {"stmts": 1.0, "struct": 0.5, "shape": 1.0, "var": 1.0},
    {"stmts": 2.0, "struct": 1.0, "shape": 1.0, "var": 1.0},
    {"stmts": 1.0, "struct": 1.0, "shape": 2.0, "var": 1.0},
    {"stmts": 0.5, "struct": 2.0, "shape": 1.0, "var": 1.0},
]


# LA-908: maximum normalized feature distance for a mapping to count
# as a candidate recovery.  The pre-fix accepted the NEAREST same-arity
# candidate however distant -- dense generated functions could be
# mapped by elimination and reported as recovered when the structural
# similarity was meaningless.  Distances beyond this threshold are
# honestly UNMAPPED, not falsely recovered.
MAX_MAP_DISTANCE = 1.5


def _greedy_map(candidates, gt_feats, weights, max_distance=MAX_MAP_DISTANCE):
    """Deterministic argmax mapping (tie-break by candidate name).

    LA-908: mappings whose nearest-candidate distance exceeds
    ``max_distance`` are omitted -- an unmapped function is honest
    non-recovery evidence, while a forced poor match was fabricated
    recovery evidence.
    """
    mapping = {}
    used = set()
    for gname in sorted(gt_feats):
        best, best_d = None, float("inf")
        for cname in sorted(candidates):
            if cname in used:
                continue
            d = _feat_distance(candidates[cname], gt_feats[gname], weights)
            if d < best_d:
                best, best_d = cname, d
        if best is not None and best_d < float("inf") and best_d <= max_distance:
            mapping[gname] = best
            used.add(best)
    return mapping


def unmapped_functions(candidates, gt_feats, weights, max_distance=MAX_MAP_DISTANCE):
    """LA-908 companion: ground-truth functions whose nearest candidate
    exceeds the mapping distance threshold -- honest non-recovery
    evidence with distances, for consumers that need the detail."""
    mapping = _greedy_map(candidates, gt_feats, weights, max_distance)
    out = {}
    for gname in sorted(gt_feats):
        if gname in mapping:
            continue
        best, best_d = None, float("inf")
        for cname in sorted(candidates):
            d = _feat_distance(candidates[cname], gt_feats[gname], weights)
            if d < best_d:
                best, best_d = cname, d
        out[gname] = {"nearest": best, "distance": best_d,
                      "reason": "exceeds_max_map_distance"}
    return out



class ArtifactOnlyAttack:
    """An attacker that sees only the emitted artefact.

    The static arm develops against the original source and confirms with
    the target's test vectors: both are evaluator information, so its
    success measures its own oracle. This arm takes neither. develop()
    receives the artefact alone; apply() ranks candidate functions by a
    fixed structural heuristic and returns the ranking, with no semantic
    confirmation, because a real attacker holding only the artefact has
    nothing to confirm against.

    The evaluator scores the ranking against ground truth afterwards. The
    attacker never touches that ground truth: the guard test asserts no
    read of `ground_truth` or `vectors` occurs in this class.
    """

    arm = "artifact_only"
    version = "1.0.0"

    # Fixed weights: chosen once, not tuned on any build.
    WEIGHTS = {"arity": 0.35, "size": 0.25, "strs": 0.20, "loops": 0.20}

    def develop(self, build, workdir):
        """Learn nothing from labels; record what the artefact reveals."""
        t0 = time.monotonic()
        with open(build["path"], encoding="utf-8") as f:
            src = f.read()
        tree = ast.parse(src)
        funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
        return {
            "arm": self.arm,
            "version": self.version,
            "weights": dict(self.WEIGHTS),
            "n_functions": len(funcs),
            "developed_from": os.path.basename(build["path"]),
            "develop_time_s": round(time.monotonic() - t0, 3),
        }

    def apply(self, artifact, target, workdir):
        """Rank target candidates; the evaluator checks the ranking."""
        t0 = time.monotonic()
        with open(target["path"], encoding="utf-8") as f:
            src = f.read()
        feats = {n: structural_features(nd)
                 for n, nd in module_functions(src) if n != "_demo"}
        w = artifact["weights"]
        scored = []
        for name, f in feats.items():
            s = (w["arity"] * f.get("arity", 0)
                 + w["size"] * f.get("n_stmts", 0)
                 + w["strs"] * f.get("n_str", 0)
                 + w["loops"] * f.get("n_loops", 0))
            scored.append((s, name))
        ranked = [n for _, n in sorted(scored, key=lambda t: (-t[0], t[1]))]
        return {
            "arm": self.arm,
            "ranking": ranked,
            "n_candidates": len(ranked),
            "apply_time_s": round(time.monotonic() - t0, 3),
            "budget": {"cpu_s": round(time.monotonic() - t0, 3),
                       "executions": 0},
        }


class StaticRecoveryAttack:
    """Deterministic static attack arm (the primary runnable arm).

    develop(): extract candidate functions from the development build,
    calibrate structural weights by grid search against ground truth,
    record marker rules (string-blob shapes, wrapper shapes). All tuned
    values frozen into the artifact.
    apply(): map target candidates with FROZEN weights, confirm by
    executing ground-truth vectors in a subprocess.
    """
    arm = protocol.ATTACK_STATIC

    def develop(self, build, workdir, original_source):
        t0 = time.monotonic()
        with open(build["path"], encoding="utf-8") as f:
            src = f.read()
        cands = {n: structural_features(nd) for n, nd in module_functions(src)
                 if n != "_demo"}
        # Ground-truth STRUCTURAL features come from the ORIGINAL program
        # (legitimate frozen analyst knowledge: the evaluator knows the
        # corpus program; what is tuned on A_i and frozen is the WEIGHTS
        # and marker rules, never re-tuned per target).
        gt_feats = {}
        for n, nd in module_functions(original_source):
            if n == "_demo":
                continue
            gt_feats[n] = structural_features(nd)
        # Calibrate: grid-search weights maximizing correct arity matches
        # refined by vector confirmation on the DEVELOPMENT build only.
        best_w, best_hit = _WEIGHT_GRID[0], -1
        # LA-907: calibrate on the calibration half only -- using every
        # vector here and again at confirmation was the circularity.
        calib_only = dict(build)
        calib_only["vectors"] = list(build.get("vectors", []))[::2]
        for w in _WEIGHT_GRID:
            mapping = _greedy_map(cands, gt_feats, w)
            hit = self._confirmed_count(calib_only, mapping)
            if hit > best_hit:
                best_w, best_hit = w, hit
        markers = self._extract_markers(src)
        # LA-906/907: freeze everything apply() needs into the artifact.
        # Test vectors are split -- a CALIBRATION subset may legitimately
        # tune weights, but confirmation must use the disjoint HOLDOUT or
        # resistance is circularly measured against the calibration target.
        all_vecs = list(build.get("vectors", []))
        calib_vecs = all_vecs[::2]
        holdout_vecs = all_vecs[1::2]
        gt = build.get("ground_truth", {})
        return {"arm": self.arm, "version": ARTIFACT_VERSION,
                "weights": best_w, "markers": markers,
                "gt_names": sorted(gt_feats), "gt_feats": gt_feats,
                "frozen_vectors": holdout_vecs,
                "frozen_constants": list(gt.get("constants", [])),
                "vector_split": {"calibration": len(calib_vecs),
                                 "holdout": len(holdout_vecs),
                                 "basis": "holdout disjoint from calibration -- LA-907"},
                "developed_from": os.path.basename(build["path"]),
                "develop_time_s": round(time.monotonic() - t0, 3)}

    def _confirmed_count(self, build, mapping):
        vecs = [v for v in build["vectors"] if v["func"] in mapping]
        if not vecs:
            return 0
        res = run_vectors(build["path"], vecs, name_map=mapping)
        return sum(1 for v in vecs if res.get(v["func"], {}).get("ok"))

    def _extract_markers(self, src):
        tree = ast.parse(src)
        hexblobs = str_consts = wrappers = 0
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                s = node.value
                str_consts += 1
                if len(s) >= 16 and all(c in "0123456789abcdefABCDEF" for c in s):
                    hexblobs += 1
            if isinstance(node, ast.FunctionDef) and len(node.body) == 1:
                b = node.body[0]
                if isinstance(b, ast.Return) and isinstance(b.value, ast.Call):
                    wrappers += 1
        return {"hex_blobs": hexblobs, "str_consts": str_consts, "wrappers": wrappers}

    def apply(self, artifact, target, workdir):
        t0 = time.monotonic()
        with open(target["path"], encoding="utf-8") as f:
            src = f.read()
        cands = {n: structural_features(nd) for n, nd in module_functions(src)
                 if n != "_demo"}
        # LA-906: apply() uses ONLY the frozen artifact.  Reading
        # target["ground_truth"]/target["vectors"] meant the attack
        # re-read evaluator knowledge at measurement time -- violating
        # the artifact-only transfer threat model.  Everything needed
        # was frozen at develop() time.
        gt_feats = artifact.get("gt_feats")
        if not gt_feats:
            return {"arm": self.arm, "error": "artifact predates LA-906 "
                    "freezing -- cannot apply artifact-only",
                    "recovered": {}, "apply_time_s": 0.0}
        mapping = _greedy_map(cands, gt_feats, artifact["weights"])
        frozen_vecs = artifact.get("frozen_vectors", [])
        vecs = [v for v in frozen_vecs if v["func"] in mapping]
        res = run_vectors(target["path"], vecs, name_map=mapping) if vecs else {}
        per_func = {}
        for name in artifact.get("gt_names", sorted(gt_feats)):
            fv = [v for v in frozen_vecs if v["func"] == name]
            got = [res.get(v["func"], {}).get("ok") for v in fv]
            per_func[name] = {"candidate": mapping.get(name),
                              "passed": sum(1 for g in got if g),
                              "total": len(fv)}
        consts = list(artifact.get("frozen_constants", []))
        # LA-909: the pre-fix counted a constant "recovered" when its
        # string or repr() occurred ANYWHERE in the raw source --
        # comments, unrelated data, substrings of larger tokens, and
        # dead code all counted, while encoded/concatenated constants
        # were missed.  Recovery is now AST-verified: only constants
        # present as real literal values in the parsed code count.
        try:
            tree = ast.parse(src)
        except (SyntaxError, ValueError):
            tree = None
        literal_values = set()
        if tree is not None:
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant):
                    literal_values.add(node.value)
                    literal_values.add(repr(node.value))
        found = []
        for c in consts:
            if c in literal_values or repr(c) in literal_values:
                found.append(c)
        return {"status": "ok",
                "mapping": {k: v["candidate"] for k, v in per_func.items()},
                "per_func": per_func,
                "constants_found": found,
                "constants_total": len(consts),
                "attack_time_s": round(time.monotonic() - t0, 3)}


class GhidraAttack:
    """Ghidra transfer arm (primary per protocol where toolchain allows).

    develop(): compile the development build via pytoc, run headless
    Ghidra with the frozen post-script, record baseline detections.
    apply(): compile the target, run the IDENTICAL script + params.
    Recovery here is boundary/count-based (native names are Cython-
    mangled): detected-function count vs ground-truth count, plus
    name-overlap where available. Weaker than the static arm's
    semantic mapping — documented, not hidden.
    Skips gracefully with reason when toolchain/Ghidra are absent.

    Script mechanism amendment (2026-09-29, arm-completion, no freeze
    impact: freeze hashes cover pass sets + corpus configs, not this
    file; transfer definition/endpoints/stats untouched): headless
    Ghidra runs Python post-scripts only with PyGhidra initialized,
    which stock analyzeHeadless does not do ("Python is not available").
    develop() therefore tries the frozen Python script first and falls
    back to POST_SCRIPT_JAVA (same query, same NXK_GHIDRA_JSON
    contract, Java GhidraScript via -scriptPath). The artifact records
    script_kind + script text; apply() honors it, so develop/apply
    always use the identical mechanism within a pair.
    """
    arm = protocol.ATTACK_GHIDRA

    POST_SCRIPT = (
        "from ghidra.program.model.listing import FunctionManager\n"
        "fm = currentProgram.getFunctionManager()\n"
        "fns = fm.getFunctions(True)\n"
        "names = []\n"
        "count = 0\n"
        "it = fns.iterator()\n"
        "while it.hasNext():\n"
        "    f = it.next()\n"
        "    names.append(str(f.getName()))\n"
        "    count += 1\n"
        "print('NXK_GHIDRA_JSON:' + __import__('json').dumps("
        "{'count': count, 'names': names}))\n"
    )

    # Same query as POST_SCRIPT, as a Java GhidraScript (runs under
    # stock analyzeHeadless without PyGhidra). Staged as NxkPost.java
    # and invoked via -scriptPath <dir> -postScript NxkPost.java.
    # Contract identical: one NXK_GHIDRA_JSON line with count + names.
    POST_SCRIPT_JAVA = (
        "import ghidra.app.script.GhidraScript;\n"
        "import ghidra.program.model.listing.Function;\n"
        "import ghidra.program.model.listing.FunctionIterator;\n"
        "import java.util.ArrayList;\n"
        "import java.util.List;\n"
        "\n"
        "public class NxkPost extends GhidraScript {\n"
        "    @Override\n"
        "    public void run() throws Exception {\n"
        "        FunctionIterator fns =\n"
        "            currentProgram.getFunctionManager().getFunctions(true);\n"
        "        List<String> names = new ArrayList<String>();\n"
        "        int count = 0;\n"
        "        while (fns.hasNext()) {\n"
        "            Function f = fns.next();\n"
        "            names.add(f.getName());\n"
        "            count++;\n"
        "        }\n"
        "        StringBuilder sb = new StringBuilder();\n"
        "        sb.append(\"NXK_GHIDRA_JSON:{\\\"count\\\": \").append(count)\n"
        "          .append(\", \\\"names\\\": [\");\n"
        "        for (int i = 0; i < names.size(); i++) {\n"
        "            if (i > 0) sb.append(\", \");\n"
        "            sb.append(\"\\\"\").append(names.get(i).replace(\"\\\\\", \"\\\\\\\\\")\n"
        "                .replace(\"\\\"\", \"\\\\\\\"\")).append(\"\\\"\");\n"
        "        }\n"
        "        sb.append(\"]}\");\n"
        "        println(sb.toString());\n"
        "    }\n"
        "}\n"
    )
    JAVA_SCRIPT_NAME = "NxkPost.java"

    def _compile(self, build, workdir):
        try:
            from scripts.stages.stage_pytoc import cythonize_obfuscated
        except Exception as e:
            return None, "pytoc-unavailable: %s" % e
        out = os.path.join(workdir, os.path.basename(build["path"]) + ".so")
        try:
            so, msg = cythonize_obfuscated(build["path"], out)
        except Exception as e:
            return None, "compile-failed: %s" % e
        if not so:
            return None, "compile-skipped: %s" % msg
        return so, "ok"

    def _ghidra_headless(self):
        cands = [os.environ.get("GHIDRA_HOME", ""),
                 os.environ.get("GHIDRA_INSTALL_DIR", ""),
                 "/opt/ghidra", "/usr/local/ghidra",
                 os.path.expanduser("~/ghidra")]
        for c in cands:
            if not c:
                continue
            ah = os.path.join(c, "support", "analyzeHeadless")
            if os.path.isfile(ah):
                return ah
        # LA-1466: installations visible on PATH were invisible to the
        # arm -- a host with a perfectly good Ghidra (e.g. ghidraRun on
        # PATH, or analyzeHeadless directly) reported "ghidra-not-found"
        # and the arm skipped on real analysis-capable machines. Resolve
        # both the analyzeHeadless script and the ghidra/ghidraRun
        # launchers through PATH before declaring absence.
        import shutil
        direct = shutil.which("analyzeHeadless")
        if direct and os.path.isfile(direct):
            return direct
        for launcher in ("ghidra", "ghidraRun"):
            run = shutil.which(launcher)
            if not run:
                continue
            real = os.path.realpath(run)
            ah = os.path.join(os.path.dirname(real), "support", "analyzeHeadless")
            if os.path.isfile(ah):
                return ah
        return None

    @staticmethod
    def _parse(out, rc):
        i = out.find("NXK_GHIDRA_JSON:")
        if i < 0:
            if "PyGhidra" in out or "Python is not available" in out:
                return None, "python-unavailable"
            return None, "no-output rc=%s" % rc
        try:
            # raw_decode: accept the first complete object even if the
            # console appends trailing data after long lines.
            obj, _ = json.JSONDecoder().raw_decode(
                out[i + len("NXK_GHIDRA_JSON:"):].lstrip())
            return obj, "ok"
        except Exception as e:
            return None, "parse-failed: %s" % e

    def _run(self, so_path, workdir, script_text):
        ah = self._ghidra_headless()
        if not ah:
            return None, "ghidra-not-found"
        proj = tempfile.mkdtemp(prefix="nxk_ghidra_", dir=workdir)
        sp = os.path.join(proj, "post.py")
        with open(sp, "w", encoding="utf-8") as f:
            f.write(script_text)
        try:
            proc = subprocess.run(
                [ah, proj, "NXK", "-import", so_path,
                 "-postScript", sp, "-deleteProject"],
                capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return None, "ghidra-timeout"
        return self._parse(proc.stdout + proc.stderr, proc.returncode)

    def _run_java(self, so_path, workdir, script_text):
        ah = self._ghidra_headless()
        if not ah:
            return None, "ghidra-not-found"
        proj = tempfile.mkdtemp(prefix="nxk_ghidra_", dir=workdir)
        sp = os.path.join(proj, self.JAVA_SCRIPT_NAME)
        with open(sp, "w", encoding="utf-8") as f:
            f.write(script_text)
        try:
            proc = subprocess.run(
                [ah, proj, "NXK", "-import", so_path,
                 "-scriptPath", proj,
                 "-postScript", self.JAVA_SCRIPT_NAME, "-deleteProject"],
                capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return None, "ghidra-timeout"
        return self._parse(proc.stdout + proc.stderr, proc.returncode)

    def _run_develop(self, so_path, workdir):
        """Python first (frozen default); Java fallback only on the
        PyGhidra-unavailable signal. Returns (data, reason, kind)."""
        data, reason = self._run(so_path, workdir, self.POST_SCRIPT)
        if data:
            return data, reason, "python"
        if reason == "python-unavailable":
            data_j, reason_j = self._run_java(
                so_path, workdir, self.POST_SCRIPT_JAVA)
            if data_j:
                return data_j, reason_j, "java"
            return None, "java-" + reason_j, "java"
        return None, reason, "python"

    def develop(self, build, workdir):
        so, msg = self._compile(build, workdir)
        if not so:
            return {"arm": self.arm, "version": ARTIFACT_VERSION,
                    "status": "skipped", "reason": msg}
        data, msg2, kind = self._run_develop(so, workdir)
        if not data:
            return {"arm": self.arm, "version": ARTIFACT_VERSION,
                    "status": "skipped", "reason": msg2,
                    "script_kind": kind}
        script = self.POST_SCRIPT if kind == "python" else self.POST_SCRIPT_JAVA
        return {"arm": self.arm, "version": ARTIFACT_VERSION,
                "status": "ok", "script": script, "script_kind": kind,
                "baseline_count": data.get("count", 0),
                "ghidra_home": self._ghidra_headless()}

    def apply(self, artifact, target, workdir):
        if artifact.get("status") == "skipped":
            return {"status": "skipped", "reason": artifact.get("reason")}
        so, msg = self._compile(target, workdir)
        if not so:
            return {"status": "skipped", "reason": msg}
        t0 = time.monotonic()
        kind = artifact.get("script_kind", "python")
        if kind == "java":
            data, msg2 = self._run_java(so, workdir, artifact["script"])
        else:
            data, msg2 = self._run(so, workdir, artifact["script"])
        if not data:
            return {"status": "skipped", "reason": msg2}
        # LA-906: artifact-only -- the frozen artifact carries the
        # ground-truth function count; reading it from the target at
        # measurement time violates the transfer threat model.
        gt_n = len(artifact.get("gt_names", [])) or len(
            artifact.get("gt_feats", {}))
        names = set(data.get("names", []))
        # LA-906: frozen artifact names, never target ground truth.
        gt_names = set(artifact.get("gt_names", [])) or set(artifact.get("gt_feats", {}))
        overlap = len(names & gt_names)
        return {"status": "ok", "detected": data.get("count", 0),
                "gt_total": gt_n, "name_overlap": overlap,
                "attack_time_s": round(time.monotonic() - t0, 3)}
