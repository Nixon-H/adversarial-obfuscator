"""LA-141/LA-208/LA-210 regression pins."""
import ast
import inspect

from obfuscator.llm_fingerprint import LLMFingerprinter
import obfuscator.cloudflare_remote as cr


# ---------- LA-141 ----------

def test_keyed_fingerprint_roundtrips_and_is_isolated():
    fk = LLMFingerprinter(seed=1, secret=b"test-deployment-key")
    out = fk.embed_fingerprint(ast.parse("x = 1"), "claude")
    code = ast.unparse(out)
    assert fk.detect_fingerprint(code) == "claude"
    # the public detector cannot see deployment-keyed marks
    pub = LLMFingerprinter(seed=1)
    assert pub.detect_fingerprint(code) == "unknown"


def test_attribution_basis_is_declared():
    assert LLMFingerprinter().attribution_basis == "public-constant-unverifiable"
    assert LLMFingerprinter(secret=b"k").attribution_basis == "deployment-keyed-watermark"


def test_legacy_constants_still_detected_unkeyed():
    fp = LLMFingerprinter(seed=3)
    out = fp.embed_fingerprint(ast.parse("x = 1"), "gpt")
    assert fp.detect_fingerprint(ast.unparse(out)) == "gpt"


# ---------- LA-208 ----------

def test_finish_totp_success_accepts_attempt_minute():
    # the registry lives in the embedded worker source text
    src = inspect.getsource(cr)
    assert "async def finish_totp_success(self, customer, now, attempt_minute=None)" in src, (
        "minute-pinning parameter missing from the durable object")


def test_caller_captures_minute_before_attempt():
    src = inspect.getsource(cr)
    begin = src.index("attempt_minute = int(float(now) // 60) * 60")
    finish = src.index("finish_totp_success(\n                        customer, now, attempt_minute)")
    assert begin < finish, "minute not captured before the attempt flow"


# ---------- LA-210 ----------

def test_no_silent_first_enrolment_fallback():
    src = inspect.getsource(cr)
    assert "chosen = valid[0]" not in src, (
        "silent first-enrolment selection is back")
    assert "distinctCustomers" in src and "activate(r)" in src, (
        "explicit customer picker missing")


def test_picker_requires_explicit_choice_when_ambiguous():
    src = inspect.getsource(cr)
    assert "multiple customers" in src, (
        "no user-facing ambiguity prompt for multi-customer devices")
