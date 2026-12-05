"""LA-515: exposure instrumentors recorded synthetic build-time transitions.

Instrumentors emitted appearance/encryption/disappearance back-to-back
when an object was instrumented, with constant fabricated data hashes,
masquerading as measured plaintext lifetimes.  The stage fabricated
function names, instrumented the same first function for every name,
passed None fragments, computed execution time as event-count * 1000ns,
and mixed simulator output into the measurement tracker.  Now: events
carry provenance, only runtime-measured events feed lifetime arithmetic,
structural facts are honestly tagged.
"""
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_structural_events_zero_lifetime():
    from scripts.exposure.tracker import ExposureTracker
    from scripts.exposure.instrumentors import MicroJITExposureInstrumentor
    tracker = ExposureTracker()
    inst = MicroJITExposureInstrumentor(tracker)

    class FakeFn:
        name = "fn"
        instructions = ["x"]

    inst.instrument_microjit(FakeFn())
    assert tracker.get_exposure_duration("microjit", "fn") == 0, \
        "build-time structural events must not fabricate exposure lifetime"
    assert tracker.get_total_exposure_time() == 0


def test_no_fabricated_constant_data():
    src = open(os.path.join(ROOT, "scripts", "exposure",
                            "instrumentors.py"), encoding="utf-8").read()
    for const in ('b"microjit_plaintext"', 'b"fragment_plaintext"',
                  'b"fragment_encrypted"', 'b"microjit_encrypted"',
                  'b"history_decrypted_data"', 'b"fhe_plaintext_input"'):
        assert const not in src, "fabricated constant data %s is back" % const


def test_runtime_measurement_positive_control():
    """No feature removal: real runtime events still measure lifetime."""
    from scripts.exposure.tracker import ExposureTracker
    tracker = ExposureTracker()
    tracker.record_appearance("c", "f", b"real")
    time.sleep(0.005)
    tracker.record_disappearance("c", "f", b"real")
    assert tracker.get_exposure_duration("c", "f") > 0


def test_no_fabricated_function_names():
    for path in (os.path.join(ROOT, "scripts", "stages", "stage_exposure.py"),
                 os.path.join(ROOT, "scripts", "exposure", "simulator.py")):
        src = open(path, encoding="utf-8").read()
        assert 'function_names = ["main", "transform", "decrypt"]' not in src, \
            "%s: fabricated function-name fallback is back" % path


def test_no_synthetic_execution_time():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_exposure.py"), encoding="utf-8").read()
    assert "len(tracker.get_events()) * 1000" not in src, \
        "event-count-derived execution time must never come back"


def test_simulated_events_tagged():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage_exposure.py"), encoding="utf-8").read()
    assert '"simulated"' in src, "simulator events must carry provenance"
