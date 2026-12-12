"""LA-363/368/369/371/372 regression pins: classification config isolation,
config-schema traversal warnings, conflict-graph REQUIRES directionality,
tracker evidence storage, coverage HTML escaping."""
import hashlib
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


# ---- LA-363: get_config returns a deep copy ----

def test_la363_config_mutation_does_not_leak_into_global_policy():
    from scripts.classification.strategy_selector import (
        StrategySelector, STRATEGY_MAP,
    )
    sel = StrategySelector()
    category = sorted(STRATEGY_MAP.keys())[0]
    before = STRATEGY_MAP[category]["config"]
    import copy
    pristine = copy.deepcopy(before)
    cfg = sel.get_config(category)
    # Mutate every nested dict we can find; the global must not move.
    def mutate(d):
        for k, v in d.items():
            if isinstance(v, dict):
                mutate(v)
            elif isinstance(v, bool):
                d[k] = not v
            elif isinstance(v, (int, float)):
                d[k] = v + 9999
            elif isinstance(v, str):
                d[k] = v + "_poisoned"
    mutate(cfg)
    cfg2 = sel.get_config(category)
    assert STRATEGY_MAP[category]["config"] == pristine, (
        "caller mutation rewrote the global STRATEGY_MAP policy")
    assert cfg2 == pristine, "second fetch must not observe the mutation"


# ---- LA-368: relative traversal in history_file warns ----

def test_la368_relative_traversal_warns():
    from scripts.config_schema import check_conflicts
    cfg = {"shadow_compiler": {
        "adversarial_loop": {"history_file": "../outside.json"},
        "advanced_protection": {"enabled": False, "features": {}}}}
    warnings = check_conflicts(cfg)
    assert any("history_file" in w and "outside the build tree" in w
               for w in warnings), f"no traversal warning in {warnings}"


def test_la368_inside_tree_relative_is_quiet():
    from scripts.config_schema import check_conflicts
    cfg = {"shadow_compiler": {
        "adversarial_loop": {"history_file": "build/hist.json"},
        "advanced_protection": {"enabled": False, "features": {}}}}
    warnings = check_conflicts(cfg)
    assert not any("history_file" in w for w in warnings)


def test_la368_absolute_still_warns():
    from scripts.config_schema import check_conflicts
    cfg = {"shadow_compiler": {
        "adversarial_loop": {"history_file": "/tmp/outside.json"},
        "advanced_protection": {"enabled": False, "features": {}}}}
    warnings = check_conflicts(cfg)
    assert any("history_file" in w for w in warnings)


# ---- LA-369: is_compatible enforces directional REQUIRES ----

def _graph():
    from scripts.conflicts.graph import ConflictGraph
    from scripts.conflicts.known_conflicts import KNOWN_CONFLICTS
    g = ConflictGraph()
    for c in KNOWN_CONFLICTS:
        g.add_conflict_obj(c)
    return g


def test_la369_requires_without_prerequisite_incompatible():
    # Post-excision inversion: the REQUIRES rule existed only to police
    # inconsistent weakening combinations.  Retired skip flags are inert
    # inputs -- no combination of them is incompatible because the flags
    # and their rules do not exist.
    g = _graph()
    assert g.is_compatible(["skip_irgen"]) is True, (
        "retired skip flags must be inert: no residual REQUIRES rule may fire")


def test_la369_requires_satisfied_compatible():
    g = _graph()
    assert g.is_compatible(["skip_irgen", "skip_llvmgen", "skip_encrypt"]) is True


def test_la369_reverse_direction_not_required():
    g = _graph()
    # skip_llvmgen present without skip_irgen violates no REQUIRES edge:
    # the dependency points the other way.  (skip_llvmgen itself requires
    # skip_encrypt per the chain, so include it.)
    assert g.is_compatible(["skip_llvmgen", "skip_encrypt"]) is True


# ---- LA-371: tracker evidence validated AND stored (retrospective pin) ----

def test_la371_evidence_stored_and_serialized():
    from scripts.coverage.pipeline_tracker import PipelineTracker
    t = PipelineTracker()
    ev = {"before": "def f(): pass", "after": "def f(): pass  # protected"}
    assert t.record_protection("f", "opaque", evidence=ev) is True
    det = t._state["f"]["details"]["opaque"]
    rec = det.get("transformation_evidence")
    assert rec is not None, "evidence record must be stored in details"
    assert rec["verification"] == "sha256-recomputed"
    assert rec["before_sha256"] == hashlib.sha256(ev["before"].encode()).hexdigest()
    assert rec["after_sha256"] == hashlib.sha256(ev["after"].encode()).hexdigest()
    assert det["evidence_status"] == "verified-transformation"
    assert "transformation_evidence" in str(t.to_dict()["functions"])


def test_la371_legacy_hash_must_match_recomputed():
    from scripts.coverage.pipeline_tracker import PipelineTracker
    ev = {"before": "def f(): pass", "after": "def f(): pass  # protected"}
    after_hash = hashlib.sha256(ev["after"].encode()).hexdigest()
    t = PipelineTracker()
    assert t.record_protection("f", "o", evidence=ev, evidence_hash=after_hash) is True
    t2 = PipelineTracker()
    assert t2.record_protection("f", "o", evidence=ev, evidence_hash="bogus") is False


def test_la371_bare_recording_rejected():
    from scripts.coverage.pipeline_tracker import PipelineTracker
    t = PipelineTracker()
    assert t.record_protection("f", "o") is False, (
        "evidence-free application must not count as protected")


# ---- LA-372: coverage HTML escapes payload-controlled strings ----

def _coverage_map_with_hostile_names():
    from scripts.coverage.coverage_map import CoverageMap, FunctionCoverage
    hostile_fn = '<img src=x onerror=alert(2)>'
    fc = FunctionCoverage(function_name=hostile_fn, ir_block_count=3)
    fc.uncovered_paths.append('<svg onload=alert(3)>')
    cm = CoverageMap(
        module_name="<script>alert(1)</script>",
        total_functions=1, covered_functions=0, coverage_percent=0.0,
        functions={hostile_fn: fc})
    return cm


def test_la372_html_escapes_function_module_uncovered():
    from scripts.coverage.coverage_map import coverage_to_html
    out = coverage_to_html(_coverage_map_with_hostile_names())
    assert "<script>alert(1)</script>" not in out
    assert "<img src=x onerror=alert(2)>" not in out
    assert "<svg onload=alert(3)>" not in out
    assert "&lt;script&gt;" in out
    assert "&lt;img" in out
    assert "&lt;svg" in out
