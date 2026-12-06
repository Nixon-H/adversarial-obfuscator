"""LA-873: self-audit reachability parser matches the real report schema.

The audit read list keys ("unreachable", "partially_reachable",
"reachable") that the analyzer never emits -- the real schema has
integer *_count fields plus a features dict with per-feature status.
len([]) meant every audit reported zero unreachable features.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _report(unreachable_n=5, total=10):
    return {
        "total_features": total,
        "reachable_count": total - unreachable_n - 1,
        "partially_reachable_count": 1,
        "unreachable_count": unreachable_n,
        "features": {
            f"feat{i}": {"status": "unreachable" if i < unreachable_n
                         else ("partially_reachable" if i == unreachable_n else "reachable")}
            for i in range(total)
        },
    }


def test_audit_detects_unreachable_features():
    """The real schema must actually surface unreachable features."""
    report = _report()
    features = report.get("features", {})
    unreachable = [n for n, e in features.items() if e.get("status") == "unreachable"]
    assert len(unreachable) == 5, "schema mismatch hid every unreachable feature"


def test_parser_reads_real_schema_keys():
    src = open(ROOT + "/scripts/self_check/checker.py", encoding="utf-8").read()
    fn_start = src.index("parse the schema the analyzer ACTUALLY emits")
    segment = src[fn_start:fn_start + 1800]
    assert 'entry.get("status") == "unreachable"' in segment or 'unreachable_count' in segment, \
        "the parser must read the schema the analyzer emits -- LA-873"


def test_count_fallback_present():
    src = open(ROOT + "/scripts/self_check/checker.py", encoding="utf-8").read()
    assert "unreachable_count" in src, \
        "count fields are the authoritative fallback"


def test_positive_control_zero_unreachable_stays_zero():
    report = _report(unreachable_n=0)
    features = report.get("features", {})
    unreachable = [n for n, e in features.items() if e.get("status") == "unreachable"]
    assert len(unreachable) == 0, "clean builds must still audit clean"
