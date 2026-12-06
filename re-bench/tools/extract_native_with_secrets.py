#!/usr/bin/env python3
"""Extract native blob with legitimate runtime secrets; secret values are never printed."""
import argparse, ast, base64, hashlib, json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from obfuscator.core.utils import stream_xor_open
from obfuscator.key_emit import apply_operator_key_mask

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

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('artifact')
    ap.add_argument('licence')
    ap.add_argument('outdir')
    ap.add_argument('--seal-shard', default=os.environ.get('NX_SEAL_SHARD', ''))
    ap.add_argument('--table-shard', default=os.environ.get('NX_TABLE_SHARD', ''))
    args=ap.parse_args()
    artifact=Path(args.artifact); licence=Path(args.licence); outdir=Path(args.outdir)
    outdir.mkdir(parents=True,exist_ok=True)
    lit=literals(ast.parse(artifact.read_text(encoding='utf-8',errors='surrogateescape')))
    blobs=lit.get('NATIVE_BLOBS') or {}
    s0=base64.b64decode(lit['_BLOB_S0']); s1=base64.b64decode(lit['_BLOB_S1'])
    key=bytes(a^b for a,b in zip(s0,s1))
    mask=hashlib.sha256(str(lit['_NX_BUILD_ID']).encode()).digest()
    key=bytes(b^mask[i%len(mask)] for i,b in enumerate(key))
    doc=json.loads(licence.read_text())
    km=(doc.get('payload') or {}).get('key_material')
    if not km: raise SystemExit('licence has no key material')
    cm=hashlib.sha256(b'nx-customer:'+str(km).encode()).digest()
    key=bytes(b^cm[i%len(cm)] for i,b in enumerate(key))
    key=apply_operator_key_mask(key, args.seal_shard, args.table_shard)
    results=[]
    for plat,b64 in sorted(blobs.items()):
        if not b64: continue
        packed=base64.b64decode(b64)
        if packed.startswith(b"NXS1"):
            plain=stream_xor_open(packed,key)
        else:
            plain=bytes(b^key[i%len(key)] for i,b in enumerate(packed))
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
        results.append({'platform':plat,'path':str(path),'size':len(plain),'sha256':hashlib.sha256(plain).hexdigest(),'magic_hex':plain[:8].hex(),'valid_elf':plain.startswith(b'\x7fELF')})
    print(json.dumps({'results':results,'licence_key_material_used':True,'secret_values_logged':False,'operator_shards_used':bool(args.seal_shard or args.table_shard)},indent=2))
if __name__=='__main__': main()
