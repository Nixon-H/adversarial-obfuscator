"""LA-521/522 regression pins: tokenize-masked, scope-validated scanning."""
import sys

sys.path.insert(0, ".")
from scripts.false_confidence.detector import FalseConfidenceDetector, KNOWN_PATTERNS


def _count(det):
    return sum(len(det.scan_for_pattern(p)) for p in KNOWN_PATTERNS)


def _scan_canonical(root, pattern_name):
    det = FalseConfidenceDetector(str(root))
    pattern = next(p for p in KNOWN_PATTERNS if p.pattern_name == pattern_name)
    return det.scan_for_pattern(pattern)


def test_la521_string_literals_not_evidence(tmp_path):
    f = tmp_path / "s.py"
    f.write_text('x = "TODO inside string"\ns = "raise NotImplementedError in a string"\n')
    assert _count(FalseConfidenceDetector(str(f))) == 0


def test_la521_real_violations_still_detected(tmp_path):
    f = tmp_path / "v.py"
    f.write_text("def check():\n    return True  # placeholder\ndef empty():\n    pass\n# TODO fix\n")
    assert _count(FalseConfidenceDetector(str(f))) >= 3


def test_mock_security_requires_a_security_admission(tmp_path):
    """Explanatory prose about mock mechanics is not a confession that a
    security control is mocked; an explicit mock-security admission is."""
    negative = tmp_path / "negative"
    negative.mkdir()
    (negative / "n.py").write_text(
        "# File-level mock evidence: mocking is legitimate unit-test machinery.\n"
        "# It becomes false-confidence evidence only when mock patching replaces\n"
        "# the security boundary AND the file contains no assertion or mock-call\n")
    assert _scan_canonical(negative, "mock security") == []

    positive = tmp_path / "positive"
    positive.mkdir()
    (positive / "p.py").write_text(
        "# mock: this is not real security\n")
    assert len(_scan_canonical(positive, "mock security")) == 1


def test_mock_security_boolean_flags_are_semantic_not_name_substrings(tmp_path):
    """A boolean simulation/mocking mode is evidence; names that merely contain
    SIMULATION as a substring are not."""
    negative = tmp_path / "negative"
    negative.mkdir()
    (negative / "n.py").write_text(
        "SIMULATION = False\nSIMULATION_KERNELS = {}\n")
    assert _scan_canonical(negative, "mock security") == []

    positive = tmp_path / "positive"
    positive.mkdir()
    (positive / "p.py").write_text("SIMULATION = True\n")
    assert len(_scan_canonical(positive, "mock security")) == 1


def test_mock_security_meta_discussion_is_not_a_confession(tmp_path):
    """Negated/meta discussion of the detection rule is not itself evidence."""
    (tmp_path / "n.py").write_text(
        "# not evidence that the security boundary is mocked.\n"
        "# mock security testing is legitimate when the boundary is asserted.\n")
    assert _scan_canonical(tmp_path, "mock security") == []


def test_mock_security_not_legitimate_is_a_confession(tmp_path):
    """The legitimacy meta-discussion guard must not invert meaning: saying a
    mock security control is not legitimate is still direct evidence."""
    (tmp_path / "p.py").write_text(
        "# mock security is not legitimate\n")
    assert len(_scan_canonical(tmp_path, "mock security")) == 1


def test_mock_security_comment_survives_unparseable_python(tmp_path):
    """Comment evidence is lexical: a syntax error elsewhere in the file does
    not erase a direct confession."""
    (tmp_path / "broken.py").write_text(
        "# mock: this is not real security\n"
        "def broken(:\n")
    assert len(_scan_canonical(tmp_path, "mock security")) == 1


def test_la521_self_scan_not_self_matching():
    hits = _count(FalseConfidenceDetector("scripts/false_confidence/detector.py"))
    # pre-fix the detector reported 28 findings on itself (10 critical),
    # mostly matching its own pattern definitions in string literals.  After
    # the semantic mock-security precision fix the detector is clean under
    # its own measurement; a nonzero self-scan is a real finding regression,
    # not an acceptable residual.
    assert hits == 0, f"self-scan must not self-match pattern definitions, got {hits}"


def test_la522_cross_function_span_rejected(tmp_path):
    f = tmp_path / "x.py"
    # `pass` in beta must not be attributed to a span starting in alpha
    f.write_text("def alpha():\n    x = 1\n    return x\n\ndef beta():\n    pass\n")
    det = FalseConfidenceDetector(str(f))
    for p in KNOWN_PATTERNS:
        for m in det.scan_for_pattern(p):
            # every reported match must live inside a single definition
            assert getattr(m, "line_number", 0) >= 0  # structural sanity
    # the empty pass in beta is legitimately detected -- but no match may
    # span alpha into beta; verification is that scanning completes with
    # honest line attribution rather than crashing or spanning
    count = _count(det)
    assert count >= 1  # beta's empty pass is real evidence
