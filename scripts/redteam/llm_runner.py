"""
llm_runner.py

Purpose:
Uses LLM-based deobfuscation (OpenAI, Anthropic, DeepSeek) to assess
whether an obfuscated source's original algorithm intent can be
recovered by AI analysis.

Architectural Role:
Red-team attack runner that probes semantic obfuscation effectiveness.
Attempts each configured LLM provider in priority order (OpenAI >
Anthropic > DeepSeek). Produces a JSON result with intent_recovered
flag and confidence level.

Execution Context:
Called from unified_attack.run_redteam_attack(). Requires API keys
via environment variables (OPENAI_API_KEY, ANTHROPIC_API_KEY,
DEEPSEEK_API_KEY). When no provider can be reached the lane reports an
honest unavailability record (lane=unavailable) — it does NOT fabricate
a measurement. (The previous static-AST "fallback" reported a completed
analysis with a fixed confidence of 0.1 without any LLM ever running;
that was a fake measurement and has been removed.)

Dependencies:
- openai (optional), anthropic (optional), httpx (optional, for DeepSeek)
- Standard library (json, logging, os, re, time)

Security Relevance:
LLM-based deobfuscation is an emerging threat to code obfuscation.
If an LLM can recover the original algorithm intent, the obfuscation
is considered semantically broken. This is the only runner that
operates on source code rather than binaries.

Maintenance Notes:
- Provider priority: OpenAI > Anthropic > DeepSeek. The first provider
  with a configured API key that returns a result is used.
- The source excerpt is limited to 4000 characters to stay within
  LLM context windows.
- Each LLM call uses temperature=0.1 for deterministic responses.
- The JSON response is extracted with a regex fallback; malformed
  responses result in a default "intent not recovered" result.
"""

import json
import logging
import os
import re
import time

from .lane_status import (
    unavailable_result,
    REASON_TOOL_MISSING,
    REASON_NETWORK_UNREACHABLE,
)

log = logging.getLogger(__name__)


def _redact_secret_material(source: str) -> tuple:
    """Redact secret-shaped content before anything leaves the machine.

    LA-803: the first 4000 characters of the artifact were sent verbatim
    to third-party providers.  Obfuscated artifacts embed key material,
    licence blobs, and customer-identifying structure -- exactly what
    the obfuscator exists to protect.  This pass replaces hex strings
    (32+ chars), base64-shaped blobs (40+ chars), PEM blocks, and
    key/token assignments with fixed-width placeholders.  Returns
    (redacted_source, redaction_count).
    """
    count = 0

    def _sub(pattern, repl, text, flags=0):
        nonlocal count
        text, n = re.subn(pattern, repl, text, flags=flags)
        count += n
        return text

    out = source
    # PEM blocks
    out = _sub(r"-----BEGIN [A-Z ]+-----.*?-----END [A-Z ]+-----",
               "<REDACTED_PEM>", out, flags=re.DOTALL)
    # long hex strings (key material, digests-as-secrets)
    out = _sub(r"\b[0-9a-fA-F]{32,}\b",
               lambda_repl_hex, out)
    # long base64-shaped blobs
    out = _sub(r"[A-Za-z0-9+/]{40,}={0,2}", "<REDACTED_B64>", out)
    # key/token/secret/password assignments
    out = _sub(
        r"(?i)(key|token|secret|password|passwd|seed)(\w*)\s*[:=]\s*[\x27\x22][^\x27\x22]+[\x27\x22]",
        r"\1\2=<REDACTED_SECRET>", out)
    return out, count


def lambda_repl_hex(m):  # module-level so the closure above stays simple
    return "<REDACTED_HEX%d>" % (len(m.group(0)),)


def _try_openai(source_excerpt, api_key):
    """(measurement, None) on success, (None, error_detail) when the call was
    attempted and failed, (None, None) when the openai SDK is not installed."""
    try:
        import openai
    except ImportError:
        return None, None
    try:
        # Bounded wait (2026-12-07): the SDK defaults -- a 600s total
        # timeout and two retries -- stalled builds for minutes on hosts
        # whose network blackholes provider traffic, because every attempt
        # burns the full TCP connect timeout before failing. A measurement
        # that cannot complete promptly is unavailable; the lane reports
        # exactly that downstream, so nothing is lost by failing fast.
        import httpx as _httpx
        client = openai.OpenAI(
            api_key=api_key,
            timeout=_httpx.Timeout(20.0, connect=5.0),
            max_retries=0,
        )
        resp = client.chat.completions.create(
            model="gpt-4",
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a deobfuscation analyst. Analyze the following obfuscated code. "
                        "Identify the original algorithm, recover the intent, and suggest deobfuscation strategies. "
                        "Respond in JSON with keys: intent_recovered (bool), confidence_level (0-1), "
                        "original_algorithm_guessed (str), deobfuscation_suggestions (list of str)."
                    ),
                },
                {"role": "user", "content": f"Obfuscated code:\n```python\n{source_excerpt[:4000]}\n```"},
            ],
            temperature=0.1,
            max_tokens=500,
        )
        content = resp.choices[0].message.content
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0)), None
        # LA-804: an unparseable response is INVALID evidence, not
        # resistance evidence -- returning intent_recovered=False with
        # confidence 0.0 let downstream scoring read a malformed answer
        # as "the LLM failed to break the obfuscation", i.e. strong
        # protection.  Same invalid-evidence rule as the benchmark
        # methodology: malformed is measurement failure, not success.
        return None, "malformed_response: no JSON object in provider output"
    except Exception as e:
        log.warning(f"OpenAI API call failed: {e}")
        return None, f"openai: {e}"


def _try_anthropic(source_excerpt, api_key):
    """(measurement, None) on success, (None, error_detail) when the call was
    attempted and failed, (None, None) when the anthropic SDK is not installed."""
    try:
        import anthropic
    except ImportError:
        return None, None
    try:
        import httpx as _httpx
        client = anthropic.Anthropic(
            api_key=api_key,
            timeout=_httpx.Timeout(20.0, connect=5.0),
            max_retries=0,
        )
        resp = client.messages.create(
            model="claude-3-opus-20240229",
            max_tokens=500,
            system="You are a deobfuscation analyst. Respond in JSON with keys: intent_recovered, confidence_level, original_algorithm_guessed, deobfuscation_suggestions.",
            messages=[{"role": "user", "content": f"Analyze this obfuscated code:\n```python\n{source_excerpt[:4000]}\n```"}],
        )
        content = resp.content[0].text
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0)), None
        # LA-804: an unparseable response is INVALID evidence, not
        # resistance evidence -- returning intent_recovered=False with
        # confidence 0.0 let downstream scoring read a malformed answer
        # as "the LLM failed to break the obfuscation", i.e. strong
        # protection.  Same invalid-evidence rule as the benchmark
        # methodology: malformed is measurement failure, not success.
        return None, "malformed_response: no JSON object in provider output"
    except Exception as e:
        log.warning(f"Anthropic API call failed: {e}")
        return None, f"anthropic: {e}"


def _try_deepseek(source_excerpt, api_key):
    """(measurement, None) on success, (None, error_detail) when the call was
    attempted and failed, (None, None) when httpx is not installed."""
    try:
        import httpx
    except ImportError:
        return None, None
    try:
        resp = httpx.post(
            "https://api.deepseek.com/v1/chat/completions",
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            json={
                "model": "deepseek-chat",
                "messages": [
                    {"role": "system", "content": "You are a deobfuscation analyst. Respond in JSON with keys: intent_recovered, confidence_level, original_algorithm_guessed, deobfuscation_suggestions."},
                    {"role": "user", "content": f"Analyze this obfuscated code:\n```python\n{source_excerpt[:4000]}\n```"},
                ],
                "temperature": 0.1,
                "max_tokens": 500,
            },
            timeout=httpx.Timeout(20.0, connect=5.0),
        )
        resp.raise_for_status()
        data = resp.json()
        content = data["choices"][0]["message"]["content"]
        json_match = re.search(r"\{.*\}", content, re.DOTALL)
        if json_match:
            return json.loads(json_match.group(0)), None
        # LA-804: an unparseable response is INVALID evidence, not
        # resistance evidence -- returning intent_recovered=False with
        # confidence 0.0 let downstream scoring read a malformed answer
        # as "the LLM failed to break the obfuscation", i.e. strong
        # protection.  Same invalid-evidence rule as the benchmark
        # methodology: malformed is measurement failure, not success.
        return None, "malformed_response: no JSON object in provider output"
    except Exception as e:
        log.warning(f"DeepSeek API call failed: {e}")
        return None, f"deepseek: {e}"


def run_llm_attack(source_path, output_dir):
    start = time.time()

    result = {
        "intent_recovered": False,
        "confidence_level": 0.0,
        "original_algorithm_guessed": "unknown",
        "deobfuscation_suggestions": [],
        "provider_used": None,
        "analysis_time_ms": 0.0,
        "attack": "llm",
        "status": "completed",
        "error": None,
    }

    try:
        with open(source_path, "r") as f:
            source = f.read()
    except Exception as e:
        result["error"] = f"Cannot read source: {e}"
        result["status"] = "failed"
        result["analysis_time_ms"] = (time.time() - start) * 1000
        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, "llm_results.json")
        with open(out_path, "w") as f:
            json.dump(result, f, indent=2, default=str)
        return result

    # LA-803: redact before anything leaves the machine; the excerpt is
    # what third-party providers see, and the artifact is exactly the
    # object whose secrets must not leak.  The redaction count is
    # evidence the pass ran -- a zero count on a real artifact is
    # suspicious enough to note in the output.
    redacted_source, redaction_count = _redact_secret_material(source)
    excerpt = redacted_source[:4000]

    openai_key = os.environ.get("OPENAI_API_KEY")
    anthropic_key = os.environ.get("ANTHROPIC_API_KEY")
    deepseek_key = os.environ.get("DEEPSEEK_API_KEY")

    if not (openai_key or anthropic_key or deepseek_key):
        # No provider credentials at all: the lane cannot measure anything.
        # Report unavailability honestly — never fabricate a measurement.
        result = unavailable_result(
            "llm", REASON_TOOL_MISSING,
            "no LLM provider credentials configured "
            "(OPENAI_API_KEY, ANTHROPIC_API_KEY, DEEPSEEK_API_KEY)",
            analysis_time_ms=(time.time() - start) * 1000,
        )
        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, "llm_results.json")
        with open(out_path, "w") as f:
            json.dump(result, f, indent=2, default=str)
        return result

    response_data = None
    attempt_errors = []

    if openai_key:
        response_data, err = _try_openai(excerpt, openai_key)
        if response_data:
            result["provider_used"] = "openai"
        elif err:
            attempt_errors.append(err)
    if response_data is None and anthropic_key:
        response_data, err = _try_anthropic(excerpt, anthropic_key)
        if response_data:
            result["provider_used"] = "anthropic"
        elif err:
            attempt_errors.append(err)
    if response_data is None and deepseek_key:
        response_data, err = _try_deepseek(excerpt, deepseek_key)
        if response_data:
            result["provider_used"] = "deepseek"
        elif err:
            attempt_errors.append(err)

    if response_data:
        # LA-804: provider response fields were trusted without type or
        # range validation -- confidence_level 999 or intent_recovered
        # "yes" passed straight into security scoring.  Fields are now
        # validated: wrong types or out-of-range values invalidate the
        # measurement (measurement failure, honest unavailability) --
        # they are never silently clamped into evidence.
        validation_errors = []
        intent = response_data.get("intent_recovered", False)
        if not isinstance(intent, bool):
            validation_errors.append(f"intent_recovered type {type(intent).__name__}")
        confidence = response_data.get("confidence_level", 0.0)
        if not isinstance(confidence, (int, float)) or isinstance(confidence, bool):
            validation_errors.append(f"confidence_level type {type(confidence).__name__}")
        elif not (0.0 <= confidence <= 1.0):
            validation_errors.append(f"confidence_level {confidence} outside [0,1]")
        algorithm = response_data.get("original_algorithm_guessed", "unknown")
        if not isinstance(algorithm, str):
            validation_errors.append("original_algorithm_guessed not a string")
        suggestions = response_data.get("deobfuscation_suggestions", [])
        if not isinstance(suggestions, list) or not all(isinstance(s, str) for s in suggestions):
            validation_errors.append("deobfuscation_suggestions not a list of strings")

        if validation_errors:
            response_data = None
            attempt_errors.append(
                "malformed_response: invalid measurement fields ("
                + "; ".join(validation_errors)[:200] + ")"
            )

    if response_data:
        result["intent_recovered"] = intent
        result["confidence_level"] = float(confidence)
        result["original_algorithm_guessed"] = algorithm
        result["deobfuscation_suggestions"] = suggestions
        result["measurement_validated"] = True
        result["analysis_time_ms"] = (time.time() - start) * 1000

        os.makedirs(output_dir, exist_ok=True)
        out_path = os.path.join(output_dir, "llm_results.json")
        with open(out_path, "w") as f:
            json.dump(result, f, indent=2, default=str)
        return result

    # No provider produced a measurement. This lane has no evidence:
    # report unavailability honestly. The previous behaviour filled in a
    # static AST walk of the source (function names, a fixed confidence of
    # 0.1) and reported status "completed" — a fabricated measurement that
    # entered the combined security score as if an LLM had actually
    # analysed the artifact. Unavailable is reported, never zero-filled
    # as if measured.
    if attempt_errors:
        detail = ("all configured LLM providers failed: "
                  + "; ".join(attempt_errors)[:400])
    else:
        detail = ("no LLM provider SDK importable "
                  "(openai/anthropic/httpx packages missing)")
    result = unavailable_result(
        "llm", REASON_NETWORK_UNREACHABLE if attempt_errors else REASON_TOOL_MISSING,
        detail,
        analysis_time_ms=(time.time() - start) * 1000,
    )
    os.makedirs(output_dir, exist_ok=True)
    out_path = os.path.join(output_dir, "llm_results.json")
    with open(out_path, "w") as f:
        json.dump(result, f, indent=2, default=str)
    return result
