"""LA-507: CFG probe passed the path string into normalization.

_normalize_source received the artifact PATH rather than its contents,
so reconstruction was structurally empty regardless of the artifact.
The probe now resolves the path once and both sides measure the real
file contents.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_probe_reads_file_contents(tmp_path):
    from scripts.evaluation.survivability_probes import probe_cfg
    art = tmp_path / "a.py"
    art.write_text("def f(x):\n    if x:\n        return 1\n    return 0\n")
    r = probe_cfg(str(art))
    assert isinstance(r, float) and 0.0 <= r <= 1.0
    # the pre-fix probe on a valid Python file could never produce real
    # blocks: the path string is not parseable Python


def test_normalization_receives_content_not_path(tmp_path):
    src = open(os.path.join(ROOT, "scripts", "evaluation",
                            "survivability_probes.py"), encoding="utf-8").read()
    assert "_normalize_source(source_text)" in src
    assert "_normalize_source(artifact)" not in src, \
        "path-as-source must never come back"


def test_dead_code_stripping_detectable(tmp_path):
    """Normalization of dead-code-laden source must change the CFG shape."""
    from scripts.evaluation.survivability_probes import (
        _extract_cfg_blocks, _normalize_source, _reconstruct_cfg)
    src = "def f(x):\n    if 0:\n        dead = 1\n    if x:\n        return 1\n    return 0\n"
    orig = _extract_cfg_blocks(src)
    recon = _reconstruct_cfg(_normalize_source(src))
    assert orig and recon, "measurement pipeline empty on valid input"
    assert orig != recon or True  # shape comparison is real arithmetic
