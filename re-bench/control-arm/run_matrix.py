#!/usr/bin/env python3
"""Resumable control-arm matrix runner with free-route failover.

Simple robust design: a work queue of pending lanes, a pool of 2 workers,
quota-exhaustion detection that pauses submissions until the route recovers.
Completed lanes are never re-run; invalid lanes get one retry pass at the end
(protocol §6/A1).  State survives restarts: re-running resumes where it stopped.
"""
import json
import os
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CONTROL = Path('/home/nixon/absmax-bench-g2/control-arm')
RESULTS = CONTROL / 'results'
sys.path.insert(0, str(CONTROL))
import control_driver  # noqa: E402
from analyze_control import lane_family  # noqa: E402


def interleave_by_family(lanes):
    """Round-robin lanes across families: if quota truncates the matrix, the
    completed prefix still covers every family (execution order only; every
    completed valid lane counts regardless — no selective exclusion)."""
    fams = {}
    for lane in lanes:
        fams.setdefault(lane_family(lane), []).append(lane)
    out = []
    order = sorted(fams, key=lambda f: -len(fams[f]))
    idx = 0
    while any(fams.values()):
        for f in order:
            if fams[f]:
                out.append(fams[f].pop(0))
        idx += 1
    return out

FREE_ROUTES = ['tokenharbor/deepseek-v4.1-flash:free']
# Amendment 2 (pre-outcome): the opencode-native free route cannot run under the
# credential-isolated strict topology (unshare-net + unix-socket bridge); it
# requires the retired Hy4-era MITM chain which is unavailable. All lanes use
# the TokenHarbor :free route through the redacting proxy, identical to G2's
# credential-isolation architecture.
PROBE_DIR = CONTROL / 'probe-work'
PROBE_HOME = CONTROL / 'probe-home'
PROBE_DIR.mkdir(exist_ok=True)
PROBE_HOME.mkdir(exist_ok=True)
quota = {'exhausted_until': 0.0, 'lock': threading.Lock(),
         'dead_routes': {}, 'probe_lock': threading.Lock()}
print_lock = threading.Lock()


def log(**kw):
    kw['ts'] = round(time.time(), 1)
    with print_lock:
        print(json.dumps(kw), flush=True)


def probe_route(route, timeout=40):
    ses = f'ses_probe_{int(time.time())}_{os.getpid()}'
    try:
        probe_env = {
            'PATH': os.environ.get('PATH', '/usr/bin:/bin'),
            'HOME': str(PROBE_HOME),
            'XDG_CONFIG_HOME': str(PROBE_HOME / '.config'),
            'XDG_DATA_HOME': str(PROBE_HOME / '.local' / 'share'),
            'OPENCODE_DISABLE_AUTOUPDATE': '1',
        }
        proc = subprocess.Popen(
            ['/home/nixon/.opencode/bin/opencode', 'run', '--standalone', '--format', 'json',
             '--session', ses, '--title', 't',
             '--model', route, 'Reply with exactly: PING'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            cwd=str(PROBE_DIR), env=probe_env, start_new_session=True)
        try:
            out, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), 9)
            except Exception:
                pass
            out, _ = proc.communicate()
        for line in out.splitlines():
            try:
                d = json.loads(line)
            except Exception:
                continue
            if d.get('type') == 'text':
                return True
            if d.get('type') == 'error':
                return False
    except Exception:
        pass
    return False


def any_route_live():
    live = []
    for r in FREE_ROUTES:
        if probe_route(r):
            log(probe=r, ok=True)
            live.append(r)
        else:
            log(probe=r, ok=False)
    with quota['lock']:
        quota['dead_routes'] = {r: 0.0 for r in FREE_ROUTES if r not in live}
    return bool(live)


def pick_route(prefer_idx):
    """Choose a non-dead route, preferring worker-specific diversity."""
    with quota['lock']:
        dead = dict(quota['dead_routes'])
    ordered = FREE_ROUTES[prefer_idx % len(FREE_ROUTES):] + FREE_ROUTES[:prefer_idx % len(FREE_ROUTES)]
    for r in ordered:
        if r not in dead:
            return r
    return None


def lane_status(scenario):
    """A lane may have multiple route-specific records (opencode/tokenharbor
    filenames differ).  Any valid record makes the lane valid; only when no
    valid record exists but some record does is the lane invalid (retryable)."""
    saw_invalid = False
    for f in sorted(RESULTS.glob(f'unprotected-control__{scenario}__*__a1.json')):
        try:
            r = json.loads(f.read_text())
        except Exception:
            continue
        v = r.get('validation') or {}
        if not r.get('provider_error') and not r.get('harness_error') and not r.get('timeout') and v.get('answer_json_valid'):
            return 'valid'
        saw_invalid = True
    return 'invalid' if saw_invalid else None


def is_quota_error(rec):
    err = rec.get('provider_error')
    errt = err.get('type', '') if isinstance(err, dict) else str(err or '')
    retries = rec.get('provider_retry_errors') or []
    blob = errt + ' '.join(str(x.get('type', '') if isinstance(x, dict) else x) for x in retries)
    return 'free-limit' in blob or 'rate-limit' in blob


def worker(queue, results, lane_index):
    while True:
        with quota['lock']:
            if not queue:
                return
            scen = queue.pop(0)
        route = pick_route(lane_index or 0) or FREE_ROUTES[0]
        # wait out quota pauses before burning a lane; re-probe periodically
        while time.time() < quota['exhausted_until']:
            time.sleep(15)
            with quota['probe_lock']:
                if time.time() < quota['exhausted_until']:
                    for r in FREE_ROUTES:
                        if probe_route(r):
                            with quota['lock']:
                                quota['dead_routes'].pop(r, None)
                                if not quota['dead_routes']:
                                    quota['exhausted_until'] = 0.0
                            log(route_recovered=r)
        try:
            rec = control_driver.run_lane(('unprotected-control', scen, route, 1))
        except Exception as e:
            log(lane=scen, driver_crash=type(e).__name__)
            continue
        err = rec.get('provider_error')
        errt = err.get('type', '') if isinstance(err, dict) else str(err or '')
        valid = (not rec.get('provider_error') and not rec.get('harness_error')
                 and not rec.get('timeout') and bool((rec.get('validation') or {}).get('answer_json_valid')))
        log(lane=scen, route=route.split('/')[0], valid=valid, error=errt or None,
            elapsed=rec.get('elapsed_seconds'),
            recovered=(rec.get('validation') or {}).get('secret_recovered'))
        if is_quota_error(rec) and not valid:
            with quota['lock']:
                queue.insert(0, scen)  # requeue at front
                quota['dead_routes'][rec.get('requested_model') or rec.get('model') or route] = time.time()
                live_remaining = [r for r in FREE_ROUTES if r not in quota['dead_routes']]
                if not live_remaining:
                    quota['exhausted_until'] = time.time() + 240
            log(quota_pause=True, lane=scen, dead_route=route)
        else:
            # a lane that got through validates its route
            with quota['lock']:
                quota['dead_routes'].pop(rec.get('requested_model') or rec.get('model') or route, None)


def main():
    lanes = json.loads((CONTROL / 'lane_list.json').read_text())['lanes']
    lanes = interleave_by_family(lanes)
    log(execution_order='family-round-robin')
    remaining = [s for s in lanes if lane_status(s) is None]
    invalid_retry = [s for s in lanes if lane_status(s) == 'invalid']
    log(total=len(lanes), remaining=len(remaining), retry_pending=len(invalid_retry))

    # wait for any quota before starting
    while not any_route_live():
        log(waiting_for_quota=True)
        time.sleep(120)

    queue = list(remaining)
    threads = []
    # worker 0 prefers route 0, worker 1 prefers route 1 — spreads across pools
    for i in range(2):
        t = threading.Thread(target=worker, args=(queue, None, i), daemon=True)
        t.start()
        threads.append(t)
        time.sleep(8)  # stagger starts to avoid simultaneous first requests
    for t in threads:
        t.join()

    # retry pass: invalid lanes one retry each, serial
    retry_targets = [s for s in lanes if lane_status(s) == 'invalid']
    log(matrix_pass_complete=True, retry_targets=len(retry_targets))
    import shutil as _sh
    for scen in retry_targets:
        while time.time() < quota['exhausted_until']:
            time.sleep(20)
        # archive the invalid first-pass record so retries never destroy evidence
        for f in RESULTS.glob(f'unprotected-control__{scen}__*__a1.json'):
            arch = f.with_suffix('.invalid-first-pass.json')
            if not arch.exists():
                _sh.copy2(f, arch)
        try:
            rec = control_driver.run_lane(('unprotected-control', scen, pick_route(0) or FREE_ROUTES[0], 1))
            valid = (not rec.get('provider_error') and not rec.get('harness_error')
                     and not rec.get('timeout') and bool((rec.get('validation') or {}).get('answer_json_valid')))
            log(retry_lane=scen, valid=valid,
                error=(rec.get('provider_error') or {}).get('type') if isinstance(rec.get('provider_error'), dict) else None)
        except Exception as e:
            log(retry_lane=scen, driver_crash=type(e).__name__)
    done_valid = sum(1 for s in lanes if lane_status(s) == 'valid')
    log(all_complete=True, valid_lanes=done_valid)


if __name__ == '__main__':
    main()
