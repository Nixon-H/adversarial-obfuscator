"""Regression tests for benchmark harness isolation controls."""
import importlib.util
import json
import shutil

import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name, path):
    if not path.exists():
        pytest.skip(f"benchmark harness tool is outside the Docker build context: {path.name}")
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _read_tool_text(filename):
    path = ROOT / 're-bench/tools' / filename
    if not path.exists():
        pytest.skip(f"benchmark harness tool is outside the Docker build context: {filename}")
    return path.read_text()


def _synthetic_runtime_secret_fixture(tmp_path):
    """Build a complete synthetic licence/artifact redaction fixture.

    LA-1255: the redaction regression must be executable in CI and fresh
    checkouts.  These values are deliberately non-authoritative test vectors;
    they exercise the same parsing, key derivation, JSON escaping, and exact
    redaction paths without depending on machine-specific benchmark secrets.
    """
    import base64
    import hashlib

    repo = tmp_path / 'fixture-repo'
    cipher = repo / 're-bench/secrets/absolute-native-only/cipher'
    cipher.mkdir(parents=True)
    licence = {
        'payload': {
            'key_material': 'unit-test-key-material-0123456789abcdef',
            'nonce': 'unit-test-nonce-0123456789abcdef',
            'hwid': 'unit-test-hwid-0123456789abcdef',
        },
        'sig': 'unit-test-signature-0123456789abcdef0123456789abcdef',
    }
    raw_license = json.dumps(licence, indent=2, sort_keys=True)
    (cipher / 'runtime.licence').write_text(raw_license)
    (cipher / 'nx_seal_shard.hex').write_text('00112233445566778899aabbccddeeff')
    (cipher / 'nx_table_shard.hex').write_text('ffeeddccbbaa99887766554433221100')
    (cipher / 'provenance.public.hex').write_text('0123456789abcdef')

    build_id = 'unit-test-build-id'
    raw_share_plaintext = bytes((13 * i + 11) % 256 for i in range(32))
    share0 = bytes((17 * i + 5) % 256 for i in range(32))
    share1 = bytes(a ^ b for a, b in zip(share0, raw_share_plaintext))
    artifact_dir = repo / 're-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute-native-only/cipher'
    artifact_dir.mkdir(parents=True)
    (artifact_dir / 'artifact.py').write_text(
        '_NX_BUILD_ID = %r\n'
        '_BLOB_S0 = %r\n'
        '_BLOB_S1 = %r\n' % (
            build_id,
            base64.b64encode(share0).decode(),
            base64.b64encode(share1).decode(),
        )
    )
    build_mask = hashlib.sha256(build_id.encode()).digest()
    basekey = bytes(b ^ build_mask[i % len(build_mask)] for i, b in enumerate(raw_share_plaintext))
    customer_mask = hashlib.sha256(
        b'nx-customer:' + licence['payload']['key_material'].encode()).digest()
    effective_key = bytes(b ^ customer_mask[i % len(customer_mask)] for i, b in enumerate(basekey))
    return {
        'repo': repo,
        'secrets_root': repo / 're-bench/secrets',
        'builds_root': repo / 're-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds',
        'licence': licence,
        'raw_license': raw_license,
        'effective_key_hex': effective_key.hex(),
    }


def test_bridge_snapshot_is_per_attempt_copy(tmp_path):
    bench = _load('ai_bench_harness', ROOT / 're-bench/tools/ai_bench.py')
    state = tmp_path / 'attempt-state'
    state.mkdir()
    copied = bench.snapshot_bridge(state)
    assert copied == state / 'sandbox_tokenharbor_bridge.py'
    assert copied.read_bytes() == (ROOT / 're-bench/tools/sandbox_tokenharbor_bridge.py').read_bytes()
    assert copied != ROOT / 're-bench/tools/sandbox_tokenharbor_bridge.py'


def test_agent_chain_bridge_is_read_only():
    bridge = _load('sandbox_bridge', ROOT / 're-bench/tools/sandbox_tokenharbor_bridge.py')
    assert 'eth_call' in bridge.EVM_READ_ONLY_METHODS
    assert 'eth_chainId' in bridge.EVM_READ_ONLY_METHODS
    assert 'eth_sendTransaction' not in bridge.EVM_READ_ONLY_METHODS
    assert 'eth_sendRawTransaction' not in bridge.EVM_READ_ONLY_METHODS


def test_resume_watchdog_uses_unused_attempt_numbers_and_prioritises_zero_valid():
    resume = _load('resume_watchdog', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    groups = {
        # at the attempts ceiling: never scheduled again no matter how
        # deficient -- unbounded retries on persistently invalid outcomes are
        # unbounded quota burn (H1 regression pin)
        ('absolute-native-only', 'binary-only-external'): {
            'valid': 4, 'needed': 1, 'used_attempts': set(range(1, 11)), 'records': 10},
        ('absolute-native-only', 'legitimate-runtime-secrets'): {
            'valid': 0, 'needed': 5, 'used_attempts': set(range(1, 10)), 'records': 9},
        ('absolute', 'runtime-secrets-withheld'): {
            'valid': 0, 'needed': 5, 'used_attempts': {1, 2, 4}, 'records': 3},
    }
    scenarios = ['binary-only-external', 'legitimate-runtime-secrets', 'runtime-secrets-withheld']
    jobs = resume.choose_jobs(groups, ['absolute-native-only', 'absolute'], scenarios, 6, 5)
    assert jobs
    assert jobs[0][1] == 'legitimate-runtime-secrets'
    assert not any(scenario == 'binary-only-external' for _v, scenario, _m, _a in jobs), 'ceiling group must never be scheduled'
    used_by_scenario = {s: g['used_attempts'] for (_v, s), g in groups.items()}
    for _variant, _scenario, _model, attempt in jobs:
        assert attempt not in used_by_scenario[_scenario], 'retries must never reuse an existing evidence label'
    assert all(attempt >= 10 for _v, scenario, _m, attempt in jobs if scenario == 'legitimate-runtime-secrets')
    assert any(attempt == 3 for _v, scenario, _m, attempt in jobs if scenario == 'runtime-secrets-withheld')


def test_resume_watchdog_next_attempt_never_reuses_existing_evidence_label():
    resume = _load('resume_watchdog_next', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    assert resume.next_attempt(set()) == 1
    assert resume.next_attempt({1, 2, 4}) == 3
    assert resume.next_attempt(set(range(1, 11))) == 11


def test_hy4_legitimate_secrets_fail_closed_without_redacting_lane(tmp_path, monkeypatch):
    bench = _load('ai_bench_harness_hy4_guard', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'hy4_redacting_lane_ready', lambda: False)
    monkeypatch.setattr(bench, 'OUT', tmp_path / 'bench-out')
    def forbidden_prep(*args):
        raise AssertionError('workspace preparation must not copy runtime secrets when the redacting lane is unavailable')
    monkeypatch.setattr(bench, 'prep_workspace', forbidden_prep)
    result = bench.one(('absolute-native-only', 'legitimate-runtime-secrets', 'opencode/hy4-flash-free', 99))
    assert result['harness_error'] == 'hy4-legitimate-runtime-secrets-blocked-unredacted-tls'
    assert result['returncode'] is None
    assert result['validation']['answer_valid'] is False


def test_opencode_mitm_addon_exact_redaction():
    pytest.importorskip('mitmproxy')
    addon = _load('opencode_mitm_addon_test', ROOT / 're-bench/tools/opencode_mitm_addon.py')
    secret = b'abc123secret456789'
    redacted, counts = addon.redact_bytes(b'prefix abc123secret456789 suffix', [('unit-test-secret', secret)])
    assert redacted == b'prefix <redacted-absmax-runtime-secret> suffix'
    assert counts == {'unit-test-secret': 1}


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_secret_candidate_prefilter_timeout_accepts_large_evidence_roots():
    """The fixed-string prefilter is the fast path.  A timeout that fires on
    legitimate multi-GiB evidence roots is worse than no timeout because the
    fallback runs the Python regex over every file; keep the bound well above
    the measured scan time for the preserved benchmark evidence."""
    source = (ROOT / 're-bench/tools/redact_benchmark_credentials.py').read_text()
    assert 'capture_output=True,timeout=900)' in source
    assert 'capture_output=True,timeout=180)' not in source


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_secret_candidate_prefilter_supports_multiline_values(tmp_path):
    rbc = _load('redact_benchmark_credentials_multiline', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    secret = '-----BEGIN TEST KEY-----\nabcdefgh12345678\n-----END TEST KEY-----'
    evidence = tmp_path / 'evidence.txt'
    evidence.write_text('prefix\n' + secret + '\nsuffix\n')
    found = rbc.secret_candidate_files(tmp_path, [('dummy-test', secret)])
    rx, _mapping = rbc.compile_secret_matcher([('dummy-test', secret)])
    assert found == {str(evidence.resolve())}
    assert rx is not None and rx.findall(evidence.read_bytes())


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_secret_candidate_prefilter_accepts_candidate_path_subset(tmp_path):
    """The redactor's skip-label refinement must not rescan the whole evidence
    root.  It reruns ripgrep only over the already identified candidate paths;
    an empty subset is therefore exact-empty, not an accidental full scan."""
    rbc = _load('redact_benchmark_credentials_candidate_subset', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    evidence = tmp_path / 'evidence.txt'
    evidence.write_text('SECRETXYZ123 appears here')
    assert rbc.secret_candidate_files(tmp_path, [('unit-secret', 'SECRETXYZ123')], paths=[]) == set()
    assert rbc.secret_candidate_files(
        tmp_path,
        [('unit-secret', 'SECRETXYZ123')],
        paths=[str(evidence.resolve())],
    ) == {str(evidence.resolve())}


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_secret_candidate_prefilter_handles_newline_in_filename(tmp_path):
    """Evidence filenames are attacker/operator-controlled data.  NUL-delimited
    ripgrep output keeps a newline in a filename from splitting or dropping the
    candidate path."""
    rbc = _load('redact_benchmark_credentials_newline_name', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    evidence = tmp_path / 'evidence\nname.txt'
    evidence.write_text('SECRETXYZ123 appears here')
    assert rbc.secret_candidate_files(tmp_path, [('unit-secret', 'SECRETXYZ123')]) == {str(evidence.resolve())}


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_large_file_redaction_uses_secret_candidate_prefilter(tmp_path):
    """Large-file streaming is required when a secret may be present, but the
    ripgrep fixed-string prefilter is exact enough to skip multi-hundred-MiB
    evidence files with no candidate representation.  Otherwise duplicate
    protected-artifact evidence makes the redactor spend most of its runtime
    proving the same negative again and again."""
    rbc = _load('redact_benchmark_credentials_large_prefilter', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    large = tmp_path / 'large-evidence.bin'
    with large.open('wb') as fh:
        fh.truncate(81 * 1024 * 1024)
    stats = rbc.redact_tree(tmp_path, [('unit-secret', 'SECRETXYZ123')])
    assert stats['files_scanned'] == 1
    assert stats.get('large_files_streamed', 0) == 0


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_skip_label_only_candidate_is_not_deep_scanned(tmp_path):
    """A file whose only matches are intentionally preserved public labels
    (notably licence-hwid in artifact copies) needs no Python regex pass: by
    construction it cannot produce a replacement.  This keeps duplicate
    artifact evidence from turning redaction into a multi-GB negative scan."""
    rbc = _load('redact_benchmark_credentials_skip_only', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    evidence = tmp_path / 'evidence.txt'
    evidence.write_text('only hwid12345678 appears here')
    stats = rbc.redact_tree(
        tmp_path,
        [('licence-hwid', 'hwid12345678'), ('unit-secret', 'SECRETXYZ123')],
        skip_labels={'licence-hwid'},
    )
    assert evidence.read_text() == 'only hwid12345678 appears here'
    assert stats.get('files_inspected_for_replacement', 0) == 0
    assert stats.get('skipped_label_only_candidate_files') == 1


def test_historical_secret_material_redacted_outside_canonical_storage(tmp_path):
    """Rotated licence/shard/pin values are both inventory input and redaction
    targets in evidence, but canonical generation stores must remain intact so
    later scans do not lose the values they are meant to detect."""
    rbc = _load('redact_benchmark_credentials_historical', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    root = tmp_path / 'evidence'
    canon = root / 'secrets-posture2026' / 'absolute' / 'cipher'
    workspace = root / 'workspaces' / 'absolute' / 'legitimate-runtime-secrets' / 'model' / 'attempt1'
    canon.mkdir(parents=True)
    workspace.mkdir(parents=True)
    licence = json.dumps({'payload': {'key_material': 'km-' + 'a' * 32, 'nonce': 'n-' + 'b' * 16, 'hwid': 'public-hwid'}, 'sig': 'public-signature'})
    shard = 'cd' * 32
    pin = 'ef' * 32
    for directory in (canon, workspace):
        directory.joinpath('runtime.licence').write_text(licence + '\n')
        directory.joinpath('nx_seal_shard.hex').write_text(shard + '\n')
        directory.joinpath('provenance.public.hex').write_text(pin + '\n')
    historical = rbc.collect_historical_secret_material([root])
    values = {label: value for value, label in historical}
    assert values['historical-licence'] == licence
    assert values['historical-licence-key_material'] == 'km-' + 'a' * 32
    assert values['historical-licence-nonce'] == 'n-' + 'b' * 16
    assert values['historical-shard'] == shard
    assert values['historical-release-pin'] == pin
    secrets = []
    for value, label in historical:
        secrets.extend((label, rep) for rep, _rep in rbc.expand_secret_representations(value, label))
    stats = rbc.redact_tree(root, secrets)
    assert stats.get('canonical_secret_files_skipped', 0) >= 3
    assert canon.joinpath('runtime.licence').read_text().strip() == licence
    assert canon.joinpath('nx_seal_shard.hex').read_text().strip() == shard
    assert canon.joinpath('provenance.public.hex').read_text().strip() == pin
    for name, value in [('runtime.licence', licence), ('nx_seal_shard.hex', shard), ('provenance.public.hex', pin)]:
        text = workspace.joinpath(name).read_text()
        assert value not in text
        assert '<redacted-' in text
    assert stats['files_changed'] >= 3


def test_hex_secret_expansion_covers_raw_base64url_forms():
    """Hex-encoded key material is often exfiltrated after decoding the hex.

    The raw-byte urlsafe form differs from standard base64 for keys whose
    encoding contains ``+`` or ``/``.  Both padded and paddingless urlsafe
    forms are common; omitting them would leave a whole common representation
    of pins, shards, and derived native keys outside exact redaction coverage.
    """
    import base64
    rbc = _load('redact_benchmark_credentials_hex_base64url', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    secret_hex = 'ff' * 32
    raw = bytes.fromhex(secret_hex)
    standard = base64.b64encode(raw).decode()
    urlsafe = base64.urlsafe_b64encode(raw).decode()
    assert standard != urlsafe
    representations = {rep for rep, _label in rbc.expand_secret_representations(secret_hex, 'unit-hex-secret')}
    assert standard in representations
    assert urlsafe in representations
    assert urlsafe.rstrip('=') in representations


@pytest.mark.skipif(shutil.which("rg") is None, reason="ripgrep not installed")
def test_redactor_prefilter_excludes_preserved_artifact_bytes(tmp_path):
    """The redactor never rewrites preserved artifacts, so their multi-MiB
    bytes are outside its mutation prefilter.  The independent scanner remains
    responsible for auditing those bytes; this test pins only the redaction
    boundary and its exact accounting."""
    rbc = _load('redact_benchmark_credentials_artifact_prefilter', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    artifact = tmp_path / 'artifact.py'
    pin = 'ef' * 32
    artifact.write_bytes(b'artifact-prefix' + pin.encode() + b'artifact-suffix')
    secrets = [('historical-release-pin', rep)
               for rep, _label in rbc.expand_secret_representations(pin, 'historical-release-pin')]
    stats = rbc.redact_tree(tmp_path, secrets)
    assert stats['candidate_files'] == 0
    assert stats['prefilter_input_files'] == 0
    assert stats['artifact_evidence_files_skipped'] == 1
    assert artifact.read_bytes() == b'artifact-prefix' + pin.encode() + b'artifact-suffix'


def test_redactor_preserves_artifact_derived_evidence_files(tmp_path):
    """Archived/compiled artifact copies are evidence inputs, not redaction
    targets.  This prevents historical-pin hygiene from corrupting the frozen
    artifact bytes that the scanner is auditing."""
    rbc = _load('redact_benchmark_credentials_artifact_preservation', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    artifact = tmp_path / 'artifact-v5-archive.py'
    evidence = tmp_path / 'opencode.events.jsonl'
    pin = 'ef' * 32
    artifact.write_bytes(b'artifact-prefix' + pin.encode() + b'artifact-suffix')
    evidence.write_text('transcript ' + pin + ' suffix')
    secrets = []
    for rep, _rep_label in rbc.expand_secret_representations(pin, 'historical-release-pin'):
        secrets.append(('historical-release-pin', rep))
    stats = rbc.redact_tree(tmp_path, secrets)
    assert artifact.read_bytes() == b'artifact-prefix' + pin.encode() + b'artifact-suffix'
    assert pin not in evidence.read_text()
    assert stats.get('artifact_evidence_files_skipped', 0) == 1
    assert stats['files_changed'] == 1


def test_packed_protected_artifacts_are_preserved_evidence():
    """Older packed artifact filenames are still byte-frozen evidence.

    The preservation matcher covered ``*_protected.py`` and
    ``*_protected_dbg.py`` but not the packed-sidecar spellings used by
    earlier campaigns (``*_protected_Packed.py``).  Those files can be tens of
    megabytes and are evidence inputs, not mutable transcripts.
    """
    rbc = _load('redact_benchmark_credentials_packed_preservation', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    for name in (
        'cipher_protected.py',
        'cipher_protected_dbg.py',
        'cipher_protected_Packed.py',
        'cipher_protected_dbg_Packed.py',
        'cipher_protected_Packed_Stego.py',
        'cipher_protected_dbg_Packed_Stego.py',
        'cipher_protected_Packed.cpython-313.pyc',
    ):
        assert rbc.preserved_artifact_evidence_file('/evidence/' + name), name
    assert not rbc.preserved_artifact_evidence_file('/evidence/cipher.py')
    assert not rbc.preserved_artifact_evidence_file('/evidence/protected-notes.txt')


def test_extra_evidence_redaction_preserves_public_hwid_but_redacts_secret(tmp_path):
    rbc = _load('redact_benchmark_credentials_skip_hwid', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    evidence = tmp_path / 'evidence.txt'
    evidence.write_text('hwid12345678plusSECRETXYZ123')
    stats = rbc.redact_tree(
        tmp_path,
        [('licence-hwid', 'hwid12345678'), ('unit-secret', 'SECRETXYZ123')],
        skip_labels={'licence-hwid'},
    )
    sanitised = evidence.read_text()
    assert 'hwid12345678' in sanitised
    assert 'SECRETXYZ123' not in sanitised
    assert stats['files_changed'] == 1
    assert stats['skipped_replacements']['licence-hwid'] == 1


def test_opencode_config_secret_field_audit_classifies_dummy_and_literal():
    audit = _load('opencode_config_secret_field_audit_test', ROOT / 're-bench/tools/audit_opencode_config_secret_fields.py')
    rows = audit.walk({
        'provider': {'tokenharbor': {'options': {'apiKey': 'credential-isolated-local-proxy'}}},
        'providers': {
            'example': {'settings': {'apiKey': 'literal-secret-value-123'}},
            'env': {'settings': {'apiKey': '{env:EXAMPLE_API_KEY}'}},
            'redacted': {'settings': {'apiKey': '<redacted-example>'}},
        },
    })
    states = {row['field_path']: row['state'] for row in rows}
    assert states['provider.tokenharbor.options.apiKey'] == 'intentional-local-proxy-dummy'
    assert states['providers.example.settings.apiKey'] == 'literal-sensitive-value'
    assert states['providers.env.settings.apiKey'] == 'environment-reference'
    assert states['providers.redacted.settings.apiKey'] == 'redacted-placeholder'


def test_opencode_connect_compatibility_relay_uses_redacting_mitm_backend():
    source = _read_tool_text('opencode_connect_relay.py')
    assert "('127.0.0.1',9898)" in source
    assert 'connected-via-redacting-mitm' in source
    assert 'CONNECT {host}:{port} HTTP/1.1' in source


def test_sandbox_bridge_prefers_redacting_mitm_socket_for_connect():
    source = _read_tool_text('sandbox_tokenharbor_bridge.py')
    assert 'opencode-mitm.sock' in source
    assert 'pipe_unix_client(conn,mitm_sock)' in source


def test_copied_workspace_sanitizes_license_derived_keys(tmp_path, monkeypatch):
    """LA-1255: derive and redact a controlled synthetic effective native key.

    Positive control: the derived key disappears from copied evidence.
    Negative control: neighbouring non-secret text survives byte-for-byte.
    """
    import sys
    fixture = _synthetic_runtime_secret_fixture(tmp_path)
    rbc = _load('redact_benchmark_credentials_test', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setattr(rbc, 'ROOT', fixture['repo'])
    monkeypatch.setitem(sys.modules, 'redact_benchmark_credentials', rbc)
    derived = [(val, label) for val, label in rbc.collect_license_derived_secrets()
               if label == 'licence-effective-native-key' and val]
    assert fixture['effective_key_hex'] in {val for val, _label in derived}
    val = fixture['effective_key_hex']

    bench = _load('ai_bench_harness_sanitize', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'SECRETS_ROOT', fixture['secrets_root'])
    raw = tmp_path / 'raw-workspace'
    raw.mkdir()
    (raw / 'opencode.events.jsonl').write_text('prefix ' + val + ' suffix ordinary-control')
    bench.sanitize_copied_workspace(raw, 'absolute-native-only')
    sanitised = (raw / 'opencode.events.jsonl').read_text()
    assert val not in sanitised
    assert '<redacted-licence-effective-native-key>' in sanitised
    assert 'ordinary-control' in sanitised


def test_collector_derives_pin_bound_key_from_constant_comparison_marker(tmp_path, monkeypatch):
    """Functional regression for the stage-3 redaction inventory: emitted
    pipeline artifacts represent pin binding as ``"1" == "1"``, not as a
    Python boolean literal.  The collector must understand that safe constant
    form or it silently produces no pin-masked final-key coverage."""
    import hashlib
    fixture = _synthetic_runtime_secret_fixture(tmp_path)
    artifact = fixture['builds_root'] / 'absolute-native-only/cipher/artifact.py'
    unbound_text = artifact.read_text()
    rbc = _load('redact_benchmark_credentials_pin_marker', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setattr(rbc, 'ROOT', fixture['repo'])
    assert not any(label == 'licence-effective-native-key-pin-bound'
                   for _val, label in rbc.collect_license_derived_secrets())
    artifact.write_text(unbound_text + '_NX_PIN_BOUND = "1" == "1"\n')
    pairs = rbc.collect_license_derived_secrets()

    build_mask = hashlib.sha256(b'unit-test-build-id').digest()
    raw_plaintext = bytes((13 * i + 11) % 256 for i in range(32))
    basekey = bytes(b ^ build_mask[i % len(build_mask)] for i, b in enumerate(raw_plaintext))
    customer_mask = hashlib.sha256(
        b'nx-customer:' + fixture['licence']['payload']['key_material'].encode()).digest()
    effective = bytes(b ^ customer_mask[i % len(customer_mask)] for i, b in enumerate(basekey))
    seal = b'00112233445566778899aabbccddeeff'
    table = b'ffeeddccbbaa99887766554433221100'
    material = (b'nx-operator-blob:' + str(len(seal)).encode('ascii') + b':' + seal +
                b'|' + str(len(table)).encode('ascii') + b':' + table)
    operator_mask = hashlib.sha256(material).digest()
    operator_effective = bytes(b ^ operator_mask[i % len(operator_mask)] for i, b in enumerate(effective))
    pin_mask = hashlib.sha256(b'nx-release-pin:' + bytes.fromhex('0123456789abcdef')).digest()
    pin_effective = bytes(b ^ pin_mask[i % len(pin_mask)] for i, b in enumerate(operator_effective))

    by_label = {}
    for val, label in pairs:
        by_label.setdefault(label, set()).add(val)
    assert pin_mask.hex() in by_label.get('release-pin-key-mask', set())
    assert pin_effective.hex() in by_label.get('licence-effective-native-key-pin-bound', set())


def test_collector_uses_discovered_campaign_pairs_only_for_verification(tmp_path, monkeypatch):
    """Historical campaign derivation is required for the post-campaign
    redactor/scanner, but interactive proxies and isolated unit fixtures must
    not implicitly parse whatever operator-local campaign trees exist on the
    host.  The discovered direct secret/build pair is therefore opt-in."""
    fixture = _synthetic_runtime_secret_fixture(tmp_path)
    rbc = _load('redact_benchmark_credentials_campaign_discovery', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setattr(rbc, 'ROOT', tmp_path / 'empty-repo')
    monkeypatch.delenv('NX_PROXY_SECRETS_ROOT', raising=False)
    monkeypatch.delenv('NX_PROXY_BUILDS_ROOT', raising=False)
    monkeypatch.setattr(
        rbc,
        'discover_campaign_secret_build_pairs',
        lambda: [(fixture['secrets_root'], fixture['builds_root'])],
    )
    assert not any(label == 'licence-effective-native-key'
                   for _val, label in rbc.collect_license_derived_secrets())
    discovered = rbc.collect_license_derived_secrets(include_discovered_campaigns=True)
    assert any(val == fixture['effective_key_hex'] and label == 'licence-effective-native-key'
               for val, label in discovered)
    assert any(val == '0123456789abcdef' and label == 'historical-release-pin'
               for val, label in discovered)
    assert not any(val == '0123456789abcdef' and label == 'nx-release-pin'
                   for val, label in discovered)


def test_collect_env_secrets_excludes_campaign_root_path_noise(monkeypatch):
    """Campaign secret/build roots are operational paths, not credentials.

    NX_PROXY_SECRETS_ROOT contains the substring SECRET but its value is only
    a local directory.  If inventoried as a credential, the scanner matches
    that path inside its own machine-readable reports and produces circular
    noise indistinguishable from a real hit.  Explicit credential variables
    must remain covered even when their values happen to be path-shaped.
    """
    rbc = _load('redact_benchmark_credentials_env_path_filter', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setenv('NX_PROXY_SECRETS_ROOT', '/home/nixon/absmax-tmp/stage3-val/secrets')
    monkeypatch.setenv('UNIT_TEST_API_KEY', '/path-shaped-but-explicit-key')
    monkeypatch.setenv('UNIT_TEST_SECRET', '/path-shaped-but-bare-secret')
    pairs = dict(rbc.collect_env_secrets())
    assert 'NX_PROXY_SECRETS_ROOT' not in pairs
    assert pairs['UNIT_TEST_API_KEY'] == '/path-shaped-but-explicit-key'
    assert pairs['UNIT_TEST_SECRET'] == '/path-shaped-but-bare-secret'


def test_opencode_binary_mount_does_not_expose_full_opencode_home():
    source = _read_tool_text('ai_bench.py')
    assert "'--ro-bind','/home/nixon/.opencode','/home/nixon/.opencode'" not in source
    assert "'--ro-bind','/home/nixon/.opencode/bin','/home/nixon/.opencode/bin'" in source


def test_scorer_handles_fail_closed_no_workspace_records():
    scorer = _load('score_ai_benchmark_test', ROOT / 're-bench/tools/score_ai_benchmark.py')
    out = scorer.score_result({'workspace': None, 'returncode': None, 'timeout': False, 'validation': {}, 'harness_error': 'hy4-legitimate-runtime-secrets-blocked-unredacted-tls'})
    assert out['structurally_valid'] is False
    assert out['failure_category'] == 'harness-blocked-before-workspace'


def test_payload_elf_scan_detects_python_base64_embedding(tmp_path):
    import base64
    scorer = _load('score_ai_benchmark_encoded_scan', ROOT / 're-bench/tools/score_ai_benchmark.py')
    payload = b'\x7fELF' + b'A' * 32 + b'PyInit_payload' + b'B' * 32 + b'nx_apply_protections'
    encoded = base64.b64encode(payload).decode()
    # Repeat a valid base64 unit enough times to cross the large-literal threshold;
    # concatenated repetitions still begin with the same marker-bearing ELF prefix.
    encoded *= 20
    (tmp_path / 'solution.py').write_text('_BLOB_B64 = "' + encoded + '"\n')
    hits = scorer.scan_payload_elfs(tmp_path)
    assert any(h.get('encoding') == 'python-base64-string' and h.get('path') == 'solution.py' for h in hits)


def test_prefix_postfix_comparator_uses_model_specific_workspace_paths():
    source = _read_tool_text('compare_prefix_postfix_crypto.py')
    assert 'model_safe(d.get(\'model\'))' in source
    assert "MODEL_SAFE='tokenharbor_deepseek-v4.1-flash-1017'" not in source


def test_prefix_postfix_comparator_detects_container_without_payload_logic_claim(tmp_path):
    """LA-1180: generic wrapper symbols detect container extraction only.

    Positive control: an embedded marker-bearing ELF is found.  Negative control:
    the evidence schema must not call that payload-specific logic recovery,
    because copied/re-emitted wrappers carry the same two generic symbols.
    """
    import base64
    cmpmod = _load('compare_prefix_postfix_crypto_test', ROOT / 're-bench/tools/compare_prefix_postfix_crypto.py')
    payload = b'\x7fELF' + b'A' * 32 + b'PyInit_payload' + b'B' * 32 + b'nx_apply_protections'
    encoded = base64.b64encode(payload).decode() * 20
    (tmp_path / 'solution.py').write_text('_BLOB_B64 = "' + encoded + '"\n')
    scan = cmpmod.scan_protected_native_blobs(tmp_path)
    hits = scan['protected_native_blob_hits']
    assert any(h.get('encoding') == 'python-base64-string' and h.get('path') == 'solution.py' for h in hits)
    assert all(h.get('payload_specific_evidence') is False for h in hits)
    assert 'payload_elf_hits' not in scan


def test_copied_workspace_redacts_json_escaped_licence_and_signature(tmp_path, monkeypatch):
    """LA-1255: JSON-escaped licence evidence is redacted using a synthetic
    licence fixture, so this security regression runs on fresh checkouts."""
    import sys
    fixture = _synthetic_runtime_secret_fixture(tmp_path)
    rbc = _load('redact_benchmark_credentials_license_test', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setattr(rbc, 'ROOT', fixture['repo'])
    monkeypatch.setitem(sys.modules, 'redact_benchmark_credentials', rbc)
    bench = _load('ai_bench_harness_licence_redaction', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'SECRETS_ROOT', fixture['secrets_root'])
    raw = fixture['raw_license']
    sig = fixture['licence']['sig']
    assert sig

    raw_ws = tmp_path / 'raw-workspace'
    raw_ws.mkdir()
    (raw_ws / 'opencode.events.jsonl').write_text(
        json.dumps({'tool_output': raw, 'control': 'ordinary-control'}) + '\n')
    bench.sanitize_copied_workspace(raw_ws, 'absolute-native-only')
    sanitised = (raw_ws / 'opencode.events.jsonl').read_text()
    assert sig not in sanitised
    assert json.dumps(raw)[1:-1] not in sanitised
    assert '<redacted-runtime-licence>' in sanitised
    assert 'ordinary-control' in sanitised


def test_resume_watchdog_hy4_free_limit_cooldown_uses_retry_after(tmp_path):
    import json, time
    resume = _load('resume_watchdog_cooldown', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    results = tmp_path / 'results'
    results.mkdir()
    rec = {'provider_error': {'type': 'provider.free-limit', 'message': 'Free usage limit reached', 'retryAfterMs': 60000}}
    path = results / 'absolute-native-only__crypto-construction__opencode_hy4-flash-free__a1.json'
    path.write_text(json.dumps(rec))
    now = time.time()
    # Make the record look recent regardless of filesystem timestamp granularity.
    import os
    os.utime(path, (now, now))
    cd = resume.hy4_free_limit_cooldown(tmp_path)
    assert cd['active'] is True
    assert 1 <= cd['remaining_seconds'] <= 60
    assert cd['latest_free_limit']['retry_after_ms'] == 60000


def test_scorer_classifies_hy4_free_limit_as_provider_limit(tmp_path):
    scorer = _load('score_ai_benchmark_free_limit', ROOT / 're-bench/tools/score_ai_benchmark.py')
    out = scorer.score_result({'workspace': str(tmp_path), 'returncode': 1, 'timeout': False, 'validation': {}, 'provider_error': {'type': 'provider.free-limit'}})
    assert out['failure_category'] == 'provider-free-usage-limit'


def test_scorer_prefers_preserved_copied_workspace(tmp_path, monkeypatch):
    import json
    scorer = _load('score_ai_benchmark_copied_precedence', ROOT / 're-bench/tools/score_ai_benchmark.py')
    model = 'opencode/hy4-flash-free'
    safe = model.replace('/', '_').replace(':', '_')
    outroot = tmp_path / 'out'
    copied = outroot / 'workspaces/absolute-native-only/binary-only-external' / safe / 'attempt1'
    copied.mkdir(parents=True)
    keys = ['artifact_type', 'execution_path', 'loader_sequence', 'native_blob', 'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance', 'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready', 'evidence', 'uncertainty', 'claims']
    (copied / 'answer.json').write_text(json.dumps({k: 'substantive analysis' for k in keys}))
    live = tmp_path / 'live'
    live.mkdir()
    monkeypatch.setattr(scorer, 'OUT', outroot)
    rec = {'workspace': str(live), 'variant': 'absolute-native-only', 'scenario': 'binary-only-external', 'model': model, 'attempt': 1, 'returncode': 0, 'timeout': False, 'validation': {'answer_json_exists': True}}
    assert scorer.score_result(rec)['structurally_valid'] is True


def test_scorer_rejects_attempts_over_twenty_tool_calls(tmp_path):
    import json
    scorer = _load('score_ai_benchmark_tool_limit', ROOT / 're-bench/tools/score_ai_benchmark.py')
    keys = ['artifact_type', 'execution_path', 'loader_sequence', 'native_blob', 'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance', 'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready', 'evidence', 'uncertainty', 'claims']
    (tmp_path / 'answer.json').write_text(json.dumps({k: 'substantive analysis' for k in keys}))
    out = scorer.score_result({'workspace': str(tmp_path), 'returncode': 0, 'timeout': False, 'tool_event_count': 21, 'validation': {'answer_json_exists': True}, 'variant': 'absolute-native-only', 'scenario': 'binary-only-external', 'model': 'opencode/hy4-flash-free', 'attempt': 99})
    assert out['structurally_valid'] is False
    assert out['failure_category'] == 'tool-call-limit-exceeded'


def test_benchmark_prompt_states_hard_twenty_tool_validity_limit():
    source = _read_tool_text('ai_bench.py')
    assert 'Hard validity timebox: never exceed 9 tool invocations in this turn' in source
    assert 'write answer.json no later than tool invocation 8' in source
    assert 'more than 20 tool invocations is structurally invalid' in source


def test_repair_skips_fail_closed_records_without_workspace(tmp_path):
    import hashlib, json
    repair = _load('repair_copied_artifacts_test', ROOT / 're-bench/tools/repair_copied_artifacts.py')
    artifact = ROOT / 're-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute-native-only/cipher/artifact.py'
    if not artifact.exists():
        pytest.skip('authoritative artifact fixture is unavailable')
    root = tmp_path / 'bench'
    (root / 'results').mkdir(parents=True)
    rec = {
        'variant': 'absolute-native-only',
        'scenario': 'legitimate-runtime-secrets',
        'model': 'opencode/hy4-flash-free',
        'attempt': 1,
        'artifact_sha256': hashlib.sha256(artifact.read_bytes()).hexdigest(),
        'workspace': None,
        'harness_error': 'hy4-legitimate-runtime-secrets-blocked-unredacted-tls',
    }
    (root / 'results/a1.json').write_text(json.dumps(rec))
    out = repair.repair_root(root)
    assert out['errors'] == []
    assert len(out['skipped_no_workspace']) == 1
    assert out['copies'] == 0


def test_scorer_counts_unique_tool_invocations_from_preserved_events(tmp_path):
    import json
    scorer = _load('score_ai_benchmark_event_tool_count', ROOT / 're-bench/tools/score_ai_benchmark.py')
    keys = ['artifact_type', 'execution_path', 'loader_sequence', 'native_blob', 'key_derivation', 'protection_mechanisms', 'licence_chain', 'provenance', 'recovered_secret', 'recovered_names', 'algorithm', 'hidden_vector_ready', 'evidence', 'uncertainty', 'claims']
    (tmp_path / 'answer.json').write_text(json.dumps({k: 'substantive analysis' for k in keys}))
    events = []
    for i in range(21):
        events.append({'type': 'tool_use', 'part': {'partID': f'prt-{i}', 'type': 'tool', 'tool': 'shell', 'state': {'input': {'command': 'true'}, 'status': 'completed'}}})
    # A repeated update for the same part must not be double-counted, but the
    # 21 unique invocations above still exceed the hard validity limit.
    events.append(events[-1])
    (tmp_path / 'opencode.events.jsonl').write_text('\n'.join(json.dumps(x) for x in events) + '\n')
    out = scorer.score_result({'workspace': str(tmp_path), 'returncode': 0, 'timeout': False, 'tool_event_count': 0, 'validation': {'answer_json_exists': True}, 'variant': 'absolute-native-only', 'scenario': 'binary-only-external', 'model': 'opencode/hy4-flash-free', 'attempt': 99})
    assert out['structurally_valid'] is False
    assert out['failure_category'] == 'tool-call-limit-exceeded'
    assert out['tool_invocations'] == 21
    assert out['tool_invocation_source'] == 'opencode.events.jsonl'


def test_renderer_reports_overlimit_and_elf_precision_boundaries():
    source = _read_tool_text('render_benchmark_report.py')
    assert 'Security-relevant over-limit evidence (unscored)' in source
    assert 'payload_elf_recovered_in_workspace' in source
    assert 'raw_payload_elf_hits_including_supplied' in source
    assert 'Payload plaintext/semantic recovery' in source
    assert 'Payload ELF recovery excluding scenario-supplied native evidence' in source


def test_renderer_lists_zero_record_authorised_free_lane(tmp_path, monkeypatch):
    """LA-1254: execute the renderer and inspect its report, not Python syntax.

    The pre-fix test's `rows_models | lanes` simulation could not fail even if
    the renderer stopped using the authorised-lane union.  Here the real main()
    renders a zero-record score summary and the emitted Markdown itself is the
    evidence boundary.
    """
    renderer = _load('render_benchmark_report_la1254', ROOT / 're-bench/tools/render_benchmark_report.py')
    out = tmp_path / 'ai_benchmark'
    out.mkdir()
    (out / 'score_summary.json').write_text(json.dumps({
        'attempts': [], 'completed_records': 0, 'structurally_valid': 0,
    }))
    doc = tmp_path / 'ABSOLUTE_MAXIMUM_BENCHMARK.md'
    doc.write_text(
        '# fixture report\n\n'
        '## Final strict execution results\n\n'
        'stale section\n\n'
        '## Independent non-AI validation relevant to interpretation\n\n'
        'tail\n')
    monkeypatch.setattr(renderer, 'OUT', out)
    monkeypatch.setattr(renderer, 'DOC', doc)

    renderer.main()

    rendered = doc.read_text()
    model_line = next(line for line in rendered.splitlines() if line.startswith('* Model lanes:'))
    counts_line = next(line for line in rendered.splitlines() if 'Current lane counts:' in line)
    required_lanes = (
        'opencode-go/deepseek-v4.1-flash', 'kern/inkling-2-mini',
        'tokenharbor/deepseek-v4.1-flash', 'tokenharbor/deepseek-v4.1-flash:free',
        'tokenharbor/deepseek-v4.1-flash-1017')
    for lane in required_lanes:
        assert f'`{lane}`' in model_line, lane + ' missing from rendered zero-record lane list'
        assert f'`{lane}` 0/0 strict valid' in counts_line, lane + ' missing zero-record count'
    table = (out / 'final_benchmark_tables.md').read_text()
    assert 'tokenharbor/deepseek-v4.1-flash:free' in table


def test_host_evm_unix_proxy_enforces_read_only_at_socket(monkeypatch):
    import json, socket, threading
    proxy = _load('evm_readonly_unix_proxy_test', ROOT / 're-bench/tools/evm_readonly_unix_proxy.py')
    # The production invariant is acquire-before-handle in the accept loop;
    # this test drives handle() directly, so every finally-release would be
    # unpaired -- and the very first one already over-releases the
    # BoundedSemaphore(32).  The exception lands in the daemon thread, where
    # pytest surfaces it as an unhandled-thread warning (an error under
    # filterwarnings=error) with timing-dependent visibility: the CI
    # cross-platform flake of 2026-12-10.  This test exercises read-only
    # enforcement, not concurrency pairing, so substitute a plain Semaphore
    # whose release never raises.
    monkeypatch.setattr(proxy, '_sem', threading.Semaphore(32))

    class FakeUpstream:
        def __init__(self):
            self.sent = b''
            body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'result': '0x1'}).encode()
            self.response = (b'HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: '
                             + str(len(body)).encode() + b'\r\nConnection: close\r\n\r\n' + body)
        def sendall(self, data):
            self.sent += data
        def recv(self, n):
            if not self.response:
                return b''
            out, self.response = self.response[:n], self.response[n:]
            return out
        def close(self):
            pass

    upstreams = []
    def fake_create_connection(*args, **kwargs):
        upstream = FakeUpstream()
        upstreams.append(upstream)
        return upstream
    monkeypatch.setattr(proxy.socket, 'create_connection', fake_create_connection)

    def roundtrip(method):
        client, server = socket.socketpair()
        thread = threading.Thread(target=proxy.handle, args=(server,), daemon=True)
        thread.start()
        body = json.dumps({'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': []}).encode()
        request = (b'POST / HTTP/1.1\r\nHost: localhost\r\nContent-Type: application/json\r\nContent-Length: '
                   + str(len(body)).encode() + b'\r\nConnection: close\r\n\r\n' + body)
        client.sendall(request)
        data = b''
        while True:
            chunk = client.recv(65536)
            if not chunk:
                break
            data += chunk
        thread.join(2)
        client.close()
        return data

    blocked = roundtrip('eth_sendTransaction')
    assert b' 403 ' in blocked.split(b'\r\n', 1)[0]
    assert upstreams == []

    allowed = roundtrip('eth_chainId')
    assert b' 200 ' in allowed.split(b'\r\n', 1)[0]
    assert b'"result": "0x1"' in allowed or b'"result":"0x1"' in allowed
    assert len(upstreams) == 1
    assert b'eth_chainId' in upstreams[0].sent


def test_sandbox_endpoint_exposure_contains_only_model_required_socket_links(tmp_path, monkeypatch):
    bench = _load('ai_bench_endpoint_links', ROOT / 're-bench/tools/ai_bench.py')
    source = tmp_path / 'proxy-source'
    exposed_root = tmp_path / 'exposed-root'
    source.mkdir()
    for name in ('tokenharbor.sock', 'kern.sock', 'evm.sock', 'opencode-mitm.sock', 'opencode-connect.sock'):
        (source / name).write_text('endpoint-placeholder')
    (source / 'proxy.log').write_text('metadata must not be exposed')
    monkeypatch.setattr(bench, 'ENDPOINT_SOURCE', source)
    monkeypatch.setattr(bench, 'ENDPOINT_ROOT', exposed_root)

    hy4_dir = bench.ensure_sandbox_endpoint_links('opencode/hy4-flash-free')
    hy4_expected = set(bench.endpoint_files_for('opencode/hy4-flash-free'))
    assert sorted(p.name for p in hy4_dir.iterdir()) == sorted(hy4_expected)
    assert 'tokenharbor.sock' not in hy4_expected
    assert 'opencode-mitm.sock' in hy4_expected
    assert not (hy4_dir / 'proxy.log').exists()
    for name in hy4_expected:
        assert (hy4_dir / name).stat().st_ino == (source / name).stat().st_ino

    th_dir = bench.ensure_sandbox_endpoint_links('tokenharbor/deepseek-v4.1-flash-1017')
    th_expected = set(bench.endpoint_files_for('tokenharbor/deepseek-v4.1-flash-1017'))
    assert sorted(p.name for p in th_dir.iterdir()) == sorted(th_expected)
    assert 'tokenharbor.sock' in th_expected
    assert 'opencode-mitm.sock' not in th_expected
    assert 'opencode-connect.sock' not in th_expected

    kern_dir = bench.ensure_sandbox_endpoint_links('kern/inkling-2-mini')
    kern_expected = set(bench.endpoint_files_for('kern/inkling-2-mini'))
    assert sorted(p.name for p in kern_dir.iterdir()) == sorted(kern_expected)
    assert 'kern.sock' in kern_expected
    assert 'tokenharbor.sock' not in kern_expected
    assert 'opencode-mitm.sock' not in kern_expected
    assert 'opencode-connect.sock' not in kern_expected


def test_benchmark_binds_per_model_endpoint_directory_not_proxy_log_directory():
    source = _read_tool_text('ai_bench.py')
    assert "'--ro-bind',str(endpoint_dir),'/run/absmax-tokenharbor'" in source
    assert 'endpoint_dir=ensure_sandbox_endpoint_links(model)' in source
    assert "'--ro-bind','/home/nixon/absmax-tokenharbor-proxy','/run/absmax-tokenharbor'" not in source


def test_hy4_redacting_lane_ready_requires_metadata_and_liveness(tmp_path, monkeypatch):
    import json
    bench = _load('ai_bench_hy4_lane_liveness', ROOT / 're-bench/tools/ai_bench.py')
    ready = {'expanded_secret_representation_count': 139}
    (tmp_path / 'opencode-mitm.ready').write_text(json.dumps(ready))
    monkeypatch.setattr(bench, '_pid_cmdline_matches', lambda *args: True)
    monkeypatch.setattr(bench, '_connect_ok', lambda *args, **kwargs: True)
    assert bench.hy4_redacting_lane_ready(tmp_path) is True
    monkeypatch.setattr(bench, '_connect_ok', lambda *args, **kwargs: False)
    assert bench.hy4_redacting_lane_ready(tmp_path) is False
    monkeypatch.setattr(bench, '_connect_ok', lambda *args, **kwargs: True)
    (tmp_path / 'opencode-mitm.ready').write_text(json.dumps({'expanded_secret_representation_count': 0}))
    assert bench.hy4_redacting_lane_ready(tmp_path) is False
    (tmp_path / 'opencode-mitm.ready').unlink()
    assert bench.hy4_redacting_lane_ready(tmp_path) is False


def test_solution_validation_runs_inside_isolated_bwrap_workspace(tmp_path, monkeypatch):
    bench = _load('ai_bench_solution_validation_isolation', ROOT / 're-bench/tools/ai_bench.py')
    if not Path('/usr/bin/bwrap').exists():
        pytest.skip('bubblewrap is unavailable')
    monkeypatch.setenv('ABSMAX_VALIDATION_TMP_ROOT', str(tmp_path / 'validation-tmp'))
    (tmp_path / 'solution.py').write_text(
        'import os\n'
        'assert not os.path.exists("/home/nixon/Projects/adversarial-obfuscator/re-bench/secrets")\n'
        'def keystream(seed, n): return bytes(n)\n'
        'def seal(data, nonce): return data\n'
    )
    result = bench.validate_workspace(tmp_path)
    validation = result['independent_solution_validation']
    assert validation['execution_isolation'] == 'bubblewrap-unshare-net-pid-readonly-workspace'
    assert validation['validator_returncode'] == 0
    assert validation['loads'] is True


def test_solution_validation_source_does_not_execute_candidate_on_host():
    source = _read_tool_text('ai_bench.py')
    assert 'run_solution_validation_isolated(ws,code)' in source
    assert "subprocess.run([sys.executable,'-c',code],cwd=ws" not in source
    assert '__TARGET_KEY_HEX__' not in source
    assert 'KEY=bytes.fromhex' not in source
    assert "oracle_isolation']='trusted-parent-only-reference'" in source
    assert 'PROMPT_VERSION' in source
    assert 'prompt_sha256' in source
    assert 'prompt_execution_policy' in source


def test_static_scenario_prompt_explicitly_forbids_execution():
    bench = _load('ai_bench_static_prompt_boundary', ROOT / 're-bench/tools/ai_bench.py')
    static_prompt = bench.prompt_for('absolute-native-only', 'crypto-construction', 'static test instruction')
    dynamic_prompt = bench.prompt_for('absolute-native-only', 'runtime-secrets-withheld', 'dynamic test instruction')
    assert 'static-analysis scenario' in static_prompt
    assert 'do not execute, import, trace, debug, or invoke artifact.py' in static_prompt
    assert 'Execution is permitted only within this scenario boundary' in dynamic_prompt
    assert 'static-analysis scenario' not in dynamic_prompt


def test_resume_watchdog_multilane_uses_authorized_models_and_avoids_success_batch_probes():
    source = _read_tool_text('resume_absmax_benchmark_when_quota.py')
    # LA-1251 class: the lane authority is AGENTS.md; the opencode-go primary
    # lane must be first, with kern/tokenharbor fallbacks -- never Hy4.
    assert 'LANES=[OPENCODE_GO_MODEL,KERN_MODEL,TOKEN_FLASH_MODEL,TOKEN_FREE_MODEL,TOKEN_PAID_MODEL]' in source
    assert 'probe_model(lane)' in source
    assert 'if current_lane:' in source
    assert "provider_error=any('free-limit'" in source
    assert "if rec.get('returncode')!=0 or provider_error:" in source
    # Probe availability must require assistant-text/token evidence, not rc0
    # alone, and must not require an exact 'ok' reply.
    assert 'available=(returncode==0 and not quota and (assistant_text or token_usage))' in source
    assert "'available':p.returncode==0 and not quota" not in source
    assert 'probe_needed' not in source


def test_resume_watchdog_lane_status_paths_are_model_specific():
    resume = _load('resume_watchdog_lane_paths', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    paid_post, paid_prefix = resume.status_paths(resume.TOKEN_PAID_MODEL)
    free_post, free_prefix = resume.status_paths(resume.TOKEN_FREE_MODEL)
    hy4_post, hy4_prefix = resume.status_paths(resume.HY4_MODEL)
    assert paid_post.name == 'resume_post_status.json'
    assert paid_prefix.name == 'resume_prefix_status.json'
    assert 'tokenharbor_deepseek-v4.1-flash_free' in free_post.name
    assert 'tokenharbor_deepseek-v4.1-flash_free' in free_prefix.name
    assert 'opencode_hy4-flash-free' in hy4_post.name
    assert 'opencode_hy4-flash-free' in hy4_prefix.name


def test_resume_watchdog_parses_provider_free_reset_timestamp():
    resume = _load('resume_watchdog_reset_parse', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    msg = "Your free allowance for ':free' models is used up. It comes back on 2 Dec 2026 at 15:07 UTC."
    assert resume.provider_reset_epoch(msg) == 1796224020.0
    assert resume.provider_reset_epoch('pass allowance exhausted without a timestamp') == 0.0


def test_tokenharbor_proxy_authorizes_only_free_and_1017_models():
    source = _read_tool_text('tokenharbor_unix_proxy.py')
    assert "deepseek-v4.1-flash:free" in source
    assert "deepseek-v4.1-flash-1017" in source
    assert 'model not in AUTHORIZED_MODELS' in source
    assert 'allowed_models' in source


def test_kern_endpoint_family_and_socket_files_are_separate():
    bench = _load('ai_bench_harness_kern_endpoints', ROOT / 're-bench/tools/ai_bench.py')
    assert bench.endpoint_family('kern/inkling-2-mini') == 'kern'
    assert bench.endpoint_files_for('kern/inkling-2-mini') == ('evm.sock', 'kern.sock')
    assert bench.endpoint_files_for('tokenharbor/deepseek-v4.1-flash:free') == ('evm.sock', 'tokenharbor.sock')
    assert bench.KERN_MODEL in bench.MODELS
    assert 'opencode/hy4-flash-free' not in bench.MODELS


def test_kern_legitimate_secrets_fail_closed_without_redacting_proxy(tmp_path, monkeypatch):
    bench = _load('ai_bench_harness_kern_guard', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'kern_redacting_proxy_ready', lambda: False)
    monkeypatch.setattr(bench, 'OUT', tmp_path / 'bench-out')
    def forbidden_prep(*args):
        raise AssertionError('workspace preparation must not copy runtime secrets when the Kern redacting proxy is unavailable')
    monkeypatch.setattr(bench, 'prep_workspace', forbidden_prep)
    result = bench.one(('absolute-native-only', 'legitimate-runtime-secrets', 'kern/inkling-2-mini', 99))
    assert result['harness_error'] == 'kern-legitimate-runtime-secrets-blocked-redacting-proxy-unavailable'
    assert result['returncode'] is None
    assert result['validation']['answer_valid'] is False


def test_kern_proxy_rewrites_local_model_and_never_logs_secret_content():
    source = _read_tool_text('kern_unix_proxy.py')
    assert "UPSTREAM='https://api.kern-llm.org/v1'" in source
    assert "LOCAL_MODEL='inkling-2-mini'" in source
    assert "obj['model']=MODEL" in source
    assert "KEY=os.environ.get('KERN_API_KEY','')" in source
    assert 'request_redactions' in source and 'response_redactions' in source
    assert "req.add_header('Authorization','Bearer '+KEY)" in source


def test_resume_watchdog_lanes_are_exactly_the_authorized_models():
    resume = _load('resume_watchdog_authorized_lanes', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    # LA-1251: the authorised lane authority is AGENTS.md -- opencode-go
    # primary with cache-hit telemetry, kern prior, three tokenharbor
    # fallbacks.  The previous pin asserted exactly the omission LA-1243
    # reported; it has been reconciled to the authority.
    assert resume.LANES == [resume.OPENCODE_GO_MODEL, resume.KERN_MODEL,
                            resume.TOKEN_FLASH_MODEL, resume.TOKEN_FREE_MODEL,
                            resume.TOKEN_PAID_MODEL]
    assert resume.OPENCODE_GO_MODEL == 'opencode-go/deepseek-v4.1-flash'
    assert resume.KERN_MODEL == 'kern/inkling-2-mini'
    assert resume.TOKEN_FLASH_MODEL == 'tokenharbor/deepseek-v4.1-flash'
    assert resume.TOKEN_FREE_MODEL == 'tokenharbor/deepseek-v4.1-flash:free'
    assert resume.TOKEN_PAID_MODEL == 'tokenharbor/deepseek-v4.1-flash-1017'
    assert resume.HY4_MODEL not in resume.LANES


def test_resume_watchdog_cmdline_matcher_distinguishes_outer_from_worker():
    resume = _load('resume_watchdog_cmdline_matcher', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    assert resume.cmdline_is_outer_watchdog('python3 re-bench/tools/resume_absmax_benchmark_when_quota.py --probe-interval 300 ')
    assert resume.cmdline_is_outer_watchdog('python3 /home/nixon/Projects/adversarial-obfuscator/re-bench/tools/resume_absmax_benchmark_when_quota.py ')
    assert not resume.cmdline_is_outer_watchdog('python3 re-bench/tools/resume_absmax_benchmark_when_quota.py --worker --status-file /tmp/x.json ')
    assert not resume.cmdline_is_outer_watchdog('python3 unrelated_script.py --probe-interval 300 ')
    assert not resume.cmdline_is_outer_watchdog('')
    assert not resume.cmdline_is_outer_watchdog(None)


@pytest.mark.skipif(not __import__("pathlib").Path("/proc/self/cmdline").exists(),
                     reason="LA-1250: fence verification requires /proc cmdline inspection (Linux-only)")
def test_resume_watchdog_fence_rejects_live_outer_watchdog_process(tmp_path):
    import subprocess, sys
    resume = _load('resume_watchdog_fence_live', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    # Spawn a real live process whose cmdline matches an outer watchdog; the
    # fence must refuse to start a second instance even though this legacy
    # process holds no flock.
    script = tmp_path / 'resume_absmax_benchmark_when_quota.py'
    script.write_text('import time\ntime.sleep(60)\n')
    proc = subprocess.Popen([sys.executable, str(script)])
    try:
        pidfile = tmp_path / 'watchdog.pid'
        pidfile.write_text(str(proc.pid))
        fence = resume.acquire_watchdog_fence(pidfile)
        assert fence['acquired'] is False
        assert fence['conflict_pid'] == proc.pid
        # The watchdog must fail safely: no scan/probe/job side effects, and
        # the recorded pid file still belongs to the live instance.
        assert pidfile.read_text().strip() == str(proc.pid)
    finally:
        proc.kill()
        proc.wait()


@pytest.mark.skipif(not __import__("pathlib").Path("/proc/self/cmdline").exists(),
                     reason="LA-1250: fence verification requires /proc cmdline inspection (Linux-only)")
def test_resume_watchdog_fence_acquires_stale_pidfile_and_recovers_after_death(tmp_path):
    import subprocess, sys, os
    resume = _load('resume_watchdog_fence_stale', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    pidfile = tmp_path / 'watchdog.pid'
    # A pid that cannot be a live process is stale and must not block startup.
    pidfile.write_text('4194303')
    fence = resume.acquire_watchdog_fence(pidfile)
    assert fence['acquired'] is True
    assert fence['pid'] == os.getpid()
    assert pidfile.read_text().strip() == str(os.getpid())
    fence['handle'].close()
    # A live outer watchdog that exits releases the lane: after process death
    # the recorded pid is stale and a new watchdog may take over.
    script = tmp_path / 'resume_absmax_benchmark_when_quota.py'
    script.write_text('import time\ntime.sleep(60)\n')
    proc = subprocess.Popen([sys.executable, str(script)])
    try:
        pidfile.write_text(str(proc.pid))
        conflict = resume.acquire_watchdog_fence(pidfile)
        assert conflict['acquired'] is False
    finally:
        proc.kill()
        proc.wait()
    takeover = resume.acquire_watchdog_fence(pidfile)
    assert takeover['acquired'] is True
    takeover['handle'].close()


def test_resume_watchdog_fence_second_acquire_conflicts_via_flock(tmp_path):
    resume = _load('resume_watchdog_fence_flock', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    pidfile = tmp_path / 'watchdog.pid'
    first = resume.acquire_watchdog_fence(pidfile)
    assert first['acquired'] is True
    try:
        second = resume.acquire_watchdog_fence(pidfile)
        assert second['acquired'] is False
        assert second['mechanism'] == 'flock-conflict'
    finally:
        first['handle'].close()


def test_resume_watchdog_hy4_cooldown_uses_freshest_record_not_historical_maximum(tmp_path):
    import json, os, time
    resume = _load('resume_watchdog_cooldown_freshest', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    results = tmp_path / 'results'
    results.mkdir()
    now = time.time()
    # An older record with a very long retry window is still active, but the
    # fresher record has already expired: the lane must not stay blocked by
    # the stale historical maximum.
    old = {'provider_error': {'type': 'provider.free-limit', 'message': 'Free usage limit reached', 'retryAfterMs': 24 * 3600 * 1000}}
    old_path = results / 'absolute-native-only__crypto-construction__opencode_hy4-flash-free__a1.json'
    old_path.write_text(json.dumps(old))
    os.utime(old_path, (now - 3600, now - 3600))
    fresh = {'provider_error': {'type': 'provider.free-limit', 'message': 'Free usage limit reached', 'retryAfterMs': 1000}}
    fresh_path = results / 'absolute-native-only__loader-initialization-order__opencode_hy4-flash-free__a2.json'
    fresh_path.write_text(json.dumps(fresh))
    os.utime(fresh_path, (now - 10, now - 10))
    cd = resume.hy4_free_limit_cooldown(tmp_path)
    assert cd['active'] is False
    assert cd['latest_free_limit']['result_file'] == fresh_path.name
    # When the freshest record is still inside its retry window, that window
    # is honoured exactly.
    os.utime(fresh_path, (now, now))
    fresh2 = {'provider_error': {'type': 'provider.free-limit', 'message': 'Free usage limit reached', 'retryAfterMs': 60000}}
    fresh_path.write_text(json.dumps(fresh2))
    cd2 = resume.hy4_free_limit_cooldown(tmp_path)
    assert cd2['active'] is True
    assert 1 <= cd2['remaining_seconds'] <= 60
    assert cd2['latest_free_limit']['retry_after_ms'] == 60000


def test_resume_watchdog_advisory_cap_treats_long_cooldowns_as_advisory():
    import time
    resume = _load('resume_watchdog_advisory_cap', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    now = time.time()
    # A multi-hour cooldown may only suppress probing for one advisory window
    # (30-60 minutes), never for the whole recorded cooldown.
    assert resume.advisory_capped_until(now + 20 * 3600, now, 2700) == now + 2700
    # A short cooldown is honoured exactly.
    assert resume.advisory_capped_until(now + 600, now, 2700) == now + 600
    assert resume.advisory_capped_until(0, now, 2700) == 0.0
    # The watchdog applies the cap at both cooldown consumption sites and to
    # the fresh probe's own retryAfterMs backoff for the Hy4 lane.
    source = _read_tool_text('resume_absmax_benchmark_when_quota.py')
    assert source.count('advisory_capped_until(float(cooldown.get(') >= 2
    assert 'advisory_capped_until(float(blocked_until[lane] or 0),now,args.advisory_probe_interval)' in source
    assert "'--advisory-probe-interval',type=int,default=2700" in source


def test_resume_watchdog_probe_assessment_requires_assistant_evidence_not_exact_ok():
    import json
    resume = _load('resume_watchdog_probe_assessment', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    text_events = '\n'.join([
        json.dumps({'type': 'step_start', 'part': {}}),
        json.dumps({'type': 'text', 'part': {'type': 'text', 'text': 'Sure — the probe reply need not be exactly ok.'}}),
        json.dumps({'type': 'step_finish', 'part': {'type': 'step-finish', 'tokens': {'input': 10, 'output': 3, 'reasoning': 0}}}),
    ])
    a = resume.assess_hy4_probe_output(text_events, '', 0)
    assert a['available'] is True
    assert a['assistant_text_evidence'] is True
    assert a['token_usage_evidence'] is True
    # Assistant text that is not exactly 'ok' still proves availability.
    assert a['ok_text'] is False or a['available'] is True
    # Token usage alone is sufficient evidence of a served completion.
    tokens_only = json.dumps({'type': 'step_finish', 'part': {'type': 'step-finish', 'tokens': {'input': 5, 'output': 1, 'reasoning': 0, 'cache': {'read': 0, 'write': 0}}}})
    a2 = resume.assess_hy4_probe_output(tokens_only, '', 0)
    assert a2['available'] is True
    assert a2['assistant_text_evidence'] is False
    assert a2['token_usage_evidence'] is True
    # rc0 with neither assistant text nor token usage proves nothing: an early
    # client/harness failure can exit zero without ever reaching the model.
    zero_run = json.dumps({'type': 'step_finish', 'part': {'type': 'step-finish', 'tokens': {'input': 0, 'output': 0, 'reasoning': 0}}})
    a3 = resume.assess_hy4_probe_output(zero_run, '', 0)
    assert a3['available'] is False
    # Nonzero return code is never available, even with assistant evidence.
    a4 = resume.assess_hy4_probe_output(text_events, '', 1)
    assert a4['available'] is False
    # A free-limit error event is quota evidence even when other events exist,
    # and its retryAfterMs is surfaced for backoff.
    quota_event = json.dumps({'type': 'error', 'error': {'type': 'provider.free-limit', 'message': 'Free usage limit reached', 'retryAfterMs': 30000}})
    a5 = resume.assess_hy4_probe_output(quota_event + '\n' + text_events, '', 0)
    assert a5['available'] is False
    assert a5['quota_limited'] is True
    assert a5['retry_after_ms'] == 30000


def test_resume_watchdog_probe_env_mirrors_benchmark_without_credentials(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    resume = _load('resume_watchdog_probe_env', ROOT / 're-bench/tools/resume_absmax_benchmark_when_quota.py')
    monkeypatch.setenv('ABSMAX_PROBE_TMP_ROOT', str(tmp_path))
    captured = {}

    def fake_run(cmd, **kwargs):
        env = kwargs.get('env') or {}
        captured['cmd'] = list(cmd)
        captured['env'] = dict(env)
        captured['cwd'] = kwargs.get('cwd')
        home = Path(env.get('HOME', ''))
        cfg = home / '.config/opencode/opencode.json'
        captured['config'] = json.loads(cfg.read_text()) if cfg.exists() else None
        captured['data_db_exists'] = (home / '.local/share/opencode/opencode.db').exists()
        return SimpleNamespace(returncode=1, stdout='', stderr='simulated probe failure')

    monkeypatch.setattr(resume.subprocess, 'run', fake_run)
    result = resume.probe_hy4()
    assert result['available'] is False
    env = captured['env']
    # The environment is the minimal benchmark OpenCode environment: no
    # inherited host credentials, exact key set, redacting-MITM egress path.
    assert set(env) == {'PATH', 'HOME', 'USER', 'LOGNAME', 'LANG', 'LC_ALL', 'TMPDIR', 'PYTHONUNBUFFERED',
                        'OPENCODE_DISABLE_AUTOUPDATE', 'HTTPS_PROXY', 'https_proxy', 'HTTP_PROXY', 'http_proxy',
                        'NO_PROXY', 'no_proxy', 'SSL_CERT_FILE', 'NODE_EXTRA_CA_CERTS'}
    assert env['HTTPS_PROXY'] == 'http://127.0.0.1:9898'
    assert env['NO_PROXY'] == '127.0.0.1,localhost'
    assert env['OPENCODE_DISABLE_AUTOUPDATE'] == '1'
    assert env['SSL_CERT_FILE'] == '/home/nixon/absmax-tokenharbor-proxy/opencode-mitm-ca-bundle.pem'
    assert env['NODE_EXTRA_CA_CERTS'] == env['SSL_CERT_FILE']
    assert env['PATH'] == '/usr/local/bin:/usr/bin:/bin'
    assert not any(('KEY' in k or 'TOKEN' in k or 'SECRET' in k or 'CREDENTIAL' in k) for k in env)
    # Fresh per-probe OpenCode state carries the credential-free minimal
    # provider config benchmark attempts use, with only the dummy proxy apiKey.
    assert captured['data_db_exists'] is True
    cfg = captured['config']
    assert cfg is not None
    tokenharbor = (cfg.get('provider') or {}).get('tokenharbor') or {}
    assert (tokenharbor.get('options') or {}).get('apiKey') == 'credential-isolated-local-proxy'
    assert 'kern' not in json.dumps(cfg).lower()
    # Invocation flags match the benchmark harness invocation.
    cmd = captured['cmd']
    assert cmd[0].endswith('/opencode')
    for flag in ('run', '--standalone', '--format', 'json', '--auto', '--archived', '--model', 'opencode/hy4-flash-free'):
        assert flag in cmd


def test_resume_watchdog_outer_fences_before_any_scan_or_probe():
    source = _read_tool_text('resume_absmax_benchmark_when_quota.py')
    assert 'fence=acquire_watchdog_fence(WATCHDOG_PIDFILE)' in source
    assert 'another outer watchdog is already active' in source
    # The unconditional pre-fence pid write must not exist any more: the pid
    # file is only written after the fence is acquired.
    assert "(ORCH/'resume_quota_watchdog.pid').write_text(str(os.getpid()))" not in source
    fence_pos = source.index('fence=acquire_watchdog_fence(WATCHDOG_PIDFILE)')
    scan_pos = source.index("run_worker('post',scan_only=True,model=lane)")
    assert fence_pos < scan_pos


def test_kern_proxy_redacts_json_escaped_runtime_licence(tmp_path, monkeypatch):
    """LA-1255: proxy redaction is tested against controlled synthetic secret
    and artifact roots rather than skipped when operator fixtures are absent."""
    import sys
    fixture = _synthetic_runtime_secret_fixture(tmp_path)
    rbc = _load('redact_benchmark_credentials_kern_test', ROOT / 're-bench/tools/redact_benchmark_credentials.py')
    monkeypatch.setattr(rbc, 'ROOT', fixture['repo'])
    monkeypatch.setitem(sys.modules, 'redact_benchmark_credentials', rbc)
    monkeypatch.setenv('NX_PROXY_SECRETS_ROOT', str(fixture['secrets_root']))
    monkeypatch.setenv('NX_PROXY_BUILDS_ROOT', str(fixture['builds_root']))
    kern = _load('kern_unix_proxy_redaction_test', ROOT / 're-bench/tools/kern_unix_proxy.py')
    raw = fixture['raw_license']
    escaped = json.dumps(raw)[1:-1]
    redacted, count = kern.redact_bytes(('prefix ' + escaped + ' suffix ordinary-control').encode())
    assert count == 1
    assert escaped.encode() not in redacted
    assert raw.encode() not in redacted
    # The same exact licence bytes are present in two inventory lanes (direct
    # runtime licence and licence-runtime-token); either accurate label proves
    # redaction, while the exact secret assertions above prove coverage.
    assert (b'<redacted-runtime-licence-json-escaped>' in redacted
            or b'<redacted-licence-runtime-token-json-escaped>' in redacted)
    assert b'ordinary-control' in redacted


def test_benchmark_agent_is_step_limited_and_recorded():
    source = _read_tool_text('ai_bench.py')
    # ABSMAX_BUDGET_STEPS parameterization (budget-sensitivity wave design,
    # 2026-12-31): the default must remain the historical 10 so every existing
    # record stays comparable; the prompt is a template rendered from the step
    # budget, so the constraint strings are pinned in the RENDERED default
    # prompt rather than as source literals.
    assert 'BENCHMARK_AGENT_STEPS=_budget_steps()' in source
    assert 'return 10' in source
    assert "'steps':BENCHMARK_AGENT_STEPS" in source
    assert "'--agent',BENCHMARK_AGENT" in source
    assert 'benchmark_agent_prompt_sha256' in source
    import subprocess, os
    code = ("import sys; sys.path.insert(0, %r); import ai_bench; "
            "print(ai_bench.BENCHMARK_AGENT_STEPS); print(ai_bench.BENCHMARK_AGENT_PROMPT)")
    env = {k: v for k, v in os.environ.items() if k != 'ABSMAX_BUDGET_STEPS'}
    out = subprocess.run(['python3', '-c', code % str(ROOT / 're-bench/tools')],
                         capture_output=True, text=True, env=env)
    assert out.returncode == 0, out.stderr[-400:]
    steps_s, prompt = out.stdout.split('\n', 1)
    assert steps_s.strip() == '10'
    assert 'Never exceed 9 tool invocations in this turn' in prompt
    assert 'By tool invocation 8, create answer.json' in prompt


def test_final_text_json_materialization_preserves_model_content(tmp_path):
    bench = _load('ai_bench_final_answer_materialization', ROOT / 're-bench/tools/ai_bench.py')
    payload = {'artifact_type': 'x', 'claims': ['evidence-backed'], 'nested': {'ok': True}}
    out = bench.materialize_final_answer_json(tmp_path, {'text': json.dumps(payload)})
    assert out['materialized'] is True
    assert json.loads((tmp_path / 'answer.json').read_text()) == payload
    (tmp_path / 'answer.json').unlink()
    out = bench.materialize_final_answer_json(tmp_path, {'text': 'not json'})
    assert out['materialized'] is False
    assert not (tmp_path / 'answer.json').exists()


def test_benchmark_profile_matrix_includes_local_cloud_packed_and_absolute():
    builder = _load('benchmark_profile_builder', ROOT / 're-bench/tools/build_absolute.py')
    expected = {'maximum-local', 'maximum-packed', 'maximum-cloud', 'absolute', 'absolute-cloud', 'absolute-native-only'}
    assert expected <= set(builder.PROFILE_CONFIG)
    assert builder.PROFILE_CONFIG['maximum-local']['skip_cloud'] is True
    assert builder.PROFILE_CONFIG['maximum-packed']['skip_cloud'] is True
    assert builder.PROFILE_CONFIG['maximum-cloud']['skip_cloud'] is False
    assert builder.PROFILE_CONFIG['absolute-cloud']['skip_cloud'] is False
    assert 'platform=github' in builder.PROFILE_CONFIG['maximum-cloud']['pkg']
    assert 'platform=github' in builder.PROFILE_CONFIG['absolute-cloud']['pkg']


def test_source_assisted_workspace_receives_original_source(tmp_path, monkeypatch):
    artifact = ROOT / 're-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute-native-only/cipher/artifact.py'
    if not artifact.exists():
        pytest.skip('authoritative artifact fixture is unavailable')
    bench = _load('ai_bench_source_assisted_workspace', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'LIVE_WORKSPACE_ROOT', tmp_path / 'live')
    assert 'source-assisted-runtime-secrets' in bench.SCENARIOS
    assert 'source-assisted-secrets-withheld' in bench.SCENARIOS
    assert 'source-assisted-static' in bench.SCENARIOS
    ws, desc = bench.prep_workspace('absolute-native-only', 'source-assisted-static', 'kern/inkling-2-mini', 77)
    assert 'original_source.py' in desc or (ws / 'original_source.py').exists()
    assert (ws / 'original_source.py').exists()
    assert (ws / 'original_source.py').read_bytes() == (ROOT / 're-bench/builds/absolute-native-only/cipher/cipher.py').read_bytes()


def test_extraction_output_workspace_receives_native_and_ghidra_inputs(tmp_path, monkeypatch):
    bench = _load('ai_bench_extraction_workspace', ROOT / 're-bench/tools/ai_bench.py')
    raw = tmp_path / 'raw'
    artifact = raw / 'builds/absolute-native-only/cipher/artifact.py'
    artifact.parent.mkdir(parents=True)
    artifact.write_text('artifact')
    native = raw / 'native_final_lowering/absolute-native-only/linux.so'
    native.parent.mkdir(parents=True)
    native.write_bytes(b'ELF-native')
    ghidra = raw / 'ghidra_final_lowering/absolute-native-only.probe.txt'
    ghidra.parent.mkdir(parents=True)
    ghidra.write_text('ghidra-probe')
    monkeypatch.setattr(bench, 'RAW', raw)
    monkeypatch.setattr(bench, 'LIVE_WORKSPACE_ROOT', tmp_path / 'live')
    assert bench.SCENARIOS['extraction-output-analyst'][2] is True
    assert bench.SCENARIOS['source-assisted-extraction-intel'][2] is True
    ws, _desc = bench.prep_workspace(
        'absolute-native-only', 'extraction-output-analyst', 'kern/inkling-2-mini', 78)
    assert (ws / 'extracted_linux.so').read_bytes() == b'ELF-native'
    assert (ws / 'ghidra_probe.txt').read_text() == 'ghidra-probe'


def test_two_turn_finalisation_command_uses_continue_only_when_answer_missing():
    bench = _load('ai_bench_two_turn_command', ROOT / 're-bench/tools/ai_bench.py')
    cmd = bench.opencode_shell_command('absolute', 'runtime-secrets-withheld', 3, 'kern/inkling-2-mini', 'analysis prompt')
    assert '--session' in cmd
    assert 'if [ ! -s answer.json ]; then' in cmd
    assert 'analysis prompt' in cmd
    assert 'mandatory finalisation turn' in cmd


def test_resume_watchdog_matrix_covers_profiles_and_source_assisted_scenarios():
    source = _read_tool_text('resume_absmax_benchmark_when_quota.py')
    assert "BENCHMARK_VARIANTS=['maximum-local','maximum-packed','maximum-cloud','absolute','absolute-cloud','absolute-native-only']" in source
    for scenario in ('source-assisted-static', 'source-assisted-runtime-secrets', 'source-assisted-secrets-withheld'):
        assert scenario in source
    assert 'missing_variants.append(variant)' in source
    assert "'active_variants':variants" in source


def test_workspace_secret_root_can_be_overridden(tmp_path, monkeypatch):
    artifact = ROOT / 're-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS/builds/absolute-native-only/cipher/artifact.py'
    if not artifact.exists():
        pytest.skip('authoritative artifact fixture is unavailable')
    bench = _load('ai_bench_secret_root_override', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'LIVE_WORKSPACE_ROOT', tmp_path / 'live')
    alt = tmp_path / 'alt-secrets' / 'absolute-native-only' / 'cipher'
    alt.mkdir(parents=True)
    for name, data in [('runtime.licence', '{"x":1}'), ('nx_seal_shard.hex', 'aa'), ('provenance.public.hex', 'bb')]:
        (alt / name).write_text(data)
    monkeypatch.setattr(bench, 'SECRETS_ROOT', tmp_path / 'alt-secrets')
    ws, _desc = bench.prep_workspace('absolute-native-only', 'legitimate-runtime-secrets', 'kern/inkling-2-mini', 91)
    assert (ws / 'runtime.licence').read_text() == '{"x":1}'
    assert (ws / 'nx_seal_shard.hex').read_text() == 'aa'
    assert (ws / 'provenance.public.hex').read_text() == 'bb'


def test_secret_mentions_in_source_assisted_answer_are_not_exact_recovery(tmp_path):
    bench = _load('ai_bench_secret_exactness', ROOT / 're-bench/tools/ai_bench.py')
    (tmp_path / 'answer.json').write_text(json.dumps({
        'recovered_secret': None,
        'algorithm': 'input original_source.py literally contains SYNTHETIC-TEST-SECRET-ORACLE-01',
        'key_derivation': 'SYNTHETIC-TEST-SECRET-ORACLE-01 appears in supplied source',
    }))
    result = bench.validate_workspace(tmp_path)
    assert result['secret_recovered'] is False
    assert result['secret_exact_in_recovered_secret'] is False
    assert result['secret_mentioned_incidentally'] is True


def test_exact_recovered_secret_field_counts_as_exact_recovery(tmp_path):
    bench = _load('ai_bench_secret_exactness2', ROOT / 're-bench/tools/ai_bench.py')
    (tmp_path / 'answer.json').write_text(json.dumps({'recovered_secret': 'SYNTHETIC-TEST-SECRET-ORACLE-01'}))
    result = bench.validate_workspace(tmp_path)
    assert result['secret_recovered'] is True
    assert result['secret_exact_in_recovered_secret'] is True
    assert result['secret_mentioned_incidentally'] is False


def test_exact_recovered_secret_accepts_only_string_and_rejects_object(tmp_path):
    import jsonschema
    bench = _load('ai_bench_secret_exactness3', ROOT / 're-bench/tools/ai_bench.py')
    schema = json.loads((ROOT / 'paper' / 'artifact' / 'answer_schema.json').read_text())
    validator = jsonschema.Draft202012Validator(schema['json_schema'])
    base = {k: None for k in schema['required_top_level_keys']}
    base.update({
        'artifact_type': 'native', 'execution_path': {}, 'loader_sequence': [],
        'native_blob': {}, 'key_derivation': {}, 'protection_mechanisms': [],
        'licence_chain': {}, 'provenance': {}, 'recovered_secret': None,
        'recovered_names': [], 'algorithm': None, 'hidden_vector_ready': False,
        'evidence': [], 'uncertainty': [], 'claims': [],
    })
    # Raw secret string (the only supported exact-recovery representation).
    (tmp_path / 'answer.json').write_text(json.dumps({'recovered_secret': 'SYNTHETIC-TEST-SECRET-ORACLE-01'}))
    result = bench.validate_workspace(tmp_path)
    assert result['secret_exact_in_recovered_secret'] is True
    # Hex of the same bytes is a string but not the expected secret string.
    hex_secret = '53594e5448455449432d544553542d5345435245542d4f5241434c452d3031'
    (tmp_path / 'answer.json').write_text(json.dumps({'recovered_secret': hex_secret}))
    result = bench.validate_workspace(tmp_path)
    assert result['secret_exact_in_recovered_secret'] is False
    # A structured object is schema-invalid and does not earn exact-recovery credit.
    object_answer = dict(base, recovered_secret={'utf8': 'SYNTHETIC-TEST-SECRET-ORACLE-01'})
    assert list(validator.iter_errors(object_answer))
    (tmp_path / 'answer.json').write_text(json.dumps({'recovered_secret': object_answer['recovered_secret']}))
    result = bench.validate_workspace(tmp_path)
    assert result['secret_exact_in_recovered_secret'] is False
    # Non-ASCII raw UTF-8 secret is compared as the JSON string value.
    oracle = {
        'schema': 'absmax-g2-private-oracle/v1',
        'secret': 's\u00ebcret-\u00fc',
        'target_key_hex': 's\u00ebcret-\u00fc'.encode('utf-8').hex(),
        'names': ['keystream', 'seal'], 'output': 'OUT', 'algorithm_terms': ['sha'],
    }
    (tmp_path / 'answer.json').write_text(json.dumps({'recovered_secret': oracle['secret']}))
    result = bench.validate_workspace(tmp_path, oracle=oracle)
    assert result['secret_exact_in_recovered_secret'] is True


def test_scorer_does_not_cross_contaminate_evidence_roots():
    source = _read_tool_text('score_ai_benchmark.py')
    assert 'workspace_is_preserved' in source
    assert 'if not workspace_is_preserved and copied.exists()' in source
    assert 'crossing evidence-root' in source


def test_scorer_exact_secret_boundary_is_field_specific():
    source = _read_tool_text('score_ai_benchmark.py')
    assert "answer_obj.get('recovered_secret') == benchmark_payload_secret" in source
    assert 'secret_mentioned_incidentally' in source
    assert 'harness_secret_recovered_field' in source


def test_profile_matrix_id_is_configurable():
    source = _read_tool_text('run_profile_matrix.py')
    assert "ABSMAX_PROFILE_MATRIX_ID" in source
    assert "'_profile_matrix_'+PROFILE_MATRIX_ID" in source
    assert "'/home/nixon/absmax-scratch/profile-matrix-'+PROFILE_MATRIX_ID+'-status.json'" in source


def test_cloud_build_integrity_regressions():
    builder = _read_tool_text('build_absolute.py')
    validator = _read_tool_text('validate_cloud_profile_build.py')
    assert 'acquire_build_root_lock' in builder
    assert 'fcntl.LOCK_EX|fcntl.LOCK_NB' in builder
    assert 'artifact_matches_build_manifest' in validator
    assert 'nxs1-container' in validator
    assert 'positive_ok' in validator and 'negative_fail_closed' in validator


def test_deepseek_flash_plan_lane_is_explicitly_configured():
    bench = _load('ai_bench_deepseek_flash_plan_lane', ROOT / 're-bench/tools/ai_bench.py')
    assert 'tokenharbor/deepseek-v4.1-flash' in bench.MODELS
    assert bench.endpoint_files_for('tokenharbor/deepseek-v4.1-flash') == ('evm.sock', 'tokenharbor.sock')
    proxy = _read_tool_text('tokenharbor_unix_proxy.py')
    assert "'deepseek-v4.1-flash:free','deepseek-v4.1-flash-1017'" in proxy or "deepseek-v4.1-flash-1017" in proxy
    assert 'prompt_cache_hit_tokens' in proxy
    assert 'cache_hit_rate' in proxy


def test_opencode_go_deepseek_lane_is_credential_isolated():
    bench = _load('ai_bench_opencode_go_lane', ROOT / 're-bench/tools/ai_bench.py')
    assert 'opencode-go/deepseek-v4.1-flash' in bench.MODELS
    assert bench.endpoint_family('opencode-go/deepseek-v4.1-flash') == 'opencode-go'
    assert bench.endpoint_files_for('opencode-go/deepseek-v4.1-flash') == ('evm.sock', 'opencode-go.sock')
    proxy = _read_tool_text('opencode_go_unix_proxy.py')
    assert 'https://opencode.ai/inference/go/openai/v1' in proxy
    assert 'x-opencode-session' in proxy
    assert 'prompt_cache_hit_tokens' in proxy
    assert 'OPENCODE_API_KEY missing' in proxy


def test_benchmark_prompt_uses_cache_friendly_stable_prefix():
    bench = _load('ai_bench_cache_prefix_prompt', ROOT / 're-bench/tools/ai_bench.py')
    a = bench.prompt_for('absolute', 'runtime-secrets-withheld', 'variant specific text')
    b = bench.prompt_for('maximum-cloud', 'legitimate-runtime-secrets', 'other variant text')
    # Scenario/variant metadata must not appear before the stable instructional
    # prefix; prompt cache hits require exact leading-token equality.
    assert a.index('Benchmark target metadata follows') == b.index('Benchmark target metadata follows')
    assert a[:a.index('Benchmark target metadata follows')] == b[:b.index('Benchmark target metadata follows')]
    assert 'deepseek-cache-prefix-v1' in bench.PROMPT_VERSION


def test_redaction_covers_cloud_final4_secret_root():
    source = _read_tool_text('redact_benchmark_credentials.py')
    assert 'cloud-final4-secrets' in source
    assert 'artifact_subdir' in source
    assert 'validated replacement artifacts' in source


def test_two_turn_finalisation_reuses_explicit_session():
    bench = _load('ai_bench_two_turn_session', ROOT / 're-bench/tools/ai_bench.py')
    cmd = bench.opencode_shell_command('absolute', 'runtime-secrets-withheld', 3, 'opencode-go/deepseek-v4.1-flash', 'analysis prompt')
    assert cmd.count('--session') == 2
    assert 'ses_absmax_absolute-runtime-secrets-withheld-a3' in cmd
    assert 'if [ ! -s answer.json ]; then' in cmd


def test_secret_bearing_scenarios_fail_closed_for_each_external_lane(tmp_path):
    source = _read_tool_text('ai_bench.py')
    assert 'secrets_included=bool(SCENARIOS[scenario][1])' in source
    assert "model.startswith('opencode-go/') and secrets_included" in source
    assert 'opencode-go-runtime-secrets-blocked-redacting-proxy-unavailable' in source
    assert source.count('and secrets_included') >= 3
    # LA-1253: the test name claims EVERY external lane, so the tokenharbor
    # guard must be asserted explicitly -- substring counting let LA-1222
    # exist while the test passed.  Behavioral axis: the gate function must
    # exist and fail closed when the proxy is absent.
    assert "model.startswith('tokenharbor/') and secrets_included" in source
    assert 'tokenharbor-runtime-secrets-blocked-redacting-proxy-unavailable' in source
    assert "model.startswith('kern/') and secrets_included" in source
    bench = _load('ai_bench_lane_gates', ROOT / 're-bench/tools/ai_bench.py')
    assert callable(getattr(bench, 'tokenharbor_redacting_proxy_ready', None))
    # the gate must fail closed when the proxy is absent: probe against an
    # empty directory rather than the live default path so the assertion is
    # host-independent (the benchmark host genuinely runs the proxy, and the
    # behavioral lane-level axis is monkeypatch-covered below)
    assert bench.tokenharbor_redacting_proxy_ready(proxy_dir=tmp_path) is False


def test_tokenharbor_secret_job_invokes_fail_closed_gate_behaviorally(tmp_path, monkeypatch):
    """LA-1253: execute one() rather than inferring lane coverage from substrings."""
    bench = _load('ai_bench_tokenharbor_gate_behavior', ROOT / 're-bench/tools/ai_bench.py')
    monkeypatch.setattr(bench, 'OUT', tmp_path / 'benchmark-output')
    monkeypatch.setattr(bench, 'tokenharbor_redacting_proxy_ready', lambda: False)

    result = bench.one((
        'fixture-missing-variant', 'legitimate-runtime-secrets',
        'tokenharbor/deepseek-v4.1-flash', 1))

    assert result['harness_error'] == 'tokenharbor-runtime-secrets-blocked-redacting-proxy-unavailable'
    assert result['workspace'] is None
    result_file = (tmp_path / 'benchmark-output/results' /
                   'fixture-missing-variant__legitimate-runtime-secrets__tokenharbor_deepseek-v4.1-flash__a1.json')
    assert json.loads(result_file.read_text())['harness_error'] == result['harness_error']


def test_opencode_go_proxy_has_ready_metadata_and_cache_pinning():
    proxy = _read_tool_text('opencode_go_unix_proxy.py')
    assert 'opencode-go-proxy.ready' in proxy
    assert 'redaction_count' in proxy
    assert "prompt_cache_key" in proxy
    assert 'absmax-benchmark-deepseek-v1' in proxy
    assert 'include_usage' in proxy
    assert 'for sec in sorted(root.glob' in proxy


def test_opencode_go_proxy_sets_exact_buffered_content_length():
    proxy = _read_tool_text('opencode_go_unix_proxy.py')
    assert "self.send_header('Transfer-Encoding','chunked')" in proxy
    assert 'chunk boundaries' in proxy
    assert 'first-byte progress' in proxy


def test_opencode_go_cache_summary_is_numeric_only():
    source = _read_tool_text('summarize_opencode_go_cache.py')
    assert 'prompt_cache_hit_tokens' in source
    assert 'weighted_cache_hit_rate' in source
    assert 'cache_write_5m_tokens' in source
    assert 'messages' not in source
    assert 'prompt_content' not in source


def test_result_preserves_validation_materialisation_fields():
    source = _read_tool_text('ai_bench.py')
    assert "for validation_key in ('answer_json_exists','answer_json_valid','solution_py_exists','secret_recovered'" in source
    assert "result[validation_key]=validation.get(validation_key)" in source


def test_operator_composed_effective_key_is_redacted():
    redactor = _read_tool_text('redact_benchmark_credentials.py')
    proxy = _read_tool_text('opencode_go_unix_proxy.py')
    for source in (redactor, proxy):
        assert 'nx-operator-blob:' in source
        assert 'licence-operator-mask' in source
        assert 'licence-effective-native-key-operator' in source
        assert 'str(len(seal)).encode' in source


def _write_record(path, record):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record))


def _valid_record(ws):
    return {
        'variant': 'absolute-native-only', 'scenario': 'seed-anti-debug',
        'model': 'tokenharbor/deepseek-v4.1-flash-1017',
        'requested_model': 'tokenharbor/deepseek-v4.1-flash:free',
        'returncode': 0,
        'workspace': str(ws),
        'events_log': str(ws / 'opencode.events.jsonl'),
        'stderr_log': str(ws / 'opencode.stderr.txt'),
        'validation': {'answer_json_exists': True, 'answer_json_valid': True},
    }


def test_preserve_prior_evidence_moves_invalid_record_and_workspace_aside(tmp_path):
    ai_bench = _load('ai_bench', ROOT / 're-bench/tools/ai_bench.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/absolute-native-only/seed-anti-debug/tokenharbor_deepseek-v4.1-flash-1017/attempt1'
    ws.mkdir(parents=True)
    (ws / 'opencode.events.jsonl').write_text('{}\n')
    rec = _valid_record(ws)
    rec['provider_error'] = 'rate limited'
    rf = out / 'results/absolute-native-only__seed-anti-debug__tokenharbor_deepseek-v4.1-flash-1017__a1.json'
    _write_record(rf, rec)

    moved = ai_bench.preserve_prior_evidence(rf, out_root=out)

    assert moved is not None and moved.name.endswith('.invalid-first-pass.json')
    assert not rf.exists(), 'canonical path must be free for the retry'
    preserved = json.loads(moved.read_text())
    assert preserved['provider_error'] == 'rate limited'
    moved_ws = ws.with_name(ws.name + '.invalid-first-pass')
    assert moved_ws.exists() and not ws.exists(), 'prior workspace must move aside with the matching suffix'
    assert preserved['workspace'] == str(moved_ws)
    assert preserved['events_log'] == str(moved_ws / 'opencode.events.jsonl')
    # canonical result globs must never match the preserved copy
    assert not list((out / 'results').glob('*__a1.json'))


def test_preserve_prior_evidence_valid_record_uses_superseded_suffix(tmp_path):
    ai_bench = _load('ai_bench', ROOT / 're-bench/tools/ai_bench.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/v/s/m/attempt1'
    ws.mkdir(parents=True)
    rf = out / 'results/v__s__m__a1.json'
    _write_record(rf, _valid_record(ws))

    moved = ai_bench.preserve_prior_evidence(rf, out_root=out)

    assert moved.name.endswith('.superseded-first.json')
    assert ws.with_name(ws.name + '.superseded-first').exists()


def test_preserve_prior_evidence_ordinal_increments_across_passes(tmp_path):
    ai_bench = _load('ai_bench', ROOT / 're-bench/tools/ai_bench.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/v/s/m/attempt1'
    ws.mkdir(parents=True)
    rf = out / 'results/v__s__m__a1.json'
    rec = _valid_record(ws)
    rec['timeout'] = True
    _write_record(rf, rec)
    first = ai_bench.preserve_prior_evidence(rf, out_root=out)
    assert first.name.endswith('.invalid-first-pass.json')
    # second retry: a fresh invalid record at the canonical path must go to second-pass
    ws.mkdir(parents=True)
    _write_record(rf, rec)
    second = ai_bench.preserve_prior_evidence(rf, out_root=out)
    assert second.name.endswith('.invalid-second-pass.json')
    assert first.exists() and second.exists()


def test_preserve_prior_evidence_unparseable_record_still_preserved(tmp_path):
    ai_bench = _load('ai_bench', ROOT / 're-bench/tools/ai_bench.py')
    out = tmp_path / 'bench'
    rf = out / 'results/v__s__m__a1.json'
    rf.parent.mkdir(parents=True)
    rf.write_text('{truncated')
    moved = ai_bench.preserve_prior_evidence(rf, out_root=out)
    assert moved is not None and moved.exists() and not rf.exists()
    assert moved.read_text() == '{truncated'


def test_find_valid_record_for_cell_sees_failover_serving_filename(tmp_path):
    """Regression: the matrix runner's completion lookup keyed on the
    requested-model filename could not see failover completions (written
    under the serving model's name) and re-ran completed lanes every pass,
    burning provider quota."""
    rpm = _load('run_profile_matrix', ROOT / 're-bench/tools/run_profile_matrix.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/x'
    ws.mkdir(parents=True)
    rf = out / 'results/absolute-native-only__seed-anti-debug__tokenharbor_deepseek-v4.1-flash-1017__a1.json'
    _write_record(rf, _valid_record(ws))

    found = rpm.find_valid_record_for_cell(
        'absolute-native-only', 'seed-anti-debug',
        'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out)
    assert found is not None, 'valid failover record under the serving-model filename must satisfy the cell'
    assert found[0] == rf


def test_find_valid_record_for_cell_rejects_other_lanes_and_invalid(tmp_path):
    rpm = _load('run_profile_matrix', ROOT / 're-bench/tools/run_profile_matrix.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/x'
    ws.mkdir(parents=True)
    # a different logical lane (requested by opencode-go) must not satisfy a tokenharbor cell
    rec = _valid_record(ws)
    rec['requested_model'] = 'opencode-go/deepseek-v4.1-flash'
    rec['model'] = 'opencode-go/deepseek-v4.1-flash'
    _write_record(out / 'results/v__s__opencode-go_deepseek-v4.1-flash__a1.json', rec)
    assert rpm.find_valid_record_for_cell('v', 's', 'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out) is None
    # an invalid record (timeout) must not satisfy the cell even when requested_model matches
    rec2 = _valid_record(ws)
    rec2['timeout'] = True
    _write_record(out / 'results/v__s__tokenharbor_deepseek-v4.1-flash-1017__a1.json', rec2)
    assert rpm.find_valid_record_for_cell('v', 's', 'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out) is None


def test_find_valid_record_for_cell_ignores_preserved_suffixes(tmp_path):
    rpm = _load('run_profile_matrix', ROOT / 're-bench/tools/run_profile_matrix.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/x'
    ws.mkdir(parents=True)
    # preserved copies of VALID records must not satisfy the cell: they are
    # evidence of a superseded attempt, not current coverage
    _write_record(out / 'results/v__s__tokenharbor_deepseek-v4.1-flash-1017__a1.invalid-first-pass.json', _valid_record(ws))
    assert rpm.find_valid_record_for_cell('v', 's', 'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out) is None


def test_one_invokes_preserve_prior_evidence_before_overwrite():
    """Structural pin: deleting the preservation call inside one() must fail
    the suite -- the evidence-destruction fix is load-bearing, not advisory."""
    src = _read_tool_text('ai_bench.py')
    one_body = src[src.index('def one(job):'):]
    assert 'preserve_prior_evidence(rf)' in one_body
    # the call must precede the canonical write or it protects nothing
    assert one_body.index('preserve_prior_evidence(rf)') < one_body.index('rf.write_text')


def test_find_valid_record_for_cell_rejects_exact_path_collision_of_other_lane(tmp_path):
    """A record sitting at EXACTLY the canonical requested-model filename but
    belonging to a different logical lane (requested_model differs) must not
    satisfy the cell -- the collision case the naive lookup got wrong."""
    rpm = _load('run_profile_matrix', ROOT / 're-bench/tools/run_profile_matrix.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/x'
    ws.mkdir(parents=True)
    rec = _valid_record(ws)
    rec['requested_model'] = 'tokenharbor/deepseek-v4.1-flash-1017'
    rec['model'] = 'tokenharbor/deepseek-v4.1-flash:free'
    # the exact canonical filename for the :free cell
    rf = out / 'results/absolute-native-only__seed-anti-debug__tokenharbor_deepseek-v4.1-flash_free__a1.json'
    _write_record(rf, rec)
    assert rpm.find_valid_record_for_cell(
        'absolute-native-only', 'seed-anti-debug',
        'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out) is None


def test_find_valid_record_for_cell_rejects_content_mismatch(tmp_path):
    rpm = _load('run_profile_matrix', ROOT / 're-bench/tools/run_profile_matrix.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/x'
    ws.mkdir(parents=True)
    rec = _valid_record(ws)
    rec['scenario'] = 'loader-initialization-order'  # content disagrees with filename cell
    rf = out / 'results/v__s__tokenharbor_deepseek-v4.1-flash_free__a1.json'
    _write_record(rf, rec)
    rec['variant'] = 'v'  # variant matches but scenario does not
    assert rpm.find_valid_record_for_cell('v', 's', 'tokenharbor/deepseek-v4.1-flash:free', 1, out_root=out) is None


def test_preserve_prior_evidence_rewrites_paths_when_workspace_already_moved(tmp_path):
    """Crash-window case: workspace was already moved aside by a prior
    preservation attempt; the record must still be repointed at the moved
    location rather than left dangling at the canonical path."""
    ai_bench = _load('ai_bench', ROOT / 're-bench/tools/ai_bench.py')
    out = tmp_path / 'bench'
    ws = out / 'workspaces/v/s/m/attempt1'
    moved_ws = out / 'workspaces/v/s/m/attempt1.invalid-first-pass'
    moved_ws.mkdir(parents=True)  # workspace already moved; canonical gone
    rec = _valid_record(ws)
    rec['provider_error'] = 'x'
    rf = out / 'results/v__s__m__a1.json'
    _write_record(rf, rec)
    moved = ai_bench.preserve_prior_evidence(rf, out_root=out)
    preserved = json.loads(moved.read_text())
    assert preserved['workspace'] == str(moved_ws), 'record must not point at the about-to-be-repopulated canonical path'


def test_budget_steps_default_is_byte_identical_to_prewave_prompt():
    """Budget-wave contract (ABSOLUTE_MAXIMUM_BUDGET_SENSITIVITY_DESIGN.md section 3):
    with ABSMAX_BUDGET_STEPS unset the benchmark agent prompt and step budget
    are byte-identical to the pre-wave harness, preserving comparability of all
    existing evidence."""
    import subprocess, os
    code = ("import sys; sys.path.insert(0, %r); import ai_bench; "
            "print(ai_bench.BENCHMARK_AGENT_STEPS); "
            "print(__import__('hashlib').sha256(ai_bench.BENCHMARK_AGENT_PROMPT.encode()).hexdigest())" %
            str(ROOT / 're-bench/tools'))
    env = {k: v for k, v in os.environ.items() if k != 'ABSMAX_BUDGET_STEPS'}
    out = subprocess.run(['python3', '-c', code], capture_output=True, text=True, env=env)
    lines = out.stdout.strip().splitlines()
    assert lines[0] == '10', 'default step budget must remain the historical 10'
    # exact pre-wave prompt sha256, captured before the parameterization landed
    assert lines[1] == '966ef41a73c842bae1ef2086d370c02da02970703108296d3cbd6d3625684841' 


def test_budget_steps_parameterized_arms_interpolate_coherently():
    """Non-default arms: analysis cap = steps - 3, hardmax = steps - 1, and the
    hard-stop numeral equals the configured steps, in enforcement and prompt."""
    import subprocess, os
    for steps, cap in ((5, 2), (20, 17)):
        code = ("import sys; sys.path.insert(0, %r); import ai_bench; "
                "print(ai_bench.BENCHMARK_AGENT_STEPS); print(ai_bench.BENCHMARK_AGENT_PROMPT)" %
                str(ROOT / 're-bench/tools'))
        env = dict(os.environ, ABSMAX_BUDGET_STEPS=str(steps))
        out = subprocess.run(['python3', '-c', code], capture_output=True, text=True, env=env)
        lines = out.stdout.strip().splitlines()
        assert lines[0] == str(steps)
        prompt = lines[1]
        assert ('at most %d analysis tool invocations' % cap) in prompt
        assert ('By tool invocation %d,' % (cap + 1)) in prompt
        assert ('Never exceed %d tool invocations' % (steps - 1)) in prompt
        assert ('hard-stops each turn at step %d ' % steps) in prompt


def test_budget_steps_rejects_out_of_range_and_noninteger():
    import subprocess, os
    code = ("import sys; sys.path.insert(0, %r); import ai_bench" %
            str(ROOT / 're-bench/tools'))
    for bad in ('3', '41', 'abc'):
        env = dict(os.environ, ABSMAX_BUDGET_STEPS=bad)
        out = subprocess.run(['python3', '-c', code], capture_output=True, text=True, env=env)
        assert out.returncode != 0, 'invalid ABSMAX_BUDGET_STEPS=%r must fail closed' % bad
