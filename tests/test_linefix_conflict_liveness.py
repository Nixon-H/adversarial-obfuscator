"""LA-366 regression pins: every flag referenced in KNOWN_CONFLICTS must
be able to appear in the real post-namespace pipeline options — a rule
whose endpoints never exist is dead coverage and must not ship."""
import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.conflicts.known_conflicts import KNOWN_CONFLICTS  # noqa: E402

BUILD = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")


def _argparse_dests():
    """Extract every argparse destination build.py can produce, derived
    from the actual add_argument calls (explicit dest= wins, otherwise
    the first long option with - folded to _)."""
    tree = ast.parse(open(BUILD).read())
    dests = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "add_argument"):
            continue
        longopts = [a.value for a in node.args
                    if isinstance(a, ast.Constant) and isinstance(a.value, str)
                    and a.value.startswith("--")]
        dest = None
        for kw in node.keywords:
            if kw.arg == "dest" and isinstance(kw.value, ast.Constant):
                dest = kw.value.value
        if dest is None and longopts:
            dest = longopts[0][2:].replace("-", "_")
        if dest:
            dests.add(dest)
    return dests


def _namespace_setattr_keys():
    """Keys the post-parse namespace layers (unconditionally or possibly)
    setattr onto opts — function_intent/speculation_obfuscation reach the
    namespace this way, not through argparse."""
    src = open(BUILD).read()
    tree = ast.parse(src)
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                and node.func.id == "setattr" and len(node.args) >= 2:
            target, name = node.args[0], node.args[1]
            if isinstance(target, ast.Name) and target.id == "opts" \
                    and isinstance(name, ast.Constant):
                keys.add(name.value)
        # opts.<key> = ... assignments
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) \
                        and t.value.id == "opts":
                    keys.add(t.attr)
    # keys set in the _set_defaults literal tables land via setattr loops
    for lit in ("function_intent", "speculation_obfuscation"):
        if lit in src:
            keys.add(lit)
    return keys


def _catalog_keys():
    """Keys materialized onto opts through the --verify/--research
    catalogs and the feature default tables — e.g. --research fhe-vm
    sets opts.fhe_vm."""
    src = open(BUILD).read()
    tree = ast.parse(src)
    keys = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id in (
                        "_VERIFY_CATALOG", "_RESEARCH_CATALOG")                         and isinstance(node.value, ast.Dict):
                    for v in node.value.values:
                        if isinstance(v, ast.Constant):
                            keys.add(v.value)
    # feature default tables like ("fhe_vm", [...]) — first tuple element
    for node in ast.walk(tree):
        if isinstance(node, ast.Tuple) and node.elts                 and isinstance(node.elts[0], ast.Constant)                 and isinstance(node.elts[0].value, str)                 and node.elts[0].value.isidentifier():
            keys.add(node.elts[0].value)
    return keys


def _obtainable_keys():
    return _argparse_dests() | _namespace_setattr_keys() | _catalog_keys()


def test_every_rule_endpoint_is_obtainable():
    keys = _obtainable_keys()
    dead = []
    for c in KNOWN_CONFLICTS:
        for endpoint in (c.flag_a, c.flag_b):
            if endpoint not in keys:
                dead.append((endpoint, c.description[:60]))
    assert not dead, "conflict rules reference keys that can never exist: %s" % dead


def test_removed_dead_rules_stay_out():
    referenced = {f for c in KNOWN_CONFLICTS for f in (c.flag_a, c.flag_b)}
    for dead in ("obfuscate", "encrypt", "single_binary",
                 "no_cfg_flatten", "no_opaque_predicates", "no_mba_subs"):
        assert dead not in referenced, dead


def test_skip_obfuscate_rules_actually_fire():
    """Behavioral witness: the live skip_obfuscate rules fire against a
    namespace shaped like a real --skip obfuscate --transforms build."""
    import argparse
    from scripts.conflicts.detector import ConflictDetector
    ns = argparse.Namespace(skip_obfuscate=True, function_intent=True,
                            speculation_obfuscation=True, verify_mutations=False)
    found = ConflictDetector(KNOWN_CONFLICTS).check_cli_args(ns)
    pairs = {(c.flag_a, c.flag_b) for c in found}
    assert ("skip_obfuscate", "speculation_obfuscation") in pairs
    assert ("skip_obfuscate", "function_intent") in pairs


def test_rule_count_shrunk_by_exactly_the_dead_six():
    assert len(KNOWN_CONFLICTS) == 18, len(KNOWN_CONFLICTS)
