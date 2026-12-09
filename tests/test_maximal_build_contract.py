"""Contract regression tests for unconditional maximal protection.

The 2026-12 operator rule is not a deprecation policy: spellings that make an
artifact weaker must fail to parse, and the small-pipeline maximal build must
not spend quadratic effort re-protecting compiler-runtime scaffolding.
"""
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def test_removed_weakening_spellings_do_not_parse_in_loader_cli():
    from obfuscator.core.pipeline import build_parser

    parser, _ = build_parser()
    for argv in (
        ["build", "p.py", "--anti-rea-level", "maximum"],
        ["build", "p.py", "--exclude", "rea"],
        ["build", "p.py", "--debug-dump-raw"],
        ["build", "p.py", "--section-count", "2"],
        ["build", "p.py", "--opt-level", "1"],
        ["build", "p.py", "--pin-structure"],
        ["build", "p.py", "--lowering", "none"],
    ):
        try:
            parser.parse_args(argv)
        except SystemExit as exc:
            assert exc.code != 0
        else:
            raise AssertionError("weakening spelling parsed: %r" % (argv,))


def test_removed_weakening_spellings_do_not_parse_in_build_py():
    payload = os.path.join(ROOT, "tests", "fixtures", "test_payload.py")
    for flag in ("--anti-rea-level", "--exclude", "--skip", "--opt-level",
                 "--lowering", "--include-original"):
        proc = subprocess.run(
            [sys.executable, os.path.join(ROOT, "scripts", "build.py"),
             "--payload", payload, flag, "rea"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
            timeout=10)
        assert proc.returncode != 0, "%s unexpectedly parsed" % flag
        assert b"unrecognized arguments" in proc.stderr


def test_small_maximal_pipeline_is_bounded_and_executable():
    """Regression for the lowering-shim/VM/context-collapse amplification.

    Before deferring compiler-runtime shim injection, this 107-byte fixture
    expanded to multi-megabyte input and the enclosing build exceeded 180 s.
    The protection passes all remain enabled here; the bounded cost comes
    from transforming payload logic before prepending public runtime plumbing.
    """
    from obfuscator.core.pipeline import build_pipeline

    source = open(os.path.join(ROOT, "tests", "fixtures", "test_payload.py"),
                  encoding="utf-8").read()
    opts = {
        "opt_level": 5,
        "attention_poison": True,
        "attention_poison_fan_out": 8,
        "decoy_apis": True,
        "decoy_api_count": 5,
        "lowering": "all",
    }
    start = time.monotonic()
    result = build_pipeline(source, seed=123, extra_options=dict(opts))
    elapsed = time.monotonic() - start
    assert elapsed < 10.0, "small maximal pipeline took %.2fs" % elapsed
    assert len(result) < 200_000, "small maximal pipeline emitted %d bytes" % len(result)
    compile(result, "small-maximal.py", "exec")
