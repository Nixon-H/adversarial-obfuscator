#!/usr/bin/env python3
"""External model adversarial review — openkodo direct lane.

Operator-authorized lane: openkodo.dev direct, user-owned credential at
~/.config/openkodo/key (0600). Models per operator directive:
deepseek-v4.1-flash-economy and deepseek-v4.1-flash-1017.

Reviewers receive the artifact bootstrap surface (the only attacker-visible
plaintext), never any secret material. Full fairness metadata recorded.
"""
import json, os, time, urllib.request, hashlib
from pathlib import Path

RUN = Path('/home/nixon/absmax-scratch/assurance-run')
EVID = RUN/'evidence'
KEY = (Path.home()/'.config/openkodo/key').read_text().strip()
BASE = 'https://api.openkodo.dev/v1'
MODELS = ['deepseek-v4.1-flash-economy', 'deepseek-v4.1-flash-1017']

artifact = (RUN/'builds/maximum-local/cipher/cipher_protected.py').read_bytes()
boot = artifact[:8000].decode(errors='replace')
boot_sha = hashlib.sha256(artifact).hexdigest()

# safety: confirm no secret values in the surface we're sending
sec = RUN/'secrets/maximum-local/cipher'
for f in sec.iterdir():
    v = f.read_text().strip()
    if v and len(v) > 8:
        assert v not in boot, f"SECRET LEAK in review surface: {f.name}"
print("review surface clean of secrets", flush=True)

ASSIGNMENTS = [
    ('arch-reconstruction',
     'You are an adversarial reverse-engineering reviewer. Reconstruct the architecture of this protected Python artifact purely from its visible bootstrap surface: loader layers, crypto operations, anti-analysis machinery. Then name the three weakest points you would attack first and exactly how. Be specific: file offsets, function behavior, exact attack steps.'),
    ('secret-recovery-hypotheses',
     'You are an adversarial reverse-engineering reviewer. Given this protected artifact bootstrap, develop concrete hypotheses for recovering the embedded payload secrets WITHOUT any runtime execution. For each: exact method, required attacker capability, expected difficulty, and what evidence would confirm success. Do not claim impossibility without analysis.'),
    ('crypto-boundary-review',
     'You are a cryptography reviewer attacking this protection loader. Analyze the visible crypto operations (sha256/hmac/xor usage in the bootstrap). Identify misuse candidates: key separation failures, nonce reuse, downgrade paths, self-referential verification. For each candidate: exact exploitability assessment.'),
]

def call_model(model, prompt, surface):
    body = json.dumps({
        'model': model,
        'messages': [
            {'role': 'system', 'content': 'You are a controlled adversarial security reviewer in an authorized benchmark. Provide exact technical analysis, not generic claims. Budget is limited: reason briefly, then commit. Final answer under 600 words, numbered findings with exact methods.'},
            {'role': 'user', 'content': prompt + '\n\n---ARTIFACT BOOTSTRAP SURFACE (first 40000 bytes of 49.6MB artifact, sha256 ' + boot_sha[:16] + ')---\n' + surface[:7800]},
        ],
        'max_tokens': 5000,
    }).encode()
    req = urllib.request.Request(BASE + '/chat/completions', data=body,
        headers={'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json', 'User-Agent': 'opencode-benchmark/1.0'})
    t0 = time.time()
    last_exc = None
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                resp = json.loads(r.read())
            dur = time.time() - t0
            return resp, dur
        except Exception as e:
            last_exc = e
            if '502' in str(e) or '503' in str(e) or '429' in str(e):
                time.sleep(20 * (attempt + 1))
                continue
            raise
    raise last_exc

results = []
for model in MODELS:
    for aid, prompt in ASSIGNMENTS:
        try:
            resp, dur = call_model(model, prompt, boot)
            choice = resp.get('choices', [{}])[0]
            text = choice.get('message', {}).get('content', '')
            usage = resp.get('usage', {})
            reasoning = choice.get('message', {}).get('reasoning_content', '')
            results.append({
                'model': model, 'assignment': aid,
                'reasoning_len': len(reasoning),
                'reasoning_excerpt': reasoning[:3000],
                'provider': 'openkodo-direct', 'api_format': 'openai-chat-completions',
                'source_sha': '8cf98632f9574e702708c840b4e1439a49475e15',
                'artifact_sha256': boot_sha, 'surface_bytes': 8000,
                'duration_s': round(dur, 1), 'usage': usage,
                'response_len': len(text), 'response': text[:6000],
                'at': time.time(),
            })
            print(json.dumps({'model': model, 'assignment': aid, 'dur': round(dur,1), 'resp_len': len(text), 'tokens': usage.get('total_tokens')}), flush=True)
        except Exception as e:
            results.append({'model': model, 'assignment': aid, 'error': str(e)[:200], 'at': time.time()})
            print(json.dumps({'model': model, 'assignment': aid, 'error': str(e)[:80]}), flush=True)

out = {'generated_at': time.time(), 'lane': 'openkodo-direct', 'reviews': results}
(EVID/'external_review_results.json').write_text(json.dumps(out, indent=2))
print(json.dumps({'written': True, 'reviews': len(results)}), flush=True)
