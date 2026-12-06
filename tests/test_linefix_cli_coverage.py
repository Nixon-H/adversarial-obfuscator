"""LA-1026: CLI verification exercises every discovered subcommand.

Only the first 25 discovered subcommands were invoked (``[:25]``), so flags
unique to later subcommands were never observed while results read as
complete coverage.  The root fix removes the truncation cap entirely and
runs the independent subprocess invocations concurrently in a small worker
pool, keeping wall time bounded without sacrificing coverage.
"""
import ast
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_no_truncation_cap_in_source():
    src = open(os.path.join(ROOT, "scripts/verify/verify_cli_surface.py"),
               encoding="utf-8").read()
    tree = ast.parse(src)
    # structural shape: no slicing of the discovered-subcommand iteration
    # (the explanatory comment in source quotes the removed cap literally,
    # so this pin asserts the code shape, not the prose)
    for node in ast.walk(tree):
        if isinstance(node, ast.For):
            target_src = ast.dump(node.iter)
            assert "Slice" not in target_src or "discover_subcommands" not in target_src, \
                "silent truncation of subcommand coverage was LA-1026"
    assert "SUBCOMMAND_WORKERS" in src, \
        "full coverage is kept wall-clock-bounded by concurrency, not truncation"


def test_more_than_25_subcommands_all_exercised(tmp_path, monkeypatch):
    """Behavioral witness: a synthetic CLI with 30 subcommands -- beyond the
    old cap -- must have ALL 30 subcommand helps exercised."""
    from scripts.verify import verify_cli_surface as vcs

    sub_count = 30
    lines = [
        "import argparse",
        "parser = argparse.ArgumentParser()",
        "subs = parser.add_subparsers()",
    ]
    for i in range(sub_count):
        lines.append("p%d = subs.add_parser('cmd%02d')" % (i, i))
        lines.append("p%d.add_argument('--flag%02d', action='store_true')" % (i, i))
    lines.append("parser.add_argument('--topflag', action='store_true')")
    lines.append("if __name__ == '__main__':")
    lines.append("    args = parser.parse_args()")
    cli = tmp_path / "synthetic_cli.py"
    cli.write_text("\n".join(lines) + "\n")

    flags = ["--topflag"] + ["--flag%02d" % i for i in range(sub_count)]
    inventory = {"cli_commands": [
        {"module": "synthetic_cli.py", "flags": flags},
    ]}
    inv_path = tmp_path / "inventory.json"
    inv_path.write_text(json.dumps(inventory))
    res_path = tmp_path / "results.json"

    monkeypatch.setattr(vcs, "ROOT", tmp_path)
    monkeypatch.setattr(vcs, "INVENTORY", inv_path)
    monkeypatch.setattr(vcs, "RESULT", res_path)

    rc = vcs.main()
    results = json.loads(res_path.read_text())
    assert len(results) == 1
    row = results[0]
    assert row["subcommands_exercised"] == sub_count, \
        "all 30 subcommands must be exercised; the old cap stopped at 25 (LA-1026)"
    assert row["status"] == "OK", \
        "every flag advertised across full coverage; got missing=%s" % row["missing_flags"]
    assert rc == 0
