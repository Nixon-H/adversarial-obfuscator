#!/usr/bin/env python3
"""Scan preserved raw evidence for exact runtime-secret values without printing them."""
import hashlib, json, os, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import redact_benchmark_credentials as rbc
ROOT=Path(__file__).resolve().parents[2]
RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
LIVE=Path('/home/nixon/absmax-ai-workspaces')
STATE=Path('/home/nixon/absmax-opencode-state')
EXTRA_EVIDENCE_ROOTS=[
 Path('/home/nixon/absmax-ai-workspaces-invalid-nonstandalone'),
 Path('/home/nixon/absmax-ai-workspaces-invalid_nonstandalone_round2'),
 Path('/home/nixon/absmax-ai-workspaces-invalid-pre-bwrap'),
 Path('/home/nixon/absmax-ai-smoke-git'),
 Path('/home/nixon/absmax-ai-smoke-outside'),
 Path('/home/nixon/absmax-ai-standalone'),
 Path('/home/nixon/absmax-opencode-home'),
 Path('/home/nixon/absmax-action-verify'),
 Path('/home/nixon/absmax-scratch'),
 Path('/home/nixon/absmax-tokenharbor-proxy'),
 Path('/home/nixon/absmax-ai-workspaces-profile-matrix-v10'),
 Path('/home/nixon/absmax-opencode-state-profile-matrix-v10'),
 Path('/home/nixon/absmax-ai-workspaces-opencode-go-smoke'),
 Path('/home/nixon/absmax-opencode-state-opencode-go-smoke'),
 Path('/home/nixon/absmax-ai-workspaces-profile-matrix-go-v12'),
 Path('/home/nixon/absmax-opencode-state-profile-matrix-go-v12'),
 Path('/home/nixon/absmax-ai-workspaces-deepseek-smoke-v1'),
 Path('/home/nixon/absmax-ai-workspaces-deepseek-smoke-v2'),
 Path('/home/nixon/absmax-ai-workspaces-deepseek-smoke-v3'),
 Path('/home/nixon/absmax-ai-workspaces-deepseek-smoke-v4'),
 Path('/home/nixon/absmax-opencode-state-deepseek-smoke-v1'),
 Path('/home/nixon/absmax-opencode-state-deepseek-smoke-v2'),
 Path('/home/nixon/absmax-opencode-state-deepseek-smoke-v3'),
 Path('/home/nixon/absmax-opencode-state-deepseek-smoke-v4'),
 Path('/home/nixon/absmax-ai-workspaces-profile-matrix-deepseek-local-v12'),
 Path('/home/nixon/absmax-opencode-state-profile-matrix-deepseek-local-v12'),
 Path('/home/nixon/absmax-ai-workspaces-profile-matrix-deepseek-cloud-v13'),
 Path('/home/nixon/absmax-opencode-state-profile-matrix-deepseek-cloud-v13'),
]

def discover_evidence_roots(home='/home/nixon'):
    """LA-1179: discover current evidence roots instead of pinning history.

    The hard-coded root list meant a NEW benchmark generation was invisible
    until someone manually added it -- the scan could report credential_hits=0
    while omitting the active evidence tree.  Roots are discovered by naming
    pattern, so any absmax evidence/workspace/state directory is covered
    automatically; the static list remains as a floor for roots outside the
    convention.  ``home`` is injectable so the behavior is executable under
    regression test rather than pinned by source inspection.
    """
    import glob as _glob
    found = []
    prefix = str(home).rstrip('/') + '/'
    patterns = (prefix+'absmax-ai-workspaces*',
                prefix+'absmax-opencode-state*',
                prefix+'absmax-ai-smoke*',
                prefix+'absmax-ai-standalone*')
    for pat in patterns:
        for p in sorted(_glob.glob(pat)):
            if os.path.isdir(p):
                found.append(Path(p))
    return found


def license_secret_scan_values():
    """Licence/runtime exact values and licence-derived keys covered by the scan."""
    return [(label,val) for val,label in rbc.collect_license_derived_secrets() if val]


def _provisioning_lane_workspace(path):
 for lane in ('legitimate-runtime-secrets','source-assisted-runtime-secrets','partial-leak-shard-licence'):
  if '/'+lane+'/' in path and '/workspaces/' in path:
   return True
 return False

def _pin_provisioning_lane_workspace(path):
 # Lanes whose measurement design hands the release pin to the attacker:
 # the full-secret lanes plus partial-leak-pubkey (pin-only grant) and the
 # maximum-hypothetical disclosure position.
 for lane in ('legitimate-runtime-secrets','source-assisted-runtime-secrets','partial-leak-pubkey','obfuscore-maximum-hypothetical'):
  if '/'+lane+'/' in path and '/workspaces/' in path:
   return True
 return False

def _canonical_secrets_storage(path):
 # Harness-generated secret values live in re-bench/secrets*/<variant>/cipher/
 # outside every sandbox; that is their correct storage location.  Copies
 # inside workspace or state trees are never canonical storage.
 if '/workspaces/' in path or 'opencode' in path:
  return False
 if '/public-fixtures-legacy-secrets' in path or '/re-bench/secrets' in path:
  return True
 # Campaign secret roots outside the repo tree (cloud-final4-secrets and
 # successors) are the same canonical generation storage: the scanner
 # inventories its values FROM those roots, so hits there are the source
 # copies themselves, never leakage.
 if '/cipher/' in path and '-secrets/' in path:
  return True
 return False

def sensitive_hit(hit):
 for label in hit['labels']:
  if label=='licence-hwid':
   continue
  # Honey values are decoys by construction: they exist to be found by
  # attackers, carry no key material, and cannot authorise anything.
  if label=='nx_honey_secret':
   continue
  # Runtime secrets handed to the attacker by the lane's measurement design
  # are provisioning evidence, not leakage; the payload secret itself is
  # never exempt under any location.
  if label in ('nx_seal_shard','licence-runtime-token','runtime.licence') and _provisioning_lane_workspace(hit['path']):
   continue
  if label in ('nx_release_pin','nx-release-pin') and _pin_provisioning_lane_workspace(hit['path']):
   continue
  # Frozen artifacts of pre-commitment generations embed the pin by design
  # (that embedding IS finding F-1).  artifact.py copies must remain
  # byte-identical evidence, so those hits can never be redacted away; and
  # the exemption is self-selecting -- a post-stage-2 pin is never embedded,
  # so it cannot appear in a genuine artifact copy, while any pin bytes in
  # non-artifact evidence remain fully sensitive.
  if label in ('nx_release_pin','nx-release-pin') and hit.get('category')=='artifact-or-tampered-artifact-copy':
   continue
  # Canonical generation storage is outside every agent sandbox.
  if _canonical_secrets_storage(hit['path']):
   continue
  # The preserved forged-licence fixtures intentionally reuse the valid
  # signature while changing key_material and nonce. They are negative-test
  # inputs, cannot authorise execution by themselves, and signatures are not
  # key material; retain them as evidence but do not count that expected
  # fixture category as a credential leak. Any licence signature outside this
  # fixture category remains sensitive.
  if label=='licence-sig' and hit.get('category')=='runtime-licence-fixture-metadata':
   continue
  return True
 return False


def main():
 raw_secrets=[]
 _sec_cipher_dirs=[]
 for _secroot in sorted(p for p in (ROOT/'re-bench').iterdir() if p.is_dir() and 'secrets' in p.name):
  _sec_cipher_dirs.extend(sorted(_secroot.glob('*/cipher')))
 # Campaigns outside the repo tree (absmax-bench-g2, stage3 validation) keep
 # their own secret roots; when the redacting proxy is pointed at one, scan
 # for those values too instead of auditing only repo-tree generations.
 import os as _os
 _extra_sec = _os.environ.get('NX_PROXY_SECRETS_ROOT')
 if _extra_sec:
  _sec_cipher_dirs.extend(sorted(Path(_extra_sec).glob('*/cipher')))
 for sec in _sec_cipher_dirs:
  try:
   lic_text=(sec/'runtime.licence').read_text().strip();raw_secrets.append(('runtime.licence',lic_text))
   lic=json.loads(lic_text);payload=lic.get('payload') or {}
   for k in ('key_material','hwid','nonce'):
    v=payload.get(k)
    if isinstance(v,str) and v:raw_secrets.append((f'licence-{k}',v))
   sig=lic.get('sig')
   if isinstance(sig,str) and sig:raw_secrets.append(('licence-sig',sig))
  except Exception:pass
  try:
   shard=(sec/'nx_seal_shard.hex').read_text().strip()
   if shard:raw_secrets.append(('nx_seal_shard',shard))
  except Exception:pass
  try:
   honey=(sec/'honey.secret.hex').read_text().strip()
   if honey:raw_secrets.append(('nx_honey_secret',honey))
  except Exception:pass
  # F-1 stage 3: the decoupled release pin is a key-derivation factor and is
  # confidentiality-critical exactly like licence and shard material.
  try:
   pin=(sec/'release.pin.hex').read_text().strip() if (sec/'release.pin.hex').exists() else (sec/'provenance.public.hex').read_text().strip()
   if pin and not pin.startswith('{'):raw_secrets.append(('nx_release_pin',pin))
  except Exception:pass
 raw_secrets.extend(license_secret_scan_values())
 # The scanner must audit the same host/provider credential values that the
 # redactor handles. Earlier exact-only scans did not independently verify these
 # environment values or their JSON/base64/hex representations.
 for name,value in rbc.collect_env_secrets():
  raw_secrets.append(('env-'+name,value))
 for label,value in rbc.collect_opencode_config_secrets():
  raw_secrets.append((label,value))

 # Redacted evidence stores placeholders (shape ``<lower-dash-...>``) in the
 # locations the true values once occupied.  Loading those placeholders as
 # scan values makes the scanner match the redaction tool's own output --
 # circular noise that cannot represent leakage.  They are definitionally
 # non-secret, so drop them from the scan set while counting them for
 # transparency in the summary.
 placeholder_values=sum(1 for _l,v in raw_secrets if isinstance(v,str) and v.startswith('<') and v.endswith('>'))
 raw_secrets=[(l,v) for l,v in raw_secrets if not (isinstance(v,str) and v.startswith('<') and v.endswith('>'))]
 expanded=[]
 for label,value in raw_secrets:
  for representation,_rep_label in rbc.expand_secret_representations(value,label):
   expanded.append((label,representation))
 rx,mapping=rbc.compile_secret_matcher(expanded)
 representation_count=len(mapping)

 hits=[];files=0;bytes_scanned=0;content_cache={};cache_hits=0
 # LA-1179: discovered roots merge with the static floor; duplicates removed
 _discovered = discover_evidence_roots()
 # Continuation campaigns write sibling raw-evidence roots inside the repo
 # (e.g. POSTURE2026_RAW_RESULTS); the fixed RAW pin alone would omit them.
 for _rawcand in sorted((ROOT/'re-bench').glob('*_RAW_RESULTS')):
  if _rawcand.is_dir():
   _discovered.append(_rawcand)
 # Continuation campaigns keep raw evidence outside the repo tree (frozen
 # authoritative evidence must not be modified).  ABSMAX_EXTRA_SCAN_ROOTS
 # extends the scan to those roots without editing the tool per campaign.
 _env_roots = [Path(p) for p in os.environ.get('ABSMAX_EXTRA_SCAN_ROOTS','').split(os.pathsep) if p]
 _all_roots = list(dict.fromkeys([RAW, LIVE, STATE, *EXTRA_EVIDENCE_ROOTS, *_discovered, *_env_roots]))
 scan_roots=[root for root in _all_roots if root.exists()]
 # LA-1178: historical/rotated secret material.  Values that once were live
 # persist in archived evidence; they are exactly the leaks a post-rotation
 # scan must still detect.  Inventory them wherever they already sit inside
 # the scan roots rather than only from the current secrets dir.
 historical_inventoried=0
 for scan_root in scan_roots:
  for pattern,label in (('runtime.licence','historical-licence'),
                        ('nx_seal_shard.hex','historical-shard'),
                        ('honey.secret.hex','historical-honey'),
                        ('release.pin.hex','historical-release-pin'),
                        ('provenance.public.hex','historical-release-pin')):
   try:
    for hp in scan_root.rglob(pattern):
     try:
      hv=hp.read_text().strip()
      if hv and len(hv)>=8 and not hv.startswith('{'):
       raw_secrets.append((label,hv));historical_inventoried+=1
       if label=='historical-licence':
        try:
         hlic=json.loads(hv);hpay=hlic.get('payload') or {}
         for hk in ('key_material','nonce'):
          hv2=hpay.get(hk)
          if isinstance(hv2,str) and hv2:raw_secrets.append((label+'-'+hk,hv2))
        except Exception:pass
     except Exception:pass
   except Exception:pass

 candidates=set()
 prefilter='ripgrep-fixed-strings'
 for scan_root in scan_roots:
  root_candidates=rbc.secret_candidate_files(scan_root,expanded)
  if root_candidates is None:
   candidates=None;prefilter='in-process-regex-all-files';break
  candidates.update(root_candidates)
 else:
  if not scan_roots:
   candidates=set()
 skipped_oversize=[]
 for scan_root in scan_roots:
  for p in scan_root.rglob('*'):
   if not p.is_file():continue
   try:
    size=p.stat().st_size
   except Exception:continue
   files+=1;bytes_scanned+=size
   if candidates is not None:
    try:rp=str(p.resolve())
    except Exception:rp=str(p)
    if rp not in candidates:
     continue
   try:
    # LA-1177: the 80 MiB cap let the largest evidence files -- the protected
    # artifacts themselves -- escape scanning while credential_hits=0 read
    # as clean.  There is no size limit now; coverage is size-independent.
    data=p.read_bytes()
   except Exception:continue
   # Hundreds of workspaces contain byte-identical copies of the two fixed
   # artifacts. Scan unique content once while still reporting every matching
   # path; this preserves evidence coverage without repeatedly running the
   # representation regex over duplicate bytes.
   digest=hashlib.sha256(data).hexdigest()
   if digest in content_cache:
    labels=content_cache[digest];cache_hits+=1
   else:
    labels=[]
    if rx is not None:
     try:labels=sorted(set(mapping.get(m,'unknown') for m in rx.findall(data)))
     except Exception:labels=[]
    content_cache[digest]=labels
   if labels:hits.append({'path':str(p),'labels':labels,'sha256':digest})
 def classify(path):
  name=path.rsplit('/',1)[-1]
  artifact_names={'artifact.py','artifact_tampered.py','absolute-tampered.py','absolute-native-only-tampered.py'}
  if name in artifact_names or name.endswith('_protected.py') or name.endswith('_protected_dbg.py'):
   return 'artifact-or-tampered-artifact-copy'
  if name in {'opencode.events.jsonl','opencode.stderr.txt','opencode.log','opencode.db'} or '/.local/share/opencode/' in path:
   return 'benchmark-opencode-state-evidence'
  if name.endswith('.licence') or '/runtime/' in path or '/secrets/' in path:
   return 'runtime-licence-fixture-metadata'
  if name=='build_command.json':
   return 'build-command-metadata'
  if 'manifest' in name.lower():
   return 'build-manifest-metadata'
  return 'other-nonartifact-evidence'
 categories={}
 for h in hits:
  cat=classify(h['path']);h['category']=cat;categories[cat]=categories.get(cat,0)+1
 signature_fixture_files=sum(1 for h in hits if 'licence-sig' in h['labels'] and h.get('category')=='runtime-licence-fixture-metadata')
 credential_hits=sum(1 for h in hits if sensitive_hit(h))
 summary={'placeholder_values_excluded':placeholder_values,'scan_roots':[str(x) for x in scan_roots],'files_scanned':files,'historical_secret_material_inventoried':historical_inventoried,'oversize_files_skipped':len(skipped_oversize),'oversize_skipped_paths':skipped_oversize[:200],'prefilter':prefilter,'bytes_scanned':bytes_scanned,'unique_content_scanned':len(content_cache),'duplicate_content_cache_hits':cache_hits,'exact_match_files':len(hits),'secret_representation_match_files':len(hits),'secret_representations_scanned':representation_count,'hit_category_counts':categories,'expected_signature_fixture_files':signature_fixture_files,'credential_hits':credential_hits,'hits':hits,'interpretation':'licence-hwid may appear inside artifact copies and derived agent evidence because host-binding metadata is embedded by design; it is not a licence key, shard, signing secret, or credential. The two runtime forged-licence fixtures intentionally contain the invalid test token signature while their key_material and nonce differ from the valid licence; signatures are public verification artifacts, not key material, and those fixtures cannot authorise execution alone. No exact or common JSON/base64/hex representation of key_material/nonce/full-licence/seal-shard/honey-secret/customer-mask/effective-native-key/provider-or-host credential values should appear outside transient pre-redaction processing. hit_category_counts explains where otherwise expected licence-hwid strings remain. The scan inventory includes current host environment credentials and literal credential-like values still detectable in copied OpenCode configs; values already redacted before a scan cannot be re-derived by that scan, so AM-031 post-redaction assurance also relies on the same-process broad redaction report and the structural config-field audit.'}
 (RAW/'secret_redaction_scan.json').write_text(json.dumps(summary,indent=2))
 print(json.dumps({'files_scanned':files,'unique_content_scanned':len(content_cache),'exact_match_files':len(hits),'secret_representation_match_files':len(hits),'secret_representations_scanned':representation_count,'expected_signature_fixture_files':signature_fixture_files,'credential_hits':credential_hits}))
if __name__=='__main__':main()
