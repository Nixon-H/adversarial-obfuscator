"""LA-863 regression pins: thread-safe debt tracker."""
import sys
import threading

sys.path.insert(0, ".")
from scripts.security_debt.tracker import DebtCategory, DebtSeverity, SecurityDebtTracker


def _stress():
    t = SecurityDebtTracker()
    errors = []

    def writer():
        ident = threading.current_thread().name
        for i in range(200):
            t.record(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH, f"item-{ident}-{i}", "x.py:1", "feat")

    def reader():
        for _ in range(200):
            n = t.count()
            items = t.get_items()
            if len(items) != n:
                errors.append((n, len(items)))
            t.count_by_severity()
            t.count_by_category()
            t.to_dict()

    threads = [threading.Thread(target=writer) for _ in range(3)] +         [threading.Thread(target=reader) for _ in range(3)]
    for th in threads:
        th.start()
    for th in threads:
        th.join()
    return t, errors


def test_la863_consistent_snapshots():
    _, errors = _stress()
    assert errors == []


def test_la863_final_count_exact():
    t, _ = _stress()
    assert t.count() == 600


def test_la863_lock_present():
    t = SecurityDebtTracker()
    assert hasattr(t, "_lock")
