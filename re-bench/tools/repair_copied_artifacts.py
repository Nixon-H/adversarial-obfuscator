#!/usr/bin/env python3
"""Repair copied workspace artifact.py files so they are byte-identical evidence.

Early sanitize logic redacted HWID strings inside copied artifact.py files. The
live agents received the correct unmodified artifact; only the preserved copies
were altered. This tool restores the exact artifact identified by each result
record and verifies every repaired copy by SHA-256. It never alters answer files,
event logs, or the live workspaces.
"""
import hashlib,json,shutil,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'


def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def artifact_map():
    out={}
    for v in ('absolute-native-only','absolute'):
        for label,p in [('current',RAW/'builds'/v/'cipher/artifact.py'),('pre_fix',RAW/'builds'/v/'cipher/pre_fix/artifact.py')]:
            if p.exists():out[(v,sha(p))]={'path':p,'label':label}
    return out

def repair_root(root):
    amap=artifact_map();rows=[];errors=[];skipped_no_workspace=[]
    for rp in sorted((root/'results').glob('*.json')):
        if '.invalid-' in rp.name or '.superseded-' in rp.name:
            continue  # preserved evidence is immutable -- never 'repair' it,
            # and its reconstructed workspace path would belong to the
            # successor attempt anyway
        try:d=json.loads(rp.read_text())
        except Exception:continue
        key=(d.get('variant'),d.get('artifact_sha256'))
        ent=amap.get(key)
        if not ent:
            errors.append({'result':str(rp),'error':'no artifact source for recorded hash','variant':key[0],'artifact_sha256':key[1]});continue
        # prefer the record's own workspace field over reconstructing the
        # path: reconstruction is wrong for any record whose evidence was
        # moved aside (and silently targets the successor attempt's copy).
        if d.get('workspace'):
            ws=Path(d['workspace'])
        else:
            ws=root/'workspaces'/str(d.get('variant'))/str(d.get('scenario'))/str(d.get('model')).replace('/','_').replace(':','_')/f"attempt{d.get('attempt')}"
        dst=ws/'artifact.py'
        if not dst.exists():
            if not d.get('workspace') and d.get('harness_error'):
                skipped_no_workspace.append({'result':str(rp),'harness_error':d.get('harness_error'),'reason':'harness blocked before workspace creation; no artifact copy expected'})
            else:
                errors.append({'result':str(rp),'error':'copied artifact missing','workspace':str(ws)})
            continue
        before=sha(dst)
        if before!=key[1]:
            # LA-1147: the workspace copy is evidence of what the model
            # actually produced; the result record's hash is mutable
            # metadata.  Overwriting divergent content destroys evidence
            # whenever the metadata is wrong.  Preserve the pre-repair
            # bytes under their own hash before any overwrite.
            evidence = dst.parent / ("pre-repair-" + (before or "missing") + ".py")
            if before and not evidence.exists():
                shutil.copy2(dst, evidence)
            shutil.copy2(ent['path'],dst)
        after=sha(dst)
        rows.append({'result':str(rp.relative_to(ROOT)),'workspace':str(ws.relative_to(ROOT)),'artifact_label':ent['label'],'sha256_before':before,'sha256_after':after,'matches_result_hash':after==key[1],'changed':before!=after})
    mismatches=[r for r in rows if not r['matches_result_hash']]
    return {'root':str(root),'copies':len(rows),'changed':sum(r['changed'] for r in rows),'mismatches':mismatches,'errors':errors,'skipped_no_workspace':skipped_no_workspace,'rows':rows}

def main():
    roots=[RAW/'ai_benchmark']
    pre=RAW/'ai_benchmark_prefix_xor_comparison'
    if pre.exists():roots.append(pre)
    reports=[repair_root(r) for r in roots if r.exists()]
    out={'generated_at':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'reports':reports,'note':'artifact.py copies restored to the exact hash recorded in result metadata; non-artifact answer/event files are untouched'}
    dest=RAW/'copied_artifact_repair_report.json'
    dest.write_text(json.dumps(out,indent=2))
    summary={'roots':len(reports),'copies':sum(r['copies'] for r in reports),'changed':sum(r['changed'] for r in reports),'mismatches':sum(len(r['mismatches']) for r in reports),'errors':sum(len(r['errors']) for r in reports),'skipped_no_workspace':sum(len(r.get('skipped_no_workspace',[])) for r in reports)}
    print(json.dumps(summary,indent=2))
    # LA-1148: mismatches and errors used to return exit 0, so automation
    # read a failed repair as a passed evidence-integrity gate.  The gate
    # now means what it says.
    if summary['mismatches'] or summary['errors']:
        return 2
    return 0
if __name__=='__main__':
    import sys
    sys.exit(main())
