"""
ghidra_runner.py

Purpose:
Runs Ghidra headless analysis against a protected binary to assess
decompilation quality and function recovery.

Architectural Role:
Red-team attack runner using Ghidra's headless mode. Invoked by
unified_attack.py. Locates Ghidra via GHIDRA_HOME or standard paths,
runs a headless script that extracts function count and decompilation
quality metrics.

Execution Context:
Called from unified_attack.run_redteam_attack(). Requires Ghidra to
be installed and GHIDRA_HOME (or GHIDRA_INSTALL_DIR) to be set.
The headless script is embedded as a string and passed via -postScript.

Dependencies:
- Ghidra (external, headless mode)
- Standard library (json, logging, os, shutil, subprocess, tempfile, time)

Security Relevance:
Ghidra's decompiler is one of the most powerful static analysis tools.
Its ability to produce high-quality decompilation is a strong signal
that control-flow and data-flow obfuscation is insufficient.

Maintenance Notes:
- Ghidra headless is located via GHIDRA_HOME or standard paths
  (/opt/ghidra, /usr/local/ghidra, ~/ghidra). On Windows, .bat
  extension is appended.
- Ghidra's headless analysis creates a temporary project directory
  that is cleaned up in the finally block.
- The embedded Java script (GHIDRA_HEADLESS_SCRIPT) is compiled and
  run by Ghidra's headless analyzer; its JSON output is extracted
  from stdout via regex.
"""

import json
import logging
import os
import shutil
import subprocess
import tempfile
import time

from .lane_status import unavailable_result, REASON_TOOL_MISSING

log = logging.getLogger(__name__)


# LA-800: Ghidra -postScript executes classes extending
# ghidra.app.script.GhidraScript with a run() entrypoint -- the
# pre-fix plain class with a static method was never a valid Ghidra
# script and could not execute even when correctly passed as a file.
# decompilation_quality is measured from actual decompiler OUTPUT
# (fraction of functions producing non-empty decompilation), not from
# whether the decompiler interface object opened.
# LA-1401: the script source is a raw string -- the pre-fix plain
# triple-quoted string collapsed the backslash-quote escapes into bare quotes, so the
# emitted .java never compiled and the lane silently reported zeroed
# metrics.  The result line carries the NIXONRTJSON marker so extraction
# cannot confuse log braces with measurement output, and the data count
# uses the Listing API that exists in the installed Ghidra.
GHIDRA_HEADLESS_SCRIPT = r"""// @category: NixonRedTeam
import ghidra.app.script.GhidraScript;
import ghidra.app.decompiler.DecompInterface;
import ghidra.app.decompiler.DecompileResults;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;

public class NixonRedTeamAnalysis extends GhidraScript {
    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        int functionCount = fm.getFunctionCount();
        DecompInterface decomplib = new DecompInterface();
        decomplib.openProgram(currentProgram);
        int decompiledOk = 0;
        int attempted = 0;
        for (Function fn : fm.getFunctions(true)) {
            if (attempted >= 200) {
                break;
            }
            if (fn.isThunk() || fn.isExternal()) {
                continue;
            }
            attempted++;
            DecompileResults res = decomplib.decompileFunction(fn, 30, monitor);
            if (res != null && res.decompileCompleted()
                    && res.getDecompiledFunction() != null
                    && res.getDecompiledFunction().getC() != null
                    && !res.getDecompiledFunction().getC().isEmpty()) {
                decompiledOk++;
            }
        }
        decomplib.dispose();
        double quality = attempted > 0 ? ((double) decompiledOk / (double) attempted) : 0.0;
        String results = "{";
        results += "\"functions_recovered\": " + functionCount + ",";
        results += "\"strings_recovered\": " + currentProgram.getListing().getNumDefinedData() + ",";
        results += "\"decompilation_quality\": " + quality + ",";
        results += "\"decompilation_attempted\": " + attempted + ",";
        results += "\"decompilation_measurement\": \"output_fraction\"";
        results += "}";
        println("NIXONRTJSON" + results);
    }
}
"""


def _find_ghidra():
    candidates = [
        os.environ.get("GHIDRA_HOME", ""),
        os.environ.get("GHIDRA_INSTALL_DIR", ""),
        "/opt/ghidra",
        "/usr/local/ghidra",
        os.path.expanduser("~/ghidra"),
        # Same convention scripts/ghidra_boundary_check.sh already uses --
        # without it the lane is undiscoverable on hosts that keep Ghidra
        # under ~/Tools even though the boundary script finds it there.
        os.path.expanduser("~/Tools/Ghidra"),
    ]
    for c in candidates:
        if c:
            analyze_headless = os.path.join(c, "support", "analyzeHeadless")
            if os.name == "nt":
                analyze_headless += ".bat"
            if os.path.isfile(analyze_headless):
                return analyze_headless
    return None


def run_ghidra_attack(binary_path, output_dir):
    start = time.time()
    ghidra_path = _find_ghidra()
    if not ghidra_path:
        log.warning("Ghidra not found (set GHIDRA_HOME), skipping Ghidra attack")
        result = unavailable_result(
            "ghidra", REASON_TOOL_MISSING,
            "Ghidra headless analyzer not found (set GHIDRA_HOME or GHIDRA_INSTALL_DIR)",
            analysis_time_ms=(time.time() - start) * 1000,
        )
        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, "ghidra_results.json")
        with open(out_path, "w") as f:
            json.dump(result, f, indent=2, default=str)
        return result

    result = {
        "decompilation_quality": 0.0,
        "function_recovery_rate": 0.0,
        "strings_recovered": 0,
        "analysis_time_ms": 0.0,
        "attack": "ghidra",
        "status": "failed",
        "error": None,
    }

    # tmp_project must exist as a name before the try: if mkdtemp itself
    # raises (e.g. a full TMPDIR), the finally block below would otherwise
    # hit an UnboundLocalError and mask the real error.
    tmp_project = ""
    try:
        tmp_project = tempfile.mkdtemp(prefix="ghidra_redteam_")
        project_name = "RedTeamProject"

        # LA-800: -postScript takes a script NAME resolvable in the
        # Ghidra script directories -- passing the entire Java source as
        # the argument meant Ghidra never found any such script.  Write
        # the source to a real .java file inside the project workspace.
        # Measured 2026-12-07 (LA-1401): a script placed in the Ghidra
        # project directory itself is not picked up even when that
        # directory is passed via -scriptPath -- Ghidra reports "Failed
        # to find script in any script directory" and exits 0.  The
        # script must live in its own directory.
        script_dir_path = os.path.join(tmp_project, "scripts")
        os.makedirs(script_dir_path, exist_ok=True)
        script_path = os.path.join(script_dir_path, "NixonRedTeamAnalysis.java")
        with open(script_path, "w", encoding="utf-8") as sf:
            sf.write(GHIDRA_HEADLESS_SCRIPT)

        # LA-1401: -postScript resolves its argument as a script NAME in
        # the registered script directories, not as a file path -- passing
        # the absolute path made Ghidra report "Failed to find script in
        # any script directory" while still exiting 0.  Register the
        # directory with -scriptPath and pass the bare script name.
        script_dir = os.path.dirname(script_path)
        script_name = os.path.basename(script_path)
        cmd = [
            ghidra_path,
            tmp_project,
            project_name,
            "-import", binary_path,
            "-scriptPath", script_dir,
            "-postScript", script_name,
            "-deleteProject",
        ]

        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
            timeout=120,
        )

        result["analysis_time_ms"] = (time.time() - start) * 1000

        stdout = proc.stdout + proc.stderr

        # LA-1401: extraction is fail-closed.  The pre-fix regex matched
        # ANY brace pair in the whole log and absence of a match left the
        # zero-initialised metrics in place -- yet the run still reported
        # status "completed" whenever Ghidra exited 0, which it does even
        # when the analysis script never compiles or never runs.  A lane
        # that measured nothing must not be evidence: the measurement is
        # "completed" only when the marker-prefixed script output line is
        # present and parses.
        import re
        # The script's println reaches the log decorated as
        # "INFO  NixonRedTeamAnalysis.java> NIXONRTJSON{...} (GhidraScript)",
        # so extraction is an in-line search, not a line-anchored one; the
        # measurement itself never contains a brace after the closing one.
        marker_match = re.search(r"NIXONRTJSON(\{.*\})", stdout)
        ghidra_data = None
        if marker_match:
            try:
                ghidra_data = json.loads(marker_match.group(1))
            except Exception:
                ghidra_data = None

        if ghidra_data is not None:
            result["function_recovery_rate"] = min(
                ghidra_data.get("functions_recovered", 0) / 100.0, 1.0
            )
            result["strings_recovered"] = ghidra_data.get("strings_recovered", 0)
            result["decompilation_quality"] = ghidra_data.get("decompilation_quality", 0.0)

        script_error = "SCRIPT ERROR" in stdout
        if proc.returncode == 0 and ghidra_data is not None and not script_error:
            result["status"] = "completed"
        elif proc.returncode != 0:
            result["error"] = f"Ghidra exited with code {proc.returncode}: {stdout[-500:]}"
        elif script_error:
            result["error"] = "analysis script failed inside Ghidra: " + stdout[-500:]
        else:
            result["error"] = "analysis script produced no measurement output: " + stdout[-500:]

    except subprocess.TimeoutExpired:
        result["error"] = "Ghidra analysis timed out after 120s"
        result["analysis_time_ms"] = (time.time() - start) * 1000
    except Exception as e:
        result["error"] = str(e)
        result["analysis_time_ms"] = (time.time() - start) * 1000
    finally:
        if tmp_project and os.path.exists(tmp_project):
            shutil.rmtree(tmp_project, ignore_errors=True)

    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "ghidra_results.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2, default=str)

    return result
