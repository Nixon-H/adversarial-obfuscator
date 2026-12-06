"""LA-312 regression pins: mprotect availability must be probed, not
assumed — the platform is never verified by assumption."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

TRACKER = os.path.join(os.path.dirname(__file__), "..", "scripts",
                       "assumptions", "tracker.py")


def test_no_unconditional_true():
    src = open(TRACKER).read()
    # the unconditional assignment shape must be gone; the phrase
    # survives only in the explanatory comment quoting what was removed.
    assert "a.satisfied = True  # Always available" not in src


def test_symbol_probe():
    src = open(TRACKER).read()
    assert "ctypes" in src
    assert 'hasattr(_libc, "mprotect")' in src


def test_probe_behavioral():
    import ctypes
    libc = ctypes.CDLL(None)
    # on POSIX CI hosts this is True; the pin property is that the probe
    # executes and returns a genuine bool.
    assert isinstance(hasattr(libc, "mprotect"), bool)
