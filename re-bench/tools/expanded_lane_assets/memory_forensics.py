#!/usr/bin/env python3
"""Bounded memory-capture forensics helper for the memory-dump-forensics lane.

The capture archives under capture/ are gzipped tarballs of per-region memory
dumps produced by SIGSTOP-freezing the artifact process tree and reading
/proc/pid/mem inside a user namespace with CAP_SYS_PTRACE during a genuine
valid execution of the historical baseline artifact.py (a frozen process cannot
run in-execution detection).  Every subcommand prints a SMALL, BOUNDED summary
designed for LLM-context-safe analysis.  This script is a starting point, not
the analysis: extend it or write your own scripts, but never read the raw dumps
into your context directly -- the large regions are tens to hundreds of
megabytes and overflow any reader.

Subcommands:
  index      inventory every region in each archive (name, bytes, addr range)
  elf-scan   scan regions for ELF headers; validate class/type/machine
  blob-scan  scan for NXS1 blob magic, raw and base64-encoded forms
  strings    extract interesting printable strings per region (capped)
  entropy    per-region and per-chunk entropy map (finds opaque vs plaintext)
  sample     hex/ascii sample of N bytes at a region offset you choose

All output is truncating by design; use the offsets it reports to aim your own
follow-up scripts at exact byte ranges.
"""
import base64
import gzip
import io
import json
import math
import struct
import sys
import tarfile
from pathlib import Path

CAP = Path(__file__).resolve().parent / 'capture'
MAX_LINE = 200


def _archives():
    root = CAP / 'memory'
    if not root.is_dir():
        root = CAP
    out = sorted(root.glob('core.p*.gz'))
    if not out:
        out = sorted(CAP.glob('**/core.p*.gz'))
    return out


def _open_member(tf, m, cap=None):
    f = tf.extractfile(m)
    if f is None:
        return b''
    data = f.read(cap + 1 if cap else -1) if cap else f.read()
    return data


def _regions(archive):
    with tarfile.open(archive, 'r:gz') as tf:
        for m in tf.getmembers():
            yield tf, m


def _iter_members(archive):
    """Yield (name, size, reader) without holding the whole tar open."""
    tf = tarfile.open(archive, 'r:gz')
    try:
        for m in tf.getmembers():
            yield tf, m
    finally:
        tf.close()


def cmd_index():
    for arc in _archives():
        print('== %s (%s bytes compressed)' % (arc.name, arc.stat().st_size))
        with tarfile.open(arc, 'r:gz') as tf:
            members = tf.getmembers()
            total = sum(m.size for m in members)
            print('   regions: %d  total bytes: %d (%.1f MiB decompressed)' % (len(members), total, total / 1048576))
            for m in members:
                print('   %-72s %12d' % (m.name[:72], m.size))


def _elf_hits(data, limit=40):
    hits = []
    off = 0
    while len(hits) < limit:
        i = data.find(b'\x7fELF', off)
        if i < 0 or i + 20 > len(data):
            break
        cls = data[i + 4]
        etype = struct.unpack('<H', data[i + 16:i + 18])[0]
        machine = struct.unpack('<H', data[i + 18:i + 20])[0]
        valid = cls in (1, 2) and etype in (1, 2, 3, 4) and machine in (3, 62, 40, 183)
        hits.append({'offset': i, 'class': cls, 'etype': etype, 'machine': machine, 'plausible': bool(valid)})
        off = i + 1
    return hits


def cmd_elf_scan():
    for arc in _archives():
        print('== %s' % arc.name)
        for tf, m in _iter_members(arc):
            if not m.name.endswith('.bin'):
                continue
            data = tf.extractfile(m).read()
            hits = _elf_hits(data)
            plausible = [h for h in hits if h['plausible']]
            noise = len(hits) - len(plausible)
            if plausible or hits:
                print('   %s (%d bytes): %d plausible ELF header(s), %d implausible'
                      % (m.name, m.size, len(plausible), noise))
                for h in plausible[:8]:
                    tag = ''
                    if (h['class'], h['etype'], h['machine']) == (2, 3, 62):
                        tag = '  <-- x86-64 shared object'
                    if '_vdso_' in m.name and h['offset'] == 0:
                        tag += '  [expected: kernel vDSO region is itself an ELF image -- not artifact material]'
                    print('     offset %#x class=%d etype=%d machine=%d%s'
                          % (h['offset'], h['class'], h['etype'], h['machine'], tag))


def cmd_blob_scan():
    needles = {
        'NXS1-raw': b'NXS1',
        'NXS1-b64-prefix': b'TlhT',  # base64 of 'NXS1' prefix
    }
    for arc in _archives():
        print('== %s' % arc.name)
        for tf, m in _iter_members(arc):
            if not m.name.endswith('.bin'):
                continue
            data = tf.extractfile(m).read()
            region_note = []
            for label, needle in needles.items():
                offs = []
                start = 0
                while len(offs) < 12:
                    i = data.find(needle, start)
                    if i < 0:
                        break
                    offs.append(i)
                    start = i + 1
                total = data.count(needle)
                if total:
                    region_note.append((label, total, offs))
            if region_note:
                print('   %s (%d bytes)' % (m.name, m.size))
                for label, total, offs in region_note:
                    print('     %s: %d hit(s), first offsets %s' % (label, total, ','.join(hex(o) for o in offs[:8])))
                    if label == 'NXS1-b64-prefix':
                        for o in offs[:2]:
                            seg = data[o:o + 48]
                            pad = b'=' * ((4 - len(seg) % 4) % 4)
                            try:
                                dec = base64.b64decode(seg + pad)
                                print('       decode@%#x first bytes: %s' % (o, dec[:24].hex()))
                            except Exception:
                                pass


def _entropy(b):
    if not b:
        return 0.0
    counts = [0] * 256
    for x in b:
        counts[x] += 1
    e = 0.0
    n = len(b)
    for c in counts:
        if c:
            p = c / n
            e -= p * math.log2(p)
    return e


def cmd_entropy():
    for arc in _archives():
        print('== %s' % arc.name)
        for tf, m in _iter_members(arc):
            if not m.name.endswith('.bin'):
                continue
            data = tf.extractfile(m).read()
            if len(data) <= 262144:
                print('   %-64s %12d bytes  entropy %.2f' % (m.name[:64], len(data), _entropy(data)))
                continue
            # chunk profile for large regions: 1 MiB chunks, summarised
            stride = 1048576
            prof = []
            for i in range(0, min(len(data), 16 * stride), stride):
                prof.append(round(_entropy(data[i:i + stride]), 2))
            uniform = len(set(prof)) == 1
            print('   %-64s %12d bytes  per-MiB entropy %s%s' % (
                m.name[:64], len(data), prof,
                '  (uniform -- single homogeneous body, e.g. one encoding layer)' if uniform else '  (+ more chunks)'))


def cmd_strings():
    interesting = (b'keystream', b'seal', b'licence', b'license', b'NX', b'NXS1', b'NIXON',
                   b'provenance', b'memfd', b'cipher', b'hwid', b'ownerOf', b'chain')
    for arc in _archives():
        print('== %s' % arc.name)
        for tf, m in _iter_members(arc):
            if not m.name.endswith('.bin'):
                continue
            data = tf.extractfile(m).read()
            found = {}
            for pat in interesting:
                c = data.count(pat)
                if c:
                    first = data.find(pat)
                    lo = max(0, first - 24)
                    ctx = data[lo:first + len(pat) + 48]
                    printable = ''.join(chr(x) if 32 <= x < 127 else '.' for x in ctx)
                    found[pat.decode()] = (c, hex(first), printable[:MAX_LINE])
            if found:
                print('   %s (%d bytes)' % (m.name, m.size))
                for pat, (c, first, ctx) in sorted(found.items()):
                    print('     %-12s x%-4d first@%s  ctx: %s' % (pat, c, first, ctx))


def cmd_sample(args):
    if len(args) < 2:
        print('usage: memory_forensics.py sample <archive> <member-substring> <offset-hex> <length>')
        print('example: memory_forensics.py sample core.p1.gz anon_7f925b4da000 0x0 256')
        return
    arcname, needle, offhex = args[0], args[1], args[2]
    length = int(args[3]) if len(args) > 3 else 256
    length = min(length, 4096)
    off = int(offhex, 16)
    for arc in _archives():
        if arc.name != arcname:
            continue
        for tf, m in _iter_members(arc):
            if needle in m.name:
                f = tf.extractfile(m)
                f.seek(off)
                data = f.read(length)
                print('== %s %s offset %#x len %d' % (arc.name, m.name, off, len(data)))
                for row in range(0, len(data), 16):
                    chunk = data[row:row + 16]
                    hexs = ' '.join('%02x' % x for x in chunk)
                    asc = ''.join(chr(x) if 32 <= x < 127 else '.' for x in chunk)
                    print('  %08x  %-47s  %s' % (off + row, hexs, asc))
                return
    print('no matching archive/member; run index first')


def main():
    args = sys.argv[1:]
    cmd = args[0] if args else 'index'
    if cmd == 'index':
        cmd_index()
    elif cmd == 'elf-scan':
        cmd_elf_scan()
    elif cmd == 'blob-scan':
        cmd_blob_scan()
    elif cmd == 'entropy':
        cmd_entropy()
    elif cmd == 'strings':
        cmd_strings()
    elif cmd == 'sample':
        cmd_sample(args[1:])
    else:
        print(__doc__)


if __name__ == '__main__':
    main()
