#!/usr/bin/env python3
"""Classify NIXON/NX-looking names into actual environment reads vs constants/macros/test fixtures."""
import json, os, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
INV=json.loads((ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/live_inventory.json').read_text())
SKIP={'.git','build','re-bench','.pytest_cache','.mypy_cache','.ruff_cache','__pycache__','.mimosa'}
TEXT_EXT={'.py','.rs','.c','.cpp','.h','.hpp','.sh','.ps1','.yml','.yaml','.toml','.json','.md'}
files=[]
for dp,dn,fns in os.walk(ROOT):
    dn[:]=[d for d in dn if d not in SKIP]
    for fn in fns:
        p=Path(dp)/fn
        if p.suffix.lower() in TEXT_EXT or fn in {'Makefile','Dockerfile'}:
            files.append(p)
contents={}
for p in files:
    try: contents[p]=p.read_text(encoding='utf-8',errors='replace')
    except Exception: pass

def line_refs(name):
    rows=[]
    for p,t in contents.items():
        for i,line in enumerate(t.splitlines(),1):
            if name in line:
                rows.append((p.relative_to(ROOT).as_posix(),i,line.strip()))
    return rows

def classify(name):
    rows=line_refs(name)
    direct=[]; writes=[]; tests=[]; docs=[]; macros=[]; artifacts=[]
    # patterns indicating the process environment is actually interrogated
    direct_pats=[
        rf'os\.environ\.get\(["\']{re.escape(name)}["\']',
        rf'os\.getenv\(["\']{re.escape(name)}["\']',
        rf'os\.environ\[["\']{re.escape(name)}["\']\]',
        rf'os\.environ\.setdefault\(["\']{re.escape(name)}["\']',
        rf'environ\.get\(["\']{re.escape(name)}["\']',
        rf'std::env::var\(["\']{re.escape(name)}["\']',
        rf'env::var\(["\']{re.escape(name)}["\']',
        rf'getenv\(["\']{re.escape(name)}["\']',
        rf'GetEnvironmentVariable\(["\']{re.escape(name)}["\']',
        r'\$\{?' + re.escape(name) + r'\}?', # shell/workflow expansion (weak)
    ]
    write_pats=[
        rf'os\.environ\[["\']{re.escape(name)}["\']\]\s*=',
        rf'monkeypatch\.setenv\(["\']{re.escape(name)}["\']',
        rf'env\[["\']{re.escape(name)}["\']\]\s*=',
        rf'export\s+{re.escape(name)}\b',
        rf'{re.escape(name)}=',
    ]
    # LA-1157: a variable read ONLY in tests, docs or emitted artifact text
    # is not a production runtime dependency.  Direct reads from those
    # contexts are tracked separately and cannot promote the status to
    # actual-env-read on their own.
    def _nonproduction(fp):
        lf = fp.lower()
        return (lf.startswith('tests/') or '/tests/' in lf
                or 'test_' in os.path.basename(lf)
                or lf.startswith('docs/') or fp.endswith('.md'))
    prod_direct=[]
    for f,i,l in rows:
        lowf=f.lower()
        if any(re.search(p,l) for p in direct_pats):
            direct.append((f,i,l))
            if not _nonproduction(f):
                prod_direct.append((f,i,l))
        if any(re.search(p,l) for p in write_pats): writes.append((f,i,l))
        if lowf.startswith('tests/') or '/tests/' in lowf or 'test_' in os.path.basename(lowf): tests.append((f,i,l))
        if lowf.startswith('docs/') or f.endswith('.md'): docs.append((f,i,l))
        if re.search(r'#\s*(define|ifndef|endif)\b',l) or re.search(r'\bconst(expr)?\b',l): macros.append((f,i,l))
        if 'VARS[' in l or 'replace(' in l or 'placeholder' in l.lower(): artifacts.append((f,i,l))
    # Promote indirect names: constants assigned then read elsewhere is hard; label direct when
    # any reference line has environ/getenv or std::env even if formatting differs.
    environish=[r for r in rows if ('environ' in r[2] or 'getenv' in r[2] or 'std::env' in r[2] or 'setenv' in r[2])]
    # Exclude common false positives: macros/C symbols and embedded payload identifiers with no env-ish refs.
    if prod_direct:
        status='actual-env-read'
    elif direct:
        # reads exist but ONLY in non-production contexts
        status='nonproduction-context-read-only'
    elif environish:
        status='indirect-or-emitted-env-reference'
    elif macros and not writes:
        status='not-env-macro-or-generated-symbol'
    elif writes and not direct:
        status='written-or-test-fixture-only-no-live-read-found'
    elif docs and len(rows)==len(docs):
        status='documentation-only'
    else:
        status='unclassified-symbol-reference'
    return {
        'status':status,'reference_count':len(rows),'direct_reads':len(direct),'envish_refs':len(environish),
        'write_refs':len(writes),'test_refs':len(tests),'doc_refs':len(docs),'macro_refs':len(macros),
        'files':sorted({r[0] for r in rows}),
        'examples':[{'file':f,'line':i,'text':_redact_line(l)[:220]} for f,i,l in rows[:10]],
    }

def _redact_line(line):
    """LA-1158: example lines used to copy source verbatim into evidence --
    export assignments and embedded fallback keys became persistent
    benchmark artifacts.  Values after assignment operators in env-looking
    lines are masked; the structural content stays visible."""
    morphemes = ('KEY', 'TOKEN', 'SECRET', 'PASSWORD', 'PASS')

    def _mask(m):
        key = m.group(1)
        # only mask when the KEY NAME carries a credential morpheme --
        # ordinary assignments (count=42) stay readable.  Checking in code
        # rather than in the regex avoids the first-character consumption
        # trap that made start-of-name morphemes unmatchable.
        upper = key.upper()
        if not any(mp in upper for mp in morphemes):
            return m.group(0)
        return key + '<redacted-value>'

    quotes = chr(34) + chr(39)
    assign_re = (r'([A-Za-z_][A-Za-z0-9_]*\s*[=:]\s*)[' + quotes +
                 r']?[^\s' + quotes + r',]{4,}')
    line = re.sub(assign_re, _mask, line)
    return line


out={name:classify(name) for name in sorted(INV['environment'])}
summary={}
for v in out.values(): summary[v['status']]=summary.get(v['status'],0)+1
path=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/env_classification.json'
path.write_text(json.dumps({'summary':summary,'variables':out},indent=2,sort_keys=True))
print(json.dumps(summary,indent=2))
for status in sorted(summary):
 print('\n'+status)
 print(' '.join(k for k,v in out.items() if v['status']==status))
