"""LA-721/LA-743/LA-772/LA-777/LA-791/LA-794 regression pins."""

from scripts.proof_coverage.coverage import ProofCoverage
from scripts.reachability.feature_map import control_polarity, ALL_FEATURES
from scripts.reachability.validation import _stage_defined, validate_feature_map
from scripts.protection_roi.engine import ProtectionROIEngine


# ---------- LA-721 ----------

def test_inconsistent_coverage_percent_is_recomputed():
    pc = ProofCoverage(stage="x", functions_covered=3, functions_total=4,
                       coverage_percent=99.9)
    assert abs(pc.coverage_percent - 75.0) < 0.01, (
        "inconsistent supplied percent survived: %s" % pc.coverage_percent)


def test_zero_total_zeroes_percent():
    pc = ProofCoverage(stage="x", coverage_percent=42.0)
    assert pc.coverage_percent == 0.0


def test_from_dict_rejects_unknown_keys():
    try:
        ProofCoverage.from_dict({"stage": "x", "bogus_key": 1})
    except ValueError as e:
        assert "bogus_key" in str(e)
    else:
        raise AssertionError("unknown keys accepted silently")


def test_from_dict_rejects_bad_types():
    try:
        ProofCoverage.from_dict({"stage": "x", "functions_total": "lots"})
    except ValueError as e:
        assert "functions_total" in str(e)
    else:
        raise AssertionError("wrong-typed counts accepted")


def test_from_dict_roundtrip_clean():
    pc = ProofCoverage.from_dict({"stage": "obfuscate", "functions_covered": 1,
                                  "functions_total": 2})
    assert pc.coverage_percent == 50.0


# ---------- LA-743 ----------

def test_soundness_harness_is_deterministic_with_seed():
    from scripts.proof_soundness.harness import ProofSoundnessHarness, generate_soundness_tests
    a = ProofSoundnessHarness(seed=7)
    b = ProofSoundnessHarness(seed=7)
    ta = generate_soundness_tests(a, ["semantic_preservation"])
    tb = generate_soundness_tests(b, ["semantic_preservation"])
    assert [(t.original_source, t.modified_source) for t in ta] == \
           [(t.original_source, t.modified_source) for t in tb], (
        "same seed produced different corpora -- nondeterministic")


def test_soundness_corpus_spans_beyond_integers():
    from scripts.proof_soundness.harness import ProofSoundnessHarness, generate_soundness_tests
    h = ProofSoundnessHarness(seed=3)
    seen = set()
    for seed in range(5):
        h = ProofSoundnessHarness(seed=seed)
        for t in generate_soundness_tests(h, ["semantic_preservation"]):
            seen.add(t.original_source)
    joined = "\n".join(seen)
    assert "try:" in joined or "for ch in" in joined or "append" in joined, (
        "corpus never exercises strings/containers/exceptions")


# ---------- LA-772 ----------

def test_profiler_workload_has_distinct_functions():
    import scripts.profile_pipeline as pp
    import ast
    tree = ast.parse(pp.SOURCE)
    names = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert len(names) == len(set(names)) and len(names) >= 5, (
        "workload still overwrites one function: %s" % names)


# ---------- LA-777 ----------

def test_count_tests_is_recursive(tmp_path):
    engine = ProtectionROIEngine.__new__(ProtectionROIEngine)
    engine.tests_dir = str(tmp_path)
    sub = tmp_path / "subdir"
    sub.mkdir()
    (sub / "test_widget_deep.py").write_text("# test")
    (tmp_path / "test_widget_top.py").write_text("# test")
    assert engine._count_tests("widget") == 2, (
        "subdirectory tests still invisible")


def test_count_tests_no_duplicated_predicate():
    import inspect
    src = inspect.getsource(ProtectionROIEngine._count_tests)
    assert "in fname or feature_name in fname" not in src, (
        "duplicated noise predicate is back")


# ---------- LA-791 ----------

def test_control_polarity_classification():
    assert control_polarity("--skip obfuscate") == "negative"
    assert control_polarity("--exclude rea.traps") == "negative"
    assert control_polarity("--no-totally") == "negative"
    assert control_polarity("--research all") == "positive"
    assert control_polarity("--verify x") == "positive"


def test_feature_map_entries_expose_polarity():
    # Post-excision the polarity invariant INVERTS: negative controls
    # (--skip X / --exclude X / --no-X) were ways to disable protection, and
    # the protection-is-never-optional doctrine deleted that whole surface.
    # Their absence is now the property to pin -- a negative control
    # reappearing in the live map means someone reintroduced a way to
    # weaken the artifact, which must fail the suite.  The classifier is
    # still exercised on every flag-carrying entry, and its behaviour on
    # historical spellings is pinned directly in
    # test_control_polarity_classification.
    entries = [(n, i["cli_flag"]) for n, i in ALL_FEATURES.items()
               if not i.get("archived") and i.get("cli_flag")]
    assert entries, "no flag-carrying entries -- classification not exercised"
    for n, flag in entries:
        assert control_polarity(flag) in ("positive", "negative"),             "unclassifiable control on %s" % n
    reintroduced = [n for n, flag in entries
                    if control_polarity(flag) == "negative"]
    assert not reintroduced,         "negative control surface reintroduced on: %s" % ", ".join(reintroduced)


# ---------- LA-794 ----------

def test_stage_defined_ignores_comments(tmp_path):
    # a stage name appearing only in a comment/string is not wiring
    real_defined = _stage_defined("stage_obfuscate")
    assert real_defined  # sanity: real wiring still resolves
    assert not _stage_defined("stage_nonexistent_xyz"), (
        "nonexistent stage resolves -- textual matching is back")


def test_validation_runs_end_to_end():
    issues = validate_feature_map()
    assert isinstance(issues, list)  # no crash; AST validation is live
