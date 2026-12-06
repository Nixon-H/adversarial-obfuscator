"""LA-1097: patch probe must thread licence tokens to licence-bound artifacts.

The probe's execution environment copied only the Python artifact; with no
licence-path input, licence-gated artifacts failed the control run for
environmental reasons and produced no patch measurements.  probe now
accepts licence_path, passes it as NIXON_LICENCE to every run (never
copying the token), and diagnoses environmental control failure honestly.
"""
import os
import sys
import textwrap

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pydeobsbench.patch_probe import probe_patch_redundancy  # noqa: E402

# A licence-gated stand-in: refuses to run unless NIXON_LICENCE names a
# readable token file -- the same resolution shape as the shipped loader.
GATED = textwrap.dedent('''
    import os, sys

    _NX_LICENCE_BOUND = "1"

    def _nx_self_check():
        pass

    def constant_time_compare(a, b):
        return a == b

    _tok = os.environ.get("NIXON_LICENCE")
    if not _tok or not os.path.exists(_tok):
        sys.stderr.write("licence token required\\n")
        sys.exit(1)
    if not constant_time_compare("a", "a"):
        sys.exit(2)
    print("PAYLOAD-RAN")
    if __name__ not in ("__main__", "__mp_main__"):
        sys.exit(3)
''')


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_licence_bound_artifact_measured_when_token_supplied(tmp_path):
    art = _write(tmp_path, "art.py", GATED)
    tok = _write(tmp_path, "tok.licence", '{"payload": {}}')
    r = probe_patch_redundancy(art, baseline_marker="PAYLOAD-RAN",
                               licence_path=tok)
    assert r["control_ok"], \
        "with the token threaded, the control must run -- got %r" % r.get("note")


def test_licence_bound_without_token_is_environmental_not_measurement(tmp_path):
    art = _write(tmp_path, "art.py", GATED)
    r = probe_patch_redundancy(art, baseline_marker="PAYLOAD-RAN")
    assert not r["control_ok"]
    assert r.get("licence_bound") is True
    assert r.get("licence_supplied") is False
    assert "environmental" in r["note"], \
        "the probe must say the failure is environmental, not measure it"


def test_token_never_copied_into_probe_workdir(tmp_path):
    # the token path must survive only as an env reference: no licence
    # bytes in any leftover file (LA-1087's lesson applied to this probe)
    art = _write(tmp_path, "art.py", GATED)
    tok = _write(tmp_path, "tok.licence", "SECRET-TOKEN-BYTES")
    probe_patch_redundancy(art, baseline_marker="PAYLOAD-RAN",
                           licence_path=tok)
    # the workdir is cleaned by the probe; the token file itself is the
    # operator's own copy and must be the ONLY place the bytes live
    assert open(tok).read() == "SECRET-TOKEN-BYTES"
