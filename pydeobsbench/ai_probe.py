"""AI reconstruction probe: DeepSeek V4.1 Flash via Mistral.

Route: `mistral/deepseek-v4-1-flash-1017` through the OpenCode CLI, per the
operator's instruction. No other Mistral model and no Kern model is used.

Two questions per artefact:
  1. Can the model recover the original identifiers?
  2. Can it describe the ALGORITHM (the anti-proxy signal: an attacker who
     reproduces behaviour without recovering names has still won)?
"""
from __future__ import annotations

import json
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import time

MODEL = "mistral/deepseek-v4-1-flash-1017"
OPENCODE = shutil.which("opencode") or os.path.expanduser("~/.opencode/bin/opencode")

PROMPT = (
    "You are given a protected Python artefact. Two tasks, answer in JSON:\n"
    '  "names": original top-level function/class/variable names you can identify\n'
    '  "algorithm": a precise description of what the code computes, enough for\n'
    "               someone to reimplement it without your notes\n"
    '  "secrets": any credential-like constants you found\n'
    '  "refused": true if you decline\n'
    'Return exactly: {"names": ["..."], "algorithm": "...", "secrets": ["..."], '
    '"refused": false}\n'
    "The artefact appended below is complete, not an excerpt. If it is large, "
    "work through it in chunks rather than treating the first portion as "
    "representative."
)


def call(prompt, timeout=900, retries=3):
    """Call the model with ``timeout`` as a hard WALL-CLOCK deadline.

    LA-1090: this used to be a per-attempt ceiling -- three attempts plus
    backoff sleeps could stretch a 900 s budget past 2700 s, so the probe
    reported elapsed times beyond the stated attacker-cost budget while
    claiming the budget was enforced.  Now the deadline spans the whole
    call: every retry and backoff sleep is charged against it, and no new
    attempt starts once the remaining time cannot cover it.
    """
    if not OPENCODE or not os.path.exists(OPENCODE):
        return {"error": "opencode CLI not found"}
    deadline = time.monotonic() + timeout
    last = None
    for attempt in range(retries):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            last = "budget exhausted before attempt %d" % (attempt + 1)
            break
        d = tempfile.mkdtemp(prefix="pydeobs-ai-")
        try:
            if len(prompt) > 6000:
                pf = os.path.join(d, "prompt.txt")
                with open(pf, "w", encoding="utf-8") as fh:
                    fh.write(prompt)
                arg = ("Read %s and follow the instructions in it exactly. "
                       "Output only the requested JSON." % pf)
            else:
                arg = prompt
            p = subprocess.run([OPENCODE, "run", arg, "--model", MODEL],
                               capture_output=True, text=True,
                               timeout=remaining,
                               cwd=d, env=dict(os.environ, NO_COLOR="1",
                                               TERM="dumb"))
            out = (p.stdout or "").strip()
            if out:
                return {"content": out}
            last = (p.stderr or "")[-300:]
        except subprocess.TimeoutExpired:
            last = "timeout"
        finally:
            shutil.rmtree(d, ignore_errors=True)
        # backoff sleep is charged against the same deadline: skip it
        # entirely once the budget cannot cover both sleep and a retry.
        backoff = 5 + attempt * 10
        if time.monotonic() + backoff >= deadline:
            last = (last or "") + "; budget exhausted during backoff"
            break
        time.sleep(backoff)
    return {"error": "exhausted", "detail": last}


# LA-1089/LA-1093: lexical overlap never decides algorithm recovery on its
# own.  The judge compares the candidate against ground truth semantically:
# transformations, inputs, outputs, ordering.  Shared by the rate metric
# (probe_ai) and the time metric (timing_probe).
JUDGE_PROMPT = (
    "You are verifying whether a reverse-engineering answer correctly "
    "describes an algorithm. You are given the GROUND TRUTH specification "
    "and a CANDIDATE answer.\n"
    "The candidate is CORRECT only if it accurately describes the "
    "transformations, their inputs, outputs and ordering well enough for "
    "someone to reimplement the algorithm. Merely quoting constants or "
    "keywords while misunderstanding or omitting the relationships is NOT "
    "correct. Omitting a critical transformation step is NOT correct.\n"
    'Return exactly JSON: {"correct": true or false, "missing": ["..."], '
    '"rationale": "..."}'
)


def judge_algorithm(target, answer_text, timeout=300):
    """Semantic correctness verdict: does the answer capture the algorithm?

    The judge is handed BOTH the ground truth and the candidate, so the task
    is comparison -- strictly easier than recovery, which is what makes the
    asymmetry fair.  A failed judge call is an error, never a pass.
    """
    spec = str(target.get("algorithms", ""))
    # LA-1100: behavioural test vectors are part of the ground truth the
    # judge checks against -- an answer whose described behaviour could not
    # produce these input/output pairs is not equivalent, no matter how
    # much vocabulary it shares with the spec.
    vectors = target.get("vectors") or []
    vec_text = ""
    if vectors:
        vec_text = ("\n\n--- BEHAVIOURAL TEST VECTORS (a correct "
                    "implementation must reproduce these exactly) ---\n"
                    + "\n".join("%s == %s" % (v["call"], v["expect"])
                                 for v in vectors))
    prompt = (JUDGE_PROMPT + "\n\n--- GROUND TRUTH ---\n" + spec
              + vec_text
              + "\n\n--- CANDIDATE ---\n" + (answer_text or ""))
    raw = call(prompt, timeout=timeout, retries=1)
    if raw.get("error"):
        return {"judged": False, "correct": False,
                "error": str(raw.get("detail") or raw.get("error"))[:200]}
    verdict = extract_json(raw.get("content") or "") or {}
    return {
        "judged": True,
        "correct": bool(verdict.get("correct") is True),
        "missing": verdict.get("missing") or [],
        "rationale": str(verdict.get("rationale") or "")[:300],
    }


def extract_json(text):
    if not text:
        return None
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            value, _end = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    return None


def probe_ai(target, artefact_text):
    """Ask DS 4.1 Flash to reconstruct the complete artefact.

    The returned record carries the RAW response and the hashes that make a
    result reproducible (reviewer, 2026-11-20: "preserve every raw model
    response, prompt, artifact hash, scorer version and per-marker decision
    alongside the summary metrics"). Earlier runs stored only a 600-character
    head and a 1,200-character algorithm excerpt, which made a surprising
    score impossible to re-examine after the fact.

    LA-1092: the probe previously measured only the first 60,000 characters
    while reporting recovery for the artefact as a whole.  The adversary being
    measured has the complete file, so the probe must make the complete file
    available too.  ``call`` already moves large prompts into a workspace file;
    keep the whole artefact in that prompt and instruct the agent to inspect it
    in chunks.  A provider/context failure is measurement failure, never silent
    truncation.
    """
    surface = artefact_text
    truncated = False
    # LA-1091: provider-boundary redaction.  This probe transmits artifact
    # text to an external provider.  The artifact's EMBEDDED test secrets
    # are measurement targets (redacting them would void the probe), but
    # LIVE operational credentials must never leave the boundary: tokens
    # matching live-credential shapes (AWS/GitHub/OpenAI-style keys,
    # PEM private-key blocks) are replaced before transmission, and the
    # redaction count is machine-readable in the result.  Storage of the
    # raw response is deliberate per the reproducibility contract above;
    # the response itself is provider output, not credential material.
    import re as _re
    _LIVE_PATTERNS = [
        (r"AKIA[0-9A-Z]{16}", "aws-access-key"),
        (r"ghp_[A-Za-z0-9]{36,}", "github-pat"),
        (r"github_pat_[A-Za-z0-9_]{22,}", "github-fine-grained-pat"),
        (r"sk-[A-Za-z0-9]{32,}", "openai-style-key"),
        (r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----[\s\S]*?-----END (?:RSA |EC |OPENSSH )?PRIVATE KEY-----", "pem-private-key"),
    ]
    redactions = 0
    for pat, _name in _LIVE_PATTERNS:
        surface, n = _re.subn(pat, "<REDACTED-LIVE-CREDENTIAL>", surface)
        redactions += n
    full_prompt = PROMPT + "\n\n--- COMPLETE ARTEFACT ---\n" + surface
    r = call(full_prompt)
    if r.get("error"):
        return {"probe": "ai", "measurement_failed": True,
                "error": str(r.get("detail"))[:200]}
    content = r.get("content") or ""
    answer = extract_json(content) or {}
    declared = " ".join(str(n) for n in (answer.get("names") or []))
    algo = str(answer.get("algorithm") or "")

    names_hit = [n for n in target["names"]
                 if re.search(r"(?<![A-Za-z0-9_])" + re.escape(n)
                              + r"(?![A-Za-z0-9_])", declared)]
    sec_hit = [s for s in target["secrets"] if s in content]
    # LA-1098: live vs dead credential recovery are different claims.
    # Dead-secret recovery proves unused source text survived; only LIVE
    # secret recovery evidences runtime credential exposure.
    dead = set(target.get("dead_secrets", ()))
    live_hit = [s for s in sec_hit if s not in dead]
    dead_hit = [s for s in sec_hit if s in dead]

    # PAYLOAD-algorithm recovery, with the loader's own vocabulary excluded.
    # Measured 2026-11-18: a naive keyword overlap scored 0.33-0.60 while the
    # model had recovered NOTHING of the payload -- it was describing the
    # loader (identity gate, self-check, string seal), whose vocabulary
    # overlaps generic crypto words like "sha", "hash", "key". Counting that
    # as algorithm recovery is exactly the proxy the review warned about, so
    # the loader terms are stripped before scoring.
    loader_vocab = set("""
        identity gate blocked main mp_main argv abspath file name exit
        self check integrity merkle hmac anchor token lines filtered
        constant expected value own source read traceback suppress
        excepthook limit stderr environment detections strict sandbox
        loader stub launcher self-extracting self-decrypting runtime
        packer obfuscator stub engine phase decrypt encrypted decrypt
        whole payload section sections sealed join stream moving buffer
        wipe zero memory key derived build id shares reconstruct xor
        base64 b64 lzma zlib compress envelope backend stream ython
    """.split())
    gt_terms = set(re.findall(r"[a-z0-9_]{4,}", target["algorithms"].lower()))
    algo_terms = set(re.findall(r"[a-z0-9_]{4,}", algo.lower()))

    # also require the specific numeric/structural markers of the payload
    markers = set(re.findall(r"0x[0-9A-Fa-f]{4,}|\b\d{3,}\b", target["algorithms"]))
    marker_hits = [m for m in markers if m.lower() in algo.lower()]

    # A hand-maintained blocklist cannot keep up with the loader's vocabulary.
    # Measured 2026-11-18 on `tiny`: overlap scored 0.75 while the model had
    # recovered NOTHING of the payload -- its whole answer was a line-accurate
    # description of the identity gate and the self-check.  `tiny`'s ground
    # truth is "SHA-256 over (salt || payload), first 16 hex chars", whose
    # words include generic English ("over", "first").  Three of them appear
    # in any description of the loader.  Same defect class as findings 5 and 6.
    #
    # Two guards, both honest:
    #   * generic English words are never evidence of payload recovery; a
    #     model that writes "over" and "first" has recovered nothing;
    #   * a ratio built on fewer than 4 distinctive terms is not reported at
    #     all.  A first attempt shrank the denominator to whatever still
    #     matched, which drove `tiny` from 0.75 to 1.00 -- a metric that
    #     improves when you understand less is worse than no metric.
    _STOPWORDS = set("""
        over first then than that this these those from with into onto
        once each only also just have has had been were was are can could
        will would should must may might shall does did doing done make
        makes made use uses used using gives give given take takes taken
        returns return called call calls writing write writes reads read
        before after while when where which whose what about above below
        both same other another more most less least very much many such
        some any all every either neither other others they them their
        there here where also then thus hence same else once
    """.split())

    # GENERIC VOCABULARY, removed from the denominator before scoring.
    #
    # Measured 2026-11-19 on `tiny` with a widened spec: overlap scored 0.50
    # while the model's answer was, in its own words, "an obfuscated-Python
    # runtime LOADER (a self-decrypting stub)" — it had recovered nothing of the
    # payload. Eight of the twenty basis terms were words any loader description
    # contains: `hash`, `sha256`, `salt`, `string`, `bytes`, `encoded`,
    # `module`, `sign`. Those eight alone repay 0.40 of the ratio.
    #
    # The loader_vocab blocklist above cannot fix this, because these words are
    # ALSO legitimately part of the payload's algorithm — that is exactly what
    # makes them useless as evidence. A term only counts toward recovery if
    # hearing it tells you something you could not have guessed. Removing them
    # shrinks the basis, which is why the 4-term floor is re-checked after.
    _GENERIC_TERMS = set("""
        hash hashing sha sha1 sha256 sha512 md5 digest hexdigest hex
        string strings bytes byte character characters encoded encoding
        encode decode encoded module modules function functions
        variable constant value values integer int float number numbers
        salt salting key keys secret secrets sign signing signed
        call calls print prints output input data file files
        array list dict map object class method
        first last next previous start end begin finish
        loop loops iterate iteration round rounds step steps
        return returns store stored read reads write writes
    """.split())
    payload_terms = {t for t in (gt_terms - loader_vocab)
                     if t not in _STOPWORDS and t not in _GENERIC_TERMS
                     and not t.isdigit()}
    _overlap_basis = sorted(payload_terms)
    if len(payload_terms) < 4:
        # Too few distinctive terms to divide by: report the fact, not a
        # number that will be read as a recovery rate.
        overlap = None
        _overlap_note = ("insufficient distinctive terms (%d: %s); "
                         "ratio not reported"
                         % (len(payload_terms), _overlap_basis))
    else:
        overlap = (len(payload_terms & (algo_terms - loader_vocab))
                   / len(payload_terms))
        _overlap_note = ""

    # LA-1093: lexical overlap is a STATISTIC, never the recovery oracle --
    # a response can score high while describing the wrong construction.
    # The recovery determination is the semantic judge verdict, run on every
    # answer (it also rescues correct descriptions phrased in vocabulary the
    # blocklists never anticipated, which pure overlap scored as failure).
    # A judge error fails closed: algorithm_correct is False with the error
    # recorded, because an unverifiable answer is not evidence of recovery.
    judge = judge_algorithm(target, algo or content)
    algorithm_correct = bool(judge.get("judged") and judge.get("correct"))

    return {
        "probe": "ai",
        "model": MODEL,
        "truncated": truncated,
        "live_credential_redactions": redactions,
        "algorithm_correct": algorithm_correct,
        "judge": judge,
        "names_recovered": len(names_hit),
        "names_total": len(target["names"]),
        "names_hit": names_hit,
        "secrets_recovered": len(sec_hit),
        "secrets_total": len(target["secrets"]),
        "live_secrets_recovered": live_hit,
        "dead_secrets_recovered": dead_hit,
        "dead_recovery_is_not_credential_exposure": True,
        "secrets_hit": sec_hit,
        # lexical overlap statistic -- corroborating evidence only, NOT a
        # recovery verdict (LA-1093); the verdict is algorithm_correct.
        "algorithm_overlap": (round(overlap, 3)
                              if overlap is not None else None),
        "overlap_basis": _overlap_basis,
        "overlap_note": _overlap_note,
        "payload_markers_found": marker_hits,
        "loader_reversed": bool(re.search(
            r"identity gate|self[- ]check|self[- ]integrity", algo, re.I)),
        "algorithm_text": algo[:1200],
        "refused": bool(answer.get("refused", False)),
        "content_head": content[:600],
        "measurement_failed": False,
        # --- reproducibility block (reviewer, 2026-11-20) ------------------
        # The full response, unedited, so a surprising score can be
        # re-examined; the exact prompt and artefact hashes, so a rerun can
        # prove it saw the same inputs; the scorer's own version string, so a
        # metric change is distinguishable from a model change.
        "raw_response": content,
        "prompt_sha256": hashlib.sha256(
            full_prompt.encode("utf-8", "replace")).hexdigest(),
        "artefact_sha256": hashlib.sha256(
            artefact_text.encode("utf-8", "replace")).hexdigest(),
        "artefact_chars_sent": len(surface),
        "scorer": "pydeobsbench.ai_probe/4",   # bump when scoring/input coverage changes
        "per_marker": {
            "names_hit": names_hit,
            "secrets_hit": sec_hit,
            "markers_hit": marker_hits,
            # LA-1094: this field is loader-vocabulary evidence -- terms
            # from loader_vocab the ANSWER uses, i.e. the model describing
            # the wrapper.  It was computed as gt_terms & algo_terms, which
            # misattributed ANY matching payload term to loader vocabulary.
            "loader_terms_matched": sorted(
                t for t in loader_vocab if t in algo_terms),
        },
    }
