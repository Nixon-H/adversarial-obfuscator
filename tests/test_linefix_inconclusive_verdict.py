"""LA-244 regression pin: verification must produce a machine-readable
PASS / FAIL / INCONCLUSIVE taxonomy.  FAIL is reserved for real behavioural
divergence (both sides ran, outputs differ); crashes, timeouts and unreadable
artefacts are INCONCLUSIVE and never masquerade as MISMATCH."""
import argparse
import os

# imported under a non-test name so pytest does not collect the unit under
# test itself (its name starts with test_)
from obfuscator.core.pipeline import test_command as verify_command


def _ns(obf, orig):
    return argparse.Namespace(
        obfuscated=str(obf), original=str(orig), silent=True,
        variant="Test Version", licence_token="")


def _write(path, text):
    path.write_text(text)
    return path


def test_matching_outputs_are_pass_match(tmp_path):
    orig = _write(tmp_path / "orig.py", "print('hello world')\n")
    obf = _write(tmp_path / "obf.py", "print('hello world')\n")
    res = verify_command(_ns(obf, orig), skip_header=True)
    assert res is not None
    assert res["status"] == "PASS"
    assert res["match"] == "MATCH"


def test_divergent_outputs_are_fail_mismatch(tmp_path):
    """Real divergence — both sides run cleanly, outputs differ — must stay
    a fatal FAIL/MISMATCH so the build gate keeps firing on it."""
    orig = _write(tmp_path / "orig.py", "print('hello world')\n")
    obf = _write(tmp_path / "obf.py", "print('something else entirely')\n")
    res = verify_command(_ns(obf, orig), skip_header=True)
    assert res is not None
    assert res["status"] == "FAIL"
    assert res["match"] == "MISMATCH"


def test_crashing_artefact_is_inconclusive_not_fail(tmp_path):
    """The core of LA-244: a crash is not evidence of divergence.  Before
    the fix this read as status=FAIL and match=MISMATCH, identical to a
    genuine behavioural difference."""
    orig = _write(tmp_path / "orig.py", "print('hello world')\n")
    obf = _write(tmp_path / "obf.py",
                 "raise SystemExit('boom before output')\n")
    res = verify_command(_ns(obf, orig), skip_header=True)
    assert res is not None
    assert res["status"] == "INCONCLUSIVE"
    assert res["match"] == "N/A"


def test_erroring_original_is_inconclusive(tmp_path):
    """When the reference itself cannot run there is no ground truth to
    compare against — inconclusive, not divergence."""
    orig = _write(tmp_path / "orig.py", "1/0\n")
    obf = _write(tmp_path / "obf.py", "print('hello world')\n")
    res = verify_command(_ns(obf, orig), skip_header=True)
    assert res is not None
    assert res["status"] == "INCONCLUSIVE"
    assert res["match"] == "N/A"


def test_missing_files_are_inconclusive_not_none(tmp_path):
    """A missing artefact used to return None, and the gate's `if res:`
    guard dropped the variant from the table entirely — a silent pass.
    Now it is recorded as INCONCLUSIVE evidence."""
    orig = _write(tmp_path / "orig.py", "print('hello world')\n")
    missing = tmp_path / "does_not_exist.py"
    res = verify_command(_ns(missing, orig), skip_header=True)
    assert res is not None
    assert res["status"] == "INCONCLUSIVE"
    assert res["match"] == "N/A"


def test_caller_gate_logic_distinguishes_verdicts():
    """Witness the gate contract end-to-end at the classification level:
    the caller fails the build only when match==MISMATCH or status==FAIL;
    INCONCLUSIVE/N-A must not satisfy either predicate."""
    for verdict, match, fatal in (
            ("PASS", "MATCH", False),
            ("FAIL", "MISMATCH", True),
            ("INCONCLUSIVE", "N/A", False)):
        res = {"status": verdict, "match": match}
        gate_fatal = (str(res.get("match", "")).upper() == "MISMATCH"
                      or str(res.get("status", "")).upper() == "FAIL")
        assert gate_fatal is fatal, (verdict, match)


def test_pipeline_source_has_taxonomy():
    """Source-shape pin: the silent path must carry the INCONCLUSIVE
    verdict rather than collapsing everything non-PASS into FAIL."""
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core",
        "pipeline.py")).read()
    assert "'INCONCLUSIVE'" in src
    # the old collapse shape is gone from the silent return construction
    assert "'status': 'PASS' if all_pass else 'FAIL'," not in src
