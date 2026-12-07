"""LA-922/923 regression pins: semantic-gate honesty."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.builds import semantic_gate

_PROG = """import sys
def main():
    args = sys.argv[1:]
    if args and args[0] == "add":
        print(int(args[1]) + int(args[2]))
        return 0
    return 0
sys.exit(main())
"""


def test_la922_honest_scope_in_detail(tmp_path):
    orig = tmp_path / "orig.py"
    var = tmp_path / "var.py"
    orig.write_text(_PROG)
    var.write_text(_PROG)
    ok, detail = semantic_gate(str(orig), str(var), "calc")
    assert ok
    assert "smoke-similarity" in detail
    assert "not semantic equivalence" in detail


def test_la923_stderr_mismatch_fails(tmp_path):
    orig = tmp_path / "orig.py"
    var = tmp_path / "var.py"
    orig.write_text(_PROG)
    var.write_text(_PROG.replace("import sys", "import sys\nsys.stderr.write(\"warning\\n\")"))
    ok, detail = semantic_gate(str(orig), str(var), "calc")
    assert not ok
    assert "stderr" in detail


def test_la923_broken_original_fixture_invalid(tmp_path):
    broken = tmp_path / "broken.py"
    var = tmp_path / "var.py"
    broken.write_text("import sys\nsys.exit(1)\n")
    var.write_text(_PROG)
    ok, detail = semantic_gate(str(broken), str(var), "calc")
    assert not ok
    assert "FIXTURE INVALID" in detail
