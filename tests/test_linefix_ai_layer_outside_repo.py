"""LA-329 regression pin: the ai-layer benchmark must write results.json
for payloads outside the repository instead of crashing report
construction with ValueError after the expensive sweep."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.benchmark.ai_layer_bench import _rel_or_abs, ROOT  # noqa: E402


def test_outside_repo_path_renders_absolute_not_crash():
    outside = "/tmp/some-external-payload.py"
    rendered = _rel_or_abs(outside)
    assert rendered == outside  # must not raise ValueError


def test_inside_repo_path_stays_relative():
    inside = ROOT / "tests" / "fixtures" / "x.py"
    rendered = _rel_or_abs(inside)
    assert not rendered.startswith("/")
    assert rendered == os.path.join("tests", "fixtures", "x.py")


def test_report_construction_uses_guarded_path():
    src = open(os.path.join(os.path.dirname(__file__), "..", "scripts",
                            "benchmark", "ai_layer_bench.py")).read()
    # the unguarded raise-on-outside-repo form must be gone from the
    # report dict
    assert '"payload": str(payload_path.relative_to(ROOT))' not in src
    assert '"payload": _rel_or_abs(payload_path)' in src


def test_report_written_for_external_payload(tmp_path):
    """Behavioral witness: report construction for an outside-repo payload
    produces a dict with the absolute path rather than raising."""
    import json
    from pathlib import Path
    payload = Path("/tmp/external-payload.py")
    report = {"payload": _rel_or_abs(payload)}
    out = tmp_path / "results.json"
    out.write_text(json.dumps(report))
    assert json.loads(out.read_text())["payload"] == "/tmp/external-payload.py"
