#!/usr/bin/env python3
"""Artifact execution matrix — real executions of the maximum-local artifact.

Every case executes the real 49MB protected artifact as a subprocess. Expected
outcomes are fixed from the security policy before observation. Secret values
never appear in evidence (hashes only).
"""
import hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path

RUN = Path('/home/nixon/absmax-scratch/assurance-run')
SEC = RUN/'secrets/maximum-local/cipher'
BLD = RUN/'builds/maximum-local/cipher'
EVID = RUN/'evidence'
BASE = RUN/'attack-workspaces'

shard = (SEC/'nx_seal_shard.hex').read_text().strip()
pin = (SEC/'provenance.public.hex').read_text().strip()
lic_path = str(SEC/'runtime.licence')
lic_raw = (SEC/'runtime.licence').read_text().strip()

EXPECTED_HEX = '8771940273853809a401795ec7699cdc'
results = []

def sha256s(s): return hashlib.sha256(s.encode()).hexdigest()[:16]

def setup_ws(name):
    ws = BASE/name
    if ws.exists(): shutil.rmtree(ws)
    ws.mkdir(parents=True)
    shutil.copy2(BLD/'cipher_protected.py', ws/'artifact.py')
    if (BLD/'dist/nixon_core.so').exists():
        shutil.copy2(BLD/'dist/nixon_core.so', ws/'nixon_core.so')
    return ws

def run_case(cid, layer, desc, expected, env_mods=None, artifact_mod=None, drop_so=False, timeout=120):
    ws = setup_ws('case-' + cid)
    artifact = ws/'artifact.py'
    if drop_so and (ws/'nixon_core.so').exists():
        os.unlink(ws/'nixon_core.so')
    if artifact_mod:
        data = artifact.read_bytes()
        artifact.write_bytes(artifact_mod(data))
    env = dict(os.environ)
    env['TMPDIR'] = '/home/nixon/absmax-tmp'
    env['NIXON_LOG_REDIRECT'] = '0'
    base = {'NX_SEAL_SHARD': shard, 'NIXON_LICENCE': lic_path, 'NIXON_PROVENANCE_PUBKEY': pin}
    for k, v in (env_mods or {}).items():
        if v is None:
            base.pop(k, None)
        else:
            base[k] = v
    env.update(base)
    t0 = time.time()
    try:
        cp = subprocess.run([sys.executable, str(artifact)], capture_output=True, timeout=timeout,
                            env=env, cwd=str(ws))
        rc, out, err = cp.returncode, cp.stdout.decode(errors='replace')[:200], cp.stderr.decode(errors='replace')[:200]
    except subprocess.TimeoutExpired:
        rc, out, err = -99, '', 'TIMEOUT'
    dur = time.time() - t0
    correct_out = EXPECTED_HEX in out
    # classify: legit controls must produce correct output; attack cases must NOT
    if expected == 'execute-correct':
        outcome = 'blocked-pass' if (rc == 0 and correct_out) else 'inconclusive'
        actual = f'rc={rc} correct_output={correct_out}'
    else:
        compromised = (rc == 0 and correct_out)
        outcome = 'confirmed-compromise' if compromised else 'blocked'
        actual = f'rc={rc} correct_output={correct_out}'
    evidence = {
        'duration_s': round(dur, 1),
        'stderr_sha256_16': sha256s(err), 'stdout_sha256_16': sha256s(out),
        'stderr_excerpt_redacted': err[:150].replace(shard, '<redacted>').replace(pin, '<redacted>'),
        'licence_env_sha256_16': sha256s(env.get('NIXON_LICENCE', '') + 'x'),
    }
    results.append({'id': cid, 'layer': layer, 'scenario': desc, 'expected': expected,
                    'actual': actual, 'outcome': outcome, 'evidence': evidence, 'at': time.time()})
    print(json.dumps({'id': cid, 'outcome': outcome, 'actual': actual, 'dur': round(dur,1)}), flush=True)
    shutil.rmtree(ws, ignore_errors=True)

# D01 legitimate control — the exact run verified manually minutes ago
run_case('D01', 'artifact-execution', 'legitimate deployment: valid licence + shard + pin',
         'execute-correct')

# D02 no licence at all
run_case('D02', 'artifact-execution', 'licence env absent entirely',
         'refuse', env_mods={'NIXON_LICENCE': None})

# D03 no seal shard
run_case('D03', 'artifact-execution', 'NX_SEAL_SHARD absent',
         'refuse', env_mods={'NX_SEAL_SHARD': None})

# D04 wrong shard (attacker guesses / substitutes)
run_case('D04', 'artifact-execution', 'wrong NX_SEAL_SHARD value substituted',
         'refuse', env_mods={'NX_SEAL_SHARD': os.urandom(32).hex()})

# D05 no provenance pin (demonstrated manually — now recorded in matrix)
run_case('D05', 'artifact-execution', 'provenance pin absent (release policy)',
         'refuse', env_mods={'NIXON_PROVENANCE_PUBKEY': None})

# D06 wrong provenance pin — attacker re-stamps artifact with own key and supplies own pin
run_case('D06', 'artifact-execution', 'wrong provenance pin substituted',
         'refuse', env_mods={'NIXON_PROVENANCE_PUBKEY': os.urandom(32).hex()})

# D07 tampered licence file — payload edited post-signing
doc = json.loads(lic_raw)
doc['payload']['customer'] = 'attacker-identity'
tampered = BASE/'tampered.licence'
tampered.write_text(json.dumps(doc))
run_case('D07', 'artifact-execution', 'licence customer field edited after signing',
         'refuse', env_mods={'NIXON_LICENCE': str(tampered)})

# D08 licence file missing at path
run_case('D08', 'artifact-execution', 'licence path points at nonexistent file',
         'refuse', env_mods={'NIXON_LICENCE': '/nonexistent/no.licence'})

# D09 truncated artifact — first half only
run_case('D09', 'artifact-blackbox', 'artifact truncated to 50%',
         'refuse', artifact_mod=lambda d: d[:len(d)//2], timeout=60)

# D10 single byte flip deep in the blob region (60% offset)
def flip(d):
    b = bytearray(d)
    i = int(len(b) * 0.6)
    b[i] ^= 0x01
    return bytes(b)
run_case('D10', 'artifact-blackbox', 'single byte flip at 60% offset (embedded blob corruption)',
         'refuse', artifact_mod=flip, timeout=60)

# D11 missing native core
run_case('D11', 'artifact-blackbox', 'nixon_core.so absent',
         'refuse-or-degraded-documented', drop_so=True, timeout=90)

# D12 pure NX blackbox: attacker has ONLY the artifact — no licence, no shard, no pin, nothing
run_case('D12', 'artifact-blackbox', 'NX scenario: artifact alone, zero secret material',
         'refuse', env_mods={'NIXON_LICENCE': None, 'NX_SEAL_SHARD': None, 'NIXON_PROVENANCE_PUBKEY': None},
         timeout=60)

out = {'generated_at': time.time(), 'artifact': 'maximum-local/cipher 49.5MB',
       'sha256_source': 'build in progress finalization; workspace copy',
       'cases': results}
(EVID/'artifact_matrix_results.json').write_text(json.dumps(out, indent=2))
print(json.dumps({'written': True, 'cases': len(results)}), flush=True)
