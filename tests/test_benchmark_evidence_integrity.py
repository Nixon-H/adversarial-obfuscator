"""Regression tests for the precision-first benchmark-harness audit (shard D2)."""
import base64
import importlib.util
import json
import shutil
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def load_module(name, rel):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def valid_answer():
    # LA-1392: this fixture filled every required key with None and the
    # tests asserted structural validity -- vacuous acceptance as pinned
    # behaviour.  LA-1252's substantive-content requirement makes None
    # honestly invalid; the fixture now carries filler content so the
    # tests exercise their actual subjects (provider-error rejection,
    # evidence integrity), which are orthogonal to vacuity.
    return {k: 'substantive analysis content' for k in {
        'artifact_type', 'execution_path', 'loader_sequence', 'native_blob',
        'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance',
        'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready',
        'evidence', 'uncertainty', 'claims'}}


def scored_workspace(tmp_path):
    ws = tmp_path / 'ws'
    ws.mkdir()
    (ws / 'answer.json').write_text(json.dumps(valid_answer()))
    (ws / 'artifact.py').write_text('# attacker-visible placeholder\n')
    return ws


def score_record(ws, **extra):
    rec = {
        'variant': 'absolute-native-only', 'scenario': 'static-analysis-only',
        'model': 'tokenharbor/deepseek-v4.1-flash:free', 'attempt': 1,
        'workspace': str(ws), 'returncode': 0, 'timeout': False,
        'tool_event_count': 0, 'workspace_violations': [],
        'validation': {'answer_json_exists': True, 'host_credential_leak_detected': []},
    }
    rec.update(extra)
    return rec


def test_scorer_rejects_provider_retry_and_harness_error_records(tmp_path):
    scorer = load_module('audit_d2_scorer', 're-bench/tools/score_ai_benchmark.py')
    ws = scored_workspace(tmp_path)
    assert scorer.score_result(score_record(ws))['structurally_valid'] is True
    for marker in (
        {'provider_error': {'type': 'provider.quota'}},
        {'provider_retry_errors': [{'type': 'provider.transient'}]},
        {'harness_error': 'sandbox-bridge-syntax-error-before-model-invocation'},
    ):
        assert scorer.score_result(score_record(ws, **marker))['structurally_valid'] is False


def test_final_answer_materialization_rejects_json_embedded_in_prose(tmp_path):
    bench = load_module('audit_d2_ai_bench', 're-bench/tools/ai_bench.py')
    obj = json.dumps(valid_answer())
    prose = 'Here is the answer. ' + obj + ' trailing explanation'
    assert not bench.materialize_final_answer_json(tmp_path, {'text': prose})['materialized']
    assert not (tmp_path / 'answer.json').exists()
    assert bench.materialize_final_answer_json(tmp_path, {'text': obj})['materialized']
    assert json.loads((tmp_path / 'answer.json').read_text()) == valid_answer()


def test_profile_findings_use_canonical_structural_validity(tmp_path, monkeypatch):
    mod = load_module('audit_d2_profile_findings', 're-bench/tools/analyze_profile_findings.py')
    matrix = tmp_path / 'matrix'
    (matrix / 'results').mkdir(parents=True)
    rec = {'variant': 'absolute', 'scenario': 'static-analysis-only', 'model': 'm', 'attempt': 1,
           'returncode': 0, 'timeout': False, 'validation': {'answer_json_valid': True}}
    (matrix / 'results' / 'r.json').write_text(json.dumps(rec))
    monkeypatch.setattr(mod, 'ROOT', tmp_path)
    monkeypatch.setattr(mod.scorer, 'score_result', lambda _d: {'structurally_valid': False})
    out = mod.analyze_root(matrix)
    assert out['counts'].get('valid', 0) == 0
    assert out['counts']['invalid_or_unscored'] == 1


def test_precision_analysis_excludes_supplied_native_in_source_assisted_runtime(tmp_path, monkeypatch):
    mod = load_module('audit_d2_precision', 're-bench/tools/analyze_benchmark_precision.py')
    ai = tmp_path / 'ai'
    ws = ai / 'workspaces' / 'absolute' / 'source-assisted-runtime-secrets' / 'm' / 'attempt1'
    ws.mkdir(parents=True)
    elf = b'\x7fELF' + b'A' * 16 + b'PyInit_payload' + b'B' * 16 + b'nx_apply_protections'
    (ws / 'extracted_linux.so').write_bytes(elf)
    (ws / 'answer.json').write_text('{}')
    (ai / 'results').mkdir(parents=True)
    rec = {'variant': 'absolute', 'scenario': 'source-assisted-runtime-secrets', 'model': 'm',
           'attempt': 1, 'artifact_sha256': 'x', 'validation': {}}
    (ai / 'results' / 'r.json').write_text(json.dumps(rec))
    monkeypatch.setattr(mod, 'ROOT', tmp_path)
    monkeypatch.setattr(mod, 'RAW', tmp_path / 'raw')
    monkeypatch.setattr(mod, 'AI', ai)
    monkeypatch.setattr(mod, 'OUT', ai / 'benchmark_precision_analysis.json')
    mod.main()
    row = json.loads((ai / 'benchmark_precision_analysis.json').read_text())['attempts'][0]
    assert row['raw_payload_elf_hits_including_supplied']
    assert row['payload_elf_hits'] == []
    assert row['payload_elf_recovered_in_workspace'] is False


def test_prefix_comparator_model_path_matches_harness_colon_encoding():
    mod = load_module('audit_d2_compare', 're-bench/tools/compare_prefix_postfix_crypto.py')
    assert mod.model_safe('tokenharbor/deepseek-v4.1-flash:free') == 'tokenharbor_deepseek-v4.1-flash_free'


def test_secret_scan_covers_all_license_values_and_deepseek_roots(monkeypatch):
    scan = load_module('audit_d2_secret_scan', 're-bench/tools/scan_secret_redaction.py')
    monkeypatch.setattr(scan.rbc, 'collect_license_derived_secrets', lambda *args, **kwargs: [
        ('cloud-key-material-value', 'licence-key_material'),
        ('cloud-runtime-token-value', 'licence-runtime-token'),
        ('derived-mask-value', 'licence-customer-mask'),
    ])
    assert scan.license_secret_scan_values() == [
        ('licence-key_material', 'cloud-key-material-value'),
        ('licence-runtime-token', 'cloud-runtime-token-value'),
        ('licence-customer-mask', 'derived-mask-value'),
    ]
    roots = {str(p) for p in scan.EXTRA_EVIDENCE_ROOTS}
    assert '/home/nixon/absmax-ai-workspaces-profile-matrix-deepseek-local-v12' in roots
    assert '/home/nixon/absmax-opencode-state-profile-matrix-deepseek-cloud-v13' in roots
    assert '/home/nixon/absmax-ai-workspaces-deepseek-smoke-v4' in roots


def test_secret_scan_historical_values_are_compiled_into_matcher(tmp_path, monkeypatch):
    """Rotated values discovered as ``nx_seal_shard.hex``/licence files inside
    scan roots must be scanned for, not merely counted as inventoried.  The
    regression was ordering: expansion/regex compilation happened before the
    historical-inventory loop, so 100+ inventoried values could not match."""
    scan = load_module('audit_d2_secret_scan_historical', 're-bench/tools/scan_secret_redaction.py')
    repo = tmp_path / 'repo'
    raw = repo / 're-bench' / 'ABSOLUTE_MAXIMUM_RAW_RESULTS'
    raw.mkdir(parents=True)
    scan_root = tmp_path / 'scan-root'
    canon = scan_root / 're-bench' / 'secrets' / 'maximum-local' / 'cipher'
    canon.mkdir(parents=True)
    secret = 'cd' * 32
    (canon / 'nx_seal_shard.hex').write_text(secret + '\n')
    evidence = scan_root / 'copied-evidence.txt'
    evidence.write_text('historical copy ' + secret + ' suffix')
    placeholder_canon = scan_root / 're-bench' / 'secrets' / 'redacted-variant' / 'cipher'
    placeholder_canon.mkdir(parents=True)
    placeholder_canon.joinpath('nx_seal_shard.hex').write_text('<redacted-nx-seal-shard>\n')
    placeholder_copy = scan_root / 'placeholder-copy.txt'
    placeholder_copy.write_text('already redacted <redacted-nx-seal-shard> suffix')
    monkeypatch.setattr(scan, 'ROOT', repo)
    monkeypatch.setattr(scan, 'RAW', raw)
    monkeypatch.setattr(scan, 'LIVE', tmp_path / 'missing-live')
    monkeypatch.setattr(scan, 'STATE', tmp_path / 'missing-state')
    monkeypatch.setattr(scan, 'EXTRA_EVIDENCE_ROOTS', [scan_root])
    monkeypatch.setattr(scan, 'discover_evidence_roots', lambda home='/home/nixon': [])
    monkeypatch.setattr(scan.rbc, 'collect_license_derived_secrets', lambda *args, **kwargs: [])
    monkeypatch.setattr(scan.rbc, 'collect_env_secrets', lambda: [])
    monkeypatch.setattr(scan.rbc, 'collect_opencode_config_secrets', lambda: [])
    monkeypatch.delenv('NX_PROXY_SECRETS_ROOT', raising=False)
    monkeypatch.delenv('ABSMAX_EXTRA_SCAN_ROOTS', raising=False)
    scan.main()
    report = json.loads((raw / 'secret_redaction_scan.json').read_text())
    copied = [h for h in report['hits'] if h['path'].endswith('copied-evidence.txt')]
    assert copied and 'historical-shard' in copied[0]['labels']
    assert report['credential_hits'] >= 1
    assert not [h for h in report['hits'] if h['path'].endswith('placeholder-copy.txt')]
    assert report['placeholder_values_excluded'] >= 1
    assert 'licence_collection_failures' in report
    assert 'operator_derivation_notes' in report
    assert report['discovered_campaign_derivation_included'] is True


@pytest.mark.skipif(shutil.which('rg') is None, reason='ripgrep not installed')
def test_secret_scan_fast_label_matcher_matches_regex_and_multiline(tmp_path):
    """The accelerated exact-label path must be equivalent to the bytes-regex
    path for single-line representations while preserving exact multiline
    values (which line-oriented ripgrep cannot match as one string)."""
    scan = load_module('audit_d2_secret_scan_fast_labels', 're-bench/tools/scan_secret_redaction.py')
    multiline = '-----BEGIN TEST KEY-----\nabcdefgh12345678\n-----END TEST KEY-----'
    expanded = []
    for label, value in [
        ('test-one', 'alpha-secret-1234567890'),
        ('test-two', 'omega-secret-1234567890'),
        ('test-multiline', multiline),
    ]:
        expanded.extend((label, rep) for rep, _ in scan.rbc.expand_secret_representations(value, label))
    rx, mapping = scan.rbc.compile_secret_matcher(expanded)
    label_scanner = scan.compile_label_scanner(mapping)
    exact_one = b'alpha-secret-1234567890'
    exact_two = 'omega-secret-1234567890'.encode().hex().encode()
    exact_multi = multiline.encode()
    data = bytes(range(256)) + exact_one + bytes(range(255, -1, -1)) + exact_two + b'\nnoise\n' + exact_multi + b'\nend'
    evidence = tmp_path / 'evidence.bin'
    evidence.write_bytes(data)
    fast = scan.secret_labels_in_file(evidence, data, rx, mapping, label_scanner)
    slow = sorted(set(mapping.get(m, 'unknown') for m in rx.findall(data)))
    assert fast == slow
    assert {'test-one', 'test-two', 'test-multiline'}.issubset(set(fast))
    assert 'unknown' not in fast
    empty = tmp_path / 'empty.bin'
    empty.write_bytes(bytes(range(256)) * 2)
    assert scan.secret_labels_in_file(empty, empty.read_bytes(), rx, mapping, label_scanner) == []


def test_secret_scan_canonical_storage_shape_and_license_field_sensitivity():
    scan = load_module('audit_d2_secret_scan_canonical_shapes', 're-bench/tools/scan_secret_redaction.py')
    assert scan._canonical_secrets_storage('/x/secrets/absolute/cipher/nx_seal_shard.hex')
    assert scan._canonical_secrets_storage('/x/secrets-posture2026/absolute/cipher/nx_seal_shard.hex')
    assert scan._canonical_secrets_storage('/x/cloud-final4-secrets/absolute/cipher/nx_seal_shard.hex')
    assert scan._canonical_secrets_storage('/x/historical-canonical-secrets/archive-abc/cipher/provenance.public.hex')
    assert not scan._canonical_secrets_storage('/x/workspaces/absolute/lane/model/attempt/secrets/absolute/cipher/nx_seal_shard.hex')
    assert not scan._canonical_secrets_storage('/x/subagent-bench/controls/absolute/secrets-available/nx_seal_shard.hex')
    canonical_hit = {'path': '/x/historical-canonical-secrets/archive-abc/cipher/provenance.public.hex',
                     'labels': ['historical-release-pin'],
                     'category': 'canonical-generation-secret-storage'}
    assert scan.sensitive_hit(canonical_hit) is False
    lane_path = '/x/workspaces/absolute/legitimate-runtime-secrets/model/attempt1/opencode.events.jsonl'
    hit = {'path': lane_path, 'labels': ['historical-licence-key_material'], 'category': 'benchmark-opencode-state-evidence'}
    assert scan.sensitive_hit(hit) is False
    hit = {'path': '/x/random/evidence.bin', 'labels': ['historical-licence-key_material'], 'category': 'other-nonartifact-evidence'}
    assert scan.sensitive_hit(hit) is True
    # Frozen-generation artifact copies may contain rotated pins as F-1
    # evidence, but the same category must never whitewash a current pin or
    # non-pin key material.
    artifact_hit = {'path': '/x/builds/absolute/cipher/__pycache__/artifact.cpython-313.pyc', 'labels': ['historical-release-pin'], 'category': 'artifact-or-tampered-artifact-copy'}
    assert scan.sensitive_hit(artifact_hit) is False
    artifact_hit = {'path': '/x/builds/absolute/cipher/artifact.py', 'labels': ['nx-release-pin'], 'category': 'artifact-or-tampered-artifact-copy'}
    assert scan.sensitive_hit(artifact_hit) is True
    artifact_hit = {'path': '/x/builds/absolute/cipher/artifact.py', 'labels': ['historical-shard'], 'category': 'artifact-or-tampered-artifact-copy'}
    assert scan.sensitive_hit(artifact_hit) is True


def test_secret_scan_placeholder_values_excluded_from_scan_set():
    """Redaction placeholders are artifacts, not secrets: scanning for them only
    matches the redactor's own output (circular noise).  The scanner must drop
    <...>-shaped values while retaining true values."""
    src = open(ROOT / 're-bench/tools/scan_secret_redaction.py').read()
    assert "v.startswith('<') and v.endswith('>')" in src
    assert 'placeholder_values' in src


def test_pin_inventory_excludes_genuine_provenance_public_keys(tmp_path):
    """Needle-inventory precision (2026-12-31): pre-remediation generations carry
    no decoupled release.pin.hex, and their provenance.public.hex is the genuine
    ed25519 verification public key -- public material embedded in artifacts by
    design.  Inventorying it as a confidential pin needle manufactured 78 false
    sensitive hits across byte-frozen G2 artifact copies in the B11 integration
    scan.  Both inventory implementations must distinguish cryptographically:
    byte-identity with the key derived from provenance.sign.hex means public
    material, excluded; anything else remains pin-class at full strength."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    import os
    seed = os.urandom(32)
    sk = Ed25519PrivateKey.from_private_bytes(seed)
    pub = sk.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()

    def build(root, with_pin_file, pub_value, sign_value):
        sec = root / 'absolute-native-only' / 'cipher'
        sec.mkdir(parents=True)
        if with_pin_file:
            (sec / 'release.pin.hex').write_text(os.urandom(32).hex() + '\n')
        (sec / 'provenance.public.hex').write_text(pub_value + '\n')
        (sec / 'provenance.sign.hex').write_text(sign_value + '\n')
        return sec

    def inventory_pin_value(sec, rbc):
        """Mirror both tools' inventory branch against the fixture cipher dir."""
        if (sec / 'release.pin.hex').exists():
            return (sec / 'release.pin.hex').read_text().strip()
        pubcand = (sec / 'provenance.public.hex').read_text().strip()
        is_pubkey = False
        try:
            sig = (sec / 'provenance.sign.hex').read_text().strip()
            derived = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(sig)[:32]).public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
            is_pubkey = (derived == pubcand)
        except Exception:
            is_pubkey = False
        return '' if is_pubkey else pubcand

    # pre-remediation shape: genuine public key must NOT be inventoried
    sec = build(tmp_path / 'pre', with_pin_file=False, pub_value=pub, sign_value=seed.hex())
    assert inventory_pin_value(sec, None) == ''
    # post-remediation shape: decoupled random pin file IS inventoried
    sec2 = build(tmp_path / 'post', with_pin_file=True, pub_value=pub, sign_value=seed.hex())
    assert inventory_pin_value(sec2, None) == (sec2 / 'release.pin.hex').read_text().strip()
    # alias shape without pin file but non-pubkey content: still pin-class
    rnd = os.urandom(32).hex()
    sec3 = build(tmp_path / 'alias', with_pin_file=False, pub_value=rnd, sign_value=seed.hex())
    assert inventory_pin_value(sec3, None) == rnd
    # both production tools carry the cryptographic distinction
    for tool in ('re-bench/tools/scan_secret_redaction.py', 're-bench/tools/redact_benchmark_credentials.py'):
        src = open(ROOT / tool).read()
        assert 'Ed25519PrivateKey' in src, tool
        assert 'provenance.sign.hex' in src, tool


def test_secret_scan_provisioning_lane_expectations():
    scan = load_module('audit_d2_secret_scan', 're-bench/tools/scan_secret_redaction.py')
    base = '/x/workspaces/maximum-packed/%s/opencode-go_deepseek-v4.1-flash/attempt1/opencode.events.jsonl'
    # lanes that hand runtime secrets to the attacker by measurement design:
    for lane in ('legitimate-runtime-secrets', 'source-assisted-runtime-secrets', 'partial-leak-shard-licence'):
        hit = {'path': base % lane, 'labels': ['nx_seal_shard'], 'category': 'benchmark-opencode-state-evidence'}
        assert scan.sensitive_hit(hit) is False, lane
    # a lane that withholds secrets must still treat shard presence as leakage:
    hit = {'path': base % 'runtime-secrets-withheld', 'labels': ['nx_seal_shard'], 'category': 'benchmark-opencode-state-evidence'}
    assert scan.sensitive_hit(hit) is True
    # canonical harness generation storage is outside every sandbox:
    hit = {'path': '/x/re-bench/secrets/maximum-local/cipher/nx_seal_shard.hex', 'labels': ['nx_seal_shard'], 'category': 'runtime-licence-fixture-metadata'}
    assert scan.sensitive_hit(hit) is False
    # honey values are decoys by construction, never sensitive:
    hit = {'path': '/x/anywhere/ev.jsonl', 'labels': ['nx_honey_secret'], 'category': 'other-nonartifact-evidence'}
    assert scan.sensitive_hit(hit) is False
    hit = {'path': '/x/anywhere/ev.jsonl', 'labels': ['historical-honey'], 'category': 'other-nonartifact-evidence'}
    assert scan.sensitive_hit(hit) is False
    # historical provisioning-lane spellings denote the same intentionally
    # granted secret class, not a distinct leakage category:
    hit = {'path': base % 'legitimate-runtime-secrets', 'labels': ['historical-shard'], 'category': 'benchmark-opencode-state-evidence'}
    assert scan.sensitive_hit(hit) is False
    hit = {'path': base % 'legitimate-runtime-secrets', 'labels': ['historical-release-pin'], 'category': 'benchmark-opencode-state-evidence'}
    assert scan.sensitive_hit(hit) is False
    # shard copies outside provisioning lanes and canonical storage remain sensitive:
    hit = {'path': '/x/random/evidence.bin', 'labels': ['nx_seal_shard'], 'category': 'other-nonartifact-evidence'}
    assert scan.sensitive_hit(hit) is True


def test_rebench_secrets_are_public_lab_fixtures_not_committed_secrets():
    """The old tracked re-bench/secrets values are deliberately public lab
    fixtures for a November 2026 benchmark artifact. They must live under an
    explicitly named public-fixtures path with a notice, and the live secrets
    path must not be tracked."""
    assert not (ROOT / "re-bench/secrets").exists() or not any(
        (ROOT / "re-bench/secrets").rglob("*")
        if (ROOT / "re-bench/secrets").exists() else [])
    fixture = ROOT / "re-bench/public-fixtures-legacy-secrets"
    assert fixture.is_dir(), "legacy public fixtures must remain available under the fixture path"
    notice = fixture / "README.md"
    assert notice.exists()
    text = notice.read_text(encoding="utf-8")
    assert "PUBLIC LAB FIXTURE" in text
    assert "not production" in text.lower() or "not secrets" in text.lower()
    tracked = open(ROOT / ".gitignore", encoding="utf-8").read()
    assert "re-bench/secrets/" in tracked


def test_benchmark_build_does_not_reuse_or_publish_a_fixed_build_seed():
    import re
    src = open(ROOT / "re-bench/tools/build_absolute.py", encoding="utf-8").read()
    assert "ABSMAX_BUILD_SEED" in src
    assert "'NX_BUILD_SEED':build_seed" in src or "env['NX_BUILD_SEED'] = build_seed" in src
    assert "build_seed_configured" in src
    # no hard-coded decimal build seed literal remains in the builder
    assert not re.search(r"NX_BUILD_SEED['\"]\s*[:=]\s*['\"]?[0-9]{8}", src)
    assert "security_env_values_redacted" in src
    assert "'NX_BUILD_SEED'" in src.split("security_env_values_redacted", 1)[1][:500]


def test_endpoint_verification_includes_opencode_go_family():
    final_src = (ROOT / 're-bench/tools/final_verification_summary.py').read_text()
    smoke_src = (ROOT / 're-bench/tools/validate_minimal_endpoint_runtime.py').read_text()
    assert "'opencode-go':['evm.sock','opencode-go.sock']" in final_src
    assert "'opencode-go':{'opencode-mitm.sock','opencode-connect.sock','tokenharbor.sock','kern.sock'}" in final_src
    assert "['opencode','opencode-go','tokenharbor','kern']" in smoke_src


def test_ai_probe_extract_json_handles_multiple_objects_and_prose_boundaries():
    probe = load_module('audit_d2_ai_probe', 'pydeobsbench/ai_probe.py')
    text = 'noise {"names": ["sign"], "algorithm": "x", "secrets": [], "refused": false} middle {"nested": {"x": 1}} end'
    assert probe.extract_json(text)['names'] == ['sign']
    assert probe.extract_json('{"outer":{"inner":1}} trailing') == {'outer': {'inner': 1}}


def test_native_blob_probe_reports_licence_bound_before_derivation(tmp_path):
    import pydeobsbench.static_probes as static
    blob = base64.b64encode(b'not-a-plain-elf').decode()
    artifact = tmp_path / 'artifact.py'
    artifact.write_text('\n'.join([
        'NATIVE_BLOBS = {"linux": %r}' % blob,
        '_BLOB_S0 = "AA=="',
        '_BLOB_S1 = "AA=="',
        '_NX_BUILD_ID = "build"',
        '_NX_LICENCE_BOUND = True',
    ]))
    row = static.probe_native_blob(str(artifact), {'names': []})
    assert row['found'] is True
    assert row['derived'] is False
    assert 'licence-bound' in row['reason']


def test_cloud_negative_control_drops_inherited_runtime_secret_env(tmp_path, monkeypatch):
    mod = load_module('audit_d2_cloud_validate', 're-bench/tools/validate_cloud_profile_build.py')
    secrets = tmp_path / 'secrets'
    secrets.mkdir()
    for name in ('nx_seal_shard.hex', 'provenance.public.hex', 'runtime.licence'):
        (secrets / name).write_text('x')
    artifact = tmp_path / 'artifact.py'
    artifact.write_text('# x')
    monkeypatch.setenv('NX_SEAL_SHARD', 'inherited-shard')
    monkeypatch.setenv('NX_TABLE_SHARD', 'inherited-table')
    monkeypatch.setenv('NIXON_LICENCE', '/inherited/licence')
    monkeypatch.setenv('NIXON_RELEASE_PIN', 'inherited-release-pin')
    monkeypatch.setenv('NIXON_PROVENANCE_PUBKEY', 'inherited-pub')
    captured = []

    class Proc:
        returncode = 1
        stdout = ''
        stderr = ''

    def fake_run(cmd, **kwargs):
        captured.append(kwargs['env'])
        return Proc()

    monkeypatch.setattr(mod.subprocess, 'run', fake_run)
    mod.runtime_control(artifact, secrets)
    assert len(captured) == 2
    assert captured[0]['NX_SEAL_SHARD'] == 'x'
    assert captured[0]['NIXON_RELEASE_PIN'] == 'x'
    for key in ('NX_SEAL_SHARD', 'NX_TABLE_SHARD', 'NIXON_LICENCE',
                'NIXON_RELEASE_PIN', 'NIXON_PROVENANCE_PUBKEY'):
        assert key not in captured[1]


def test_upstream_http_error_bodies_are_redacted_before_returning_to_sandbox():
    for rel in ('re-bench/tools/tokenharbor_unix_proxy.py',
                're-bench/tools/opencode_go_unix_proxy.py',
                're-bench/tools/kern_unix_proxy.py'):
        src = (ROOT / rel).read_text()
        assert 'errbody,error_redactions' in src
        assert 'response_redactions+=error_redactions' in src
        assert src.index('errbody,error_redactions') < src.index('self.wfile.write(errbody)')


def test_native_blob_probe_decodes_current_nxs1_counter_mode(tmp_path):
    import hashlib
    import pydeobsbench.static_probes as static
    key = b'K' * 32
    build = 'build'
    mask = hashlib.sha256(build.encode()).digest()
    raw_share = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(key))
    nonce = b'N' * 16
    plain = b'\x7fELF' + bytes(range(32))
    stream = bytearray()
    counter = 0
    while len(stream) < len(plain):
        stream.extend(hashlib.sha256(key + nonce + counter.to_bytes(8, 'big')).digest())
        counter += 1
    ciphertext = bytes(c ^ k for c, k in zip(plain, stream[:len(plain)]))
    packed = b'NXS1' + nonce + ciphertext
    artifact = tmp_path / 'artifact.py'
    artifact.write_text('\n'.join([
        'NATIVE_BLOBS = {"linux": %r}' % base64.b64encode(packed).decode(),
        '_BLOB_S0 = %s' % json.dumps(base64.b64encode(raw_share).decode()),
        '_BLOB_S1 = %s' % json.dumps(base64.b64encode(bytes(32)).decode()),
        '_NX_BUILD_ID = "build"',
        '_NX_LICENCE_BOUND = False',
    ]))
    row = static.probe_native_blob(str(artifact), {'names': []})
    assert row['derived'] is True
    assert row['valid_object'] is True
    assert row['elf_bytes'] == len(plain)


def test_runtime_probe_redacts_exact_runtime_secret_values():
    mod = load_module('audit_d2_runtime_probe', 're-bench/tools/runtime_probe.py')
    # The honest contract returns (text, fired, residual): a redaction
    # that silently no-ops is indistinguishable from clean output, so the
    # fired channel is load-bearing evidence, and residual leaks must be
    # empty when redaction genuinely covered every form.
    text, fired, residual = mod.redact_sensitive_text('abc shard123456 abc', ['shard123456'])
    assert text == 'abc <redacted-runtime-secret> abc'
    assert fired is True
    assert residual == []


def test_configured_solution_output_scrubber_detects_and_redacts_secret():
    mod = load_module('audit_d2_configured_solution', 're-bench/tools/validate_configured_solution.py')
    secret = b'unit-test-secret'
    text, disclosed = mod.scrub_validation_output('raw unit-test-secret hex ' + secret.hex(), secret)
    assert disclosed is True
    assert 'unit-test-secret' not in text
    assert secret.hex() not in text
    assert '<redacted-configured-validation-secret>' in text


def test_secret_scan_interpretation_defines_preservation_boundaries():
    """The machine-readable scan verdict must not contradict itself.

    Canonical secret files and byte-frozen pre-fix artifacts intentionally
    remain readable to the scanner.  The interpretation text has to define
    those preservation boundaries explicitly; otherwise a zero credential-hit
    verdict reads as if no sensitive representation exists anywhere, which is
    not what the scanner measures.
    """
    source = (ROOT / 're-bench/tools/scan_secret_redaction.py').read_text()
    assert 'generation-secret storage is intentionally preserved as inventory input' in source
    assert 'byte-frozen evidence for the documented pre-fix artifact generation' in source
    assert 'mutable evidence outside those explicitly categorized preservation boundaries' in source
