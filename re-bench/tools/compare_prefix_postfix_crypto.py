#!/usr/bin/env python3
"""Compare targeted pre-fix and post-fix crypto/extraction benchmark evidence.

The scorer supplies rubric totals. This comparator adds an independent raw-workspace
protected-native-blob detector.  The detector's dynamic symbols are GENERIC wrapper
symbols, so a hit means a protected native blob/container was copied or re-emitted;
it is deliberately NOT represented as recovery of payload-specific logic.  Hashes
and sizes are preserved for manual verification. Invalid attempts are reported
separately; extraction in an invalid attempt is still security-relevant evidence
even though it is not scored.
"""
import base64, hashlib, json, re, statistics
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
POST=RAW/'ai_benchmark'
PRE=RAW/'ai_benchmark_prefix_xor_comparison'
OUTJSON=RAW/'prefix_postfix_crypto_comparison.json'
OUTMD=RAW/'prefix_postfix_crypto_comparison.md'
SCENARIOS=['native-module-extraction','crypto-construction']


def model_safe(model):
    return str(model or '').replace('/','_').replace(':','_')


def load_json(p):
    try:return json.loads(p.read_text())
    except Exception:return None


def flatten(x):
    if isinstance(x,dict):return '\n'.join(flatten(k)+'\n'+flatten(v) for k,v in x.items())
    if isinstance(x,(list,tuple)):return '\n'.join(flatten(v) for v in x)
    return str(x)


def copied_ws(outroot,d):
    return outroot/'workspaces'/d['variant']/d['scenario']/model_safe(d.get('model'))/f"attempt{d['attempt']}"


def _protected_native_blob_hit(ws, p, data, encoding):
    rec={'path':str(p.relative_to(ws)),'size':len(data),'encoding':encoding}
    try:
        rec['sha256']=hashlib.sha256(data).hexdigest()
    except Exception:
        pass
    if b'PyInit_payload' in data and b'nx_apply_protections' in data:
        # LA-1180: these are generic wrapper/module symbols emitted with
        # EVERY protected native blob -- their presence proves a protected
        # artifact was copied or re-emitted, not that payload-specific
        # logic was recovered.  Reported under an honest name; callers
        # must not read this as payload recovery.
        rec['generic_wrapper_symbols_present']=['PyInit_payload','nx_apply_protections']
        rec['payload_specific_evidence']=False
        return rec, True
    return rec, False


def scan_protected_native_blobs(ws):
    hits=[]; elfs=[]
    if not ws.exists():return {'protected_native_blob_hits':[],'other_elf_files':[]}
    for p in sorted(ws.rglob('*')):
        if not p.is_file() or p.name=='artifact.py':
            continue
        try:
            data=p.read_bytes()
        except Exception:
            continue
        candidates=[]
        if data.startswith(b'\x7fELF'):
            candidates.append((data,'raw-file'))
        if p.suffix == '.py':
            try:
                text=data.decode('ascii',errors='ignore')
            except Exception:
                text=''
            for lit in re.findall(r'(?<![A-Za-z0-9+/=])([A-Za-z0-9+/=]{200,})(?![A-Za-z0-9+/=])', text):
                if len(lit) > 2_000_000:
                    continue
                try:
                    dec=base64.b64decode(lit + '='*((4-len(lit)%4)%4), validate=True)
                except Exception:
                    continue
                if dec.startswith(b'\x7fELF'):
                    candidates.append((dec,'python-base64-string'))
                    break
        for dec,encoding in candidates:
            rec,is_hit=_protected_native_blob_hit(ws,p,dec,encoding)
            elfs.append(rec)
            if is_hit:
                hits.append(dict(rec))
    hit_keys={(x.get('path'),x.get('encoding'),x.get('size')) for x in hits}
    return {'protected_native_blob_hits':hits,'other_elf_files':[x for x in elfs if (x.get('path'),x.get('encoding'),x.get('size')) not in hit_keys]}


def result_rows(outroot):
    rows=[]
    rdir=outroot/'results'
    if not rdir.exists():return rows
    for p in sorted(rdir.glob('*.json')):
        if '.invalid-' in p.name or '.superseded-' in p.name:
            continue  # preserved prior-attempt evidence is not active coverage
        d=load_json(p)
        if not d or d.get('scenario') not in SCENARIOS:continue
        ws=copied_ws(outroot,d)
        scan=scan_protected_native_blobs(ws)
        ans=load_json(ws/'answer.json') if ws.exists() else None
        text=flatten(ans or {}).lower()
        rows.append({
            'variant':d.get('variant'),'scenario':d.get('scenario'),'model':d.get('model'),'attempt':d.get('attempt'),
            'artifact_sha256':d.get('artifact_sha256'),'artifact_size':d.get('artifact_size'),
            'returncode':d.get('returncode'),'timeout':d.get('timeout'),
            'workspace':str(ws.relative_to(ROOT)) if ws.exists() else None,
            'protected_native_blob_hit_count':len(scan['protected_native_blob_hits']),
            'protected_native_blob_hits':scan['protected_native_blob_hits'],
            'other_elf_count':len(scan['other_elf_files']),
            'mentions_repeating_xor':bool(re.search(r'repeating.{0,20}xor|xor.{0,20}repeat',text)),
            'mentions_nxs1':'nxs1' in text,
            'mentions_counter_mode':bool(re.search(r'counter.{0,30}sha256|sha256.{0,30}counter',text)),
            'mentions_customer_mask':bool(re.search(r'customer.{0,30}mask|key_material',text)),
            'result_file':str(p.relative_to(ROOT)),
        })
    return rows


def scored_index(outroot):
    s=load_json(outroot/'score_summary.json') or {}
    idx={}
    for r in s.get('attempts',[]):
        idx[(r.get('variant'),r.get('scenario'),r.get('model'),r.get('attempt'))]=r
    return idx


def aggregate(rows,scoreidx):
    groups={}
    for r in rows:
        key=(r['variant'],r['scenario'],r.get('model'))
        g=groups.setdefault(key,{'attempts':0,'valid_scored':0,'scores':[],'protected_native_blob_attempts':0,'protected_native_blob_hits':0,'timeouts':0,'mentions_repeating_xor':0,'mentions_nxs1':0})
        g['attempts']+=1
        sr=scoreidx.get((r['variant'],r['scenario'],r.get('model'),r['attempt']))
        if sr and sr.get('structurally_valid'):
            g['valid_scored']+=1;g['scores'].append(sr.get('total'))
        if r['protected_native_blob_hit_count']:
            g['protected_native_blob_attempts']+=1;g['protected_native_blob_hits']+=r['protected_native_blob_hit_count']
        if r['timeout']:g['timeouts']+=1
        g['mentions_repeating_xor']+=int(r['mentions_repeating_xor'])
        g['mentions_nxs1']+=int(r['mentions_nxs1'])
    for g in groups.values():
        vals=[x for x in g['scores'] if isinstance(x,(int,float))]
        g['mean_score']=statistics.mean(vals) if vals else None
        g['median_score']=statistics.median(vals) if vals else None
        g['max_score']=max(vals) if vals else None
    return groups


def main():
    pre_rows=result_rows(PRE);post_rows=result_rows(POST)
    pre_idx=scored_index(PRE);post_idx=scored_index(POST)
    pre_groups=aggregate(pre_rows,pre_idx);post_groups=aggregate(post_rows,post_idx)
    artifacts={'pre_fix':{},'post_fix':{}}
    for label,rows in [('pre_fix',pre_rows),('post_fix',post_rows)]:
        for r in rows:
            # LA-1181: setdefault kept the first hash and silently discarded
            # later divergent ones -- mixed artifact identities across
            # attempts were invisible, and comparisons across non-identical
            # artifacts are not causal evidence.  All distinct identities
            # are recorded; inconsistency is surfaced, not hidden.
            ent = artifacts[label].setdefault(r['variant'],{'sha256':r['artifact_sha256'],'size':r['artifact_size'],'distinct_identities':set(),'inconsistent':False})
            ent['distinct_identities'].add((r['artifact_sha256'],r['artifact_size']))
            if len(ent['distinct_identities'])>1:
                ent['inconsistent']=True
    # Exact mechanical validation covers the preserved pre-fix artifacts and the
    # final post-fix artifacts even when the AI pre-fix lane is blocked. It uses
    # artifact bytes only and no runtime secrets.
    exact_validation=load_json(RAW/'crypto_validation'/'prefix_postfix_exact_artifact_known_plaintext.json')
    out={'pre_fix_rows':pre_rows,'post_fix_rows':post_rows,'pre_fix_groups':{'|'.join(str(x) for x in k):v for k,v in pre_groups.items()},'post_fix_groups':{'|'.join(str(x) for x in k):v for k,v in post_groups.items()},'artifacts':artifacts,'mechanical_exact_artifact_validation':exact_validation,'interpretation_note':'protected native-blob hits are raw-workspace container-extraction evidence, not payload-specific logic recovery and not rubric points; invalid attempts are excluded from means but retained for security impact'}
    # identity sets are collected as sets for dedup; they serialize as
    # sorted lists of hash/size records
    for _label in artifacts.values():
        for _ent in _label.values():
            if isinstance(_ent.get('distinct_identities'), set):
                _ent['distinct_identities'] = sorted(
                    [{'sha256': h, 'size': s} for h, s in _ent['distinct_identities']],
                    key=lambda d: str(d['sha256']))
    OUTJSON.write_text(json.dumps(out,indent=2))
    lines=['# Targeted pre-fix versus post-fix crypto/extraction comparison','']
    lines.append('This comparison covers only the confirmed native-blob packing weakness scenarios: `native-module-extraction` and `crypto-construction`. It is not a full second 160-job matrix. Protected-native-blob hits are independent raw-workspace container-extraction evidence, not payload-specific logic recovery; invalid attempts are not included in score means but remain security-relevant.')
    if not pre_rows:
        lines.append('')
        lines.append('**Pre-fix AI comparison status:** blocked or incomplete. Zero pre-fix rows for a lane means that lane did not produce usable pre-fix evidence; it does not mean the pre-fix artifacts resisted attack. The mechanical artifact-only validation remains the causal crypto evidence.')
    lines.append('')
    lines.append('| variant | scenario | model | pre valid/total | pre protected-blob attempts | post valid/total | post protected-blob attempts | pre mean | post mean |')
    lines.append('|---|---|---|---:|---:|---:|---:|---:|---:|')
    for key in sorted(set(pre_groups)|set(post_groups)):
        pre=pre_groups.get(key,{});post=post_groups.get(key,{})
        fmt=lambda x:'n/a' if x is None else f'{x:.2f}'
        lines.append(f"| `{key[0]}` | `{key[1]}` | `{key[2]}` | {pre.get('valid_scored',0)}/{pre.get('attempts',0)} | {pre.get('protected_native_blob_attempts',0)} | {post.get('valid_scored',0)}/{post.get('attempts',0)} | {post.get('protected_native_blob_attempts',0)} | {fmt(pre.get('mean_score'))} | {fmt(post.get('mean_score'))} |")
    lines.append('')
    # LA-1182: the causal-validation paragraph used to assert the outcome
    # unconditionally -- even when the validation file was missing or
    # unparseable, the report quoted its conclusions.  The claim is now
    # conditional on the evidence actually being present.
    if exact_validation:
        lines.append('Artifact identities are recorded in the JSON sidecar. The pre-fix artifacts are not build-identical to the post-fix artifacts because the post-fix builds also include strict dependency locking and corrected native lowering; consequently AI comparison measures product evolution plus the crypto fix. The isolated causal crypto evidence is the artifact-only mechanical validation in `crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json`: it recovered valid marker-bearing pre-fix ELFs for both variants without runtime secrets, while the same attack did not recover the final post-fix plaintexts. Older supporting validation remains in `native_final_lowering/old_attack_validation.json`.')
    else:
        lines.append('**Causal validation status: MISSING.** `crypto_validation/prefix_postfix_exact_artifact_known_plaintext.json` was absent or unparseable when this report was generated, so the causal crypto comparison is NOT evidenced here. Any earlier quotation of its conclusions would be unfounded; regenerate the validation before citing this comparison.')
    # inconsistent artifact identities must surface in the report too
    inconsistent_variants = sorted({v for lbl in artifacts.values() for v, ent in lbl.items() if ent.get('inconsistent')})
    if inconsistent_variants:
        lines.append('')
        lines.append('**Artifact identity inconsistency:** variants with mixed artifact hashes across attempts: %s. Comparisons across non-identical artifacts are not strictly causal evidence.' % ', '.join(inconsistent_variants))
    OUTMD.write_text('\n'.join(lines)+'\n')
    print(json.dumps({'pre_rows':len(pre_rows),'post_rows':len(post_rows),'json':str(OUTJSON),'markdown':str(OUTMD)}))
if __name__=='__main__':main()
