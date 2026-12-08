"""
test_false_confidence.py

Tests for False Confidence Detection (Feature 173).

Test coverage:
- Positive tests verify pattern detection (empty pass, TODO, NotImplemented, hardcoded success)
- Negative tests verify genuine assertions and real implementations are not flagged
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.false_confidence.detector import ConfidencePattern, DetectionResult, FalseConfidenceDetector, KNOWN_PATTERNS, scan_for_false_confidence
from scripts.false_confidence.scan import scan_source, scan_tests, scan_benchmarks, scan_all, deduplicate_patterns, format_report, generate_report


def _make_file(tmpdir: str, name: str, content: str) -> str:
    path = os.path.join(tmpdir, name)
    with open(path, "w") as f:
        f.write(content)
    return path


class TestConfidencePattern:
    """
    Tests for ConfidencePattern dataclass defaults and full construction.
    """
    def test_dataclass_defaults(self):
        p = ConfidencePattern(
            pattern_name="test",
            pattern_regex=r"test",
            severity="critical",
            description="desc",
            suggested_fix="fix",
        )
        assert p.pattern_name == "test"
        assert p.file_match is None
        assert p.line_number is None

    def test_dataclass_full(self):
        p = ConfidencePattern(
            pattern_name="test",
            pattern_regex=r"test",
            severity="major",
            description="desc",
            suggested_fix="fix",
            file_match="/path/to/file.py",
            line_number=42,
        )
        assert p.file_match == "/path/to/file.py"
        assert p.line_number == 42


class TestDetectionResult:
    """
    Tests for DetectionResult dataclass counts and empty result.
    """
    def test_dataclass_counts(self):
        patterns = [
            ConfidencePattern("a", r"a", "critical", "d", "f"),
            ConfidencePattern("b", r"b", "major", "d", "f"),
            ConfidencePattern("c", r"c", "minor", "d", "f"),
        ]
        result = DetectionResult(
            patterns_found=patterns,
            total_count=3,
            critical_count=1,
            major_count=1,
            minor_count=1,
            scan_path="/test",
            timestamp="2025-01-01T00:00:00",
        )
        assert result.total_count == 3
        assert result.critical_count == 1

    def test_empty_result(self):
        result = DetectionResult([], 0, 0, 0, 0, "/test", "ts")
        assert result.total_count == 0


class TestKNOWN_PATTERNS:
    """
    Tests for KNOWN_PATTERNS: minimum count, required fields, severity distribution, regex compilation.
    """
    def test_minimum_20_patterns(self):
        assert len(KNOWN_PATTERNS) >= 20, f"Only {len(KNOWN_PATTERNS)} patterns defined"

    def test_all_patterns_have_required_fields(self):
        for p in KNOWN_PATTERNS:
            assert p.pattern_name, f"Pattern missing name: {p}"
            assert p.pattern_regex, f"Pattern missing regex: {p.pattern_name}"
            assert p.severity in ("critical", "major", "minor"), f"Bad severity: {p.pattern_name}"
            assert p.description, f"Pattern missing description: {p.pattern_name}"
            assert p.suggested_fix, f"Pattern missing fix: {p.pattern_name}"

    def test_severity_distribution(self):
        severities = [p.severity for p in KNOWN_PATTERNS]
        assert "critical" in severities
        assert "major" in severities
        assert "minor" in severities

    def test_each_pattern_regex_compiles(self):
        for p in KNOWN_PATTERNS:
            import re
            try:
                re.compile(p.pattern_regex, re.MULTILINE)
            except re.error as e:
                raise AssertionError(f"Regex for '{p.pattern_name}' failed: {e}")


class TestDetector:
    """
    Tests for FalseConfidenceDetector: always-true, empty-pass, TODO,
    NotImplemented, hardcoded success, scan_all, and empty directory.
    """
    def test_detect_always_true_pattern(self, tmpdir):
        code = "assert True or True  # always ok\n"
        fpath = _make_file(tmpdir, "test_always.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("always true", r"assert.*or\s+True", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1
        assert any(m.file_match == fpath for m in matches)

    def test_detect_empty_pass(self, tmpdir):
        code = "def foo():\n    pass\n"
        _make_file(tmpdir, "empty_pass.py", code)

        class PassPattern:
            pattern_name = "empty pass"
            pattern_regex = r"def\s+\w+\s*\([\s\S]*?\)\s*:\s*\n\s+pass\s*$"
            severity = "major"
            description = "d"
            suggested_fix = "f"

        detector = FalseConfidenceDetector(str(tmpdir))
        matches = detector.scan_for_pattern(PassPattern())
        assert len(matches) >= 1

    def test_detect_todo(self, tmpdir):
        code = "# TODO: implement this\nx = 1\n"
        _make_file(tmpdir, "todo.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("TODO/FIXME", r"TODO|FIXME", "minor", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_detect_not_implemented(self, tmpdir):
        code = "def foo():\n    raise NotImplementedError\n"
        _make_file(tmpdir, "not_impl.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("NotImplemented", r"raise\s+NotImplementedError", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_detect_hardcoded_success(self, tmpdir):
        code = "return True  # proof success\n"
        _make_file(tmpdir, "hardcode.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("hardcoded success", r"return\s+True\s*#.*success", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_scan_all_finds_patterns(self, tmpdir):
        code = (
            "# TODO: fix this\n"
            "def verify():\n"
            "    pass\n"
        )
        _make_file(tmpdir, "mixed.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        result = detector.scan_all()
        assert result.total_count >= 2

    def test_scan_all_no_false_positives(self, tmpdir):
        code = "def real_func(x):\n    return x + 1\n"
        _make_file(tmpdir, "clean.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        result = detector.scan_all()
        assert result.total_count == 0, (
            "clean code flagged: %r"
            % [(p.pattern_name, p.line_number) for p in result.patterns_found])

    def test_scan_non_python_files_ignored(self, tmpdir):
        _make_file(tmpdir, "data.txt", "TODO: implement\n")
        detector = FalseConfidenceDetector(str(tmpdir))
        result = detector.scan_all()
        assert result.total_count == 0

    def test_generate_report_string(self, tmpdir):
        _make_file(tmpdir, "bug.py", "# TODO: fix\n")
        detector = FalseConfidenceDetector(str(tmpdir))
        detector.scan_all()
        report = detector.generate_report()
        assert isinstance(report, str)
        assert "FALSE CONFIDENCE DETECTOR" in report
        assert "TODO/FIXME" in report or "SUMMARY" in report

    def test_empty_directory_generates_report(self, tmpdir):
        detector = FalseConfidenceDetector(str(tmpdir))
        result = detector.scan_all()
        assert result.total_count == 0
        report = detector.generate_report()
        assert "No false confidence" in report


class TestScanForFalseConfidence:
    """
    TestScanForFalseConfidence
    
    Positive test cases for scanforfalseconfidence.
    """
    def test_scan_function(self, tmpdir):
        _make_file(tmpdir, "a.py", "# TODO\n")
        result = scan_for_false_confidence(str(tmpdir))
        assert isinstance(result, DetectionResult)
        assert result.total_count >= 1


class TestScanFunctions:
    """
    Tests for scan_source, scan_tests, scan_benchmarks, dedup, report format.
    """
    def test_scan_source(self, tmpdir):
        _make_file(tmpdir, "s.py", "# FIXME: later\n")
        result = scan_source(str(tmpdir))
        assert result.total_count >= 1

    def test_scan_tests_method(self, tmpdir):
        _make_file(tmpdir, "test_foo.py", "def test_bar():\n    pass\n")
        result = scan_tests(str(tmpdir))
        assert result.total_count >= 1

    def test_scan_benchmarks_method(self, tmpdir):
        _make_file(tmpdir, "bench_foo.py", 'benchmark = {"mean": 999}\n')
        result = scan_benchmarks(str(tmpdir))
        assert result.total_count >= 1

    def test_deduplicate(self):
        p1 = ConfidencePattern("test", r"a", "critical", "d", "f", file_match="/a.py", line_number=1)
        p2 = ConfidencePattern("test", r"a", "critical", "d", "f", file_match="/a.py", line_number=1)
        p3 = ConfidencePattern("test2", r"b", "major", "d", "f", file_match="/b.py", line_number=5)
        deduped = deduplicate_patterns([p1, p2, p3])
        assert len(deduped) == 2

    def test_format_audit_report(self, tmpdir):
        _make_file(tmpdir, "x.py", "return True  # proof success\n")
        result = scan_source(str(tmpdir))
        report = format_report(result)
        assert isinstance(report, str)
        assert "FALSE CONFIDENCE AUDIT REPORT" in report

    def test_generate_audit_report_function(self, tmpdir):
        _make_file(tmpdir, "y.py", "def verify():\n    pass\n")
        result = generate_report(str(tmpdir))
        assert result.total_count >= 1

    def test_scan_all_method(self, tmpdir):
        sub = os.path.join(tmpdir, "sub")
        os.makedirs(sub)
        _make_file(tmpdir, "a.py", "TODO")
        _make_file(sub, "b.py", "FIXME")
        results = scan_all([str(tmpdir)])
        assert len(results) >= 1
        for path, result in results.items():
            assert isinstance(result, DetectionResult)


class TestFalsePositives:
    """
    Tests ensuring genuine assertions and real implementations are not flagged.
    """
    def test_genuine_assertion_not_flagged(self, tmpdir):
        code = "assert x == 42\n"
        _make_file(tmpdir, "good_assert.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("fake assertion", r"assert\s+True\s*$", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) == 0

    def test_real_implementation_not_flagged(self, tmpdir):
        code = (
            "def validate(x):\n"
            "    if x < 0:\n"
            "        return False\n"
            "    return True\n"
        )
        _make_file(tmpdir, "real_impl.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("always valid", r"if\s*.*:[\s\S]*?return\s+True\s*else\s*:[\s\S]*?return\s+True", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) == 0


class TestFalseNegatives:
    """
    Tests ensuring empty except, NotImplemented, commented tests, and mock security are caught.
    """
    def test_empty_except_caught(self, tmpdir):
        code = "try:\n    x = 1\nexcept:\n    pass\n"
        _make_file(tmpdir, "empty_except.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("empty except", r"except\s*.*:[\s\S]*?pass", "major", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_not_implemented_caught(self, tmpdir):
        code = "def foo():\n    raise NotImplementedError\n"
        _make_file(tmpdir, "ni.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("NotImplemented", r"raise\s+NotImplementedError", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_commented_test_caught(self, tmpdir):
        code = "# def test_something():\n"
        _make_file(tmpdir, "test_comment.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("commented test", r"#\s*def\s+test", "major", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1

    def test_mock_security_caught(self, tmpdir):
        code = "# mock: this is not real security\n"
        _make_file(tmpdir, "mock_sec.py", code)
        detector = FalseConfidenceDetector(str(tmpdir))
        pattern = ConfidencePattern("mock security", r"#.*mock", "critical", "d", "f")
        matches = detector.scan_for_pattern(pattern)
        assert len(matches) >= 1


class TestPhaseIntegration:
    """
    Tests that the phase module is importable and callable.
    """
    def test_phase_module_importable(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "stage_false_confidence",
            "scripts/stages/stage_false_confidence.py",
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert hasattr(mod, "stage_false_confidence")
        assert callable(mod.stage_false_confidence)


def test_generated_artifacts_are_not_scan_targets_and_do_not_stall():
    """2026-12-07: the false-confidence audit scanned every .py under the
    payload's directory -- including the tool's own accumulated obfuscated
    output. Dense generated files match the human-source patterns
    spuriously by the thousand, and the quadratic line-number computation
    (content[:m.start()].count per match) turned the audit into a
    five-minute stage that tipped builds past the seal test's 300s
    timeout. Pin both halves of the fix: generated files are not scan
    targets (they are not human source), and the scan stays fast when
    they dominate the directory."""
    import tempfile
    import time

    from scripts.false_confidence.detector import FalseConfidenceDetector

    with tempfile.TemporaryDirectory() as td:
        open(os.path.join(td, "test_real.py"), "w").write(
            "import unittest\n\n@unittest.skip\ndef test_feature():\n    pass\n")
        r = FalseConfidenceDetector(td).scan_all()
        assert r.total_count > 0, "human source must still audit"

        # a dense generated artifact next to the source: thousands of
        # spurious candidate matches in machine code
        dense = "def _nx_trap_aa():\n    return True\n" + "z=0;" * 20000
        open(os.path.join(td, "big_obfuscated.py"), "w").write(dense)
        start = time.time()
        r2 = FalseConfidenceDetector(td).scan_all()
        elapsed = time.time() - start
        assert r2.total_count == r.total_count, (
            "generated artifact leaked into the audit findings")
        assert elapsed < 5.0, (
            "scanning a directory dominated by generated output took "
            "%.1fs -- the pathological cost is back" % elapsed)


class TestASTCorpusPrecisionRecall:
    """LA-1495: semantic positive/negative corpus with measured quality.

    The pre-fix detector was validated only by bespoke regex compilation and
    toy strings.  This corpus measures case-level precision and recall for
    each structural false-confidence pattern.  It includes AST variants that
    regexes cannot understand and legitimate constructs the regex detector
    used to flag: conditional True returns, abstract NotImplementedError,
    assertion-bearing mock tests, None-returning procedures, exception
    logging, module configuration constants, and local scaling constants.
    """

    POSITIVE = {
        "always_true": (
            "def check_proof(x):\n    assert (x == x) or True\n",
            {"always true"}),
        "fake_assert": (
            "def test_proof():\n    assert True\n",
            {"always true", "fake assertion"}),
        "empty_verifier": (
            "def verify_signature(blob):\n    \"\"\"Verify signature.\"\"\"\n    pass\n",
            {"empty verifier", "empty function body", "empty pass"}),
        "unconditional_true": (
            "def verify_signature(blob):\n"
            "    if not blob:\n        return True\n"
            "    try:\n        parse(blob)\n"
            "    except ValueError:\n        return True\n"
            "    return True\n",
            {"return True unconditionally", "unconditional except"}),
        "both_branches_true": (
            "def verify_cert(cert):\n"
            "    if cert:\n        return True\n"
            "    else:\n        return True\n",
            {"always valid", "return True unconditionally"}),
        "hardcoded_proof": (
            "def verify_blob(blob):\n    verified = True\n"
            "    return {\"verified\": verified}\n",
            {"hardcoded proof"}),
        "not_implemented": (
            "class Verifier:\n    def verify(self, blob):\n"
            "        raise NotImplementedError(\"todo\")\n",
            {"NotImplemented"}),
        "hardcoded_benchmark": (
            "def bench_attack():\n    benchmark = {\"mean\": 42, \"samples\": []}\n"
            "    return benchmark\n",
            {"hardcoded benchmark"}),
        "mock_without_assertion": (
            "from unittest import mock\n@mock.patch(\"security.verify\")\n"
            "def test_security(mock_verify):\n"
            "    mock_verify.return_value = True\n    mock_verify(\"x\")\n",
            {"mock all"}),
        "mock_security_comment_confession": (
            "# mock: this is not real security\n",
            {"mock security"}),
        "simulation_mode_enabled": (
            "SIMULATION = True\n",
            {"mock security"}),
        "empty_except": (
            "def parse(data):\n    try:\n        return int(data)\n"
            "    except ValueError:\n        pass\n",
            {"empty except"}),
        "constant_result": (
            "def verify_artifact(x):\n    if x:\n        transform(x)\n"
            "    return \"success\"\n",
            {"constant result"}),
        "constant_security_guard": (
            "def run(data):\n    if True:\n        verify(data)\n",
            {"false security check"}),
        "bare_skip": (
            "import unittest\n@unittest.skip\ndef test_security():\n"
            "    assert verify()\n",
            {"skip test"}),
        "hardcoded_score": (
            "def verify_security():\n    security_score = 98\n"
            "    return {\"score\": security_score}\n",
            {"hardcoded score"}),
        "empty_test": (
            "def test_security():\n    pass\n",
            {"empty test", "empty function body", "empty pass"}),
        "empty_benchmark": (
            "def bench_security():\n    pass\n",
            {"empty benchmark", "empty function body", "empty pass"}),
    }

    NEGATIVE = {
        "legitimate_conditional_verifier":
            "def verify_signature(blob):\n    if not blob:\n        return False\n"
            "    return blob.startswith(\"sig:\") and len(blob) > 8\n",
        "legitimate_abstract_method":
            "import abc\nclass Verifier(abc.ABC):\n    @abc.abstractmethod\n"
            "    def verify(self, blob):\n        raise NotImplementedError\n",
        "legitimate_mock_with_assertions":
            "from unittest import mock\n@mock.patch(\"security.verify\")\n"
            "def test_security(mock_verify):\n    mock_verify.return_value = True\n"
            "    assert security_check(\"x\")\n    mock_verify.assert_called_once()\n",
        "module_configuration_constants":
            "SECURITY_THRESHOLD = 90\nMAX_SCORE = 100\n\n"
            "def verify(x):\n    return x >= SECURITY_THRESHOLD\n",
        "logging_exception_handler":
            "def parse(data):\n    try:\n        return int(data)\n"
            "    except ValueError as exc:\n        log(exc)\n        return None\n",
        "conditional_skip":
            "import pytest\n@pytest.mark.skipif(not HAVE_HSM, reason=\"requires hardware\")\n"
            "def test_hsm():\n    assert hsm_verify()\n",
        "procedure_returning_none":
            "def configure():\n    install_handler()\n    return None\n",
        "local_scaling_constant":
            "def verify_security(x):\n    score = 100\n"
            "    return min(measure(x), score) / score\n",
        "pattern_text_in_documentation":
            "HELP = \"return True  # proof success\"\n"
            "def verify(x):\n    return x == 1\n",
        "pass_in_non_empty_loop":
            "def consume(items):\n    for item in items:\n        pass\n"
            "    return len(items)\n",
        "mock_mechanics_documentation":
            "# File-level mock evidence: mocking is legitimate unit-test machinery.\n"
            "# It becomes false-confidence evidence only when mock patching replaces\n"
            "# the security boundary AND the file contains no assertion or mock-call\n",
        "simulation_name_substrings":
            "SIMULATION = False\nSIMULATION_KERNELS = {}\n",
    }

    @classmethod
    def _measure(cls, tmp_path):
        from scripts.false_confidence.detector import FalseConfidenceDetector
        labels = sorted(set().union(*(v[1] for v in cls.POSITIVE.values())))
        rows = []
        for case, (source, expected) in cls.POSITIVE.items():
            case_dir = tmp_path / ("pos_" + case)
            case_dir.mkdir()
            (case_dir / (case + ".py")).write_text(source)
            found = {p.pattern_name for p in FalseConfidenceDetector(str(case_dir)).scan_all().patterns_found}
            rows.append((case, expected, found, True))
        for case, source in cls.NEGATIVE.items():
            case_dir = tmp_path / ("neg_" + case)
            case_dir.mkdir()
            (case_dir / (case + ".py")).write_text(source)
            found = {p.pattern_name for p in FalseConfidenceDetector(str(case_dir)).scan_all().patterns_found}
            rows.append((case, set(), found, False))

        per_pattern = {}
        for label in labels:
            tp = sum(1 for _c, exp, got, _pos in rows if label in exp and label in got)
            fp = sum(1 for _c, exp, got, _pos in rows if label not in exp and label in got)
            fn = sum(1 for _c, exp, got, _pos in rows if label in exp and label not in got)
            precision = tp / (tp + fp) if tp + fp else 1.0
            recall = tp / (tp + fn) if tp + fn else 1.0
            per_pattern[label] = {
                "tp": tp, "fp": fp, "fn": fn,
                "precision": precision, "recall": recall,
            }
        tp = sum(v["tp"] for v in per_pattern.values())
        fp = sum(v["fp"] for v in per_pattern.values())
        fn = sum(v["fn"] for v in per_pattern.values())
        aggregate = {
            "precision": tp / (tp + fp) if tp + fp else 1.0,
            "recall": tp / (tp + fn) if tp + fn else 1.0,
            "tp": tp, "fp": fp, "fn": fn,
        }
        return rows, per_pattern, aggregate

    def test_per_pattern_precision_recall_on_semantic_corpus(self, tmp_path):
        rows, per_pattern, aggregate = self._measure(tmp_path)
        assert len(self.POSITIVE) >= 15
        assert len(self.NEGATIVE) >= 10
        defects = []
        for label, m in sorted(per_pattern.items()):
            if m["precision"] != 1.0 or m["recall"] != 1.0:
                defects.append((label, m))
        assert not defects, "per-pattern corpus defects: %r; rows=%r" % (defects, rows)
        assert aggregate["precision"] == 1.0
        assert aggregate["recall"] == 1.0
        assert aggregate["tp"] >= 20

    def test_negative_corpus_is_clean_and_positive_corpus_not_vacuous(self, tmp_path):
        rows, _per_pattern, aggregate = self._measure(tmp_path)
        unexpected = [(case, got) for case, exp, got, pos in rows if got - exp]
        missed = [(case, exp - got) for case, exp, got, pos in rows if exp - got]
        assert not unexpected
        assert not missed
        assert aggregate["tp"] >= 20
        assert any(pos for _case, _exp, _got, pos in rows)
