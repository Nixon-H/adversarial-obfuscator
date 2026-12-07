"""LA-665 regression pins: static undefined-global analysis without execution."""
import os
import sys
import tempfile

sys.path.insert(0, "scripts/lint")
import check_undefined_globals as cug


def _write(body):
    fh = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False)
    fh.write(body)
    fh.close()
    return fh.name


def test_la665_undefined_detected_statically():
    p = _write("import os\n\ndef f():\n    return nonexistent_xyz\n")
    try:
        assert any("nonexistent_xyz" in x for x in cug._problems_for_source(p))
    finally:
        os.unlink(p)


def test_la665_legitimate_import_not_flagged():
    p = _write("import os\n\ndef f():\n    return os.getcwd()\n")
    try:
        assert not cug._problems_for_source(p)
    finally:
        os.unlink(p)


def test_la665_conditional_import_not_flagged():
    p = _write("try:\n    import zstandard\n    HAS_Z = True\nexcept ImportError:\n    HAS_Z = False\n\ndef f():\n    return HAS_Z\n")
    try:
        assert not cug._problems_for_source(p)
    finally:
        os.unlink(p)


def test_la665_no_module_execution():
    # a module whose import-time code would execute a marker write must
    # NOT execute under static analysis
    marker = tempfile.mktemp(suffix=".marker")
    p = _write("open(%r, 'w').write('executed')\n" % marker)
    try:
        cug._problems_for_source(p)
        assert not os.path.exists(marker), "import-time code must never execute"
    finally:
        os.unlink(p)
        if os.path.exists(marker):
            os.unlink(marker)


def test_la665_syntax_error_reported_not_crash():
    p = _write("def broken(:\n")
    try:
        assert any("syntax error" in x for x in cug._problems_for_source(p))
    finally:
        os.unlink(p)


def test_la665_no_importlib_use():
    src = open("scripts/lint/check_undefined_globals.py").read()
    assert "importlib.import_module" not in src, "live import must be gone"


def test_la665_exec_template_names_resolved():
    # names defined in a string constant materialised via exec(NAME, globals())
    # are genuine module-level bindings and must not be flagged
    nl = chr(10)
    inner = "def injected():" + nl + "    return 1" + nl
    body = "TEMPLATE = " + repr(inner) + nl + "exec(TEMPLATE, globals())" + nl + nl \
        + "def f():" + nl + "    return injected()" + nl
    p = _write(body)
    try:
        assert not cug._problems_for_source(p), "exec-template names must resolve"
    finally:
        os.unlink(p)


def test_la665_real_artifact_aead_clean():
    problems = cug._problems_for_source("obfuscator/core/artifact_aead.py")
    assert problems == [], "exec-defined template module must be clean: %s" % problems
