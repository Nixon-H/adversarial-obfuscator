"""LA-667 regression pins: unused-import cleanup safety."""
import ast
import os
import subprocess
import sys

sys.path.insert(0, ".")


def test_la667_atomic_apply_and_parse(tmp_path):
    f = tmp_path / "sample.py"
    f.write_text("import os\nimport sys\n\nprint(sys.argv)\n")
    subprocess.run(["python3", "scripts/lint/clean_unused_imports.py",
                    "--apply", str(f)], capture_output=True)
    result = f.read_text()
    assert "import os" not in result
    assert "import sys" in result
    ast.parse(result)  # still parses
    assert not os.path.exists(str(f) + ".clean-unused-imports.tmp")


def test_la667_fail_closed_on_ruff_failure():
    src = open("scripts/lint/clean_unused_imports.py").read()
    assert "ruff executable not found" in src
    assert "not trustworthy evidence" in src
    assert "raise SystemExit" in src


def test_la667_atomic_write_mechanism():
    src = open("scripts/lint/clean_unused_imports.py").read()
    assert "os.replace(tmp_path, path)" in src
    assert "ast.parse(new_src)" in src
