"""Regression tests for reachability feature-map references.

The feature map is the ground truth for reachability and retirement analysis.
Every string it carries must resolve against the live CLI grammar, build call
graph, Python module tree, runtime source tree, and tests directory.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts import build as build_mod  # noqa: E402
from scripts.reachability.analyzer import ReachabilityAnalyzer  # noqa: E402
from scripts.reachability.feature_map import ALL_FEATURES  # noqa: E402
from scripts.reachability.validation import format_issues, validate_feature_map  # noqa: E402


def test_feature_map_has_no_dangling_references():
    issues = validate_feature_map()
    assert not issues, format_issues(issues)


def test_retired_positive_transform_spellings_do_not_resolve():
    analyzer = ReachabilityAnalyzer()
    assert analyzer.trace_cli_flag("--cfg-flatten") == []
    assert analyzer.trace_cli_flag("--opaque-predicates") == []
    assert analyzer.trace_cli_flag("--mba-subs") == []
    # 2026-12-08: the negative opt-out spellings are themselves retired --
    # the transforms are unconditional and the controls no longer exist.
    assert analyzer.trace_cli_flag("--no-cfg-flatten") == []
    assert analyzer.trace_cli_flag("--no-opaque-predicates") == []
    assert analyzer.trace_cli_flag("--no-mba-subs") == []


def test_namespaced_cli_controls_resolve_exactly():
    analyzer = ReachabilityAnalyzer()
    positive = [
        "--skip obfuscate",
        "--skip generate-payload-h",
        "--research cfg-mutation",
        "--research diversity=N",
        "--verify proof-carrying",
        "--package cross=TARGETS",
        "--research struct-random",
        "--exclude rea.traps",
        # NOTE: no --transforms invocation can be positive here -- the
        # analyzer models the native build.py CLI, where the flag was
        # deleted 2026-12-08.  The loader pipeline still accepts the
        # operational tokens; that surface is pinned in
        # test_loader_controls_wired.py instead.
    ]
    for invocation in positive:
        assert analyzer.trace_cli_flag(invocation), invocation

    negative = [
        "--skip not-a-stage",
        "--research not-a-feature",
        "--verify not-a-report",
        "--package not-a-package",
        "--transforms not-a-transform",
        "--exclude rea.not-a-family",
        # retired 2026-12-08: the protection passes are unconditional, so
        # their tokens no longer exist; struct moved to --research.
        "--transforms struct",
        "--transforms data",
        "--transforms speculation",
        "--transforms function-intent",
        "--exclude transforms.cfg-flatten",
        "--exclude advanced-protection",
    ]
    for invocation in negative:
        assert analyzer.trace_cli_flag(invocation) == [], invocation


def test_import_chain_resolves_exact_dotted_module_not_top_level_only():
    analyzer = ReachabilityAnalyzer()
    missing = analyzer.trace_import_chain("scripts.stages.definitely_missing_module")
    assert missing[0].endswith("NOT FOUND")
    present = analyzer.trace_import_chain("scripts.stages.stage04_encrypt")
    assert "NOT FOUND" not in present[0]


def test_archived_features_do_not_advertise_live_links():
    archived = {
        "hpc_detect",
        "hw_entropy",
        "cache_bound",
        "branch_entangle",
        "multicore_entangle",
    }
    for name in archived:
        info = ALL_FEATURES[name]
        assert info.get("archived") is True
        for field in ("cli_flag", "stage_name", "impl_module", "runtime_file"):
            assert info.get(field) is None, (name, field, info.get(field))


class _Opts:
    pass


def _namespace_options(**updates):
    opts = _Opts()
    opts.skip = None
    opts.exclude = None
    opts.verify = None
    opts.research = None
    opts.package = None
    opts.transforms = None
    opts.validate = None
    opts.access = None
    for key, value in updates.items():
        setattr(opts, key, value)
    return build_mod._apply_build_namespaces(opts)


def test_research_and_verify_namespaces_set_their_live_destinations():
    opts = _namespace_options(research=["cfg-mutation"], verify=["proof-carrying"])
    assert opts.cfg_mutation is True
    assert opts.proof_carrying is True


def test_diversity_count_is_an_int_after_namespace_parsing():
    opts = _namespace_options(research=["diversity=3"])
    assert opts.diversity == 3
    assert isinstance(opts.diversity, int)
    assert opts.diversity > 0


def test_default_diversity_count_is_zero_not_string_or_none():
    opts = _namespace_options()
    assert opts.diversity == 0
    assert isinstance(opts.diversity, int)
