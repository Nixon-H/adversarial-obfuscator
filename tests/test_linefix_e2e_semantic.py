"""LA-672 regression pins: semantic multi-artifact end-to-end smoke evidence."""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.lint.e2e_build_check import (  # noqa: E402
    E2E_DONE,
    E2E_TAG,
    PAYLOAD,
    _discover_artifacts,
    _oracle_output,
    _semantic_lines,
    _validate_artifacts,
)


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _oracle(tmp_path):
    source = tmp_path / "oracle.py"
    source.write_text(PAYLOAD, encoding="utf-8")
    return _oracle_output(str(source), str(tmp_path), dict(os.environ))


def test_payload_oracle_has_structured_nontrivial_semantics(tmp_path):
    """Positive control: the live oracle is well formed and not marker-only."""
    lines = _oracle(tmp_path)
    assert len(lines) == 2
    assert lines[1] == E2E_DONE
    snapshot = json.loads(lines[0][len(E2E_TAG):])
    assert snapshot["fibonacci"] == [0, 1, 1, 2, 3, 5, 8, 13]
    assert snapshot["closure"] == 42
    assert snapshot["accumulator"] == 10
    assert snapshot["exception"] == "ZeroDivisionError"
    assert snapshot["comprehension"] == [1, 9, 25]
    assert len(snapshot) >= 8


def test_discovery_returns_every_artifact_variant_not_one_arbitrary_class(tmp_path):
    src = tmp_path / "src"
    expected = [
        src / "payload_protected_Packed.py",
        src / "payload_protected_dbg_Packed.py",
        src / "dist-staging" / "payload-1" / "payload_protected.py",
        src / "dist-staging" / "payload-1" / "payload_protected_dbg.py",
    ]
    for path in expected:
        _write(path, "# artifact\n")
    _write(src / "payload.py", "print('plain source is not an artifact')\n")
    _write(src / "dist" / "notes.py", "# unrelated\n")

    found = _discover_artifacts(str(src))
    assert set(found) == {str(p) for p in expected}
    assert len(found) == 4, found
    assert found == sorted(found)


def test_validation_accepts_correct_sibling_artifacts(tmp_path):
    expected = _oracle(tmp_path)
    good1 = tmp_path / "payload_protected.py"
    good2 = tmp_path / "payload_protected_dbg.py"
    for artifact in (good1, good2):
        artifact.write_text(PAYLOAD, encoding="utf-8")

    failures = _validate_artifacts(
        [str(good1), str(good2)], expected, str(tmp_path), dict(os.environ))
    assert failures == []


def test_marker_only_and_wrong_semantics_fail_even_when_first_artifact_is_good(tmp_path):
    """Negative control for both LA-672 halves.

    A correct first artifact must not shield later siblings, and a bare E2E-OK
    marker must not satisfy the semantic oracle.
    """
    expected = _oracle(tmp_path)
    good = tmp_path / "aa_protected.py"
    marker_only = tmp_path / "bb_protected.py"
    wrong = tmp_path / "cc_protected_dbg.py"
    good.write_text(PAYLOAD, encoding="utf-8")
    marker_only.write_text("print('E2E-OK')\n", encoding="utf-8")
    wrong.write_text(
        "print('%s{\"accumulator\":11}')\nprint('E2E-OK')\n" % E2E_TAG,
        encoding="utf-8")

    failures = _validate_artifacts(
        [str(good), str(marker_only), str(wrong)], expected,
        str(tmp_path), dict(os.environ))
    text = "\n".join(failures)
    assert "bb_protected.py" in text
    assert "cc_protected_dbg.py" in text
    assert "aa_protected.py" not in text
    assert "semantic mismatch" in text


def test_crashing_artifact_reports_exit_status_and_stdout(tmp_path):
    expected = _oracle(tmp_path)
    crashing = tmp_path / "bad_protected.py"
    crashing.write_text(
        "import sys\nprint('partial stdout')\nsys.exit(7)\n",
        encoding="utf-8")
    failures = _validate_artifacts(
        [str(crashing)], expected, str(tmp_path), dict(os.environ))
    assert len(failures) == 1
    assert "rc=7" in failures[0]
    assert "partial stdout" in failures[0]


def test_semantic_line_extraction_requires_exact_structured_shape():
    stdout = "noise\n%s{}\n%s\n" % (E2E_TAG, E2E_DONE)
    lines = _semantic_lines(stdout)
    assert lines == [E2E_TAG + "{}", E2E_DONE]
