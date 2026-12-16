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
            items = t.get_items()
            n = t.count()
            # Sound ordering only: items accrete monotonically in this
            # stress, so a count read AFTER the snapshot must cover it.
            # The pre-repair pin read count() FIRST and demanded exact
            # equality -- an invariant no correct implementation can
            # guarantee, since a writer can always land between the two
            # independent locked operations (the round-12 py3.10 x86-lane
            # failure measured exactly that interleaving: count 596,
            # snapshot 600).
            if n < len(items):
                errors.append((n, len(items)))
            # The atomicity property LA-863 actually contracts: ONE
            # operation's serialization must be internally consistent --
            # total_items covers the item list, and both aggregations sum
            # to it.  On the pre-repair to_dict (unlocked count read and
            # unlocked live-list iteration) concurrent appends tear the
            # serialization and this check fails; on the repaired
            # single-snapshot implementation it cannot.
            d = t.to_dict()
            if d["total_items"] != len(d["items"]):
                errors.append(("torn-items", d["total_items"], len(d["items"])))
            if sum(d["by_severity"].values()) != d["total_items"]:
                errors.append(("torn-severity", sum(d["by_severity"].values()), d["total_items"]))
            if sum(d["by_category"].values()) != d["total_items"]:
                errors.append(("torn-category", sum(d["by_category"].values()), d["total_items"]))
            t.count_by_severity()
            t.count_by_category()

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
