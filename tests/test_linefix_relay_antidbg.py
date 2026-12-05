"""LA-117 regression pins: relay anti-debug detections must enforce,
not terminate at warn-level telemetry."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_run_checks_returns_triggered_set():
    src = open(os.path.join(REPO, "relay", "src", "antidbg.rs")).read()
    assert "pub fn run_checks() -> Vec<&'static str>" in src
    assert "triggered.push" in src


def test_main_enforces_on_detection():
    src = open(os.path.join(REPO, "relay", "src", "main.rs")).read()
    idx = src.index("orbital_relay::antidbg::run_checks()")
    block = src[idx:idx + 700]
    code = re.sub(r"//[^\n]*", "", block)
    assert "process::exit" in code, \
        "a detection without enforcement is the original defect"
    assert "triggered" in code
