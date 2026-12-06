"""LA-517/518/519/520 regression pins: honest exposure measurement."""
import sys
import time

sys.path.insert(0, ".")
from scripts.exposure.tracker import ExposureTracker
from scripts.exposure.metric import PlaintextExposureMetric
from scripts.exposure.simulator import ExposureSimulator


def test_la519_nested_windows_union_not_double_counted():
    t = ExposureTracker()
    t.record_appearance("c", "f", b"d1")
    time.sleep(0.004)
    t.record_appearance("c", "f", b"d2")  # nested
    time.sleep(0.004)
    t.record_disappearance("c", "f", b"e1")
    time.sleep(0.004)
    t.record_disappearance("c", "f", b"e2")
    d = t.get_exposure_duration("c", "f")
    # union is one window ~12ms, NOT the double-counted ~24ms
    assert d / 1e9 < 0.02, "nested windows must measure the union"
    assert d / 1e9 > 0.008


def test_la519_overlapping_parallel_capped():
    t = ExposureTracker()
    t.record_appearance("a", "f", b"x")
    t.record_appearance("b", "g", b"y")
    time.sleep(0.008)
    t.record_disappearance("a", "f", b"z")
    t.record_disappearance("b", "g", b"w")
    score = PlaintextExposureMetric(t).compute_exposure_score()
    assert score <= 100.0, "merged exposure can never exceed the window"


def test_la518_duration_weighting():
    long_t = ExposureTracker()
    long_t.record_appearance("c", "f", b"x")
    time.sleep(0.015)
    long_t.record_disappearance("c", "f", b"y")
    brief_t = ExposureTracker()
    brief_t.record_appearance("c", "f", b"x")
    brief_t.record_disappearance("c", "f", b"y")
    time.sleep(0.015)
    brief_t.record_decryption("c", "f")
    sc_long = PlaintextExposureMetric(long_t).compute_component_scores().get("c", 0)
    sc_brief = PlaintextExposureMetric(brief_t).compute_component_scores().get("c", 0)
    assert sc_long > sc_brief, "long exposure must score worse than brief"


def test_la520_bare_worse_than_fhe():
    class FakeFunc:
        def __init__(self, n):
            self.name = n

    class FakeIR:
        functions = [FakeFunc("main"), FakeFunc("worker")]

    _, score_bare = ExposureSimulator().simulate_plaintext_flow(FakeIR(), {})
    _, score_fhe = ExposureSimulator().simulate_plaintext_flow(FakeIR(), {"fhe_vm": True})
    assert score_bare > score_fhe, "unprotected must score worse than FHE-protected"
    assert score_bare > 50


def test_la520_virtual_clock_not_wall_time():
    class FakeFunc:
        def __init__(self, n):
            self.name = n

    class FakeIR:
        functions = [FakeFunc("main")]

    events, _ = ExposureSimulator().simulate_plaintext_flow(FakeIR(), {"microjit": True})
    if len(events) >= 2:
        span = events[-1].timestamp_ns - events[0].timestamp_ns
        assert span >= 10_000, "modeled windows must have realistic durations, not wall-clock nanoseconds"
