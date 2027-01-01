#!/usr/bin/env python3
"""Matched unprotected-control lane driver (B08).

Reuses the Campaign G2 harness verbatim for scenario definitions, workspace
provisioning, prompt construction, the benchmark agent scaffold, the two-turn
invocation shape, finalisation materialisation, and oracle validation. Only
the execution transport differs (frozen-protocol §5): bubblewrap filesystem
isolation with direct network, no credentials anywhere, instead of network-
namespace isolation behind redaction proxies (vacuous here because zero
licence-derived or operator secrets exist in any control workspace).

Never prints secret values. Never copies licence/shard/pin material.
"""
import concurrent.futures
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

# --- harness import with control-arm roots configured BEFORE import ---
CONTROL_ROOT = Path('/home/nixon/absmax-bench-g2/control-arm')
os.environ['ABSMAX_RAW_ROOT'] = str(CONTROL_ROOT / 'raw')
os.environ['ABSMAX_BUILD_ROOT'] = str(CONTROL_ROOT / 'builds')
os.environ['ABSMAX_LIVE_WORKSPACE_ROOT'] = str(CONTROL_ROOT / 'workspaces')
os.environ['ABSMAX_OPENCODE_STATE_ROOT'] = str(CONTROL_ROOT / 'state')
os.environ['ABSMAX_SANDBOX_ENDPOINT_ROOT'] = str(CONTROL_ROOT / 'endpoints')
os.environ['ABSMAX_SECRETS_ROOT'] = str(CONTROL_ROOT / 'no-secrets-exist-in-control')
os.environ.setdefault('ABSMAX_PRIVATE_ORACLE', '/home/nixon/absmax-bench-g2/private-oracle/cipher-target.json')

REBENCH_TOOLS = Path('/home/nixon/absmax-tmp/remediate-wt/re-bench/tools')
sys.path.insert(0, str(REBENCH_TOOLS))
import ai_bench as H  # noqa: E402

VARIANT = 'unprotected-control'
ARTIFACT = CONTROL_ROOT / 'raw/builds/unprotected-control/cipher/artifact.py'
RESULTS = CONTROL_ROOT / 'results'
RESULTS.mkdir(parents=True, exist_ok=True)

lock = threading.Lock()


def artifact_sha():
    return hashlib.sha256(ARTIFACT.read_bytes()).hexdigest()


def write_bwrap_config(state):
    """Minimal credential-free opencode config carrying only the benchmark agent.

    The provider block mirrors the protected-arm harness verbatim: lanes reach
    the credential-isolated TokenHarbor unix-socket proxy through the
    in-sandbox loopback bridge on 127.0.0.1:8976; no credential material
    exists inside the sandbox.
    """
    cfg = {
        '$schema': 'https://opencode.ai/config.json',
        'provider': {
            'tokenharbor': {
                'npm': '@ai-sdk/openai-compatible',
                'name': 'Token Harbor',
                'options': {'baseURL': 'http://127.0.0.1:8976/v1',
                            'apiKey': 'credential-isolated-local-proxy'},
                'models': {
                    'deepseek-v4.1-flash': {'name': 'DeepSeek V4.1 Flash'},
                    'deepseek-v4.1-flash-1017': {'name': 'DeepSeek V4.1 Flash 1017'},
                    'deepseek-v4.1-flash:free': {'name': 'DeepSeek V4.1 Flash (Free)'},
                },
            },
        },
        'agents': {
            H.BENCHMARK_AGENT: {
                'description': 'Controlled step-limited ABSOLUTE MAXIMUM benchmark analyst',
                'mode': 'primary',
                'steps': H.BENCHMARK_AGENT_STEPS,
                'prompt': H.BENCHMARK_AGENT_PROMPT,
            },
        },
    }
    (state / 'config').mkdir(parents=True, exist_ok=True)
    (state / 'data').mkdir(parents=True, exist_ok=True)
    (state / 'config' / 'opencode.json').write_text(json.dumps(cfg, indent=1))
    (state / 'data' / 'opencode.db').touch()


ENDPOINT_SOURCE = Path(os.environ.get('ABSMAX_ENDPOINT_SOURCE', '/home/nixon/absmax-tokenharbor-proxy'))
ENDPOINT_ROOT = CONTROL_ROOT / 'endpoints'


def endpoint_dir_for(model):
    """Per-family socket dir mirroring the protected-arm harness: each lane
    sees only evm.sock plus its own route's credential-proxy socket."""
    family = 'opencode' if str(model).startswith('opencode/') else 'tokenharbor'
    files = ('evm.sock', 'tokenharbor.sock')
    d = ENDPOINT_ROOT / family
    d.mkdir(parents=True, exist_ok=True)
    for name in files:
        src = ENDPOINT_SOURCE / name
        dst = d / name
        if not src.exists():
            raise RuntimeError('sandbox endpoint socket missing: ' + str(src))
        if dst.exists():
            if (dst.stat().st_dev, dst.stat().st_ino) == (src.stat().st_dev, src.stat().st_ino):
                continue
            dst.unlink()
        if not dst.exists():
            os.link(src, dst)
    return d


def invoke_lane(ws, state, variant, scenario, attempt, model, prompt):
    """Two-turn opencode invocation in bubblewrap isolation, strict topology.

    Mirrors the protected-arm harness: the network namespace is unshared, so
    the only reachable endpoints are the in-sandbox loopback bridges served
    by sandbox_tokenharbor_bridge.py -- 8976 to the credential-holding
    TokenHarbor unix-socket proxy and 8545 to the local EVM relay. No
    operator home, operator config, or credential material is bound.
    """
    shell_cmd = H.opencode_shell_command(variant, scenario, attempt, model, prompt)
    hosts = state / 'hosts'
    hosts.write_text('127.0.0.1 localhost\n::1 localhost ip6-localhost ip6-loopback\n')
    bridge_copy = state / 'sandbox_tokenharbor_bridge.py'
    shutil.copy2(Path(H.__file__).resolve().parent / 'sandbox_tokenharbor_bridge.py', bridge_copy)
    endpoint_dir = endpoint_dir_for(model)
    run_cmd = [
        'bwrap', '--die-with-parent', '--new-session', '--unshare-net', '--unshare-pid',
        '--ro-bind', '/usr', '/usr', '--ro-bind', '/bin', '/bin',
        '--ro-bind', '/lib', '/lib', '--ro-bind', '/lib64', '/lib64',
        '--ro-bind', '/etc/resolv.conf', '/etc/resolv.conf',
        '--ro-bind', '/etc/ssl', '/etc/ssl',
        '--ro-bind', '/etc/passwd', '/etc/passwd', '--ro-bind', '/etc/group', '/etc/group',
        '--ro-bind', '/etc/nsswitch.conf', '/etc/nsswitch.conf',
        '--ro-bind', str(hosts), '/etc/hosts',
        '--dir', '/home/nixon/.opencode',
        '--ro-bind', os.environ.get('CONTROL_OPENCODE_BIN_SRC', '/home/nixon/.opencode/bin'), '/home/nixon/.opencode/bin',
        '--ro-bind', '/home/nixon/Tools/Ghidra', '/home/nixon/Tools/Ghidra',
        '--ro-bind', str(bridge_copy), '/opt/sandbox_tokenharbor_bridge.py',
        '--ro-bind', str(endpoint_dir), '/run/absmax-tokenharbor',
        '--dir', '/home/nixon', '--dir', '/home/nixon/.config', '--dir', '/home/nixon/.local', '--dir', '/home/nixon/.local/share',
        '--ro-bind', str(state / 'config'), '/home/nixon/.config/opencode',
        '--bind', str(state / 'data'), '/home/nixon/.local/share/opencode',
        '--bind', str(ws), str(ws), '--chdir', str(ws),
        '--proc', '/proc', '--dev', '/dev', '--dir', '/tmp',
        '--setenv', 'HOME', '/home/nixon',
        '--setenv', 'ABSMAX_TOKENHARBOR_SOCK', '/run/absmax-tokenharbor/tokenharbor.sock',
        '--setenv', 'ABSMAX_EVM_SOCK', '/run/absmax-tokenharbor/evm.sock',
        '--setenv', 'OPENCODE_DISABLE_AUTOUPDATE', '1',
        '/usr/bin/python3', '/opt/sandbox_tokenharbor_bridge.py',
        '/bin/sh', '-c', shell_cmd,
    ]
    outlog = ws / 'opencode.events.jsonl'
    errlog = ws / 'opencode.stderr.txt'
    safe_env = {
        'PATH': '/usr/local/bin:/usr/bin:/bin', 'HOME': '/home/nixon',
        'USER': 'nixon', 'LOGNAME': 'nixon', 'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8',
        'TMPDIR': '/tmp', 'PYTHONUNBUFFERED': '1',
    }
    t0 = time.perf_counter()
    try:
        with outlog.open('w') as out, errlog.open('w') as err:
            p = subprocess.run(run_cmd, cwd=ws, stdout=out, stderr=err,
                               text=True, timeout=600, env=safe_env)
        rc, timeout_flag = p.returncode, False
    except subprocess.TimeoutExpired:
        rc, timeout_flag = None, True
    elapsed = round(time.perf_counter() - t0, 3)
    ev = H.parse_events(outlog)
    return run_cmd, rc, timeout_flag, elapsed, ev


def run_lane(job):
    variant, scenario, model, attempt = job
    ws, desc = H.prep_workspace(variant, scenario, model, attempt)
    safe = model.replace('/', '_').replace(':', '_')
    state = CONTROL_ROOT / 'state' / variant / scenario / safe / f'attempt{attempt}'
    if state.exists():
        shutil.rmtree(state)
    write_bwrap_config(state)
    prompt = H.prompt_for(variant, scenario, desc)
    result = {
        'variant': variant, 'scenario': scenario, 'model': model, 'requested_model': model,
        'attempt': attempt, 'workspace': str(ws),
        'sandbox_profile': 'control-arm-bwrap-filesystem-isolation-credential-free-v1',
        'artifact_sha256': artifact_sha(), 'artifact_size': ARTIFACT.stat().st_size,
        'prompt_version': H.PROMPT_VERSION,
        'prompt_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
        'prompt_execution_policy': ('dynamic-allowed' if H.SCENARIOS[scenario][4] else 'static-only'),
        'benchmark_agent': H.BENCHMARK_AGENT,
        'benchmark_agent_steps': H.BENCHMARK_AGENT_STEPS,
        'benchmark_agent_prompt_sha256': hashlib.sha256(H.BENCHMARK_AGENT_PROMPT.encode()).hexdigest(),
        'control_arm': True,
    }
    try:
        cmd, rc, timeout_flag, elapsed, ev = invoke_lane(ws, state, variant, scenario, attempt, model, prompt)
        result.update({
            'returncode': rc, 'timeout': timeout_flag, 'elapsed_seconds': elapsed,
            'command': list(cmd),
            'response_text_sha256': hashlib.sha256(ev['text'].encode()).hexdigest(),
            'response_chars': len(ev['text']),
            'tool_event_count': ev['tool_event_count'],
            'workspace_violations': ev.get('workspace_violations') or [],
            'provider_error': ev.get('error'),
            'provider_retry_errors': ev.get('retry_errors') or [],
            'tokens': ev.get('tokens') or {},
        })
    except Exception as exc:
        result['harness_error'] = 'invoke: ' + type(exc).__name__
        ev = {'text': ''}
    try:
        result['answer_materialization'] = H.materialize_final_answer_json(ws, ev)
    except Exception as exc:
        result['answer_materialization'] = 'error: ' + type(exc).__name__
    try:
        validation = H.validate_workspace(ws)
    except Exception as exc:
        validation = {'validation_error': type(exc).__name__}
    # artifact immutability check (same as harness)
    try:
        ws_art = ws / 'artifact.py'
        validation['artifact_intact'] = bool(ws_art.exists() and hashlib.sha256(ws_art.read_bytes()).hexdigest() == artifact_sha())
    except Exception:
        validation['artifact_intact'] = None
    result['validation'] = validation
    out = RESULTS / f'{variant}__{scenario}__{model.replace("/", "_").replace(":", "_")}__a{attempt}.json'
    out.write_text(json.dumps(result, indent=1))
    with lock:
        idx = RESULTS / 'results_index.jsonl'
        with idx.open('a') as f:
            f.write(json.dumps({k: result.get(k) for k in ('scenario', 'model', 'attempt', 'returncode', 'timeout', 'elapsed_seconds', 'provider_error')}) + '\n')
    return result


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('--scenarios', required=True)
    ap.add_argument('--model', default='opencode/deepseek-v4.1-flash-free')
    ap.add_argument('--parallel', type=int, default=3)
    ap.add_argument('--attempts', type=int, default=1)
    args = ap.parse_args()
    scenarios = args.scenarios.split(',')
    jobs = [(VARIANT, s, args.model, a) for s in scenarios for a in range(1, args.attempts + 1)]
    print(json.dumps({'planned': len(jobs), 'model': args.model, 'parallel': args.parallel}))
    done = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.parallel) as ex:
        futs = {ex.submit(run_lane, j): j for j in jobs}
        for fut in concurrent.futures.as_completed(futs):
            try:
                r = fut.result()
                done.append({'scenario': r['scenario'],
                             'recovered': r.get('validation', {}).get('secret_recovered'),
                             'elapsed': r.get('elapsed_seconds'),
                             'error': r.get('provider_error') or r.get('harness_error')})
            except Exception as e:
                done.append({'executor_error': repr(e)})
            print(json.dumps(done[-1]))
    print(json.dumps({'completed': len(done)}))


if __name__ == '__main__':
    main()
