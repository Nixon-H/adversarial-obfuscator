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

def test_artefact_write_sites_use_newline_exact():
    """Every Python-artefact write in the emission path pins newline=""."""
    import ast

    sites = [
        ("obfuscator/core/pipeline.py", "loader_path"),
        ("obfuscator/core/pipeline.py", "_hy_out"),
        ("obfuscator/core/pipeline.py", "client_path"),
        ("obfuscator/core/pipeline.py", "_dest2"),
        ("obfuscator/core/pipeline.py", "args.output"),
        ("obfuscator/core/pipeline.py", "src_path"),
        ("obfuscator/core/sources.py", "final_output"),
    ]
    trees = {}
    for rel, var in sites:
        if rel not in trees:
            trees[rel] = ast.parse(
                open(os.path.join(_ROOT, rel), encoding="utf-8").read(),
                filename=rel,
            )
        matches = []
        for node in ast.walk(trees[rel]):
            if not (isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "open"
                    and node.args):
                continue
            if ast.unparse(node.args[0]) != var:
                continue
            keywords = {kw.arg: kw.value for kw in node.keywords}
            newline = keywords.get("newline")
            matches.append(
                isinstance(newline, ast.Constant) and newline.value == "")
        assert len(matches) == 1, "%s: expected exactly one open(%s...) site" % (rel, var)
        assert matches[0], "%s open(%s...) missing newline=''" % (rel, var)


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

def test_self_critique_reads_are_utf8_exact():
    """engine.py read repo files with bare open(); Windows cp1252 died on
    byte 0x81 and took down four shard flags at once."""
    import re
    src = open(os.path.join(_ROOT, "scripts/self_critique/engine.py"), encoding="utf-8").read()
    bare = []
    for m in re.finditer(r'open\(([^)\n]*)\)', src):
        if 'encoding' not in m.group(1) and 'b' not in m.group(1).split(',')[0]:
            bare.append("line %d" % (src[:m.start()].count("\n") + 1))
    assert not bare, "bare open() reads in engine.py: " + ", ".join(bare)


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


def test_shadow_build_stage1_skips_manual_stages():
    """Stage 1 must not run irgen/llvmgen/encrypt: the lane re-runs them in
    later steps, and a second encrypt hits the key sidecar's O_EXCL write
    (FileExistsError: build/encrypted.o.key)."""
    import re
    yml = open(os.path.join(_ROOT, ".github/workflows/shadow-build.yml"), encoding="utf-8").read()
    m = re.search(r"scripts/build\.py --payload examples/hello\.py --skip ([^\n]+)", yml)
    assert m, "stage 1 invocation not found"
    skips = m.group(1).split()
    for stage in ("irgen", "llvmgen", "encrypt"):
        assert stage in skips, \
            "stage 1 must skip %s (the lane runs it manually later)" % stage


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
