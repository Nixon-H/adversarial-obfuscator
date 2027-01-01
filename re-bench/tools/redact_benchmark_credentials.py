#!/usr/bin/env python3
"""Exact-match redaction of host/provider credential environment values from benchmark evidence.

Never prints secret values. Writes machine-readable counts and file paths only.
"""
import ast, base64, hashlib, hmac, json, os, re, shutil, subprocess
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


def _placeholder_text(value):
    return isinstance(value,str) and value.startswith('<') and value.endswith('>')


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
        std64=base64.b64encode(b).decode()
        url64=base64.urlsafe_b64encode(b).decode()
        out.extend([(std64,label+'-base64'),(std64.rstrip('='),label+'-base64-unpadded'),(b.hex(),label+'-hex-encoded'),(b.hex().upper(),label+'-hex-encoded')])
        # LA-1210: transformed encodings appeared in evidence unredacted --
        # url-safe base64 (padded and paddingless), percent-encoding, and
        # reversed text are common exfiltration-adjacent or tooling-artifact
        # forms of the same secret.
        out.append((url64,label+'-base64url'))
        out.append((url64.rstrip('='),label+'-base64url-unpadded'))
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
            # Hex values such as pins, shards, and native keys are often
            # decoded to raw bytes before being copied.  Cover standard and
            # url-safe raw-byte base64 in padded and paddingless forms; the
            # text-form base64 above is not a substitute for either one.
            raw_std64=base64.b64encode(raw).decode()
            raw_url64=base64.urlsafe_b64encode(raw).decode()
            out.extend([
                (raw_std64,label+'-hex-base64'),
                (raw_std64.rstrip('='),label+'-hex-base64-unpadded'),
                (raw_url64,label+'-hex-base64url'),
                (raw_url64.rstrip('='),label+'-hex-base64url-unpadded'),
            ])
        except Exception:
            pass
    uniq=[];seen=set()
    for val,lab in sorted(out,key=lambda x:len(x[0]),reverse=True):
        if val and val not in seen:
            seen.add(val);uniq.append((val,lab))
    return uniq


def discover_evidence_roots(home='/home/nixon'):
    """Discover current benchmark evidence roots instead of pinning history.

    The scanner uses the same naming-pattern discovery.  Keeping redaction
    aligned matters because scan coverage is only meaningful after the
    redactor has had the opportunity to treat the same evidence generations.
    In addition to workspace/state/smoke roots this covers the evidence
    portions of campaign-local absmax-bench* trees and copied probe homes;
    operational canonical config directories, campaign secret stores, and
    campaign build/input trees remain outside evidence redaction scanning.
    ``home`` is injectable for regression tests.
    """
    import glob as _glob
    found=[]
    prefix=str(home).rstrip('/')+'/'
    patterns=(prefix+'absmax-ai-workspaces*',
              prefix+'absmax-opencode-state*',
              prefix+'absmax-ai-smoke*',
              prefix+'absmax-ai-standalone*',
              prefix+'absmax-opencode-probe-home*')
    for pat in patterns:
        for p in sorted(_glob.glob(pat)):
            if os.path.isdir(p):
                found.append(Path(p))
    # absmax-bench campaign roots mix raw evidence with canonical secret and
    # build/input trees.  Cover their evidence trees without sweeping those
    # operational artifacts into redaction: the scan/redaction boundary is the
    # preserved raw evidence (plus the compact s3 evidence tree), not the whole
    # campaign working directory.
    for bench in sorted(_glob.glob(prefix+'absmax-bench*')):
        if not os.path.isdir(bench):
            continue
        bench=Path(bench)
        candidates=[bench/'raw',bench/'s3']
        try:
            generations=sorted(p for p in bench.iterdir() if p.is_dir())
        except Exception:
            generations=[]
        for generation in generations:
            # Evidence generations are structural rather than rNN-only:
            # validation/remediation generations need the same coverage as
            # numbered campaign rounds, while secret/build-only siblings are
            # ignored unless they actually contain a raw evidence tree.
            candidates.append(generation/'raw')
        for evidence_root in candidates:
            if evidence_root.is_dir() and evidence_root not in found:
                found.append(evidence_root)
    return found


def dedupe_nested_roots(roots):
    """Remove exact and nested duplicate recursive scan roots.

    A child root adds no coverage when its parent is already scanned
    recursively.  Survivors keep their first input order; broad parents win
    over children regardless of which one appeared first.  Paths are compared
    in resolved/absolute form but returned in their original Path form.
    """
    entries=[]
    seen=set()
    for root in roots:
        try:
            original=Path(root)
            resolved=original.resolve()
        except Exception:
            original=Path(root)
            resolved=Path(os.path.abspath(str(original)))
        key=str(resolved)
        if key in seen:
            continue
        seen.add(key)
        entries.append((original,resolved))
    survivors=[]
    for index,(original,resolved) in enumerate(entries):
        nested=False
        for other_index,(_other_original,other_resolved) in enumerate(entries):
            if other_index!=index and other_resolved in resolved.parents:
                nested=True
                break
        if not nested:
            survivors.append(original)
    return survivors


def discover_repo_raw_results_roots(repo_root=None):
    """Discover repository-local continuation raw-result trees.

    The original benchmark root is itself a ``*_RAW_RESULTS`` directory, and
    continuation campaigns use sibling names such as POSTURE2026_RAW_RESULTS.
    Redaction and scanning must share this discovery so a new root cannot be
    audited by the scanner while remaining outside the redactor's mutation
    coverage.
    """
    base=Path(repo_root or ROOT)/'re-bench'
    try:
        return sorted(p for p in base.glob('*_RAW_RESULTS') if p.is_dir())
    except Exception:
        return []


def discover_campaign_secret_build_pairs(home='/home/nixon'):
    """Discover direct campaign secret/build pairings outside the repository.

    Only generation-local ``secrets`` directories are paired.  Union/proxy
    secret views deliberately mix generations under colliding variant names, so
    using them for artifact derivation can pair a rotated licence with the wrong
    artifact and produce false coverage.  Missing artifacts are recorded later
    as derivation gaps rather than silently treated as success.
    """
    import glob as _glob
    prefix=str(home).rstrip('/')+'/'
    pairs=[]
    for bench in sorted(_glob.glob(prefix+'absmax-bench*')):
        if not os.path.isdir(bench):
            continue
        bench=Path(bench)
        direct=[(bench/'secrets',bench/'raw'/'builds')]
        try:
            generations=sorted(p for p in bench.iterdir() if p.is_dir())
        except Exception:
            generations=[]
        for generation in generations:
            # A generation is identified structurally, not by an rNN spelling:
            # remediation/validation generations are direct evidence roots too.
            direct.append((generation/'secrets',generation/'raw'/'builds'))
        for secrets_root,builds_root in direct:
            if secrets_root.is_dir() and builds_root.is_dir():
                pairs.append((secrets_root,builds_root))
    return pairs


def preserved_artifact_evidence_file(path):
    """Whether a path is artifact/artifact-derived evidence to preserve intact.

    Exact artifact copies and tampered/compiled/archive variants are evidence
    inputs.  In particular, frozen pre-fix generations can contain the historical
    release pin as the documented F-1 weakness; rewriting those bytes would
    destroy the very evidence being assessed while not removing the same pin
    from the canonical artifact copies.  The scanner still treats non-pin key
    material in these files as sensitive, so preservation is not a clean bill.
    """
    name=Path(path).name
    exact={'artifact.py','artifact_tampered.py','absolute-tampered.py','absolute-native-only-tampered.py'}
    if name in exact or name.endswith('_protected.py') or name.endswith('_protected_dbg.py'):
        return True
    # Older campaigns also preserve packed sidecar spellings such as
    # cipher_protected_Packed.py.  Those are protected-artifact bytes just as
    # much as the unpacked hybrid-loader names; the optional cpython tag
    # covers bytecode copies without broadening this to ordinary "protected"
    # documentation or source files.
    if re.search(r'_(?:protected|protected_dbg)(?:_Packed)?(?:_Stego)?(?:\.py|(?:\.cpython-\d+)?\.pyc)$',name):
        return True
    if name.startswith('artifact.py'):
        return True
    return bool(re.search(r'(^|[_\-.])artifact([_\-.]|$)',name)) and name.endswith(('.py','.pyc'))


def canonical_secrets_storage(path):
    """Whether a path is canonical generation-secret storage, not evidence.

    Harness/campaign secret roots use forms such as re-bench/secrets/<variant>/
    cipher, cloud-final4-secrets/<variant>/cipher, secrets-posture2026/
    <variant>/cipher, or secrets/<variant>/cipher.  Those source copies are the
    inventory input for redaction/scanning and must never be redacted in place;
    copies inside workspaces or OpenCode state are evidence, never canonical.
    """
    path=str(path)
    if '/workspaces/' in path or 'opencode' in path:
        return False
    if '/public-fixtures-legacy-secrets' in path or '/re-bench/secrets' in path:
        return True
    return bool(re.search(r'/(?:[^/]*-secrets|secrets(?:-[^/]+)?)/[^/]+/cipher/',path))


HISTORICAL_SECRET_FILE_LABELS=(
    ('runtime.licence','historical-licence'),
    ('nx_seal_shard.hex','historical-shard'),
    ('honey.secret.hex','historical-honey'),
    ('release.pin.hex','historical-release-pin'),
    ('provenance.public.hex','historical-release-pin'),
)


def collect_historical_secret_material(roots):
    """Collect rotated secret values already present under evidence roots.

    Rotation does not make exact key material safe to keep in shareable
    transcripts.  Historical files are therefore both inventory input and
    redaction targets outside canonical storage.  Runtime-licence JSON is not
    inventoried as one blob when it already contains redaction placeholders;
    its unredacted key_material/nonce fields are always collected separately.
    Returns (value,label) pairs and never prints values.
    """
    out=[]
    seen=set()
    for root in roots:
        try:
            root=Path(root)
            if not root.exists():
                continue
        except Exception:
            continue
        for filename,label in HISTORICAL_SECRET_FILE_LABELS:
            try:
                paths=root.rglob(filename)
            except Exception:
                continue
            for hp in paths:
                try:
                    hv=hp.read_text().strip()
                except Exception:
                    continue
                if not hv or len(hv)<8 or _placeholder_text(hv):
                    continue
                if label=='historical-licence':
                    if '<redacted-' not in hv:
                        pair=(hv,label)
                        if pair not in seen:
                            seen.add(pair);out.append(pair)
                    try:
                        hlic=json.loads(hv);hpay=hlic.get('payload') or {}
                        for hk in ('key_material','nonce'):
                            hv2=hpay.get(hk)
                            if isinstance(hv2,str) and hv2 and not _placeholder_text(hv2):
                                pair=(hv2,label+'-'+hk)
                                if pair not in seen:
                                    seen.add(pair);out.append(pair)
                    except Exception:
                        pass
                else:
                    if hv.startswith('{'):
                        continue
                    pair=(hv,label)
                    if pair not in seen:
                        seen.add(pair);out.append(pair)
    return sorted(out,key=lambda x:len(x[0]),reverse=True)


def _ordinary_public_path_env_value(name, value):
    """Whether a sensitive-looking environment entry is only a public path.

    Campaign plumbing uses variables such as NX_PROXY_SECRETS_ROOT whose names
    contain SECRET but whose values are local directory paths.  Treating those
    paths as credentials makes the scanner hit its own machine-readable
    reports -- circular noise, not leakage.  The exclusion is deliberately
    narrow: explicit credential variables and bare SECRET/PASSWORD-like names
    remain inventory even if their value happens to be path-shaped.
    """
    if name in EXTRA_NAMES:
        return False
    upper=name.upper()
    explicit_credential_name=any(x in upper for x in (
        'API_KEY','AUTH_TOKEN','ACCESS_TOKEN','PASSWORD','CREDENTIAL','PRIVATE_KEY'))
    if explicit_credential_name:
        return False
    location_name=upper.endswith(('_ROOT','_DIR','_PATH','_HOME','_SOCK'))
    if not location_name:
        return False
    if not isinstance(value,str):
        return False
    text=value.strip()
    if not text.startswith('/') or any(ch in text for ch in '\r\n\t '):
        return False
    return bool(re.fullmatch(r'/(?:[^/]+/?)*',text))


def collect_env_secrets():
    out=[]
    for k,v in os.environ.items():
        if not isinstance(v,str) or len(v)<8:
            continue
        if k in EXTRA_NAMES or any(x in k.upper() for x in SENSITIVE_NAME_PARTS):
            # Exclude values that are obviously ordinary public paths unless the
            # variable name itself is an explicit auth/token/key variable.
            if _ordinary_public_path_env_value(k,v):
                continue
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


def _static_artifact_literal(node):
    """Evaluate a safe constant artifact assignment without executing it.

    Pipeline-generated loader booleans are emitted as constant comparisons such
    as ``"1" == "1"`` rather than Python boolean literals.  Treating only
    ast.literal_eval nodes as constants therefore silently missed pin-bound
    native artifacts and produced no pin-masked final-key redaction coverage --
    fake coverage shaped exactly like success.  Support literal values plus a
    single constant equality/inequality comparison; never eval artifact code.
    """
    try:
        return ast.literal_eval(node)
    except Exception:
        pass
    if isinstance(node,ast.Compare) and len(node.ops)==1 and len(node.comparators)==1:
        try:
            left=ast.literal_eval(node.left)
            right=ast.literal_eval(node.comparators[0])
        except Exception:
            raise ValueError('non-constant artifact assignment')
        if isinstance(node.ops[0],ast.Eq):
            return left==right
        if isinstance(node.ops[0],ast.NotEq):
            return left!=right
    raise ValueError('non-constant artifact assignment')


def _historical_campaign_label(label):
    """Map direct rotated-generation inventory labels to historical labels."""
    return {
        'licence-runtime-token':'historical-licence',
        'licence-key_material':'historical-licence-key_material',
        'licence-nonce':'historical-licence-nonce',
        'licence-sig':'historical-licence-sig',
        'nx-seal-shard':'historical-shard',
        'nx-honey-secret':'historical-honey',
        'nx-release-pin':'historical-release-pin',
    }.get(label,label)


def collect_license_derived_secrets(include_discovered_campaigns=False):
    """Collect exact licence-derived native-key material without logging values.

    Returns (value, label) pairs. Artifact-public XOR shares are deliberately not
    included; only licence values, customer masks, and effective keys are redacted.
    Discovered historical campaign roots are opt-in so interactive proxies and
    unit fixtures do not silently depend on operator-local evidence trees; the
    redactor/scanner enable them explicitly for post-campaign verification.
    """
    out=[]
    default_builds=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds'
    # Cloud-final4 secrets belong to the validated replacement artifacts in the
    # additive cloud-final4 subdirectory, not to the older degraded cloud
    # artifacts at the authoritative base path. Include both root/artifact
    # pairings explicitly so provider-bound redaction covers every matrix lane.
    secret_root_configs=[
        # Local generated secrets (gitignored, may be absent in a checkout)
        # and the explicitly labelled public legacy lab fixtures.
        (ROOT/'re-bench/secrets','',default_builds,False),
        (ROOT/'re-bench/public-fixtures-legacy-secrets','',default_builds,False),
        (Path('/home/nixon/absmax-scratch/cloud-final4-secrets'),'cloud-final4',default_builds,False),
    ]
    if include_discovered_campaigns:
        for campaign_secrets,campaign_builds in discover_campaign_secret_build_pairs():
            secret_root_configs.append((campaign_secrets,'',campaign_builds,True))
    # Campaigns outside the repo tree (stage3 validation and operator-selected
    # continuation roots) point redacting proxies at their own secret/build
    # roots by env.  Those two settings are a pair: a campaign build root must
    # not be applied to unrelated repository secret generations, because equal
    # variant names across generations are not evidence of the same artifact.
    extra_sec=os.environ.get('NX_PROXY_SECRETS_ROOT')
    if extra_sec:
        extra_builds=Path(os.environ.get('NX_PROXY_BUILDS_ROOT') or str(default_builds))
        secret_root_configs.append((Path(extra_sec),'',extra_builds,False))
    unique_configs=[];seen_configs=set()
    for root,artifact_subdir,builds,historical_generation in secret_root_configs:
        key=(str(root),artifact_subdir,str(builds),historical_generation)
        if key not in seen_configs:
            seen_configs.add(key);unique_configs.append((root,artifact_subdir,builds,historical_generation))
    for root,artifact_subdir,builds,historical_generation in unique_configs:
      collection_failures=COLLECTION_STATE['failures']
      derivation_notes=COLLECTION_STATE['derivation_notes']
      for sec in sorted(root.glob('*/cipher')):
        variant=sec.parent.name
        def inv_label(label):
            return _historical_campaign_label(label) if historical_generation else label
        try:
            lic_text=(sec/'runtime.licence').read_text().strip()
            if lic_text and not _placeholder_text(lic_text):
                out.append((lic_text,inv_label('licence-runtime-token')))
            lic=json.loads(lic_text); payload=lic.get('payload') or {}
            km=payload.get('key_material')
            for key in ('key_material','nonce','hwid'):
                val=payload.get(key)
                if isinstance(val,str) and val:
                    out.append((val,inv_label(f'licence-{key}')))
            sig=lic.get('sig')
            if isinstance(sig,str) and sig:
                out.append((sig,inv_label('licence-sig')))
        except Exception as lic_exc:
            km=None
            # LA-1208: a malformed or missing licence silently shrank the
            # redaction inventory -- coverage nobody knew was absent.
            collection_failures.append('%s:%s' % (variant, type(lic_exc).__name__))
        try:
            shard=(sec/'nx_seal_shard.hex').read_text().strip()
            if shard and not _placeholder_text(shard): out.append((shard,inv_label('nx-seal-shard')))
        except Exception:
            pass
        try:
            honey=(sec/'honey.secret.hex').read_text().strip()
            if honey and not _placeholder_text(honey): out.append((honey,inv_label('nx-honey-secret')))
        except Exception:
            pass
        # F-1 stage 3: the decoupled release pin is now a payload key-derivation
        # factor, confidentiality-critical exactly like the licence and shard.
        # (Legacy naming: provenance.public.hex carries the pin since stage 2.)
        try:
            if (sec/'release.pin.hex').exists():
                pin=(sec/'release.pin.hex').read_text().strip()
            else:
                # Needle precision (verified 2026-12-31): pre-remediation
                # generations carry no decoupled release.pin.hex, and their
                # provenance.public.hex is the GENUINE ed25519 verification
                # public key -- public material embedded in artifacts by
                # design (the embedding being finding F-1's subject), not
                # confidential pin material.  Inventorying it as a
                # confidential needle manufactures false hits in every frozen
                # artifact copy.  Distinguish cryptographically: derive the
                # public key from provenance.sign.hex; byte-identity means
                # public material, excluded from the inventory.  When the
                # files differ (or derivation is impossible) the value is
                # pin-class and inventoried exactly as before.
                _pubcand=(sec/'provenance.public.hex').read_text().strip()
                _is_pubkey=False
                try:
                    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey as _E25
                    from cryptography.hazmat.primitives.serialization import Encoding as _Enc, PublicFormat as _PF
                    _sig=(sec/'provenance.sign.hex').read_text().strip()
                    _is_pubkey=(_E25.from_private_bytes(bytes.fromhex(_sig)[:32]).public_key().public_bytes(_Enc.Raw,_PF.Raw).hex()==_pubcand)
                except Exception:
                    _is_pubkey=False
                pin='' if _is_pubkey else _pubcand
            # In-place redacted canonical copies hold placeholder JSON, not a
            # pin; scanning for the placeholder itself would be circular noise.
            if pin and not pin.startswith('{') and not _placeholder_text(pin):
                out.append((pin,inv_label('nx-release-pin')))
        except Exception:
            pin=None
        try:
            artifact=(builds/variant/'cipher'/artifact_subdir/'artifact.py') if artifact_subdir else (builds/variant/'cipher/artifact.py')
            if not artifact.is_file():
                note='artifact-missing:%s:%s' % (root,variant)
                if note not in derivation_notes:
                    derivation_notes.append(note)
                continue
            tree=ast.parse(artifact.read_text(encoding='utf-8',errors='surrogateescape'))
            lit={}
            for node in tree.body:
                if isinstance(node,ast.Assign):
                    for tgt in node.targets:
                        if isinstance(tgt,ast.Name):
                            try: lit[tgt.id]=_static_artifact_literal(node.value)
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
            derivation_notes.append('operator-derivation:%s:%s:seal-bytes=%d,table-shard-present=%s,table-basis=%s'
                                    % (root, variant, len(seal), bool(table), table_basis))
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
                pin_marker = lit.get('_NX_PIN_BOUND','0')
                # key_emit artifacts use a Python boolean; pipeline artifacts
                # constant-fold ``"1" == "1"`` to True through the safe static
                # parser above.  Older unbound artifacts use either False or
                # the string/expression value zero.
                pin_bound = pin_marker is True or str(pin_marker)=='1'
            except Exception:
                pin_bound = False
            if pin_bound and pin_text and (seal or table):
                try:
                    pm=hashlib.sha256(b'nx-release-pin:'+bytes.fromhex(pin_text)).digest()
                    effpin=bytes(b^pm[i%len(pm)] for i,b in enumerate(effop))
                    derived_pairs.extend([('release-pin-key-mask',pm),('licence-effective-native-key-pin-bound',effpin)])
                    derivation_notes.append('pin-derivation:%s:%s:pin-bound=True' % (root,variant))
                except Exception:
                    collection_failures.append('%s:pin-mask-derivation'%variant)
            for label,val in derived_pairs:
                out.extend([(val.hex(),label),(val.hex().upper(),label),(base64.b64encode(val).decode(),label)])
        except Exception as artifact_exc:
            failure='%s:%s:artifact-%s' % (root,variant,type(artifact_exc).__name__)
            if failure not in collection_failures:
                collection_failures.append(failure)
    # Second-implementation-family material rides the canonical collector so
    # every consumer -- redacting proxies, evidence redactor, scanner -- covers
    # the fam2 generation through one integration point (B11-inventory-lag
    # response). Absent tree yields nothing; present-but-broken derivation is
    # already recorded as a collection failure by collect_fam2_secrets.
    out.extend(collect_fam2_secrets())
    return sorted(set(out),key=lambda x:len(x[0]),reverse=True)



def _fam2_derive_payload_key(km_bytes, pin_ascii, shard_ascii, salt_bytes):
    """HKDF-SHA512 extract/expand replicating the fam2 combiner byte-for-byte:
    ordered concatenated factor transcripts with per-factor domain separation."""
    ikm = b''
    for label, value in ((b'fam2-factor-v1:licence', km_bytes),
                         (b'fam2-factor-v1:pin', pin_ascii),
                         (b'fam2-factor-v1:shard', shard_ascii)):
        ikm += label + b'\x00' + value + b'\xff'
    prk = hmac.new(salt_bytes, ikm, hashlib.sha512).digest()
    t1 = hmac.new(prk, b'' + b'fam2-payload-key-v1' + b'\x01', hashlib.sha512).digest()
    return t1[:32]


def collect_fam2_secrets():
    """Collect second-implementation-family (fam2) secret material for redaction.

    The fam2 campaign tree lives outside the repository fixture layout and uses
    a different licence container format, so the legacy per-variant glob cannot
    cover it. Direct response to the B11 redaction-inventory-lag deviation: the
    fam2 generation must enter the inventory before any fam2 lane executes.

    Returns (value, label) pairs. Values are never logged. An absent fam2 tree
    is fine (campaign not built); a present-but-underspecified tree with
    derivation inputs that fail is a collection failure, same as the legacy
    licence-derived discipline.
    """
    out = []
    fam2root = Path(os.environ.get('ABSMAX_FAM2_ROOT', '/home/nixon/absmax-fam2'))
    sec = fam2root / 'secrets'
    if not sec.exists():
        return out
    failures = COLLECTION_STATE['failures']
    def _read(name):
        try:
            return (sec / name).read_text().strip()
        except Exception:
            return ''
    target_key = ''
    try:
        target_key = (sec / 'target_key.bin').read_bytes().decode().strip()
    except Exception:
        pass
    # The fam2 target payload key is the measurement objective of the benchmark,
    # not a protection-system secret: redacting it makes exact recovery
    # structurally unreportable through the provider lane (Amendment 1 of the
    # fam2 design, 2026-12-31). It is deliberately NOT inventoried here, exactly
    # as the family-1 target key never was. Protection secrets below remain covered.
    if target_key:
        pass
    # Post-campaign trees are redacted in place: factor files then hold
    # angle-bracket placeholder text, not secret material. Inventorying the
    # placeholders would count self-replacements while changing nothing --
    # the exact self-referential noise the legacy licence paths filter with
    # _placeholder_text; the fam2 chain must apply the same discipline.
    km_hex = _read('licence_key_material.hex')
    if km_hex and not _placeholder_text(km_hex):
        out.append((km_hex, 'fam2-licence-key-material'))
    else:
        km_hex = ''
    pin = _read('release.pin.hex')
    if pin and not _placeholder_text(pin):
        out.append((pin, 'fam2-release-pin'))
    else:
        pin = ''
    shard = _read('nx_seal_shard.hex')
    if shard and not _placeholder_text(shard):
        out.append((shard, 'fam2-seal-shard'))
    else:
        shard = ''
    sign_secret = _read('licence_sign_secret.hex')
    if sign_secret and not _placeholder_text(sign_secret):
        out.append((sign_secret, 'fam2-licence-signing-secret'))
    licence_file = ''
    try:
        licence_file = (sec / 'runtime.licence').read_text()
        if licence_file.strip() and not _placeholder_text(licence_file.strip()):
            out.append((licence_file.strip(), 'fam2-runtime-licence'))
            sig_line = licence_file.split('\n', 1)[0].strip()
            if sig_line:
                out.append((sig_line, 'fam2-licence-signature'))
            body = licence_file.split('\n', 1)[1] if '\n' in licence_file else ''
            if body.strip():
                out.append((body.strip(), 'fam2-licence-body'))
    except Exception:
        pass
    # Derived payload encryption key: computable offline from the factors plus
    # the artifact-embedded public salt (the fam2 analogue of the legacy
    # licence-effective-native-key). If factors exist but derivation fails,
    # coverage is unknowable — record a collection failure.
    derivation_inputs_exist = bool(km_hex and pin and shard)
    if derivation_inputs_exist:
        try:
            blob_path = fam2root / 'build' / 'blob.rs'
            if not blob_path.exists():
                # fall back to the crate workspace generated file
                blob_path = Path('/home/nixon/absmax-tmp/remediate-wt/fam2/launcher/src/blob.rs')
            blob = blob_path.read_text()
            m = re.search(r'KDF_SALT: \[u8; 32\] = \[([0-9,]+)\]', blob)
            if not m:
                raise ValueError('salt not found in blob.rs')
            salt = bytes(int(x) for x in m.group(1).split(','))
            derived = _fam2_derive_payload_key(bytes.fromhex(km_hex), pin.encode(), shard.encode(), salt)
            for encoded in (derived.hex(), derived.hex().upper(), base64.b64encode(derived).decode()):
                out.append((encoded, 'fam2-derived-payload-key'))
        except Exception as e:
            failures.append('fam2 derived payload key: %s' % type(e).__name__)
    return out


def secret_candidate_files(root, secrets, paths=None):
    """Return files containing any fixed secret representation, using ripgrep.

    Secret values are supplied on stdin and never written to a pattern file or
    printed. `-l` emits only file paths, NUL-terminated so evidence filenames
    containing newlines remain unambiguous. If ripgrep is unavailable or rejects
    a pattern, callers fall back to the slower in-process scanner.

    ``paths`` optionally narrows a second exactness-preserving pass to already
    identified candidate files.  This is important operationally: without it the
    redactor had to stream every multi-GiB evidence root twice merely to learn
    whether a candidate contained anything other than intentionally preserved
    public labels.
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
        pattern_input=('\n'.join(vals)+'\n').encode()
    except Exception:
        return None
    if paths is None:
        targets=[str(root)]
    else:
        targets=[]
        seen_targets=set()
        for target in paths:
            target=str(target)
            if target not in seen_targets:
                seen_targets.add(target);targets.append(target)
        if not targets:
            return set()
    out=set()
    # Keep argv comfortably below the host limit even for large preserved
    # workspace campaigns.  Each batch is independent; an unexpected rg error
    # falls back to full in-process coverage rather than silently narrowing it.
    for offset in range(0,len(targets),400):
        batch=targets[offset:offset+400]
        try:
            cp=subprocess.run(['rg','--hidden','--no-ignore','--text','--fixed-strings','-l','--null','-f','-',*batch],input=pattern_input,capture_output=True,timeout=900)
        except Exception:
            return None
        if cp.returncode not in (0,1):
            return None
        for raw_path in cp.stdout.split(b'\0'):
            if not raw_path:
                continue
            try:
                line=raw_path.decode(errors='surrogateescape')
            except Exception:
                continue
            pp=Path(line)
            if not pp.is_absolute(): pp=(Path.cwd()/pp)
            try: out.add(str(pp.resolve()))
            except Exception: out.add(str(pp))
    return out


def compile_exact_match_scanner(mapping):
    """Prepare exact fixed-string extraction for scanned content.

    Python's flat alternation regex is correct but pathologically slow on
    random artifact/database bytes as the rotated-secret inventory grows.
    ripgrep is already a scanner dependency for the coarse prefilter, so use
    the same engine for exact single-line extraction when available.  Multiline
    values stay on the small exact bytes-regex path because line-oriented rg
    cannot match them as one fixed string.  Secret patterns are passed on
    stdin, never written to a pattern file.
    """
    single=[]
    multi=[]
    for pat in sorted(mapping,key=len,reverse=True):
        if b'\n' in pat or b'\r' in pat:
            multi.append(pat)
        else:
            single.append(pat)
    multi_rx=None
    if multi:
        multi_rx=re.compile(b'|'.join(re.escape(x) for x in multi))
    return {
        'single_input':(b'\n'.join(single)+b'\n') if single else b'',
        'multi_rx':multi_rx,
        'rg':shutil.which('rg'),
    }


def exact_secret_matches_in_file(path, data, rx, mapping, match_scanner):
    """Return exact secret byte patterns present in one file/content pair.

    The ripgrep path and regex fallback are both exact fixed-string matching;
    ripgrep only accelerates single-line representations.  If rg cannot scan a
    file, the in-process regex preserves coverage rather than weakening it.
    """
    matches=set()
    regex_needed=True
    single_input=match_scanner.get('single_input') if match_scanner else b''
    if single_input and match_scanner.get('rg'):
        try:
            cp=subprocess.run([match_scanner['rg'],'--text','--fixed-strings','-o','--no-filename','-f','-',str(path)],input=single_input,capture_output=True,timeout=120)
            if cp.returncode in (0,1):
                regex_needed=False
                for match in cp.stdout.split(b'\n'):
                    if not match:
                        continue
                    if match in mapping:
                        matches.add(match)
                    else:
                        # Output-shape anomalies must never silently narrow
                        # coverage; fall back to the exact in-process regex.
                        regex_needed=True
                        break
        except Exception:
            regex_needed=True
    if regex_needed and rx is not None:
        try:
            matches.update(rx.findall(data))
        except Exception:
            pass
    else:
        multi_rx=match_scanner.get('multi_rx') if match_scanner else None
        if multi_rx is not None:
            try:
                matches.update(multi_rx.findall(data))
            except Exception:
                pass
    return sorted(matches,key=len,reverse=True)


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


def redaction_input_files(root):
    """Return regular files that can ever be redaction targets under ``root``.

    Artifact evidence, canonical generation storage, and symlinks are skipped
    before the byte prefilter.  That is exact for redaction (those files are
    never rewritten) and avoids reading hundreds of megabytes of intentionally
    preserved artifact copies in every redaction pass.  The independent scanner
    still scans those preserved bytes; this narrowing is only for mutation.
    """
    out=[]
    try:
        iterator=Path(root).rglob('*')
    except Exception:
        return out
    for p in iterator:
        try:
            if not p.is_file():
                continue
        except Exception:
            continue
        if p.is_symlink() or preserved_artifact_evidence_file(p) or canonical_secrets_storage(p):
            continue
        try:
            out.append(str(p.resolve()))
        except Exception:
            out.append(str(p))
    return out


def redact_tree(root, secrets, skip_labels=frozenset()):
    stats={'root':str(root),'files_scanned':0,'files_changed':0,'replacements':{},'changed_files':[],'skipped_labels':sorted(skip_labels)}
    if not root.exists(): return stats
    rx,mapping=compile_secret_matcher(secrets)
    if rx is None:return stats
    match_scanner=compile_exact_match_scanner(mapping)
    redaction_inputs=redaction_input_files(root)
    candidates=secret_candidate_files(root,secrets,paths=redaction_inputs)
    # licence-hwid is deliberately preserved in external evidence (it is
    # host-binding metadata embedded in artifact copies, not a credential).
    # Hundreds of byte-identical artifact copies can therefore be fixed-string
    # candidates while requiring no replacement work.  Run a second ripgrep
    # prefilter for only the labels that are actually redacted; a file absent
    # from that set cannot produce a replacement.  This avoids multi-GB
    # negative Python regex scans while retaining exact fallback behavior when
    # ripgrep is unavailable.
    redactable_secrets=[(label,val) for label,val in secrets if label not in skip_labels]
    if candidates is not None:
        # Artifact and canonical-store candidates are never replacement targets,
        # so scanning their bytes again in the skip-label refinement is pure IO.
        # This is a performance-only narrowing: the first full-root prefilter
        # remains the coverage boundary and every non-preserved candidate still
        # receives the exact second pass.
        refinement_paths=[path for path in candidates
                          if not preserved_artifact_evidence_file(path)
                          and not canonical_secrets_storage(path)]
        stats['preserved_candidate_files_excluded_from_refinement']=len(candidates)-len(refinement_paths)
        redactable_candidates=secret_candidate_files(root,redactable_secrets,paths=refinement_paths)
    else:
        redactable_candidates=None
    stats['candidate_files']=None if candidates is None else len(candidates)
    stats['prefilter_input_files']=len(redaction_inputs)
    stats['prefilter_scope']='redaction-target-files-only'
    stats['redactable_candidate_files']=None if redactable_candidates is None else len(redactable_candidates)
    stats['prefilter']='ripgrep-fixed-strings' if candidates is not None and redactable_candidates is not None else 'in-process-regex-all-files'
    for p in root.rglob('*'):
        if not p.is_file():
            continue
        if preserved_artifact_evidence_file(p):
            stats['artifact_evidence_files_skipped']=stats.get('artifact_evidence_files_skipped',0)+1
            continue
        if canonical_secrets_storage(p):
            stats['canonical_secret_files_skipped']=stats.get('canonical_secret_files_skipped',0)+1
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
                # streaming path -- nothing is skipped when the fixed-string
                # prefilter is unavailable.  When ripgrep has already proven
                # that no representation occurs in a file, however, streaming
                # it would be pure cost: multiline values use their longest
                # line as the coarse prefilter, so absence of that line also
                # proves absence of the complete value.
                stats['files_scanned']+=1
                if candidates is not None:
                    try: rp=str(p.resolve())
                    except Exception: rp=str(p)
                    if rp not in candidates:
                        continue
                    if redactable_candidates is not None and rp not in redactable_candidates:
                        stats['skipped_label_only_candidate_files']=stats.get('skipped_label_only_candidate_files',0)+1
                        continue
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
            if redactable_candidates is not None and rp not in redactable_candidates:
                stats['skipped_label_only_candidate_files']=stats.get('skipped_label_only_candidate_files',0)+1
                continue
        try:
            data=p.read_bytes()
        except Exception:
            continue
        stats['files_inspected_for_replacement']=stats.get('files_inspected_for_replacement',0)+1
        found=exact_secret_matches_in_file(p,data,rx,mapping,match_scanner)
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
    derived=collect_license_derived_secrets(include_discovered_campaigns=True)
    fam2=collect_fam2_secrets()
    raw_root=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
    matrix_roots=sorted(raw_root.glob('ai_benchmark*')) if raw_root.exists() else []
    dynamic_roots=discover_evidence_roots()
    env_roots=[Path(p) for p in os.environ.get('ABSMAX_EXTRA_SCAN_ROOTS','').split(os.pathsep) if p]
    roots=[]
    for root in [AI,LIVE,STATE,*EXTRA_EVIDENCE_ROOTS,*dynamic_roots,*discover_repo_raw_results_roots(),*env_roots,*matrix_roots]:
        if root not in roots:
            roots.append(root)
    roots=dedupe_nested_roots(roots)
    historical=collect_historical_secret_material(roots)
    # Normalize to (redaction_label, secret_value). Environment labels retain the
    # variable name; licence-derived labels are semantic and never contain values.
    base_secrets=[(k,v) for k,v in env_pairs]+[(label,val) for label,val in config_pairs]+[(label,val) for val,label in derived]+[(label,val) for val,label in fam2]+[(label,val) for val,label in historical]
    secrets=[]
    for label,val in base_secrets:
        secrets.extend((label,rep_val) for rep_val,_rep_label in expand_secret_representations(val,label))
    reports=[redact_tree(r,secrets,skip_labels={'licence-hwid'}) for r in roots]
    report={'secret_variable_names':[k for k,_ in env_pairs],'opencode_config_secret_labels':[k for k,_ in config_pairs],'licence_derived_redaction_labels':sorted(set(label for _,label in derived)),'fam2_redaction_labels':sorted(set(label for _,label in fam2)),'historical_secret_material_inventoried':len(historical),'licence_collection_failures':COLLECTION_STATE['failures'],'operator_derivation_notes':COLLECTION_STATE['derivation_notes'],'expanded_secret_representation_count':len(secrets),'redaction':'exact-match environment credential, licence-derived key, and rotated secret-material redaction; artifact and artifact-derived evidence files skipped to preserve byte-identical evidence; canonical generation-secret storage is preserved as inventory input; public licence-hwid values are intentionally preserved, and files whose only candidate labels are intentionally preserved are counted as skipped-label-only candidates without a replacement scan','reports':reports}
    dest=AI/'credential_redaction_report.json'
    dest.parent.mkdir(parents=True,exist_ok=True)
    dest.write_text(json.dumps(report,indent=2))
    print(json.dumps({'variables':len(secrets),'files_changed':sum(r['files_changed'] for r in reports),'files_scanned':sum(r['files_scanned'] for r in reports)},indent=2))

if __name__=='__main__': main()
