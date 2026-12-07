"""LA-787/789/790 regression pins: lattice consistency, honest registry, archived segregation."""
import ast
import sys

sys.path.insert(0, ".")
from scripts.reachability.analyzer import ReachabilityAnalyzer
from scripts.reachability.feature_map import ALL_FEATURES


def test_la787_no_count_based_override():
    src = open("scripts/reachability/analyzer.py").read()
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Compare):
            s = ast.unparse(node)
            assert not ("missing_links" in s and ">=" in s), \
                "raw missing-link count must not force UNREACHABLE"


def test_la789_diversity_no_phantom_control():
    assert ALL_FEATURES["diversity"]["cli_flag"] is None


def test_la790_archived_segregated(tmp_path):
    bp = tmp_path / "build.py"
    bp.write_text("# empty\n")
    a = ReachabilityAnalyzer(str(bp))
    rep = a.generate_report()
    n_archived = sum(1 for v in ALL_FEATURES.values() if v.get("archived"))
    assert rep.archived_count == n_archived
    live = rep.reachable_count + rep.partially_reachable_count + rep.unreachable_count
    assert live == rep.total_features - rep.archived_count


def test_la790_feature_results_carry_archived(tmp_path):
    bp = tmp_path / "build.py"
    bp.write_text("# empty\n")
    a = ReachabilityAnalyzer(str(bp))
    archived_names = [n for n, v in ALL_FEATURES.items() if v.get("archived")]
    assert archived_names, "registry must have archived entries for this test"
    fr = a.analyze_feature(archived_names[0])
    assert fr.archived is True


def test_la790_serialization_honest(tmp_path):
    bp = tmp_path / "build.py"
    bp.write_text("# empty\n")
    a = ReachabilityAnalyzer(str(bp))
    d = a.generate_report().to_dict()
    assert "live_population_note" in d
    assert "archived_count" in d
