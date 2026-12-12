"""irgen must read its input as utf-8 regardless of locale encoding.

The obfuscated pipeline writes unicode-mimic identifiers with explicit
utf-8 (atomic_write carries encoding="utf-8" with the Windows comment).
The irgen read side was unqualified, so the locale default decided — and
on Windows cp1252 the utf-8 continuation bytes (0x8d et al.) are
undefined, killing irgen with UnicodeDecodeError before compilation even
began.  Whether a build contained unicode-mimic names depended on the
entropy draw, which is why the failure surfaced only for some seeds —
the windows-latest flag-shard --seed failure of 2026-12-11.

The strict-C locale reproduces the Windows mechanism on any host: with
locale coercion and utf-8 mode disabled, the preferred encoding is ASCII
and an unqualified open of a unicode-identifier file dies exactly as it
does under cp1252.  These pins run irgen that way; pre-fix they fail,
post-fix they pass.
"""
import os
import subprocess
import sys

import pytest

_PROBE = "_ξΌјӱϠІ = lambda x: x + 1\n_ωξł = _ξΌјӱϠІ(41)\nprint(_ωξł)\n"


def _strict_c_env():
    env = dict(os.environ)
    env["LC_ALL"] = "C"
    env["PYTHONCOERCECLOCALE"] = "0"
    env["PYTHONUTF8"] = "0"
    return env


def test_unqualified_open_dies_under_strict_c_locale(tmp_path):
    """Pin the mechanism itself: if python ever stops honouring the
    strict-C locale simulation the irgen pins below would pass vacuously."""
    probe = tmp_path / "probe.py"
    probe.write_text(_PROBE, encoding="utf-8")
    r = subprocess.run(
        [sys.executable, "-c", "open(%r).read()" % str(probe)],
        capture_output=True, env=_strict_c_env())
    assert r.returncode != 0, (
        "the locale simulation no longer makes unqualified opens fail — "
        "the irgen encoding pins are vacuous")


def test_irgen_compiles_unicode_input_under_strict_c_locale(tmp_path):
    probe = tmp_path / "probe.py"
    probe.write_text(_PROBE, encoding="utf-8")
    out = tmp_path / "probe.ir"
    r = subprocess.run(
        [sys.executable, "-m", "irgen", str(probe), "-o", str(out)],
        capture_output=True, env=_strict_c_env(),
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    assert r.returncode == 0, (
        "irgen must read its input as utf-8 independent of locale: "
        + (r.stderr or b"").decode("utf-8", "replace")[-300:])


def test_irgen_tools_read_input_as_utf8_source(tmp_path):
    """The sibling irgen tools shared the same unqualified-open defect."""
    import inspect
    import irgen.chaff_circuits, irgen.fragmentation, irgen.jit_template
    for mod in (irgen.chaff_circuits, irgen.fragmentation, irgen.jit_template):
        src = inspect.getsource(mod)
        for line in src.splitlines():
            if "open(args.input" in line and "encoding" not in line:
                pytest.fail(
                    "%s reads args.input without explicit encoding: %s"
                    % (mod.__name__, line.strip()))
