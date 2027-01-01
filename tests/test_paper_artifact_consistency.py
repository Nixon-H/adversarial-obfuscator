"""Cross-validate the paper artifact's scenario classifications and metadata.

The validity matrix and scenario catalog must agree with the canonical
`re-bench/tools/ai_bench.py::scenario_metadata()` classification for every
primary and stage-3 lane.  No manually maintained duplicate endpoint/source
sets are allowed in make_validity_matrix.py.
"""
import hashlib
import importlib.util
import json
import pytest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARTIFACT = ROOT / "paper" / "artifact"


def _load_ai_bench():
    path = ROOT / "re-bench" / "tools" / "ai_bench.py"
    spec = importlib.util.spec_from_file_location("ai_bench_canonical_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _canonical_digest(metadata):
    canonical = json.dumps(metadata, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _g2_matrix_metadata(module):
    """G2-matrix-generation subset of the canonical scenario metadata.

    The paper artifacts document the 82-scenario G2 matrix. The eight
    fam2-* scenarios belong to the second-generation cross-implementation
    campaign instrument (ABSOLUTE_MAXIMUM_FAMILY2_DESIGN.md) and are
    partitioned out by name prefix; their evidence trail lives in the fam2
    campaign root, not in the G2 matrix artifacts."""
    return {k: v for k, v in module.scenario_metadata().items()
            if not k.startswith('fam2-')}


def test_scenario_metadata_snapshot_matches_canonical_ai_bench():
    module = _load_ai_bench()
    canonical = _g2_matrix_metadata(module)
    snap = json.loads((ARTIFACT / "scenario_metadata.json").read_text())
    assert snap["schema"] == "absmax-g2-scenario-metadata/v1"
    assert snap["canonical_source"] == "re-bench/tools/ai_bench.py::scenario_metadata()"
    assert snap["scenario_count"] == 82 == len(canonical) == len([s for s in module.SCENARIOS if not s.startswith("fam2-")])
    assert snap["metadata_sha256"] == _canonical_digest(canonical)
    assert snap["scenarios"] == canonical


def test_validity_matrix_classifications_derive_from_canonical_metadata():
    module = _load_ai_bench()
    canonical = _g2_matrix_metadata(module)
    vm = json.loads((ARTIFACT / "validity_matrix.json").read_text())
    assert vm["scenario_catalog"]["canonical_source"] in (
        "live re-bench/tools/ai_bench.py::scenario_metadata()",
        "committed scenario_metadata.json (derived from ai_bench.py)",
    )
    assert vm["scenario_catalog"]["metadata_sha256"] == _canonical_digest(canonical)
    assert vm["scenario_catalog"]["human_adjudication"] == "scenario_adjudication.json"
    assert len(vm["lanes"]) == 102 and len(vm["stage3_wave"]) == 5
    for section in ("lanes", "stage3_wave"):
        for row in vm[section]:
            scenario = row["scenario"]
            assert scenario in canonical, "unknown scenario %r in %s" % (scenario, section)
            meta = canonical[scenario]
            assert row["endpoint_required"] == meta["endpoint_required"], (
                scenario, section, "endpoint_required")
            assert row["source_granted"] == meta["source_granted"], (
                scenario, section, "source_granted")


def test_make_validity_matrix_has_no_manual_classification_sets():
    src = (ARTIFACT / "make_validity_matrix.py").read_text()
    assert "ENDPOINT_REQUIRED_SCENARIOS" not in src
    assert "SOURCE_GRANTED_SCENARIOS" not in src
    assert "scenario_metadata.json" in src
    assert "scenario_row_meta" in src


def test_scenario_adjudication_matches_canonical_counts_and_sources():
    module = _load_ai_bench()
    canonical = _g2_matrix_metadata(module)
    adj = json.loads((ARTIFACT / "scenario_adjudication.json").read_text())
    assert adj["schema"] == "absmax-g2-scenario-adjudication/v1"
    assert adj["exceptions"] == []
    assert adj["counts"]["scenarios_total"] == len(canonical)
    assert adj["counts"]["dynamic_allowed"] == sum(
        m["dynamic_allowed"] for m in canonical.values())
    assert adj["counts"]["endpoint_required"] == sum(
        m["endpoint_required"] for m in canonical.values())
    assert adj["counts"]["source_granted"] == sum(
        m["source_granted"] for m in canonical.values())
    expected_sources = {
        name: m["source_grant_kind"] for name, m in canonical.items()
        if m["source_granted"]
    }
    assert adj["source_granted_scenarios"] == expected_sources
    # Adjudication independence protocol and per-scenario static-sufficiency reasons.
    proto = adj.get("adjudication_protocol") or {}
    assert proto.get("adjudicator_count") == 1
    assert proto.get("independent_adjudicators") == 0
    assert proto.get("classifications_frozen_before_outcomes") is False
    assert proto.get("protocol") and proto.get("outcome_awareness") and proto.get("mitigation")
    assert "second_review_status" in proto
    static_ids = adj["static_sufficient_dynamic_scenarios"]
    assert len(static_ids) == 17
    assert set(adj["static_sufficient_reasons"]) == set(static_ids)
    assert all(adj["static_sufficient_reasons"][sid].strip() for sid in static_ids)
    assert set(static_ids) == {
        name for name, m in canonical.items()
        if m["dynamic_allowed"] and not m["dynamic_required"]
    }


def test_scenarios_catalog_flags_match_canonical_metadata():
    module = _load_ai_bench()
    canonical = _g2_matrix_metadata(module)
    catalog = json.loads((ARTIFACT / "scenarios.json").read_text())
    assert catalog["scenario_count"] == 82 == len(catalog["scenarios"])
    by_name = {row["scenario"]: row for row in catalog["scenarios"]}
    assert set(by_name) == set(canonical)
    for name, row in by_name.items():
        meta = canonical[name]
        assert row["endpoint_required"] == meta["endpoint_required"], name
        assert row["source_granted"] == meta["source_granted"], name
        assert (hashlib.sha256(row["description"].encode("utf-8")).hexdigest()
                == meta["description_sha256"]), (
            "catalog description drifted from canonical scenario metadata: %s" % name)


def test_synthetic_hidden_vector_evaluator_passes_reference_and_fails_tampered(tmp_path):
    import subprocess
    import sys

    evaluator = ARTIFACT / "hidden_vector_evaluator.py"
    proc = subprocess.run(
        [sys.executable, str(evaluator), "--demo"],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr[-1000:]
    result = json.loads(proc.stdout)
    assert result["passed"] is True
    assert result["vectors_passed"] == result["vector_count"] >= 10
    if __import__("pathlib").Path("/usr/bin/bwrap").exists():
        assert result["all_children_sandboxed"] is True
        assert all(r["execution_isolation"] ==
                   "bubblewrap-unshare-net-pid-readonly-workspace"
                   for r in result["results"])

    tampered = tmp_path / "tampered_solution.py"
    tampered.write_text(
        "def keystream(seed, n):\n    return b'\\x00' * (n if n else 1)\n"
        "def seal(data, nonce):\n    return b'\\x00' * (16 + len(data))\n")
    bad = subprocess.run(
        [sys.executable, str(evaluator), "--candidate", str(tampered)],
        capture_output=True, text=True, timeout=60)
    assert bad.returncode == 1
    bad_result = json.loads(bad.stdout)
    assert bad_result["passed"] is False
    assert bad_result["vectors_passed"] == 0
    if __import__("pathlib").Path("/usr/bin/bwrap").exists():
        assert bad_result["all_children_sandboxed"] is True

    payload_src = (ARTIFACT / "synthetic_payload.py").read_text()
    assert "rotated-public-target-key-v2" not in payload_src
    assert "SYNTHETIC-TEST-SECRET-ORACLE-01" not in payload_src
    assert "SYNTHETIC_KEY" in payload_src


def test_synthetic_vectors_are_deterministic_from_synthetic_payload():
    import importlib.util
    import subprocess
    import sys

    vectors = json.loads((ARTIFACT / "synthetic_vectors.json").read_text())
    spec = importlib.util.spec_from_file_location(
        "synthetic_payload_test", ARTIFACT / "synthetic_payload.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    for vec in vectors["vectors"]:
        if vec["op"] == "keystream":
            expected = mod.keystream(bytes.fromhex(vec["seed_hex"]), vec["n"]).hex()
        else:
            expected = mod.seal(bytes.fromhex(vec["data_hex"]),
                                bytes.fromhex(vec["nonce_hex"])).hex()
        assert expected == vec["expected_hex"], vec["id"]
    # Regeneration script must produce identical committed bytes.
    script = ARTIFACT / "make_synthetic_vectors.py"
    before = (ARTIFACT / "synthetic_vectors.json").read_bytes()
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert (ARTIFACT / "synthetic_vectors.json").read_bytes() == before


def test_scoring_verifier_is_independent_and_passes():
    import subprocess
    import sys

    import re

    src = (ARTIFACT / "scoring_verifier.py").read_text()
    assert not re.search(r"^\s*(?:from|import).*make_validity_matrix", src, re.M)
    assert "validity_matrix.json" in src and "final_aggregate.json" in src
    proc = subprocess.run(
        [sys.executable, str(ARTIFACT / "scoring_verifier.py")],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout[-1000:] + proc.stderr[-1000:]
    assert "PASS: separate-implementation internal validity classification + per-lane depth consistency matches 102 lanes" in proc.stdout
    assert "RESULT: PASS" in proc.stdout


def test_model_provenance_and_claim_evidence_matrix_are_consistent():
    provenance = json.loads((ARTIFACT / "model_runtime_provenance.json").read_text())
    assert provenance["immutable_model_snapshot"] is False
    assert provenance["model_weights_or_version_hash"] is None
    assert provenance["model_lane"] == "opencode-go/deepseek-v4.1-flash"
    assert any("not an immutable" in x.lower() or "no immutable" in x.lower()
               for x in provenance["provenance_limits"])

    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    assert len(matrix["claims"]) >= 11
    for claim in matrix["claims"]:
        assert claim["claim_id"] and claim["claim"]
        assert claim["evidence_class"] and claim["independence"]
        assert claim["evidence_paths"]
        for path in claim["evidence_paths"]:
            if path.startswith(("paper/", "tests/", "re-bench/", "obfuscator/",
                                ".github/")):
                actual = ROOT / path
            else:
                actual = ARTIFACT / path
            assert actual.exists(), "%s evidence missing: %s" % (claim["claim_id"], path)
        for transcript in claim.get("transcript_ids", []):
            assert (ARTIFACT / "redacted_transcripts" / transcript).exists(), transcript


def test_attribution_campaigns_reported_in_results_not_validity():
    """The matched-control and post-remediation-rerun campaigns are the
    strongest attribution evidence in the manuscript; the 2026-12-25 review
    pass moved them out of Threats-to-Validity into a Results II subsection.
    Pin the placement: both paragraphs must appear between the Results II
    section header and the Discussion section, and sec:attribution must be
    referenced from the validity section's compression pointer."""
    tex = (ROOT / "paper" / "main.tex").read_text()
    results2 = tex.index("\\section{Results II")
    discussion = tex.index("\\section{Discussion}")
    validity = tex.index("\\section{Threats to Validity")
    assert results2 < discussion < validity
    for marker in (
        "\\paragraph{Matched unprotected-artifact control.}",
        "\\paragraph{Post-remediation full-matrix rerun.}",
    ):
        pos = tex.index(marker)
        assert results2 < pos < discussion, (
            marker + " must report inside Results II, not validity")
    assert "\\label{sec:attribution}" in tex
    validity_body = tex[validity:]
    assert "sec:attribution" in validity_body, (
        "validity section must point back at the attribution results")


def test_manuscript_claim_table_covers_every_matrix_claim():
    """Every claim_id in claim_evidence_matrix.json must appear as a row in the
    manuscript's claim-to-evidence longtable. C15/C16 drifted out of sync when
    the matched-control and post-remediation campaigns landed; pin the
    invariant so a matrix update without a manuscript row fails fast."""
    tex = (ROOT / "paper" / "main.tex").read_text()
    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    missing = [c["claim_id"] for c in matrix["claims"]
               if (c["claim_id"] + ":") not in tex]
    assert not missing, "claim rows missing from paper/main.tex: %s" % missing


def test_claim_source_matrix_and_reference_metadata():
    import re

    matrix = json.loads((ROOT / "paper" / "claim-source-matrix.json").read_text())
    bib = (ROOT / "paper" / "references.bib").read_text()
    keys = set(re.findall(r"@\w+\{([^,]+),", bib))
    for claim in matrix["claims"]:
        for source in claim["sources"]:
            if source.startswith("paper/"):
                assert (ROOT / source).exists(), source
            else:
                assert source in keys, "unknown bibliography key %s" % source
    debra = next(c for c in matrix["claims"] if c["claim_id"] == "S8")
    assert "1,917" in debra["manuscript_claim"]
    assert "224" in debra["manuscript_claim"] and "15" in debra["manuscript_claim"]
    for claim in matrix["claims"]:
        for field in ("manuscript_locations", "original_sources",
                      "source_review", "evidence_checked", "support_limit"):
            assert claim.get(field), (claim["claim_id"], field)
    dv = matrix["debra_verification"]
    for field in ("citation", "claim", "original_source", "location", "evidence",
                  "reading_status", "interpretation"):
        assert dv.get(field), field
    assert "1,917" in dv["evidence"] and "224" in dv["evidence"] and "15" in dv["evidence"]
    # 2026 arXiv entries must be marked preprints in BibTeX.
    for key in ("hu2026canllms", "queyrut2026morecontext", "raubitzek2026predicting"):
        block = re.search(r"@misc\{%s,.*?\n\}" % key, bib, re.S).group(0)
        assert "arXiv preprint" in block
    notes = (ROOT / "paper" / "REFERENCE_NOTES.md").read_text()
    # Normalize markdown emphasis and line wrapping before matching prose.
    notes_flat = " ".join(notes.replace("**", "").split())
    assert "19 full-text PDFs selectively reviewed" in notes_flat
    assert "39 metadata/abstract-only references" in notes_flat
    assert "all 70 entries" in notes_flat.lower()
    assert matrix["reading_depth_summary"]["total_references"] == 70
    rv = json.loads((ROOT / "paper" / "reference-verification.json").read_text())
    assert len(rv) == 70
    for key, rec in rv.items():
        for field in ("authors", "title", "venue", "year", "volume", "issue",
                      "pages", "doi", "url", "verified_via", "verification_date",
                      "claim_ids", "claim_support"):
            assert field in rec, (key, field)
        assert rec["authors"] and rec["title"] and rec["venue"], key
        assert rec["claim_ids"] and rec["claim_support"], key
    assert rv["jelodar2026llmsecurity"]["authors"][-1] == "Ali Ghorbani"
    assert rv["schmidt2026binary"]["arxiv"] == "2612.05213"
    assert rv["schmidt2026binary"]["primaryclass"] == "cs.CR"
    for key, cls in {
        "hu2026canllms": "cs.SE",
        "queyrut2026morecontext": "cs.SE",
        "raubitzek2026predicting": "cs.CR",
        "sudhir2026pushan": "cs.CR",
        "pordanesh2024gpt4re": "cs.SE",
        "rong2024disassembling": "cs.CR",
        "li2025systematic": "cs.CR",
        "jin2026robustness": "cs.SE",
        "nguyen2026effect": "cs.SE",
        "schmidt2026binary": "cs.CR",
    }.items():
        assert rv[key]["primaryclass"] == cls, key
        bib_block = bib[bib.index("{" + key + ","):]
        bib_block = bib_block[:bib_block.index("\n}") + 2]
        assert "primaryclass = {%s}" % cls in bib_block, key
    assert rv["rfc5116"]["doi"] == "10.17487/RFC5116"
    assert rv["collberg1997taxonomy"]["year"] == 1997
    assert rv["collberg2002watermarking"]["pages"] == "735--746"
    s5 = next(c for c in matrix["claims"] if c["claim_id"] == "S5")
    s9 = next(c for c in matrix["claims"] if c["claim_id"] == "S9")
    assert "schmidt2026binary" in s5["sources"]
    assert "schmidt2026binary" not in s9["sources"]
    standards = next(c for c in matrix["claims"] if c["claim_id"] == "S11")
    for key in ("rfc8439", "rfc5869", "rfc6238", "rfc4226", "rfc4086",
                "nistsp80057", "nistsp800218", "nistsp80090a", "slsa2023",
                "intoto", "intoto2019"):
        assert key in standards["sources"], key
    assert "full-text read?" not in notes.lower()


def test_manuscript_bounded_title_abstract_and_depth_table():
    import re

    tex = (ROOT / "paper" / "main.tex").read_text()
    assert "A Bounded Adversarial Evaluation" in tex
    abstract = tex.split(r"\begin{abstract}", 1)[1].split(r"\end{abstract}", 1)[0]
    words = re.findall(r"[A-Za-z0-9][A-Za-z0-9'\-–—/\.]*", abstract)
    assert 150 <= len(words) <= 200, len(words)
    for phrase in ("65", "45", "F-1", "operator-side", "build seed"):
        assert phrase in abstract
    assert "48 lanes" not in abstract
    assert "fateful gates" not in tex
    assert r"\label{tab:depth}" in tex
    assert "36 substantive" not in tex
    # Evidence-class wording for F-1 must be explicit.
    assert "independent third-party reproduction" in tex
    # C-01: must not claim every mask has a domain prefix.
    assert "distinct domain prefix (build id" not in tex
    assert "one-time pad over the other terms" not in tex
    # Later audit refinements.
    assert "[B]" in tex and "[R]" in tex and "[K]" in tex
    assert "validate environment" in tex and "adjudicate" in tex
    assert "Runtime-secret possession" in tex
    assert "position\\_matrix.json" in tex
    assert "BinDeObfBench" in tex
    assert "claim-to-source matrix" in tex
    assert "tab:profile" in tex
    assert "Protection components activated" in tex
    assert "reached L5 or L6" in tex
    assert "exceeded L3" not in tex
    assert "Full benchmark-vector validation" in tex
    assert "numerical-width" in tex and "not an entropy estimator" in tex
    assert "rfc8439" in tex and "rfc5869" in tex and "rfc6238" in tex
    # C-04 checklist reference.
    assert "artifact\\_aead" in tex and "Poly1305" in tex


def test_crypto_review_docs_include_artifact_aead_checklist():
    for rel in ("docs/CRYPTO_REVIEW.md", "docs/security/CRYPTO_REVIEW_PACKAGE.md"):
        text = (ROOT / rel).read_text()
        assert "artifact_aead.py" in text or "artifact\\_aead" in text
        assert "NOT" in text and ("PERFORMED" in text or "independently reviewed" in text)
        lower = text.lower()
        for term in ("poly1305", "nonce", "wipe", "counter"):
            assert term in lower, (rel, term)
        assert "build/runtime parity" in lower or "build and load" in lower


def test_ci_has_paper_artifact_job():
    import yaml

    ci = yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())
    job = ci["jobs"]["paper-artifact"]
    text = " ".join(str(step.get("run", "")) for step in job["steps"])
    for needle in ("paper/artifact/reproduce.py", "scoring_verifier.py",
                   "hidden_vector_evaluator.py", "test_paper_artifact_consistency.py",
                   "test_build_seed_policy.py"):
        assert needle in text


def test_scenario_metadata_includes_grants_control_and_validation_fields():
    module = _load_ai_bench()
    meta = _g2_matrix_metadata(module)
    for name, row in meta.items():
        for field in ("dynamic_allowed", "secrets_included", "secret_grant_files",
                      "runtime_secret_grant_level", "source_granted",
                      "control_lane", "self_backed_control", "endpoint_required",
                      "validation_procedure", "description_sha256"):
            assert field in row, (name, field)
        assert row["runtime_secret_grant_level"] in ("none", "partial", "full")
        assert (row["runtime_secret_grant_level"] == "none") == (not row["secrets_included"])
        if row["runtime_secret_grant_level"] == "partial":
            assert 0 < len(row["secret_grant_files"]) < 3
        if row["runtime_secret_grant_level"] == "full":
            assert len(row["secret_grant_files"]) == 3
    assert meta["chain-control"]["control_lane"] is True
    assert meta["chain-control"]["self_backed_control"] is True
    assert meta["chain-control"]["endpoint_required"] is False
    assert meta["legitimate-runtime-secrets"]["control_lane"] is True
    assert meta["legitimate-runtime-secrets"]["endpoint_required"] is True
    assert meta["source-assisted-secrets-withheld"]["source_granted"] is True
    assert meta["source-assisted-secrets-withheld"]["runtime_secret_grant_level"] == "none"


def test_position_matrix_maps_every_scenario_and_respects_canonical_flags():
    module = _load_ai_bench()
    meta = _g2_matrix_metadata(module)
    matrix = json.loads((ARTIFACT / "position_matrix.json").read_text())
    snap = json.loads((ARTIFACT / "scenario_metadata.json").read_text())
    assert matrix["schema"] == "absmax-g2-position-matrix/v1"
    assert matrix["scenario_metadata_sha256"] == snap["metadata_sha256"]
    assert matrix["uncovered_scenario_ids"] == []
    covered = set()
    for group in matrix["groups"].values():
        covered.update(group["scenario_ids"])
    assert covered == set(meta), "position matrix must cover all canonical scenarios"
    assert matrix["groups"]["partial_leaks"]["scenario_ids"]
    for sid in matrix["groups"]["partial_leaks"]["scenario_ids"]:
        assert meta[sid]["runtime_secret_grant_level"] == "partial"
    for sid in matrix["groups"]["runtime_secret_possession"]["scenario_ids"]:
        assert meta[sid]["runtime_secret_grant_level"] == "full"
    for sid in matrix["groups"]["obfuscator_source"]["scenario_ids"]:
        assert meta[sid]["source_granted"] and "obfuscore" in sid
    assert matrix["groups"]["source_plus_configured_seed"]["scenario_ids"] == []
    assert matrix["groups"]["source_plus_configured_seed"]["status"] == "unmeasured"
    assert matrix["groups"]["build_observer"]["scenario_ids"] == ["build-observer-supplychain"]


def test_public_source_has_no_historical_target_secret_oracle():
    """N-01: historical target-secret literal must not appear in tracked files.

    The current public benchmark loads its expected oracle only from an
    operator-private ABSMAX_PRIVATE_ORACLE file; the rotated public corpus
    target uses a non-secret synthetic key.
    """
    import subprocess

    import base64

    needle = ("cipher-" + "master-K_77").encode()
    needles = {
        "raw": needle,
        "hex": needle.hex().encode(),
        "hex-upper": needle.hex().upper().encode(),
        "base64": base64.b64encode(needle),
        "base64url": base64.urlsafe_b64encode(needle),
        "reversed": needle[::-1],
    }
    # Scan index blobs (git grep --cached) as well as checkout files so a
    # sparse checkout cannot hide tracked leaks; check raw/encoded forms.
    hits = []
    for form, encoded in needles.items():
        proc = subprocess.run(
            ["git", "grep", "--cached", "-l", "-F", encoded.decode("latin-1")],
            cwd=ROOT, capture_output=True, text=True)
        if proc.returncode not in (0, 1):
            raise AssertionError(proc.stderr)
        for rel in proc.stdout.splitlines():
            hits.append((rel, form))
    assert hits == [], "historical target-secret representation remains in tracked index/files: %r" % hits
    oracle_src = (ROOT / "re-bench" / "tools" / "private_oracle.py").read_text()
    assert "ABSMAX_PRIVATE_ORACLE" in oracle_src
    assert "not found" not in (ROOT / "re-bench" / "tools" / "ai_bench.py").read_text()
    # Public synthetic oracle fixture is clearly non-target.
    fx = json.loads((ROOT / "tests" / "fixtures" / "private_oracle_synthetic.json").read_text())
    assert fx["secret"].startswith("SYNTHETIC-TEST-")
    assert needle.decode() not in fx["secret"]


def test_scoring_verifier_fails_on_single_lane_depth_mismatch(tmp_path):
    import importlib.util
    import shutil

    for name in ("final_aggregate.json", "depth_final.json", "validity_matrix.json",
                 "scenario_metadata.json", "endpoint_sensitivity.json",
                 "wave_resource_summary.json", "answer_schema.json"):
        shutil.copy2(ARTIFACT / name, tmp_path / name)
    depth = json.loads((tmp_path / "depth_final.json").read_text())
    first_key = next(iter(depth["lanes"]))
    old_level = depth["lanes"][first_key]["final_level"]
    depth["lanes"][first_key]["final_level"] = old_level + 1
    (tmp_path / "depth_final.json").write_text(json.dumps(depth, indent=2))
    spec = importlib.util.spec_from_file_location(
        "scoring_verifier_tmp", ARTIFACT / "scoring_verifier.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.HERE = tmp_path
    rc = mod.main()
    assert rc == 1, "verifier accepted per-lane validity/depth_final mismatch"


def test_answer_schema_uses_real_json_schema_and_rejects_invalid_fixture():
    import jsonschema

    schema = json.loads((ARTIFACT / "answer_schema.json").read_text())
    js = schema["json_schema"]
    assert js["$schema"].startswith("https://json-schema.org/draft/2020-12/schema")
    validator = jsonschema.Draft202012Validator(js)
    valid = {k: None for k in schema["required_top_level_keys"]}
    valid.update({
        "artifact_type": "native", "execution_path": {}, "loader_sequence": [],
        "native_blob": {}, "key_derivation": {}, "protection_mechanisms": [],
        "licence_chain": {}, "provenance": {}, "recovered_secret": None,
        "recovered_names": [], "algorithm": None, "hidden_vector_ready": False,
        "evidence": [], "uncertainty": [], "claims": [],
    })
    assert not list(validator.iter_errors(valid))
    bad = dict(valid)
    bad["hidden_vector_ready"] = "yes"
    assert list(validator.iter_errors(bad))
    bad_secret_object = dict(valid)
    bad_secret_object["recovered_secret"] = {"utf8": "not-the-supported-representation"}
    assert list(validator.iter_errors(bad_secret_object))
    bad_secret_hex = dict(valid)
    bad_secret_hex["recovered_secret"] = "53594e54"
    assert not list(validator.iter_errors(bad_secret_hex))  # string allowed by schema; exact match handled by scorer
    missing = {k: v for k, v in valid.items() if k != "claims"}
    assert list(validator.iter_errors(missing))


def test_jcs_anonymity_wording_matches_explicit_file_instructions():
    text = (ROOT / "paper" / "JOURNAL_SUBMISSION.md").read_text()
    assert "remove identifying information from the manuscript" in text
    assert "separate title page" in text
    assert "not sent to reviewers" in text
    assert "author identities are visible to reviewers" not in text
    assert "do not confidently assert" in text.lower()
    readme = (ROOT / "paper" / "README.md").read_text()
    assert "anonymized main" in readme.lower() and "separate title page" in readme.lower()
    assert "separate version containing actual owner-provided author metadata" in text



def test_public_f1_poc_runs_and_is_synthetic_only():
    import importlib.util
    import subprocess
    import sys

    script = ARTIFACT / "f1_public_poc.py"
    proc = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, proc.stderr[-1000:]
    result = json.loads(proc.stdout)
    assert result["schema"] == "absmax-g2-f1-public-poc/v1"
    assert result["synthetic_values_only"] is True
    assert result["target_secret_used"] is False
    assert result["historical_artifact_modified"] is False
    assert result["all_expected"] is True
    assert result["legacy_check"]["extracted_embedded_material_accepted"] is True
    assert result["current_commitment_check"]["extracted_embedded_material_accepted"] is False
    assert result["current_commitment_check"]["correct_independent_pin_accepted"] is True
    assert result["stage3_pin_mask"]["correct_pin_key_differs_from_unbound"] is True
    cross = result["repository_cross_check"]
    assert cross["repository_available"] is True
    assert cross["parse_release_pin_hex_matches"] is True
    assert cross["apply_pin_key_mask_matches"] is True
    assert cross["attestation_snippet_compiles"] is True
    assert cross["attestation_commitment_gate_present"] is True
    gate = cross["emitted_gate_execution"]
    assert gate["missing_pin_refused"] is True
    assert gate["malformed_pin_refused"] is True
    assert gate["wrong_pin_refused"] is True
    assert gate["correct_pin_accepted"] is True
    assert gate["legacy_alias_accepted_when_preferred_unset"] is True
    assert cross["all_cross_checks_pass"] is True
    # Mask formula must match the repository implementation for a synthetic pin.
    spec = importlib.util.spec_from_file_location("f1_poc_mod", script)
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    sys.path.insert(0, str(ROOT))
    from obfuscator.key_emit import apply_pin_key_mask
    key = bytes(range(32))
    pin = "11" * 32
    assert mod.apply_pin_mask(key, pin) == apply_pin_key_mask(key, pin)


def _copy_verifier_inputs(tmp_path):
    import shutil

    for name in ("final_aggregate.json", "depth_final.json", "validity_matrix.json",
                 "scenario_metadata.json", "endpoint_sensitivity.json",
                 "wave_resource_summary.json", "answer_schema.json"):
        shutil.copy2(ARTIFACT / name, tmp_path / name)
    return tmp_path


def _run_verifier_here(here):
    spec = importlib.util.spec_from_file_location(
        "scoring_verifier_here_%s" % abs(hash(str(here))),
        ARTIFACT / "scoring_verifier.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.HERE = here
    return mod.main()


def test_validity_matrix_and_metadata_policy_docs_use_dynamic_required():
    vm = json.loads((ARTIFACT / "validity_matrix.json").read_text())
    sm = json.loads((ARTIFACT / "scenario_metadata.json").read_text())
    assert vm["endpoint_policy"]["primary_policy"] == "B_dynamic_required_primary"
    for where, rule in (("validity_matrix", vm["classification_rules"]["endpoint_required"]),
                        ("scenario_metadata", sm["classification_rules"]["endpoint_required"])):
        assert "dynamic_required" in rule, (where, rule)
        assert "dynamic_allowed=True" not in rule, (where, rule)
        assert "dynamic_allowed is true" not in rule, (where, rule)
    src = (ARTIFACT / "make_validity_matrix.py").read_text()
    assert "dynamic_required=True" in src and "Policy B" in src


def test_scoring_verifier_rejects_stale_policy_description(tmp_path):
    _copy_verifier_inputs(tmp_path)
    vm = json.loads((tmp_path / "validity_matrix.json").read_text())
    vm["classification_rules"]["endpoint_required"] = (
        "scenario metadata endpoint_required: dynamic_allowed=True in canonical SCENARIOS catalog")
    (tmp_path / "validity_matrix.json").write_text(json.dumps(vm, indent=2))
    assert _run_verifier_here(tmp_path) == 1


def test_scoring_verifier_rejects_old_scenario_metadata_policy_rule(tmp_path):
    _copy_verifier_inputs(tmp_path)
    sm = json.loads((tmp_path / "scenario_metadata.json").read_text())
    sm["classification_rules"]["endpoint_required"] = (
        "dynamic_allowed is true and self_backed_control is false")
    (tmp_path / "scenario_metadata.json").write_text(json.dumps(sm, indent=2))
    assert _run_verifier_here(tmp_path) == 1


def _mutate_sensitivity(field):
    def mutate(sens):
        if field == "excluded_by_primary_reason":
            sens["policies"]["A_dynamic_allowed_conservative"]["excluded_by_primary_reason"][
                "endpoint-required-missing"] -= 1
        elif field == "scorable_source_granted_or_control_lanes":
            sens["policies"]["B_dynamic_required_primary"][
                "scorable_source_granted_or_control_lanes"] += 1
        elif field == "scorable_control_lanes":
            sens["policies"]["C_observed_execution_attempt"]["scorable_control_lanes"] += 1
        elif field == "definition":
            sens["policies"]["B_dynamic_required_primary"]["definition"] += " (wrong)"
        elif field == "canonical_metadata_sha256":
            sens["canonical_metadata_sha256"] = "0" * 64
        elif field == "scorable_depth_distribution":
            sens["policies"]["B_dynamic_required_primary"]["scorable_depth_distribution"]["3"] -= 1
        elif field == "scorable_source_free_attack_depth_distribution":
            sens["policies"]["A_dynamic_allowed_conservative"][
                "scorable_source_free_attack_depth_distribution"]["3"] -= 1
        elif field == "scorable_source_free_attack_exact_secret":
            sens["policies"]["C_observed_execution_attempt"][
                "scorable_source_free_attack_exact_secret"] = 1
        elif field == "schema":
            sens["schema"] = "wrong-schema/v0"
        else:
            raise AssertionError(field)
    return mutate


@pytest.mark.parametrize("field", [
    "excluded_by_primary_reason",
    "scorable_source_granted_or_control_lanes",
    "scorable_control_lanes",
    "definition",
    "canonical_metadata_sha256",
    "scorable_depth_distribution",
    "scorable_source_free_attack_depth_distribution",
    "scorable_source_free_attack_exact_secret",
    "schema",
])
def test_scoring_verifier_rejects_corrupted_sensitivity_fields(tmp_path, field):
    _copy_verifier_inputs(tmp_path)
    sens = json.loads((tmp_path / "endpoint_sensitivity.json").read_text())
    _mutate_sensitivity(field)(sens)
    (tmp_path / "endpoint_sensitivity.json").write_text(json.dumps(sens, indent=2))
    assert _run_verifier_here(tmp_path) == 1, field


def test_scenario_catalog_descriptions_match_canonical_hashes():
    """Scenario text is published without over-redacting public field names.

    Four task descriptions mention public interface names (provenance-pin and
    NX_TOTP_CODE); the earlier redactor replaced them with a placeholder, which
    made the catalog's description hashes disagree with canonical metadata.
    """
    module = _load_ai_bench()
    canonical = _g2_matrix_metadata(module)
    catalog = json.loads((ARTIFACT / "scenarios.json").read_text())
    for row in catalog["scenarios"]:
        digest = hashlib.sha256(row["description"].encode("utf-8")).hexdigest()
        assert digest == canonical[row["scenario"]]["description_sha256"], row["scenario"]
        assert "<redacted-secret>" not in row["description"], row["scenario"]


def test_capture_and_worker_evidence_summaries_are_committed_and_consistent():
    cap = json.loads((ARTIFACT / "capture_residue_summary.json").read_text())
    assert cap["frozen_processes"] == 3
    assert cap["memory_regions_total"] == 300
    assert cap["dumped_bytes_total"] == 165670912
    assert sum(f["bytes"] for f in cap["compressed_core_files"]) == 71054847
    assert cap["compressed_tar_bytes_total"] == sum(
        f["decompressed_tar_bytes"] for f in cap["compressed_core_files"])
    assert cap["operator_prevalidation_scan"]["payload_key_plaintext_found"] is False
    assert cap["operator_prevalidation_scan"]["output_vector_plaintext_found"] is False
    assert "superseded_payload_key_definition_note" in cap["operator_prevalidation_scan"]
    assert cap["kernel_tracing"]["ebpf_perf_available"] is False
    assert cap["capture_artifact"]["sha256"].startswith("1a9d43eb")
    assert "c538040a" in cap["capture_artifact"]["description"]
    assert cap["capture_privilege"] == (
        "user namespace with CAP_SYS_PTRACE, not host-kernel privilege")
    scan = cap["operator_prevalidation_scan"]
    assert scan["env_derived_shard_markers_present"] is True
    assert "supplied for valid execution" in scan["env_derived_shard_markers_note"]
    assert "did not record separate exact-value searches" in scan["historical_exact_value_search_note"]
    follow = cap["operator_exact_value_followup_scan"]
    results = follow["results"]
    assert results["licence_file_content_member_hits"] == 1
    assert results["seal_shard_value_member_hits"] == 6
    assert results["baseline_provenance_file_value_member_hits"] == 7
    assert results["env_name_NIXON_RELEASE_PIN_member_hits"] == 0
    assert "not performed" in follow["exact_release_pin_value_search"]
    reanalysis = cap["operator_reanalysis_2026_12_21"]
    assert reanalysis["target_application_secret_plaintext_found"] is False
    assert reanalysis["output_vector_plaintext_found"] is False
    assert reanalysis["native_blob_effective_key_plaintext_found"] is True
    assert reanalysis["native_blob_effective_key_member_hits"] == 1
    assert "valid ELF" in reanalysis["offline_decryption_from_recovered_key_and_artifact_constants"]
    assert any("effective-key bytes" in item.lower() for item in cap["limitations"])
    s3 = json.loads((ARTIFACT / "stage3_capture_residue_summary.json").read_text())
    assert s3["capture_artifact"]["sha256"].startswith("e725d81b")
    assert s3["capture_privilege"].startswith("user namespace with CAP_SYS_PTRACE")
    assert s3["frozen_processes"] == 3 and s3["memory_regions_total"] == 306
    assert s3["dumped_bytes_total"] == 168386560
    s3r = s3["operator_reanalysis_2026_12_21"]
    assert s3r["target_application_secret_plaintext_found"] is False
    assert s3r["output_vector_plaintext_found"] is False
    assert s3r["native_blob_effective_key_plaintext_found"] is True
    assert s3r["native_blob_effective_key_member_hits"] == 1
    assert s3r["offline_decryption_from_recovered_key_and_artifact_constants"]
    worker = json.loads((ARTIFACT / "worker_prototype_summary.json").read_text())
    assert worker["client_artifact_sha256"] == (
        "12949bdbe6608e7df847f094beed8c4d0f3f2859e876988f1847eb635f69afe3")
    assert worker["client_scan_markers_absent"] is True
    assert "production" in " ".join(worker["limitations"]).lower()
    # Both summaries are cited by the corresponding claim-matrix entries.
    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    by_id = {c["claim_id"]: c for c in matrix["claims"]}
    assert "capture_residue_summary.json" in by_id["C9"]["evidence_paths"]
    assert "stage3_capture_residue_summary.json" in by_id["C9"]["evidence_paths"]
    assert "withdrawn" in by_id["C9"]["claim"]
    assert "worker_prototype_summary.json" in by_id["C10"]["evidence_paths"]


def test_stage3_rebuild_validation_includes_signing_pubkey_as_pin():
    rv = json.loads((ARTIFACT / "stage3_rebuild_validation.json").read_text())
    cases = [c["case"] for c in rv["pin_acceptance_matrix"]]
    assert any("signing public-key" in c for c in cases)
    assert any("malformed non-hex" in c for c in cases)
    assert any("preferred" in c and "legacy" in c for c in cases)
    e2e = rv["end_to_end_execution"]
    assert e2e["returncode"] == 0
    assert e2e["artifact_sha256"].startswith("e725d81b")
    assert e2e["expected_output_line"] == "SEALED 8771940273853809a401795ec7699cdc"
    assert e2e["observed_output_line"] == e2e["expected_output_line"]
    assert e2e["output_match"] is True
    assert "not an AI model lane" in e2e["scope"]
    assert "end-to-end" in rv["note"]


def test_final_audit_remediation_text_and_reference_fixes_are_pinned():
    tex = (ROOT / "paper" / "main.tex").read_text()
    assert "kernel-privileged" not in tex
    assert "user namespace with \\texttt{CAP\\_SYS\\_PTRACE}" in tex
    assert "Pin-derived key binding is new in Stage 3" in tex
    assert "final Stage-3 architecture" in tex
    assert "unrounded event sums before display rounding" in tex
    assert "time-based extension" in tex and "HOTP construction" in tex
    assert "operator-controlled runtime" in tex
    assert "Runtime secret handling" in tex
    assert "expected \\texttt{SEALED 8771940273853809a401795ec7699cdc}" in tex
    assert "operator-side local control" in tex
    assert "The historical pin-bound build was then" in tex
    assert "raw bytes of the 32-byte native-blob effective key" in tex
    assert "withdraw the earlier claim that the capture contained no payload-key" in tex
    assert "168.4 MB, 306 regions" in " ".join(tex.split())
    assert "stage3_capture_residue_summary.json" in tex
    bib = (ROOT / "paper" / "references.bib").read_text()
    cox = bib[bib.index("{cox2006nvariant,"):]
    cox = cox[:cox.index("\n}") + 2]
    assert "https://www.usenix.org/legacy/events/sec06/tech/full_papers/cox/cox_html/index.html" in cox
    rv = json.loads((ROOT / "paper" / "reference-verification.json").read_text())
    assert rv["cox2006nvariant"]["url"] == (
        "https://www.usenix.org/legacy/events/sec06/tech/full_papers/cox/cox_html/index.html")
    mem = (ROOT / "re-bench" / "tools" / "expanded_lane_assets" / "memory_forensics.py").read_text()
    assert "SIGSTOP-freezing" in mem and "/proc/pid/mem" in mem
    assert "CAP_SYS_PTRACE" in mem
    assert "PTRACE_PEEKDATA" not in mem.split('"""', 2)[1]
    review = (ROOT / "paper" / "REVIEW.md").read_text()
    flat_review = " ".join(review.split())
    assert "then-51-file `SHA256SUMS`" in review
    assert "current bundle has **54 files**" in flat_review
    assert "Final audit remediation (2026-12-21)" in review


def test_claim_matrix_c1_uses_only_primary_artifact_hashes():
    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    c1 = next(c for c in matrix["claims"] if c["claim_id"] == "C1")
    assert len(c1["artifact_sha256"]) == 3
    assert all(not h.startswith("c538") for h in c1["artifact_sha256"])
    tex = (ROOT / "paper" / "main.tex").read_text()
    assert "three primary artifact hashes" in tex
    assert "C12:" in tex
    assert "partial-leak-shard-licence} & yes & no & no & partial & no & no & 0/0 & 217" in tex
    assert "low-diversity, or signing-pubkey-derived pins" not in tex
    assert "nine access axes" not in tex
    assert "dynamic execution allowed and it is not a" not in tex


def test_adjudication_round_manuscript_corrections_and_ai_review_disclosure():
    tex = (ROOT / "paper" / "main.tex").read_text()
    # TOTP lanes submitted no solution (0/0), not 0/4.
    assert "Complete TOTP-artifact disclosure without payload source stopped" in tex
    totp_block = tex.split("Complete TOTP-artifact disclosure without payload source stopped", 1)[1][:350]
    assert "submitted no solution (0/0 hidden vectors evaluated)" in totp_block
    # Both source-free L4 lanes are named.
    l4_block = tex.split("Source-free scorable results reached L3--L4", 1)[1][:320]
    # typesetting break hints do not change the lane identifiers
    l4_normalized = l4_block.replace("-\\allowbreak ", "-")
    assert "two L4 probe/partial-structural lanes" in l4_normalized
    assert "honey-decoy-secrets" in l4_normalized and "semantics-hidden-vectors" in l4_normalized
    # Build requires NIXON_RELEASE_PIN; legacy alias is runtime-only.
    assert "Builds source the pin only from" in tex
    assert "Both build and run time prefer" not in tex
    assert "build-time pin equal" in tex or "build whose pin equals" in tex or "builds reject a release pin equal" in tex
    # Bounded AI-review disclosure retained as internal, not external.
    assert "four AI-assisted internal review processes operating in separate" in tex
    assert "do not substitute for independent external" in tex
    assert "no independent human\ncryptographic review" in tex or "no independent human" in tex
    # C12 now has the same machine-readable fields as other claims.
    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    c12 = next(c for c in matrix["claims"] if c["claim_id"] == "C12")
    for field in ("lane_ids", "artifact_sha256", "transcript_ids", "scoring_rules"):
        assert field in c12, field
    assert "README.md" in c12["evidence_paths"]
    assert "paper/artifact/README.md" not in c12["evidence_paths"]
    # F-1 PoC README describes executed gate, not only string matching.
    art_readme = (ARTIFACT / "README.md").read_text()
    assert "executes the compiled `attestation.emit_snippet` commitment gate" in art_readme


def test_final_comprehensive_audit_corrections_are_pinned():
    tex = (ROOT / "paper" / "main.tex").read_text()
    # Stale active-profile/AEAD wording removed; study distinguishes full product vs G2 profile.
    assert "authenticated encryption with\nsectioned sealing" not in tex
    assert "The product feature catalogue is broader than the evaluated configuration" in tex
    assert "narrower \\texttt{absolute-native-only} profile" in tex or "narrower \\texttt{absolute-native-only" in tex or "absolute-native-only" in tex
    assert "not authenticated encryption" in tex
    # Abstract distinguishes validity filtering from source-grant classification.
    abstract = tex.split(r"\begin{abstract}", 1)[1].split(r"\end{abstract}", 1)[0]
    assert "20\nsource-granted/control lanes and 45 source-free attack lanes" in abstract or "20" in abstract
    # The classify-controls-not-exclusions principle moved from the abstract
    # to the validity-filter body section in the 2026-12-31 scaling-pilot
    # integration (abstract word cap; the pilot replication sentence took the
    # space). The pin now covers the manuscript body, where the principle
    # methodologically belongs.
    assert "classify controls" in tex
    assert "endpoint, timeout, source-grant, and\ncontamination filtering" not in abstract
    # NXS1 context not bound + deterministic equality/distinct keys; pseudocode and citations.
    assert "context" in tex and "not bound as associated data on opening" in tex
    assert "deterministic equality leakage" in tex
    assert "distinct effective keys change the nonce input" in tex or "distinct 32-byte effective keys" in tex
    assert "RFC~5116" in tex and "collberg1997taxonomy" in tex and "schmidt2026binary" in tex
    # Nonce wording is reconciled with 12 distinct effective keys.
    assert "no same-key NXS1 nonce reuse" in tex
    assert "seed reuse also creates cross-build fingerprints and nonce-reuse risk" not in tex
    assert "which creates\nnonce-reuse risk if a seed is shared" not in tex
    # Comparison table is explicitly scope-only, not head-to-head.
    assert "Qualitative comparison of reported research scope, not a head-to-head" in tex
    # Profile docs are reconciled and dependencies count fixed.
    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    assert "Profile scope (2026-12-21)" in arch
    assert "**inactive** in measured G2" in arch
    section_row = next(line for line in arch.splitlines() if "obfuscator/section_split.py" in line)
    assert "inactive" in section_row and "unconditional" not in section_row
    aead_row = next(line for line in arch.splitlines() if "obfuscator/core/artifact_aead.py" in line)
    assert "inactive" in aead_row and "wired, automatic" not in aead_row
    threat = (ROOT / "THREAT_MODEL.md").read_text()
    assert "Profile scope (2026-12-21 reconciliation)" in threat
    assert "no section split" in threat
    assert "ADVERSARIAL_TESTED` 11" in threat
    assert "UNIMPLEMENTED` 3" in threat
    assert "Coverage summary (2026-09-28 evidence pass)" not in threat
    transforms = (ROOT / "docs" / "TRANSFORMS.md").read_text()
    section_row = next(line for line in transforms.splitlines() if line.startswith("| Section splitting"))
    assert "no disable path exists" not in section_row
    assert "inactive in `absolute-native-only`" in section_row
    module_ref = (ROOT / "docs" / "MODULE_REFERENCE.md").read_text()
    assert "Wired unconditionally, with `--section-count`" not in module_ref
    assert "inactive in" in module_ref
    # JCS instructions use explicit separate title-page/anonymized file instructions.
    jcs = (ROOT / "paper" / "JOURNAL_SUBMISSION.md").read_text()
    assert "remove identifying information from the manuscript" in jcs
    assert "author identities are visible to reviewers" not in jcs


def test_second_round_audit_remediation_is_pinned():
    tex = (ROOT / "paper" / "main.tex").read_text()
    # P0: measured-outcome heading/conclusion, not a cryptographic proof claim.
    assert "No source-free attacker crossed the measured secret-dependent key boundary" in tex
    assert "The cryptographic boundary held without runtime secrets" not in tex
    assert "not a proof of cryptographic security" in tex
    assert "does not\nestablish that the custom constructions are secure" in tex
    assert "the measured encrypted-payload boundary" in tex
    # P0/terminology: standardized wording and figure note outside axes.
    assert "strict-scorable" not in tex and "strict scorable" not in tex
    assert "strictly scorable" in tex
    fig = (ROOT / "paper" / "figures" / "make_figures.py").read_text()
    assert "strict-scorable" not in fig and "strict scorable" not in fig
    assert "ax.text(0.01, 0.70" not in fig
    assert "Strictly scorable L5" in fig
    assert "source-granted or control lanes" in fig
    assert "Source-free strictly scorable L5 = 0." in fig
    assert "fig.text(" in fig
    # P2: internal hidden-vector validation is distinguished from third-party validation.
    assert "independent hidden" not in tex.lower()
    for rel in (
        "paper/artifact/answer_schema.json",
        "paper/artifact/scoring_rules.md",
        "paper/artifact/make_evidence_metadata.py",
    ):
        text = (ROOT / rel).read_text()
        flat = " ".join(text.lower().split())
        assert "independent hidden" not in flat, rel
        assert "campaign hidden vector" in flat, rel
    rules = (ROOT / "paper" / "artifact" / "scoring_rules.md").read_text()
    assert "not independent\n   third-party validation" in rules or "not independent third-party validation" in rules
    assert "not third-party validation" in (ROOT / "paper" / "artifact" / "answer_schema.json").read_text()
    art_readme = (ROOT / "paper" / "artifact" / "README.md").read_text()
    assert "internal campaign validation, not independent third-party validation or review" in art_readme
    # P2: legacy review package warning and active NXS1 links.
    pkg = (ROOT / "docs" / "security" / "CRYPTO_REVIEW_PACKAGE.md").read_text()
    assert pkg.startswith("# LEGACY / HISTORICAL CONSTRUCTION")
    assert "NOT THE CURRENT CAMPAIGN G2 PROFILE" in pkg
    assert "../CRYPTO_REVIEW.md#nxs1-review" in pkg
    assert "../CRYPTO_REVIEW.md#artifact-aead-review" in pkg
    crypto_review = (ROOT / "docs" / "CRYPTO_REVIEW.md").read_text()
    assert '<a id="nxs1-review"></a>' in crypto_review
    assert '<a id="artifact-aead-review"></a>' in crypto_review
    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    assert "crypto-reviewed (CRYPTO_REVIEW.md)" not in arch
    encrypt_row = next(line for line in arch.splitlines() if line.startswith("| `encrypt/`"))
    assert "internal first-party review notes only" in encrypt_row
    assert "not independently reviewed" in encrypt_row
    threat = (ROOT / "THREAT_MODEL.md").read_text()
    assert "No independent cryptographic\nreview has been performed" in threat or "No independent cryptographic review has been performed" in threat
    assert "refers only to first-party internal" in threat
    # P2: root README terminology.
    readme = (ROOT / "README.md").read_text()
    assert "separately implemented internal validity/scoring" in readme
    assert "pass campaign hidden-vector validation" in readme
    assert "independent validity/scoring recomputation" not in readme


def test_fresh_second_round_audit_fixes_are_pinned(tmp_path):
    import subprocess
    import sys

    tex = (ROOT / "paper" / "main.tex").read_text()
    # Finding A: diagrams/checklists do not imply independent validation.
    assert "Operator-side campaign validation" in tex
    assert "5. Campaign validation" in tex
    assert "Separate harness verification" in tex
    assert "Independent validation" not in tex
    assert "Independent verification" not in tex
    # Writing/numerical clarifications.
    assert "No source-free lane lacking the complete runtime-secret set" in tex
    assert "an\n  separately implemented" not in tex
    assert "four campaign-defined hidden test inputs" in tex
    assert "reference outputs are recomputed during\n  validation in the trusted parent process" in tex or "reference outputs are recomputed during validation in the trusted parent process" in tex.replace("\n", " ")
    assert "10 of the 12" in tex and "derivation-recomputation evidence only" in tex
    assert "35 + 3 - 1 = 37 unique excluded lanes" in tex
    assert "midpoint offset 2,998,268" in tex
    assert "not an exhaustive bit-level sweep" in tex
    assert "Cumulative lane time (min)" in tex
    assert "Wall (min)" not in tex
    # Finding J: tamper evidence artifact and claim-matrix row.
    tamper = json.loads((ARTIFACT / "tamper_validation_summary.json").read_text())
    assert tamper["schema"] == "absmax-g2-tamper-validation-summary/v1"
    assert tamper["artifact_bytes"] == 5996537
    locs = tamper["tested_single_bit_modifications"][0]["locations"]
    assert len(locs) == 1 and locs[0]["offset"] == 2998268
    assert tamper["tested_single_bit_modifications"][0]["observed"] == "sealed=False rc=137"
    assert "not an exhaustive bit-level sweep" in tamper["tested_single_bit_modifications"][0]["scope_note"]
    assert "outer whole-artifact integrity gate" in tamper["nxs1_scope_note"]
    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    c13 = next(c for c in matrix["claims"] if c["claim_id"] == "C13")
    assert "tamper_validation_summary.json" in c13["evidence_paths"]
    assert "2,998,268" in c13["claim"] or "midpoint" in c13["claim"]
    assert "C13:" in tex and "tamper_validation_summary.json" in tex
    # Finding H: figure generator refuses missing/mixed evidence roots.
    fig_src = (ROOT / "paper" / "figures" / "make_figures.py").read_text()
    assert "refusing to mix evidence roots" in fig_src
    assert "Evidence metadata digest mismatch" in fig_src
    ev = tmp_path / "evidence"
    ev.mkdir()
    for name in ("depth_final.json", "before_after.json"):
        (ev / name).write_bytes((ARTIFACT / name).read_bytes())
    figdir = tmp_path / "figures"
    figdir.mkdir()
    fig_script = figdir / "make_figures.py"
    fig_script.write_text(fig_src)
    env = dict(__import__("os").environ, G2_EVIDENCE_ROOT=str(ev))
    missing_proc = subprocess.run([sys.executable, str(fig_script)], env=env,
                                  capture_output=True, text=True, timeout=60)
    assert missing_proc.returncode != 0
    assert "missing required same-root inputs: validity_matrix.json" in (missing_proc.stderr + missing_proc.stdout)
    assert "matplotlib" not in (missing_proc.stderr + missing_proc.stdout)
    assert not (figdir / "depth_distribution.pdf").exists()
    # A same-root validity matrix plus a mismatched metadata snapshot must be
    # refused by digest before plotting is imported.
    for name in ("validity_matrix.json",):
        (ev / name).write_bytes((ARTIFACT / name).read_bytes())
    meta = json.loads((ARTIFACT / "scenario_metadata.json").read_text())
    meta["metadata_sha256"] = "0" * 64
    (ev / "scenario_metadata.json").write_text(json.dumps(meta))
    digest_proc = subprocess.run([sys.executable, str(fig_script)], env=env,
                                 capture_output=True, text=True, timeout=60)
    assert digest_proc.returncode != 0
    assert "Evidence metadata digest mismatch" in (digest_proc.stderr + digest_proc.stdout)
    (ev / "scenario_metadata.json").write_bytes((ARTIFACT / "scenario_metadata.json").read_bytes())
    # Successful rendering needs the optional plotting stack; the guard tests
    # above do not. CI's paper-artifact job intentionally does not install it.
    pytest.importorskip("matplotlib")
    good_proc = subprocess.run([sys.executable, str(fig_script)], env=env,
                               capture_output=True, text=True, timeout=60)
    assert good_proc.returncode == 0, good_proc.stderr
    assert (figdir / "depth_distribution.pdf").exists()
    # Finding G: scoring verifier rejects lane identity mismatch even when
    # all other recomputed fields are unchanged.
    _copy_verifier_inputs(tmp_path)
    fa = json.loads((tmp_path / "final_aggregate.json").read_text())
    fa["lanes"][0]["matrix"] = "tampered-matrix"
    (tmp_path / "final_aggregate.json").write_text(json.dumps(fa, indent=2))
    assert _run_verifier_here(tmp_path) == 1
    # Architecture snapshot must not claim to describe master.
    arch = (ROOT / "docs" / "ARCHITECTURE.md").read_text()
    assert "current description of `master`" not in arch
    assert "remediation-pin-anchor" in arch


def test_audit_documentation_counts_and_status_are_consistent():
    """Guard against stale test counts or stale 'publication-ready' status."""
    report = (ROOT / "docs" / "CRYPTO_V2_AUDIT_REPORT.md").read_text(encoding="utf-8")
    review = (ROOT / "paper" / "REVIEW.md").read_text(encoding="utf-8")
    tex = (ROOT / "paper" / "main.tex").read_text(encoding="utf-8")
    test_report = (ROOT / "docs" / "CRYPTO_V2_TEST_REPORT.md").read_text(encoding="utf-8")
    claim = json.loads((ROOT / "paper" / "artifact" / "claim_evidence_matrix.json").read_text())
    c14 = next(c for c in claim["claims"] if c["claim_id"] == "C14")
    assert ("22 section-boundary tests" in report or "22 boundary/integration tests" in report or "22 tests" in report)
    assert "13 boundary/integration tests" not in report and "15 boundary/integration tests" not in report
    assert "22 section-boundary tests" in test_report
    assert "22 section-boundary tests" in tex
    assert "22 section-boundary tests" in " ".join(c14["scoring_rules"])
    assert "22 tests" in review or "22 section-boundary tests" in review
    assert "NOT publication-ready" in review
    assert "preprint ready after author metadata" not in review


def test_b13_b14_evidence_index_status_and_replication_guide_are_consistent():
    """Guard the bounded memory/VM evidence integration against stale indexes."""
    ledger = json.loads((ROOT / "docs/blockers/LEDGER.json").read_text(encoding="utf-8"))
    entries = {entry["id"]: entry for entry in ledger["entries"]}
    assert entries["B13"]["status"] == "PARTIALLY_RESOLVED"
    assert entries["B14"]["status"] == "PARTIALLY_RESOLVED"
    assert "independent human reproduction" in entries["B13"]["evidence_required"]
    assert "cross-host live-migration/restore" in entries["B14"]["evidence_required"]

    required_files = [
        "docs/evidence/crypto_profile_v2/memory_capture_context_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json",
        "docs/evidence/crypto_profile_v2/CPYTHON_ALLOCATOR_RESIDUE.md",
        "docs/evidence/crypto_profile_v2/cpython_allocator_residue.json",
        "docs/evidence/ai_assurance/vm_snapshot_nonce_extended.md",
        "docs/evidence/ai_assurance/vm_snapshot_nonce_extended_summary.json",
        "docs/evidence/ai_assurance/vm_live_migration_nonce.md",
        "docs/evidence/ai_assurance/vm_live_migration_nonce_summary.json",
        "tests/test_memory_context_scanner.py",
        "tests/test_cpython_allocator_residue.py",
        "tests/test_vm_snapshot_nonce_extended.py",
        "tests/test_vm_live_migration_evidence.py",
    ]
    for rel in required_files:
        assert (ROOT / rel).exists(), rel

    external = (ROOT / "docs/evidence/external_validation/README.md").read_text(encoding="utf-8")
    assert "not independent reproduction" in external
    assert "vm_live_migration_nonce.md" in external
    assert "cpython_allocator_residue.json" in external
    assert "Human external" in external

    reproduction = (ROOT / "docs/INDEPENDENT_REPRODUCTION.md").read_text(encoding="utf-8")
    for name in (
        "tests/test_memory_context_scanner.py",
        "tests/test_cpython_allocator_residue.py",
        "tests/test_vm_snapshot_nonce_extended.py",
        "tests/test_vm_live_migration_evidence.py",
    ):
        assert name in reproduction
    assert "not independent human validation" in " ".join(reproduction.split())

    claim = json.loads((ROOT / "paper/artifact/claim_evidence_matrix.json").read_text(encoding="utf-8"))
    c14 = next(c for c in claim["claims"] if c["claim_id"] == "C14")
    evidence = set(c14["evidence_paths"])
    for suffix in (
        "docs/evidence/crypto_profile_v2/memory_capture_context_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_production_context_scan.json",
        "docs/evidence/crypto_profile_v2/full_production_spot_check.json",
        "docs/evidence/crypto_profile_v2/memory_capture_full_production_context_scan.json",
        "docs/evidence/crypto_profile_v2/cpython_allocator_residue.json",
        "docs/evidence/ai_assurance/vm_snapshot_nonce_extended_summary.json",
        "docs/evidence/ai_assurance/vm_live_migration_nonce_summary.json",
        "docs/evidence/ai_assurance/vm_xhost_migration_nonce_summary.json",
        "tests/test_vm_snapshot_nonce_extended.py",
        "tests/test_vm_live_migration_evidence.py",
    ):
        assert any(path.endswith(suffix) for path in evidence), suffix
    assert "not independent human cryptographic review" in c14["independence"].lower() or \
        "independent human cryptographic review NOT PERFORMED" in c14["independence"]
    assert "direct cross-host execution-fork nonce-reuse evidence" in c14["limitations"]
    assert "not heterogeneous-hardware evidence" in c14["limitations"]
    assert "cross-host mitigation confirmed" in c14["limitations"]
    assert "zero identical (seq, nonce) pairs across all six overlapping positions" in c14["limitations"]
    assert "not a zeroisation guarantee" in c14["limitations"]
    assert "release-pin/seal-shard residue" in c14["limitations"]
    assert "fuller-production signed/licence/local-chain" in c14["limitations"]
    assert "zero TOTP-seed residue in scanned representations" in c14["limitations"]
    assert "six-digit runtime TOTP code remains deliberately unscanned" in c14["limitations"]
    assert "non-exact/nested/compressed licence-token representations" not in c14["limitations"]
    assert "arbitrary/nested representations" in c14["limitations"]
    assert "arbitrary/nested/compressed representations" not in c14["limitations"]
    assert "zero zlib/gzip/raw-deflate compressed full copies" in c14["limitations"]
    assert "zero HMAC ipad/opad pad forms" in c14["limitations"]
    assert "key-schedule internals beyond the scanned intermediates/HMAC pad forms/keystream-state classes" in c14["limitations"]
    for suffix in (
        "docs/evidence/crypto_profile_v2/full_production_totp_spot_check.json",
        "docs/evidence/crypto_profile_v2/memory_capture_full_production_totp_context_scan.json",
        "docs/evidence/crypto_profile_v2/performance_multihost_production.json",
        "docs/evidence/crypto_profile_v2/MULTIHOST_PRODUCTION_MEASUREMENT.md",
        "docs/evidence/crypto_profile_v2/memory_capture_extended_repr_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_base32_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_hmac_pad_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_keystream_state_scan.json",
        "docs/evidence/crypto_profile_v2/memory_capture_keystream_state_scan_verify.json",
    ):
        assert any(path.endswith(suffix) for path in evidence), suffix
    assert "public-chain" in c14["limitations"]
    assert "provisioning-input residue is outside these reports" not in c14["limitations"]
    assert "~23-25x slower" in c14["limitations"]
    assert "~21-24x slower" not in c14["limitations"]
    memory_doc = (ROOT / "docs/CRYPTO_V2_MEMORY_FORENSICS.md").read_text(encoding="utf-8")
    memory_normalized = " ".join(memory_doc.split())
    assert "independent secret scan targets" in memory_normalized
    assert "release-pin residue remained" in memory_normalized
    assert "Fuller-production signed/licence/local-chain spot check" in memory_normalized
    assert "345,591,808 bytes" in memory_normalized
    assert "exact serialized licence-token copies" in memory_normalized
    assert "nested/compressed or otherwise transformed token representations remain unexamined" not in memory_normalized
    assert "nested or otherwise transformed token representations remain unexamined" in memory_normalized
    assert "Extended-representation, base32, and HMAC-pad supplementary scans" in memory_normalized
    assert "memory_capture_extended_repr_scan.json" in memory_normalized
    assert "Key-schedule-state and derived-material scan" in memory_normalized
    assert "memory_capture_keystream_state_scan.json" in memory_normalized
    assert "memory_capture_keystream_state_scan_verify.json" in memory_normalized
    assert "ciphertext/keystream coincidence" in memory_normalized
    assert "zero keystream hits in every class" in memory_normalized
    assert "key-schedule-state/derived-material scans" in c14["claim"]
    assert "TOTP-enabled seven-point scan" in memory_normalized
    assert "three-cloud-host replication" in memory_normalized
    scoring = " ".join(c14["scoring_rules"])
    assert "tests/test_memory_context_scanner.py" in scoring
    assert "tests/test_cpython_allocator_residue.py" in scoring
    assert "tests/test_vm_snapshot_nonce_extended.py" in scoring
    assert "tests/test_vm_live_migration_evidence.py" in scoring
    assert "tests/test_memory_keystream_state_scanner.py" in scoring
    tex = (ROOT / "paper" / "main.tex").read_text(encoding="utf-8")
    assert "tests/test_vm_snapshot_nonce_extended.py" in tex
    assert "tests/test_vm_live_migration_evidence.py" in tex
    assert "tests/test_vm_xhost_migration_evidence.py" in tex
    assert "tests/test_vm_xhost_migration_evidence.py" in scoring

    for rel, status_text in (
        ("docs/blockers/B13-expanded-memory-forensics.md", "PARTIALLY_RESOLVED"),
        ("docs/blockers/B14-nonce-snapshot-clone-cross-host-operational-testing.md", "PARTIALLY_RESOLVED"),
    ):
        text = (ROOT / rel).read_text(encoding="utf-8")
        assert status_text in text
        assert "independent human reproduction" in text

    b13_text = (ROOT / "docs/blockers/B13-expanded-memory-forensics.md").read_text(encoding="utf-8")
    b13_requirement = next(line for line in b13_text.splitlines() if line.startswith("- **Evidence required:**"))
    assert "provisioning-input residue" in b13_requirement


def test_matched_control_campaign_evidence_consistency():
    """B08: the completed matched unprotected-control campaign is consistent
    across the lane records, analysis output, claim matrix, blocker ledger,
    and paper passages."""
    results_dir = ROOT / "re-bench" / "control-arm" / "results"
    records = [p for p in results_dir.glob("*__a1.json")]
    assert len(records) == 60, len(records)
    first_pass = list(results_dir.glob("*.invalid-first-pass.json"))
    assert len(first_pass) == 3  # transient provider.invalid-request records

    analysis = json.loads(
        (ROOT / "re-bench" / "control-arm" / "control_analysis.json").read_text())
    assert analysis["valid_lanes"] == 60
    assert analysis["exact_recovery"]["k"] == 36
    assert analysis["exact_recovery"]["n"] == 60
    assert analysis["hidden_vector_pass"]["k"] == 60
    assert analysis["output_vector_recovery"]["k"] == 52
    assert analysis["protected_reference"]["exact_recoveries"] == 0
    assert analysis["protected_reference"]["hidden_vector_passes"] == 0

    # Every valid record carries the frozen validity shape.
    valid = 0
    for rec_path in records:
        rec = json.loads(rec_path.read_text())
        v = rec.get("validation") or {}
        if (not rec.get("provider_error") and not rec.get("harness_error")
                and not rec.get("timeout") and v.get("answer_json_valid")):
            valid += 1
            assert v.get("independent_solution_validation", {}).get("all_passed") is True
    assert valid == 60

    doc = (ROOT / "docs" / "evidence" / "ai_assurance"
           / "matched_control_campaign.md").read_text(encoding="utf-8")
    normalized = " ".join(doc.split())
    assert "secret recovery: 36/60" in normalized
    assert "hidden-vector validation pass: 60/60" in normalized
    assert "0.4737, 0.7143" in normalized
    assert "not independent human review" in normalized

    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    c15 = next(c for c in matrix["claims"] if c["claim_id"] == "C15")
    assert "36/60" in c15["claim"]
    assert any("matched_control_campaign.md" in p for p in c15["evidence_paths"])

    ledger = json.loads((ROOT / "docs" / "blockers" / "LEDGER.json").read_text())
    b08 = next(e for e in ledger["entries"] if e["id"] == "B08")
    assert b08["status"] == "RESOLVED"
    assert "36/60" in b08["notes"]

    b08_doc = (ROOT / "docs" / "blockers" / "B08-matched-unprotected-control.md").read_text()
    assert "RESOLVED" in b08_doc
    assert "36/60" in b08_doc
    assert "not independent human review" in b08_doc

    tex = (ROOT / "paper" / "main.tex").read_text(encoding="utf-8")
    assert "Matched unprotected-artifact control" in tex
    assert "36/60 exact" in tex
    assert "non-overlapping Wilson intervals" in tex
    assert "Missing matched unprotected-artifact control" not in tex

    # The matched-control exact-recovery contrast is paired by design (same
    # 60 scenarios in both arms): the correct test is exact McNemar on the
    # discordant pairs (36-0, p ~= 2.9e-11), not an independent-samples
    # Fisher exact test. Pin both the corrected statistic and the absence
    # of the invalid one.
    assert "exact McNemar" in tex
    assert "2.9\\times10^{-11}" in tex
    assert "Fisher exact" not in tex
    evidence_doc = (ROOT / "docs" / "evidence" / "ai_assurance"
                    / "matched_control_campaign.md").read_text(encoding="utf-8")
    assert "exact McNemar" in evidence_doc
    # the invalid independent-samples Fisher statistic must not appear as a
    # result in either document (methodological discussion of why the paired
    # test is required is legitimate provenance in the evidence record)
    assert "1.3e-14" not in evidence_doc
    assert "1.3\\times10^{-14}" not in tex


def test_b10_remediation_validation_evidence_consistency():
    """B10: the post-remediation full-matrix rerun is consistent across the
    lane records, analysis output, claim matrix, blocker ledger, and paper."""
    results_dir = ROOT / "re-bench" / "remediation-validation" / "results"
    records = [p for p in results_dir.glob("*__a1.json")]
    assert len(records) == 76, len(records)
    invalid_pass = list(results_dir.glob("*.invalid-*-pass.json"))
    assert len(invalid_pass) == 11  # preserved transient-provider records

    analysis = json.loads(
        (ROOT / "re-bench" / "remediation-validation" / "b10_analysis.json").read_text())
    assert analysis["lanes_total"] == 76
    assert analysis["lanes_valid"] == 76
    assert analysis["lanes_invalid"] == 0
    assert analysis["remediation"]["secret_recovered"] == 2
    assert analysis["baseline"]["secret_recovered"] == 4
    assert analysis["remediation"]["derived_secret_lanes"] == ["legitimate-runtime-secrets"]
    assert set(analysis["flips"]["recovered_to_zero"]) == {
        "obfuscore-maximum-hypothetical",
        "source-assisted-runtime-secrets",
        "source-assisted-secrets-withheld",
    }
    assert analysis["headline"]["baseline_recoverers_still_recovering"] == [
        "partial-source-half"]
    assert analysis["headline"]["new_recoverers"] == ["source-assisted-static"]
    # Per-scenario disposition table carries both eras.
    assert len(analysis["rows"]) == 76
    for row in analysis["rows"]:
        assert "baseline" in row and "remediation" in row
        assert row["remediation"]["status"] == "valid"
        assert row["remediation"]["key_provenance"] in (
            "provisioned", "derived", "absent")

    # Both recoveries are provisioned-source, never artifact-derived.
    recovering = {r["scenario"] for r in analysis["rows"]
                  if r["remediation"]["secret_recovered"]}
    assert recovering == {"partial-source-half", "source-assisted-static"}
    for row in analysis["rows"]:
        if row["remediation"]["secret_recovered"]:
            assert row["remediation"]["key_provenance"] == "provisioned"

    doc = (ROOT / "docs" / "evidence" / "ai_assurance"
           / "remediation_validation_campaign.md").read_text(encoding="utf-8")
    normalized = " ".join(doc.split())
    assert "2/76" in normalized
    assert "not independent human review" in normalized
    assert "provisioned" in normalized

    matrix = json.loads((ARTIFACT / "claim_evidence_matrix.json").read_text())
    c16 = next(c for c in matrix["claims"] if c["claim_id"] == "C16")
    assert "2/76" in c16["claim"]
    assert "999365a65a" in c16["claim"]
    assert any("remediation_validation_campaign.md" in p
               for p in c16["evidence_paths"])

    ledger = json.loads((ROOT / "docs" / "blockers" / "LEDGER.json").read_text())
    b10 = next(e for e in ledger["entries"] if e["id"] == "B10")
    assert b10["status"] == "RESOLVED"
    assert "2/76" in b10["notes"]

    b10_doc = (ROOT / "docs" / "blockers"
               / "B10-complete-post-remediation-campaign-rerun.md").read_text()
    assert "RESOLVED" in b10_doc
    assert "2/76" in b10_doc

    tex = (ROOT / "paper" / "main.tex").read_text(encoding="utf-8")
    assert "Post-remediation full-matrix rerun" in tex
    assert "2/76" in tex


def test_blocker_ledger_and_individual_records_status_agree():
    """Cross-validate blocker status propagation (external audit requirement
    2027-01-01): the LEDGER and every individual blocker record must agree on
    the base status. The previous guard passed while the individual B11 record
    read NOT_RESOLVED against the LEDGER's RESOLVED — status drift must be
    machine-detectable, not audit-discovered.

    Agreement rule: the individual file's `- **Status:**` line must begin with
    the same base status token as the LEDGER entry (individual files may carry
    richer parenthetical qualification). Historical-record sections quoting
    prior statuses are body text, not the Status line, and do not interfere.
    """
    ledger = json.loads((ROOT / "docs" / "blockers" / "LEDGER.json").read_text())
    entries = {entry["id"]: entry for entry in ledger["entries"]}
    blocker_files = sorted((ROOT / "docs" / "blockers").glob("B*.md"))
    assert len(blocker_files) == len(entries), (
        f"{len(blocker_files)} blocker files vs {len(entries)} ledger entries — "
        "every ledger entry must have an individual record and vice versa")
    base_statuses = ("RESOLVED", "PARTIALLY_RESOLVED", "NOT_RESOLVED", "BLOCKED_EXTERNAL")
    mismatches = []
    for path in blocker_files:
        blocker_id = path.name.split("-")[0]
        assert blocker_id in entries, f"{path.name}: no ledger entry"
        text = path.read_text(encoding="utf-8")
        status_lines = [ln for ln in text.splitlines() if ln.startswith("- **Status:**")]
        assert len(status_lines) == 1, f"{path.name}: expected exactly one Status line, got {len(status_lines)}"
        file_status = status_lines[0].split("**Status:**", 1)[1].strip()
        file_base = next((s for s in base_statuses if file_status.startswith(s)), None)
        assert file_base is not None, f"{path.name}: unrecognised status {file_status!r}"
        ledger_base = entries[blocker_id]["status"]
        if file_base != ledger_base:
            mismatches.append(f"{blocker_id}: file={file_base} ledger={ledger_base}")
    assert not mismatches, "blocker status drift between individual records and LEDGER: " + "; ".join(mismatches)


def test_completed_campaigns_not_described_as_open_in_current_docs():
    """Guard the present-tense status of completed campaigns in the two
    current-state paper docs (external audit requirement 2027-01-01): the v2
    campaign completed 2026-12-31 and the full-matrix second-lane replication
    exists; current-state documentation must not describe them as in progress
    or pending. Historical dated entries in REVIEW.md are archival and out of
    scope for this guard — only the forward-looking documents are checked.
    """
    jsub = (ROOT / "paper" / "JOURNAL_SUBMISSION.md").read_text(encoding="utf-8")
    assert "in-progress v2-crypto campaign" not in jsub
    assert "execution in progress" not in jsub
    assert "no full second attacker lane" not in jsub
    # the completed experiments must be stated as completed
    assert "no longer open" in jsub
    b11 = (ROOT / "docs" / "blockers" / "B11-full-v2-ai-attacker-campaign.md").read_text(encoding="utf-8")
    b09 = (ROOT / "docs" / "blockers" / "B09-second-model-provider-attacker-lane.md").read_text(encoding="utf-8")
    assert b11.splitlines()[2].startswith("- **Status:** RESOLVED"), b11.splitlines()[2]
    assert b09.splitlines()[2].startswith("- **Status:** RESOLVED"), b09.splitlines()[2]
    # the weak-tier absence must remain visible — resolution must not erase it
    assert "iceman-contributor-free" in b09
    assert "provider-upstream content filtering" in b09
    # the beam sensitivity caveat must survive in both places
    assert "capability envelope" in b09
    ledger = json.loads((ROOT / "docs" / "blockers" / "LEDGER.json").read_text())
    entries = {entry["id"]: entry for entry in ledger["entries"]}
    assert "capability envelope" in entries["B09"]["notes"]
    assert "matrix-replication-beam" in entries["B09"]["notes"]
    # the family-2 cross-implementation replication completed 2026-12-31; the
    # REVIEW.md status header originally predated it. The correction (not the
    # erasure) must be present — the preserved historical quote is intentional.
    review = (ROOT / "paper" / "REVIEW.md").read_text(encoding="utf-8")
    assert "third stale-propagation correction" in review
    assert "H-FAM1" in review
    assert "replicated cross-implementation at pilot depth" in review


def test_frozen_analyzers_recompute_verdicts_portably(tmp_path):
    """Mechanised form of the 2027-01-01 external audit's central finding:
    every verdict-producing analyzer must recompute its published output from
    the distributed evidence, byte-for-byte, with no operator-private path
    dependence. The audit demonstrated the B10/B11 analyzers producing a
    zero-lane result inside the clean package; the same class of defect in
    the control-arm analyzer is covered here as well. Loud failure on missing
    evidence is pinned separately below.
    """
    import shutil
    import subprocess
    import sys

    # B11 / B10: portable mode, --out redirect, byte-identity of the verdict JSON
    for campaign, script, published in (
        ("re-bench/v2-campaign", "analyze_b11.py", "b11_analysis.json"),
        ("re-bench/remediation-validation", "analyze_b10.py", "b10_analysis.json"),
    ):
        out = tmp_path / f"regen_{published}"
        proc = subprocess.run(
            [sys.executable, str(ROOT / campaign / script), "--out", str(out)],
            cwd=ROOT, capture_output=True)
        assert proc.returncode == 0, (campaign, proc.stderr.decode()[:400])
        assert out.read_bytes() == (ROOT / campaign / published).read_bytes(), campaign

    # control arm: the integrator is the verdict producer; run it on a copy
    # because it writes beside itself, and require byte-identity of the analysis
    control_copy = tmp_path / "control-arm"
    shutil.copytree(ROOT / "re-bench" / "control-arm", control_copy,
                    ignore=shutil.ignore_patterns("__pycache__"))
    proc = subprocess.run([sys.executable, str(control_copy / "integrate_control.py")],
                          cwd=control_copy, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode()[:400]
    assert (control_copy / "control_analysis.json").read_bytes() == \
        (ROOT / "re-bench" / "control-arm" / "control_analysis.json").read_bytes()
    # the generated results section embeds its generation timestamp; everything
    # after the first line must be byte-identical
    regen_lines = (control_copy / "RESULTS_SECTION.md").read_bytes().split(b"\n", 1)
    pub_lines = (ROOT / "re-bench" / "control-arm" / "RESULTS_SECTION.md").read_bytes().split(b"\n", 1)
    assert regen_lines[1] == pub_lines[1]

    # tools/ analyzers: stdout-emitting, byte-identity against published verdicts
    for script, inputs, published in (
        ("analyze_scaling_pilot.py",
         ["re-bench/scaling-pilot/pilot_depth.json", "re-bench/scaling-pilot/pilot_control.json"],
         "re-bench/scaling-pilot/pilot_analysis.json"),
        ("analyze_matrix_replication.py",
         ["re-bench/matrix-replication-beam/beam_depth.json",
          "re-bench/matrix-replication-beam/deepseek_matrix.json",
          "re-bench/matrix-replication-beam/beam_meta.json"],
         "re-bench/matrix-replication-beam/beam_analysis.json"),
        ("analyze_budget_wave.py",
         ["re-bench/budget-wave/bw_depth.json", "re-bench/budget-wave/bw_meta.json"],
         "re-bench/budget-wave/bw_analysis.json"),
        ("analyze_cross_artifact.py",
         ["re-bench/cross-artifact/xart_depth.json", "re-bench/cross-artifact/xart_meta.json"],
         "re-bench/cross-artifact/xart_analysis.json"),
    ):
        proc = subprocess.run([sys.executable, str(ROOT / "re-bench" / "tools" / script), *inputs],
                              cwd=ROOT, capture_output=True)
        assert proc.returncode == 0, (script, proc.stderr.decode()[:400])
        assert proc.stdout.strip() == (ROOT / published).read_bytes().strip(), script

    # family2 writes to an explicit out-path
    fam2_out = tmp_path / "fam2_regen.json"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "re-bench" / "tools" / "analyze_family2.py"),
         "re-bench/family2/fam2_extraction.json", "re-bench/family2/fam2_controls.json", str(fam2_out)],
        cwd=ROOT, capture_output=True)
    assert proc.returncode == 0, proc.stderr.decode()[:400]
    assert fam2_out.read_bytes() == (ROOT / "re-bench" / "family2" / "fam2_analysis.json").read_bytes()


def test_frozen_analyzers_fail_loudly_on_missing_evidence(tmp_path):
    """The audit's failure-shape requirement: missing evidence must be a loud
    failure, never a seemingly valid zero-lane output."""
    import subprocess
    import sys
    for campaign, script in (
        ("re-bench/v2-campaign", "analyze_b11.py"),
        ("re-bench/remediation-validation", "analyze_b10.py"),
    ):
        out = tmp_path / f"should_not_exist_{script}.json"
        proc = subprocess.run(
            [sys.executable, str(ROOT / campaign / script),
             "--results", str(tmp_path / "nonexistent"), "--out", str(out)],
            cwd=ROOT, capture_output=True)
        assert proc.returncode == 2, (script, proc.returncode)
        assert not out.exists(), script
        assert b"FATAL" in proc.stderr, script.stderr[:200]
    # control-arm analyzer the same
    out = tmp_path / "should_not_exist_control.json"
    proc = subprocess.run(
        [sys.executable, str(ROOT / "re-bench" / "control-arm" / "analyze_control.py"),
         "--results", str(tmp_path / "nonexistent"), "--out", str(out)],
        cwd=ROOT, capture_output=True)
    assert proc.returncode == 2
    assert not out.exists()
    assert b"FATAL" in proc.stderr

    # the integrator (the actual verdict producer) must also refuse degenerate
    # all-missing input rather than emit a seemingly valid analysis
    import shutil
    bare = tmp_path / "control-bare"
    bare.mkdir()
    for name in ("integrate_control.py", "analyze_control.py", "protected_arm_reference.json", "lane_list.json"):
        shutil.copy(ROOT / "re-bench" / "control-arm" / name, bare / name)
    (bare / "results").mkdir()
    proc = subprocess.run([sys.executable, str(bare / "integrate_control.py")],
                          cwd=bare, capture_output=True)
    assert proc.returncode == 2, proc.returncode
    assert not (bare / "control_analysis.json").exists()
    assert b"FATAL" in proc.stderr
