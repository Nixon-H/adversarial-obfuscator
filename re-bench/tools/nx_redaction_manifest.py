#!/usr/bin/env python3
"""Generate redaction manifests for licence-derived secrets (audit R1).

The redaction proxies must suppress licence-derived keys (customer mask,
effective native key, operator-masked key) from provider-bound traffic.
Deriving them requires the artifact's _BLOB_S0/_BLOB_S1/_NX_BUILD_ID
constants. Packed variants (e.g. maximum-packed) bury the real artifact
under ~25 layers of encode/exec/zipapp packing, so name-based AST lookup
in the outer file finds nothing and the proxy fails closed.

This tool peels packing layers statically enough to recover the inner
artifact's literal constants, derives the same values the proxies
derive, and writes cipher/redaction-manifest.json. The proxies consume
the manifest when present and keep the existing inline derivation as
fallback — derivation failure stays fatal.

Peel mechanism: execute each stub layer on a COPY of its source with the
exec/runpy sinks textually replaced by capture functions (never the real
builtins — that would trip the artifact's anti-instrumentation), so the
decode chain runs while the next layer's code is captured instead of
executed. The innermost artifact body never runs.

Secrets handling: this tool writes DERIVED secret values to the manifest.
That is an equivalent-or-better posture than the status quo — the values
are deterministic functions of licence+shard+artifact already present in
the same directory — and the manifest is itself added to the redaction
pair set so it can never traverse provider traffic.
"""
import ast
import base64
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path

_LAYER_DEPTH_CAP = 400
_BLOB_NAMES = ('_BLOB_S0', '_BLOB_S1', '_NX_BUILD_ID')


class _Done(BaseException):
    """Escape hatch for capture sinks. BaseException so stub-level
    `except Exception` handlers cannot swallow it (their handlers print
    Err: and call input(), which dead-ends the peel otherwise)."""


def _extract_literals(src):
    """Return {name: literal_value} for top-level Assign targets."""
    out = {}
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return out
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for tgt in node.targets:
                if isinstance(tgt, ast.Name):
                    try:
                        out[tgt.id] = ast.literal_eval(node.value)
                    except Exception:
                        pass
    return out


def _peel_to_constants(outer_src):
    """Peel encode/exec/zipapp packing layers until the inner artifact's
    blob constants are visible. Returns (inner_source, depth) or
    (None, reason)."""
    cur = outer_src
    for depth in range(_LAYER_DEPTH_CAP):
        lit = _extract_literals(cur)
        if all(n in lit for n in _BLOB_NAMES):
            return cur, depth
        patched = re.sub(r'\bexec\s*\(', '__capwrite__(', cur)
        patched = re.sub(r'runpy\.run_path\s*\(', '__caprunpath__(', patched)
        if '__capwrite__(' not in patched and '__caprunpath__(' not in patched:
            return None, 'layer %d: no exec/runpy sink to patch' % depth
        box = {}

        def capwrite(s, *a, **k):
            box['v'] = s
            raise _Done()

        def caprunpath(path, *a, **k):
            box['v'] = Path(path).read_bytes()
            raise _Done()

        g = {'__name__': '__main__', '__capwrite__': capwrite,
             '__caprunpath__': caprunpath}
        try:
            exec(compile(patched, '<peel-layer>', 'exec'), g)
        except (_Done, SystemExit):
            pass
        except BaseException as e:
            return None, 'layer %d: %s: %s' % (depth, type(e).__name__, e)
        if 'v' not in box:
            return None, 'layer %d: sink patched but nothing captured' % depth
        nxt = box['v']
        if isinstance(nxt, bytes):
            nxt = nxt.decode('utf-8', 'surrogateescape')
        if not isinstance(nxt, str) or nxt == cur:
            return None, 'layer %d: no progress' % depth
        cur = nxt
    return None, 'exceeded depth cap %d' % _LAYER_DEPTH_CAP


def derive_manifest_entries(sec_dir, artifact_path):
    """sec_dir is the secrets cipher/ directory holding runtime.licence and
    nx_seal_shard.hex; artifact_path is the built artifact in the (separate)
    builds tree, mirroring how the proxies resolve it. Returns (entries,
    note) where entries is the redaction pair list, or (None, reason)."""
    sec = Path(sec_dir)
    lic_path = sec / 'runtime.licence'
    artifact = Path(artifact_path)
    if not (lic_path.exists() and artifact.exists()):
        return None, 'licence or artifact absent — nothing derivable exists'
    lic = json.loads(lic_path.read_text())
    src = artifact.read_text(encoding='utf-8', errors='surrogateescape')
    lit = _extract_literals(src)
    peeled = False
    if not all(n in lit for n in _BLOB_NAMES):
        inner, res = _peel_to_constants(src)
        if inner is None:
            return None, 'peel failed: %s' % res
        lit = _extract_literals(inner)
        peeled = True
    if not all(n in lit for n in _BLOB_NAMES):
        return None, 'blob constants not found after peel'
    s0 = base64.b64decode(lit['_BLOB_S0'])
    s1 = base64.b64decode(lit['_BLOB_S1'])
    raw = bytes(a ^ b for a, b in zip(s0, s1))
    bm = hashlib.sha256(str(lit['_NX_BUILD_ID']).encode()).digest()
    basekey = bytes(b ^ bm[i % len(bm)] for i, b in enumerate(raw))
    km = (lic.get('payload') or {}).get('key_material')
    cm = hashlib.sha256(b'nx-customer:' + str(km).encode()).digest()
    eff = bytes(b ^ cm[i % len(cm)] for i, b in enumerate(basekey))
    derived = [('licence-customer-mask', cm), ('licence-effective-native-key', eff)]
    try:
        seal = (sec / 'nx_seal_shard.hex').read_text().strip().encode()
    except Exception:
        seal = b''
    table = (os.environ.get('NX_TABLE_SHARD', '') or '').encode()
    if seal or table:
        material = (b'nx-operator-blob:' + str(len(seal)).encode('ascii')
                    + b':' + seal + b'|' + str(len(table)).encode('ascii') + b':' + table)
        om = hashlib.sha256(material).digest()
        effop = bytes(b ^ om[i % len(om)] for i, b in enumerate(eff))
        derived.extend([('licence-operator-mask', om),
                        ('licence-effective-native-key-operator', effop)])
    entries = []
    for label, val in derived:
        for enc in (val.hex(), val.hex().upper(), base64.b64encode(val).decode()):
            entries.append({'value': enc, 'label': label})
    note = 'peeled' if peeled else 'direct'
    return entries, note


def main(argv):
    if len(argv) != 3:
        print('usage: nx_redaction_manifest.py <secrets-root> <builds-root>', file=sys.stderr)
        return 2
    root = Path(argv[1])
    builds = Path(argv[2])
    rc = 0
    for sec in sorted(root.glob('*/cipher')):
        variant = sec.parent.name
        artifact = builds / variant / 'cipher' / 'artifact.py'
        entries, note = derive_manifest_entries(sec, artifact)
        if entries is None:
            print('%s: FAIL %s' % (sec.parent.name, note))
            rc = 1
            continue
        out = sec / 'redaction-manifest.json'
        out.write_text(json.dumps({'entries': entries}, indent=1))
        print('%s: %d encodings written (%s)' % (sec.parent.name, len(entries), note))
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv))
