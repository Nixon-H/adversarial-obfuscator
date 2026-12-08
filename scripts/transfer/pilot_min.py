"""Minimal calibration pilot: does the oracle-free attacker rank at all?

STATUS (2026-10-30): runs. The attacker ranks 3/3 top-1 on both the
unprotected and the obfuscated artefacts.

Reaching that number required fixing FOUR harness defects, each of which
produced a plausible-looking result first: an underscore filter that
excluded every renamed candidate; a first-callable reference pick that
chose the wrong function; a name-based scoring path; and -- the one that
survived three fixes -- passing the PLAIN path to the obfuscated scoring
call, so it loaded unrenamed functions against renamed candidates and
could never match. Every one of those defects made the protection look
better than it is.

n is three fixtures with two unrelated decoys: this is a calibration run,
not evidence about the corpus. The result is that structural ranking
survives this obfuscation at this size, which is a negative result for the
protection and the reason the real study needs harder candidates.


This is not the study. It is the Phase-2 calibration step, cut to what one
session can run honestly: a handful of real functions, an unprotected
baseline and one obfuscated build, ranked by the artifact-only attacker and
scored by the evaluator.

It answers three questions the protocol needs answered before a confirmatory
run:

  1. Does the artifact-only attacker rank the target above chance on an
     UNPROTECTED artefact?  If not, the attacker is too weak and no
     protection result from it would mean anything (gate G5).
  2. How far does that ranking fall on an obfuscated artefact?  A drop is
     the only thing that could justify a larger study.
  3. How long does a build and a ranking take?  That is the cost model the
     plan is missing.

Scoring uses ground truth, and only the scoring does: the attacker never
sees it. That separation is the whole point of the previous round's guard.
"""

import json
import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from scripts.diversity.generator import generate_variant  # noqa: E402
from scripts.transfer.attack import ArtifactOnlyAttack  # noqa: E402
from scripts.transfer.candidate_universe import mutate_eval_inputs  # noqa: E402

FIXTURES = {
    "accumulate": (
        "def accumulate(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v * 2 + 1\n"
        "    return total\n"
    ),
    "count_words": (
        "def count_words(text):\n"
        "    seen = {}\n"
        "    for w in text.split():\n"
        "        seen[w] = seen.get(w, 0) + 1\n"
        "    return seen\n"
    ),
    "clamp": (
        "def clamp(x, lo, hi):\n"
        "    if x < lo:\n"
        "        return lo\n"
        "    if x > hi:\n"
        "        return hi\n"
        "    return x\n"
    ),
}

# A second, unrelated function in each fixture so ranking is not trivial.
DECOYS = (
    "def helper_alpha(a, b, c):\n"
    "    return (a + b) * c\n"
    "\n"
    "def helper_beta(items):\n"
    "    return [i for i in items if i]\n"
)


INPUTS = {
    "accumulate": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1)],
    "count_words": [("a b a",), ("",), ("x",)],
    "clamp": [(5, 0, 3), (-1, 0, 3), (2, 0, 3)],
}


# Hard fixtures: the target sits among SIBLING functions with the same arity
# and near-identical shape. This is the condition the pilot's own document
# said was missing -- unrelated decoys are trivially separable, siblings are
# not, and siblings are what real modules contain.
FIXTURES_HARD = {
    "sumselected": (
        "def sumselected(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v\n"
        "    return total\n"
    ),
    "sibling_a": (
        "def sibling_a(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v * 2\n"
        "    return total\n"
    ),
    "sibling_b": (
        "def sibling_b(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo < v <= hi:\n"
        "            total += v\n"
        "    return total\n"
    ),
    "sibling_c": (
        "def sibling_c(values, lo, hi):\n"
        "    total = 1\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v\n"
        "    return total\n"
    ),
    "sibling_d": (
        "def sibling_d(values, lo, hi):\n"
        "    out = []\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            out.append(v)\n"
        "    return out\n"
    ),
}

INPUTS_HARD = {
    # LA-981: every sibling is a scored target in turn.  The inputs are
    # intentionally shape-compatible across the family; the reference
    # function's own behavior defines the expected outcomes for that row.
    "sumselected": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1), ([5], 0, 5)],
    "sibling_a": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1), ([5], 0, 5)],
    "sibling_b": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1), ([5], 0, 5)],
    "sibling_c": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1), ([5], 0, 5)],
    "sibling_d": [([1, 2, 3, 4, 5], 2, 5), ([0, 10], 0, 1), ([5], 0, 5)],
}

def _rank(attack, path):
    """Rank once with guaranteed scratch cleanup (LA-980)."""
    with tempfile.TemporaryDirectory(prefix="nxk_rank_dev_") as devdir:
        art = attack.develop({"path": path}, devdir)
        with tempfile.TemporaryDirectory(prefix="nxk_rank_app_") as appdir:
            out = attack.apply(art, {"path": path}, appdir)
    return out["ranking"]


def _outcome(fn, args):
    """Behavioral outcome including exception type, never exception identity."""
    try:
        return ("value", fn(*args))
    except Exception as exc:
        return ("raise", type(exc).__name__)


def _same_outcome(a, b):
    if a[0] != b[0]:
        return False
    if a[0] == "raise":
        return a[1] == b[1]
    try:
        return a[1] == b[1]
    except Exception:
        return False


def _behavioural_evidence(artefact_path, original_fn, target_name, candidates, inputs):
    """Finite pointwise behavioral evidence for candidate identity.

    LA-979: a two/three-case exact match is not functional identity.  The
    evaluator now strengthens the probe set with deterministic boundary
    mutants and reports coverage, per-candidate pass counts, ties, and a
    machine-readable evidence boundary.  Even a unique survivor is only
    ``unique_unrefuted`` under these finite inputs; no statistical identity
    probability exists without a specified input distribution, so the
    confidence field is explicitly null rather than an invented certainty.
    """
    import importlib.util

    def load(path, ns):
        spec = importlib.util.spec_from_file_location(ns, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    base_inputs = [tuple(a) for a in inputs]
    supplementary = [tuple(a) for a in mutate_eval_inputs(base_inputs, cap=24)
                     if tuple(a) not in base_inputs]
    all_inputs = base_inputs + supplementary
    ref_mod = load(original_fn, "nxk_ref_%d" % abs(hash(original_fn)))
    ref = getattr(ref_mod, target_name)
    expected = [_outcome(ref, a) for a in all_inputs]

    tgt_mod = load(artefact_path, "nxk_tgt_%d" % abs(hash(artefact_path)))
    per_candidate = {}
    hits = []
    for name in candidates:
        fn = getattr(tgt_mod, name, None)
        if not callable(fn):
            per_candidate[name] = {"matched": 0, "total": len(all_inputs),
                                   "status": "not-callable"}
            continue
        outcomes = [_outcome(fn, a) for a in all_inputs]
        matches = [_same_outcome(got, exp) for got, exp in zip(outcomes, expected)]
        matched = sum(1 for m in matches if m)
        per_candidate[name] = {"matched": matched, "total": len(all_inputs),
                               "pass_fraction": matched / len(all_inputs),
                               "status": "probed"}
        if matched == len(all_inputs):
            hits.append(name)

    positions_covered = len({pos for args in all_inputs for pos in range(len(args))})
    types_covered = sorted({type(v).__name__ for args in all_inputs for v in args})
    return {
        "unrefuted_candidates": hits,
        "unique_unrefuted": len(hits) == 1,
        "functional_identity_established": False,
        "identity_evidence": "finite-pointwise-outcome-equality-not-functional-identity",
        "per_candidate": per_candidate,
        "coverage": {
            "base_cases": len(base_inputs),
            "supplementary_boundary_cases": len(supplementary),
            "total_cases": len(all_inputs),
            "argument_positions_covered": positions_covered,
            "input_types_covered": types_covered,
        },
        "confidence": {
            "statistical_identity_probability": None,
            "basis": ("not defined without a specified input distribution; "
                      "coverage and pass counts are the honest finite-evidence measures"),
        },
    }


def _behavioural_match(artefact_path, original_fn, target_name, candidates, inputs):
    """Compatibility wrapper: candidates unrefuted by the finite evidence."""
    return _behavioural_evidence(
        artefact_path, original_fn, target_name, candidates, inputs)["unrefuted_candidates"]


def _topk_behaviour(ranking, hits, k):
    for i, name in enumerate(ranking[:k]):
        if name in hits:
            return i + 1
    return None


def _timing_stats(samples):
    """Summary statistics for repeated noisy wall-clock measurements."""
    vals = [float(x) for x in samples]
    if not vals:
        return {"count": 0, "mean_s": None, "best_s": None, "worst_s": None,
                "samples_s": []}
    return {"count": len(vals), "mean_s": round(sum(vals) / len(vals), 4),
            "best_s": round(min(vals), 4), "worst_s": round(max(vals), 4),
            "samples_s": [round(x, 4) for x in vals]}


def _evidence_summary(ev):
    """Compact row-safe form of finite behavioral evidence."""
    return {k: ev[k] for k in (
        "unrefuted_candidates", "unique_unrefuted",
        "functional_identity_established", "identity_evidence",
        "coverage", "confidence", "per_candidate")}


def run(hard=False, timing_repeats=3):
    attack = ArtifactOnlyAttack()
    fixtures = FIXTURES_HARD if hard else FIXTURES
    inputs_map = INPUTS_HARD if hard else INPUTS
    rows = []
    # Only functions present in the inputs map are TARGETS; the rest are
    # decoys/siblings. Iterating over every fixture made sibling fixtures
    # raise KeyError.
    for name in [k for k in fixtures if k in inputs_map]:
        with tempfile.TemporaryDirectory(prefix="nxk_pilot_") as td:
            # Target plus decoys: unrelated helpers in the easy condition,
            # true sibling functions in the hard one.
            others = "".join(f for k, f in fixtures.items() if k != name)
            src = fixtures[name] + "\n" + (others if hard else DECOYS)
            plain = os.path.join(td, "plain.py")
            with open(plain, "w", encoding="utf-8") as f:
                f.write(src)
            repeats = max(1, int(timing_repeats or 1))
            build_samples = []
            obf = None
            for _ in range(repeats):
                t0 = time.monotonic()
                generated = generate_variant(src, 0, {"master_seed": 424242})
                build_samples.append(time.monotonic() - t0)
                obf = generated
            build_timing = _timing_stats(build_samples)
            obf_path = os.path.join(td, "obf.py")
            with open(obf_path, "w", encoding="utf-8") as f:
                f.write(obf)

            rank_samples = []
            r_plain = r_obf = None
            for _ in range(repeats):
                t1 = time.monotonic()
                rp = _rank(attack, plain)
                ro = _rank(attack, obf_path)
                rank_samples.append(time.monotonic() - t1)
                r_plain, r_obf = rp, ro
            rank_timing = _timing_stats(rank_samples)

            # Behavioural evidence: the evaluator may compare outcomes, the
            # attacker may not.  This is finite unrefuted-candidate evidence,
            # never proof of functional identity (LA-979).
            inputs = inputs_map[name]
            plain_ev = _behavioural_evidence(plain, plain, name, r_plain, inputs)
            plain_hits = plain_ev["unrefuted_candidates"]
            # The artefact path must be the OBFUSCATED file: passing the
            # plain one loaded unrenamed functions while the ranking held
            # renamed candidates, so nothing could ever match and the
            # pilot reported 0/3 for obfuscated artefacts.
            obf_ev = _behavioural_evidence(obf_path, plain, name, r_obf, inputs)
            obf_hits = obf_ev["unrefuted_candidates"]

            # LA-978: the pre-fix presented same-build ranking as the
            # pilot measurement.  develop() and apply() received the SAME
            # artifact path, and the attack itself is memoryless (fixed
            # structural weights), so the pilot could never measure
            # cross-build transfer, adaptation, or resistance to analysis
            # of unseen variants.  Now the pilot ALSO measures what is
            # genuinely measurable here: whether the ranking outcome is
            # STABLE across independently seeded variants of the same
            # source -- the cross-build question this attacker can answer.
            obf2 = generate_variant(src, 1, {"master_seed": 515151})
            obf2_path = os.path.join(td, "obf2.py")
            with open(obf2_path, "w", encoding="utf-8") as f:
                f.write(obf2)
            r_obf2 = _rank(attack, obf2_path)
            obf2_ev = _behavioural_evidence(obf2_path, plain, name,
                                            r_obf2, inputs)
            obf2_hits = obf2_ev["unrefuted_candidates"]
            top1_a = _topk_behaviour(r_obf, obf_hits, 1)
            top1_b = _topk_behaviour(r_obf2, obf2_hits, 1)
            rows.append({
                "function": name,
                "candidates": len(r_plain),
                # LA-979 honest names: these are ranks of candidates not yet
                # refuted by finite behavioral probes, not identity decisions.
                "plain_top1_unrefuted": _topk_behaviour(r_plain, plain_hits, 1),
                "obf_top1_unrefuted": top1_a,
                "obf_top3_unrefuted": _topk_behaviour(r_obf, obf_hits, 3),
                "plain_finite_evidence": _evidence_summary(plain_ev),
                "obf_finite_evidence": _evidence_summary(obf_ev),
                "obf2_finite_evidence": _evidence_summary(obf2_ev),
                # LA-980: repeated timing distribution, not one noisy sample.
                "build_s": build_timing["mean_s"],
                "rank_both_s": rank_timing["mean_s"],
                "build_timing": build_timing,
                "rank_both_timing": rank_timing,
                "timing_semantics": ("wall-clock on a shared host; repeated samples "
                                     "expose noise but are not a calibrated cost model"),
                # LA-978 measurements, honestly separated:
                "cross_seed_top1_agreement": bool(top1_a == top1_b),
                "measurement_semantics": {
                    "same_build_ranking": ("fixed structural heuristic on one "
                                           "artifact -- calibration only, not "
                                           "transfer or resistance evidence"),
                    "behavioral_evidence": ("finite pointwise unrefuted-candidate "
                                            "evidence with boundary mutants; never "
                                            "proof of functional identity"),
                    "cross_seed_agreement": ("whether the outcome reproduces on "
                                             "an independently seeded variant -- "
                                             "the cross-build question this "
                                             "memoryless attacker can answer"),
                    "not_measured": ("attack adaptation across builds; resistance "
                                     "to analysis of unseen variants -- the "
                                     "memoryless fixed-weight attacker has no "
                                     "adaptation mechanism to measure"),
                },
            })
    return rows


if __name__ == "__main__":
    hard = "--hard" in sys.argv
    rows = run(hard=hard)
    print("condition: %s" % ("siblings" if hard else "unrelated decoys"))
    print(json.dumps(rows, indent=2))
    plain_hits = sum(1 for r in rows if r["plain_top1_unrefuted"] == 1)
    obf_hits = sum(1 for r in rows if r["obf_top1_unrefuted"] == 1)
    print("\nplain top-1-unrefuted: %d/%d   obf top-1-unrefuted: %d/%d   obf top-3-unrefuted: %d/%d"
          % (plain_hits, len(rows), obf_hits, len(rows),
             sum(1 for r in rows if r["obf_top3_unrefuted"] is not None), len(rows)))
