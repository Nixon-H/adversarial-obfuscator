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
    assert '"-postScript", script_path' in src, \
        "passing source text as the script argument was LA-800"
    assert '"-postScript", GHIDRA_HEADLESS_SCRIPT' not in src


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
