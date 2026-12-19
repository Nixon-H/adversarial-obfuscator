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


class _OwnedLock:
    """Drop-in lock replacement recording the owning thread.

    threading.Lock cannot report ownership; the fault injection below
    must discriminate iteration performed inside the tracker lock (the
    repaired implementation's snapshot copy and the internally locked
    aggregation passes) from iteration performed outside it (the
    pre-repair to_dict items pass under test).
    """

    def __init__(self):
        self._lock = threading.Lock()
        self.owner = None

    def acquire(self, *args):
        r = self._lock.acquire(*args)
        if r:
            self.owner = threading.get_ident()
        return r

    def release(self):
        self.owner = None
        self._lock.release()

    def locked(self):
        return self._lock.locked()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()
        return False


class _IterTrapList(list):
    """List whose iteration blocks when performed WITHOUT the lock held.

    Iteration inside the lock proceeds immediately.  Iteration outside
    the lock -- the pre-repair to_dict items pass -- opens a deterministic
    window: it signals the writer and waits for the write to complete
    before producing the iterator, so the mutation lands inside the
    serialization with certainty instead of probability.
    """

    def __init__(self, lockwrap, entered, proceed):
        super().__init__()
        self._lw = lockwrap
        self._entered = entered
        self._proceed = proceed

    def __iter__(self):
        if self._lw.owner != threading.get_ident():
            self._entered.set()
            # Bounded so a correct implementation can never deadlock even
            # though the writer is blocked behind the lock.
            self._proceed.wait(timeout=2.0)
        return super().__iter__()


def test_la863_to_dict_fault_injection():
    """Deterministic non-vacuity pin for the to_dict coherence contract.

    The stress pin above exercises the invariant probabilistically; this
    test forces the exact pre-repair interleaving: a writer that MUST
    land mid-serialization whenever the items pass iterates unlocked,
    and CANNOT land when the whole serialization holds the lock.
    Verified against both implementations: the pre-repair tracker fails
    every time (torn serialization detected in 0.1s), the repaired one
    passes (writer correctly excluded).
    """
    t = SecurityDebtTracker()
    for i in range(20):
        t.record(DebtCategory.WEAK_PROTECTION, DebtSeverity.HIGH,
                 f"base-{i}", "x.py:1", "feat")

    entered = threading.Event()
    proceed = threading.Event()
    lockwrap = _OwnedLock()
    trap = _IterTrapList(lockwrap, entered, proceed)
    trap.extend(t.get_items())
    t._lock = lockwrap
    t._items = trap

    def writer():
        # If the serialization holds the lock across iteration this write
        # cannot land inside it; if it does not, the write lands in the
        # window the trap opens -- deterministically.
        if entered.wait(timeout=1.0):
            t.record(DebtCategory.KNOWN_VULNERABILITY, DebtSeverity.CRITICAL,
                     "injected", "y.py:2", "feat")
            proceed.set()

    w = threading.Thread(target=writer)
    w.start()
    d = t.to_dict()
    w.join(timeout=10.0)
    proceed.set()  # release in case the writer never fired
    w.join(timeout=5.0)

    # The serialization contract: ONE coherent state.  total_items, the
    # item list, and both aggregations must describe the same snapshot.
    assert d["total_items"] == len(d["items"]), (
        f"torn serialization: total_items={d['total_items']} "
        f"items={len(d['items'])}")
    assert sum(d["by_severity"].values()) == d["total_items"]
    assert sum(d["by_category"].values()) == d["total_items"]
    # Non-vacuity of the exercise itself: the writer thread must not be
    # stuck behind a never-released lock.
    assert not w.is_alive(), "writer thread stuck -- lock never released"
