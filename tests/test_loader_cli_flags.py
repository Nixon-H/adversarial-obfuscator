"""The loader build's flags must behave as documented.

Three things this round changed on the loader CLI:

* ``--opt-level`` is gone: both CLIs emit the maximum transform ladder
  unconditionally rather than offering a weaker tier.
* section splitting is ON unconditionally -- the dedicated flags were
  removed per the operator's no-new-flags hard rule (2026-12-06).
* ``--watermark`` is the loader's watermark message; ``--lock-hwid`` is
  gone as a flag and lives under ``--access lock-hwid=`` now.
"""
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from obfuscator.core.pipeline import apply_unified_specs, build_parser  # noqa: E402

PAYLOAD = 'def main():\n    print("FLAG-OK")\n\nif __name__ == "__main__":\n    main()\n'


def _parse(argv):
    parser, _subs = build_parser()
    return apply_unified_specs(parser.parse_args(argv))


def test_section_split_is_on_by_default():
    """The whole encrypted payload should not sit in one buffer."""
    assert _parse(["build", "p.py"]).section_split is True


def test_no_section_split_flags_exist():
    # Operator hard rule: no new flags.  Section splitting is always on;
    # neither the positive nor the negative form may parse.
    for dead in ("--no-section-split", "--section-split"):
        try:
            _parse(["build", "p.py", dead])
            raise AssertionError("%s must not parse" % dead)
        except SystemExit:
            pass


def test_opt_level_is_not_a_loader_choice():
    """The transform ladder is fixed at maximum; level selection is gone."""
    assert _parse(["build", "p.py"]).opt_level == 5
    try:
        _parse(["build", "p.py", "--opt-level", "2"])
        raise AssertionError("--opt-level must not parse")
    except SystemExit:
        pass


def test_the_watermark_flag_is_the_loader_watermark():
    """--watermark is the loader's watermark message (not the licence)."""
    args = _parse(["build", "p.py", "--watermark", "W"])
    assert args.watermark == "W"
    assert args.lock_hwid == ""


def test_watermark_gate_is_emitted_into_the_loader():
    """The gate emission itself carries the message and the armed marker."""
    from obfuscator.core.pipeline import generate_hybrid_loader_script
    src, _, _ = generate_hybrid_loader_script(
        {"windows": "", "linux": "", "darwin": ""}, b"", "ab" * 32,
        build_id="bid-wm", watermark="W")
    assert "_NX_WATERMARK_GATE" in src
    assert "_NX_WATERMARK_MSG = 'W'" in src



@pytest.mark.nixon_timeout(180)
def test_the_watermark_flag_arms_the_loader_watermark_gate(tmp_path):
    """--watermark is the loader's watermark message, and it is reachable."""
    source = tmp_path / "p.py"
    source.write_text(PAYLOAD, encoding="utf-8")
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build",
         str(source), "--watermark", "W", "--skip-cloud"],
        capture_output=True, text=True, timeout=2400, env=env, cwd=str(tmp_path))
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    # The gate is armed: the shipped loader itself carries the message. The
    # input p.py is intentionally excluded -- counting every *.py in cwd made
    # this check pass even when the build emitted no artifact at all.
    candidates = list(tmp_path.glob("dist-staging/p-*/p_protected.py"))
    assert candidates, "the build produced no shipped loader"
    loader_text = candidates[0].read_text(encoding="utf-8", errors="replace")
    assert "_NX_WATERMARK_GATE" in loader_text
    assert "_NX_WATERMARK_MSG = 'W'" in loader_text


@pytest.mark.nixon_timeout(180)
def test_the_lock_hwid_flag_does_not_warn(tmp_path):
    source = tmp_path / "p.py"
    source.write_text(PAYLOAD, encoding="utf-8")
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = ROOT + os.pathsep + env.get("PYTHONPATH", "")
    proc = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build",
         str(source), "--access", "lock-hwid=W", "--skip-cloud"],
        capture_output=True, text=True, timeout=2400, env=env, cwd=str(tmp_path))
    combined = proc.stdout + proc.stderr
    assert proc.returncode == 0, proc.stdout[-2000:] + proc.stderr[-2000:]
    assert list(tmp_path.glob("dist-staging/p-*/p_protected.py")), (
        "the lock-hwid build produced no shipped loader")
    assert "deprecated" not in combined, (
        "--lock-hwid must not warn about a deprecation it does not have")
