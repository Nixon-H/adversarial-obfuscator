"""
lane_status.py

Purpose:
Shared helpers for honest red-team lane availability reporting.

Architectural Role:
Single canonical shape for the "this measurement lane could not run"
record returned by every attack runner. Centralised so all five
runners emit identically-shaped evidence and no runner ever invents
its own encoding of "not measured".

Execution Context:
Imported by the redteam attack runners and unified_attack.

Dependencies:
- Standard library only.

Security Relevance:
Measurement infrastructure must never fabricate results. A lane whose
tool is missing (angr/ghidra/binaryninja not installed, no LLM
credentials, no network) has produced NO measurement — the honest
record is ``lane: unavailable`` with a machine-readable ``reason``.
This is not artifact insecurity and must not fail the build; it is
also not a measured-zero and must never enter the security score as
evidence. The artifact's own security controls stay fail-closed —
this module governs measurement reporting only.

Maintenance Notes:
- Unavailable records deliberately carry NO measurement keys
  (no success_rate, no confidence_level, no intent_recovered):
  nothing downstream may mistake them for measured values. Consumers
  key off ``status == "completed"`` for evidence, so unavailable
  lanes are excluded automatically.
- ``reason`` taxonomy:
    tool-missing        — the analysis tool/credentials are not installed
                          or configured in this environment
    network-unreachable — credentials exist but every provider call failed
    target-missing      — the lane has no artifact to analyse
"""

REASON_TOOL_MISSING = "tool-missing"
REASON_NETWORK_UNREACHABLE = "network-unreachable"
REASON_TARGET_MISSING = "target-missing"


def unavailable_result(attack, reason, detail, analysis_time_ms=0.0):
    """
    Build the canonical honest-unavailability record for a red-team lane.

    Inputs:
    - attack (str): lane name ("angr", "ghidra", "binaryninja", "llm", "symbolic")
    - reason (str): one of the REASON_* constants
    - detail (str): human-readable specifics (what exactly is missing)
    - analysis_time_ms (float): time spent determining unavailability

    Outputs:
    - dict with lane/status/reason/detail and NO measurement keys.
    """
    return {
        "attack": attack,
        "status": "unavailable",
        "lane": "unavailable",
        "reason": reason,
        "detail": detail,
        "error": None,
        "analysis_time_ms": analysis_time_ms,
    }


def is_unavailable(result):
    """True when a lane result is an unavailability record (not a measurement)."""
    return isinstance(result, dict) and result.get("lane") == "unavailable"
