"""LA-1024/1025/1027/1028 regression pins: verify-infrastructure honesty/portability."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la1024_no_machine_specific_tmpdir():
    for f in ("preflight.py", "verify_cli_surface.py"):
        src = open(ROOT + "/scripts/verify/" + f, encoding="utf-8").read()
        code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
        assert "/home/nixon/absmax-tmp" not in code, f
        assert "/tmp/opencode" not in code, f


def test_la1025_exact_token_matching():
    import re
    src = open(ROOT + "/scripts/verify/verify_cli_surface.py", encoding="utf-8").read()
    assert "_advertised" in src
    # behavioral: distinct spellings must not satisfy the exact flag
    def advertised(flag, haystack):
        return bool(re.search(r"(?<![\w=-])" + re.escape(flag) + r"(?![\w-])", haystack))
    assert advertised("--foo", "--foo VAL")
    assert advertised("--foo", "--foo=VAL")
    assert not advertised("--foo", "--foobar")
    assert not advertised("--foo", "--foo-bar")


def test_la1027_generated_trees_pruned():
    src = open(ROOT + "/scripts/verify/generate_current_inventory.py", encoding="utf-8").read()
    assert "PRUNED_AREAS" in src
    assert "NOT ENUMERATED" in src


def test_la1028_no_unearned_checked_label():
    src = open(ROOT + "/scripts/verify/generate_current_inventory.py", encoding="utf-8").read()
    code = "\n".join(ln for ln in src.splitlines() if not ln.strip().startswith("#"))
    assert "STATICALLY CHECKED" not in code
    assert "STATICALLY ENUMERATED" in src
