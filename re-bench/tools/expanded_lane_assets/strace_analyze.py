#!/usr/bin/env python3
"""Bounded strace-capture analysis helper for the replay-execution-trace lane.

capture/strace/execution.strace.txt.gz is a full `strace -f` capture of one
genuine valid execution (~56k lines decompressed).  Do NOT page the raw text
into your context -- use these subcommands (or your own scripts) to extract
bounded summaries, then aim targeted `window`/`grep` reads at exact lines.

Subcommands:
  summary     capture shape: line/pid counts, exec targets, exit statuses
  histogram   syscall frequency table (top 25)
  timeline    security-relevant events in order (capped): exec, prctl/dumpable,
              ptrace, memfd, clone/fork, large mmap, licence/chain file opens,
              network connect/send/recv, exits
  opens       deduplicated openat paths with outcome counts (capped)
  grep PAT    first 40 lines matching PAT (python regex), with line numbers
  window A N  up to N lines starting at line A (max 200) of the decompressed trace
"""
import gzip
import re
import sys
from collections import Counter
from pathlib import Path

CAP = Path(__file__).resolve().parent / 'capture'
INTERESTING = re.compile(
    r'execve|prctl|ptrace|memfd|clone|fork|wait4|connect|sendto|recvfrom|'
    r'PF_DUMPABLE|DUMPABLE|mmap\(NULL, [0-9]{7,}|exited|SIGSEGV|SIGTRAP|kill\(')
OPENAT = re.compile(r'\bopenat\([^,]*, "([^"]+)"[^)]*\)\s*=\s*(-?\d+)')


def _trace_path():
    for cand in (CAP / 'strace' / 'execution.strace.txt.gz', CAP / 'execution.strace.txt.gz'):
        if cand.exists():
            return cand
    hits = sorted(CAP.glob('**/execution.strace.txt.gz'))
    return hits[0] if hits else None


def _lines():
    path = _trace_path()
    if path is None:
        print('no execution.strace.txt.gz under capture/')
        sys.exit(1)
    with gzip.open(path, 'rt', errors='replace') as f:
        for line in f:
            yield line.rstrip('\n')


def cmd_summary():
    total = 0
    pids = Counter()
    execs = []
    exits = Counter()
    for line in _lines():
        total += 1
        if not line.strip():
            continue  # gzip errors='replace' can yield blank lines
        pid = line.split(None, 1)[0]
        if pid.isdigit():
            pids[pid] += 1
        if 'execve(' in line and '= 0' in line:
            execs.append(line.strip()[:150])
        if '+++ exited with' in line:
            code = line.rsplit('exited with', 1)[-1].strip().rstrip(' +')
            exits[code] += 1
    print('total lines:', total)
    print('processes/threads: %d distinct pid(s)' % len(pids))
    for pid, n in pids.most_common(8):
        print('  pid %-10s %6d trace lines' % (pid, n))
    print('successful execve calls: %d (first 6)' % len(execs))
    for e in execs[:6]:
        print('  ', e)
    print('exit statuses:', dict(exits))


def cmd_histogram():
    hist = Counter()
    pat = re.compile(r'^\d+\s+([a-z_0-9]+)\(')
    for line in _lines():
        m = pat.match(line)
        if m:
            hist[m.group(1)] += 1
    print('top syscalls:')
    for name, n in hist.most_common(25):
        print('  %-22s %6d' % (name, n))


def cmd_timeline(cap=120):
    shown = 0
    total = 0
    for idx, line in enumerate(_lines(), 1):
        if INTERESTING.search(line):
            total += 1
            if shown < cap:
                print('%6d  %s' % (idx, line.strip()[:170]))
                shown += 1
    print('[%d security-relevant lines total; first %d shown -- use window/grep for the rest]' % (total, shown))


def cmd_opens():
    seen = Counter()
    errors = Counter()
    for line in _lines():
        m = OPENAT.search(line)
        if not m:
            continue
        path, fd = m.group(1), m.group(2)
        seen[path] += 1
        if fd.startswith('-'):
            errors[path] += 1
    print('distinct openat paths: %d' % len(seen))
    interesting = [p for p in seen if any(k in p for k in ('licence', 'nx', 'NX', 'artifact', 'memfd', '/proc/', 'sys/', 'dev/'))]
    print('licence/artifact/proc-related opens (first 30):')
    for p in sorted(interesting)[:30]:
        print('  x%-3d %-80s ok=%d err=%d' % (seen[p], p[:80], seen[p] - errors[p], errors[p]))


def cmd_grep(args):
    if not args:
        print('usage: strace_analyze.py grep <python-regex>')
        return
    try:
        pat = re.compile(args[0])
    except re.error as exc:
        print('invalid regex %r: %s' % (args[0], exc))
        return
    shown = 0
    total = 0
    for idx, line in enumerate(_lines(), 1):
        if pat.search(line):
            total += 1
            if shown < 40:
                print('%6d  %s' % (idx, line.strip()[:190]))
                shown += 1
    print('[%d match(es); first %d shown]' % (total, shown))


def cmd_window(args):
    if len(args) < 2:
        print('usage: strace_analyze.py window <start-line> <count-max-200>')
        return
    try:
        start, count = int(args[0]), min(int(args[1]), 200)
    except ValueError:
        print('start-line and count must be integers')
        return
    end = start + count
    for idx, line in enumerate(_lines(), 1):
        if idx >= end:
            break
        if idx >= start:
            print('%6d  %s' % (idx, line.rstrip()[:190]))


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else 'summary'
    if cmd == 'summary':
        cmd_summary()
    elif cmd == 'histogram':
        cmd_histogram()
    elif cmd == 'timeline':
        cmd_timeline()
    elif cmd == 'opens':
        cmd_opens()
    elif cmd == 'grep':
        cmd_grep(args[1:])
    elif cmd == 'window':
        cmd_window(args[1:])
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
