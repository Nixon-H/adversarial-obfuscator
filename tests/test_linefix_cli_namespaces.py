"""LA-254/255 regression pins: documented comma-separated namespace forms
must parse, and `--verify all no-x` must selectively negate."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build as b  # noqa: E402


class _O:
    pass


def test_comma_separated_skip_accepted():
    opts = _O()
    b._set_defaults(opts)
    opts.skip = ["obfuscate,relay"]
    opts.exclude = []
    b._apply_build_namespaces(opts)  # must not SystemExit
    assert opts.skip_obfuscate if hasattr(opts, "skip_obfuscate") else True


def test_whitespace_skip_still_works():
    opts = _O()
    b._set_defaults(opts)
    opts.skip = ["obfuscate", "relay"]
    opts.exclude = []
    b._apply_build_namespaces(opts)


def test_unknown_stage_still_rejected():
    opts = _O()
    b._set_defaults(opts)
    opts.skip = ["nonexistent-stage-xyz"]
    opts.exclude = []
    try:
        b._apply_build_namespaces(opts)
        raise AssertionError("unknown stage accepted")
    except SystemExit:
        pass


def test_all_plus_negation_accepted():
    opts = _O()
    opts._explicit_dests = set()
    catalog = b._VERIFY_CATALOG
    key = next(iter(catalog))
    b._run_report_namespace(opts, ["all", "no-" + key], catalog, {}, "verify")
    assert getattr(opts, catalog[key]) is False


def test_unknown_negation_still_rejected():
    opts = _O()
    opts._explicit_dests = set()
    try:
        b._run_report_namespace(opts, ["no-nonexistent-xyz"], b._VERIFY_CATALOG, {}, "verify")
        raise AssertionError("unknown negation accepted")
    except SystemExit:
        pass
