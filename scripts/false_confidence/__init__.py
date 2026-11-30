"""
false_confidence — False Confidence Detector (F173)

Purpose:
    Scans Python source code for patterns that create "false confidence":
    hardcoded True returns, empty verifiers, placeholder assertions, mocked
    security features, and other code that appears to verify but does nothing.

Architectural Role:
    Anti-pattern detection layer. Complements the Claim Auditor by focusing
    on code-level issues rather than documentation-level overclaiming.

Security Relevance:
    False confidence in verification code is dangerous: it creates an illusion
    of safety while providing zero actual protection. Detection enables
    remediation before release.
"""

from .detector import FalseConfidenceDetector, DetectionResult, ConfidencePattern, KNOWN_PATTERNS, scan_for_false_confidence
from .scan import scan_source, scan_tests, scan_benchmarks, scan_all, deduplicate_patterns, format_report, generate_report

__all__ = [
    "FalseConfidenceDetector",
    "DetectionResult",
    "ConfidencePattern",
    "KNOWN_PATTERNS",
    "scan_for_false_confidence",
    "generate_report",
    "scan_source",
    "scan_tests",
    "scan_benchmarks",
    "scan_all",
    "deduplicate_patterns",
    "format_report",
]
