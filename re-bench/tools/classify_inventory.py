#!/usr/bin/env python3
"""Evidence-bounded classification of the live CLI/environment inventory.

This is a static reachability triage, not a claim of runtime activation. Each row
keeps parser/source evidence; comments in the final report explain the categories.
"""
import json,re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
INV=json.loads((RAW/'live_inventory.json').read_text())
ENVCL=json.loads((RAW/'env_classification.json').read_text())['variables']
DOC=(ROOT/'docs/MAXIMUM_SECURITY.md').read_text(encoding='utf-8',errors='replace')

def flags_in_doc():
 return set(re.findall(r'(?<![\w-])--[a-zA-Z][a-zA-Z0-9-]+',DOC))
DOCFLAGS=flags_in_doc()
PARSERFLAGS=set()
for rows in INV['cli'].values():
 for r in rows:
  PARSERFLAGS.update(f for f in r['flags'] if f.startswith('--'))

# Manual security semantics for flags whose safety is not neutral. Everything else is
# classified from parser path plus whether the live parser routes it into a consumed namespace.
unsafe_pipeline={'--fast','--no-anti-rea','--debug-dump-raw','--no-section-split','--no-split-bootstrap'}
redundant_pipeline={'--anti-rea','--strict-detections'}
partial_pipeline={'--tor','--tor-proxy','--bind','--private-key','--cf-token','--cf-account','--public','--resume'}
# Native pipeline flags. The namespaces are consumed in scripts/build.py; access is deliberately refused.
unsafe_build={'--no-anti-rea','--include-original','--force-output','--skip','--exclude','--diagnostic'}
partial_build={'--optimize','--audit','--research','--validate','--package','--sign-key-env'}

def cli_rows():
 rows=[]
 for mod,rs in INV['cli'].items():
  for r in rs:
   longflags=[f for f in r['flags'] if f.startswith('--')]
   if not longflags and r['flags']:
    status='implemented' if r['flags'][0]=='source' else 'implemented'
    cat_reason='positional input consumed by its subcommand'
   elif not longflags:
    continue
   else:
    lf=longflags[0]
    if mod.endswith('pipeline'):
     if lf in unsafe_pipeline: status='unsafe'
     elif lf in redundant_pipeline: status='redundant'
     elif lf in partial_pipeline: status='partially implemented'
     elif lf in {'--access','--licence','--web3','--transforms','--package','--lowering'}: status='implemented'
     else:
      # LA-1166: parser existence is not evidence a flag changes the
      # artefact.  Unknown flags are honestly unverified, not implemented.
      status='unverified'
     cat_reason='live pipeline parser; namespace routing/execution evidence requires per-feature runtime tests'
    else:
     if lf=='--access': status='parsed but unreachable'; cat_reason='accepted then deliberately refused in scripts/build.py because it is loader-only'
     elif lf in unsafe_build: status='unsafe'; cat_reason='implemented weakening/diagnostic control in native build pipeline'
     elif lf in partial_build: status='partially implemented'; cat_reason='namespace implemented, but selected subfeatures include report/research sidecars rather than artefact protection'
     else: status='unverified'; cat_reason='LA-1166: parsed by scripts/build.py but consumption evidence not established -- honest default is unverified, not implemented'
   rows.append({'module':mod,'line':r['line'],'flags':r['flags'],'dest':r.get('dest'),'default':r.get('default'),'action':r.get('action'),'status':status,'classification_basis':cat_reason,'documented_in_maximum_security':any(f in DOCFLAGS for f in longflags)})
 return rows

# Environment variables. Start with the evidence-based scan, then correct false positives
# and known indirect constant reads. Status meanings are the user-requested categories.
not_env=set()
for n,v in ENVCL.items():
 if v['status']=='not-env-macro-or-generated-symbol': not_env.add(n)
not_env.update(['NIXON_HEADER','NIXON_PROTECTED','NIXON_TYPE_MAP','NIXON_TYPE_PATTERN','NIXON_TAMPER_PROBE','NIXON_TIMING_BENCHMARK_PAYLOAD_2024','NX_PATCH_','NX_SB_','NX_SB_FRAG','NX_LC','NX_SHARD','NX_TEST_SEAL_SHARD'])
# Aliases/indirections that are truly live.
implemented_extra={'NIXON_ARTIFACT_ED25519_KEY','NIXON_ARTIFACT_ED25519_KEYS','NIXON_ARTIFACT_ED25519_PUBKEY','NIXON_AUDITHOOK_PLANT_OFF','NIXON_LICENCE_PRIVATE_KEY','NIXON_REMOTE_URL','NIXON_ARTIFACT_KEY_HEX','NIXON_SIGN_KEY','NIXON_SEED','NIXON_TEST_PKG_KEY'}
unsafe_env={'NIXON_ALLOW_SKIP','NIXON_CI','NIXON_VERIFY_SKIP_VERSION_CHECK','NIXON_DUMP_RAW','NIXON_LADDER_DEBUG','NIXON_KERNEL_FAST_DEBUG','NIXON_SNAPSHOT_OFF','NIXON_STDLIB_AUDIT_OFF','NX_HANG_TRACE','NIXON_TRACEBACKS','NIXON_MEM_REPORT'}
partial_env={'NIXON_AI_TOOL_COST','NIXON_ANALYST_COST','NIXON_BENCH_LICENCE','NIXON_E2E_NATIVE','NIXON_TEST_TIMEOUT','NX_BUILD_TIMEOUT','NX_CET_OUTDIR','NX_ENF_SO','NX_EXTRA_FLAGS','NX_FUZZ_SECONDS','NX_FUZZ_TARGET','NX_MACHO_OUTDIR','NX_OPT_LEVEL','NX_PAYLOAD','NX_PAYLOAD_NEEDLES','NX_RUN_TIMEOUT','NX_SECTIONS','NX_VARS_RECORD','NX_WATERMARK','NX_ZIPS','NIXON_ATTEST_MASTER_SECRET','NIXON_ORAM_SEED','NIXON_REMOTE_PYTHON','NIXON_REMOTE_SECRET','NIXON_REMOTE_UNLOCK_ENROLL','NIXON_REMOTE_UNLOCK_TRANSPORT','NIXON_TEE_TYPE','NIXON_REQUIRE_FARM_ATTEST','NIXON_REQUIRE_ARTEFACTS','NIXON_PORT_ENTANGLE_SEED','NIXON_REMOTE_URL'}
inert_env={'NIXON_CHAIN_SECRET'}
redundant_env={'NIXON_SIGN_KEY':'redundant alias in artifact-signing key search order','NIXON_ARTIFACT_KEY_HEX':'redundant legacy alias in artifact-signing key search order','NIXON_SEED':'redundant fallback seed alias; explicit --seed wins'}

def env_rows():
 rows=[]
 for n,e in sorted(INV['environment'].items()):
  ev=ENVCL.get(n,{})
  # LA-1167: the manual lists below are ASSERTIONS, not evidence.  Each row
  # now records which authority classified it, and a scan result that
  # contradicts the assertion is surfaced instead of silently overridden.
  evidence_class=None
  if n in not_env:
   st='not an environment variable'; basis='macro, generated symbol, payload identifier, or test literal; no process-environment read found'
   evidence_class='scan-derived'
  elif n in inert_env:
   st='inert'; basis='manual assertion: mentioned in source as deliberately not emitted; not independently verified per-variable'
   evidence_class='manual-assertion'
  elif n in unsafe_env:
   st='unsafe'; basis='manual assertion: weakening/diagnostic/bypass control; must be excluded from production'
   evidence_class='manual-assertion'
  elif n in redundant_env:
   st='redundant'; basis='manual assertion: '+redundant_env[n]
   evidence_class='manual-assertion'
  elif n in partial_env:
   st='partially implemented'; basis='manual assertion: benchmark/test/research/platform tooling or incomplete feature path'
   evidence_class='manual-assertion'
  elif n in implemented_extra or ev.get('status')=='actual-env-read' or ev.get('status')=='indirect-or-emitted-env-reference':
   st='implemented'; basis='live direct or constant-indirect environment read in production/build/runtime code'
   evidence_class=('scan-derived' if ev.get('status') in ('actual-env-read','indirect-or-emitted-env-reference') else 'manual-assertion')
  elif ev.get('status')=='written-or-test-fixture-only-no-live-read-found':
   st='inert'; basis='written or referenced but no live read found in the scanned tree'
   evidence_class='scan-derived'
  else:
   st='documented but absent'; basis='textual reference only; no implementation evidence found'
   evidence_class='scan-derived'
  # contradiction: a manual assertion of implemented/partial while the scan
  # found NO live read is exactly the overstatement this inventory exists
  # to prevent -- surfaced per row and counted in the summary.
  scan=ev.get('status')
  contradiction=False
  if evidence_class=='manual-assertion' and scan in (None,'documentation-only','unclassified-symbol-reference','nonproduction-context-read-only'):
   contradiction=True
  rows.append({'name':n,'status':st,'classification_basis':basis,'evidence_class':evidence_class,'scan_contradicts_assertion':contradiction,'scan_status':ev.get('status'),'files':e.get('files',[])[:20],'examples':e.get('references',[])[:5]})
 return rows

cli=cli_rows(); env=env_rows()
doc_absent=sorted(DOCFLAGS-PARSERFLAGS)
parser_undoc=sorted(PARSERFLAGS-DOCFLAGS)
# Distinguish old standalone spellings that now exist as unified suboptions.
unified_sub=set()
for spec in INV['unified_specs'].values():
 if isinstance(spec,dict): unified_sub.update('--'+k for k in spec)
legacy_unified=sorted(x for x in doc_absent if x in unified_sub or x.lstrip('-') in {k for spec in INV['unified_specs'].values() if isinstance(spec,dict) for k in spec})
true_absent=sorted(x for x in doc_absent if x not in legacy_unified)
summary={
 'cli_total_rows':len(cli),'cli_status_counts':{},'env_total_names':len(env),'env_status_counts':{},
 'documented_standalone_flags_absent_count':len(doc_absent),'documented_flags_now_unified_suboptions':legacy_unified,
 'documented_flags_absent_no_live_parser':true_absent,'parser_flags_not_in_maximum_security_doc':parser_undoc,
 'historical_discrepancy_recheck':'live scan: 148 textual NIXON/NX names, but many are macros/generated symbols; see env rows for exact status. Parser/document comparison yields 17 parser flags absent from the preserved reference doc, not the historical 15, because the live parser and stale doc differ.',
}
for r in cli: summary['cli_status_counts'][r['status']]=summary['cli_status_counts'].get(r['status'],0)+1
for r in env: summary['env_status_counts'][r['status']]=summary['env_status_counts'].get(r['status'],0)+1
summary['env_assertion_scan_contradictions']=sum(1 for r in env if r.get('scan_contradicts_assertion'))
summary['env_manual_assertion_count']=sum(1 for r in env if r.get('evidence_class')=='manual-assertion')
out={'summary':summary,'cli':cli,'environment':env}
(RAW/'inventory_classification.json').write_text(json.dumps(out,indent=2,sort_keys=True))
print(json.dumps(summary,indent=2))
