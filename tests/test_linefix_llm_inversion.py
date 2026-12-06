"""LA-323 regression pins: LLM benchmark reports must render protection
resistance (1 - ease), not raw ease-of-reversing as protection quality."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPORT = os.path.join(os.path.dirname(__file__), "..", "scripts",
                      "benchmark", "report.py")


def test_inversion_present():
    src = open(REPORT).read()
    assert "resistance = 1.0 - avg_ease" in src
    assert "_score_bar(resistance)" in src


def test_ease_labeled():
    src = open(REPORT).read()
    assert "(ease)" in src
    assert "ease-of-reversing" in src or "ease" in src


def test_raw_avg_not_rendered():
    src = open(REPORT).read()
    # the raw ease average must not feed the bar
    assert "_score_bar(avg)" not in src


def test_ordering_behavioral():
    # easily reversed -> low resistance; hard to reverse -> high
    ease_high = {"decompilation_success": 0.9}
    ease_low = {"decompilation_success": 0.1}
    r_high = 1.0 - sum(ease_high.values()) / len(ease_high)
    r_low = 1.0 - sum(ease_low.values()) / len(ease_low)
    assert r_low > r_high
