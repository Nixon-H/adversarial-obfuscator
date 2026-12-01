#!/usr/bin/env python3
"""Audit copied OpenCode config files for literal credential-like fields.

Reports counts and paths only; never prints field values. Environment-variable
references are configuration references, not literal secrets.
"""
import json, re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
OUT=RAW/'ai_benchmark'/'opencode_config_secret_field_audit.json'
ROOTS=[
 RAW,
 Path('/home/nixon/absmax-ai-workspaces'),
 Path('/home/nixon/absmax-opencode-state'),
 Path('/home/nixon/absmax-ai-workspaces-invalid-nonstandalone'),
 Path('/home/nixon/absmax-ai-workspaces-invalid_nonstandalone_round2'),
 Path('/home/nixon/absmax-ai-workspaces-invalid-pre-bwrap'),
 Path('/home/nixon/absmax-opencode-home'),
 Path('/home/nixon/absmax-action-verify'),
]
SENSITIVE={'apikey','api_key','authorization','auth_token','auth-token','access_token','access-token','token','secret','password','x-opencode-org-id'}
NONSECRET_DUMMY_VALUES={'credential-isolated-local-proxy'}

def env_expression(value):
    return bool(re.fullmatch(r'\{env:[A-Z0-9_]+\}|\$\{[A-Z0-9_]+\}|\$[A-Z0-9_]+',value))

def walk(obj,path='',rows=None):
    if rows is None: rows=[]
    if isinstance(obj,dict):
        for key,val in obj.items():
            child=f'{path}.{key}' if path else str(key)
            if isinstance(val,str) and str(key).lower() in SENSITIVE:
                if val.startswith('<redacted-'):
                    state='redacted-placeholder'
                elif env_expression(val):
                    state='environment-reference'
                elif val in NONSECRET_DUMMY_VALUES:
                    state='intentional-local-proxy-dummy'
                elif len(val)>=8:
                    state='literal-sensitive-value'
                else:
                    state='short-or-empty'
                rows.append({'field_path':child,'state':state,'length':len(val)})
            walk(val,child,rows)
    elif isinstance(obj,list):
        for idx,val in enumerate(obj):
            walk(val,f'{path}[{idx}]',rows)
    return rows

def main():
    files=[];counts={};literal=[]
    for root in ROOTS:
        if not root.exists(): continue
        for p in root.rglob('opencode.json'):
            if not p.is_file(): continue
            try: data=json.loads(p.read_text())
            except Exception: continue
            rows=walk(data)
            if not rows: continue
            rec={'path':str(p),'fields':rows}
            files.append(rec)
            for row in rows:
                counts[row['state']]=counts.get(row['state'],0)+1
                if row['state']=='literal-sensitive-value':
                    literal.append({'path':str(p),'field_path':row['field_path'],'length':row['length']})
    out={'files_with_sensitive_fields':len(files),'state_counts':counts,'literal_sensitive_field_count':len(literal),'literal_sensitive_fields':literal,'files':files,
         'interpretation':'literal-sensitive-value count must be zero in preserved copied benchmark configs; environment references are not embedded secrets'}
    OUT.write_text(json.dumps(out,indent=2)+'\n')
    print(json.dumps({'files_with_sensitive_fields':len(files),'state_counts':counts,'literal_sensitive_field_count':len(literal),'output':str(OUT)}))
if __name__=='__main__': main()
