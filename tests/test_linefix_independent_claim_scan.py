"""LA-619 regression pins: non-duplicating, single-pass claim scan.

Pre-fix each keyword re-scanned every line of every file, so one exaggerated
line produced overlapping rows and scan cost multiplied by keyword count.  The
scanner now uses one exact-token trigger per line, emits one consolidated row
per line, and filters broad-word operational prose that is not a security
claim at all.
"""

import scripts.independent_review.reviewer as reviewer_mod
from scripts.independent_review.reviewer import IndependentReviewer


def _scan_text(tmp_path, text: str):
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    (scripts_dir / "sample.py").write_text(text, encoding="utf-8")
    return IndependentReviewer(root_dir=str(tmp_path)).check_claims()


def test_multi_keyword_claim_line_emits_one_consolidated_finding(tmp_path):
    findings = _scan_text(tmp_path, "# this is 100% secure and unbreakable\nx = 1\n")

    assert len(findings) == 1, "one source line must not fan out into duplicate rows"
    row = findings[0]
    assert row["line"] == 1
    assert row["keyword"] == "100%"
    assert row["keywords"] == ["100%", "secure", "unbreakable"]
    assert row["match_basis"] == "single_pass_exact_token_lexical_heuristic"
    assert "100% secure and unbreakable" in row["context"]


def test_modal_adversarial_never_and_protected_always_are_positive_controls(tmp_path):
    findings = _scan_text(
        tmp_path,
        "# attackers can never recover the key\n"
        "# the payload is always encrypted\n",
    )

    assert [f["keywords"] for f in findings] == [["never"], ["always"]]
    assert [f["line"] for f in findings] == [1, 2]


def test_broad_words_in_ordinary_or_negated_prose_do_not_claim(tmp_path):
    findings = _scan_text(
        tmp_path,
        "# the scheduler always closes file handles and never repeats work\n"
        "# provenance slots never invoke the compiler\n"
        "# this is not secure at all\n"
        "# insecure designs and perfectly normal operations\n",
    )

    assert findings == []


def test_negation_is_per_token_not_whole_line_suppression(tmp_path):
    findings = _scan_text(
        tmp_path,
        "# not secure yet but attackers can never recover the key\n",
    )

    assert len(findings) == 1
    assert findings[0]["keywords"] == ["never"], (
        "the negated secure disclaimer must be filtered while the independent "
        "positive never claim remains visible"
    )


def test_detector_pattern_tables_and_audit_discussion_are_not_claims(tmp_path):
    findings = _scan_text(
        tmp_path,
        'claim_text="provably secure"\n'
        'pattern_regex=r"impossible to reverse"\n'
        "# audit note: the historical overclaim said the system is secure\n",
    )

    assert findings == []


def test_trigger_scans_each_line_once_not_once_per_keyword(tmp_path, monkeypatch):
    line_count = 43
    real_pattern = reviewer_mod._CLAIM_TRIGGER_RE

    class CountingPattern:
        def __init__(self):
            self.count = 0

        def search(self, line):
            self.count += 1
            return real_pattern.search(line)

    counting = CountingPattern()
    monkeypatch.setattr(reviewer_mod, "_CLAIM_TRIGGER_RE", counting)
    text = "".join("value_%d = %d\n" % (i, i) for i in range(line_count))
    assert _scan_text(tmp_path, text) == []
    assert counting.count == line_count, (
        "scan cost must be files x lines, not files x lines x keywords"
    )


def test_exact_token_boundaries_reject_substring_false_positives(tmp_path):
    findings = _scan_text(
        tmp_path,
        "# provenance is recorded here\n"
        "# insecure configuration example\n"
        "# securedowngrade is an identifier-like token\n",
    )

    assert findings == [], "provenance/insecure substrings are not proven/secure claims"


def test_real_tree_has_no_duplicate_file_line_rows():
    findings = IndependentReviewer().check_claims()
    locations = [(f["file"], f["line"]) for f in findings]
    assert len(locations) == len(set(locations))
    assert all(isinstance(f.get("keywords"), list) and f["keywords"] for f in findings)
