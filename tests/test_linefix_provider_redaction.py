"""LA-330 regression pins: provider-bound tool output and stored answers
must pass through benchmark-credential redaction."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

KERN = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "benchmark", "kern_agent_bench.py")


def test_redactor_exists():
    src = open(KERN).read()
    assert "_provider_redactor" in src
    assert "compile_secret_matcher" in src


def test_tool_output_redacted_before_messages():
    src = open(KERN).read()
    # redaction must happen before the result enters messages
    i_redact = src.find("result = redact(result)")
    i_msg = src.find('"role": "tool"')
    assert i_redact != -1 and i_msg != -1
    assert i_redact < i_msg


def test_stored_answer_redacted():
    src = open(KERN).read()
    assert '"answer": redact(answer),' in src


def test_redactor_behavioral():
    from scripts.benchmark.kern_agent_bench import _provider_redactor
    redact = _provider_redactor()
    # clean text passes through unmodified
    assert redact("clean text no secrets") == "clean text no secrets"


def test_matcher_detects_embedded():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "re-bench", "tools"))
    import redact_benchmark_credentials as rbc
    rx, mapping = rbc.compile_secret_matcher(
        [("licence-key", "ABCD1234-SECRET-KEY")])
    assert rx is not None
    data = b"embedded ABCD1234-SECRET-KEY here"
    assert rx.search(data)
