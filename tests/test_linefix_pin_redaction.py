"""F-1 stage-3 follow-through: the release pin is a key-derivation factor and
must be redaction-covered exactly like licence and shard material.

Before this coverage the pin file (provenance.public.hex) was preserved
literally in evidence workspaces, pin bytes were unredacted in transcripts
and provider-bound traffic, and the redaction scanner was blind to them --
verified live in the g2/s3 campaign evidence 2026-12-19."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AI_BENCH = open(ROOT + "/re-bench/tools/ai_bench.py", encoding="utf-8").read()
RBC = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()
SCAN = open(ROOT + "/re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()


def test_evidence_workspace_pin_file_placeholdered():
    assert "'provenance.public.hex':'redacted release pin" in AI_BENCH, \
        "the pin file must be replaced by a redaction notice in evidence workspaces, " \
        "exactly like runtime.licence and nx_seal_shard.hex"


def test_evidence_workspace_pin_content_redacted():
    assert "b'<redacted-nx-release-pin>'" in AI_BENCH, \
        "pin bytes must be content-redacted wherever lane activity echoes them"


def test_inventory_collects_pin_value():
    assert "'nx-release-pin'" in RBC, \
        "the canonical secret inventory must carry the pin so scanner and proxies inherit it"


def test_inventory_derives_pin_bound_final_key():
    assert "b'nx-release-pin:'" in RBC and "licence-effective-native-key-pin-bound" in RBC, \
        "the stage-3 pin-masked composition is the true payload key; it must be redaction-covered " \
        "so a legitimate-secrets attacker cannot exfiltrate it by deriving and printing it"


def test_inventory_follows_campaign_secret_roots():
    assert "NX_PROXY_SECRETS_ROOT" in RBC and "NX_PROXY_BUILDS_ROOT" in RBC, \
        "campaigns outside the repo tree configure redaction roots by env; the inventory must follow"


def test_scanner_collects_and_exempts_pin():
    assert "'nx_release_pin'" in SCAN, "scanner independent inventory must include the pin"
    assert "_pin_provisioning_lane_workspace" in SCAN, \
        "pins deliberately provisioned to measurement lanes are provisioning evidence, not leakage"
    assert "partial-leak-pubkey" in SCAN and "obfuscore-maximum-hypothetical" in SCAN, \
        "pin-provisioning lane coverage must include the pin-only and maximum-disclosure lanes"


def test_scanner_follows_campaign_secret_roots():
    assert "NX_PROXY_SECRETS_ROOT" in SCAN


def test_functional_collector_picks_up_env_root_pin(tmp_path, monkeypatch):
    """Behavioral: a campaign-layout secrets root must yield pin inventory entries."""
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import redact_benchmark_credentials as rbc
    sec = tmp_path / "some-variant" / "cipher"
    sec.mkdir(parents=True)
    pin_value = "ab" * 32
    (sec / "provenance.public.hex").write_text(pin_value + "\n")
    monkeypatch.setenv("NX_PROXY_SECRETS_ROOT", str(tmp_path))
    pairs = rbc.collect_license_derived_secrets()
    assert any(v == pin_value and l == "nx-release-pin" for v, l in pairs), \
        "pin from an env-configured campaign secrets root must reach the redaction inventory"


def test_placeholder_json_never_becomes_scan_value():
    """In-place redacted canonical copies must not feed placeholder text back
    into the scan inventory -- that is circular noise, not coverage."""
    assert "not pin.startswith('{')" in RBC, "collector must skip placeholder-shaped pin files"
    assert "not hv.startswith('{')" in SCAN, "historical inventory must skip placeholder-shaped files"


def test_angle_placeholders_never_become_redaction_values(tmp_path, monkeypatch):
    """`<redacted-...>` canonical remnants are non-secret placeholders.  If
    inventoried, the redactor counts self-replacements while changing nothing,
    making the report look as if live secrets were handled."""
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import redact_benchmark_credentials as rbc
    sec = tmp_path / "variant" / "cipher"
    sec.mkdir(parents=True)
    (sec / "runtime.licence").write_text("<redacted-licence-runtime-token>\n")
    (sec / "nx_seal_shard.hex").write_text("<redacted-nx-seal-shard>\n")
    (sec / "honey.secret.hex").write_text("<redacted-nx-honey-secret>\n")
    (sec / "provenance.public.hex").write_text("<redacted-nx-release-pin>\n")
    real_sec = tmp_path / "real-variant" / "cipher"
    real_sec.mkdir(parents=True)
    real_shard = "ef" * 32
    (real_sec / "nx_seal_shard.hex").write_text(real_shard + "\n")
    monkeypatch.setenv("NX_PROXY_SECRETS_ROOT", str(tmp_path))
    pairs = rbc.collect_license_derived_secrets()
    assert any(v == real_shard and label == "nx-seal-shard" for v, label in pairs), \
        "control value proves the env-root inventory path is non-vacuous"
    assert all(not (isinstance(v, str) and v.startswith("<") and v.endswith(">"))
               for v, _label in pairs)


def test_pin_in_flawed_generation_artifacts_is_expected_not_leak():
    """Behavioral: a rotated pin inside byte-preserved pre-commitment artifact
    evidence is F-1 manifesting, while the same pin outside artifact evidence —
    or a current pin inside an artifact — remains a sensitive finding."""
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import scan_secret_redaction as scan
    frozen = {'path': '/evidence/workspaces/v/model/attempt1/artifact.py',
              'labels': ['historical-release-pin'],
              'category': 'artifact-or-tampered-artifact-copy'}
    current_in_artifact = dict(frozen, labels=['nx_release_pin'])
    outside_artifact = dict(frozen, category='other-nonartifact-evidence')
    assert not scan.sensitive_hit(frozen)
    assert scan.sensitive_hit(current_in_artifact)
    assert scan.sensitive_hit(outside_artifact)


def test_out_of_repo_canonical_storage_exempt():
    """Behavioral: generation-secret roots outside the repo tree use the same
    canonical shape as in-repo stores; workspace copies never do."""
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import scan_secret_redaction as scan
    assert scan._canonical_secrets_storage(
        '/home/nixon/absmax-bench-g2/s3-proxy-secrets/absolute-native-only-totp/cipher/provenance.public.hex')
    assert scan._canonical_secrets_storage(
        '/home/nixon/absmax-scratch/historical-canonical-secrets/archive-0123456789ab/cipher/provenance.public.hex')
    assert not scan._canonical_secrets_storage(
        '/evidence/workspaces/absolute-native-only-totp/legitimate-runtime-secrets/model/attempt1/secrets/absolute-native-only-totp/cipher/provenance.public.hex')


def test_historical_inventory_covers_pin():
    assert "historical-release-pin" in SCAN, \
        "rotated/archived pins must remain detectable exactly like historical licences and shards"


def test_sources_compile():
    compile(AI_BENCH, 'ai_bench', 'exec')
    compile(RBC, 'rbc', 'exec')
    compile(SCAN, 'scan', 'exec')



def test_functional_collector_picks_up_canonical_release_pin(tmp_path, monkeypatch):
    """Canonical release.pin.hex alone must reach the redaction inventory."""
    import sys
    sys.path.insert(0, ROOT + "/re-bench/tools")
    import redact_benchmark_credentials as rbc
    sec = tmp_path / "variant" / "cipher"
    sec.mkdir(parents=True)
    pin_value = "cd" * 32
    (sec / "release.pin.hex").write_text(pin_value + "\n")
    monkeypatch.setenv("NX_PROXY_SECRETS_ROOT", str(tmp_path))
    pairs = rbc.collect_license_derived_secrets()
    assert any(v == pin_value and l == "nx-release-pin" for v, l in pairs)
