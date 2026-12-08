"""LA-811/LA-812/LA-815/LA-818 regression pins."""
import json
import os

from scripts.release_confidence.scorer import ReleaseConfidenceScorer, compute_release_confidence
from scripts.reproducibility.environment import compare_environments, environment_fingerprint
from scripts.reproducibility.checker import check_test_reproducibility


def _write(path, text):
    with open(path, "w") as f:
        f.write(text)


# ---------- LA-811 ----------

def test_malformed_numeric_field_does_not_crash(tmp_path):
    d = str(tmp_path)
    _write(os.path.join(d, "proof_coverage_report.json"),
           json.dumps({"overall_coverage": "not-a-number"}))
    _write(os.path.join(d, "security_audit.json"),
           json.dumps({"overall_score": None}))
    result = compute_release_confidence(d)
    assert result is not None  # no crash: malformed evidence scored zero


def test_unreadable_numeric_types_scored_zero(tmp_path):
    d = str(tmp_path)
    _write(os.path.join(d, "proof_coverage_report.json"),
           json.dumps({"overall_coverage": {"nested": 1}}))
    scorer = ReleaseConfidenceScorer(d)
    assert scorer.score_proof_coverage() == 0.0


# ---------- LA-812 ----------

def test_source_files_are_real_artifacts(tmp_path):
    d = str(tmp_path)
    _write(os.path.join(d, "proof_coverage_report.json"),
           json.dumps({"overall_coverage": 80}))
    result = compute_release_confidence(d)
    raw = result["per_factor_scores"] if isinstance(result, dict) else result.per_factor_scores
    factors = {}
    for f in raw:
        if isinstance(f, dict):
            factors[f["factor_name"]] = f["source_file"]
        else:
            factors[f.factor_name] = f.source_file
    cov = factors["proof_coverage"]
    assert cov.endswith("proof_coverage_report.json"), (
        "source_file must be the concrete artifact, got %r" % cov)
    assert os.path.isfile(cov)
    # absent evidence: honest empty source, not a synthetic placeholder
    assert not factors["regression"].endswith("regression_report"), (
        "synthetic placeholder is back")


# ---------- LA-815 ----------

def test_pytest_summary_parsing_is_structural(tmp_path):
    p = str(tmp_path / "results.txt")
    _write(p, "some test output\n"
              "test_a PASSED\n"
              "========================= 1 failed, 8 passed in 3.21s =========================\n")
    r = check_test_reproducibility(p)
    assert any("8/9" in n for n in r.notes), (
        "structured summary should yield 8/9, notes: %s" % r.notes)


def test_prose_does_not_inflate_counts(tmp_path):
    p = str(tmp_path / "results.txt")
    # prose dense with pass/fail/ok/error substrings but zero structured
    # results (no summary line, no line-terminal bare status token)
    _write(p, "the broken error handling passed review ok. "
              "failed tests should error loudly, PASS and FAIL mid-line "
              "are prose too, as are lowercase passed and failed.\n" * 30)
    r = check_test_reproducibility(p)
    assert not any("tests passed" in n for n in r.notes), (
        "prose substrings inflated the pass count: %s" % r.notes)
    # positive control: line-terminal bare status tokens DO count
    _write(p, "test_one PASSED\ntest_two PASSED\ntest_three FAILED\n")
    r = check_test_reproducibility(p)
    assert any("2/3" in n for n in r.notes), (
        "line-terminal status tokens no longer counted: %s" % r.notes)


# ---------- LA-818 ----------

def test_hostname_difference_is_not_scored():
    base = {"python_version": "3.11.0", "os": "Linux", "cpu": "x86_64",
            "git_commit": "abc", "git_dirty": "False", "packages": "a==1"}
    a = dict(base, hostname="build-host-1", timestamp="t1")
    b = dict(base, hostname="build-host-2", timestamp="t2")
    identical, diffs = compare_environments(a, b)
    assert identical and not diffs, (
        "hostname/timestamp-only difference scored as nondeterminism: %s" % diffs)
    assert environment_fingerprint(a) == environment_fingerprint(b)


def test_real_difference_still_detected():
    a = {"python_version": "3.11.0", "hostname": "h1", "packages": "a==1"}
    b = {"python_version": "3.12.0", "hostname": "h1", "packages": "a==1"}
    identical, diffs = compare_environments(a, b)
    assert not identical and "python_version" in diffs
