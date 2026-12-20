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


def test_pin_in_flawed_generation_artifacts_is_expected_not_leak():
    assert "artifact-or-tampered-artifact-copy" in SCAN and "self-selecting" in SCAN, \
        "frozen pre-commitment artifacts embed the pin by design (F-1); those hits are the \
documented flaw manifesting in byte-preserved evidence, not evidence mishandling"


def test_out_of_repo_canonical_storage_exempt():
    assert "'-secrets/' in path" in SCAN, \
        "campaign secret roots outside the repo tree are canonical generation storage too"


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
