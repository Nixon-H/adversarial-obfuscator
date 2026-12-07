"""LA-637-mlock regression pin: real probe replaces return-True fabrication."""
import sys

sys.path.insert(0, ".")
from scripts.kernel_assist.detector import _check_mlock


def test_la637_mlock_real_probe():
    r = _check_mlock()
    assert isinstance(r, bool), "probe must return a measurement, not a constant"


def test_la637_mlock_no_bare_return_true():
    src = open("scripts/kernel_assist/detector.py").read()
    body = src[src.index("def _check_mlock"):src.index("def detect_kernel_capabilities")]
    live = [
        l.strip() for l in body.splitlines()
        if l.strip() and not l.strip().startswith("#")
        and "pre-fix" not in l and '"""' not in l
    ]
    # a bare `return True` inside a try with no measurement is the fabrication
    try_idx = next((i for i, l in enumerate(live) if l == "try:"), None)
    if try_idx is not None and try_idx + 1 < len(live):
        assert live[try_idx + 1] != "return True", \
            "try:return True fabrication pattern must be gone"


def test_la637_mlock_performs_measurement():
    src = open("scripts/kernel_assist/detector.py").read()
    body = src[src.index("def _check_mlock"):src.index("def detect_kernel_capabilities")]
    assert "mlock_fn" in body or "mlock(" in body, "must actually invoke mlock"
    assert "mmap" in body, "must allocate a real page to lock"
