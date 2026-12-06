"""LA-332 regression pin: legacy function_call responses must produce ONE
canonical tool-call ID shared by the execution path, the history
assistant message, and the tool response — never two independently
derived IDs."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.benchmark.kern_agent_bench import (  # noqa: E402
    _assistant_message, _normalize_tool_calls, _tool_call_parts)


def test_legacy_function_call_single_canonical_id():
    """Behavioral witness: normalize once, then execution id, history id,
    and tool-response id all agree."""
    message = {
        "content": "",
        "function_call": {"name": "read", "arguments": '{"path": "x.py"}'},
    }
    rounds = 3
    tool_calls = _normalize_tool_calls(message, rounds)
    assert len(tool_calls) == 1

    # execution path id
    exec_id, name, _args = _tool_call_parts(tool_calls[0])
    # history assistant message id
    history = _assistant_message(message, tool_calls)
    hist_id = history["tool_calls"][0]["id"]
    # what the tool response would reference
    assert exec_id == hist_id
    assert exec_id == f"call_{rounds:04d}"


def test_provider_tool_calls_ids_preserved():
    """Provider-issued tool_calls pass through with their IDs intact."""
    message = {
        "content": "",
        "tool_calls": [{"id": "provider-id-1", "type": "function",
                        "function": {"name": "read", "arguments": "{}"}}],
    }
    tool_calls = _normalize_tool_calls(message, 5)
    assert tool_calls[0]["id"] == "provider-id-1"
    history = _assistant_message(message, tool_calls)
    assert history["tool_calls"][0]["id"] == "provider-id-1"


def test_no_calls_normalizes_to_empty():
    assert _normalize_tool_calls({"content": "answer"}, 1) == []


def test_assistant_message_without_normalization_falls_back_to_own():
    """Standalone use with provider tool_calls still mirrors them."""
    message = {
        "content": "",
        "tool_calls": [{"id": "abc", "type": "function",
                        "function": {"name": "n", "arguments": "{}"}}],
    }
    history = _assistant_message(message)
    assert history["tool_calls"][0]["id"] == "abc"


def test_no_independent_hash_derivation_in_source():
    src = open(os.path.join(os.path.dirname(__file__), "..", "scripts",
                            "benchmark", "kern_agent_bench.py")).read()
    # the independent hash-based re-derivation is gone
    assert "abs(hash(json.dumps(call, sort_keys=True)))" not in src
