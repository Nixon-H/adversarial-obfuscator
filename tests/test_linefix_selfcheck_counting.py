"""LA-876/877 regression pins: AST test counting, proof-schema honesty."""
import json
import sys

sys.path.insert(0, ".")
from scripts.self_check.checker import SelfChecker


def test_la876_ast_counting():
    src = open("scripts/self_check/checker.py").read()
    assert "ast.parse(content)" in src
    assert 'content.count("def test_")' not in src


def test_la877_corrupted_evidence_visible(tmp_path):
    proofs = tmp_path / "proofs"
    proofs.mkdir()
    (proofs / "p1.json").write_text(json.dumps({"validated": True}))
    (proofs / "p2.json").write_text("{not valid json")
    c = SelfChecker(build_dir=str(tmp_path))
    cat = c.check_proofs()
    assert any("Corrupted" in f.title for f in cat.findings)


def test_la877_unrecognized_schema_not_failed(tmp_path):
    proofs = tmp_path / "proofs"
    proofs.mkdir()
    (proofs / "p1.json").write_text(json.dumps({"unknown_key": 1}))
    c = SelfChecker(build_dir=str(tmp_path))
    cat = c.check_proofs()
    assert any("Unrecognized" in f.title for f in cat.findings)


def test_la877_valid_proof_counts(tmp_path):
    proofs = tmp_path / "proofs"
    proofs.mkdir()
    (proofs / "p1.json").write_text(json.dumps({"validated": True}))
    c = SelfChecker(build_dir=str(tmp_path))
    cat = c.check_proofs()
    assert not any("No proof files" in f.title for f in cat.findings)
