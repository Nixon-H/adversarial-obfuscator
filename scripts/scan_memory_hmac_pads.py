#!/usr/bin/env python3
"""HMAC-pad representation supplementary memory scan (supplementary scan driver).

CPython's hmac implementation materialises key XOR ipad/opad byte strings
(64-byte blocksize for SHA-256) transiently during HMAC-SHA256 init.  In the
NXAE2 extract-and-expand schedule the HMAC keys are the intermediate PRKs,
the root PRK and (for expand) the same PRK values; transient pad copies are
therefore a distinct in-memory representation of key material.  Scans for
exact inner/outer pad forms of every secret scan target.
"""
import sys, json, gzip, tarfile, hashlib, argparse, os
from pathlib import Path
REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
from scripts.analyze_crypto_v2_memory_extended_repr import _find_all  # noqa
from scripts.analyze_crypto_v2_memory_capture import _expected_keys  # noqa
from scripts.analyze_crypto_v2_memory_context import _key_specs, _secret_arg_value  # noqa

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

BS = 64  # SHA-256 blocksize


def pad_forms(value: bytes):
    if len(value) > BS:
        return {}
    padded = value + b'\x00' * (BS - len(value))
    inner = bytes(b ^ 0x36 for b in padded)
    outer = bytes(b ^ 0x5C for b in padded)
    return {'hmac_ipad': inner, 'hmac_opad': outer}


# positive control
target = next(s for s in specs if s.secret and len(s.value) == 32)
region = bytearray(os.urandom(8192))
pf = pad_forms(target.value)
region[0x400:0x400 + 64] = pf['hmac_ipad']
found_pc = []
for s2 in specs:
    if not s2.secret or len(s2.value) != 32:
        continue
    for name, b in pad_forms(s2.value).items():
        found_pc += [(s2.label, name, pos) for pos in _find_all(bytes(region), b)]
pc_pass = any(lbl == target.label and pos == 0x400 for lbl, _, pos in found_pc)

captures = []
for capdir in args.capture_dirs:
    mem = Path(capdir) / 'memory'
    totals = {'members_scanned': 0, 'bytes_scanned': 0, 'ipad_hits': 0, 'opad_hits': 0}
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
                    if not spec.secret or not spec.value or len(spec.value) > BS:
                        continue
                    for name, b in pad_forms(spec.value).items():
                        for pos in _find_all(data, b):
                            totals['ipad_hits' if name == 'hmac_ipad' else 'opad_hits'] += 1
                            per_label[spec.label] = per_label.get(spec.label, 0) + 1
                            if len(details) < 500:
                                details.append({'label': spec.label, 'form': name, 'pos': pos,
                                                'file': gz.name, 'member': member.name})
    captures.append({'capture_dir': Path(capdir).name, 'totals': totals,
                     'per_label': per_label, 'hit_details': details})
out = {
    'schema': 'nx-crypto-v2-memory-hmac-pad-scan/v1',
    'artifact': Path(args.artifact).name,
    'artifact_sha256': hashlib.sha256(Path(args.artifact).read_bytes()).hexdigest(),
    'basis': 'CPython hmac XOR ipad/opad forms of every secret scan target with len<=64 (SHA-256 blocksize); transient pad copies arise during HKDF extract/expand HMAC init',
    'bounded': 'hash-state-internal forms after pad absorption are SHA-256 compression state, not byte-recognizable; other digest/blocksize constructions out of scope',
    'positive_control': {'passed': bool(pc_pass), 'detections': len(found_pc)},
    'captures': captures,
    'aggregate': {
        'bytes_scanned': sum(c['totals']['bytes_scanned'] for c in captures),
        'members_scanned': sum(c['totals']['members_scanned'] for c in captures),
        'ipad_hits': sum(c['totals']['ipad_hits'] for c in captures),
        'opad_hits': sum(c['totals']['opad_hits'] for c in captures),
        'capture_count': len(captures),
    },
}
Path(args.out).write_text(json.dumps(out, indent=2, sort_keys=True) + '\n')
print('done', out['aggregate'])
