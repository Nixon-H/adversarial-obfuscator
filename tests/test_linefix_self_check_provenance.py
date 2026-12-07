"""LA-1605 pins: self-check must not trust unattested summary JSON.

The audit accepts pipeline reports only when the aggregate claims are backed
by detailed witness rows and artifact correlation that can be rechecked.
Bare self-authored totals are assertions, not evidence.
"""

import hashlib
import json

from scripts.self_check.checker import SelfChecker


def _write_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


def test_bare_benchmark_summary_fails_closed(tmp_path):
    _write_json(tmp_path / "benchmark_report.json", {
        "overall": 0.99,
        "overall_score": 0.99,
        "subscores": {"all": {"score": 0.99}},
    })
    cat = SelfChecker(build_dir=str(tmp_path)).scan_benchmarks()
    assert cat.score == 0.0
    assert cat.max_score == 40
    assert any(f.severity == "critical" and "Unattested" in f.title
               for f in cat.findings)


def test_benchmark_summary_must_match_metric_evidence(tmp_path):
    original = tmp_path / "original.py"
    protected = tmp_path / "protected.py"
    original.write_text("def f():\n    return 1\n", encoding="utf-8")
    protected.write_text("def x():\n    return 1\n", encoding="utf-8")
    metrics = {
        key: {"score": 0.2, "measurement": "witness"}
        for key in (
            "naming_recovery", "semantic_leakage", "static_confusion",
            "decompilation_resistance", "complexity_impact", "entropy",
        )
    }
    report = dict(metrics)
    report.update({
        "overall": 0.99,  # contradicted by the detailed metric rows
        "_original_path": str(original),
        "_protected_path": str(protected),
    })
    _write_json(tmp_path / "benchmark_report.json", report)
    cat = SelfChecker(build_dir=str(tmp_path)).scan_benchmarks()
    assert cat.score == 0.0
    assert any("does not match recomputed" in f.description for f in cat.findings)


def _evidence_fixture(tmp_path, *, tamper=False):
    artifact = tmp_path / "stage_result.json"
    artifact.write_text('{"ran": true}\n', encoding="utf-8")
    data = artifact.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if tamper:
        artifact.write_text('{"ran": false}\n', encoding="utf-8")
    claim = "ROP chain integrity"
    ledger = {
        "claims": {claim: {
            "claim": claim, "feature": "rop", "claim_type": "security",
            "confidence": "estimated", "evidence_basis": "file_existence",
            "execution_passed": None,
        }},
        "evidence": {claim: [{
            "claim": claim, "evidence_type": "build_artifact",
            "evidence_path": str(artifact), "evidence_hash": digest,
            "verified": True, "verified_at": "2026-01-01T00:00:00+00:00",
        }]},
    }
    summary = {
        "total_claims": 1, "total_evidence": 1, "verified_evidence": 1,
        "coverage_pct": 100.0, "unverified_claims": [],
    }
    _write_json(tmp_path / "evidence_ledger.json", ledger)
    _write_json(tmp_path / "evidence_report.json", summary)


def test_bare_claims_summary_fails_closed(tmp_path):
    _write_json(tmp_path / "evidence_report.json", {
        "total_claims": 50, "total_evidence": 100,
        "verified_evidence": 100, "coverage_pct": 100.0,
        "unverified_claims": [],
    })
    cat = SelfChecker(build_dir=str(tmp_path)).check_claims()
    assert cat.score == 0.0
    assert any("backing ledger is missing" in f.description for f in cat.findings)


def test_claims_summary_accepts_hash_correlated_ledger(tmp_path):
    _evidence_fixture(tmp_path)
    cat = SelfChecker(build_dir=str(tmp_path)).check_claims()
    assert cat.score > 70.0
    assert not any("Unattested" in f.title for f in cat.findings)


def test_claims_summary_rejects_tampered_evidence_artifact(tmp_path):
    _evidence_fixture(tmp_path, tamper=True)
    cat = SelfChecker(build_dir=str(tmp_path)).check_claims()
    assert cat.score == 0.0
    assert any("hash mismatch" in f.description for f in cat.findings)


def test_bare_assumption_and_reality_summaries_fail_closed(tmp_path):
    _write_json(tmp_path / "assumption_report.json", {
        "total_count": 100, "satisfied_count": 100,
        "unsatisfied_count": 0, "unknown_count": 0,
        "critical_unsatisfied": [],
    })
    assumptions = SelfChecker(build_dir=str(tmp_path)).check_assumptions()
    assert assumptions.score == 0.0
    assert any("witness rows" in f.description for f in assumptions.findings)

    _write_json(tmp_path / "reality_report.json", {
        "overall_reality_score": 100.0,
        "grade": "A", "critical_gaps": [],
    })
    reality = SelfChecker(build_dir=str(tmp_path)).check_reality()
    assert reality.score == 0.0
    assert any("per-feature analysis rows" in f.description for f in reality.findings)


def test_detailed_assumption_and_reality_rows_are_accepted(tmp_path):
    rows = [{
        "feature": "feature", "assumption": "capability",
        "assumption_type": "runtime", "required": True,
        "checked_at_runtime": True, "satisfied": True,
        "evidence": "probe-witness",
    }]
    _write_json(tmp_path / "assumption_report.json", {
        "total_count": 1, "satisfied_count": 1, "unsatisfied_count": 0,
        "unknown_count": 0, "critical_unsatisfied": [], "assumptions": rows,
    })
    assumptions = SelfChecker(build_dir=str(tmp_path)).check_assumptions()
    assert assumptions.score >= 90.0

    feature_row = {
        "implemented_score": 85.0, "reachability_score": 85.0,
        "runtime_execution_score": 85.0, "attack_impact_score": 85.0,
        "reality_score": 85.0, "evidence_count": 4, "missing_evidence": [],
    }
    _write_json(tmp_path / "reality_report.json", {
        "overall_reality_score": 85.0, "grade": "B", "critical_gaps": [],
        "feature_scores": {"ROP Compilation": feature_row},
    })
    reality = SelfChecker(build_dir=str(tmp_path)).check_reality()
    assert reality.score > 70.0
    assert not any("Unattested" in f.title for f in reality.findings)
