"""LA-324 regression pin: rendered benchmark reports must never present
static-fallback estimates or malformed-response placeholders in the same
format as real model verdicts — provenance or nothing, in BOTH the HTML
and the text rendering paths."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.benchmark.report import BenchmarkReport  # noqa: E402


def _results(llm):
    return {
        "overall": 0.5,
        "_llm_results": llm,
    }


def test_text_inconclusive_static_estimate_shows_provenance():
    rep = BenchmarkReport()
    llm = {"gpt-test": {"_source": "static_estimate", "inconclusive": True,
                        "static_estimates": {"decompilation_success": 0.4}}}
    text = rep.generate_text_summary(_results(llm))
    assert "inconclusive (static_estimate)" in text
    assert "no measurement" in text
    # the fabricated zero-average shape must be gone
    assert "avg=0.0000" not in text
    assert "avg=" not in text


def test_text_inconclusive_malformed_response_shows_provenance():
    rep = BenchmarkReport()
    llm = {"gpt-test": {"_source": "malformed_response", "inconclusive": True}}
    text = rep.generate_text_summary(_results(llm))
    assert "inconclusive (malformed_response)" in text


def test_text_real_verdict_renders_resistance_not_raw_ease():
    rep = BenchmarkReport()
    llm = {"gpt-test": {"_source": "llm_verdict", "decompilation_success": 0.8}}
    text = rep.generate_text_summary(_results(llm))
    assert "resistance=" in text
    assert "ease" in text
    # 0.8 ease -> 0.2 resistance; the raw ease must not pose as protection
    assert "resistance=0.2000" in text


def test_html_inconclusive_shows_provenance():
    """The HTML path already handles this (LA-1502); pin parity."""
    rep = BenchmarkReport()
    llm = {"gpt-test": {"_source": "static_estimate", "inconclusive": True,
                        "static_estimates": {"decompilation_success": 0.4}}}
    html = rep.generate_html(_results(llm))
    assert "inconclusive" in html
    assert "static_estimate" in html


def test_evaluator_fallback_marks_provenance():
    """Witness the producer side: the static fallback is marked and its
    numerics live outside the measurement fields."""
    src = open(os.path.join(os.path.dirname(__file__), "..", "scripts",
                            "benchmark", "llm_api.py")).read()
    assert '"_source": "static_estimate"' in src or \
        "'_source': 'static_estimate'" in src or \
        '"_source": "static_estimate", "inconclusive": True' in src
    assert '"static_estimates"' in src
