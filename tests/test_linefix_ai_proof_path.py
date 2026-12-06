"""LA-479 regression pins: model names cannot redirect output paths."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.evaluation.ai_proof import _safe_model_filename  # noqa: E402


def test_normal_names_pass_through():
    assert _safe_model_filename("deepseek-v4.1-flash") == "deepseek-v4.1-flash"
    assert _safe_model_filename("org/model") == "org_model"


def test_separators_neutralized():
    for evil in ("../evil", "../../etc/passwd", "a/b/c", "x\\y"):
        safe = _safe_model_filename(evil)
        assert "/" not in safe
        assert "\\" not in safe
        assert safe not in (".", "..")


def test_dotdot_component_impossible():
    with pytest.raises(ValueError):
        _safe_model_filename("..")


def test_empty_after_strip_rejected_or_safe():
    try:
        safe = _safe_model_filename("///")
        assert safe and "/" not in safe
    except ValueError:
        pass  # loud rejection is also correct


def test_output_stays_in_flat_namespace(tmp_path):
    # end-to-end shape: the composed path resolves INSIDE out_dir
    safe = _safe_model_filename("../escape")
    composed = (tmp_path / f"{safe}_sample.py").resolve()
    assert composed.parent == tmp_path.resolve()
