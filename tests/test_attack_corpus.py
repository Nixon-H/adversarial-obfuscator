"""
test_attack_corpus.py

Tests for Attack Corpus (Feature 197).

Test coverage:
- Positive tests verify scanning for bypass, deobfuscation, proof failure, replay, symbolic failure
- Negative tests verify empty directories, clean files, binary files, nonexistent reports
"""
from __future__ import annotations

import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestAttackCorpus:
    """
    TestAttackCorpus
    
    Positive test cases for attackcorpus.
    """
    def test_corpus_scan_codebase_finds_bypass(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "test_bypass.py")
            with open(fpath, "w") as f:
                f.write("# this is a bypass attempt\nx = 1\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            bypass_entries = [e for e in corpus.entries if e.category == "Bypass"]
            assert len(bypass_entries) >= 1

    def test_corpus_scan_codebase_finds_deobfuscation(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "deobfuscat.py")
            with open(fpath, "w") as f:
                f.write("def deobfuscate():\n    pass\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            entries = [e for e in corpus.entries if e.category == "Deobfuscation"]
            assert len(entries) >= 1

    def test_corpus_scan_codebase_finds_proof_failure(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "proof_fail.py")
            with open(fpath, "w") as f:
                f.write("proof.fail = True  # soundness violated\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            entries = [e for e in corpus.entries if e.category == "Proof Failure"]
            assert len(entries) >= 1

    def test_corpus_scan_codebase_finds_replay(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "replay_attack.py")
            with open(fpath, "w") as f:
                f.write("# capture.attack replay\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            entries = [e for e in corpus.entries if e.category == "Replay Attack"]
            assert len(entries) >= 1

    def test_corpus_scan_codebase_finds_symbolic_failure(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "z3_fail.py")
            with open(fpath, "w") as f:
                f.write("symbolic.fail = True\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            entries = [e for e in corpus.entries if e.category == "Symbolic Failure"]
            assert len(entries) >= 1

    def test_corpus_scan_test_files(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            tests_dir = os.path.join(td, "tests")
            os.makedirs(tests_dir)
            fpath = os.path.join(tests_dir, "test_adversarial.py")
            with open(fpath, "w") as f:
                f.write("def test_attack():\n    pass\n")
            corpus = AttackCorpus()
            corpus.scan_test_files(td)
            assert len(corpus.entries) >= 1

    def test_corpus_scan_attack_report(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            report_path = os.path.join(td, "attack_report.md")
            with open(report_path, "w") as f:
                f.write(
                    "## F167: Reality Score\n\n"
                    "| **BYPASS** | Result | **HIGH** |\n"
                    "|--------|--------|----------|\n"
                    "**Fix:** Validate scores\n"
                )
            corpus = AttackCorpus()
            corpus.scan_attack_report(report_path)
            assert len(corpus.entries) >= 1

    def test_keyword_mentions_are_not_attack_categories(self):
        """LA-1391: lexical comments cannot become Bypass/Replay evidence."""
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "bypass.py")
            with open(fpath, "w") as f:
                f.write("# bypass\n")
            fpath2 = os.path.join(td, "replay.py")
            with open(fpath2, "w") as f:
                f.write("# replay\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            assert len(corpus.entries) == 2
            assert {e.evidence_kind for e in corpus.entries} == {"keyword_mention"}
            assert {e.severity for e in corpus.entries} == {"informational"}
            assert corpus.classify_entries() == {}
            assert corpus.severity_distribution() == {}
            assert corpus.to_dict()["total_attacks"] == 0
            assert corpus.to_dict()["keyword_mentions"] == 2

    def test_classify_entries_requires_documented_analysis(self):
        """The attack categories are reserved for documented attack analysis."""
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            report_path = os.path.join(td, "attack_report.md")
            with open(report_path, "w") as f:
                f.write(
                    "## F167: Reality Score\n\n"
                    "| **BYPASS** | Result | **HIGH** |\n"
                    "| **TAMPER** | Result | **MEDIUM** |\n"
                )
            corpus = AttackCorpus()
            corpus.scan_attack_report(report_path)
            cats = corpus.classify_entries()
            assert sorted(cats) == ["Bypass Attack", "Tamper Attack"]
            assert all(
                entry.evidence_kind == "documented_analysis"
                for entries in cats.values() for entry in entries
            )
            assert corpus.severity_distribution() == {"high": 1, "medium": 1}
            assert corpus.to_dict()["total_attacks"] == 2

    def test_severity_distribution(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "critical_bypass.py")
            with open(fpath, "w") as f:
                f.write("# critical bypass vulnerability\n")
            fpath2 = os.path.join(td, "low_evade.py")
            with open(fpath2, "w") as f:
                f.write("# low evade\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            dist = corpus.severity_distribution()
            assert isinstance(dist, dict)
            # LA-315 reconciliation: this test previously pinned the
            # keyword-census semantics -- every keyword mention entered
            # the severity distribution, making it a keyword-density
            # measurement rather than attack evidence.  Keyword mentions
            # are now informational and excluded; a scan that finds only
            # mentions yields an empty (honest) distribution.
            assert sum(dist.values()) == len([
                e for e in corpus.entries
                if e.evidence_kind != "keyword_mention"])

    def test_build_attack_corpus_function(self):
        from scripts.attack_corpus.corpus import build_attack_corpus
        result = build_attack_corpus()
        assert result["corpus_entries"] > 0, (
            "the repository scan found no attack entries; an empty result "
            "would make the corpus report meaningless")
        # LA-315 reconciliation: total_attacks counts documented attack
        # analysis, not the keyword census -- equality with corpus_entries
        # was the inflation this audit item documents.
        assert result["total_attacks"] <= result["corpus_entries"]
        assert "keyword_mentions" in result

    def test_oversized_generated_test_artifact_is_bounded(self, monkeypatch):
        from scripts.attack_corpus import corpus as corpus_module
        with tempfile.TemporaryDirectory() as td:
            tests_dir = os.path.join(td, "tests")
            os.makedirs(tests_dir)
            fpath = os.path.join(tests_dir, "generated_payload.py")
            with open(fpath, "w") as f:
                f.write("# attack bypass replay adversarial soundness\n")
            monkeypatch.setattr(corpus_module, "_MAX_SOURCE_SCAN_BYTES", 8)
            corpus = corpus_module.AttackCorpus()
            corpus.scan_test_files(td)
            assert len(corpus.entries) == 0

    def test_corpus_entry_dataclass(self):
        from scripts.attack_corpus.corpus import CorpusEntry
        entry = CorpusEntry(
            attack_id="AC-0001",
            category="Bypass",
            description="Test entry",
            severity="high",
            file_path="test.py",
            line_number=10,
        )
        d = entry.to_dict()
        assert d["attack_id"] == "AC-0001"
        assert d["severity"] == "high"


class TestAttackCorpusNegative:
    """
    TestAttackCorpusNegative
    
    Negative test cases — exercises error handling and edge cases for attackcorpusnegative.
    """
    def test_empty_directory(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            assert len(corpus.entries) == 0

    def test_no_matching_patterns(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "clean.py")
            with open(fpath, "w") as f:
                f.write("x = 1\ny = 2\n")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            assert len(corpus.entries) == 0

    def test_missing_attack_report(self, tmp_path):
        from scripts.attack_corpus.corpus import AttackCorpus
        corpus = AttackCorpus()
        corpus.scan_attack_report(str(tmp_path / "nonexistent_report.md"))
        assert len(corpus.entries) == 0

    def test_empty_test_directory(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            tests_dir = os.path.join(td, "tests")
            os.makedirs(tests_dir)
            corpus = AttackCorpus()
            corpus.scan_test_files(td)
            assert len(corpus.entries) == 0

    def test_binary_file_handling(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        with tempfile.TemporaryDirectory() as td:
            fpath = os.path.join(td, "data.bin")
            with open(fpath, "wb") as f:
                f.write(b"\x00\x01\x02\x03")
            corpus = AttackCorpus()
            corpus.scan_codebase(td)
            assert len(corpus.entries) == 0

    def test_unknown_severity_defaults_to_medium(self):
        from scripts.attack_corpus.corpus import AttackCorpus
        corpus = AttackCorpus()
        sev = corpus._infer_severity("bypass", "nothing special here")
        assert sev == "medium"
