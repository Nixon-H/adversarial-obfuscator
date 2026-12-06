"""LA-311 regression pins: assumption reports must not share mutable
objects — one report's checks must never rewrite another's."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REGISTRY = os.path.join(os.path.dirname(__file__), "..", "scripts",
                        "assumptions", "registry.py")


def test_register_copies():
    src = open(REGISTRY).read()
    assert "copy.deepcopy(a)" in src
    assert "assumption_tracker.register(a)" not in src


def test_reports_independent_behavioral():
    # the audit's reproduction: two consecutive reports must not share
    # the same Assumption objects.
    from scripts.assumptions.registry import register_all, FEATURE_ASSUMPTIONS
    from scripts.assumptions.tracker import AssumptionTracker
    t1 = AssumptionTracker()
    register_all(t1)
    t2 = AssumptionTracker()
    register_all(t2)
    # collect the registered objects from both trackers
    objs1 = []
    objs2 = []
    for store in (t1, t2):
        found = []
        for v in vars(store).values():
            if isinstance(v, dict):
                found.extend(x for x in v.values()
                             if hasattr(x, "feature"))
            elif isinstance(v, list):
                found.extend(x for x in v if hasattr(x, "feature"))
        if store is t1:
            objs1 = found
        else:
            objs2 = found
    assert objs1, "tracker 1 should hold registered assumptions"
    assert objs2, "tracker 2 should hold registered assumptions"
    ids1 = {id(o) for o in objs1}
    ids2 = {id(o) for o in objs2}
    assert not ids1 & ids2, "trackers must not share assumption objects"
    # and the module-scope templates must be untouched by registration
    for feats in FEATURE_ASSUMPTIONS.values():
        for a in feats:
            assert id(a) not in ids1 | ids2
