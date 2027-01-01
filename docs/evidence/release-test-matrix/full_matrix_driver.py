#!/usr/bin/env python3
"""Full release test matrix — clean single-commit execution.

Serial execution, memory-disciplined: build-native-loader runs in bounded
chunks (fresh pytest process every ~30 files, 6GB watchdog); all other
partitions run whole. junit artifacts land in the output dir named by
partition so make_report.py can compile honest counts.
"""
import os, subprocess, sys, time
from pathlib import Path

WT = sys.argv[1] if len(sys.argv) > 1 else '/home/nixon/absmax-tmp/matrix-wt'
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else '/home/nixon/absmax-tmp/testmatrix/run2')
OUT.mkdir(parents=True, exist_ok=True)
RUNNER = '/home/nixon/absmax-runner/run_pytest.py'
CHUNK = 30
MEMCAP_KB = 6 * 1024 * 1024

def mem_kb(pid):
    try:
        st = open(f'/proc/{pid}/status').read()
        rss = int([l.split()[1] for l in st.splitlines() if l.startswith('VmRSS')][0])
        swp = int([l.split()[1] for l in st.splitlines() if l.startswith('VmSwap')][0])
        return rss + swp
    except Exception:
        return 0

def run_pytest(files, junit, log, memcap=True):
    cmd = [sys.executable, RUNNER, '-q', '--tb=short', '-p', 'no:cacheprovider',
           f'--junitxml={junit}'] + files
    env = dict(os.environ)
    env.update({'PYTHONDONTWRITEBYTECODE': '1', 'NIXON_TEST_TIMEOUT': '120',
                'TMPDIR': '/home/nixon/absmax-tmp'})
    started = time.monotonic()
    with open(log, 'wb') as out:
        proc = subprocess.Popen(cmd, cwd=WT, env=env, stdout=out,
                                stderr=subprocess.STDOUT, start_new_session=True)
        killed = False
        peak = 0
        while proc.poll() is None:
            m = mem_kb(proc.pid)
            peak = max(peak, m)
            if memcap and m > MEMCAP_KB:
                proc.kill()
                killed = True
                break
            time.sleep(15)
        rc = proc.wait()
    return rc, killed, peak, time.monotonic() - started

sys.path.insert(0, os.path.join(WT, 'scripts'))
import run_test_partitions as rtp
all_files = []
for _p in sorted(Path(WT, 'tests').rglob('*.py')):
    _rel = _p.relative_to(WT)
    if any(part in {'test_data', 'fixtures', '__pycache__'} for part in _rel.parts):
        continue
    if _p.name.startswith(('test_', 'bench_')):
        all_files.append(_p)
parts = rtp.partitions([Path(os.path.relpath(f, WT)) for f in all_files])
# normalize: partition file lists must be WT-relative posix strings
order = ['security-hardening', 'vm-ir-llvm', 'crypto-container', 'unit-static',
         'licensing-updates', 'distributed-network', 'build-native-loader']
summary = []
for name in order:
    files = [str(p) for p in parts[name]]
    if name != 'build-native-loader':
        jx = OUT / f'{name}.junit.xml'
        if jx.exists():
            print(f'{name}: already done', flush=True); continue
        print(f'{name}: {len(files)} files (whole)', flush=True)
        rc, killed, peak, dur = run_pytest(files, jx, OUT / f'{name}.log', memcap=False)
        print(f'{name}: rc={rc} peak={peak//1024}MB {dur:.0f}s', flush=True)
        summary.append((name, rc, dur))
    else:
        chunks = [files[i:i+CHUNK] for i in range(0, len(files), CHUNK)]
        print(f'{name}: {len(files)} files in {len(chunks)} chunks', flush=True)
        for ci, chunk in enumerate(chunks):
            jx = OUT / f'{name}.chunk{ci:02d}.junit.xml'
            if jx.exists():
                print(f'  chunk{ci:02d}: already done', flush=True); continue
            rc, killed, peak, dur = run_pytest(chunk, jx, OUT / f'{name}.chunk{ci:02d}.log')
            status = 'MEMKILL' if killed else f'rc={rc}'
            print(f'  chunk{ci:02d}: {status} peak={peak//1024}MB {dur:.0f}s', flush=True)
            time.sleep(5)
print('MATRIX COMPLETE', flush=True)
for name, rc, dur in summary:
    print(f'  {name}: rc={rc} {dur:.0f}s', flush=True)
