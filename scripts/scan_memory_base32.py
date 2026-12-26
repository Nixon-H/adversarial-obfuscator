#!/usr/bin/env python3
"""Base32-representation supplementary memory scan (supplementary scan driver).

Uses the repo extension scanner's capture iteration + key specs; scans ONLY
canonical/lower base32 and base32hex full copies, reporting per-capture and
aggregate hits with a planted positive control.
"""
import sys, json, gzip, tarfile, base64, hashlib
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from scripts.analyze_crypto_v2_memory_extended_repr import _base32_forms, _find_all  # noqa
from scripts.analyze_crypto_v2_memory_capture import _expected_keys  # noqa
from scripts.analyze_crypto_v2_memory_context import _key_specs, _secret_arg_value  # noqa
import argparse

ap = argparse.ArgumentParser()
ap.add_argument('capture_dirs', nargs='+')
ap.add_argument('--artifact', required=True)
ap.add_argument('--out', required=True)
for a in ('licence-material', 'licence-token', 'seal-shard', 'table-shard', 'release-pin', 'totp-seed'):
    ap.add_argument('--' + a, default='')
args = ap.parse_args()
for attr in ('licence_material', 'licence_token', 'seal_shard', 'table_shard', 'release_pin', 'totp_seed'):
    setattr(args, attr, _secret_arg_value(getattr(args, attr)))
exp = _expected_keys(Path(args.artifact).resolve(), args)
specs = _key_specs(exp)

# positive control: plant a base32 copy in synthetic noise
import os
target = next(s for s in specs if s.secret and len(s.value) >= 16)
region = bytearray(os.urandom(8192))
blob = base64.b32encode(target.value)
region[0x400:0x400 + len(blob)] = blob
found_pc = []
for s2 in specs:
    if not s2.secret or not s2.value:
        continue
    for name, b in _base32_forms(s2.value).items():
        for pos in _find_all(bytes(region), b):
            found_pc.append((s2.label, name, pos))
pc_pass = any(lbl == target.label and pos == 0x400 for lbl, _, pos in found_pc)

captures = []
for capdir in args.capture_dirs:
    mem = Path(capdir) / 'memory'
    totals = {'members_scanned': 0, 'bytes_scanned': 0, 'base32_hits': 0}
    per_label = {}
    details = []
    for gz in sorted(mem.glob('core.p*.gz')):
        with gzip.open(gz, 'rb') as fh, tarfile.open(fileobj=fh, mode='r|') as tar:
            for member in tar:
                if not member.isfile() or not member.name.startswith('regions/'):
                    continue
                ex = tar.extractfile(member)
                if ex is None:
                    continue
                data = ex.read()
                if not data:
                    continue
                totals['members_scanned'] += 1
                totals['bytes_scanned'] += len(data)
                for spec in specs:
                    if not spec.secret or not spec.value:
                        continue
                    for name, b in _base32_forms(spec.value).items():
                        for pos in _find_all(data, b):
                            totals['base32_hits'] += 1
                            per_label.setdefault(spec.label, 0)
                            per_label[spec.label] += 1
                            if len(details) < 500:
                                details.append({'label': spec.label, 'form': name, 'pos': pos,
                                                'file': gz.name, 'member': member.name})
    captures.append({'capture_dir': Path(capdir).name, 'totals': totals,
                     'per_label': per_label, 'hit_details': details})
out = {
    'schema': 'nx-crypto-v2-memory-base32-scan/v1',
    'artifact': Path(args.artifact).name,
    'artifact_sha256': hashlib.sha256(Path(args.artifact).read_bytes()).hexdigest(),
    'classes': {'base32_upper': 'canonical RFC4648 uppercase with padding',
                'base32_lower': 'lowercase canonical',
                'base32hex_upper': 'base32hex uppercase', 'base32hex_lower': 'base32hex lowercase'},
    'scoped_out': 'whitespace-grouped base32, otpauth URIs, enrolment JSON wrappers (TOTP seed enrolment forms covered separately in the committed v3 scan)',
    'positive_control': {'passed': bool(pc_pass), 'detections': len(found_pc)},
    'captures': captures,
    'aggregate': {
        'bytes_scanned': sum(c['totals']['bytes_scanned'] for c in captures),
        'members_scanned': sum(c['totals']['members_scanned'] for c in captures),
        'base32_hits': sum(c['totals']['base32_hits'] for c in captures),
        'capture_count': len(captures),
    },
}
Path(args.out).write_text(json.dumps(out, indent=2, sort_keys=True) + '\n')
print('done', out['aggregate'])
