"""LA-362 regression pins: feature-classification wiring evidence must
not be circular — phantom flags are never wired, real consumption is."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

CF = os.path.join(os.path.dirname(__file__), "..", "scripts",
                  "classify_features.py")


def test_classifier_excluded_from_corpus():
    src = open(CF).read()
    assert '"classify_features.py"' in src


def test_catalogs_stripped():
    src = open(CF).read()
    assert "_VERIFY" in src and "_RESEARCH" in src or "VERIFY" in src
    assert "CATALOG" in src


def test_existence_gate():
    src = open(CF).read()
    assert "if not cli_exists(flag):" in src


def test_phantom_flags_unwired_behavioral():
    import scripts.classify_features as cf
    cf._CONSUMERS = None
    # the audit's reproduction: nonexistent flags never wired
    assert cf.wired("--cpu-port") is False
    assert cf.wired("--proof-aware-optimizer") is False
    assert cf.wired("--dist-watermark") is False
    assert cf.wired("--verify-watermark-survivability") is False
    assert cf.wired("--definitely-nonexistent-xyzzy") is False


def test_real_flags_wired_behavioral():
    import scripts.classify_features as cf
    cf._CONSUMERS = None
    assert cf.wired("--validate") is True
    # --lowering was retired with the posture excision: like the other
    # deleted spellings it must classify as absent/unwired now.
    assert cf.wired("--lowering") is False
    # 2026-12-08 regression pin: the deleted opt-out flags must classify
    # as phantom/unwired -- they no longer exist on either CLI.
    assert cf.wired("--no-cfg-flatten") is False
    assert cf.wired("--no-mba-subs") is False
