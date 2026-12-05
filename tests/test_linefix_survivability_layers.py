"""LA-508: survivability assumed every protection layer active by default.

config={} ran all four layer probes regardless of the actual build,
contaminating the index with evidence about protections that never ran.
Layers are now explicit-config or artifact-evidence detected.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_default_true_layer_flags():
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "survivability.py"), encoding="utf-8").read()
    assert "layer_flags.get('watermark', True)" not in src
    assert "layer_flags.get('cfg', True)" not in src, \
        "default-true layer activation must never come back"


def test_plain_artifact_no_layers(tmp_path):
    from scripts.evaluation.survivability import SurvivabilityIndex
    plain = tmp_path / "plain.py"
    plain.write_text("x = 1\nprint(x)\n")
    res = SurvivabilityIndex().measure(str(plain), {})
    assert getattr(res, "active_layers", None) == [], \
        "plain artifact must not report phantom active layers"


def test_evidence_detection_works(tmp_path):
    from scripts.evaluation.survivability import SurvivabilityIndex
    wm = tmp_path / "wm.py"
    wm.write_text('_wm_marker = "watermark"\nx = 1\n')
    res = SurvivabilityIndex().measure(str(wm), {})
    assert "watermark" in res.active_layers


def test_explicit_config_honored(tmp_path):
    """No feature removal: explicit config still drives activation."""
    from scripts.evaluation.survivability import SurvivabilityIndex
    art = tmp_path / "a.py"
    art.write_text("x = 1\n")
    res = SurvivabilityIndex().measure(str(art), {"layers": {"cfg": True, "watermark": False}})
    assert "cfg" in res.active_layers
    assert "watermark" not in res.active_layers
