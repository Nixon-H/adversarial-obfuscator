"""Regression: security checks must not be bare asserts.

python -O strips assert statements entirely, so any security verification
written as assert silently passes in optimized builds.  These files held
chain-verification, parameter-validation, owner-verification, and
hash-pinning asserts; the checks are now explicit raise/SystmExit paths.
Pin: no Assert nodes at all in the files that had them.
"""
import ast
import os

ROOT = os.path.join(os.path.dirname(__file__), "..")

FILES = [
    "scripts/deploy_erc721_licence.py",
    "scripts/stages/stage_rolling_keys.py",
    "scripts/stages/stage12_history_bound.py",
    "scripts/fhe_vm/scheme.py",
    "scripts/distributed/multi_binary.py",
]


def test_no_assert_nodes_in_security_files():
    offenders = []
    for rel in FILES:
        path = os.path.join(ROOT, rel)
        tree = ast.parse(open(path, encoding="utf-8").read(), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Assert):
                offenders.append("%s:%d" % (rel, node.lineno))
    assert not offenders, "security checks as bare asserts vanish under -O: %s" % offenders


def test_fhe_params_validation_survives_optimization():
    """Behavioral pin: invalid FHE parameters must raise even when the
    module is compiled with optimize=2 (asserts stripped)."""
    src = open(os.path.join(ROOT, "scripts/fhe_vm/scheme.py"), encoding="utf-8").read()
    code = compile(src, "scheme.py", "exec", optimize=2)
    import types, sys
    mod = types.ModuleType("fhe_scheme_opt")
    sys.modules["fhe_scheme_opt"] = mod
    exec(code, mod.__dict__)
    ns = vars(mod)
    import pytest
    with pytest.raises((ValueError, TypeError)):
        ns["BGVParameters"](n=3, q=97, t=7)  # n not a power of 2
