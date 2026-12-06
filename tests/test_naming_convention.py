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


def _iter_py_files_with_tests():
    for base in SCAN_ROOTS + ("tests",):
        bpath = os.path.join(ROOT, base)
        if not os.path.isdir(bpath):
            continue
        for root, dirs, files in os.walk(bpath):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fn in files:
                if fn.endswith(".py"):
                    yield os.path.join(root, fn)


def test_no_audit_class_or_function_identifiers():
    """The 2026-12 rename moved AuditReport/AuditFinding/AuditCategory/
    IndependentAuditor/audit_file/audit_provenance and the audit_* category
    methods to verification/check/review terminology. sys.audit (the stdlib
    hook API in vendored corpus code) is not an identifier we control and
    is excluded by the def/class anchoring."""
    banned_def = re.compile(r"^(?:\s*)def audit_", re.M)
    banned_class = re.compile(r"^class \w*(?:Audit|Auditor)\w*", re.M)
    banned_refs = re.compile(r"\b(?:AuditReport|AuditFinding|AuditCategory|AuditDriftDetector|IndependentAuditor|SelfAuditor)\b")
    offenders = []
    for path in _iter_py_files_with_tests():
        if os.path.basename(path) == "test_naming_convention.py":
            continue  # the banned patterns live here as string literals
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        if banned_def.search(text) or banned_class.search(text) or banned_refs.search(text):
            offenders.append(os.path.relpath(path, ROOT))
    assert not offenders, "audit identifiers reappeared: %s" % sorted(offenders)


def test_no_audit_named_test_files():
    # PEP 578 audit-hook domain terminology is the documented legitimate
    # exception (AGENTS.md): tests of the hook-detection feature may
    # carry "audithook" in the name.  The ban targets vague structural
    # naming, not the security domain vocabulary.
    offenders = [fn for fn in os.listdir(os.path.join(ROOT, "tests"))
                 if "audit" in fn.lower() and fn.endswith(".py")
                 and "audithook" not in fn.lower()]
    assert not offenders, "audit-named test files: %s" % offenders


def test_cli_exposes_verify_not_audit():
    build_src = open(os.path.join(ROOT, "scripts", "build.py"), encoding="utf-8").read()
    assert 'add_argument("--verify"' in build_src
    assert 'add_argument("--audit"' not in build_src
    assert "_VERIFY_CATALOG" in build_src
    assert "_AUDIT_CATALOG" not in build_src


def test_scanners_match_stage_not_phase_functions():
    """The subtlest break in the rename: the verification machinery scans
    stage modules by function-name prefix. Filters anchored on the retired
    phase_/phase prefix silently scanned nothing -- every scanner looked
    healthy while validating zero files."""
    scanner_files = [
        "scripts/runtime_truth/monitor.py",
        "scripts/independent_review/reviewer.py",
        "scripts/verification_diversity/diversity.py",
        "scripts/invariant_engine/engine.py",
    ]
    offenders = []
    for rel in scanner_files:
        text = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if 'startswith("phase' in stripped or "startswith('phase" in stripped:
                offenders.append((rel, stripped[:80]))
    assert not offenders, "phase-anchored scanner filters: %s" % offenders


def test_no_dead_audit_catalog_references():
    """The reality scorer and measure_flag_effect kept referencing
    _AUDIT_CATALOG / ["--audit", ...] invocation arrays after the constants
    and flag were renamed -- dead references that silently resolved nothing.
    Pin: no consumer may reference the retired constant names or invoke the
    retired flag spelling."""
    offenders = []
    for path in _iter_py_files_with_tests():
        if os.path.basename(path) == "test_naming_convention.py":
            continue
        try:
            text = open(path, encoding="utf-8").read()
        except (UnicodeDecodeError, OSError):
            continue
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if "_AUDIT_CATALOG" in stripped or "_AUDIT_PARAMS" in stripped:
                offenders.append((os.path.relpath(path, ROOT), stripped[:70]))
            if '"--audit"' in stripped or "'--audit'" in stripped:
                offenders.append((os.path.relpath(path, ROOT), stripped[:70]))
    assert not offenders, "dead audit catalog/flag references: %s" % offenders
