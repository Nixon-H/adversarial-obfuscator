#!/usr/bin/env python3
"""Build the strongest locally valid ABSOLUTE MAXIMUM variants.

Local generated build secrets stay under gitignored re-bench/secrets (0700).
Reports contain hashes and env names only, never key/token values.
"""
import argparse, datetime as dt, hashlib, json, os, secrets, shutil, subprocess, sys, time
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from pydeobsbench import targets as T
from obfuscator.licensing import Licence, issue as issue_token, public_key_hex, resolve_private_key
from obfuscator.trial_bind import fallback_fingerprint
from obfuscator.key_emit import parse_operator_shard_hex

RAW=ROOT/'re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS'
SECRETS=ROOT/'re-bench/secrets'  # local generated secrets; gitignored (never commit)
BUILDS=ROOT/'re-bench/builds'

# Benchmark protection profiles.  `maximum-local` and `maximum-cloud` mirror the
# documented LOCAL/CLOUD maximum commands; `maximum-packed` is the pre-native
# packed-loader maximum-practical control; `absolute-cloud` is the cloud-farm
# form of ABSOLUTE.  Cloud profiles fail loudly without a GitHub farm token;
# they are never silently converted into local artifacts.
PROFILE_CONFIG={
 # Section splitting, semantic lowering and the transform ladder are fixed at
 # maximum by the loader itself.  The retired `--section-count`, `--lowering`
 # and `--opt-level` spellings must not be emitted here: they fail to parse.
 'absolute':{'pkg':['--package','native','layers=25','zips=3'],'extra':[],'skip_cloud':True},
 'absolute-native-only':{'pkg':['--package','native-only','layers=0','zips=0'],'extra':[],'skip_cloud':True},
 # TOTP continuation lane: exactly the verified native-only maximal shape plus
 # the artifact-local authenticator access gate.  Additive profile only; the
 # prior absolute-native-only evidence lane remains byte-for-byte reproducible
 # under its original token list.
 'absolute-native-only-totp':{'pkg':['--package','native-only','layers=0','zips=0'],'extra':[],'skip_cloud':True,'access_extra':['totp']},
 'maximum-local':{'pkg':['--package','native','layers=25','zips=3'],'extra':[],'skip_cloud':True},
 'maximum-packed':{'pkg':['--package','layers=25'],'extra':[],'skip_cloud':True},
 'maximum-cloud':{'pkg':['--package','native','platform=github','layers=25','zips=3'],'extra':[],'skip_cloud':False},
 'absolute-cloud':{'pkg':['--package','native','platform=github','layers=25','zips=3'],'extra':[],'skip_cloud':False},
}


BUILD_SEED_MIN_BITS = 128


def normalize_benchmark_build_seed(value):
    """Benchmark wrapper around the shared release-seed policy.

    The policy is a 128-bit numerical-width/diversity format heuristic, NOT an
    entropy estimator; release seeds must independently come from a CSPRNG.
    """
    from obfuscator.build_entropy import normalize_release_seed
    try:
        return normalize_release_seed(value)
    except ValueError as exc:
        raise SystemExit(str(exc))


def check_and_record_seed_use(seed, artifact_id, ledger_path):
    """Reject cross-artifact reuse of an explicit release seed.

    The operator-local ledger stores only SHA-256 fingerprints of seeds (never
    seed values) mapped to artifact identifiers. Cross-artifact reuse is
    refused. Rebuilding the *same* artifact identifier with the same seed is
    also refused by default; an explicit reproducibility/debug mode must be
    selected with ``NIXON_REPRODUCIBLE=1``. A file lock serializes concurrent
    builders sharing the ledger. Returns the fingerprint prefix.
    """
    if not seed:
        return None
    import fcntl
    fingerprint = hashlib.sha256(("nx-seed-use:" + seed).encode("utf-8")).hexdigest()
    path = Path(ledger_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = path.with_suffix(path.suffix + ".lock")
    lock_fh = open(lock_path, "a+")
    try:
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        entries = {}
        if path.exists():
            try:
                entries = json.loads(path.read_text())
            except Exception:
                raise SystemExit("seed-use ledger is unreadable: %s" % path)
        previous = entries.get(fingerprint)
        if previous:
            if previous != artifact_id:
                raise SystemExit(
                    "ABSMAX_BUILD_SEED was already used for artifact %r; refusing "
                    "cross-artifact reuse (seed fingerprints are operator-local)" % previous)
            if os.environ.get("NIXON_REPRODUCIBLE") != "1":
                raise SystemExit(
                    "ABSMAX_BUILD_SEED was already used for artifact %r; refusing "
                    "same-artifact rebuild unless NIXON_REPRODUCIBLE=1 explicitly "
                    "selects reproducibility/debug mode" % previous)
        entries[fingerprint] = artifact_id
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            os.write(fd, json.dumps(entries, indent=2, sort_keys=True).encode("utf-8"))
        finally:
            os.close(fd)
        return fingerprint[:16]
    finally:
        try:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
        finally:
            lock_fh.close()


def acquire_build_root_lock(build_root):
    """Serialize benchmark builders using the same scratch/build roots.

    Two concurrent builders regenerate the same per-variant secrets and copy
    artifacts into the same evidence directories. The measured result was an
    artifact signed with one provenance key while the preserved runtime pin
    belonged to another, plus an artifact copy whose hash no longer matched its
    build manifest. The lock is evidence-integrity protection, not merely a
    convenience.
    """
    import fcntl
    root=Path(build_root).resolve();root.mkdir(parents=True,exist_ok=True)
    fh=open(root/'.builder.lock','a+')
    try:
        fcntl.flock(fh.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        fh.close()
        raise SystemExit('another build_absolute.py builder already holds the lock for '+str(root))
    return fh

def write_secret(path,data,overwrite=False):
    path.parent.mkdir(parents=True,exist_ok=True)
    flags=os.O_WRONLY|os.O_CREAT|(os.O_TRUNC if overwrite else os.O_EXCL)
    # LA-1197: a raw FileExistsError from a partial rebuild told the operator
    # nothing about why or how to continue.  Diagnose honestly.
    try:
        fd=os.open(str(path),flags,0o600)
    except FileExistsError:
        raise SystemExit(
            "secret file already exists at %s -- a prior build partially "
            "completed here.  Re-run with --overwrite to rebuild cleanly, "
            "or remove the workspace manually." % path)
    try: os.write(fd,data if isinstance(data,bytes) else data.encode())
    finally: os.close(fd)

def sha256_file(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def _redact_build_output(text, env):
    """LA-1194: strip secret values from build output before preservation.

    Inventory: the security-sensitive env values this build itself sets,
    plus licence-derived material reachable through the token.  Exact-value
    replacement -- anything not in the inventory is reported honestly by
    the downstream scan, which is the correct division of labour."""
    if not text:
        return text
    secret_values = []
    for name in ('NIXON_ARTEFACT_SIGN_KEY','NIXON_BUILD_MANIFEST_KEY',
                 'NIXON_LICENCE_PUBLIC_KEY','NX_SEAL_SHARD','NX_HONEY_SECRET',
                 'NX_TOTP_BUILD_SEED'):
        v = env.get(name)
        if v and len(v) >= 8:
            secret_values.append(v)
    for v in secret_values:
        text = text.replace(v, '<redacted-build-secret>')
    return text

def write_secrets_snapshot(sec, outdir, variant, target):
    """Write hash-only per-build secret provenance evidence.

    Secret-bearing files (including release.pin.hex and its legacy alias) are
    represented only by basename, classification, sha256, size, and mode --
    never copied into raw build output. No secret value is included.
    """
    release_pin = sec / 'release.pin.hex'
    if not release_pin.exists():
        release_pin = sec / 'provenance.public.hex'
    snapshot = {
        'schema': 1,
        'variant': variant,
        'target': target,
        'hash_algorithm': 'sha256',
        'secret_values_included': False,
        'release_pin_secret_bearing': True,
        'release_pin_copied': False,
        'release_pin_source_file': release_pin.name if release_pin.exists() else None,
        'release_pin_sha256': sha256_file(release_pin) if release_pin.exists() else None,
        'files': [],
    }
    secret_class = {
        'release.pin.hex': 'operator_release_secret',
        'provenance.public.hex': 'operator_release_secret_legacy_alias',
        'nx_seal_shard.hex': 'operator_shard_secret',
        'nx_table_shard.hex': 'operator_shard_secret',
        'runtime.licence': 'licence_token_secret',
        'honey.secret.hex': 'honey_decoy_secret',
        'totp.seed.b32': 'totp_seed_secret',
        'issuer.seed.hex': 'issuer_secret',
        'provenance.sign.hex': 'signing_key_secret',
        'manifest.sign.hex': 'manifest_signing_secret',
    }
    for secret_file in sorted(sec.iterdir()):
        if not secret_file.is_file():
            continue
        try:
            st = secret_file.stat()
            snapshot['files'].append({
                'name': secret_file.name,
                'classification': secret_class.get(secret_file.name, 'other_secret_or_material'),
                'secret_bearing': secret_file.name in secret_class,
                'sha256': sha256_file(secret_file),
                'size': st.st_size,
                'mode': oct(st.st_mode & 0o777),
            })
        except Exception:
            snapshot['files'].append({
                'name': secret_file.name,
                'classification': secret_class.get(secret_file.name, 'other_secret_or_material'),
                'secret_bearing': secret_file.name in secret_class,
                'sha256': None,
                'size': None,
                'mode': None,
            })
    (outdir/'secrets.manifest.json').write_text(
        json.dumps(snapshot, indent=2, sort_keys=True))
    return snapshot


def build_one(variant, target, chain, overwrite=False, source_file=None, remote_split=False):
    try:
        profile=PROFILE_CONFIG[variant]
    except KeyError:
        raise SystemExit('unknown benchmark protection profile: '+variant)
    access_extra=list(profile.get('access_extra',()))
    totp_enabled='totp' in access_extra
    ws=BUILDS/variant/target
    if ws.exists() and overwrite:
        shutil.rmtree(ws)
    ws.mkdir(parents=True,exist_ok=True)
    sec=SECRETS/variant/target
    sec.mkdir(parents=True,exist_ok=True)
    os.chmod(SECRETS,0o700); os.chmod(sec,0o700)
    src=ws/(target+'.py')
    src.write_text(Path(source_file).read_text(encoding="utf-8") if source_file else T.get(target)['source'])

    issuer_seed=secrets.token_hex(32)
    issuer_key=resolve_private_key(issuer_seed)
    issuer_pub=public_key_hex(issuer_key)
    prov_key=secrets.token_hex(32)
    manifest_key=secrets.token_hex(32)
    seal_shard=secrets.token_hex(32)
    honey_secret=secrets.token_hex(32)
    key_material=secrets.token_hex(32)
    write_secret(sec/'issuer.seed.hex',issuer_seed+'\n',overwrite=overwrite)
    write_secret(sec/'provenance.sign.hex',prov_key+'\n',overwrite=overwrite)
    # DECOUPLED RELEASE PIN (F-1 remediation). release.pin.hex carries an
    # INDEPENDENT random secret — NOT the signing pubkey, which is public
    # material embedded in the artefact anyway. Only sha256(pin) is embedded
    # in the artefact, so the pin survives even artefact+token disclosure.
    # The legacy provenance.public.hex name is a compatibility alias only;
    # both files are operator-secret mode 0600 and never copied to raw output.
    release_pin=secrets.token_hex(32)
    # Canonical operator-secret filename; legacy alias retained for old
    # workspaces/prompts. Both are mode 0600 and both are redaction-covered.
    write_secret(sec/'release.pin.hex',release_pin+'\n',overwrite=overwrite)
    write_secret(sec/'provenance.public.hex',release_pin+'\n',overwrite=overwrite)
    write_secret(sec/'manifest.sign.hex',manifest_key+'\n',overwrite=overwrite)
    # LA-1209: the operator-mask redaction derivation must use the shard the
    # artifact was BUILT with, not whatever the redactor process happens to
    # have in its environment.  Store the build-time value in the secrets
    # tree (0600, outside sandboxes, same class as nx_seal_shard).
    # C-03: both shards share one strict contract: exactly 64 ASCII hex
    # characters (32 bytes) with a minimum byte-diversity floor.  Validate
    # before persisting so a malformed/weak build environment fails here
    # with a clear error instead of after partial secret files appear.
    parse_operator_shard_hex(seal_shard, name='NX_SEAL_SHARD', allow_empty=False)
    table_shard_env=os.environ.get('NX_TABLE_SHARD','') or ''
    if table_shard_env:
        parse_operator_shard_hex(table_shard_env, name='NX_TABLE_SHARD', allow_empty=False)
        write_secret(sec/'nx_table_shard.hex',table_shard_env+'\n',overwrite=overwrite)
    write_secret(sec/'nx_seal_shard.hex',seal_shard+'\n',overwrite=overwrite)
    write_secret(sec/'honey.secret.hex',honey_secret+'\n',overwrite=overwrite)

    # Artifact-local TOTP seed provisioning for the additive totp profile.  The
    # seed is a fresh 160-bit authenticator secret per build.  The raw base32
    # file stays in the 0600 secrets tree; the pipeline writes the matching
    # enrolment JSON to NX_TOTP_ENROLLMENT_OUT after the artifact exists.  The
    # seed value itself is never written to build logs or result manifests.
    totp_seed=''
    totp_enrollment_path=sec/'totp.enrollment.json'
    if totp_enabled:
        from obfuscator.totp import new_base32_secret
        from obfuscator.totp_gate import canonical_seed
        totp_seed=canonical_seed(new_base32_secret())
        write_secret(sec/'totp.seed.b32',totp_seed+'\n',overwrite=overwrite)

    host_fp=fallback_fingerprint()
    static_hwid='HWID:'+hashlib.sha256(host_fp.encode()).hexdigest()
    expire=(dt.date.today()+dt.timedelta(days=45)).isoformat()
    now=time.time()
    lic=Licence(
        licence_id='absmax-'+variant+'-'+secrets.token_hex(4),
        customer='absolute-maximum-benchmark',
        issued_at=now,
        expires_at=now+45*86400,
        features=('pro','absolute-maximum'),
        hwid=static_hwid,
        watermark='NX-ABS-MAX-CIPHER-001',
        key_material=key_material,
        chain={
            'contract':chain['runtime_contract'],
            'token_id':'1',
            'owner':chain['customer'],
            'rpc':chain['rpc_url'],
            'chain_id':str(chain['chain_id']),
        },
        key_version=1,
        nonce=secrets.token_hex(16),
    )
    token=issue_token(lic,issuer_key)
    token_path=sec/'runtime.licence'
    write_secret(token_path,token+'\n',overwrite=overwrite)
    # Public copy is not secret in the capability model? Keep it out of public raw results anyway;
    # runtime tests reference the protected path.
    licence_sha=hashlib.sha256((token+'\n').encode()).hexdigest()

    # The protection passes (data/data-level/function-intent/speculation)
    # are unconditional since 2026-12-08 and no longer exist as tokens;
    # what remains parameterized here is key management and split shaping.
    transforms=['string-key-env=NX_SEAL_SHARD']
    if remote_split:
        transforms.extend(['remote','remote-bundle='+str(sec/'operator_bundle.py')])
    access_tokens=['trial=45d','expire='+expire,'hwid='+static_hwid,'hwid-lock',
                   'kod','hostguard','driver-check','name-gate','rename-internal','bind-mac',
                   'vm-threshold=65']+access_extra
    common=[
        '--watermark','NX-ABS-MAX-CIPHER-001',
        '--transforms']+transforms+[
        '--access']+access_tokens+[
        '--licence','token='+str(token_path),'env-only','bootstrap-encrypted','chain',
    ]
    pkg=profile['pkg']
    common=common+profile['extra']
    skip=['--skip-cloud'] if profile['skip_cloud'] else []
    cmd=[sys.executable,'-m','obfuscator.core.pipeline','build',str(src)]+skip+pkg+common
    build_seed = normalize_benchmark_build_seed(
        os.environ.get('ABSMAX_BUILD_SEED', '') or '')
    seed_reuse_fingerprint = check_and_record_seed_use(
        build_seed, variant + '/' + target, SECRETS / '.seed-use-ledger.json')
    env=dict(os.environ)
    env.pop('NX_BUILD_SEED', None)
    env.update({
        'NIXON_LOG_REDIRECT':'0',
        'NIXON_RELEASE_BUILD':'1',
        'PYTHONPATH':str(ROOT)+os.pathsep+env.get('PYTHONPATH',''),
        'TMPDIR':str(ws),
        'NIXON_LICENCE_PUBLIC_KEY':issuer_pub,
        'NIXON_ARTEFACT_SIGN_KEY':prov_key,
        'NIXON_RELEASE_PIN':release_pin,
        'NIXON_BUILD_MANIFEST_KEY':manifest_key,
        'NIXON_REQUIRE_PROVENANCE':'1',
        # The release policy makes the artefact require the out-of-band
        # release secret at RUNTIME (attestation.py: missing/short pin is
        # fatal).  NIXON_RELEASE_PIN is the preferred runtime variable; the
        # legacy NIXON_PROVENANCE_PUBKEY alias remains supported for older
        # artefacts, but new build/validation paths use the distinct name.
        'NIXON_VM_DISPATCH':'alternate',
        'NX_SEAL_SHARD':seal_shard,
        'NX_HONEY_SECRET':honey_secret,
    })
    if build_seed:
        env['NX_BUILD_SEED'] = build_seed
    if totp_enabled:
        env['NX_TOTP_BUILD_SEED']=totp_seed
        env['NX_TOTP_ENROLLMENT_OUT']=str(totp_enrollment_path)
    t0=time.perf_counter()
    # the outer ceiling must cover the WHOLE pipeline run — cython
    # generation plus compile plus the LTO links of every blob. On this
    # memory-constrained host a single payload link alone measured over
    # 90 minutes in swap-churn; 5400s killed the build mid-link twice
    # (orphaned ld grandchildren outliving the killed pipeline — the
    # cascade documented in AGENTS.md). 6h bounds the worst case with
    # generous headroom; the inner per-step ceilings still apply.
    try:
        p=subprocess.run(cmd,cwd=str(ws),env=env,text=True,capture_output=True,timeout=21600)
    except subprocess.TimeoutExpired as _te:
        # preserve the partial evidence exactly like a completed run —
        # downstream verdict logic reads these files.
        outdir=RAW/'builds'/variant/target
        outdir.mkdir(parents=True,exist_ok=True)
        (outdir/'build.stdout.txt').write_text(_redact_build_output(_te.stdout or '', env))
        (outdir/'build.stderr.txt').write_text(_redact_build_output((_te.stderr or '') + '\n[build_absolute] outer timeout 21600s exceeded\n', env))
        raise SystemExit('outer build timeout — partial evidence preserved')
    elapsed=time.perf_counter()-t0
    outdir=RAW/'builds'/variant/target
    outdir.mkdir(parents=True,exist_ok=True)
    (outdir/'build.stdout.txt').write_text(_redact_build_output(p.stdout, env))
    (outdir/'build.stderr.txt').write_text(_redact_build_output(p.stderr, env))
    # Redacted command/environment sidecar.
    (outdir/'build_command.json').write_text(json.dumps({
        'argv':cmd,'cwd':str(ws),'env_names_sorted':sorted(env),
        'security_env_values_redacted':['NIXON_ARTEFACT_SIGN_KEY','NIXON_BUILD_MANIFEST_KEY','NIXON_LICENCE_PUBLIC_KEY','NIXON_RELEASE_PIN','NX_SEAL_SHARD','NX_HONEY_SECRET','NX_TOTP_BUILD_SEED','NX_BUILD_SEED'],
        'nonsecret_env_values':{'NIXON_LOG_REDIRECT':'0','NIXON_REQUIRE_PROVENANCE':'1','NIXON_VM_DISPATCH':'alternate'},
        'build_seed_configured':bool(build_seed),
        'build_seed_policy':{
            'min_value_bits':BUILD_SEED_MIN_BITS,
            'accepted_encodings':'decimal integer with >=128-bit value width, or hexadecimal with >=32 hex digits (normalized to decimal)',
            'normalized_form':'decimal_integer' if build_seed else 'unseeded_os_entropy',
            'value_published':False,
            'policy_kind':'format_width_diversity_heuristic_not_entropy_estimator',
            'reuse_policy':'cross-artifact reuse rejected via operator-local fingerprint ledger',
            'reuse_fingerprint_prefix':seed_reuse_fingerprint,
        },
        # C-03 non-sensitive shard contract metadata (no values, no hashes):
        # shards are optional independently; any shard present at build time
        # must be provisioned at runtime for the bound key derivation.
        'operator_shard_contract':{
            'encoding':'64 ASCII hexadecimal characters (32 bytes)',
            'validation':'exact length/alphabet plus byte-diversity sanity floor at build and runtime',
            'optionality':'seal and table independently optional at build time; unbound builds ignore ambient runtime shards',
            'seal_shard':{'configured':True,'bytes':32,'source':'builder_generated'},
            'table_shard':{'configured':bool(table_shard_env),'bytes':32 if table_shard_env else 0,'source':'build_environment' if table_shard_env else 'absent'},
        },
        'licence_file':str(token_path),'licence_sha256':licence_sha,
    },indent=2))

    candidates=[]
    for base in [ws/'dist', ws/'dist-staging']:
        if base.exists():
            candidates.extend(str(x) for x in base.rglob('*_protected.py') if '_dbg' not in x.name)
    artifact=None
    # maximum-packed is the explicit recursive-packaging control. The pipeline
    # deliberately leaves `_Packed` beside the source rather than in dist, so
    # selecting only dist would silently benchmark the unwrapped hybrid loader
    # and make the packaging flags meaningless. Select the non-debug packed
    # output for this profile; runtime controls must still pass before use.
    packed_sidecar=ws/(target+'_protected_Packed.py')
    if variant=='maximum-packed' and packed_sidecar.exists():
        candidates.insert(0,str(packed_sidecar))
    smoke=None
    selection_ambiguity=None
    if p.returncode==0 and candidates:
        # LA-1195: newest-mtime selection let timestamp ordering pick a
        # weaker artifact than the profile intends.  Selection is now
        # deterministic (packed sidecar first, then single candidate),
        # and multiple remaining candidates are an honest ambiguity event
        # recorded in the manifest rather than silently resolved.
        artifact=None
        nonpacked=[c for c in candidates if c!=str(packed_sidecar)]
        if candidates and candidates[0]==str(packed_sidecar) and os.path.exists(str(packed_sidecar)):
            artifact=str(packed_sidecar)
        elif len(nonpacked)==1:
            artifact=nonpacked[0]
        elif len(nonpacked)>1:
            # deterministic fallback (shortest path = shallowest, canonical)
            # with full disclosure -- the ambiguity is visible downstream
            artifact=sorted(nonpacked, key=lambda x:(len(x),x))[0]
            selection_ambiguity={'candidates':sorted(nonpacked),
                                 'selected':artifact,
                                 'note':'multiple protected outputs; deterministic shallowest-canonical choice, NOT a pipeline contract'}
        else:
            artifact=None
        shutil.copy2(artifact,outdir/'artifact.py')
        # LA-1196: a successful compile says nothing about whether the
        # artifact executes.  Smoke-run it bounded; the outcome is evidence
        # either way, recorded honestly rather than assumed.
        # The build process needs shard bytes for sealing, but the runtime
        # artifact does not need them in its environment.  Provision them by
        # file path so the smoke run exercises the post-exposure channel and
        # shard bytes never sit on the artifact's kernel initial stack.
        run_env=dict(env)
        run_env.pop('NX_SEAL_SHARD',None)
        run_env.pop('NX_TABLE_SHARD',None)
        if (sec/'nx_seal_shard.hex').exists(): run_env['NX_SEAL_SHARD_FILE']=str(sec/'nx_seal_shard.hex')
        if (sec/'nx_table_shard.hex').exists(): run_env['NX_TABLE_SHARD_FILE']=str(sec/'nx_table_shard.hex')
        try:
            sp=subprocess.run([sys.executable,str(outdir/'artifact.py')],
                              cwd=str(outdir),env=run_env,text=True,capture_output=True,timeout=60)
            smoke={'ran':True,'returncode':sp.returncode,
                   'stdout_tail':_redact_build_output((sp.stdout or '')[-300:],env),
                   'stderr_tail':_redact_build_output((sp.stderr or '')[-300:],env)}
        except subprocess.TimeoutExpired:
            smoke={'ran':False,'reason':'smoke timeout 60s'}
        except Exception as exc:
            smoke={'ran':False,'reason':'smoke executor error: '+type(exc).__name__}
    secrets_snapshot = write_secrets_snapshot(sec, outdir, variant, target)
    manifest={
        'variant':variant,'target':target,'returncode':p.returncode,'elapsed_seconds':elapsed,
        'artifact_source_path':artifact,'artifact_selection_ambiguity':selection_ambiguity,'artifact_copy':str(outdir/'artifact.py') if artifact else None,'artifact_selected_form':('recursive-packed-sidecar' if artifact==str(packed_sidecar) else 'dist-universal'),
        'runtime_smoke':smoke,
        'artifact_sha256':sha256_file(outdir/'artifact.py') if artifact else None,
        'artifact_size':os.path.getsize(outdir/'artifact.py') if artifact else None,
        'host_fingerprint_sha256':hashlib.sha256(host_fp.encode()).hexdigest(),
        'static_hwid_sha256':hashlib.sha256(static_hwid.encode()).hexdigest(),
        'expire_date':expire,
        'licence':{'sha256':licence_sha,'key_version':1,'chain':{k:v for k,v in lic.chain.items() if k!='owner'},'owner_sha256':hashlib.sha256(chain['customer'].encode()).hexdigest()},
        'totp':{
            'armed':totp_enabled,
            'seed_sha256':hashlib.sha256((totp_seed+'\n').encode()).hexdigest() if totp_enabled else None,
            'seed_file':str(sec/'totp.seed.b32') if totp_enabled else None,
            'enrollment_file':str(totp_enrollment_path) if totp_enabled else None,
            'enrollment_sha256':sha256_file(totp_enrollment_path) if (totp_enabled and totp_enrollment_path.exists()) else None,
        },
        'public_keys':{'licence_verify_pub_sha256':hashlib.sha256(bytes.fromhex(issuer_pub)).hexdigest()},
        'release_pin_sha256':secrets_snapshot.get('release_pin_sha256'),
        'release_pin_secret_bearing':True,
        'release_pin_copied':False,
        'secrets_manifest_sha256':sha256_file(outdir/'secrets.manifest.json'),
        'build_stdout_sha256':sha256_file(outdir/'build.stdout.txt'),
        'build_stderr_sha256':sha256_file(outdir/'build.stderr.txt'),
    }
    (outdir/'build_result.json').write_text(json.dumps(manifest,indent=2))
    return manifest

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--variants',default='absolute,absolute-native-only')
    ap.add_argument('--target',default='cipher')
    ap.add_argument('--overwrite',action='store_true')
    ap.add_argument('--raw-root',help='override raw-evidence root (for non-authoritative continuation builds)')
    ap.add_argument('--secrets-root',help='override secrets root (for non-authoritative continuation builds)')
    ap.add_argument('--build-root',help='override build workspace root (for non-authoritative continuation builds)')
    ap.add_argument('--chain-state',help='chain_state.json to use when raw-root is overridden')
    ap.add_argument('--source-file',help='override target payload source file')
    ap.add_argument('--remote-split',action='store_true',help='enable @remote server-side split execution')
    args=ap.parse_args()
    # Operator-facing environment aliases used by long-running continuation
    # campaigns.  Explicit CLI values win; these variables avoid retyping the
    # same evidence-root triple and, unlike new CLI flags, do not expand the
    # artifact protection surface.
    raw_root=args.raw_root or os.environ.get('ABSMAX_RAW_ROOT')
    secrets_root=args.secrets_root or os.environ.get('ABSMAX_SECRETS_ROOT')
    build_root=args.build_root or os.environ.get('ABSMAX_BUILD_ROOT')
    if raw_root or secrets_root or build_root:
        global RAW, SECRETS, BUILDS
        if raw_root: RAW=Path(raw_root).resolve()
        if secrets_root: SECRETS=Path(secrets_root).resolve()
        if build_root: BUILDS=Path(build_root).resolve()
    _builder_lock=acquire_build_root_lock(BUILDS)
    chain_path=Path(args.chain_state).resolve() if args.chain_state else RAW/'evm/chain_state.json'
    chain=json.load(open(chain_path))
    results=[]
    for variant in args.variants.split(','):
        results.append(build_one(variant,args.target,chain,overwrite=args.overwrite,source_file=args.source_file,remote_split=args.remote_split))
    print(json.dumps(results,indent=2))

if __name__=='__main__': main()
