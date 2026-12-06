"""
simulator.py

Purpose:
Simulates plaintext exposure flows for different protection
configurations without running the full protection pipeline.
Enables rapid what-if analysis of exposure outcomes.

Architectural Role:
Testing and analysis tool for the exposure module. Generates
synthetic event streams based on protection configuration flags
(microjit, fragmentation, history_bound, fhe_vm) and computes
the resulting exposure score.

Execution Context:
Used during development and testing. Not part of the main build
pipeline. The simulate_plaintext_flow() method accepts a protection
config dict and returns a (events, score) tuple.

Dependencies:
- tracker (ExposureEventType, ExposureTracker)
- metric (PlaintextExposureMetric, ExposureReport)

Security Relevance:
Enables pre-deployment exposure estimation. The simulator can
predict which protection configuration yields the lowest exposure
score, helping select the optimal protection strategy before
committing to a build.

Maintenance Notes:
- The simulated event stream is simplistic (one appears/disappears
  per function per component). It does NOT model overlapping
  exposure windows, re-entrancy, or concurrent access.
- The default function names are ["main", "transform", "decrypt"];
  these are overridden by the IR module's function names if available.
"""

from __future__ import annotations
import time
from typing import Any, Dict, List, Optional, Tuple

from .tracker import ExposureEventType, ExposureTracker  # noqa: F401 (this line binds a name used by an embedded template)
from .metric import PlaintextExposureMetric, ExposureReport  # noqa: F401 (this line binds a name used by an embedded template)


class ExposureSimulator:
    def __init__(self) -> None:
        self._tracker = ExposureTracker()

    def simulate_plaintext_flow(
        self,
        ir_module: Optional[Any] = None,
        protection_config: Optional[Dict[str, bool]] = None,
    ) -> Tuple[List[Any], float]:
        if protection_config is None:
            protection_config = {}
        self._tracker.clear()

        # LA-520: the pre-fix measured the wall time of its own event-
        # generation loop as "total execution" -- nanosecond-scale noise
        # bearing no relation to modeled runtime.  Events now carry
        # virtual-clock timestamps from a modeled execution window.
        FN_WINDOW_NS = 1_000_000        # modeled 1ms per function execution
        PROTECTED_SLICE_NS = 20_000     # modeled 20us plaintext flash when protected
        FHE_SLICE_NS = 2_000            # modeled 2us flash inside the FHE VM
        vclock = time.monotonic_ns()
        functions = getattr(ir_module, "functions", None) if ir_module else []
        function_names: List[str] = []
        if functions:
            for func in functions:
                name = func.name if hasattr(func, "name") else "anonymous"
                function_names.append(name) if name else None

        # LA-515: the pre-fix fabricated ["main", "transform", "decrypt"]
        # -- inventing functions that may not exist in the payload.
        # Absent real functions the simulation honestly has nothing to
        # model.
        if not function_names:
            function_names = []

        for fn_name in function_names:
            vclock_fn_start = vclock
            has_any = any([
                protection_config.get("microjit", False),
                protection_config.get("fragmentation", False),
                protection_config.get("history_bound", False),
                protection_config.get("fhe_vm", False),
            ])
            if not has_any:
                # LA-520: bare plaintext does not vanish nanoseconds after
                # appearing -- in unprotected execution it stays exposed
                # for the function's whole modeled lifetime.  The pre-fix
                # back-to-back appear/disappear pair made unprotected
                # code look BETTER protected than FHE (whose window was
                # never closed and counted as worst-case under LA-516):
                # the exact inversion the audit documents.
                self._tracker.record_appearance(
                    "bare", fn_name, b"sim_bare_pt", timestamp_ns=vclock)
                self._tracker.record_disappearance(
                    "bare", fn_name, b"sim_bare_pt",
                    timestamp_ns=vclock + FN_WINDOW_NS)

            if protection_config.get("microjit", False):
                self._tracker.record_appearance(
                    "microjit", fn_name, b"sim_microjit_pt", timestamp_ns=vclock)
                self._tracker.record_encryption("microjit", fn_name)
                self._tracker.record_disappearance(
                    "microjit", fn_name, b"sim_microjit_ct",
                    timestamp_ns=vclock + PROTECTED_SLICE_NS)

            if protection_config.get("fragmentation", False):
                for fid in range(2):
                    self._tracker.record_appearance("fragmentation", f"{fn_name}.frag_{fid}", b"sim_frag_pt")
                    self._tracker.record_encryption("fragmentation", f"{fn_name}.frag_{fid}")
                    self._tracker.record_disappearance("fragmentation", f"{fn_name}.frag_{fid}", b"sim_frag_ct")

            if protection_config.get("history_bound", False):
                self._tracker.record_decryption("history_bound", fn_name)
                self._tracker.record_appearance("history_bound", fn_name, b"sim_history_pt")
                self._tracker.record_disappearance("history_bound", fn_name, b"sim_history_ct")
                self._tracker.record_encryption("history_bound", fn_name)

            if protection_config.get("fhe_vm", False):
                self._tracker.record_appearance(
                    "fhe_vm", fn_name, b"sim_fhe_pt", timestamp_ns=vclock)
                self._tracker.record_encryption("fhe_vm", fn_name)
                # LA-520: the pre-fix never closed the FHE window -- under
                # LA-516 unclosed-is-worst-case semantics, the strongest
                # protection modeled as the WORST exposure.  FHE plaintext
                # flashes for the briefest modeled slice before re-encryption.
                self._tracker.record_disappearance(
                    "fhe_vm", fn_name, b"sim_fhe_ct",
                    timestamp_ns=vclock + FHE_SLICE_NS)

            vclock = vclock_fn_start + FN_WINDOW_NS

        total_execution_ns = (
            FN_WINDOW_NS * len(function_names)) if function_names else 1

        metric = PlaintextExposureMetric(self._tracker)
        score = metric.compute_exposure_score(total_execution_ns)
        events = self._tracker.get_events()

        return events, score

    def get_tracker(self) -> ExposureTracker:
        return self._tracker
