"""Executable evidence: a payload failing mid-run inside the native module
must surface the real error, not the false 'ran no payload' fatal (LA-1257).

These tests do not grep the pipeline source for the handling code.  They
extract the VERBATIM emission regions from the loader template in
obfuscator/core/pipeline.py at test time -- the retry loop that classifies
exec_module failures, and the entrypoint gate that prints the fatal -- and
execute them in subprocesses against controlled loader behaviour:

  * a module init raising RuntimeError mid-run must record _NX_PAYLOAD_ERROR
    with the real exception, return the failure verdict, and must NOT fall
    through to the remaining module names (re-execution would duplicate
    remote side effects -- the call count is measured, not assumed);
  * ImportError must still fall through all three candidate names (the
    retry loop's legitimate purpose), so the no-fall-through property above
    is discriminating rather than accidental;
  * the entrypoint gate must print "payload started but failed inside the
    native module: RuntimeError: ..." and exit 79 when a payload error was
    recorded, "artefact ran no payload" when nothing ran, and stay silent
    on success or when the fallback legitimately ran.

Because the logic under test is extracted verbatim from the emission at
test time, edits to the real handling change what executes here -- the
tests cannot drift into pinning a stale copy.
"""

import json
import os
import subprocess
import sys
import textwrap

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_LOOP_ANCHOR = 'for _nx_mod_name in ("payload_module", "payload", "payload_native"):'
_LOOP_END = "        except Exception as load_err:"
_GATE_ANCHOR = "if (not __NX_NATIVE_ONLY_GUARD__) and _nx_native_verdict is None:"
_NATIVE_GATE_ANCHOR = "if __NX_NATIVE_ONLY_GUARD__ and _nx_native_verdict is None:"


def _pipeline_src():
    return open(os.path.join(REPO, "obfuscator/core/pipeline.py"), encoding="utf-8").read()


def _extract_retry_loop():
    """The verbatim exec_module failure-classification region, dedented."""
    src = _pipeline_src()
    i = src.find(_LOOP_ANCHOR)
    assert i != -1, "retry-loop emission anchor missing -- emission restructured"
    j = src.find(_LOOP_END, i)
    assert j != -1, "retry-loop end anchor missing -- emission restructured"
    fragment = src[i:j]
    # the fragment is nested 12 deep inside _load_native.  The first line
    # begins at the anchor itself (column 0 in the fragment) while every
    # later line carries its original indentation, so textwrap.dedent --
    # which keys on the common prefix -- cannot normalise it.  Strip the
    # fixed 12-space nesting prefix from every subsequent line instead.
    lines = fragment.splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        if line.strip():
            assert line.startswith(" " * 12), (
                "retry-loop emission indentation changed -- restructure "
                "invalidates this extraction: %r" % line)
            out.append(line[12:])
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def _extract_entrypoint_gate():
    """The verbatim fallback-build fatal gate from the emission template."""
    src = _pipeline_src()
    k = src.find(_GATE_ANCHOR)
    assert k != -1, "entrypoint gate anchor missing -- emission restructured"
    end = src.find("'''", k)
    fragment = src[k:end]
    assert "artefact ran no payload" in fragment, (
        "extracted gate lost its no-payload fatal -- extraction boundary wrong")
    return textwrap.dedent(fragment)


def _write_harness_loop(tmp_path):
    """Subprocess harness executing the verbatim retry loop.

    Loader behaviour is controlled by NX_MODE:
      midrun  -- exec_module raises RuntimeError after recording the call
      import  -- exec_module raises ImportError after recording the call
      success -- exec_module records the call and returns normally
    Every exec_module call appends to the counter file so re-execution is
    measured, never assumed.
    """
    fragment = _extract_retry_loop()
    body = textwrap.indent(fragment, "    ")
    harness = '''
import json
import os
import sys
import types
import importlib.util

MODE = os.environ["NX_MODE"]
COUNTER = os.environ["NX_COUNTER"]


class FakeLoader:
    def __init__(self, name, path):
        self.name = name

    def exec_module(self, module):
        with open(COUNTER, "a") as handle:
            handle.write(self.name + "\\n")
        if MODE == "midrun":
            raise RuntimeError("deliberate mid-run failure")
        if MODE == "import":
            raise ImportError("no such native module")
        # success: return normally


def _fake_spec_from_file_location(name, path, loader=None):
    return types.SimpleNamespace(loader=loader or FakeLoader(name, path))


importlib.util.spec_from_file_location = _fake_spec_from_file_location
importlib.util.module_from_spec = lambda spec: types.ModuleType("fake")

_nx_mach = types.SimpleNamespace(ExtensionFileLoader=FakeLoader)


def _nx_cfi_mark(_what):
    pass


def _nx_cfi_verify():
    pass


def _nx_ci_bypass_ok():
    return False


def _exec_fallback():
    pass


path = "/nonexistent/native.so"


def _run():
    # mirrors _load_native: the flag is initialised in the SAME function
    # scope as the loop, before it
    _nx_ok = False
''' + body + '''


verdict = _run()
calls = []
if os.path.exists(COUNTER):
    with open(COUNTER) as handle:
        calls = [line.strip() for line in handle if line.strip()]
print("RESULTJSON" + json.dumps({
    "verdict": verdict,
    "payload_error": globals().get("_NX_PAYLOAD_ERROR"),
    "payload_started": globals().get("_NX_PAYLOAD_STARTED"),
    "calls": calls,
}))
'''
    script = tmp_path / "harness_loop.py"
    script.write_text(harness, encoding="utf-8")
    return script


def _extract_native_only_gate():
    """The verbatim native-only entrypoint fatal gate from the emission."""
    src = _pipeline_src()
    k = src.find(_NATIVE_GATE_ANCHOR)
    assert k != -1, "native-only gate anchor missing -- emission restructured"
    end = src.find(_GATE_ANCHOR, k)
    assert end != -1, "native-only gate end anchor missing -- emission restructured"
    fragment = src[k:end]
    assert "exit 78" in fragment
    lines = fragment.splitlines()
    out = [lines[0]]
    for line in lines[1:]:
        if line.strip():
            assert line.startswith(" " * 4), (
                "native-only gate indentation changed -- extraction invalid: %r" % line)
            out.append(line[4:])
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def _write_harness_native_gate(tmp_path):
    """Subprocess harness executing the verbatim native-only fatal gate."""
    fragment = _extract_native_only_gate().replace("__NX_NATIVE_ONLY_GUARD__", "True")
    harness = '''
import os

_nx_native_verdict = None
if os.environ.get("NX_PAYLOAD_ERROR"):
    globals()["_NX_PAYLOAD_ERROR"] = os.environ["NX_PAYLOAD_ERROR"]
if os.environ.get("NX_LAST_LOAD_ERR"):
    globals()["_NX_LAST_LOAD_ERR"] = os.environ["NX_LAST_LOAD_ERR"]

''' + fragment
    script = tmp_path / "harness_native_gate.py"
    script.write_text(harness, encoding="utf-8")
    return script


def _write_harness_gate(tmp_path):
    """Subprocess harness executing the verbatim entrypoint fatal gate."""
    fragment = _extract_entrypoint_gate().replace("__NX_NATIVE_ONLY_GUARD__", "False")
    harness = '''
import os

# scenario wiring -- the entrypoint reads these exactly as the emitted
# artefact's runtime does
_nx_native_verdict = None if os.environ.get("NX_VERDICT", "none") == "none" else True
if os.environ.get("NX_PAYLOAD_ERROR"):
    globals()["_NX_PAYLOAD_ERROR"] = os.environ["NX_PAYLOAD_ERROR"]
if os.environ.get("NX_HAD_PAYLOAD"):
    globals()["_NX_HAD_PAYLOAD"] = True
if os.environ.get("NX_FALLBACK_RAN"):
    globals()["_NX_FALLBACK_RAN"] = True

''' + fragment
    script = tmp_path / "harness_gate.py"
    script.write_text(harness, encoding="utf-8")
    return script


def _run_script(script, env_extra):
    env = dict(os.environ)
    env.update(env_extra)
    return subprocess.run(
        [sys.executable, str(script)],
        capture_output=True, text=True, timeout=60, env=env)


def _result_json(proc):
    for line in proc.stdout.splitlines():
        if line.startswith("RESULTJSON"):
            return json.loads(line[len("RESULTJSON"):])
    raise AssertionError("harness emitted no result: rc=%s stderr=%s" % (proc.returncode, proc.stderr[-400:]))


# ── the retry loop: failure classification and re-execution control ──────

def test_midrun_failure_records_payload_error_and_never_reexecutes(tmp_path):
    """THE defect class: a payload failing mid-run was previously invisible
    or worse.  The verbatim loop must record the real exception and stop --
    falling through to the other module names would run the payload AGAIN,
    duplicating remote approval calls and other side effects."""
    script = _write_harness_loop(tmp_path)
    counter = tmp_path / "calls.txt"
    proc = _run_script(script, {"NX_MODE": "midrun", "NX_COUNTER": str(counter)})
    result = _result_json(proc)
    assert result["payload_error"] == "RuntimeError: deliberate mid-run failure"
    assert result["payload_started"] is True
    assert result["verdict"] is None, "mid-run failure must not report success"
    assert result["calls"] == ["payload_module"], (
        "the payload already ran inside the first candidate; re-executing "
        "under the remaining names duplicates side effects -- got %r" % result["calls"])


def test_importerror_still_falls_through_all_candidates(tmp_path):
    """Positive discrimination control: the no-re-execution property above is
    meaningful only if ImportError DOES try all three names -- otherwise the
    loop never retries anything and the mid-run test proves nothing."""
    script = _write_harness_loop(tmp_path)
    counter = tmp_path / "calls.txt"
    proc = _run_script(script, {"NX_MODE": "import", "NX_COUNTER": str(counter)})
    result = _result_json(proc)
    assert result["calls"] == ["payload_module", "payload", "payload_native"]
    assert result["payload_error"] is None, (
        "ImportError is a loader failure, not a payload mid-run failure")
    assert result["verdict"] is None


def test_successful_exec_returns_success_verdict(tmp_path):
    """Positive control: a module that loads and runs returns the success
    verdict with no recorded error -- without it the failure-path tests
    could pass against a loop that fails everything."""
    script = _write_harness_loop(tmp_path)
    counter = tmp_path / "calls.txt"
    proc = _run_script(script, {"NX_MODE": "success", "NX_COUNTER": str(counter)})
    result = _result_json(proc)
    assert result["verdict"] is True
    assert result["calls"] == ["payload_module"]
    assert result["payload_error"] is None


# ── the entrypoint gate: fatal-message discrimination ────────────────────

def test_gate_reports_payload_failure_with_real_error(tmp_path):
    """A recorded payload error must surface as 'payload started but failed
    inside the native module' carrying the real exception, exit 79."""
    script = _write_harness_gate(tmp_path)
    proc = _run_script(script, {
        "NX_VERDICT": "none",
        "NX_PAYLOAD_ERROR": "RuntimeError: deliberate mid-run failure",
        "NX_HAD_PAYLOAD": "1",
    })
    assert proc.returncode == 79, (proc.returncode, proc.stderr[-300:])
    assert "payload started but failed inside the native module" in proc.stderr
    assert "RuntimeError: deliberate mid-run failure" in proc.stderr
    assert "artefact ran no payload" not in proc.stderr


def test_gate_reports_no_payload_only_when_nothing_ran(tmp_path):
    """The other branch: no recorded payload error means the artefact
    genuinely ran nothing -- the message must discriminate, not conflate."""
    script = _write_harness_gate(tmp_path)
    proc = _run_script(script, {"NX_VERDICT": "none", "NX_HAD_PAYLOAD": "1"})
    assert proc.returncode == 79, (proc.returncode, proc.stderr[-300:])
    assert "artefact ran no payload" in proc.stderr
    assert "payload started but failed" not in proc.stderr


def test_gate_stays_silent_on_success(tmp_path):
    """Positive control: a successful verdict produces no fatal and no
    non-zero exit -- without it the failure tests could pass against a gate
    that fires on everything."""
    script = _write_harness_gate(tmp_path)
    proc = _run_script(script, {"NX_VERDICT": "ok", "NX_HAD_PAYLOAD": "1"})
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-300:])
    assert "[FATAL]" not in proc.stderr


def test_gate_stays_silent_when_fallback_ran(tmp_path):
    """A fallback build whose fallback executed is the intended outcome,
    not silent degradation -- the gate must not fire."""
    script = _write_harness_gate(tmp_path)
    proc = _run_script(script, {
        "NX_VERDICT": "none", "NX_HAD_PAYLOAD": "1", "NX_FALLBACK_RAN": "1"})
    assert proc.returncode == 0, (proc.returncode, proc.stderr[-300:])
    assert "[FATAL]" not in proc.stderr


# ── native-only fatal discrimination (exit 78) ───────────────────────────

def test_native_only_gate_prefers_payload_error_over_stale_import_error(tmp_path):
    """Regression for the native-only masking defect: the retry loop can
    leave a first-candidate ImportError in _NX_LAST_LOAD_ERR, but once
    exec_module entered payload init the accurate evidence is
    _NX_PAYLOAD_ERROR.  Exit 78 must report that payload error, not the
    stale module-name probe."""
    script = _write_harness_native_gate(tmp_path)
    proc = _run_script(script, {
        "NX_PAYLOAD_ERROR": "RuntimeError: approval denied",
        "NX_LAST_LOAD_ERR": "payload_module: ImportError: stale probe",
    })
    assert proc.returncode == 78, (proc.returncode, proc.stderr[-400:])
    assert "payload error: RuntimeError: approval denied" in proc.stderr
    assert "stale probe" not in proc.stderr


def test_native_only_gate_uses_load_error_when_payload_never_started(tmp_path):
    """Positive discrimination control: when payload init never started,
    the ImportError evidence is still the correct detail."""
    script = _write_harness_native_gate(tmp_path)
    proc = _run_script(script, {
        "NX_LAST_LOAD_ERR": "payload_module: ImportError: no export",
    })
    assert proc.returncode == 78, (proc.returncode, proc.stderr[-400:])
    assert "last load error: payload_module: ImportError: no export" in proc.stderr
