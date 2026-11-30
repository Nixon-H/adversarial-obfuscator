"""Structural naming convention: no vague ordinal or umbrella names.

The tree used to be full of meaningless structural names: a `phase2`
protection namespace ("phase 2 of what?"), `phaseNN_` stage modules,
`scripts/audit/` as a catch-all umbrella, `self_audit`/`independent_audit`
for what are verification and review passes. The 2026-12 rename
consolidated on descriptive names (stages/, verify/, self_check,
independent_review, drift_check, claim_verifier). This test bans the
patterns structurally so they cannot regress: a vague name is how a
feature namespace ends up meaning nothing to the person reading it.

Scope note: this covers STRUCTURAL names -- directories, module files,
and the stage-function identifiers. Prose, comments, and domain-standard
terminology in strings (e.g. "audit trail" in security writing) are
documentation, not names.
"""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SCAN_ROOTS = ("scripts", "obfuscator", "irgen", "vm", "encrypt", "llvmgen", "runtime")
SKIP_DIRS = {"__pycache__", ".git", "node_modules"}


def _iter_module_files():
    for base in SCAN_ROOTS:
        bpath = os.path.join(ROOT, base)
        if not os.path.isdir(bpath):
            continue
        for root, dirs, files in os.walk(bpath):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fn in files:
                yield os.path.join(root, fn)


def test_no_phase_in_module_filenames():
    offenders = []
    for path in _iter_module_files():
        fn = os.path.basename(path)
        if re.match(r"phase\d*_?.*\.py$", fn) or fn == "phases.py":
            offenders.append(path)
    assert not offenders, "phase-named modules: %s" % offenders


def test_no_phases_directory():
    for base in SCAN_ROOTS:
        assert not os.path.isdir(os.path.join(ROOT, base, "phases")), \
            "a 'phases' directory reappeared under %s" % base
    assert not os.path.isdir(os.path.join(ROOT, "scripts", "phases"))
    assert os.path.isdir(os.path.join(ROOT, "scripts", "stages"))


def test_no_audit_in_module_filenames_or_dirs():
    offenders = []
    for path in _iter_module_files():
        rel = os.path.relpath(path, ROOT)
        parts = rel.split(os.sep)
        for part in parts:
            if "audit" in part.lower() and part.endswith((".py", "")) or part.lower() in ("audit", "auditor"):
                offenders.append(rel)
    assert not offenders, "audit-named modules/dirs: %s" % sorted(set(offenders))


def test_no_audit_directory_under_scripts():
    assert not os.path.isdir(os.path.join(ROOT, "scripts", "audit"))
    assert os.path.isdir(os.path.join(ROOT, "scripts", "verify"))


def test_stage_modules_use_stage_prefix():
    stages = os.path.join(ROOT, "scripts", "stages")
    for fn in os.listdir(stages):
        if fn.endswith(".py") and fn not in ("__init__.py",):
            assert fn.startswith("stage"), \
                "module %s in scripts/stages does not use the stage prefix" % fn


def test_no_phase2_namespace_in_config():
    """The consolidated config must not regrow the retired namespaces."""
    import json
    cfg = json.load(open(os.path.join(ROOT, "config", "default.json")))
    sc = cfg.get("shadow_compiler", {})
    assert "phase2" not in sc
    assert "phase2_extras" not in sc
    assert "advanced_protection" in sc
