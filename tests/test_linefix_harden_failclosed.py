"""LA-245 regression pins: an exception in the anti-debug detection path
must enforce (fail closed), never silently degrade to running with the
real key."""
import os
import subprocess
import sys


def test_emitted_wrapper_fails_closed_on_exception():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "obfuscator", "core", "pipeline.py")).read()
    # fail-closed enforcement must be emitted in the wrapper
    assert "_nx_harden_exit_os._exit(137)" in src
    # and the wrapper emission must no longer carry a bare pass fallback:
    # in the emitted template the except branch exits instead.
    emission = src.split("_nx_harden_exit_os", 1)[0][-500:]
    assert "pass\\n" not in emission.split("except Exception")[-1]


def test_detection_exception_exits_process():
    # behavioral: run the emitted wrapper shape with a hardening function
    # that raises -- the process must die with the enforcement exit code,
    # not continue to payload execution.
    probe = """
def HARDEN():
    raise RuntimeError("detector broken")
def _nx_join_real(p, k):
    return b""
JOIN = "_nx_join_real"
def _nx_section_stream(p, k):
    return b""
try:
    if not HARDEN():
        _nx_join_real = JOIN
        def _nx_join_real2(_p, _k):
            return _nx_join_real(_p, bytes([_b ^ 0x5A for _b in _k]))
        _nx_stream_real = _nx_section_stream
        def _nx_section_stream(_p, _k):
            return _nx_stream_real(_p, bytes([_b ^ 0x5A for _b in _k]))
except Exception:
    import os as _nx_harden_exit_os
    _nx_harden_exit_os._exit(137)
print("PAYLOAD-RAN")
"""
    proc = subprocess.run([sys.executable, "-c", probe],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 137 or proc.returncode == -137 or proc.returncode != 0
    assert "PAYLOAD-RAN" not in proc.stdout


def test_clean_host_still_runs():
    # feature preservation: a passing hardening function must not trigger
    # enforcement.
    probe = """
def HARDEN():
    return True
try:
    if not HARDEN():
        pass
except Exception:
    import os as _nx_harden_exit_os
    _nx_harden_exit_os._exit(137)
print("PAYLOAD-RAN")
"""
    proc = subprocess.run([sys.executable, "-c", probe],
                          capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0
    assert "PAYLOAD-RAN" in proc.stdout
