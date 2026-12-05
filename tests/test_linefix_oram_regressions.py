"""LA-030 regression pins: ORAM annotation must provably preserve program
semantics; detection must scan only real comments."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import io
import contextlib


def _run(src):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(src, '<t>', 'exec'), {})
    return buf.getvalue()


def test_multiline_string_value_not_corrupted():
    """The pre-fix defect: annotation inserted into an open string literal,
    silently changing the secret value itself."""
    from irgen.oram import annotate_oram_variables as ann
    src = 'x = """secret\nline2"""\nprint(repr(x))\n'
    out = ann(src, ["x"])
    assert _run(out) == _run(src)


def test_unsafe_annotation_declined():
    from irgen.oram import annotate_oram_variables as ann
    src = 'x = """secret\nline2"""\n'
    out = ann(src, ["x"])
    assert 'oram' not in out


def test_normal_annotation_still_applies():
    """Feature preservation: safe annotations are not lost."""
    from irgen.oram import annotate_oram_variables as ann
    out = ann('x = 1\nprint(x)\n', ["x"])
    assert '# oram: x' in out


def test_annotation_semantics_identical():
    from irgen.oram import annotate_oram_variables as ann
    src = 'x = 41 + 1\nprint(x)\n'
    assert _run(ann(src, ["x"])) == _run(src)


def test_annotate_detect_round_trip():
    from irgen.oram import annotate_oram_variables as ann, detect_oram_annotations as det
    out = ann('x = 1\ny = 2\n', ["x", "y"])
    detected = det(out)
    assert "x" in detected and "y" in detected


def test_detect_ignores_string_literals():
    from irgen.oram import detect_oram_annotations as det
    assert det('msg = "use # oram: passwd here"\n') == []


def test_detect_ignores_prose_comments():
    from irgen.oram import detect_oram_annotations as det
    assert det('# use # oram: the password variable here\n') == []


def test_detect_rejects_non_identifiers():
    from irgen.oram import detect_oram_annotations as det
    assert det('x = 1  # oram: 123abc\n') == []


def test_detect_real_annotation():
    from irgen.oram import detect_oram_annotations as det
    assert det('x = 1  # oram: secret_key\n') == ["secret_key"]
