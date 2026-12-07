"""
evidence/ledger.py — Evidence Ledger core data model and persistence (F168)

Purpose:
    Defines the ClaimEntry and EvidenceEntry data classes, the EvidenceLedger
    that manages the claim-evidence relationship, and convenience functions
    for building, verifying, and reporting on the ledger.

Architectural Role:
    Core data-model layer. Consumed by EvidenceCollector (population),
    SelfChecker (audit), and the Claim Auditor for evidence checks.

Security Relevance:
    Creates an auditable, hash-verified chain between each protection claim
    and its supporting artefacts, enabling independent verification.
"""

from __future__ import annotations

import hashlib
import json
import os
import time  # noqa: F401 (this line binds a name used by an embedded template)
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Any


@dataclass
class ClaimEntry:
    """A single protection claim made by the pipeline.

    Attributes:
        claim: Human-readable claim text (e.g. "AST obfuscation preserves semantics").
        feature: Feature name the claim belongs to.
        claim_type: Category — security, performance, correctness, coverage.
        confidence: How the claim is supported — measured, theoretical, estimated.
    """
    claim: str
    feature: str
    claim_type: str  # security, performance, correctness, coverage
    confidence: str  # measured, theoretical, estimated
    # LA-559: what the confidence actually rests on.  File-existence
    # registration is NOT measurement -- a test file existing says
    # nothing about whether it ran or passed.  Only real execution
    # results upgrade the basis.
    evidence_basis: str = "file_existence"  # file_existence | execution
    execution_passed: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class EvidenceEntry:
    """A single piece of evidence supporting a claim.

    Attributes:
        claim: The claim this evidence supports.
        evidence_type: One of source_code, test, benchmark, runtime_trace, metric.
        evidence_path: Absolute path to the evidence file on disk.
        evidence_hash: SHA-256 digest of the file contents.
        verified: Whether the hash has been re-computed and matches.
        verified_at: ISO-8601 timestamp of the last verification.
    """

    claim: str
    evidence_type: str  # source_code, test, benchmark, runtime_trace, metric
    evidence_path: str
    evidence_hash: str
    verified: bool = False
    verified_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _compute_file_hash(path: str) -> str:
    """Compute the SHA-256 hex digest of a file, reading in 64 KiB chunks."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except (FileNotFoundError, PermissionError, OSError):
        return None


def _now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(timezone.utc).isoformat()


class EvidenceLedger:
    """Manages a mapping from claims to lists of evidence entries.

    Supports registration of claims, addition of evidence files, hash-based
    verification, and serialization to/from JSON.
    """

    def __init__(self) -> None:
        self.claims: dict[str, ClaimEntry] = {}
        self.evidence: dict[str, list[EvidenceEntry]] = {}

    def register_claim(
        self, claim: str, feature: str, claim_type: str, confidence: str
    ) -> ClaimEntry:
        """Register a new claim in the ledger. Returns the created ClaimEntry."""
        # LA-564: claims keyed by text alone overwrite each other -- the
        # "Encrypted execution" text serves both the encrypted-execution
        # stage and the FHE-VM feature with different meanings, and the
        # later registration silently replaced the earlier, merging
        # evidence across distinct features.  A collision with a
        # DIFFERENT feature now yields a disambiguated key; both claims
        # survive with separate evidence streams.
        key = claim
        if claim in self.claims and self.claims[claim].feature != feature:
            key = f"{claim} [{feature}]"
            suffix = 2
            while key in self.claims and self.claims[key].feature != feature:
                key = f"{claim} [{feature}#{suffix}]"
                suffix += 1
        if key in self.claims:
            return self.claims[key]
        entry = ClaimEntry(
            claim=claim,
            feature=feature,
            claim_type=claim_type,
            confidence=confidence,
        )
        self.claims[key] = entry
        if key not in self.evidence:
            self.evidence[key] = []
        return entry

    def resolve_key(self, claim: str, feature: str) -> str:
        """LA-564: the canonical key under which (claim, feature) lives,
        accounting for collision disambiguation."""
        if claim in self.claims and self.claims[claim].feature == feature:
            return claim
        candidate = f"{claim} [{feature}]"
        if candidate in self.claims:
            return candidate
        suffix = 2
        while f"{claim} [{feature}#{suffix}]" in self.claims:
            candidate = f"{claim} [{feature}#{suffix}]"
            if self.claims[candidate].feature == feature:
                return candidate
            suffix += 1
        return claim

    def add_evidence(self, claim: str, evidence_type: str, path: str) -> EvidenceEntry | None:
        """Add an evidence file for an already-registered claim.

        Returns None if the claim is unknown or the file does not exist.

        LA-567: repeated collection or overlapping mappings must not
        inflate evidence counts.  The same (claim, evidence_type, path)
        tuple is ONE piece of evidence no matter how many times a
        collector registers it: re-adding it updates the stored hash in
        place (invalidating prior verification if the file changed)
        instead of appending a duplicate that inflates counts, type
        distributions, and verification percentages without adding any
        independent support.  The same file under a DIFFERENT
        evidence_type is legitimately distinct: e.g. a test file that is
        also scanned as source backing.
        """
        if claim not in self.claims:
            import logging as _lg
            _lg.warning(f"Cannot add evidence: unknown claim '{claim}'")
            return None
        if not os.path.isfile(path):
            import logging as _lg
            _lg.warning(f"Cannot add evidence: file not found '{path}'")
            return None
        h = _compute_file_hash(path)
        abs_path = os.path.abspath(path)
        for existing in self.evidence[claim]:
            if existing.evidence_type == evidence_type and existing.evidence_path == abs_path:
                if existing.evidence_hash != h:
                    # content changed under us: update the digest and
                    # invalidate any earlier verification verdict.
                    existing.evidence_hash = h
                    existing.verified = False
                    existing.verified_at = ""
                return existing
        entry = EvidenceEntry(
            claim=claim,
            evidence_type=evidence_type,
            evidence_path=abs_path,
            evidence_hash=h,
        )
        self.evidence[claim].append(entry)
        return entry

    def record_execution(self, claim: str, passed: bool, details: str = "") -> bool:
        """Record a real execution outcome for a claim.

        LA-559: the only honest upgrade path from file-existence evidence
        to measured confidence -- the test/benchmark actually ran and
        produced a pass/fail result.
        """
        if claim not in self.claims:
            return False
        entry = self.claims[claim]
        entry.evidence_basis = "execution"
        entry.execution_passed = bool(passed)
        if passed:
            entry.confidence = "measured"
        else:
            # a real FAILURE is stronger evidence than any pass: the
            # claim is refuted, and confidence must not flatter it.
            entry.confidence = "refuted"
        return True

    def verify_evidence(self, claim: str) -> list[EvidenceEntry]:
        """Re-hash evidence files and set the verified flag.

        LA-565: this is an INTEGRITY check only -- it proves the local
        file is unchanged since registration.  It does not execute tests,
        validate signatures or provenance, compare trusted references, or
        establish that the evidence supports the claim.  The `verified`
        flag and every downstream coverage number mean exactly that:
        post-registration immutability, nothing more.
        """
        if claim not in self.evidence:
            return []
        results: list[EvidenceEntry] = []
        for ev in self.evidence[claim]:
            current_hash = _compute_file_hash(ev.evidence_path)
            if current_hash is None:
                ev.verified = False
            else:
                ev.verified = current_hash == ev.evidence_hash
                ev.verified_at = _now_iso() if ev.verified else ""
            results.append(ev)
        return results

    def evidence_validation_executed(self) -> bool:
        """Whether ANY execution-based validation backs this ledger.

        LA-565: honestly False for hash-only verification.  Consumers
        must not present verified-fraction numbers as evidence validity.
        """
        return False

    def verify_all(self) -> dict[str, list[EvidenceEntry]]:
        """Re-hash all evidence files across every registered claim."""
        results: dict[str, list[EvidenceEntry]] = {}
        for claim in list(self.claims.keys()):
            results[claim] = self.verify_evidence(claim)
        return results

    def get_unverified_claims(self) -> list[str]:
        """Return claim texts whose evidence is not verified.

        LA-1506: registered evidence is not verified evidence.  A claim
        leaves this list only when it carries genuinely verified support:
        at least one hash-verified evidence entry, or an execution-passed
        basis recorded by ``record_execution``.  Claims with no evidence,
        never-verified evidence, or failed verification all remain here.
        """
        unverified: list[str] = []
        for claim, centry in self.claims.items():
            if (getattr(centry, "evidence_basis", None) == "execution"
                    and getattr(centry, "execution_passed", None) is True):
                continue
            entries = self.evidence.get(claim, [])
            if any(getattr(ev, "verified", False) for ev in entries):
                continue
            unverified.append(claim)
        return unverified

    def get_claims_without_runtime(self) -> list[str]:
        """Return claim texts that lack a runtime_trace evidence entry."""
        missing: list[str] = []
        for claim in self.claims:
            ev_list = self.evidence.get(claim, [])
            if not any(ev.evidence_type == "runtime_trace" for ev in ev_list):
                missing.append(claim)
        return missing

    def to_dict(self) -> dict[str, Any]:
        return {
            "claims": {k: v.to_dict() for k, v in self.claims.items()},
            "evidence": {
                k: [e.to_dict() for e in v] for k, v in self.evidence.items()
            },
            "unverified_claims": self.get_unverified_claims(),
            "claims_without_runtime": self.get_claims_without_runtime(),
        }

    def to_json(self, path: str) -> None:
        """Write the ledger as pretty-printed JSON to the given path."""
        with open(path, "w") as f:
            json.dump(self.to_dict(), f, indent=2)

    def from_build_artifacts(self, build_dir: str) -> EvidenceLedger:
        """Build a ledger scoped to what the build directory evidences.

        LA-563/LA-560: the pre-fix never read build_dir at all -- it
        registered a fixed list of claims against hard-coded repository
        paths regardless of what was built, enabled, or executed, so a
        minimal build inherited claims and evidence for features that
        never ran.  The ledger is now honestly build-scoped: claims
        register only where the build directory contains supporting
        artifacts.  A sparse build yields a sparse ledger.
        """
        ledger = EvidenceLedger()

        if not build_dir or not os.path.isdir(build_dir):
            return ledger

        # Canonical claim metadata keyed by stage-artifact stem.  These
        # tables canonicalize WHAT claim a stage artifact supports; they
        # cannot create claims without the artifact's presence.
        stage_claim_map: dict[str, tuple[str, str, str]] = {
            "fhe_vm": ("Encrypted execution", "FHE-VM", "security"),
            "rop": ("ROP chain integrity", "rop", "security"),
            "cpu_port": ("CPU port entanglement", "cpu_port", "security"),
            "exposure": ("Plaintext exposure minimization", "exposure", "security"),
            "coverage": ("Coverage analysis completeness", "coverage", "coverage"),
            "proof_coverage": ("Proof coverage completeness", "proof_coverage", "coverage"),
            "security_gates": ("Security regression gate thresholds", "security_gates", "security"),
            "redteam": ("Red team attack surface coverage", "redteam", "coverage"),
            "attack_replay": ("Attack replay fidelity", "attack_replay", "correctness"),
            "synthesis": ("Protection synthesis correctness", "synthesis", "correctness"),
        }

        try:
            artifacts = sorted(os.listdir(build_dir))
        except OSError:
            return ledger

        for fname in artifacts:
            if not fname.endswith(".json"):
                continue
            fpath = os.path.join(build_dir, fname)
            if not os.path.isfile(fpath):
                continue
            stem = fname[:-5]  # strip .json
            for suffix in ("_result", "_manifest", "_report"):
                if stem.endswith(suffix):
                    stem = stem[: -len(suffix)]
                    break
            # exact then prefix matching against canonical stages
            matched = stage_claim_map.get(stem)
            if matched is None:
                for key in stage_claim_map:
                    if stem.startswith(key):
                        matched = stage_claim_map[key]
                        break
            if matched is None:
                continue
            claim, feature, claim_type = matched
            # LA-559: artifact presence is not execution measurement --
            # honestly estimated until record_execution upgrades it.
            ledger.register_claim(claim, feature, claim_type, "estimated")
            key = ledger.resolve_key(claim, feature)
            ledger.add_evidence(key, "build_artifact", fpath)

        return ledger


def build_evidence_ledger(build_dir: str) -> EvidenceLedger:
    """Convenience: create an empty EvidenceLedger and populate it from build artefacts."""
    ledger = EvidenceLedger()
    return ledger.from_build_artifacts(build_dir)


def verify_evidence(ledger: EvidenceLedger, claim: str | None = None) -> dict[str, list[EvidenceEntry]]:
    """Verify evidence for a specific claim (if given) or for all claims.

    Returns a dict mapping claim texts to their (now-verified) evidence lists.
    """
    if claim is not None:
        return {claim: ledger.verify_evidence(claim)}
    return ledger.verify_all()


def generate_evidence_report(ledger: EvidenceLedger) -> dict[str, Any]:
    """Produce a summary report of the ledger: claim counts, evidence counts, verification stats."""
    total_claims = len(ledger.claims)
    unverified = ledger.get_unverified_claims()
    no_runtime = ledger.get_claims_without_runtime()

    total_evidence = sum(len(v) for v in ledger.evidence.values())

    evidence_by_type: dict[str, int] = {}
    for ev_list in ledger.evidence.values():
        for ev in ev_list:
            evidence_by_type[ev.evidence_type] = evidence_by_type.get(ev.evidence_type, 0) + 1

    verified_count = 0
    for ev_list in ledger.evidence.values():
        for ev in ev_list:
            if ev.verified:
                verified_count += 1

    return {
        "total_claims": total_claims,
        "total_evidence": total_evidence,
        "verified_evidence": verified_count,
        "unverified_claims": unverified,
        "claims_without_runtime_evidence": no_runtime,
        "evidence_by_type": evidence_by_type,
        # LA-565: this fraction is post-registration file immutability,
        # NOT evidence validity -- renamed honestly, with the validity
        # answer (no execution-based validation exists) stated alongside
        "integrity_verified_pct": round((verified_count / max(total_evidence, 1)) * 100, 2),
        "evidence_validation_executed": False,
        "coverage_pct": round((verified_count / max(total_evidence, 1)) * 100, 2),
        "claim_coverage_pct": round(
            ((total_claims - len(unverified)) / max(total_claims, 1)) * 100, 2
        ),
        "generated_at": _now_iso(),
    }
