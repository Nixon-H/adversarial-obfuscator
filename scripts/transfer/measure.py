"""Endpoints, transfer metric, CIs, falsification test (G2).

Primary endpoint (pre-registered, protocol.py):
  S_cfg = correctly recovered target functions / ground-truth functions.
  A function counts recovered iff its mapped candidate passes ALL of its
  ground-truth vectors when executed in a subprocess.

Secondary: S_cfg_boundary (arity match only), S_const (literal recovery),
S_deobf (recovered by UNRENAMED correct-arity candidate passing all
vectors — measures identifier-resistance failure), attack_time_s.

Transfer (frozen definition):
  T_ij = S(B_j | P_i) / S(B_j | P_j)
Zero-denominator rule: denom 0 and numer 0 -> T=1.0 flagged "tie-zero";
denom 0 and numer>0 -> T=+inf, capped at CAP_RATIO and flagged
"zero-self". Capped values are reported, never silently dropped.

Uncertainty: bootstrap percentile CIs over ground-truth functions
(resample function indices, B=BOOTSTRAP_B, seeded) + two-sided
Mann-Whitney U for hetero-vs-seed. Small samples use exact permutation
inference over the fixed pooled ranks; large samples use the tie-corrected
normal approximation. Claims are gated by the attainable exact tail and,
when several transfer endpoints are tested as a family, by Holm correction.
With 3 builds/arm the exact rank floor is p=0.10, so smoke runs cannot
support p<0.05 no matter how clean the separation looks.
"""
import math
import random

from scripts.transfer import protocol

CAP_RATIO = 10.0

# Cross-build attack taxonomy (what transfers, not just how much).
# Each covered type maps to a measured endpoint; uncovered types are
# reported as null WITH reason (never silently dropped, never zeroed).
TRANSFER_TYPES = (
    ("function", "S_cfg_boundary",
     "covered: arity-boundary mapping transfer"),
    ("semantic", "S_cfg",
     "covered: vector-confirmed recovery transfer (PRIMARY)"),
    ("constant", "S_const",
     "covered: literal-recovery transfer"),
    ("name", "S_deobf",
     "covered: by-name recovery transfer (identifier-resistance failure)"),
    ("cfg", None,
     "uncovered: no CFG-edge recovery arm; needs edge-level measurement"),
    ("dataflow", None,
     "uncovered: no dataflow-recovery arm"),
    ("vm", None,
     "uncovered: no VM/dispatcher-recovery arm"),
)


def recovery_evidence_summary(recoveries):
    """Machine-readable completeness accounting for attack recoveries.

    LA-911: toolchain availability and measurement failures are invalid
    evidence, never neutral missingness.  Every non-ok recovery is counted
    with its reason so downstream inference cannot silently substitute
    environment availability for attack resistance.
    """
    total = len(recoveries)
    by_status = {}
    by_reason = {}
    invalid = []
    for (dev, target), rec in sorted(recoveries.items()):
        status = rec.get("status", "missing")
        by_status[status] = by_status.get(status, 0) + 1
        if status == "ok":
            continue
        reason = str(rec.get("reason", "no reason recorded"))[:160]
        by_reason[reason] = by_reason.get(reason, 0) + 1
        invalid.append({"dev": dev, "target": target, "status": status,
                        "reason": reason})
    return {
        "total_cells": total,
        "valid_cells": total - len(invalid),
        "invalid_cells": len(invalid),
        "complete": not invalid,
        "status_counts": by_status,
        "invalid_reason_counts": by_reason,
        "invalid_cell_detail": invalid[:25],
        "invalid_detail_truncated": len(invalid) > 25,
    }


def apply_invalid_evidence_gate(verdict, evidence_summary):
    """Hard-gate transfer-resistance claims on incomplete evidence.

    Complete-case analysis cannot rescue a resistance claim when failed or
    skipped cells are systematically toolchain/environment dependent.  The
    verdict remains visible for exploratory inspection, but the claim bit is
    forced false and the verdict string says the evidence is invalid.
    """
    if evidence_summary.get("complete"):
        verdict["evidence_gate"] = "complete"
        return verdict
    verdict.update({
        "claim_transfer_resistance": False,
        "verdict": "INVALID-INCOMPLETE-EVIDENCE — do not claim transfer resistance",
        "evidence_gate": "invalid_incomplete_evidence",
        "invalid_evidence_cells": evidence_summary.get("invalid_cells", 0),
        "total_evidence_cells": evidence_summary.get("total_cells", 0),
    })
    return verdict


def _holm_adjusted(pvalues):
    """Holm-Bonferroni adjusted p-values in input order."""
    m = len(pvalues)
    order = sorted(range(m), key=lambda i: (pvalues[i], i))
    adjusted = [1.0] * m
    running = 0.0
    for rank, idx in enumerate(order):
        val = min(1.0, (m - rank) * pvalues[idx])
        running = max(running, val)
        adjusted[idx] = min(1.0, running)
    return adjusted


def apply_endpoint_multiplicity_correction(taxonomy):
    """Apply Holm correction across covered transfer endpoints.

    LA-916: function/semantic/constant/name endpoints were each subjected
    to an uncorrected 0.05 claim test.  A family of endpoint tests needs a
    family-wise gate; raw p-values remain visible, but claims and verdicts
    are controlled by the Holm-adjusted values.
    """
    covered = [(name, data.get("falsification"))
               for name, data in taxonomy.items()
               if data.get("status") == "covered" and data.get("falsification")]
    if not covered:
        return taxonomy
    adjusted = _holm_adjusted([f["p"] for _, f in covered])
    for (name, fals), adj in zip(covered, adjusted):
        raw_p = fals["p"]
        direction = fals.get("median_first", 1.0) < fals.get("median_second", 1.0)
        attainable = fals.get("min_attainable_p", 0.0) < 0.05
        invalid_gate = fals.get("evidence_gate") == "invalid_incomplete_evidence"
        claim = bool(adj < 0.05 and attainable and direction and not invalid_gate)
        verdict_text = ("INVALID-INCOMPLETE-EVIDENCE — do not claim transfer resistance"
                        if invalid_gate else
                        "SUPPORTS-H1" if claim else
                        "FAIL-TO-DISTINGUISH — do not claim transfer resistance")
        fals.update({
            "p_raw": raw_p,
            "p_holm_adjusted": adj,
            "multiplicity_correction": "holm",
            "multiplicity_family": "covered-transfer-endpoints",
            "multiplicity_family_size": len(covered),
            "claim_transfer_resistance": claim,
            "verdict": verdict_text,
        })
    return taxonomy


def taxonomy_transfer(recoveries, ground_truth, vectors):
    """Per-type T vectors. Returns {type: {...}}.

    Covered types reuse the frozen transfer definition
    (transfer_matrix) on their endpoint. Uncovered types return
    {"status": "uncovered", "reason": ...} with entries=[] and
    T=None — an explicit gap, not a zero.
    """
    out = {}
    evidence = recovery_evidence_summary(recoveries)
    for tname, endpoint, note in TRANSFER_TYPES:
        if endpoint is None:
            out[tname] = {"status": "uncovered", "reason": note,
                          "entries": [], "T": None}
            continue
        entries = transfer_matrix(recoveries, ground_truth, vectors,
                                  endpoint=endpoint)
        h_t = [e["T"] for e in entries
               if e["dev"].startswith(protocol.ARM_HETERO)
               and e["target"].startswith(protocol.ARM_HETERO)
               and e.get("T") is not None]
        s_t = [e["T"] for e in entries
               if e["dev"].startswith(protocol.ARM_SEED_ONLY)
               and e["target"].startswith(protocol.ARM_SEED_ONLY)
               and e.get("T") is not None]
        out[tname] = {"status": "covered", "reason": note,
                      "entries": entries, "T_hetero": h_t, "T_seed": s_t,
                      "falsification": apply_invalid_evidence_gate(
                          falsification_verdict(h_t, s_t), evidence)}
    return apply_endpoint_multiplicity_correction(out)


def score_recovery(recovery, ground_truth, vectors):
    """Compute all endpoints from one apply() recovery dict."""
    funcs = [f["name"] for f in ground_truth["functions"]]
    per = recovery.get("per_func", {})
    rec = bnd = deob = 0
    for name in funcs:
        pf = per.get(name, {})
        total = pf.get("total", 0)
        passed = pf.get("passed", 0)
        if total > 0 and passed == total:
            rec += 1
        cand = (pf.get("candidate") or "")
        # LA-912: mapping PRESENCE is not boundary recovery -- _greedy_map
        # assigns a nearest candidate unconditionally, so an ungated credit
        # counted wrong mappings as successful recovery.  Boundary credit
        # requires vector confirmation that the mapping is correct.
        if cand and total > 0 and passed == total:
            bnd += 1
        if cand == name and total > 0 and passed == total:
            deob += 1
    n = max(len(funcs), 1)
    consts = ground_truth.get("constants", [])
    found = recovery.get("constants_found", [])
    return {
        # LA-915: the primary endpoint counts recovery only when
        # evaluator-provided test vectors pass -- it measures success
        # under an ORACLE-ASSISTED attacker model, not artifact-only
        # reverse-engineering resistance.  Consumers must not read
        # S_cfg as protection against an analyst who lacks evaluator
        # oracles; machine-readable so the misreading is detectable.
        "attacker_model": "oracle_assisted_not_artifact_only",
        "endpoint_caveat": ("S_cfg uses evaluator-provided vectors; "
                            "real artifact-only attackers lack these oracles"),
        "S_cfg": rec / n,
        "S_cfg_boundary": bnd / n,
        # LA-913: empty constant ground truth is NOT complete recovery --
        # higher scores mean more attacker success, so 'not applicable'
        # scored as 1.0 inflated transfer ratios toward worst case.
        "S_const": (len(found) / len(consts)) if consts else None,
        "S_deobf": deob / n,
        "attack_time_s": recovery.get("attack_time_s", 0.0),
        "n_functions": len(funcs),
    }


def transfer_ratio(s_cross, s_self):
    """T with zero-denominator rule. Returns (value, flag)."""
    if s_self > 0:
        return s_cross / s_self, "ok"
    if s_cross == 0:
        return 1.0, "tie-zero"
    return CAP_RATIO, "zero-self"


def transfer_matrix(recoveries, ground_truth, vectors, endpoint="S_cfg"):
    """recoveries: {(dev_key, tgt_key): recovery}. Returns T entries.

    dev_key/tgt_key identify builds; self entries (dev==tgt) give the
    denominator S(B_j | P_j).
    """
    scores = {}
    # LA-914: the pre-fix silently DROPPED non-ok recoveries, targets
    # without self-denominators, and absent (dev,target) cells -- the
    # matrices were biased toward successful/toolchain-available cases
    # while the taxonomy comment claimed gaps are reported.  Dropped
    # observations now surface as explicit entries with T=None and a
    # machine-readable drop reason.
    dropped = []
    for key, rec in recoveries.items():
        if rec.get("status") != "ok":
            dropped.append({"dev": key[0], "target": key[1], "T": None,
                            "flag": "dropped_recovery",
                            "reason": "recovery status %r" % rec.get("status")})
            continue
        scores[key] = score_recovery(rec, ground_truth, vectors)[endpoint]
    entries = list(dropped)
    targets = sorted({t for _, t in scores})
    # LA-913: None means the endpoint is not applicable to this build
    # (e.g. no constants in ground truth) -- those keys are excluded
    # from ratio arithmetic entirely rather than poisoned into it.
    na_keys = {k for k, v in scores.items() if v is None}
    if na_keys:
        scores = {k: v for k, v in scores.items() if v is not None}
    for t in targets:
        s_self = scores.get((t, t))
        if s_self is None:
            # LA-914: no self-denominator -- the target's cells are
            # explicit gaps, not absent evidence.
            for d in sorted({x for x, tt in scores if tt == t}):
                if (d, t) in scores:
                    entries.append({"dev": d, "target": t, "T": None,
                                    "flag": "no_self_denominator",
                                    "reason": "self-recovery missing or failed"})
            continue
        for d in sorted({x for x, _ in scores}):
            if (d, t) not in scores:
                continue
            val, flag = transfer_ratio(scores[(d, t)], s_self)
            entries.append({"dev": d, "target": t, "T": val, "flag": flag,
                            "S_cross": scores[(d, t)], "S_self": s_self})
    return entries


def bootstrap_ci(values, b=None, seed=0):
    """Percentile bootstrap CI of the mean. Returns (lo, hi)."""
    b = b or protocol.BOOTSTRAP_B
    rng = random.Random(seed)
    n = len(values)
    if n == 0:
        return (0.0, 0.0)
    if n == 1:
        return (values[0], values[0])
    means = []
    for _ in range(b):
        s = sum(values[rng.randrange(n)] for _ in range(n)) / n
        means.append(s)
    means.sort()
    return (means[int(0.025 * b)], means[min(int(0.975 * b), b - 1)])


def _rank_pooled(x, y):
    pooled = sorted([(v, 0) for v in x] + [(v, 1) for v in y])
    n = len(pooled)
    rank_of = [0.0] * n
    i = 0
    while i < n:
        j = i
        while j < n and pooled[j][0] == pooled[i][0]:
            j += 1
        avg = (i + 1 + j) / 2.0
        for k in range(i, j):
            rank_of[k] = avg
        i = j
    return pooled, rank_of


def _mann_whitney_details(x, y):
    """Mann-Whitney U with exact small-sample permutation inference.

    LA-916: the normal approximation is invalid at the tiny build counts
    used in smoke experiments.  Exact permutation over the fixed pooled
    ranks is used whenever the assignment space is bounded; larger samples
    retain the tie-corrected normal approximation.  The minimum attainable
    exact two-sided p-value is reported so impossible claims are visibly
    blocked rather than hidden in a textual caveat.
    """
    import itertools
    n1, n2 = len(x), len(y)
    if n1 == 0 or n2 == 0:
        return {"U": 0.0, "p": 1.0, "method": "empty", "min_attainable_p": 1.0}
    pooled, rank_of = _rank_pooled(x, y)
    r1 = sum(rank_of[k] for k in range(n1 + n2) if pooled[k][1] == 0)
    u1 = r1 - n1 * (n1 + 1) / 2.0
    u = min(u1, n1 * n2 - u1)
    n = n1 + n2
    assignments = math.comb(n, n1)
    if assignments <= 200000:
        # Exact permutation distribution of U over assignments of group-0
        # labels to the fixed pooled ranks.  Ties are therefore handled by
        # the same averaged ranks used for the observed statistic.
        counts = {}
        for positions in itertools.combinations(range(n), n1):
            ru = sum(rank_of[pos] for pos in positions) - n1 * (n1 + 1) / 2.0
            uu = min(ru, n1 * n2 - ru)
            counts[uu] = counts.get(uu, 0) + 1
        # two-sided exact: probability of a U at least as extreme (small)
        tail = sum(cnt for val, cnt in counts.items() if val <= u)
        p = min(1.0, tail / assignments)
        min_u = min(counts)
        return {"U": u, "p": p, "method": "exact-permutation",
                "min_attainable_p": min(1.0, counts[min_u] / assignments),
                "assignments": assignments}
    mu = n1 * n2 / 2.0
    t_sum = 0.0
    i = 0
    vals = sorted(v for v, _ in pooled)
    while i < n:
        j = i
        while j < n and vals[j] == vals[i]:
            j += 1
        t = j - i
        t_sum += t ** 3 - t
        i = j
    var = n1 * n2 / 12.0 * ((n + 1) - t_sum / (n * (n - 1)) if n > 1 else 0.0)
    if var <= 0:
        p = 1.0
    else:
        if u < mu:
            z = (u - mu + 0.5) / math.sqrt(var)
        elif u > mu:
            z = (u - mu - 0.5) / math.sqrt(var)
        else:
            z = 0.0
        p = math.erfc(abs(z) / math.sqrt(2.0))
    return {"U": u, "p": min(max(p, 0.0), 1.0),
            "method": "normal-approximation-large-sample",
            "min_attainable_p": 0.0, "assignments": assignments}


def mann_whitney_u(x, y):
    """Two-sided Mann-Whitney U. Returns (U, p)."""
    d = _mann_whitney_details(x, y)
    return d["U"], d["p"]


def falsification_verdict(t_hetero, t_seed, labels=("hetero", "seed")):
    """H1/H0 verdict with exact small-sample inference where applicable.

    LA-921: labels identify the actual first/second distributions instead
    of misdescribing every comparison as hetero/seed.  Legacy hetero/seed
    keys are retained only for the default comparison they truthfully name.
    """
    import statistics
    d = _mann_whitney_details(t_hetero, t_seed)
    med_first = statistics.median(t_hetero) if t_hetero else 1.0
    med_second = statistics.median(t_seed) if t_seed else 1.0
    possible = d["p"] < 0.05 and d["min_attainable_p"] < 0.05
    claim = bool(possible and med_first < med_second)
    out = {"U": d["U"], "p": d["p"], "method": d["method"],
           "min_attainable_p": d["min_attainable_p"],
           "first_label": labels[0], "second_label": labels[1],
           "median_first": med_first, "median_second": med_second,
           "claim_transfer_resistance": claim,
           "verdict": ("SUPPORTS-H1" if claim
                       else "FAIL-TO-DISTINGUISH — do not claim transfer resistance")}
    if labels == ("hetero", "seed"):
        out["median_hetero"] = med_first
        out["median_seed"] = med_second
    return out
