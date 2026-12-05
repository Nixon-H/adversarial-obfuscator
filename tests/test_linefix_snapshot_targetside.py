"""LA-164/165 regression pins: target-side find_spec resolution, vacuous
visibility, and identical-build version binding."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_targetside_resolution():
    import obfuscator.frozen_snapshot as fs
    ctx = fs.build_snapshot_context()
    bogus = {n: {"path": "/nonexistent-prefix/" + n + ".py", "sha256": e["sha256"]}
             for n, e in list(ctx["files"].items())[:3]}
    assert fs.verify_snapshot(bogus, ctx["tag"]) == "ok"


def test_vacuous_verdict_visible():
    import obfuscator.frozen_snapshot as fs
    ctx = fs.build_snapshot_context()
    fake = {"nonexistent_module_xyz": {"path": "/nowhere/x.py", "sha256": "a" * 64}}
    assert fs.verify_snapshot(fake, ctx["tag"]) == "vacuous"


def test_vacuous_never_kills_by_construction():
    # the pipeline kills only on == "mismatch"; vacuous must be a distinct string
    import obfuscator.frozen_snapshot as fs
    assert fs.GATE_VACUOUS != fs.GATE_MISMATCH
    assert fs.GATE_VACUOUS == "vacuous"


def test_mismatch_still_detected():
    import obfuscator.frozen_snapshot as fs
    ctx = fs.build_snapshot_context()
    corrupt = dict(list(ctx["files"].items())[:1])
    name, entry = list(corrupt.items())[0]
    corrupt[name] = {"path": entry["path"], "sha256": "0" * 64}
    assert fs.verify_snapshot(corrupt, ctx["tag"]) == "mismatch"


def test_tag_binding_includes_build_string():
    import obfuscator.frozen_snapshot as fs
    import sys as _s
    tag = fs.build_tag()
    assert "|" in tag and _s.version.split()[0] in tag or _s.version in tag, \
        "tag must bind the full interpreter build string"


def test_emitted_snippet_resolution():
    import obfuscator.frozen_snapshot as fs
    ctx = fs.build_snapshot_context()
    snippet = fs.emit_snapshot_snippet(ctx["files"], ctx["tag"])
    assert "find_spec" in snippet, "emitted gate lacks target-side resolution"
    assert "vacuous" in snippet, "emitted gate lacks vacuous visibility"
    ns = {}
    exec(compile(snippet, "<t>", "exec"), ns)
    assert ns["_nx_snapshot_gate"]() == "ok"
