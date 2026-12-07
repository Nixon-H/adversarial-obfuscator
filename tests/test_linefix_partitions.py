"""LA-836/837 regression pins: partition classification honesty."""
import sys

sys.path.insert(0, ".")


def test_la836_content_aware_classification(tmp_path):
    from scripts.run_test_partitions import category
    p = tmp_path / "test_obscure_neutral.py"
    p.write_text("import scripts.crypto.container\ndef test_x():\n    pass\n")
    assert category(p) == "crypto-container"


def test_la836_no_evidence_fallback(tmp_path):
    from scripts.run_test_partitions import category
    p = tmp_path / "test_plain.py"
    p.write_text("def test_y():\n    pass\n")
    assert category(p) == "unit-static"


def test_la837_writable_tempdir():
    import os
    from scripts.run_test_partitions import _writable_tempdir
    assert os.path.isdir(_writable_tempdir())
