"""LA-800/803: red-team runner correctness and secret hygiene.

LA-800: ghidra runner passed inline Java source where -postScript
expects a script file.  LA-803: unredacted artifact source went to
third-party LLM providers.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_ghidra_script_written_to_file():
    src = open(ROOT + "/scripts/redteam/ghidra_runner.py", encoding="utf-8").read()
    assert "sf.write(GHIDRA_HEADLESS_SCRIPT)" in src
    # LA-1401: -postScript takes a script NAME resolvable through
    # -scriptPath directories; passing the absolute file path was the
    # LA-800 shape and never resolved inside Ghidra (measured: "Failed to
    # find script in any script directory" with exit 0).  The pin's
    # intent is unchanged: never pass the inline source as the argument.
    assert '"-postScript", script_name' in src, \
        "the script argument must be the bare resolvable script name"
    assert '"-scriptPath", script_dir' in src, \
        "the script directory must be registered for the name to resolve"
    assert '"-postScript", GHIDRA_HEADLESS_SCRIPT' not in src
    assert '"-postScript", script_path' not in src, \
        "passing the absolute path as the script argument was LA-800/LA-1401"


def test_ghidra_extraction_is_fail_closed():
    """LA-1401: zero-measurement runs must not report completed."""
    src = open(ROOT + "/scripts/redteam/ghidra_runner.py", encoding="utf-8").read()
    assert "NIXONRTJSON" in src, "the measurement marker is required"
    assert "script_error" in src
    assert "proc.returncode == 0 and ghidra_data is not None" in src, \
        "exit 0 alone must never be a completed measurement"


def test_redaction_removes_hex_secrets():
    from scripts.redteam.llm_runner import _redact_secret_material
    out, n = _redact_secret_material("x" + "deadbeef" * 8 + "y")
    assert "deadbeef" not in out
    assert n >= 1


def test_redaction_removes_key_assignments():
    from scripts.redteam.llm_runner import _redact_secret_material
    out, _ = _redact_secret_material('SECRET_KEY = "supersecretvalue123"')
    assert "supersecretvalue123" not in out


def test_redaction_wired_before_send():
    src = open(ROOT + "/scripts/redteam/llm_runner.py", encoding="utf-8").read()
    assert "_redact_secret_material(source)" in src
    assert "excerpt = redacted_source[:4000]" in src, \
        "the outbound excerpt must come from the redacted source -- LA-803"


def test_structure_preserved_positive_control():
    """Redaction must not destroy analyzable structure."""
    from scripts.redteam.llm_runner import _redact_secret_material
    sample = "def f(x):\n    return x + 1\n"
    out, _ = _redact_secret_material(sample)
    assert "def f(x):" in out and "return x + 1" in out
