"""
security_debt/tracker.py — Security debt item model and tracker (F170)

Purpose:
    Defines the data model for security debt items (DebtSeverity, DebtCategory,
    SecurityDebtItem) and the SecurityDebtTracker that records, queries, and
    aggregates debt items.

Architectural Role:
    Data layer used by SecurityDebtScorer to compute the Security Debt Index.
    Provides query methods for severity, category, and feature-based filtering.

Security Relevance:
    Each debt item represents a known gap between current and required
    protection, making technical debt visible and prioritizable.
"""

from __future__ import annotations

import hashlib
import math
import threading
import time
from dataclasses import dataclass
from enum import Enum
from typing import Any


IMPACT_SCORE_MIN = 0.0
IMPACT_SCORE_MAX = 10.0


def validate_impact_score(value: float) -> float:
    """Validate and normalize a security-debt impact score.

    The documented domain is the finite numeric interval [0.0, 10.0].
    Accepting malformed producer input and clamping it only at scoring
    time hides corruption in stored items and reports, so the invariant is
    enforced at construction and re-checked by consumers.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("impact_score must be a finite number in [0.0, 10.0]")
    impact = float(value)
    if (not math.isfinite(impact)
            or impact < IMPACT_SCORE_MIN
            or impact > IMPACT_SCORE_MAX):
        raise ValueError("impact_score must be a finite number in [0.0, 10.0]")
    return impact


class DebtSeverity(Enum):
    """Severity levels for security debt items."""
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"


class DebtCategory(Enum):
    """Categories of security debt, from missing protection to complexity risk."""
    UNPROTECTED_FUNCTION = "unprotected_function"
    WEAK_PROTECTION = "weak_protection"
    MISSING_COVERAGE = "missing_coverage"
    OUTDATED_MECHANISM = "outdated_mechanism"
    CONFIG_WEAKNESS = "config_weakness"
    KNOWN_VULNERABILITY = "known_vulnerability"
    EXPOSURE_RISK = "exposure_risk"
    COMPLEXITY_RISK = "complexity_risk"


@dataclass
class SecurityDebtItem:
    """A single security debt item with category, severity, and impact scoring.

    Attributes:
        category: Type of debt (unprotected_function, weak_protection, etc.).
        severity: Critical / High / Medium / Low / Info.
        description: Human-readable explanation of the debt.
        location: Filesystem path or logical location.
        feature: Feature name this debt relates to.
        impact_score: Numeric impact estimate (0.0 – 10.0).
        effort_to_fix: Estimated effort string (e.g. "2 days", "unknown").
        timestamp_ns: Monotonic timestamp for ordering.
        item_hash: SHA-256 prefix hash for deduplication.
    """

    category: DebtCategory
    severity: DebtSeverity
    description: str
    location: str
    feature: str
    impact_score: float = 0.0
    effort_to_fix: str = "unknown"
    timestamp_ns: int = 0
    item_hash: str = ""

    def __post_init__(self) -> None:
        self.impact_score = validate_impact_score(self.impact_score)
        if not self.timestamp_ns:
            self.timestamp_ns = time.monotonic_ns()
        if not self.item_hash:
            # LA-864: severity and impact are part of the debt identity.
            # Omitting them made materially different producer records
            # indistinguishable, so deduplication/change tracking could not
            # trust the identifier.
            raw = (
                f"{self.category.value}:{self.severity.value}:{self.description}:"
                f"{self.location}:{self.feature}:{self.impact_score:.12g}"
            )
            self.item_hash = hashlib.sha256(raw.encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category.value,
            "severity": self.severity.value,
            "description": self.description,
            "location": self.location,
            "feature": self.feature,
            "impact_score": self.impact_score,
            "effort_to_fix": self.effort_to_fix,
            "timestamp_ns": self.timestamp_ns,
            "item_hash": self.item_hash,
        }


class SecurityDebtTracker:
    """Thread-safe tracker for security debt items with query and aggregation methods."""

    def __init__(self) -> None:
        # LA-863: the pre-fix claimed thread safety in the class
        # docstring with no locking -- multi-operation snapshots could
        # interleave appends/clears with iterating reporters, producing
        # inconsistent counts and lost or mixed items.  All
        # shared-state accesses now hold the same lock.
        self._lock = threading.Lock()
        self._items: list[SecurityDebtItem] = []
        self.duplicates_suppressed = 0

    def record_item(self, item: SecurityDebtItem) -> SecurityDebtItem:
        """Add a pre-built item, suppressing exact identity duplicates.

        LA-864: hashes existed but were never enforced, so duplicate records
        accumulated and the identifier was decorative.  Recording the same
        identity twice returns the existing item and increments
        ``duplicates_suppressed``; changed severity/impact hashes differently
        and therefore remains visible instead of overwriting identity.
        """
        with self._lock:
            for existing in self._items:
                if existing.item_hash == item.item_hash:
                    self.duplicates_suppressed += 1
                    return existing
            self._items.append(item)
        return item

    def record(
        self,
        category: DebtCategory,
        severity: DebtSeverity,
        description: str,
        location: str,
        feature: str,
        impact_score: float = 0.0,
        effort_to_fix: str = "unknown",
    ) -> SecurityDebtItem:
        """Convenience: create, add, and return a new SecurityDebtItem."""
        item = SecurityDebtItem(
            category=category,
            severity=severity,
            description=description,
            location=location,
            feature=feature,
            impact_score=impact_score,
            effort_to_fix=effort_to_fix,
        )
        return self.record_item(item)

    def get_items(self) -> list[SecurityDebtItem]:
        """Return a copy of all tracked items."""
        with self._lock:
            return list(self._items)

    def get_items_by_severity(self, severity: DebtSeverity) -> list[SecurityDebtItem]:
        """Filter items by severity level."""
        with self._lock:
            return [i for i in self._items if i.severity == severity]

    def get_items_by_category(self, category: DebtCategory) -> list[SecurityDebtItem]:
        """Filter items by debt category."""
        with self._lock:
            return [i for i in self._items if i.category == category]

    def get_items_by_feature(self, feature: str) -> list[SecurityDebtItem]:
        """Filter items related to a specific feature."""
        with self._lock:
            return [i for i in self._items if i.feature == feature]

    def count(self) -> int:
        """Total number of tracked debt items."""
        with self._lock:
            return len(self._items)

    def count_by_severity(self) -> dict[str, int]:
        """Return a dict mapping severity values to item counts."""
        counts: dict[str, int] = {}
        with self._lock:
            snapshot = list(self._items)
        for item in snapshot:
            key = item.severity.value
            counts[key] = counts.get(key, 0) + 1
        return counts

    def count_by_category(self) -> dict[str, int]:
        """Return a dict mapping category values to item counts."""
        counts: dict[str, int] = {}
        with self._lock:
            snapshot = list(self._items)
        for item in snapshot:
            key = item.category.value
            counts[key] = counts.get(key, 0) + 1
        return counts

    def clear(self) -> None:
        """Remove all tracked items."""
        with self._lock:
            self._items.clear()

    def to_dict(self) -> dict[str, Any]:
        """Serialize the full tracker state (counts + items) to a dict.

        The whole serialization is computed from a single lock-held
        snapshot: the pre-repair implementation read ``len(self._items)``
        and iterated ``self._items`` without holding the lock, so a
        concurrent writer could append between the count read, the
        aggregation passes, and the iteration -- the serialization then
        mixed fragments of different states (the LA-863 defect class
        surviving inside to_dict).  The aggregation is inlined here
        rather than delegated to count_by_severity/count_by_category
        because the lock is not reentrant.
        """
        with self._lock:
            snapshot = list(self._items)
            by_severity: dict[str, int] = {}
            by_category: dict[str, int] = {}
            for item in snapshot:
                sev_key = item.severity.value
                by_severity[sev_key] = by_severity.get(sev_key, 0) + 1
                cat_key = item.category.value
                by_category[cat_key] = by_category.get(cat_key, 0) + 1
            return {
                "total_items": len(snapshot),
                "by_severity": by_severity,
                "by_category": by_category,
                "items": [item.to_dict() for item in snapshot],
            }
