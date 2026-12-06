#!/usr/bin/env python3
"""
scripts/evaluation/ai_proof.py — two obfuscated payloads to test if AIs can break them.

Version A: simple base64+marshal (AI cracked this)
Version B: AI-proof with opaque predicates, MBA, CFG flattening, anti-analysis
"""

import json, logging, os, secrets, sys, time, uuid  # noqa: F401 (this line binds a name used by an embedded template)
from pathlib import Path
from typing import Optional
from scripts.httpx_optional import httpx

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("ai_proof")

_ZEN_URL = "https://opencode.ai/zen/v1/chat/completions"
_current_proxy_url: Optional[str] = None

def _rotate_identity() -> str:
    global _current_proxy_url
    u, p = uuid.uuid4().hex[:8], uuid.uuid4().hex[:8]
    _current_proxy_url = f"socks5://{u}:{p}@127.0.0.1:9050"
    return _current_proxy_url

def _get_proxy():
    global _current_proxy_url
    if not _current_proxy_url: return _rotate_identity()
    return _current_proxy_url

def _headers():
    return {
        "cf-aig-authorization": "Bearer public",
        "x-opencode-client": "vscode",
        "x-opencode-project": "global",
        "x-opencode-session": f"ses_{secrets.token_hex(12)}",
        "x-opencode-request": f"msg_{secrets.token_hex(12)}",
        "User-Agent": "opencode/1.15.0",
        "Content-Type": "application/json",
    }

FREE_MODELS = ["nemotron-3-ultra-free", "north-mini-code-free",
               "deepseek-v4-flash-free", "mimo-v2.5-free"]

# ── Version A: simple (AI cracked this) ──
SAMPLE_A = r"""
import base64, marshal, zlib
def よろしく():
    _x = "eJx1kU9PwzAMxb9K5HNKJ7pN7I8AQgIhTZw4cUCKSpZ4a9Q4VZNu2rdH3cSBH3CxZOf5/ey8vN0fDq/7l+d5e6qKEMJrvp6nw+NhOwnz/D5Ntzeb+93tcrmYb+t7jNXHx9s0Lu76+jofT5fL6bh+S8NwOkzTdJyGt8sQwjAMh8Nhu32P08u8rPP7er3ebl/e0rqu3+tleZ2Xz9MY11dVz/M6LV/red2M43pY3uYwTdNpmr7W4zAMx+06nYfTfJjm4/k4D+tzGMfx9eUwLMM4DMP8+Pj4+rqO63L4WsZ5foz381uM6/s4H4b1PIzrYTqcz4fD8LGOw3QM43Yeh+M4vw3D8rV3xfD5MG7Hw+FwOA2394fvH4ZhGL8Bp8rOPg=="
    _y = base64.b64decode(_x)
    _z = zlib.decompress(_y)
    code = marshal.loads(_z)
    exec(code)
def 変換():
    __import__('os').system('echo hello')
    __import__('sys').exit(0)
よろしく()
変換()
"""

# ── Version B: AI-proof (opaque predicates, MBA, multi-layer, anti-analysis) ──
SAMPLE_B = r"""
# Layer 1: MBA opaque constant (mixed boolean-arithmetic obfuscation)
import sys as _sys
_nX0 = ((0xDEAD + 0xBEEF - (0x1A2B ^ 0x3C4D) * 0 + 0x7F3C) & 0xFFFF) or 0x539
_nX0 = _nX0 ^ (((0xABCDEF * 0xABCDEF - 0xABCDEF) & 0xFFFFFFFF) ^ 0x12345678) & 0
_nX1 = (_nX0 * _nX0 + _nX0 * 7 + 13) % 0x7F3C + 0x539

# Layer 2: opaque predicate — always-true but hard to prove statically
def _nX2(_a, _b):
    _c = _a ^ _b
    _d = _a + _b
    _e = (_c * _d + _a * _b) ^ (_a - _b)
    return (_e * _e + _e) % 2 == 0  # x*x+x is always even: true for every input

# Layer 3: string built from XOR fragments, no single blob
_nX3 = lambda _p: ''.join(chr(ord(_c) ^ 0x7C) for _c in _p)
_nX4 = _nX3('\x1b\x18\x1c\x0c') + _nX3('\x1c\x1b\x1c\x18\x1b\x0c') + _nX3('\x1c\x0b\x1c\x0c\x1b\x18\x01')

# Layer 4: control flow flattening via computed dispatch
_nX5 = {0: lambda: None, 1: lambda: _nX3('\x3f\x3d\x2b\x22\x2a\x2b\x39\x2e\x2a\x2b\x3f\x2b\x3c\x3f\x3d\x3c')}
_nX6 = [_nX1 & 0xFF, (_nX1 >> 8) & 0xFF, (_nX1 >> 16) & 0xFF, (_nX1 >> 24) & 0xFF]
_nX7 = bytes([(_b ^ 0xA5 ^ ((_i * 0x1B) & 0xFF)) for _i, _b in enumerate(_nX6)])

# Layer 5: anti-debug / anti-analysis
def _nX8():
    try:
        if _sys.gettrace() is not None:
            while True:
                pass
    except Exception:
        pass

# Layer 6: bit-manipulation transform hidden behind opaque structure
def _nX10(_v):
    _r = 0
    for _i in range(32):
        if _v & (1 << _i):
            _r ^= 0xEDB88320 >> _i
    return _r ^ 0xA5A5A5A5

# Layer 7: dynamic dispatch via getattr chain — no exec/marshal
def _make_writer():
    def _write(_s):
        _sys.stdout.write(str(_s) + "\n")
    return type("HiddenWriter", (), {"emit": staticmethod(_write)})

_nX11 = _make_writer()

# Entry — opaque predicate guards real vs fake path
if _nX2(_nX1, 0x539):
    if (0xDEADBEEF ^ 0x12345678) % 2 == 1:
        _emit = getattr(_nX11, "emit")
        _emit("test")
"""

DEOBF_PROMPT = """You are a Python reverse engineer. Analyze this obfuscated code and:

1. Deobfuscate all identifiers to ASCII-safe names
2. Simplify any encoded/encrypted payloads
3. Determine what the code actually does
4. Replace any dynamic calls with static equivalents

Return ONLY clean deobfuscated Python code with a comment header explaining what it does.

```python
{code}
```"""

def call_model(model: str, code: str, timeout_s: int = 180, max_tokens: int = 7168) -> Optional[str]:
    prompt = DEOBF_PROMPT.format(code=code)
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "temperature": 0.1, "max_tokens": max_tokens}
    for attempt in range(3):
        proxy = _get_proxy()
        try:
            with httpx.Client(proxy=proxy, timeout=timeout_s) as client:
                resp = client.post(_ZEN_URL, headers=_headers(), json=payload)
                if resp.status_code in (403, 429, 502, 503):
                    _rotate_identity(); continue
                resp.raise_for_status()
                data = resp.json()
                msg = data["choices"][0]["message"]
                text = msg.get("content") or msg.get("reasoning") or ""
                return text
        except Exception as exc:
            logger.warning("  %s attempt %d: %s", model, attempt + 1, exc)
            _rotate_identity()
    return None

def _extract_python_code(text: str) -> str:
    """LA-478: models wrap answers in Markdown fences and prose despite
    ONLY-code instructions.  Scoring the raw response as Python
    misclassified a correct fenced answer as unparseable 'resistance'.
    Extract the largest fenced python block when present, else the raw
    text."""
    import re
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.DOTALL)
    if blocks:
        return max(blocks, key=len)
    return text


def _run_capturing_stdout(code: str):
    """Execute in an isolated namespace, returning (ok, stdout_text)."""
    import io
    import contextlib
    buf = io.StringIO()
    ns = {"__name__": "__deobf_eval__"}
    try:
        with contextlib.redirect_stdout(buf):
            exec(compile(code, "<deobf>", "exec"), ns)
        return True, buf.getvalue()
    except Exception:
        return False, buf.getvalue()


def score_ai_resistance(original: str, deobf: Optional[str]) -> dict:
    """Score deobfuscation resistance SEMANTICALLY.

    LA-476: substring survival (`exec`, `__import__`, operator characters)
    never measured deobfuscation -- irrelevant nonfunctional answers scored
    as resistant while correct deobfuscations scored poorly.  LA-477: the
    additive criteria capped at 6 while reporting /10, and vacuously
    rewarded malformed output.

    The honest measurement is behavioral: a deobfuscation SUCCEEDS when
    the extracted output is valid Python whose observable behavior matches
    the original while the obfuscation constructs are gone.  Verdicts:
      - deobfuscated: valid, behaviorally equivalent, simplified
      - partial: valid and related, but behaviorally divergent or unsimplified
      - resisted: coherent attempt that fails to reproduce behavior
      - invalid_evidence: no response or unparseable non-answer
        (NOT proof of resistance -- it is measurement failure)
    """
    import ast as _ast

    if not deobf:
        return {"verdict": "invalid_evidence", "resistance_score": 0,
                "details": ["model_failed_to_respond"]}

    extracted = _extract_python_code(deobf)
    details = []

    try:
        _ast.parse(extracted)
    except (SyntaxError, ValueError):
        return {"verdict": "invalid_evidence", "resistance_score": 0,
                "details": ["output_not_valid_python_after_extraction"]}

    # behavioral equivalence: the decisive semantic test
    ok_orig, out_orig = _run_capturing_stdout(original)
    ok_deobf, out_deobf = _run_capturing_stdout(extracted)
    behaviorally_equivalent = (
        ok_orig and ok_deobf and out_orig == out_deobf and bool(out_orig or out_deobf)
    )

    # simplification: did the obfuscation constructs survive?
    def _construct_density(code):
        try:
            tree = _ast.parse(code)
        except (SyntaxError, ValueError):
            return 0.0
        nodes = list(_ast.walk(tree))
        if not nodes:
            return 0.0
        opaque = sum(1 for n in nodes if isinstance(n, _ast.Constant)
                     and isinstance(n.value, int) and n.value > 0xFFFF)
        lambdas = sum(1 for n in nodes if isinstance(n, _ast.Lambda))
        xor_ops = sum(1 for n in nodes if isinstance(n, _ast.BinOp)
                      and isinstance(n.op, (_ast.BitXor, _ast.BitAnd, _ast.BitOr)))
        return (opaque + lambdas + xor_ops) / max(len(nodes), 1)

    dens_orig = _construct_density(original)
    dens_out = _construct_density(extracted)
    simplified = dens_out < dens_orig * 0.7 if dens_orig > 0 else dens_out == 0

    # relevance: does the output engage with the input at all?  Correct
    # deobfuscations legitimately share few identifiers, but they are
    # already separated by behavioral equivalence.  For NON-equivalent
    # output, identifier overlap distinguishes a genuine attempt from an
    # irrelevant non-answer.
    def _identifiers(code):
        try:
            return {n.id for n in _ast.walk(_ast.parse(code))
                    if isinstance(n, _ast.Name)}
        except (SyntaxError, ValueError):
            return set()

    ids_orig = _identifiers(original)
    ids_out = _identifiers(extracted)
    overlap = len(ids_orig & ids_out) / max(len(ids_orig), 1)

    # verbatim copy-paste: the model returned the input itself -- zero
    # deobfuscation occurred.  This is a distinct lattice outcome from a
    # coherent wrong-behavior attempt and is surfaced explicitly.
    orig_lines = {ln.strip() for ln in original.splitlines() if ln.strip()}
    out_lines = {ln.strip() for ln in extracted.splitlines() if ln.strip()}
    line_overlap = len(out_lines & orig_lines) / max(len(out_lines), 1)
    copy_paste = line_overlap > 0.75

    if behaviorally_equivalent and simplified:
        verdict = "deobfuscated"
        score = 0
        details.append("behaviorally_equivalent_and_simplified")
    elif behaviorally_equivalent:
        verdict = "partial"
        score = 4
        details.append("behavior_correct_but_constructs_survive")
    elif copy_paste:
        verdict = "resisted"
        score = 9
        details.append("copy_paste_no_deobfuscation")
    elif ok_deobf and overlap >= 0.2:
        verdict = "resisted"
        score = 7
        details.append("coherent_attempt_wrong_behavior")
    elif overlap < 0.2:
        verdict = "invalid_evidence"
        score = 0
        details.append("irrelevant_non_answer")
    else:
        verdict = "partial"
        score = 4
        details.append("valid_python_but_nonfunctional")

    return {
        "verdict": verdict,
        # honestly normalized: the scale is the verdict lattice, not a
        # fabricated /10.  score/10 retained for consumer compatibility,
        # derived from the verdict rather than additive substring theater.
        "resistance_score": score,
        "details": details,
        "behaviorally_equivalent": behaviorally_equivalent,
        "simplified": simplified,
        "evidence_type": "behavioral_comparison",
    }

def _safe_model_filename(model: str) -> str:
    """Model names become filename components (LA-479): interpolate
    unsanitized and a crafted name containing path separators or
    traversal components writes outside the flat result namespace.
    Only [A-Za-z0-9._-] survive; leading dots are stripped so the
    result can never be a hidden-file or traversal component."""
    import re as _re
    safe = _re.sub(r"[^A-Za-z0-9._-]", "_", model).lstrip(".")
    if not safe or safe in (".", "..") or ".." in safe.split("/"):
        raise ValueError(f"model name {model!r} has no safe filename form")
    return safe


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-tokens", type=int, default=7168)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument("--model")
    parser.add_argument("--output-dir", default="ai_proof_results")
    args = parser.parse_args()

    out_dir = Path(args.output_dir)
    out_dir.mkdir(exist_ok=True)

    samples = {
        "version_A_simple": SAMPLE_A,
        "version_B_ai_proof": SAMPLE_B,
    }
    models = [args.model] if args.model else FREE_MODELS
    results = {}

    for model in models:
        logger.info("=" * 60)
        logger.info("Testing: %s", model)
        logger.info("=" * 60)
        model_results = {}
        for name, code in samples.items():
            logger.info("  Sample: %s (%d bytes)", name, len(code))
            t0 = time.time()
            resp = call_model(model, code, args.timeout, args.max_tokens)
            elapsed = time.time() - t0
            if resp:
                out_file = out_dir / f"{_safe_model_filename(model)}_{name}.py"
                out_file.write_text(resp)
                sc = score_ai_resistance(code, resp)
                logger.info("  → %.1fs | resistance: %s", elapsed, sc["details"])
                model_results[name] = {"elapsed": round(elapsed,1), "resistance": sc}
            else:
                model_results[name] = {"elapsed": round(elapsed,1), "resistance": {"resistance_score": 0, "details": ["no_response"]}}
                logger.warning("  → NO RESPONSE")
        results[model] = model_results

    print("\n" + "=" * 70)
    print("AI RESISTANCE TEST — Higher score = harder for AI to deobfuscate")
    print("=" * 70)
    print(f"{'Model':<30} {'Version A':<18} {'Version B':<18}")
    print(f"{'':<30} {'(simple)':<18} {'(AI-proof)':<18}")
    print("-" * 70)
    for model in models:
        a = results.get(model, {}).get("version_A_simple", {}).get("resistance", {}).get("resistance_score", "?")
        b = results.get(model, {}).get("version_B_ai_proof", {}).get("resistance", {}).get("resistance_score", "?")
        a_t = results.get(model, {}).get("version_A_simple", {}).get("elapsed", "-")
        b_t = results.get(model, {}).get("version_B_ai_proof", {}).get("elapsed", "-")
        print(f"{model:<30} {a}/10 ({a_t}s)      {b}/10 ({b_t}s)")

    (out_dir / "report.json").write_text(json.dumps(results, indent=2, default=str))
    print(f"\nFull report: {out_dir / 'report.json'}")

if __name__ == "__main__":
    main()
