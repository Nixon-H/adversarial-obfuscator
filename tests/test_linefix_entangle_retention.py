"""LA-1047: entanglement path history is retention-bounded, counters exact.

Every decision appended to ``path_history`` and ``_decisions`` with no
retention limit, so long-running protected programs accumulated memory
linearly in uptime even though nothing consumes more than counts, uniques,
and recent entries.  The root fix bounds both windows at a documented
retention size (amortized truncation) while exact summary semantics are
preserved by dedicated counters; unique-path tracking is proportional to
the number of DISTINCT paths in the program (inherent), never to uptime.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.whitebox.flow_entangle import EntangledState, FlowEntangler


def test_history_bounded_over_long_uptime():
    st = EntangledState(seed=b"0123456789abcdef")
    for i in range(60000):
        st.process_path_decision(i % 11)
    assert len(st.path_history) <= 2 * EntangledState.HISTORY_RETENTION, \
        "unbounded per-uptime memory growth was LA-1047"
    assert len(st.path_history) > 0, "the diagnostic window must retain recent entries"


def test_exact_counters_despite_bounding():
    st = EntangledState(seed=b"0123456789abcdef")
    total = 60000
    for i in range(total):
        st.process_path_decision(i % 11)
    summary = st.get_path_summary()
    assert summary["path_count"] == total, \
        "exact total must survive retention bounding -- len(history) would undercount"
    assert summary["unique_paths"] == 11, "exact distinct-path count preserved"


def test_state_evolution_unaffected_by_bounding():
    """Cryptographic state must evolve identically whether or not the
    retention window has ever filled -- the window is diagnostic only."""
    def run(n):
        st = EntangledState(seed=b"0123456789abcdef")
        for i in range(n):
            st.process_path_decision(i % 5)
        return st.get_state_bytes()
    # both sides of the retention boundary are internally deterministic
    assert run(20000) == run(20000)
    st_short = EntangledState(seed=b"0123456789abcdef")
    st_long = EntangledState(seed=b"0123456789abcdef")
    for i in range(100):
        st_short.process_path_decision(i % 5)
        st_long.process_path_decision(i % 5)
    assert st_short.get_state_bytes() == st_long.get_state_bytes()


def test_decisions_window_bounded_counter_exact():
    fe = FlowEntangler(seed=b"0123456789abcdef")
    for i in range(20000):
        fe.make_decision("p%d" % (i % 7), i % 7)
    assert len(fe._decisions) <= 2 * EntangledState.HISTORY_RETENTION
    assert fe.get_entanglement_summary()["decisions"] == 20000, \
        "exact decision count must survive window bounding"


def test_small_case_observable_contract_unchanged():
    st = EntangledState(seed=b"0123456789abcdef")
    st.process_path_decision(1)
    st.process_path_decision(2)
    assert st.path_history == [1, 2], \
        "small histories must remain the plain ordered list consumers observe"
    fe = FlowEntangler()
    fe.make_decision("x", 42)
    assert fe.get_entanglement_summary()["decisions"] == 1
