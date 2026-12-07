"""LA-592/593 regression pins: CLI reference generation honesty."""
import sys

sys.path.insert(0, ".")
import scripts.gen_cli_reference as g


def test_la592_help_extraction_positive_control():
    txt = g._help_text("build")
    assert "usage:" in txt


def test_la592_returncode_and_usage_validated():
    src = open("scripts/gen_cli_reference.py").read()
    assert "proc.returncode != 0" in src
    assert "no usage text" in src


def test_la593_notes_keys_all_live():
    union = g._help_text("build") + "\n" + g._help_text("loader")
    stale = g.validate_notes_against_parser(union)
    assert stale == [], "every NOTES key must correspond to a live flag: %s" % stale


def test_la593_stale_key_detection():
    union = g._help_text("build")
    g.NOTES["nonexistent-flag-xyz-test"] = "probe"
    try:
        stale = g.validate_notes_against_parser(union)
        assert "nonexistent-flag-xyz-test" in stale
    finally:
        del g.NOTES["nonexistent-flag-xyz-test"]


def test_la593_banner_discloses_verification_status():
    assert "manually maintained assessments" in g._NOTES_STATUS_BANNER
    assert "not assurance evidence" in g._NOTES_STATUS_BANNER
