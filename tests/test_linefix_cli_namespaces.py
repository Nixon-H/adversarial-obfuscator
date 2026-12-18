"""LA-254/255 regression pins: documented comma-separated namespace forms
must parse, and `--verify all no-x` must selectively negate."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import build as b  # noqa: E402


class _O:
    pass


def test_skip_config_is_inert_and_protection_stays_pinned():
    # The skip/exclude machinery is gone with the excision: nothing reads
    # opts.skip anymore, so a caller smuggling the old config shape through
    # the internal API cannot reduce the protection posture.  The meaningful
    # successor assertion is that the unconditional pins survive contact
    # with the dead input.
    for skip_value in (["obfuscate,relay"], ["obfuscate", "relay"],
                       ["nonexistent-stage-xyz"]):
        opts = _O()
        b._set_defaults(opts)
        opts.skip = skip_value
        opts.exclude = []
        b._apply_build_namespaces(opts)
        assert getattr(opts, "skip_obfuscate", False) is False
        assert opts.data_obfuscation is True
        assert opts.function_intent is True
        assert opts.speculation_obfuscation is True
        assert opts.advanced_protection is True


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


def test_classify_registry_has_no_skip_capability_entries():
    """The skip-* feature family does not exist post-excision: protection is
    unconditional, there is nothing to skip.  Registry entries advertising
    `Skip Obfuscate`/`--skip irgen` describe a capability the product does
    not have — operator-facing hallucination."""
    import re as _re
    src = open(os.path.join(ROOT, "scripts", "classify_features.py"),
               encoding="utf-8").read()
    assert not _re.search(r'"name":\s*"Skip ', src), (
        "skip-capability entries reappeared in the feature registry")
    assert '"--skip' not in src, "retired --skip spellings in registry cli_flags"


def test_classify_registry_dead_flag_count_does_not_grow():
    """Baseline-pin: entries whose cli_flag is a retired spelling are a
    known residual (the features are unconditional now; the per-entry
    adjudication is followup work).  The count must not GROW — new dead
    entries mean new hallucinated CLI surface."""
    import re as _re
    src = open(os.path.join(ROOT, "scripts", "classify_features.py"),
               encoding="utf-8").read()
    flags = _re.findall(r'"cli_flag":\s*"(--[a-z0-9-]+)', src)
    build_src = open(os.path.join(ROOT, "scripts", "build.py"),
                     encoding="utf-8").read()
    live = set(_re.findall(r"add_argument\([^)]*?[\"'](--[a-z0-9-]+)[\"']",
                           build_src))
    pipe_src = open(os.path.join(ROOT, "obfuscator", "core", "pipeline.py"),
                    encoding="utf-8").read()
    live |= set(_re.findall(r"add_argument\([^)]*?[\"'](--[a-z0-9-]+)[\"']",
                            pipe_src))
    dead = [f for f in flags if f not in live]
    assert not dead, (
        "dead-flag registry entries grew beyond the adjudicated baseline: "
        "dead spellings: %r" % (dead,))
