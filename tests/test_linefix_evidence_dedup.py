"""LA-567/LA-572 regression pins.

LA-567: evidence entries deduplicate on (claim, type, path) — repeated
collection must not inflate counts, and re-registration after a content
change refreshes the hash and invalidates prior verification.
LA-572: repeated scorer runs do not accumulate duplicate claims, and
deduplication keys on source location rather than truncated claim text,
so identical claim lines in different files — and distinct claims sharing
a 150-character prefix — both survive as distinct evidence locations.
"""

import hashlib

from scripts.evidence.collector import EvidenceCollector
from scripts.evidence.ledger import EvidenceLedger
from scripts.evidence_completeness.scorer import EvidenceCompletenessScorer


def _make_evidence_file(tmp_path, name="ev.txt", content=b"evidence"):
    f = tmp_path / name
    f.write_bytes(content)
    return f


def test_repeated_identical_registration_does_not_inflate_count(tmp_path):
    ledger = EvidenceLedger()
    ledger.register_claim("Claim", "feat", "security", "estimated")
    ev_file = _make_evidence_file(tmp_path)
    first = ledger.add_evidence("Claim", "test", str(ev_file))
    second = ledger.add_evidence("Claim", "test", str(ev_file))
    # Same file spelled with a non-normalized path must still dedup.
    third = ledger.add_evidence("Claim", "test", str(tmp_path / "." / ev_file.name))
    assert first is not None and second is not None and third is not None
    assert len(ledger.evidence["Claim"]) == 1, (
        "the same file registered for the same claim and type is ONE piece "
        "of evidence no matter how many times collection runs"
    )


def test_same_file_under_different_type_is_legitimately_distinct(tmp_path):
    ledger = EvidenceLedger()
    ledger.register_claim("Claim", "feat", "security", "estimated")
    ev_file = _make_evidence_file(tmp_path)
    ledger.add_evidence("Claim", "test", str(ev_file))
    ledger.add_evidence("Claim", "source_code", str(ev_file))
    assert len(ledger.evidence["Claim"]) == 2, (
        "positive control: different evidence TYPES are distinct support"
    )


def test_reregistration_after_content_change_updates_hash_and_unverifies(tmp_path):
    ledger = EvidenceLedger()
    ledger.register_claim("Claim", "feat", "security", "estimated")
    ev_file = _make_evidence_file(tmp_path, content=b"v1")
    entry = ledger.add_evidence("Claim", "test", str(ev_file))
    assert entry.evidence_hash == hashlib.sha256(b"v1").hexdigest()
    ledger.verify_evidence("Claim")
    assert entry.verified is True

    ev_file.write_bytes(b"v2-tampered")
    returned = ledger.add_evidence("Claim", "test", str(ev_file))
    assert len(ledger.evidence["Claim"]) == 1
    assert returned.evidence_hash == hashlib.sha256(b"v2-tampered").hexdigest(), (
        "the stored digest must track the file's current content"
    )
    assert returned.verified is False and returned.verified_at == "", (
        "a content change must invalidate the earlier verification verdict"
    )


def test_collector_double_scan_does_not_double_evidence(tmp_path):
    test_file = tmp_path / "test_crypto_binding.py"
    test_file.write_text("def test_x():\n    assert True\n")
    collector = EvidenceCollector(build_dir=str(tmp_path))
    collector.collect_from_test(str(test_file))
    counts_after_first = sum(len(v) for v in collector.ledger.evidence.values())
    assert counts_after_first >= 1
    collector.collect_from_test(str(test_file))
    collector.collect_from_test(str(test_file))
    counts_after_repeats = sum(len(v) for v in collector.ledger.evidence.values())
    assert counts_after_repeats == counts_after_first, (
        "repeated collection passes must not inflate evidence counts"
    )


def _fixture_tree(tmp_path, files: dict[str, str]):
    for rel, content in files.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")


def test_repeated_scorer_runs_do_not_accumulate_claims(tmp_path):
    _fixture_tree(tmp_path, {
        "scripts/alpha.py": "# this is secure against replay\n",
    })
    scorer = EvidenceCompletenessScorer(root_dir=str(tmp_path))
    first = scorer.compute_evidence_completeness()
    first_total = first["total_claims"]
    assert first_total == 1
    second = scorer.compute_evidence_completeness()
    assert second["total_claims"] == first_total, (
        "a second run on the same scorer instance must be a fresh measurement, "
        "not an accumulation"
    )
    third = scorer.compute_evidence_completeness()
    assert third["total_claims"] == first_total
    assert len(third["per_claim_results"]) == first_total


def test_identical_claim_text_in_different_files_both_survive(tmp_path):
    identical = "# guaranteed protection against analysis\n"
    _fixture_tree(tmp_path, {
        "scripts/alpha.py": identical,
        "scripts/beta.py": identical,
    })
    scorer = EvidenceCompletenessScorer(root_dir=str(tmp_path))
    result = scorer.compute_evidence_completeness()
    assert result["total_claims"] == 2, (
        "identical claim lines in DIFFERENT files are distinct evidence "
        "locations and must not merge"
    )
    locations = {(r["source_file"], r["line_number"]) for r in result["per_claim_results"]}
    assert len(locations) == 2


def test_distinct_claims_sharing_long_prefix_both_survive(tmp_path):
    prefix = "# provably secure " + "x" * 160
    _fixture_tree(tmp_path, {
        "scripts/alpha.py": prefix + " VARIANT-A\n",
        "scripts/beta.py": prefix + " VARIANT-B\n",
    })
    scorer = EvidenceCompletenessScorer(root_dir=str(tmp_path))
    result = scorer.compute_evidence_completeness()
    assert result["total_claims"] == 2, (
        "claims differing only after the first 150 characters are distinct "
        "claims and must not merge"
    )
    texts = {r["claim_text"] for r in result["per_claim_results"]}
    assert any("VARIANT-A" in t for t in texts), "full claim text is preserved, not truncated"
    assert any("VARIANT-B" in t for t in texts)


def test_scanner_returns_full_lines(tmp_path):
    long_line = "# secure " + "y" * 200 + " tail-marker\n"
    target = tmp_path / "long.py"
    target.write_text(long_line, encoding="utf-8")
    scorer = EvidenceCompletenessScorer(root_dir=str(tmp_path))
    matches = scorer._scan_file_for_claims(str(target))
    assert len(matches) == 1
    assert "tail-marker" in matches[0][1], (
        "positive control: the scan must carry the full line text"
    )
