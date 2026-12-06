"""LA-239 regression pin: a farm build whose AST pre-pass fails must fail
closed rather than upload unprotected raw source for the non-local blobs."""
import os
import re


def test_farm_ast_failure_fails_closed():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    # the old downgrade pattern must be gone
    assert 'uploading raw source" % _fa_exc' not in src
    # the exception handler must raise before any upload can happen
    handler = src.split("except Exception as _fa_exc:", 1)[1]
    handler = handler.split("_farm_upload_sha", 1)[0]
    assert "raise SystemExit" in handler
    assert "_farm_src = source" not in handler


def test_no_change_case_still_proceeds():
    # feature preservation: when the AST layer legitimately no-ops (raw ==
    # transformed) there is no asymmetry, so the build may continue --
    # the fail-closed path must trigger only on real transform failure.
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    assert "AST layer produced no" in src  # informational no-op path intact
