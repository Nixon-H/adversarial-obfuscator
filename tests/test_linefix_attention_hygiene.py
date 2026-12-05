"""LA-132 regression pins: attention-poison injection names are hygienic —
payload identifiers can never collide with injected temporaries."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_payload_collision_names_survive():
    from obfuscator.attention_poison import AttentionPoisonInjector
    src = ('def work():\n    _nx_opaque = "pv"\n    _nx_d0_0 = 7\n'
           '    x = _nx_opaque + str(_nx_d0_0)\n    return x\n')
    tree = ast.parse(src)
    out = AttentionPoisonInjector(fan_out=2).visit(tree)
    ast.fix_missing_locations(out)
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["work"]() == "pv7", "collision corrupted payload semantics"


def test_plain_case_semantics_preserved():
    from obfuscator.attention_poison import AttentionPoisonInjector
    src = "def plain():\n    a = 1\n    b = a + 1\n    return b\n"
    tree = ast.parse(src)
    out = AttentionPoisonInjector(fan_out=2).visit(tree)
    ast.fix_missing_locations(out)
    ns = {}
    exec(compile(out, "<t>", "exec"), ns)
    assert ns["plain"]() == 2


def test_hygiene_machinery_present():
    src = open(os.path.join(REPO, "obfuscator", "attention_poison.py")).read()
    assert "_scope_identifiers" in src
    assert "_fresh_name" in src
