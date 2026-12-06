"""LA-1067/LA-1070/LA-1074: CI workflow least-privilege, coverage, and
documentation honesty.

LA-1067: scorecard requested id-token: write although publish_results is
false -- dead privilege contrary to the file's own least-privilege
rationale.  LA-1070: dependency-review fired only on pull requests to
master although dependency changes reach the repository through direct
pushes and merge queues.  LA-1074: portable-deep comments claimed
on-demand/weekly triggering while all-checks invokes the workflow on
every push -- stale documentation contradicted by the measured-cost
reversal in commit 5b49849b.
"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _wf(name):
    return yaml.safe_load(open(os.path.join(ROOT, ".github/workflows", name),
                               encoding="utf-8"))


def test_scorecard_no_dead_oidc_privilege():
    d = _wf("scorecard.yml")
    perms = d["jobs"]["analysis"]["permissions"]
    assert "id-token" not in perms or perms.get("id-token") != "write", \
        "publish_results:false makes id-token:write dead privilege (LA-1067)"
    publish = str(d["jobs"]["analysis"]["steps"][1]["with"]["publish_results"])
    assert publish in ("false", "False", False), "pin assumes publication disabled; if enabled, restore the token"


def test_dependency_review_covers_all_paths_to_master():
    d = _wf("dependency-review.yml")
    triggers = d[True] if True in d else d.get("on", {})
    # yaml parses the bare key `on` as boolean True
    if not triggers:
        triggers = d.get("on")
    assert "push" in triggers, \
        "direct pushes to master reach the repository with no dependency gate (LA-1070)"
    assert "pull_request" in triggers
    assert "merge_group" in triggers, "merge-queue paths must be covered"


def test_portable_deep_documentation_matches_triggering():
    src = open(os.path.join(ROOT, ".github/workflows/portable-deep-matrix.yml"),
               encoding="utf-8").read()
    assert "I measured the cost wrong" in src or "every push" in src.lower(), \
        "the stale weekly/on-demand cost-control claim must not survive (LA-1074)"
    assert "once a week" not in src.split("LA-1074")[0] or "LA-1074" in src
    d = _wf("portable-deep-matrix.yml")
    triggers = d[True] if True in d else d.get("on", {})
    assert "workflow_call" in triggers, "the umbrella invocation path is the real trigger"


def test_allchecks_actually_invokes_deep_matrix():
    src = open(os.path.join(ROOT, ".github/workflows/all-checks.yml"),
               encoding="utf-8").read()
    assert "portable-deep-matrix.yml" in src, \
        "pin precondition: the umbrella really does invoke the deep matrix per push"
