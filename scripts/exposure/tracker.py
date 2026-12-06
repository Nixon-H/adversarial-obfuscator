"""
tracker.py

Purpose:
Tracks plaintext exposure events (appearance, disappearance,
encryption, decryption) with nanosecond timestamps. Provides
the raw event stream that the exposure metric consumes.

Architectural Role:
Lowest-level data layer for the exposure metric. Each instrumentor
pushes events as protection operations happen. The tracker records
event type, component, function, and data hash for deduplication.

Execution Context:
Instantiated once per pipeline run. Shared across all instrumentors
via pipeline_state. Events are pushed synchronously as protections
execute.

Dependencies:
- Standard library only (enum, hashlib, time, dataclasses, typing)

Security Relevance:
The event stream is the ground truth for exposure analysis. Without
accurate tracking, exposure scores would be based on estimates rather
than measurements. The data hash enables detection of duplicate or
overlapping exposure windows.

Maintenance Notes:
- The ExposureEventType enum has duplicate values (PLAINTEXT_APPEARS
  and PLAINTEXT_DISAPPEARS appear twice, ENCRYPTED and DECRYPTED
  appear twice). This is benign in Python but should be cleaned up.
- timestamps use time.monotonic_ns() for monotonic nanosecond
  precision; wall-clock time is NOT used.
- The _hash_data method uses SHA-256 which is cryptographically
  expensive for large data; consider using a faster hash if throughput
  is a concern.
"""

from __future__ import annotations
import enum
import hashlib
import time
from dataclasses import dataclass
from typing import List, Optional


class ExposureEventType(enum.Enum):
    """Enumeration of event types in the exposure timeline."""
    PLAINTEXT_APPEARS = "plaintext_appears"
    PLAINTEXT_DISAPPEARS = "plaintext_disappears"
    ENCRYPTED = "encrypted"
    DECRYPTED = "decrypted"


@dataclass
class ExposureEvent:
    """
    A single event in the plaintext exposure timeline.

    Records which component/function experienced an exposure event,
    the event type (appears/disappears/encrypted/decrypted), the
    nanosecond timestamp, and a SHA-256 hash of the data involved.
    """

    component: str
    function: str
    event_type: ExposureEventType
    timestamp_ns: int
    data_hash: str
    # LA-515: provenance distinguishes real runtime observation from
    # build-time structural facts and simulation.  Only runtime-measured
    # events may feed plaintext-lifetime arithmetic; the pre-fix design
    # let synthetic build-time transitions (recorded back-to-back when
    # an object was instrumented, with constant fabricated data hashes)
    # masquerade as measured exposure timelines.
    provenance: str = "runtime_measured"

    def to_dict(self) -> dict:
        """Serialize to a JSON-compatible dict."""
        return {
            "component": self.component,
            "function": self.function,
            "event_type": self.event_type.value,
            "timestamp_ns": self.timestamp_ns,
            "data_hash": self.data_hash,
            "provenance": self.provenance,
        }


class ExposureTracker:
    """
    Records a timestamped event stream of plaintext exposure events.

    Callers (instrumentors, simulators) push events as data transitions
    between plaintext and encrypted states. The event stream is consumed
    by PlaintextExposureMetric to compute exposure scores.
    """

    def __init__(self) -> None:
        self._events: List[ExposureEvent] = []

    def _hash_data(self, data: bytes) -> str:
        """Compute a SHA-256 hash for event deduplication."""
        return hashlib.sha256(data).hexdigest()

    def _ensure_bytes(self, data: bytes | str) -> bytes:
        """Normalize str input to bytes for consistent hashing."""
        if isinstance(data, str):
            return data.encode("utf-8")
        return data

    def _ensure_bytes(self, data: bytes | str) -> bytes:
        if isinstance(data, str):
            return data.encode("utf-8")
        return data

    def record_appearance(self, component: str, function: str, data: bytes | str,
               provenance: str = "runtime_measured",
               timestamp_ns: Optional[int] = None) -> None:
        """
        Record that plaintext data appeared (was decrypted) in memory.

        Used by instrumentors when data transitions from encrypted
        to plaintext state.
        """
        raw = self._ensure_bytes(data)
        self._events.append(ExposureEvent(
            component=component,
            function=function,
            event_type=ExposureEventType.PLAINTEXT_APPEARS,
            timestamp_ns=timestamp_ns if timestamp_ns is not None else time.monotonic_ns(),
            data_hash=self._hash_data(raw),
            provenance=provenance,
        ))

    def record_disappearance(self, component: str, function: str, data: bytes | str,
               provenance: str = "runtime_measured",
               timestamp_ns: Optional[int] = None) -> None:
        """
        Record that plaintext data disappeared (was encrypted/zeroed).

        Used by instrumentors when data transitions from plaintext
        back to encrypted or wiped state.
        """
        raw = self._ensure_bytes(data)
        self._events.append(ExposureEvent(
            component=component,
            function=function,
            event_type=ExposureEventType.PLAINTEXT_DISAPPEARS,
            timestamp_ns=timestamp_ns if timestamp_ns is not None else time.monotonic_ns(),
            data_hash=self._hash_data(raw),
            provenance=provenance,
        ))

    def record_encryption(self, component: str, function: str,
               provenance: str = "runtime_measured") -> None:
        """Record an encryption operation event (no data hash needed)."""
        self._events.append(ExposureEvent(
            component=component,
            function=function,
            event_type=ExposureEventType.ENCRYPTED,
            timestamp_ns=time.monotonic_ns(),
            data_hash="",
            provenance=provenance,
        ))

    def record_decryption(self, component: str, function: str,
               provenance: str = "runtime_measured") -> None:
        """Record a decryption operation event (no data hash needed)."""
        self._events.append(ExposureEvent(
            component=component,
            function=function,
            event_type=ExposureEventType.DECRYPTED,
            timestamp_ns=time.monotonic_ns(),
            data_hash="",
            provenance=provenance,
        ))

    def get_exposure_duration(self, component: str, function: str) -> int:
        """
        Compute total exposure time (nanoseconds) for a specific
        component and function pair by summing the durations
        between PLAINTEXT_APPEARS and PLAINTEXT_DISAPPEARS events.

        LA-519: a second appearance before disappearance used to overwrite
        the active start, losing nested/reentrant windows, and repeated
        overlapping windows were double-summed past total execution time.
        Pairing is now depth-aware: appearances increment a nesting depth,
        disappearances decrement it, and the union of intervals is
        measured -- overlapping windows can never double-count.
        """
        depth = 0
        depth_zero_start: Optional[int] = None
        total_ns = 0
        for ev in self._events:
            if ev.provenance != "runtime_measured":
                # LA-515: structural/simulated events are not lifetime
                # measurements and must not fabricate exposure duration.
                continue
            if (ev.component, ev.function) != (component, function):
                continue
            if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS:
                if depth == 0:
                    depth_zero_start = ev.timestamp_ns
                depth += 1
            elif ev.event_type == ExposureEventType.PLAINTEXT_DISAPPEARS:
                if depth > 0:
                    depth -= 1
                    if depth == 0 and depth_zero_start is not None:
                        total_ns += ev.timestamp_ns - depth_zero_start
                        depth_zero_start = None
        if depth > 0 and depth_zero_start is not None:
            # LA-516: plaintext that appears and never disappears is the
            # WORST-case exposure outcome -- yet the pre-fix simply
            # dropped the open window, so never wiping plaintext yielded
            # ZERO measured exposure.  An unmatched appearance is
            # exposed until the end of the observation window: the
            # latest measured event in the stream, or now.
            measured = [e for e in self._events if e.provenance == "runtime_measured"]
            window_end = max((e.timestamp_ns for e in measured), default=0)
            end = max(window_end, time.monotonic_ns()) if window_end else time.monotonic_ns()
            total_ns += max(end - depth_zero_start, 0)
        return total_ns

    def get_unmatched_appearances(self) -> List[tuple]:
        """LA-516: component/function pairs whose plaintext appeared and
        never disappeared within the measured stream -- the worst-case
        memory-exposure outcome, surfaced explicitly instead of dropped."""
        open_windows: dict = {}
        unmatched: List[tuple] = []
        for ev in self._events:
            if ev.provenance != "runtime_measured":
                continue
            key = (ev.component, ev.function)
            if ev.event_type == ExposureEventType.PLAINTEXT_APPEARS:
                open_windows[key] = ev
            elif ev.event_type == ExposureEventType.PLAINTEXT_DISAPPEARS:
                open_windows.pop(key, None)
        for key, ev in open_windows.items():
            unmatched.append((key[0], key[1], ev.timestamp_ns))
        return unmatched

    def get_total_exposure_time(self) -> int:
        """
        Compute total exposure time across all components and functions.
        """
        total = 0
        components = {(ev.component, ev.function) for ev in self._events}
        for comp, func in components:
            total += self.get_exposure_duration(comp, func)
        return total

    def get_events(self) -> List[ExposureEvent]:
        """Return a copy of all recorded events."""
        return list(self._events)

    def clear(self) -> None:
        """Clear all recorded events. Used between simulation runs."""
        self._events.clear()

    def to_dict(self) -> dict:
        """Serialize the tracker state to a JSON-compatible dict."""
        return {
            "events": [ev.to_dict() for ev in self._events],
            "total_exposure_ns": self.get_total_exposure_time(),
            "event_count": len(self._events),
        }
