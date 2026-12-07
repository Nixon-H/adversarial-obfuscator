"""
angr_runner.py

Purpose:
Runs angr-based symbolic analysis against a protected binary to assess
CFG recovery success, string extraction, and symbolic path exploration.

Architectural Role:
One of five red-team attack runners. Invoked by unified_attack.py.
Produces a JSON result file used by the attack report to compute the
combined security score and identify weaknesses.

Execution Context:
Called from unified_attack.run_redteam_attack(). Requires angr to be
installed (pip install angr). If unavailable, returns an honest
unavailability record (lane=unavailable, reason=tool-missing) instead of
a measurement — never a fabricated result.

Dependencies:
- angr (optional, third-party)
- Standard library (json, logging, os, time)

Security Relevance:
angr's CFGFast recovery rate directly measures the effectiveness of
control-flow obfuscation. If angr can reconstruct the CFG, the
obfuscation is insufficient. Symbolic path count measures opaque
predicate and bogus exception effectiveness.

Maintenance Notes:
- The bounded symbolic execution runs only 10 steps for performance.
- Strings are extracted from .rodata, .strtab, and .text sections;
  cle exposes section names as str in Python 3, with a bytes fallback
  normalised in the scan loop.
"""

import json
import logging
import os
import time

from .lane_status import unavailable_result, REASON_TOOL_MISSING

log = logging.getLogger(__name__)


def run_angr_attack(binary_path, output_dir):
    """
    Run angr CFG recovery and symbolic execution against a binary.

    Analyses: CFG reconstruction (CFGFast), function recovery, string
    extraction from rodata/strtab/text sections, and bounded symbolic
    execution (10 steps). Writes results to output_dir/angr_results.json.
    Returns the result dict. When angr is not installed the lane has
    produced no measurement: the result is an honest unavailability
    record (lane=unavailable, reason=tool-missing) — never fabricated.
    """
    start = time.time()
    try:
        import angr
    except ImportError:
        log.warning("angr not installed, skipping angr attack")
        result = unavailable_result(
            "angr", REASON_TOOL_MISSING,
            "angr python package is not installed in this environment",
            analysis_time_ms=(time.time() - start) * 1000,
        )
        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, "angr_results.json")
        with open(out_path, "w") as f:
            json.dump(result, f, indent=2, default=str)
        return result

    result = {
        "cfg_recovered": False,
        "num_functions_found": 0,
        "strings_recovered": [],
        "symbolic_paths": 0,
        "success_rate": 0.0,
        "analysis_time_ms": 0.0,
        "attack": "angr",
        "status": "failed",
        "error": None,
    }

    try:
        proj = angr.Project(binary_path, auto_load_libs=False)

        cfg = proj.analyses.CFGFast()
        # LA-801: cfg_recovered=True merely because CFGFast RETURNED says
        # nothing about correctness or coverage.  Real measurable graph
        # evidence is now reported alongside, and the boolean's narrow
        # meaning is machine-readably declared: analysis completed, not
        # coverage validated.
        result["cfg_recovered"] = True
        result["num_functions_found"] = len(cfg.functions)
        try:
            result["cfg_node_count"] = len(cfg.graph.nodes())
            result["cfg_edge_count"] = len(cfg.graph.edges())
        except Exception:
            result["cfg_node_count"] = 0
            result["cfg_edge_count"] = 0
        result["cfg_measurement_basis"] = "analysis_completion_not_coverage"

        try:
            strings = []
            for sec in proj.loader.main_object.sections:
                # cle's Section.name is a str in Python 3 (cle/backends/
                # region.py: `:ivar str name`).  Comparing against bytes
                # never matched, so no string was ever extracted and the
                # string-recovery dimension of this attack silently read
                # as zero for every binary.  Normalise either form.
                sec_name = sec.name
                if isinstance(sec_name, bytes):
                    sec_name = sec_name.decode("utf-8", errors="replace")
                if sec_name in (".rodata", ".strtab", ".text"):
                    data = sec.data()
                    decoded = []
                    i = 0
                    while i < len(data):
                        end = data.find(b"\x00", i)
                        if end == -1 or end - i < 4:
                            i = end + 1 if end != -1 else len(data)
                            continue
                        try:
                            s = data[i:end].decode("utf-8", errors="replace")
                            if len(s) >= 4 and all(32 <= ord(c) < 127 or c in "\n\r\t" for c in s):
                                decoded.append(s)
                        except Exception:
                            pass
                        i = end + 1
                    strings.extend(decoded)
            # LA-805: recovered artifact strings were copied into the
            # JSON report verbatim -- when the artifact embeds licence
            # material, keys, or credentials the red-team output becomes
            # a plaintext disclosure surface.  Evidence is now hashed:
            # sha256 digests preserve exactly what the analysis needs
            # (count, uniqueness, cross-report matching) without
            # disclosing plaintext.
            import hashlib as _hl
            result["strings_recovered"] = [
                _hl.sha256(s.encode("utf-8", errors="replace")).hexdigest()[:16]
                for s in strings[:100]
            ]
            result["strings_recovered_count"] = len(strings[:100])
            result["strings_evidence_form"] = "sha256_truncated_no_plaintext"
        except Exception:
            result["strings_recovered"] = []
            result["strings_recovered_count"] = 0

        try:
            start_addr = proj.entry
            if start_addr:
                state = proj.factory.entry_state(
                    add_options=angr.options.unicorn,
                    remove_options={angr.options.LAZY_SOLVES},
                )
                simgr = proj.factory.simulation_manager(state)
                # LA-801: ten scheduler steps is a shallow probe, not
                # symbolic execution of the binary -- the depth bound is
                # now machine-readably declared so no consumer can read
                # the path count as deep-coverage evidence.
                _SYMBOLIC_PROBE_STEPS = 10
                simgr.run(n=_SYMBOLIC_PROBE_STEPS)
                result["symbolic_paths"] = len(simgr.active) + len(simgr.deadended)
                result["symbolic_probe_steps"] = _SYMBOLIC_PROBE_STEPS
                result["symbolic_depth_bounded"] = True
        except Exception:
            result["symbolic_paths"] = 0
            result["symbolic_depth_bounded"] = True

        # LA-801: the weighted sum below is an uncalibrated heuristic
        # over shallow measurements, NOT an attack-success measurement
        # -- the weights were never derived from attack outcomes.  The
        # /10.0 path normalisation that granted full symbolic credit at
        # ten shallow-probe paths is removed; paths contribute by real
        # count ratio against the probe depth they were bounded by.
        recovered = len(result["strings_recovered"])
        result["success_rate"] = min(recovered / 100.0, 1.0) * 0.3
        if result["cfg_recovered"]:
            result["success_rate"] += 0.4
        probe_steps = result.get("symbolic_probe_steps", 10)
        result["success_rate"] += min(
            result["symbolic_paths"] / max(probe_steps * 2, 1), 1.0) * 0.3
        result["success_rate_basis"] = "uncalibrated_weighted_heuristic_not_measured_attack_success"
        result["status"] = "completed"

    except Exception as e:
        result["error"] = str(e)

    result["analysis_time_ms"] = (time.time() - start) * 1000

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "angr_results.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2, default=str)

    return result
