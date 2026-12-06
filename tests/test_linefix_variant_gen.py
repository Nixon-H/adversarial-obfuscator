"""LA-443/444 regression pins: no generator-level secrets monkeypatching,
syntax retry preserves the experiment arm."""
import secrets
import sys

sys.path.insert(0, ".")
from scripts.diversity.generator import generate_variant

SRC = "def compute(x):\n    key = x + 7\n    return key * 3\n\nresult = compute(5)\n"


def test_la443_no_generator_monkeypatching():
    # scan live code only -- the fix documentation quotes the anti-pattern
    import ast
    src = open("scripts/diversity/generator.py").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and "patch_secrets" in node.name:
            raise AssertionError("secrets patching machinery must be gone")
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) \
                        and t.value.id == "secrets":
                    raise AssertionError("process-global secrets assignment in live code")


def test_la443_secrets_intact_after_generation():
    generate_variant(SRC, 0, {"master_seed": 42})
    assert secrets.randbelow.__module__ == "secrets"
    assert secrets.token_bytes.__module__ == "secrets"


def test_la443_determinism_preserved():
    # the pipeline derives determinism from the same seed internally
    v1 = generate_variant(SRC, 0, {"master_seed": 42})
    v2 = generate_variant(SRC, 0, {"master_seed": 42})
    assert v1 == v2


def test_la444_retry_uses_same_variant_index():
    src = open("scripts/diversity/generator.py").read()
    # the i+n arm-switching retry must be gone
    assert "generate_variant(source, i + n, config)" not in src
    # retry must bump seed_id, keeping the variant index (arm) fixed
    assert 'retry_config["seed_id"]' in src
    assert "generate_variant(source, i, retry_config)" in src


def test_la444_seed_id_changes_output_not_arm():
    cfg = {"master_seed": 7, "pass_sets": [["rename"], ["rename", "mba"]]}
    v0a = generate_variant(SRC, 0, dict(cfg))
    c2 = dict(cfg)
    c2["seed_id"] = 1
    v0b = generate_variant(SRC, 0, c2)
    # same arm (variant 0 -> pass_sets[0] both times), different seed content
    assert v0a != v0b
    compile(v0a, "<v>", "exec")
    compile(v0b, "<v>", "exec")
