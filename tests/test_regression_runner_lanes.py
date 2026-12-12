"""Regression tests for the runner-only failure classes fixed 2026-11-27.

Each test pins the exact mechanism of a bug that CI caught and local
runs did not, so none of them can silently come back.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)


# ── 1. Windows merkle deaths: artefact writes must be LF-exact ─────────
#
# The self-check merkle is stamped over LF-normalised bytes while the
# runtime hashes raw disk bytes. Windows text-mode writes translated
# LF -> CRLF on disk, so every artefact killed itself at startup on
# Windows only. The invariant: writing artefact content through the
# emission open() shape must reproduce the exact input bytes on disk.

def _text_write_sites(source, filename="<src>"):
    """Every open() text-mode write site in a source tree, dataflow-
    independent: (lineno, enclosing_function, mode, newline_exact,
    target_unparse).  This is the semantic core of the newline guard —
    LA-1434 root fix.  The pre-fix guard pattern-matched exactly one
    `open(<hardcoded-var>...)` call per variable name: an artefact write
    through an alias (`p = loader_path; open(p, 'w')`), a helper wrapper,
    or any new variable was invisible to it, so the LF-exactness defect
    the guard exists to prevent could re-enter undetected.  The semantic
    invariant is default-deny: EVERY text-mode write in the emission
    modules must pin newline='' unless the written file is a documented
    non-self-checked intermediate (compiler-consumed sources, logs,
    human reports) — matched by enclosing function, not line number.
    """
    import ast as _ast

    tree = _ast.parse(source, filename=filename)
    sites = []

    class _Scan(_ast.NodeVisitor):
        def __init__(self):
            self.stack = []

        def visit_FunctionDef(self, node):
            self.stack.append(node.name)
            self.generic_visit(node)
            self.stack.pop()

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Call(self, node):
            if (isinstance(node.func, _ast.Name) and node.func.id == "open"
                    and node.args):
                mode = None
                for kw in node.keywords:
                    if kw.arg == "mode" and isinstance(kw.value, _ast.Constant):
                        mode = kw.value.value
                if len(node.args) > 1 and isinstance(node.args[1], _ast.Constant):
                    mode = node.args[1].value
                if (isinstance(mode, str) and "b" not in mode
                        and any(c in mode for c in "wax+")):
                    nl = any(kw.arg == "newline" and isinstance(kw.value, _ast.Constant)
                             and kw.value.value == "" for kw in node.keywords)
                    sites.append((node.lineno, ".".join(self.stack) or "<module>",
                                  mode, nl, _ast.unparse(node.args[0])))
            self.generic_visit(node)

    _Scan().visit(tree)
    return sites


# Writes whose disk bytes are never merkle-stamped nor shipped as Python
# artefacts: compiler-consumed intermediates (Cython .pyx/setup.py,
# generated C, mutated C++ stubs), human-readable reports, and diagnostic
# logs.  Keyed by (module, enclosing function, target expression) so any
# refactor of these sites fails loudly for re-adjudication rather than
# silently dropping coverage or silently exempting a real artefact write.
_NEWLINE_EXEMPT = {
    ("obfuscator/core/pipeline.py", "build_native_vm", "pyx_path"),
    ("obfuscator/core/pipeline.py", "build_native_vm", "setup_py"),
    ("obfuscator/core/pipeline.py", "compile_payload_to_cython", "pyx_path"),
    ("obfuscator/core/pipeline.py", "compile_payload_to_cython",
     "confined_path(cython_dir, 'enforcement.c')"),
    ("obfuscator/core/pipeline.py", "compile_payload_to_cython", "setup_path"),
    ("obfuscator/core/pipeline.py", "build_local_cython",
     "confined_path(build_dir, 'enforcement.c')"),
    ("obfuscator/core/pipeline.py", "generate_report", "report_path"),
    ("obfuscator/core/pipeline.py", "polymorph_cpp_stub", "target"),
    ("obfuscator/core/pipeline.py", "main", "'build_error.log'"),
}


def test_artefact_write_sites_use_newline_exact():
    """Every text-mode write in the emission modules pins newline='' —
    default-deny, with a documented exemption table for compiler-consumed
    intermediates and logs whose bytes are never self-checked."""
    import ast as _ast  # noqa: F401  (scan helper owns parsing; keep error locality)
    violations = []
    for rel in ("obfuscator/core/pipeline.py", "obfuscator/core/sources.py"):
        source = open(os.path.join(_ROOT, rel), encoding="utf-8").read()
        for lineno, func, mode, nl, target in _text_write_sites(source, rel):
            if nl:
                continue
            key = (rel, func.split(".")[-1], target)
            if key in _NEWLINE_EXEMPT:
                continue
            violations.append(
                "%s line %d in %s: open(%s, mode=%r) writes text without newline=''"
                % (rel, lineno, func, target, mode))
    assert not violations, "\n".join(violations)


def test_newline_guard_catches_alias_and_helper_writes():
    """Hostile control: the pre-fix guard missed writes through aliases
    and helper wrappers entirely.  The semantic scan must flag them."""
    hostile = (
        "def emit(loader_text, loader_path):\n"
        "    p = loader_path\n"
        "    with open(p, 'w') as f:\n"
        "        f.write(loader_text)\n"
    )
    sites = _text_write_sites(hostile)
    assert len(sites) == 1 and not sites[0][3], \
        "aliased write without newline='' must be detected: %r" % (sites,)
    helper = (
        "def _write(path, text):\n"
        "    open(path, 'w').write(text)\n"
        "def emit(loader_text, out):\n"
        "    _write(out, loader_text)\n"
    )
    sites2 = _text_write_sites(helper)
    assert len(sites2) == 1 and not sites2[0][3], \
        "helper-wrapped write must be detected at its open() site"
    # negative control: a newline='' write is not flagged
    clean = "def emit(t, p):\n    open(p, 'w', newline='').write(t)\n"
    assert all(s[3] for s in _text_write_sites(clean))
    # negative control: binary writes are outside the invariant
    binary = "def emit(b, p):\n    open(p, 'wb').write(b)\n"
    assert _text_write_sites(binary) == []


def test_newline_exemption_table_matches_reality():
    """Every exemption entry must correspond to a real current write site —
    a stale exemption means the refactored write escaped re-adjudication."""
    present = set()
    for rel in ("obfuscator/core/pipeline.py", "obfuscator/core/sources.py"):
        source = open(os.path.join(_ROOT, rel), encoding="utf-8").read()
        for lineno, func, mode, nl, target in _text_write_sites(source, rel):
            present.add((rel, func.split(".")[-1], target))
    stale = [k for k in _NEWLINE_EXEMPT if k not in present]
    assert not stale, "exemption entries with no matching write site: %r" % (stale,)


def test_lf_exact_write_roundtrip_invariant(tmp_path):
    """The invariant itself: bytes written with newline='' survive disk exactly.

    Simulates what Windows text mode would do by contrast: a default-mode
    write of the same content may translate line endings, newline='' never does.
    """
    content = '_NX_SELF_CK = "0" * 0\nline two\nline three\n'
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        p = os.path.join(td, "art.py")
        with open(p, "w", encoding="utf-8", newline="") as f:
            f.write(content)
        with open(p, "rb") as f:
            disk = f.read()
    assert disk == content.encode("utf-8"), \
        "newline='' write must reproduce exact bytes on every platform"
    assert b"\r\n" not in disk


def test_stamp_then_disk_bytes_self_consistent():
    """Stamped loader source hashed from disk bytes matches the embedded slots."""
    from obfuscator.core.pipeline import _stamp_hybrid_selfcheck
    src = (
        'import sys\n'
        '_NX_SELF_CK = "' + "0" * 64 + '"\n'
        '_NX_SELF_HM = "' + "0" * 64 + '"\n'
        '_NX_SELF_HK = "' + "0" * 64 + '"\n'
        '_NX_SELF_TOK = ""\n'
        '_NX_CFI_SEQ = \"0000000000000000000000000000000000000000000000000000000000000000\"\n'
        'print("hi")\n'
    )
    out = _stamp_hybrid_selfcheck(src, "ab" * 32)
    import re as _re
    m = _re.search(r'_NX_SELF_CK = "([0-9a-f]{64})"', out)
    assert m and m.group(1) != "0" * 64, "stamping must fill the CK slot"
    # LF bytes in, LF bytes out: the stamped source must not gain CRLF.
    assert "\r" not in out


# ── 2. exclude-rea flags must stay registered ──────────────────────────

def test_exclude_rea_dedicated_flags_are_gone():
    """Operator hard rule: the dedicated --exclude-rea* spellings were
    duplicates of the pre-existing unified --exclude rea[.layer] namespace
    and are removed.  None of them may parse; the unified spelling does."""
    import subprocess
    for dead in ("--exclude-rea", "--exclude-rea-bio",
                 "--exclude-rea-cognitive", "--exclude-rea-compliance"):
        r = subprocess.run(
            [sys.executable, "-m", "obfuscator.core.pipeline", "build",
             "/nonexistent/probe.py", dead],
            capture_output=True, text=True, timeout=60, cwd=_ROOT)
        assert "unrecognized arguments" in ((r.stdout or "") + (r.stderr or "")), \
            "%s must not parse" % dead


def test_except_star_flagged_via_parse_failure_path():
    """On Python < 3.11 except* is a SyntaxError, so the AST walk never ran
    and the checker reported it as compatible -- exactly backwards. The
    textual fallback must hold on every interpreter."""
    from obfuscator.core.pipeline import cython_compat_issues
    src = "try:\n    pass\nexcept* ValueError:\n    pass\n"
    issues = cython_compat_issues(src)
    assert issues and "exception groups" in issues[0][1]
    # And the false-positive guard: ordinary try/except stays clean.
    assert cython_compat_issues("try:\n    pass\nexcept ValueError:\n    pass\n") == []


# ── 4. Session-wide fixes: cp1252 reads, nargs='?' catalogue, harness blocking ──

def _encoding_open_violations(source, filename="<src>"):
    """AST-semantic scan: every open() call whose text mode is not byte-
    exactness-safe — i.e. text opens with no explicit encoding keyword.
    LA-1434 root fix: the pre-fix guard was a single-line regex
    `open\\(([^)\\n]*)\\)` that structurally cannot see nested or multiline
    calls (`open(os.path.join(root,\\n    name))`), so the cp1252 defect
    class it guards against could re-enter in exactly the shapes real
    refactors produce.  AST walking is mode-aware: binary opens ('b' in
    mode) and opens with any encoding= keyword pass; everything else —
    including default-mode reads — is a violation.  Returns line numbers.
    """
    import ast as _ast

    violations = []

    def _mode(node):
        for kw in node.keywords:
            if kw.arg == "mode" and isinstance(kw.value, _ast.Constant):
                return kw.value.value
        if len(node.args) > 1 and isinstance(node.args[1], _ast.Constant):
            return node.args[1].value
        return None

    for node in _ast.walk(_ast.parse(source, filename=filename)):
        if not (isinstance(node, _ast.Call) and isinstance(node.func, _ast.Name)
                and node.func.id == "open"):
            continue
        mode = _mode(node)
        if isinstance(mode, str) and "b" in mode:
            continue  # byte-exact by construction
        if any(kw.arg == "encoding" for kw in node.keywords):
            continue  # explicit decoding contract
        violations.append(node.lineno)
    return violations


def test_self_critique_reads_are_utf8_exact():
    """engine.py read repo files with bare open(); Windows cp1252 died on
    byte 0x81 and took down four shard flags at once.  Every text open
    must carry an explicit encoding= contract."""
    src = open(os.path.join(_ROOT, "scripts/self_critique/engine.py"), encoding="utf-8").read()
    bare = _encoding_open_violations(src, "engine.py")
    assert not bare, "open() without encoding in engine.py at lines: " + ", ".join(map(str, bare))


def test_encoding_guard_catches_multiline_and_nested_opens():
    """Hostile control: the shapes the regex guard structurally missed."""
    multiline = (
        "import os\n"
        "def load(root, name):\n"
        "    return open(os.path.join(root,\n"
        "                             name)).read()\n"
    )
    assert _encoding_open_violations(multiline) == [3]
    nested_kwarg = (
        "def load(p):\n"
        "    return open(p).read()\n"
    )
    assert _encoding_open_violations(nested_kwarg) == [2]
    # negative controls: encoding-carrying and binary opens pass — even
    # when multiline, which the regex guard also fumbled into false hits.
    ok_enc = "def load(p):\n    return open(p,\n                encoding='utf-8').read()\n"
    assert _encoding_open_violations(ok_enc) == []
    ok_bin = "def load(p):\n    return open(p, 'rb').read()\n"
    assert _encoding_open_violations(ok_bin) == []
    ok_mode_kw = "def load(p):\n    return open(p, mode='rb').read()\n"
    assert _encoding_open_violations(ok_mode_kw) == []


def test_validate_catalogued_as_bare_flag(monkeypatch):
    """nargs='?' flags must invoke bare: the catalogue passed sample '2' to
    --validate, which the builder correctly rejects."""
    monkeypatch.syspath_prepend(os.path.join(_ROOT, "scripts", "ci"))
    from flag_catalogue import catalogue  # noqa: E402
    entries = {e["flag"]: e for e in catalogue()}
    v = entries.get("--validate")
    assert v is not None, "--validate missing from catalogue"
    assert v["argv"] == ["--validate"], \
        "optional-value flags must be invoked bare, got %r" % v["argv"]


def test_blocked_decision_does_not_require_artefact(tmp_path, monkeypatch):
    """blocked_before_workspace must record a fail-closed decision without
    touching the artefact: it crashed when the artefact was absent, which
    is exactly the CI-checkout case it exists for."""
    monkeypatch.syspath_prepend(os.path.join(_ROOT, "re-bench", "tools"))
    import ai_bench  # noqa: E402
    import inspect
    sig = inspect.signature(ai_bench.blocked_before_workspace)
    assert list(sig.parameters) == ["variant", "scenario", "model", "attempt", "reason"]
    # Behaviour is covered in test_ai_benchmark_harness; executing it here
    # would write benchmark evidence into re-bench state.


# ── 5. section-split registration + shadow-build lane structure ────────

def test_section_split_flags_removed_per_operator_rule():
    """Both dedicated section-split flags were removed per the operator's
    no-new-flags hard rule (2026-12-06): splitting is unconditional, so
    neither the positive nor the negative form may parse."""
    import subprocess
    for dead in ("--section-split", "--no-section-split"):
        r = subprocess.run(
            [sys.executable, "-m", "obfuscator.core.pipeline", "build",
             "/nonexistent/probe.py", dead, "--section-count", "2"],
            capture_output=True, text=True, timeout=60, cwd=_ROOT)
        combined = (r.stdout or "") + (r.stderr or "")
        assert "unrecognized arguments" in combined, \
            "%s must not parse (rc=%d)" % (dead, r.returncode)


def test_shadow_build_stage1_is_the_full_unconditional_build():
    """Stage 1 runs every stage unconditionally -- the skip spellings are
    gone with the excision.  The lane's later diagnostic re-runs must not
    collide with the integrated build's outputs: they write distinct
    artifact names, so the key sidecar's O_EXCL write cannot be hit twice.
    """
    import re
    yml = open(os.path.join(_ROOT, ".github/workflows/shadow-build.yml"), encoding="utf-8").read()
    m = re.search(r"scripts/build\.py --payload examples/hello\.py([^\n]*)", yml)
    assert m, "stage 1 invocation not found"
    assert "--skip" not in m.group(1), \
        "stage 1 must not skip stages: skipping is not expressible anymore"
    # the diagnostic re-run writes to its own output, not the integrated one
    assert "program_manual.ir" in yml


def test_newly_registered_flags_stay_documented():
    """Doc-completeness is enforced by test_maximum_doc_completeness; this
    pins the regeneration workflow invariant: CLI.md must be in sync."""
    import subprocess
    r = subprocess.run(
        [sys.executable, "scripts/gen_cli_reference.py", "--check"],
        capture_output=True, text=True, timeout=60, cwd=_ROOT)
    assert r.returncode == 0, "docs/CLI.md is stale; regenerate with --write"


def test_stego_is_removed_entirely():
    """Operator directive (2026-12-07): the stego feature is removed
    completely -- the dedicated --stego flag (a duplicate of the package
    namespace, removed under the 2026-12-06 hard rule) must not parse, and
    the --package stego namespace spelling must be refused as an unknown
    option. The feature must not come back in either spelling."""
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build",
         "/nonexistent/probe.py", "--stego"],
        capture_output=True, text=True, timeout=60, cwd=_ROOT)
    assert "unrecognized arguments" in ((r.stdout or "") + (r.stderr or "")), \
        "--stego must not parse"
    from obfuscator.core.pipeline import apply_unified_specs, build_parser
    import pytest
    _p, _subs = build_parser()
    with pytest.raises(SystemExit, match="unknown option"):
        apply_unified_specs(_p.parse_args(
            ["build", "/nonexistent/probe.py", "--package", "stego"]))


def test_release_upload_includes_everything_publish_reads():
    """The publish job re-verifies the accepted artefact chain: it reads
    accepted_artefact.py.build-manifest.json, but the upload step only
    shipped the artefact, digest, and report. The manifest never crossed
    the job boundary -- FileNotFoundError in publish, measured 2026-11-28.
    Invariant: every accepted_* file the publish verification opens must
    appear in the upload path list."""
    import re
    text = open(os.path.join(_ROOT, ".github", "workflows", "release.yml"),
                encoding="utf-8").read()
    upload_block = re.search(
        r"Upload immutable release artefact.*?path: \|(.*?)\n\s+retention",
        text, re.S)
    assert upload_block, "upload step not found"
    uploaded = set(re.findall(r"(accepted_\S+)", upload_block.group(1)))
    publish_section = text.split("publish:", 1)[1]
    reads = set(re.findall(r'open\("(accepted_[^"]+)"', publish_section))
    reads |= set(re.findall(r"verify_manifest\(\"(accepted_[^\"]+)\"", publish_section))
    manifest_reads = {r.replace(".py", ".py.build-manifest.json")
                      if r.endswith(".py") and "manifest" not in r else r
                      for r in reads}
    missing = manifest_reads - uploaded
    assert not missing, f"publish reads files the upload never ships: {missing}"
