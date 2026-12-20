#!/usr/bin/env python3
"""Exact-match redaction of host/provider credential environment values from benchmark evidence.

Never prints secret values. Writes machine-readable counts and file paths only.
"""
import ast, base64, hashlib, json, os, re, shutil, subprocess
from pathlib import Path

# LA-1208/1209: collection outcomes must be visible.  The inventory function's
# return shape is consumed in several places, so failures and derivation
# bases accumulate here and surface in the redaction report.
COLLECTION_STATE={'failures':[],'derivation_notes':[]}

ROOT=Path(__file__).resolve().parents[2]
AI=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/ai_benchmark'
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
SENSITIVE_NAME_PARTS=('API_KEY','AUTH_TOKEN','ACCESS_TOKEN','SECRET','PASSWORD','CREDENTIAL','PRIVATE_KEY')
EXTRA_NAMES={'TOKENHARBOR_API_KEY','OPENCODE_API_KEY','ANTHROPIC_AUTH_TOKEN','BRIDGE_AUTH_TOKEN','SCRAPLING_MCP_AUTH_TOKEN','COPILOT_PROVIDER_API_KEY','SSH_AUTH_SOCK'}


def expand_secret_representations(value, label):
    """Return exact secret representations likely to appear in JSONL/tool output.

    Raw multiline licence files do not appear byte-for-byte inside JSON event
    payloads: newlines and quotes are JSON-escaped. Redacting only the raw file
    therefore leaves a partial licence in evidence or provider-bound traffic.
    This helper expands exact literal, JSON-escaped, hexadecimal, and base64
    representations without ever printing the underlying value.
    """
    if not isinstance(value,str) or len(value)<8:
        return []
    out=[(value,label)]
    try:
        js=json.dumps(value)
        # The escaped inner form is sufficient for JSON strings and preserves
        # the surrounding quotes/structure when redacted.
        out.append((js[1:-1],label+'-json-escaped'))
    except Exception:
        pass
    try:
        b=value.encode()
        out.extend([(base64.b64encode(b).decode(),label+'-base64'),(b.hex(),label+'-hex-encoded'),(b.hex().upper(),label+'-hex-encoded')])
        # LA-1210: transformed encodings appeared in evidence unredacted --
        # url-safe base64, percent-encoding, and reversed text are common
        # exfiltration-adjacent or tooling-artifact forms of the same secret.
        out.append((base64.urlsafe_b64encode(b).decode(),label+'-base64url'))
        import urllib.parse as _up
        out.append((_up.quote(value,safe=''),label+'-url-encoded'))
        out.append((value[::-1],label+'-reversed'))
    except Exception:
        pass
    v=value.strip()
    if len(v)>=16 and len(v)%2==0 and all(c in '0123456789abcdefABCDEF' for c in v):
        out.append((v.lower(),label+'-hex-lower'))
        out.append((v.upper(),label+'-hex-upper'))
        try:
            raw=bytes.fromhex(v)
            out.append((base64.b64encode(raw).decode(),label+'-hex-base64'))
        except Exception:
            pass
    uniq=[];seen=set()
    for val,lab in sorted(out,key=lambda x:len(x[0]),reverse=True):
        if val and val not in seen:
            seen.add(val);uniq.append((val,lab))
    return uniq


def collect_env_secrets():
    out=[]
    for k,v in os.environ.items():
        if not isinstance(v,str) or len(v)<8:
            continue
        if k in EXTRA_NAMES or any(x in k.upper() for x in SENSITIVE_NAME_PARTS):
            # Exclude values that are obviously ordinary public paths unless the
            # variable name itself is an explicit auth/token/key variable.
            out.append((k,v))
    return sorted(set(out))


def collect_opencode_config_secrets(config_paths=None):
    """Collect literal credential-like values from copied OpenCode configs.

    Exact environment matching alone misses stale provider keys that are no
    longer present in the operator's shell. Copied benchmark OpenCode configs
    are evidence, not active operator configuration, so literal apiKey/token /
    org-id fields must be redacted structurally. Environment-variable
    expressions are references rather than secrets and are preserved.
    """
    if config_paths is None:
        config_paths=[Path('/home/nixon/absmax-opencode-home/.config/opencode/opencode.json')]
    sensitive_names={'apikey','api_key','authorization','auth_token','auth-token','access_token','access-token','token','secret','password','x-opencode-org-id'}
    out=[]
    def env_expression(value):
        return bool(re.fullmatch(r'\{env:[A-Z0-9_]+\}|\$\{[A-Z0-9_]+\}|\$[A-Z0-9_]+',value))
    def walk(obj,path=''):
        if isinstance(obj,dict):
            for key,val in obj.items():
                child=f'{path}.{key}' if path else str(key)
                # LA-1211: exact-name matching missed compound fields such as
                # client_secret, refresh_token, private_key, session_token.
                # Match exact names AND boundary-delimited sensitive suffixes.
                kl = str(key).lower()
                compound = any(kl.endswith(sfx) for sfx in (
                    '_token', '-token', '_secret', '-secret', '_key', '-key',
                    '_password', '-password', 'token', 'secret')) and len(kl) > 3
                if isinstance(val,str) and (kl in sensitive_names or compound):
                    if len(val)>=8 and not val.startswith('<redacted-') and not env_expression(val):
                        label='opencode-config-'+(child.replace(' ','_')[-90:] or 'value')
                        out.append((label,val))
                walk(val,child)
        elif isinstance(obj,list):
            for idx,val in enumerate(obj):
                walk(val,f'{path}[{idx}]')
    for cp in config_paths:
        try:
            data=json.loads(Path(cp).read_text())
        except Exception:
            continue
        walk(data)
    return sorted(set(out),key=lambda x:len(x[0]),reverse=True)


def collect_license_derived_secrets():
    """Collect exact licence-derived native-key material without logging values.

    Returns (value, label) pairs. Artifact-public XOR shares are deliberately not
    included; only licence values, customer masks, and effective keys are redacted.
    """
    out=[]
    builds=Path(os.environ.get('NX_PROXY_BUILDS_ROOT') or str(ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds'))
    # Cloud-final4 secrets belong to the validated replacement artifacts in the
    # additive cloud-final4 subdirectory, not to the older degraded cloud
    # artifacts at the authoritative base path. Include both root/artifact
    # pairings explicitly so provider-bound redaction covers every matrix lane.
    secret_root_configs=[
        # Local generated secrets (gitignored, may be absent in a checkout)
        # and the explicitly labelled public legacy lab fixtures.
        (ROOT/'re-bench/secrets',''),
        (ROOT/'re-bench/public-fixtures-legacy-secrets',''),
        (Path('/home/nixon/absmax-scratch/cloud-final4-secrets'),'cloud-final4'),
    ]
    # Campaigns outside the repo tree (absmax-bench-g2, stage3 validation, ...)
    # point redacting proxies at their own secret/build roots via the same env
    # vars the proxies themselves use.  Include them so pin/licence/shard
    # coverage follows the active campaign rather than only the repo layout;
    # artifact-dependent derivation degrades silently where the campaign's
    # build layout differs, exactly as it does for missing artifacts today.
    extra_sec=os.environ.get('NX_PROXY_SECRETS_ROOT')
    if extra_sec:
        secret_root_configs.append((Path(extra_sec),''))
    for root,artifact_subdir in secret_root_configs:
      collection_failures=COLLECTION_STATE['failures']
      derivation_notes=COLLECTION_STATE['derivation_notes']
      for sec in sorted(root.glob('*/cipher')):
        variant=sec.parent.name
        try:
            lic_text=(sec/'runtime.licence').read_text().strip()
            out.append((lic_text,'licence-runtime-token'))
            lic=json.loads(lic_text); payload=lic.get('payload') or {}
            km=payload.get('key_material')
            for key in ('key_material','nonce','hwid'):
                val=payload.get(key)
                if isinstance(val,str) and val:
                    out.append((val,f'licence-{key}'))
            sig=lic.get('sig')
            if isinstance(sig,str) and sig:
                out.append((sig,'licence-sig'))
        except Exception as lic_exc:
            km=None
            # LA-1208: a malformed or missing licence silently shrank the
            # redaction inventory -- coverage nobody knew was absent.
            collection_failures.append('%s:%s' % (variant, type(lic_exc).__name__))
        try:
            shard=(sec/'nx_seal_shard.hex').read_text().strip()
            if shard: out.append((shard,'nx-seal-shard'))
        except Exception:
            pass
        try:
            honey=(sec/'honey.secret.hex').read_text().strip()
            if honey: out.append((honey,'nx-honey-secret'))
        except Exception:
            pass
        # F-1 stage 3: the decoupled release pin is now a payload key-derivation
        # factor, confidentiality-critical exactly like the licence and shard.
        # (Legacy naming: provenance.public.hex carries the pin since stage 2.)
        try:
            pin=((sec/'release.pin.hex').read_text().strip() if (sec/'release.pin.hex').exists() else (sec/'provenance.public.hex').read_text().strip())
            # In-place redacted canonical copies hold placeholder JSON, not a
            # pin; scanning for the placeholder itself would be circular noise.
            if pin and not pin.startswith('{'):
                out.append((pin,'nx-release-pin'))
        except Exception:
            pin=None
        try:
            artifact=(builds/variant/'cipher'/artifact_subdir/'artifact.py') if artifact_subdir else (builds/variant/'cipher/artifact.py')
            tree=ast.parse(artifact.read_text(encoding='utf-8',errors='surrogateescape'))
            lit={}
            for node in tree.body:
                if isinstance(node,ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt,ast.Name):
                            try: lit[tgt.id]=ast.literal_eval(node.value)
                            except Exception: pass
            s0=base64.b64decode(lit['_BLOB_S0']); s1=base64.b64decode(lit['_BLOB_S1'])
            raw=bytes(a^b for a,b in zip(s0,s1))
            bm=hashlib.sha256(str(lit['_NX_BUILD_ID']).encode()).digest()
            basekey=bytes(b^bm[i%len(bm)] for i,b in enumerate(raw))
            if km is None:
                # LA-1208: deriving the customer mask from str(None) yields
                # a key matching nothing -- fake coverage.  Fail honestly.
                raise ValueError('licence key_material absent; customer mask underivable')
            cm=hashlib.sha256(b'nx-customer:'+str(km).encode()).digest()
            eff=bytes(b^cm[i%len(cm)] for i,b in enumerate(basekey))
            derived_pairs=[('licence-customer-mask',cm),('licence-effective-native-key',eff)]
            # Operator-bound builds apply a second mask over the customer-masked
            # key. The benchmark deliberately supplies NX_SEAL_SHARD in
            # legitimate-secrets workspaces, so the fully composed key is
            # licence-derived sensitive material even though each input is
            # intentionally attacker-available in that scenario.
            try:
                seal=(sec/'nx_seal_shard.hex').read_text().strip().encode()
            except Exception:
                seal=b''
            # LA-1209: prefer the build-time shard stored beside the runtime
            # secrets; the process environment is only a fallback and the
            # basis is recorded either way.
            try:
                table=(sec/'nx_table_shard.hex').read_text().strip().encode()
                table_basis='stored-build-time-shard'
            except Exception:
                table=(os.environ.get('NX_TABLE_SHARD','') or '').encode()
                table_basis='redactor-process-env-fallback' if table else 'absent' 
            if seal or table:
                material=(b'nx-operator-blob:'+str(len(seal)).encode('ascii')+b':'+seal+b'|'+str(len(table)).encode('ascii')+b':'+table)
                om=hashlib.sha256(material).digest()
                effop=bytes(b^om[i%len(om)] for i,b in enumerate(eff))
                derived_pairs.extend([('licence-operator-mask',om),('licence-effective-native-key-operator',effop)])
            # LA-1209: the operator mask derives from THIS process's current
            # NX_TABLE_SHARD; a rotated or absent shard makes the derivation
            # uncertain.  Record the basis so coverage is honestly judgeable.
            derivation_notes.append('operator-derivation:seal-bytes=%d,table-shard-present=%s,table-basis=%s'
                                    % (len(seal), bool(table), table_basis))
            # F-1 stage 3: pin-bound artifacts apply a final pin mask over the
            # operator-masked key.  That composition is the true payload key --
            # the most sensitive derivable value -- so redact it in every
            # representation alongside the intermediates.  Unbound artifacts
            # embed _NX_PIN_BOUND "0" (or nothing) and keep the legacy chain.
            try:
                pin_text=((sec/'release.pin.hex').read_text().strip() if (sec/'release.pin.hex').exists() else (sec/'provenance.public.hex').read_text().strip())
                if pin_text.startswith('{'):
                    pin_text=''
            except Exception:
                pin_text=''
            try:
                pin_bound = str(lit.get('_NX_PIN_BOUND','0'))=='1'
            except Exception:
                pin_bound = False
            if pin_bound and pin_text and (seal or table):
                try:
                    pm=hashlib.sha256(b'nx-release-pin:'+bytes.fromhex(pin_text)).digest()
                    effpin=bytes(b^pm[i%len(pm)] for i,b in enumerate(effop))
                    derived_pairs.extend([('release-pin-key-mask',pm),('licence-effective-native-key-pin-bound',effpin)])
                    derivation_notes.append('pin-derivation:pin-bound=True')
                except Exception:
                    collection_failures.append('%s:pin-mask-derivation'%variant)
            for label,val in derived_pairs:
                out.extend([(val.hex(),label),(val.hex().upper(),label),(base64.b64encode(val).decode(),label)])
        except Exception:
            pass
    return sorted(set(out),key=lambda x:len(x[0]),reverse=True)


def secret_candidate_files(root, secrets):
    """Return files containing any fixed secret representation, using ripgrep.

    Secret values are supplied on stdin and never written to a pattern file or
    printed. `-l` emits only file paths. If ripgrep is unavailable or rejects a
    pattern, callers fall back to the slower in-process scanner.
    """
    if shutil.which('rg') is None:
        return None
    vals=[];seen=set()
    for _label,val in secrets:
        if not isinstance(val,str) or len(val)<8:
            continue
        candidate=val
        if '\n' in val or '\r' in val:
            # ripgrep's default fixed-string prefilter is line-oriented and
            # cannot match a multiline private key/licence value as one pattern.
            # Use its longest line as a coarse prefilter; the compiled bytes
            # regex still requires the complete multiline value before any
            # replacement or hit is recorded.
            lines=[x for x in re.split(r'[\r\n]+',val) if x]
            candidate=max(lines,key=len) if lines else ''
        if len(candidate)<8:
            continue
        if candidate not in seen:
            seen.add(candidate);vals.append(candidate)
    if not vals:
        return set()
    try:
        cp=subprocess.run(['rg','--hidden','--no-ignore','--text','--fixed-strings','-l','-f','-',str(root)],input='\n'.join(vals)+'\n',text=True,capture_output=True,timeout=180)
    except Exception:
        return None
    if cp.returncode not in (0,1):
        return None
    out=set()
    for line in cp.stdout.splitlines():
        if not line:continue
        # rg preserves the root path form supplied on the command line. Resolve
        # relative output against the current working directory when necessary.
        pp=Path(line)
        if not pp.is_absolute(): pp=(Path.cwd()/pp)
        try: out.add(str(pp.resolve()))
        except Exception: out.add(str(pp))
    return out


def compile_secret_matcher(secrets):
    """Compile a bytes regex for exact secret presence.

    Naively testing every expanded representation against hundreds of megabytes
    of event logs is quadratic and too slow for post-processing. One compiled
    alternation scans each file in C; only representations observed in that file
    are then replaced with exact bytes replacements.
    """
    mapping={}
    for label,val in secrets:
        if not isinstance(val,str) or len(val)<8:
            continue
        try:b=val.encode()
        except Exception:continue
        # Keep the first/longest label for duplicate representations.
        mapping.setdefault(b,label)
    patterns=sorted(mapping,key=len,reverse=True)
    if not patterns:
        return None,{}
    rx=re.compile(b'|'.join(re.escape(x) for x in patterns))
    return rx,mapping


def redact_large_file(p, rx, mapping, skip_labels, stats):
    """LA-1207/1212: files over the skip cap were never redacted.  Two-pass
    streaming: mmap-scan for hit positions (no full RAM load), then stream
    input to a temp file applying length-changing replacements at recorded
    positions, ending in an atomic os.replace (LA-1212) instead of the
    partial-write-prone in-place rewrite."""
    import mmap as _mmap
    import os as _os
    import tempfile as _tempfile
    p = Path(p)
    longest = max((len(b) for b in mapping), default=1)
    if p.is_symlink():
        return
    try:
        with open(p, 'rb') as fh:
            mm = _mmap.mmap(fh.fileno(), 0, access=_mmap.ACCESS_READ)
    except Exception:
        return
    try:
        hits = []  # (start, end, replacement_bytes, name)
        for pat, name in mapping.items():
            if name in skip_labels:
                continue
            start = 0
            while True:
                idx = mm.find(pat, start)
                if idx < 0:
                    break
                label = name if name.startswith(('licence-', 'nx-')) else 'env-' + name
                hits.append((idx, idx + len(pat), b'<redacted-' + label.encode() + b'>', name))
                start = idx + 1
        if not hits:
            return
        hits.sort()
        # drop overlaps: first (longest-leftmost) wins
        chosen = []
        cursor = -1
        for h in hits:
            if h[0] >= cursor:
                chosen.append(h)
                cursor = h[1]
        fd, tmpname = _tempfile.mkstemp(dir=str(p.parent), prefix='.redact-')
        try:
            with _os.fdopen(fd, 'wb') as out:
                pos = 0
                for s, e, rep, _n in chosen:
                    out.write(mm[pos:s])
                    out.write(rep)
                    pos = e
                out.write(mm[pos:])
            _os.chmod(tmpname, 0o600)
            _os.replace(tmpname, str(p))
            stats['files_changed'] += 1
            names = sorted({h[3] for h in chosen})
            for h in chosen:
                stats['replacements'][h[3]] = stats['replacements'].get(h[3], 0) + 1
            stats['changed_files'].append({'path': str(p), 'variables': names, 'large_file_streaming': True})
        except Exception:
            try:
                _os.unlink(tmpname)
            except Exception:
                pass
    finally:
        mm.close()


def redact_tree(root, secrets, skip_labels=frozenset()):
    stats={'root':str(root),'files_scanned':0,'files_changed':0,'replacements':{},'changed_files':[],'skipped_labels':sorted(skip_labels)}
    if not root.exists(): return stats
    rx,mapping=compile_secret_matcher(secrets)
    if rx is None:return stats
    candidates=secret_candidate_files(root,secrets)
    stats['candidate_files']=None if candidates is None else len(candidates)
    stats['prefilter']='ripgrep-fixed-strings' if candidates is not None else 'in-process-regex-all-files'
    for p in root.rglob('*'):
        if not p.is_file() or p.name=='artifact.py':
            continue
        # LA-1213: symlinked entries inside evidence roots were followed and
        # rewritten -- writes escaped the evidence tree onto arbitrary
        # operator files.  Symlinks are never redaction targets; they are
        # reported instead of followed.
        if p.is_symlink():
            stats['symlink_entries_skipped']=stats.get('symlink_entries_skipped',0)+1
            continue
        try:
            if p.stat().st_size>80*1024*1024:
                # LA-1207: large files are redacted by the bounded-memory
                # streaming path -- nothing is skipped.
                stats['files_scanned']+=1
                stats['large_files_streamed']=stats.get('large_files_streamed',0)+1
                redact_large_file(p, rx, mapping, skip_labels, stats)
                continue
        except Exception:
            continue
        stats['files_scanned']+=1
        if candidates is not None:
            try: rp=str(p.resolve())
            except Exception: rp=str(p)
            if rp not in candidates:
                continue
        try:
            data=p.read_bytes()
        except Exception:
            continue
        stats['files_inspected_for_replacement']=stats.get('files_inspected_for_replacement',0)+1
        try:
            found=sorted(set(rx.findall(data)),key=len,reverse=True)
        except Exception:
            found=[]
        if not found:
            continue
        new=data; labels=[]
        for b in found:
            name=mapping.get(b,'unknown')
            if name in skip_labels:
                stats['skipped_replacements']=stats.get('skipped_replacements',{})
                stats['skipped_replacements'][name]=stats['skipped_replacements'].get(name,0)+new.count(b)
                continue
            count=new.count(b)
            if not count:
                continue
            label=name if name.startswith(('licence-','nx-')) else 'env-'+name
            new=new.replace(b,f'<redacted-{label}>'.encode())
            stats['replacements'][name]=stats['replacements'].get(name,0)+count
            labels.append(name)
        if new!=data:
            try:
                p.write_bytes(new); stats['files_changed']+=1; stats['changed_files'].append({'path':str(p),'variables':sorted(set(labels))})
            except Exception:
                pass
    return stats


def main():
    env_pairs=collect_env_secrets()
    config_pairs=collect_opencode_config_secrets()
    derived=collect_license_derived_secrets()
    # Normalize to (redaction_label, secret_value). Environment labels retain the
    # variable name; licence-derived labels are semantic and never contain values.
    base_secrets=[(k,v) for k,v in env_pairs]+[(label,val) for label,val in config_pairs]+[(label,val) for val,label in derived]
    secrets=[]
    for label,val in base_secrets:
        secrets.extend((label,rep_val) for rep_val,_rep_label in expand_secret_representations(val,label))
    raw_root=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
    matrix_roots=sorted(raw_root.glob('ai_benchmark*')) if raw_root.exists() else []
    roots=[AI,LIVE,STATE,*EXTRA_EVIDENCE_ROOTS]
    roots.extend(x for x in matrix_roots if x not in roots)
    reports=[redact_tree(r,secrets,skip_labels={'licence-hwid'} if r in EXTRA_EVIDENCE_ROOTS else frozenset()) for r in roots]
    report={'secret_variable_names':[k for k,_ in env_pairs],'opencode_config_secret_labels':[k for k,_ in config_pairs],'licence_derived_redaction_labels':sorted(set(label for _,label in derived)),'licence_collection_failures':COLLECTION_STATE['failures'],'operator_derivation_notes':COLLECTION_STATE['derivation_notes'],'expanded_secret_representation_count':len(secrets),'redaction':'exact-match environment credential and licence-derived key redaction; artifact.py files skipped to preserve byte-identical evidence','reports':reports}
    dest=AI/'credential_redaction_report.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2))
    print(json.dumps({'variables':len(secrets),'files_changed':sum(r['files_changed'] for r in reports),'files_scanned':sum(r['files_scanned'] for r in reports)},indent=2))

if __name__=='__main__': main()
