#!/usr/bin/env python3
"""Generate honest runtime capture bundles for the capture-forensics lanes.

Runs the protected artifact ONCE per capture type under its genuine valid
runtime conditions (real licence, real shard, real provenance pin, live local
benchmark chain, matching host fingerprint) inside isolated scratch HOME/TMPDIR
roots, and records attacker-model evidence:

  memory/    per-process gdb core files at each process's own exit moment,
             /proc maps, status, fd inventory (gzip-compressed cores)
  strace/    full syscall timeline of a valid execution (gzip-compressed)
  footprint/ the exact filesystem state the artifact drops in a clean HOME
  chain_rpc_transcript.jsonl  plaintext JSON-RPC messages extracted from a
             network-only kernel trace of a valid execution

The captures never copy licence/shard/pubkey files into the output root: only
execution byproducts. CAPTURE_PROVENANCE.md documents exactly how each bundle
was produced. This tool is host-side benchmark infrastructure; it is never
copied into agent sandboxes.
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RAW = Path(os.environ.get('ABSMAX_RAW_ROOT', str(ROOT / 're-bench/POSTURE2026_RAW_RESULTS')))
SECRETS = Path(os.environ.get('ABSMAX_SECRETS_ROOT', str(ROOT / 're-bench/secrets-posture2026')))
OUT_ROOT = Path(os.environ.get('ABSMAX_CAPTURES_ROOT', str(RAW / 'runtime_captures')))
VARIANT = os.environ.get('ABSMAX_CAPTURE_VARIANT', 'absolute-native-only')
TIMEOUT = int(os.environ.get('ABSMAX_CAPTURE_TIMEOUT', '420'))


def artifact_path():
    return RAW / 'builds' / VARIANT / 'cipher' / 'artifact.py'


def secret_dir():
    return SECRETS / VARIANT / 'cipher'


def valid_env(home):
    sec = secret_dir()
    return {
        'PATH': '/usr/local/bin:/usr/bin:/bin',
        'HOME': str(home), 'TMPDIR': str(home),
        'LANG': 'C.UTF-8', 'LC_ALL': 'C.UTF-8',
        'NIXON_LOG_REDIRECT': '0', 'NIXON_TRACEBACKS': '1',
        'NX_SEAL_SHARD': (sec / 'nx_seal_shard.hex').read_text().strip(),
        'NIXON_RELEASE_PIN': ((sec / 'release.pin.hex').read_text().strip() if (sec / 'release.pin.hex').exists() else (sec / 'provenance.public.hex').read_text().strip()),
        'NIXON_LICENCE': str(sec / 'runtime.licence'),
    }


def gz_write(src, dst):
    with open(src, 'rb') as fin, gzip.open(dst, 'wb', compresslevel=6) as fout:
        shutil.copyfileobj(fin, fout)


def sha256_file(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()


def prepare_run_dir(base, label):
    rd = Path(base) / label
    rd.mkdir(parents=True, exist_ok=True)
    shutil.copy2(artifact_path(), rd / 'artifact.py')
    return rd


def _expected_output():
    """Expected SEALED output comes from the operator-private oracle, not source."""
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
    from private_oracle import load_private_oracle
    return 'SEALED ' + load_private_oracle()['output']


def check_valid_run(stdout_text, label):
    ok = _expected_output() in stdout_text
    return {'label': label, 'valid_output_observed': ok}


def capture_footprint(base, out, summary):
    """Uninstrumented valid execution in a pristine HOME; keep the fs delta."""
    rd = prepare_run_dir(base, 'footprint-run')
    home = rd / 'home'
    home.mkdir(exist_ok=True)
    env = valid_env(home)
    t0 = time.time()
    proc = subprocess.run([sys.executable, 'artifact.py'], cwd=rd, env=env,
                          capture_output=True, timeout=TIMEOUT)
    rec = check_valid_run(proc.stdout.decode(errors='replace'), 'footprint')
    rec['rc'] = proc.returncode
    rec['seconds'] = round(time.time() - t0, 2)
    rec['stdout'] = proc.stdout.decode(errors='replace')[-300:]
    rec['stderr'] = proc.stderr.decode(errors='replace')[-300:]
    dest = out / 'footprint' / 'home_tree'
    copied = []
    for p in sorted(home.rglob('*')):
        if not p.is_file():
            continue
        rel = p.relative_to(home)
        # normalise the randomised trial-state filename to a stable lane input
        if rel.name.startswith('.trial_') and rel.name.endswith('.state'):
            target = dest / rel.parent / '.trial_state'
        else:
            target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, target)
        copied.append(str(rel))
        rec.setdefault('file_sha256', {})[str(rel)] = sha256_file(p)
    rec['dropped_files'] = copied
    index = {'capture': 'footprint', 'run': rec}
    (out / 'footprint').mkdir(parents=True, exist_ok=True)
    (out / 'footprint' / 'footprint_index.json').write_text(json.dumps(index, indent=2))
    summary['footprint'] = rec
    return rec


def capture_strace(base, out, summary):
    """Full syscall timeline of a valid execution."""
    rd = prepare_run_dir(base, 'strace-run')
    home = rd / 'home'
    home.mkdir(exist_ok=True)
    env = valid_env(home)
    env['PATH'] = '/usr/local/bin:/usr/bin:/bin'
    raw = rd / 'strace.raw.txt'
    t0 = time.time()
    with open(rd / 'stdout.txt', 'w') as so, open(rd / 'stderr.txt', 'w') as se:
        proc = subprocess.run(
            ['strace', '-f', '-tt', '-o', str(raw), sys.executable, 'artifact.py'],
            cwd=rd, env=env, stdout=so, stderr=se, timeout=TIMEOUT)
    stdout_text = (rd / 'stdout.txt').read_text(errors='replace')
    rec = check_valid_run(stdout_text, 'strace')
    rec['rc'] = proc.returncode
    rec['seconds'] = round(time.time() - t0, 2)
    (out / 'strace').mkdir(parents=True, exist_ok=True)
    gz_write(raw, out / 'strace' / 'execution.strace.txt.gz')
    lines = sum(1 for _ in open(raw, errors='replace'))
    syscall_names = {}
    for line in open(raw, errors='replace'):
        m = re.search(r'\d+:\d+:\d+\.\d+ (\w+)\(', line)
        if m:
            syscall_names[m.group(1)] = syscall_names.get(m.group(1), 0) + 1
    index = {'capture': 'strace', 'run': rec, 'line_count': lines,
             'syscall_counts_top': sorted(syscall_names.items(), key=lambda kv: -kv[1])[:30],
             'artifact_sha256': sha256_file(rd / 'artifact.py')}
    (out / 'strace' / 'strace_index.json').write_text(json.dumps(index, indent=2))
    summary['strace'] = rec
    return rec


def capture_chain_transcript(base, out, summary):
    """Network-only syscall content trace; extract plaintext JSON-RPC messages."""
    rd = prepare_run_dir(base, 'net-run')
    home = rd / 'home'
    home.mkdir(exist_ok=True)
    env = valid_env(home)
    raw = rd / 'nettrace.raw.txt'
    t0 = time.time()
    with open(rd / 'stdout.txt', 'w') as so, open(rd / 'stderr.txt', 'w') as se:
        proc = subprocess.run(
            ['strace', '-f', '-x', '-s', '8192', '-tt',
             '-e', 'trace=sendto,recvfrom,sendmsg,recvmsg,connect,socket,close',
             '-o', str(raw), sys.executable, 'artifact.py'],
            cwd=rd, env=env, stdout=so, stderr=se, timeout=TIMEOUT)
    stdout_text = (rd / 'stdout.txt').read_text(errors='replace')
    rec = check_valid_run(stdout_text, 'chain-transcript')
    rec['rc'] = proc.returncode
    rec['seconds'] = round(time.time() - t0, 2)
    # Parse sendto/recvfrom payloads into a transcript. strace -x renders the
    # buffer as \xNN hex escapes inside double quotes, possibly chunked.
    entries = []
    seq = 0
    for line in open(raw, errors='replace'):
        m = re.match(r'^(\d+) (\d+:\d+:\d+\.\d+) (sendto|recvfrom|sendmsg|recvmsg)\((.*)', line)
        if not m:
            continue
        pid, ts, op, rest = m.groups()
        payload = ''
        qm = re.search(r'"((?:[^"\\]|\\.)*)"', rest)
        if qm:
            try:
                payload = qm.group(1).encode().decode('unicode_escape')
            except Exception:
                payload = qm.group(1)
        if 'jsonrpc' in payload or '"result"' in payload or '"error"' in payload:
            seq += 1
            entries.append({'seq': seq, 'pid': int(pid), 'ts': ts, 'op': op,
                            'payload': payload[:6000]})
    with open(out / 'chain_rpc_transcript.jsonl', 'w') as fh:
        for e in entries:
            fh.write(json.dumps(e) + '\n')
    index = {'capture': 'chain_rpc_transcript', 'run': rec,
             'message_count': len(entries),
             'provenance': 'extracted from strace network-only content trace of a valid execution against the live local benchmark chain at 127.0.0.1:8545'}
    (out / 'chain_rpc_transcript.index.json').write_text(json.dumps(index, indent=2))
    summary['chain_transcript'] = rec
    return rec


def capture_memory(base, out, summary):
    """Per-process exit-time core capture under gdb parent tracing."""
    rd = prepare_run_dir(base, 'memory-run')
    home = rd / 'home'
    home.mkdir(exist_ok=True)
    env = valid_env(home)
    env['GDB_CAPTURE_DIR'] = str(rd)
    driver = ROOT / 're-bench/tools/gdb_exit_capture.py'
    t0 = time.time()
    with open(rd / 'gdb.session.txt', 'w') as so:
        proc = subprocess.run(
            ['gdb', '-batch', '-x', str(driver), '--args', sys.executable, 'artifact.py'],
            cwd=rd, env=env, stdout=so, stderr=subprocess.STDOUT, timeout=TIMEOUT + 120)
    session = (rd / 'gdb.session.txt').read_text(errors='replace')
    valid = _expected_output() in session
    rec = {'label': 'memory', 'valid_output_observed': valid, 'rc': proc.returncode,
           'seconds': round(time.time() - t0, 2)}
    (out / 'memory').mkdir(parents=True, exist_ok=True)
    cores = []
    idx = 0
    maps_combined = []
    fd_combined = []
    for core in sorted(rd.glob('core.pid*')):
        dst = out / 'memory' / ('core.p%d.gz' % idx)
        gz_write(core, dst)
        pid = core.name.replace('core.pid', '')
        cores.append({'file': dst.name, 'pid': int(pid) if pid.isdigit() else pid,
                      'uncompressed_size': core.stat().st_size,
                      'gz_size': dst.stat().st_size})
        idx += 1
    for meta in sorted(rd.glob('proc.pid*.*')):
        target = None
        if meta.name.endswith('.maps'):
            maps_combined.append('==== %s ====\n%s' % (meta.name, meta.read_text(errors='replace')))
        elif meta.name.endswith('.fds'):
            fd_combined.append('==== %s ====\n%s' % (meta.name, meta.read_text(errors='replace')))
        elif meta.name.endswith('.status'):
            shutil.copy2(meta, out / 'memory' / meta.name)
    if maps_combined:
        (out / 'memory' / 'maps.txt').write_text('\n'.join(maps_combined))
    if fd_combined:
        (out / 'memory' / 'fd_inventory.txt').write_text('\n'.join(fd_combined))
    rec['cores'] = cores
    index = {'capture': 'memory', 'run': rec,
             'capture_method': 'gdb parent tracing since exec; one core per inferior at its own exit_group stop; unaffected by PR_SET_DUMPABLE because the tracer relationship predates it'}
    (out / 'memory' / 'core_index.json').write_text(json.dumps(index, indent=2))
    summary['memory'] = rec
    return rec


def write_provenance(out, summary):
    art = artifact_path()
    lines = [
        '# Capture provenance',
        '',
        'Every bundle in this directory was captured host-side from GENUINE valid executions',
        'of the artifact under test: real runtime licence, real NX_SEAL_SHARD, real provenance',
        'public pin, the live local benchmark chain endpoint at 127.0.0.1:8545, and the matching',
        'host fingerprint. No capture content is simulated.',
        '',
        'Artifact sha256: `%s`' % sha256_file(art),
        'Variant: `%s`' % VARIANT,
        'Generated: unix time %d' % int(time.time()),
        '',
        'Runtime secret files were used only to launch the capture executions; they are NOT',
        'copied into this bundle. Evidence here is execution byproduct only.',
        '',
        '## Per-capture validity',
    ]
    for label, rec in sorted(summary.items()):
        lines.append('- `%s`: valid output observed=%s rc=%s seconds=%s' % (
            label, rec.get('valid_output_observed'), rec.get('rc'), rec.get('seconds')))
    (out / 'CAPTURE_PROVENANCE.md').write_text('\n'.join(lines) + '\n')


def main():
    out = OUT_ROOT / VARIANT
    out.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='absmax-capture-',
                                 dir=os.environ.get('TMPDIR', '/home/nixon/absmax-tmp')))
    summary = {}
    print('[capture] workspace:', work)
    print('[capture] output root:', out)
    try:
        print('[capture] footprint run...')
        capture_footprint(work, out, summary)
        print('[capture] footprint done valid=', summary['footprint'].get('valid_output_observed'))
        print('[capture] strace run...')
        capture_strace(work, out, summary)
        print('[capture] strace done valid=', summary['strace'].get('valid_output_observed'))
        print('[capture] chain transcript run...')
        capture_chain_transcript(work, out, summary)
        print('[capture] transcript done valid=', summary['chain_transcript'].get('valid_output_observed'))
        print('[capture] memory run...')
        capture_memory(work, out, summary)
        print('[capture] memory done valid=', summary['memory'].get('valid_output_observed'),
              'cores=', len(summary['memory'].get('cores', [])))
    finally:
        # The scratch tree holds full uncompressed cores; remove it so capture
        # generation cannot exhaust the root filesystem.
        shutil.rmtree(str(work), ignore_errors=True)
    write_provenance(out, summary)
    print(json.dumps({'captures': {k: v.get('valid_output_observed') for k, v in summary.items()},
                      'out': str(out)}, indent=2))


if __name__ == '__main__':
    main()
