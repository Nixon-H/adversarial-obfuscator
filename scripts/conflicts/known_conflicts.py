"""
known_conflicts.py

Purpose:
Database of known protection conflicts in the Nixon Shadow Compiler.
Each entry defines two conflicting flags, the conflict type, severity,
description, and resolution advice.

Architectural Role:
Authoritative conflict rules consumed by ConflictDetector. This file
is the single source of truth for what protection combinations are
incompatible.

Execution Context:
Imported at module load time by __init__.py. The KNOWN_CONFLICTS list
is passed to ConflictDetector.check_flags() during CLI validation.

Dependencies:
- detector (Conflict, ConflictType, Severity)

Security Relevance:
Missing conflict rules can lead to silently broken builds (e.g.,
--skip-irgen with --fhe-vm). The conflict rules encode domain
knowledge about which features cannot coexist and why.

Maintenance Notes:
- Add new conflicts in the appropriate section group (by feature area).
- Each conflict MUST have all fields: flag_a, flag_b, conflict_type,
  severity, description, resolution.
- The flag names must match the CLI argument dest names exactly
  (after -- is converted to _).
- The INCOMPATIBLE type is symmetric; REQUIRES is directional
  (flag_a requires flag_b).
"""

from scripts.conflicts.detector import Conflict, ConflictType, Severity


KNOWN_CONFLICTS = [
    # NOTE (2026-12 excision): every rule pair that referenced a skip_*
    # endpoint was pruned.  The skip spellings are gone, so those rules
    # were dead code -- they could never fire, and tests pin that every
    # remaining endpoint is obtainable through a live key.
    Conflict(
        flag_a="tee",
        flag_b="sgx",
        conflict_type=ConflictType.SUBSUMES,
        severity=Severity.WARNING,
        description="SGX is a specific TEE implementation; --sgx is redundant when --tee is active",
        resolution="Use --tee alone, or remove --tee and use --sgx with --tee-type sgx",
    ),
    Conflict(
        flag_a="gpu_execution",
        flag_b="gpu_hybrid",
        conflict_type=ConflictType.SUBSUMES,
        severity=Severity.WARNING,
        description="--gpu-execution is a subset of --gpu-hybrid protection",
        resolution="Use --gpu-hybrid for combined CPU/GPU paths, or --gpu-execution for GPU only",
    ),
]
