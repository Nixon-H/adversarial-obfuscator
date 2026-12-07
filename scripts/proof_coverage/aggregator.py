"""
proof_coverage/aggregator.py

Purpose:
Aggregates per-stage proof coverage into an overall score, generates
recommendations for improving coverage, and merges multiple reports.

Security Relevance:
The overall score is a summary metric used to evaluate pipeline trustworthiness.
A low score indicates high risk. Recommendations guide security investment.

Dependencies:
- scripts.proof_coverage.coverage (ProofCoverage, ProofCoverageReport)
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Dict, List

from scripts.proof_coverage.coverage import ProofCoverage, ProofCoverageReport

# LA-723 honesty: these weights are an unvalidated uniform-policy
# choice, not risk- or evidence-derived measurements.  They encode the
# pipeline-order intuition that later-stage proofs guard more
# transformations; no empirical calibration exists.
STAGE_WEIGHTS_BASIS = "unvalidated_policy_choice_not_risk_derived"
STAGE_WEIGHTS = {
    "ast_ir": 0.15,
    "ir_llvm": 0.15,
    "llvm_vm": 0.20,
    "watermark": 0.10,
    "fragmentation": 0.15,
    "mutation": 0.10,
    "jit": 0.15,
}


def aggregate_proof_coverage(
    scanner_results: Dict[str, ProofCoverage],
) -> Dict[str, ProofCoverage]:
    """Complete missing stages WITHOUT mutating the caller's dictionary.

    LA-723: the pre-fix inserted synthetic empty stage records into the
    caller's own dict -- downstream consumers of that same object could
    not distinguish scanned-empty stages from never-scanned ones.  A new
    completed copy is returned; the input is untouched.
    """
    if not scanner_results:
        return {}
    completed = dict(scanner_results)
    for stage in STAGE_WEIGHTS:
        if stage not in completed:
            completed[stage] = ProofCoverage(stage=stage)
    return completed


def compute_overall_score(
    stage_scores: Dict[str, ProofCoverage],
) -> float:
    if not stage_scores:
        return 0.0
    total_weight = 0.0
    weighted_score = 0.0
    for stage, weight in STAGE_WEIGHTS.items():
        pc = stage_scores.get(stage)
        if pc is None:
            continue
        total_weight += weight
        if pc.functions_total > 0:
            coverage_ratio = pc.functions_covered / pc.functions_total
        elif pc.coverage_percent > 0.0:
            coverage_ratio = pc.coverage_percent / 100.0
        else:
            # LA-722: a record with NO denominator carries no evidence
            # about how much was proven.  The pre-fix defaulted such
            # records to ratio 1.0 -- missing evidence read as FULL
            # coverage, so the emptiest proof records scored highest.
            # Absent denominators are inconclusive: zero ratio, and the
            # record surfaces in the report as unmeasured.
            coverage_ratio = 0.0
        coverage_ratio = max(0.0, min(1.0, coverage_ratio))
        if pc.has_proof and pc.proof_validated:
            weighted_score += weight * coverage_ratio
        # LA-723: unvalidated proofs no longer receive half credit.  An
        # unvalidated proof is evidence of INTENT, not of correctness --
        # crediting it dilutes the trustworthiness score with unverified
        # claims.  Such stages surface in recommendations instead.
        elif pc.has_proof and not pc.proof_validated:
            pass
    if total_weight == 0.0:
        return 0.0
    return (weighted_score / total_weight) * 100.0


def generate_recommendations(
    stage_scores: Dict[str, ProofCoverage],
    z3_ok: bool = True,
) -> List[str]:
    recommendations: List[str] = []
    if not stage_scores:
        recommendations.append("No stages scanned. Run the proof coverage scanner first.")
        return recommendations

    uncovered = [s for s, pc in stage_scores.items() if not pc.has_proof]
    if uncovered:
        recommendations.append(
            f"Uncovered stages: {', '.join(sorted(uncovered))}. "
            f"Implement formal proof modules for each."
        )

    partial = [s for s, pc in stage_scores.items() if pc.has_proof and not pc.proof_validated]
    if partial:
        recommendations.append(
            f"Stages with unvalidated proofs: {', '.join(sorted(partial))}. "
            f"Run proof validation to confirm correctness."
        )

    low_coverage = [
        s for s, pc in stage_scores.items()
        if pc.has_proof and pc.coverage_percent < 50.0
    ]
    if low_coverage:
        recommendations.append(
            f"Low proof coverage stages: {', '.join(sorted(low_coverage))}. "
            f"Expand proof coverage to at least 80% per stage."
        )

        if not z3_ok:
            recommendations.append(
                "Z3 solver not available. Install z3-solver to enable SMT-based formal proofs."
            )

    weights = {
        "llvm_vm": "LLVM to VM transformation is the highest-weighted stage (20%). "
                   "Prioritize proof coverage here for maximum overall score impact.",
        "fragmentation": "Fragment safety carries 15% weight. "
                         "Ensure all fragment chain and isolation properties are proven.",
        "jit": "JIT reassembly correctness carries 15% weight. "
               "Formal verification of reassembly ensures runtime integrity.",
    }
    for stage, msg in weights.items():
        pc = stage_scores.get(stage)
        if pc and (not pc.has_proof or not pc.proof_validated):
            recommendations.append(msg)

    if not recommendations:
        recommendations.append("All stages have validated formal proofs. Maintain coverage with CI checks.")

    return recommendations


def merge_reports(reports: List[ProofCoverageReport]) -> ProofCoverageReport:
    if not reports:
        return ProofCoverageReport()

    all_stage_scores: Dict[str, List[ProofCoverage]] = {}
    for report in reports:
        for stage, pc in report.stage_scores.items():
            if stage not in all_stage_scores:
                all_stage_scores[stage] = []
            all_stage_scores[stage].append(pc)

    merged_scores: Dict[str, ProofCoverage] = {}
    for stage, scores in all_stage_scores.items():
        # LA-724: the pre-fix AVERAGED covered/total counts across reports
        # even when they scanned different function sets -- a meaningless
        # statistic -- dropped proof-type conflicts silently, and let the
        # merged record's construction stamp a fresh validation time.
        # Honest merge: the strongest single evidence record wins (a
        # validated record outranks an unvalidated one; among equals the
        # highest coverage), counts are NEVER averaged across possibly
        # different function sets, type conflicts are surfaced in
        # evidence_basis rather than hidden, and validation time comes
        # from the winning evidence or stays empty.
        validated = [s for s in scores if s.proof_validated]
        pool = validated if validated else scores

        def evidence_strength(s):
            ratio = (s.functions_covered / s.functions_total) if s.functions_total else 0.0
            return (ratio, s.last_validated or "")

        winner = max(pool, key=evidence_strength)
        types = {s.proof_type for s in scores if s.proof_type != "none"}
        type_conflict = len(types) > 1
        any_proof = any(s.has_proof for s in scores)
        all_validated = all(s.proof_validated for s in scores)
        merged = ProofCoverage(
            stage=stage,
            has_proof=any_proof,
            proof_type=winner.proof_type,
            functions_covered=winner.functions_covered,
            functions_total=winner.functions_total,
            proof_validated=all_validated,
        )
        # carry the evidence timestamp rather than the merge time --
        # ProofCoverage only stamps when validated, so set it directly
        if all_validated and winner.last_validated:
            merged.last_validated = winner.last_validated
        basis_parts = ["merged_best_evidence_not_averaged"]
        if len(scores) > 1:
            basis_parts.append("sources=%d" % len(scores))
        if type_conflict:
            basis_parts.append("proof_type_conflict:" + "/".join(sorted(types)))
        if not validated and any_proof:
            basis_parts.append("no_validated_source")
        merged.evidence_basis = ";".join(basis_parts)
        merged_scores[stage] = merged

    overall = compute_overall_score(merged_scores)
    uncovered = [s for s, pc in merged_scores.items() if not pc.has_proof]
    partial = [s for s, pc in merged_scores.items() if pc.has_proof and not pc.proof_validated]
    recommendations = generate_recommendations(merged_scores, z3_ok=True)

    return ProofCoverageReport(
        overall_coverage=overall,
        stage_scores=merged_scores,
        uncovered_stages=uncovered,
        partially_covered_stages=partial,
        recommendations=recommendations,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
