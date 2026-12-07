"""LA-616/617/618 regression pins: reviewer evidence quality."""
import json
import os
import sys
import tempfile

sys.path.insert(0, ".")
from scripts.independent_review.reviewer import IndependentReviewer


def _fixture(root):
    os.makedirs(os.path.join(root, "scripts", "proofs"))
    os.makedirs(os.path.join(root, "tests"))
    os.makedirs(os.path.join(root, "build"))
    os.makedirs(os.path.join(root, "scripts", "stages"))
    with open(os.path.join(root, "scripts", "proofs", "fake.py"), "w") as f:
        f.write("# z3 solver theorem prove\nx = 1\n")
    with open(os.path.join(root, "scripts", "proofs", "real.py"), "w") as f:
        f.write("import z3\ndef verify():\n    s = z3.Solver()\n    s.check()\n")
    with open(os.path.join(root, "tests", "bench_fake.py"), "w") as f:
        f.write("# assert something\ndef helper():\n    pass\n")
    with open(os.path.join(root, "tests", "bench_real.py"), "w") as f:
        f.write("def bench_x():\n    assert 1 + 1 == 2\n")
    open(os.path.join(root, "build", "empty.json"), "w").write("")
    open(os.path.join(root, "build", "garbage.json"), "w").write("{invalid")
    with open(os.path.join(root, "build", "valid.json"), "w") as f:
        json.dump({"proof": "ok"}, f)
    with open(os.path.join(root, "scripts", "build.py"), "w") as f:
        f.write("x = 1\n")
    return IndependentReviewer(root)


def test_la617_proof_keywords_in_comments_not_counted():
    with tempfile.TemporaryDirectory() as root:
        r = _fixture(root)
        pf = {os.path.basename(f["file"]): f for f in r.check_proofs()}
        assert not pf["fake.py"]["has_proof_logic"]
        assert pf["real.py"]["has_proof_logic"]


def test_la617_assert_in_comment_not_counted():
    with tempfile.TemporaryDirectory() as root:
        r = _fixture(root)
        bf = {os.path.basename(f["file"]): f for f in r.check_benchmarks()}
        assert not bf["bench_fake.py"]["has_assertions"]
        assert bf["bench_real.py"]["has_assertions"]


def test_la618_evidence_content_validated():
    with tempfile.TemporaryDirectory() as root:
        r = _fixture(root)
        ef = {os.path.basename(f["file"]): f for f in r.check_evidence()}
        assert not ef["empty.json"]["non_empty"]
        assert not ef["garbage.json"]["json_parses"]
        assert ef["valid.json"]["json_parses"] and ef["valid.json"]["non_empty"]


def test_la616_reachability_honestly_labeled():
    src = open("scripts/independent_review/reviewer.py").read()
    body = src[src.index("def check_reachability"):src.index("def check_proofs")]
    assert "STATIC LEXICAL" in body or "static lexical" in body.lower()
    assert "not" in body and "runtime" in body
