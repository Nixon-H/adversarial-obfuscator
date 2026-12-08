#!/usr/bin/env python3
"""Extract native blob with legitimate runtime secrets; secret values are never printed."""
import argparse, ast, base64, hashlib, json, math, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from obfuscator.core.utils import stream_xor_open
from obfuscator.hwid_lock import unlock_payload
from obfuscator.key_emit import apply_operator_key_mask
from obfuscator.split_bootstrap import recover_bootstrap_key

_SB_FRAGMENT_NAMES = ("_NX_SB_HEAD", "_NX_SB_TRAIL", "_NX_SB_THIRD")

def literals(tree):
    out={}
    for node in tree.body:
        if isinstance(node,ast.Assign):
            for tgt in node.targets:
                name=getattr(tgt,'id',None)
                if name:
                    try: out[name]=ast.literal_eval(node.value)
                    except Exception: pass
    return out

def _xor_bytes(data, mask):
    data=bytes(data); mask=bytes(mask)
    if len(data) != len(mask):
        raise ValueError("key/mask length mismatch")
    return bytes(a^b for a,b in zip(data,mask))

def _entropy_bits_per_byte(data):
    data=bytes(data)
    if not data: return 0.0
    counts=[0]*256
    for b in data: counts[b]+=1
    return -sum((n/len(data))*math.log2(n/len(data)) for n in counts if n)

def _split_bootstrap_mask(lit):
    """Model the emitted __NX_SB_COMBINE_HOOK__ pre-salt R injection.

    Build time stores xor(raw_key, R) in _BLOB_S0/_BLOB_S1 and Shamir-splits
    the random mask R into _NX_SB_HEAD/_NX_SB_TRAIL/_NX_SB_THIRD.  Runtime
    combines the first threshold fragments and xors R into the share-derived
    bytes BEFORE build-id/customer/operator masks.  All inputs are artifact
    literals, so this lane is statically reproducible; no memory-derived
    value participates in the hook.
    """
    armed=bool(lit.get('_NX_SPLIT_BOOTSTRAP') or lit.get('_NX_SPLIT_BOOTSTRAP_ARMED'))
    if not armed:
        return None
    missing=[name for name in _SB_FRAGMENT_NAMES if name not in lit]
    if missing:
        raise SystemExit(
            "split-bootstrap is armed but fragment literal(s) are missing: "
            + ",".join(missing))
    try:
        return recover_bootstrap_key([lit[name] for name in _SB_FRAGMENT_NAMES], 2)
    except Exception as exc:
        raise SystemExit(
            "split-bootstrap mask reconstruction failed (%s): fragment set is "
            "incomplete or tampered" % type(exc).__name__)

def _hwid_source(lit, payload, cli_hwid):
    """Return the fingerprint source the emitted loader would use."""
    static=str(lit.get('_NX_HWID_STATIC') or "")
    if static:
        return static, 'artifact-static'
    if cli_hwid:
        return str(cli_hwid), 'cli'
    lic_hwid=str((payload or {}).get('hwid') or "")
    if lic_hwid:
        return lic_hwid, 'licence-payload'
    return '', ''

def _unwrap_hwid_lock(plain, lit, payload, cli_hwid):
    if str(lit.get('_NX_HWID_LOCK') or 'DISABLED') == 'DISABLED':
        return plain, ''
    hwid, source = _hwid_source(lit, payload, cli_hwid)
    if not hwid:
        raise SystemExit(
            "native blob is hwid-locked and no static fingerprint is embedded; "
            "rerun with --hwid set to the authorized runtime fingerprint")
    try:
        pack=json.loads(bytes(plain).decode('utf-8'))
    except Exception:
        raise SystemExit("hwid lock enabled but decrypted layer is not a lock pack")
    try:
        return unlock_payload(pack, hwid), source
    except Exception:
        raise SystemExit(
            "hwid unlock failed: fingerprint mismatch or tampered lock pack")

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('artifact')
    ap.add_argument('licence')
    ap.add_argument('outdir')
    ap.add_argument('--seal-shard', default=os.environ.get('NX_SEAL_SHARD', ''))
    ap.add_argument('--table-shard', default=os.environ.get('NX_TABLE_SHARD', ''))
    ap.add_argument('--hwid', default='',
                    help='authorized runtime fingerprint for dynamic hwid locks '
                         '(artifact-static and licence-payload fingerprints are '
                         'used automatically when present)')
    args=ap.parse_args()
    artifact=Path(args.artifact); licence=Path(args.licence); outdir=Path(args.outdir)
    outdir.mkdir(parents=True,exist_ok=True)
    lit=literals(ast.parse(artifact.read_text(encoding='utf-8',errors='surrogateescape')))
    blobs=lit.get('NATIVE_BLOBS') or {}
    s0=base64.b64decode(lit['_BLOB_S0']); s1=base64.b64decode(lit['_BLOB_S1'])
    key=_xor_bytes(s0,s1)
    sb_mask=_split_bootstrap_mask(lit)
    if sb_mask is not None:
        try:
            key=_xor_bytes(key,sb_mask)
        except ValueError:
            raise SystemExit("split-bootstrap reconstructed mask length mismatch")
    mask=hashlib.sha256(str(lit['_NX_BUILD_ID']).encode()).digest()
    key=bytes(b^mask[i%len(mask)] for i,b in enumerate(key))
    doc=json.loads(licence.read_text())
    payload=doc.get('payload') or {}
    km=payload.get('key_material')
    if not km: raise SystemExit('licence has no key material')
    cm=hashlib.sha256(b'nx-customer:'+str(km).encode()).digest()
    key=bytes(b^cm[i%len(cm)] for i,b in enumerate(key))
    key=apply_operator_key_mask(key, args.seal_shard, args.table_shard)
    results=[]
    hwid_sources=[]
    for plat,b64 in sorted(blobs.items()):
        if not b64: continue
        packed=base64.b64decode(b64)
        if packed.startswith(b"NXS1"):
            plain=stream_xor_open(packed,key)
        else:
            plain=bytes(b^key[i%len(key)] for i,b in enumerate(packed))
        plain,hwid_source=_unwrap_hwid_lock(plain, lit, payload, args.hwid)
        if hwid_source and hwid_source not in hwid_sources:
            hwid_sources.append(hwid_source)
        # LA-1143: plat comes from artifact-controlled NATIVE_BLOBS --
        # absolute segments or ../ escape outdir into arbitrary writes.
        import os as _os
        if (_os.path.basename(plat) != plat or plat in ("", ".", "..")
                or "\x00" in plat):
            raise SystemExit("unsafe platform key %r -- refused" % (plat,))
        path=outdir/(plat+'.so')
        if not _os.path.realpath(str(path)).startswith(_os.path.realpath(str(outdir)) + _os.sep):
            raise SystemExit("resolved path escapes outdir -- refused")
        path.write_bytes(plain)
        results.append({'platform':plat,'path':str(path),'size':len(plain),'sha256':hashlib.sha256(plain).hexdigest(),'magic_hex':plain[:8].hex(),'valid_elf':plain.startswith(b'\x7fELF'),'entropy_bits_per_byte':round(_entropy_bits_per_byte(plain),4)})
    print(json.dumps({'results':results,'licence_key_material_used':True,'secret_values_logged':False,'operator_shards_used':bool(args.seal_shard or args.table_shard),'split_bootstrap_modeled':sb_mask is not None,'hwid_unlock_sources':hwid_sources},indent=2))
if __name__=='__main__': main()
