"""LA-974 regression pins: attacker execution control + candidate universe."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la974_candidate_universe_ast_filtered(tmp_path):
    from scripts.transfer.accumulating_attack import AccumulatingAttack
    from scripts.transfer.tasks import TASKS
    art = tmp_path / "art.py"
    art.write_text(
        "import os as _os\n"
        "def real_target():\n    return 1\n"
        "alias = real_target\n")
    tname = list(TASKS)[0]
    r = AccumulatingAttack().apply(str(art), TASKS[tname]["props"])
    cu = r["candidate_universe"]
    assert cu["defined_in_artifact"] == 1
    assert cu["excluded_imported_or_aliased"] >= 1


def test_la974_isolated_apply_roundtrips_state(tmp_path):
    from scripts.transfer.accumulating_attack import (
        AccumulatingAttack, apply_isolated)
    from scripts.transfer.tasks import TASKS
    import scripts.transfer.tasks as tm
    art = tmp_path / "art.py"
    art.write_text("def real_target():\n    return 1\n")
    tname = list(TASKS)[0]
    atk = AccumulatingAttack()
    out = apply_isolated(atk, str(art), tm.__file__, "TASKS", tname, timeout=60)
    assert "probes" in out
    assert isinstance(atk.state, dict)


def test_la974_parent_uncontaminated(tmp_path):
    from scripts.transfer.accumulating_attack import (
        AccumulatingAttack, apply_isolated)
    from scripts.transfer.tasks import TASKS
    import scripts.transfer.tasks as tm
    art = tmp_path / "art.py"
    art.write_text("def marker_fn():\n    return 1\n")
    tname = list(TASKS)[0]
    apply_isolated(AccumulatingAttack(), str(art), tm.__file__,
                   "TASKS", tname, timeout=60)
    assert "marker_fn" not in sys.modules
    assert "marker_fn" not in dir()


def test_la974_consumers_migrated():
    # LA-990/993 superseded the partial boundary: evaluate_blind and
    # evaluate_external no longer execute artifacts in-process at all --
    # neither for the attack (apply_isolated) nor for candidate enumeration.
    # The stronger contract pinned here: every artifact measurement in all
    # three consumers goes through a subprocess isolation boundary.
    src = open(ROOT + "/scripts/transfer/reproduce.py", encoding="utf-8").read()
    assert "apply_isolated" in src, "reproduce.py"
    for f in ("evaluate_blind.py", "evaluate_external.py"):
        src = open(ROOT + "/scripts/transfer/" + f, encoding="utf-8").read()
        assert "evaluate_cell" in src, f
        assert "exec_module" not in src, f
        assert "exec(compile" not in src, f


def test_la974_blind_tempdir_cleanup():
    src = open(ROOT + "/scripts/transfer/evaluate_blind.py", encoding="utf-8").read()
    assert 'tempfile.mkdtemp(prefix="nxk_blind_")' not in src
    # the isolation boundary's own scratch is context-managed
    iso = open(ROOT + "/scripts/transfer/isolated_eval.py", encoding="utf-8").read()
    assert "tempfile.TemporaryDirectory" in iso
    assert "mkdtemp" not in iso


def test_la975_fingerprint_uses_ast_not_comments_or_strings():
    from scripts.transfer.accumulating_attack import AccumulatingAttack
    src = '''\n# if this comment had for loops and try: markers they must not count\nTEXT = "if string for loop try: text is data, not control flow"\ndef target(xs):\n    if xs:\n        for x in xs:\n            pass\n    try:\n        return 1\n    except Exception:\n        return 0\ndef _hidden():\n    return None\n'''
    fp = AccumulatingAttack()._fingerprint(src)
    assert fp["basis"] == "ast_structure_not_lexical_substrings"
    assert fp["opaque_if"] == 1
    assert fp["loops"] == 1
    assert fp["try"] == 1
    assert fp["underscore_names"] == 1


def test_la975_unparseable_fingerprint_is_invalid_not_zero_evidence():
    from scripts.transfer.accumulating_attack import AccumulatingAttack
    fp = AccumulatingAttack()._fingerprint("def broken(:\n")
    assert fp["parse_error"] == 1
    assert fp["basis"] == "invalid_unparseable_source"
