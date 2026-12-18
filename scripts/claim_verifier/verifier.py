"""
claim_verifier/verifier.py — Evidence cross-referencing and scoring for claims (F172)

# TWIN AUDITORS (different scopes, do not merge): scripts/self_check/
# auditor.py (ten-category release gate, F180 — consumes THESE scores) and
# scripts/independent_review/reviewer.py (external artifact cross-check).

Purpose:
    After claims are detected, cross-references each against the filesystem
    for supporting evidence (tests, benchmarks, implementations, proofs,
    documentation), computes a composite claim score, and formats audit reports.

Architectural Role:
    Post-processing layer on top of ClaimDetector. Transforms raw matches into
    evidence-backed scores consumed by the Self-Audit Agent (F180).

Security Relevance:
    Converts claim detection from a binary flag into a graduated score,
    enabling teams to track improvement over time.
"""

from __future__ import annotations

import os
import time  # noqa: F401 (this line binds a name used by an embedded template)
from typing import Dict, List

from .detector import ClaimDetector, ClaimVerificationResult, ClaimMatch


def _has_substantive_assertion(content: str) -> bool:
    """A test file whose every assertion is `assert True`/`assert 1`
    verifies nothing -- it cannot be evidence for a claim (LA-1364).
    Parse and require at least one non-trivial assert."""
    import ast as _ast
    try:
        tree = _ast.parse(content)
    except (SyntaxError, ValueError):
        # unparseable: fall back to the lexical signal
        return "assert" in content
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Assert):
            t = node.test
            if isinstance(t, _ast.Constant) and t.value in (True, 1):
                continue
            return True
        # unittest-style assertions (self.assertEqual(...), etc.) carry
        # real comparison machinery -- they are substantive even though
        # they are not `assert` statements. Bare assertTrue(True) is not.
        if isinstance(node, _ast.Call):
            func = node.func
            name = getattr(func, "attr", None) or getattr(func, "id", None)
            if isinstance(name, str) and name.startswith("assert"):
                if name in ("assertTrue", "assertIs") and node.args:
                    first = node.args[0]
                    if isinstance(first, _ast.Constant) and first.value in (True, 1):
                        continue
                return True
    return False


def _new_evidence() -> Dict[str, bool]:
    return {
        "has_test": False,
        "has_benchmark": False,
        "has_implementation": False,
        "has_proof": False,
        "has_documentation": False,
    }


def _evidence_corpus(scan_root: str) -> list[dict]:
    """Read the bounded evidence corpus once for a batch of claims."""
    _prune = {".git", "build", "__pycache__", "node_modules",
              "re-bench", ".venv", "dist"}
    corpus = []
    for dirpath, dirnames, filenames in os.walk(scan_root):
        # LA-359: same pruning as the detector -- generated multi-GB
        # artifacts are not evidence and made full-tree scans infeasible.
        dirnames[:] = [d for d in dirnames if d not in _prune]
        for fname in filenames:
            fpath = os.path.join(dirpath, fname)
            try:
                if os.path.getsize(fpath) > 200 * 1024:
                    continue
            except OSError:
                continue
            # LA-357: evidence is not Python-only.  Documentation lives in
            # .md/.rst/docs; proofs in certificates, proof artifacts, and
            # solver output -- none of which are .py files.
            is_code = fname.endswith(".py")
            is_doc = (fname.endswith((".md", ".rst", ".txt"))
                      or "README" in fname or "docs" in dirpath.replace(os.sep, "/"))
            if not (is_code or is_doc):
                # proof/certificate artifacts by extension or name
                if not (fname.endswith((".smt2", ".proof", ".cert"))
                        or "proof" in fname.lower() or "certificate" in fname.lower()):
                    continue
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as f:
                    content = f.read()
            except Exception:
                continue
            corpus.append({
                "path": fpath,
                "fname": fname,
                "is_code": is_code,
                "is_doc": is_doc,
                "content": content,
                "low": content.lower(),
                "substantive": None,
            })
    return corpus


def _evidence_from_corpus(match: ClaimMatch, corpus: list[dict]) -> Dict[str, bool]:
    evidence = _new_evidence()
    claim_key = match.claim_text.replace(" ", "_").replace("-", "_")
    # LA-357: a generic key like "secure" matches unrelated filenames, so
    # require a minimum key specificity before filename matching at all;
    # below that, only content references count.
    key_specific = len(claim_key) >= 6
    # LA-357: the file containing the claim is not its own evidence --
    # self-certification.  Exclude it by absolute path.
    claim_file = os.path.abspath(match.file_match) if match.file_match else None
    for entry in corpus:
        fpath = entry["path"]
        fname = entry["fname"]
        if claim_file and os.path.abspath(fpath) == claim_file:
            continue
        is_code = entry["is_code"]
        name_matches = key_specific and ("test_" + claim_key in fname
                                         or claim_key in fname)
        content = entry["content"]
        low = entry["low"]
        # evidence must actually reference the claim -- a matching
        # filename alone is coincidence, not support
        references_claim = (claim_key.lower() in low
                            or match.claim_text.lower() in low)
        if not (name_matches or references_claim):
            continue
        if "assert" in low or "def test" in low or references_claim:
            # LA-1364: a test file counts only when it carries a
            # substantive assertion -- `assert True` verifies nothing.
            if not is_code:
                substantive = True
            else:
                if entry["substantive"] is None:
                    entry["substantive"] = _has_substantive_assertion(content)
                substantive = entry["substantive"]
            evidence["has_test"] = evidence["has_test"] or (
                is_code and "test_" in fname and substantive)
            evidence["has_benchmark"] = evidence["has_benchmark"] or (
                is_code and "bench_" in fname)
            evidence["has_implementation"] = evidence["has_implementation"] or (
                is_code and references_claim
                and "def " in content and "class " in content)
            evidence["has_proof"] = evidence["has_proof"] or (
                "proof" in fname.lower() or "certificate" in fname.lower()
                or fname.endswith((".smt2", ".proof", ".cert"))
                or "z3." in content)
            evidence["has_documentation"] = evidence["has_documentation"] or entry["is_doc"]
    return evidence


def check_evidence(match: ClaimMatch, scan_root: str) -> Dict[str, bool]:
    """Search scan_root for files that could serve as evidence for a given claim match.

    Returns a dict with booleans for has_test, has_benchmark, has_implementation,
    has_proof, and has_documentation.
    """
    return _evidence_from_corpus(match, _evidence_corpus(scan_root))


def check_evidence_batch(matches: List[ClaimMatch], scan_root: str) -> list[Dict[str, bool]]:
    """Evidence results aligned with ``matches`` after one corpus read.

    The self-critique path evaluates hundreds of claims.  Running the full
    bounded tree scan independently for each claim reread and reparsed the
    same test files hundreds of times and dominated maximal builds.
    """
    corpus = _evidence_corpus(scan_root)
    return [_evidence_from_corpus(match, corpus) for match in matches]


def compute_claim_score(matches: List[ClaimMatch],
                        evidence_map: Dict[int, Dict[str, bool]]) -> float:
    """Compute a 0-100 claim score from the match list and per-match evidence map.

    Weighted by severity: critical=1.0, high=0.8, medium=0.5, low=0.3.
    Each evidence type contributes up to its weight (test 0.25, impl 0.30, etc.).
    A penalty of up to 60 points is applied for the number of matches.

    Fail-closed: no matches audited => 0.0 (no evidence, no confidence),
    never a vacuous 100.0 "perfect" score.
    """
    if not matches:
        return 0.0
    total_weight = 0.0
    weighted_score = 0.0
    severity_weights = {"critical": 1.0, "high": 0.8, "medium": 0.5, "low": 0.3}
    for i, m in enumerate(matches):
        w = severity_weights.get(m.severity, 0.5)
        total_weight += w
        ev = evidence_map.get(i, {})
        evidence_score = 0.0
        if ev.get("has_test"):
            evidence_score += 0.25
        if ev.get("has_benchmark"):
            evidence_score += 0.15
        if ev.get("has_implementation"):
            evidence_score += 0.30
        if ev.get("has_proof"):
            evidence_score += 0.20
        if ev.get("has_documentation"):
            evidence_score += 0.10
        # Line audit LA-358: credit must be proportional to EVIDENCE.
        # The old shape `100 - 100*(1-evidence)*w` gave a completely
        # unsupported medium claim 50 points and a low claim 70 points --
        # severity weighting reduced the penalty instead of the credit,
        # so weaker-worded claims looked partially validated with zero
        # evidence.  Now zero evidence is zero credit at every severity;
        # severity still weights the AGGREGATION (a critical claim counts
        # more in the average than a low one), which is the only place
        # severity belongs.
        claim_score = 100.0 * min(evidence_score, 1.0)
        weighted_score += claim_score * w
    base = weighted_score / total_weight if total_weight > 0 else 0.0
    penalty = min(len(matches) * 3.0, 60.0)
    return max(0.0, base - penalty)


def format_report(result: ClaimVerificationResult) -> str:
    """Format a ClaimVerificationResult into a human-readable, monospace audit report string."""
    lines: list[str] = []
    lines.append("=" * 72)
    lines.append("  CLAIM AUDITOR — EVIDENCE-BASED AUDIT REPORT")
    lines.append("=" * 72)
    lines.append(f"  Scan path:  {result.scan_path}")
    lines.append(f"  Timestamp:  {result.timestamp}")
    lines.append(f"  Total claims: {result.total_claims}")
    lines.append(f"  Critical:   {result.critical_count}")
    lines.append(f"  High:       {result.high_count}")
    lines.append(f"  Medium:     {result.medium_count}")
    lines.append(f"  Low:        {result.low_count}")
    lines.append(f"  Supported:  {result.supported_count}")
    lines.append(f"  Unsupported: {result.unsupported_count}")
    lines.append(f"  CLAIM SCORE: {result.score:.1f}/100")
    lines.append("=" * 72)

    if not result.matches:
        lines.append("\n  No claims found — clean bill of health.")
        lines.append("=" * 72)
        return "\n".join(lines)

    for severity, label in [("critical", "CRITICAL"), ("high", "HIGH"),
                             ("medium", "MEDIUM"), ("low", "LOW")]:
        group = [m for m in result.matches if m.severity == severity]
        if not group:
            continue
        lines.append(f"\n  [{label}] — {len(group)} claims")
        lines.append("  " + "-" * 68)
        for m in group:
            relpath = os.path.relpath(m.file_match, result.scan_path) if m.file_match else "?"
            lines.append(f"  [{m.claim_text:24s}] {relpath}:{m.line_number or '?'}")
            lines.append(f"  {'':28s}{m.description}")
            lines.append(f"  {'':28s}Evidence: {m.evidence_hint}")
            lines.append("")

    lines.append("=" * 72)
    lines.append(f"  SCORE: {result.score:.1f}/100 — "
                 f"{'PASS' if result.score >= 50.0 else 'REVIEW RECOMMENDED'}")
    lines.append("=" * 72)
    return "\n".join(lines)


def scan_source(scan_root: str) -> ClaimVerificationResult:
    """Run a full claim audit on a directory: detect claims, cross-reference evidence, compute score."""
    detector = ClaimDetector(scan_root)
    result = detector.scan_all()
    evidence_map: Dict[int, Dict[str, bool]] = {}
    supported = 0
    for i, ev in enumerate(check_evidence_batch(result.matches, scan_root)):
        evidence_map[i] = ev
        if any(ev.values()):
            supported += 1
    result.supported_count = supported
    result.unsupported_count = result.total_claims - supported
    result.evidence_summary = evidence_map
    result.score = compute_claim_score(result.matches, evidence_map)
    return result


def check_file(file_path: str) -> ClaimVerificationResult:
    """Run a claim audit on a single file (or directory if path is a dir).

    Claim detection is scoped to the file itself — not its parent directory.
    (The previous implementation scanned every sibling file, attributing
    their claims to an audit of this one file.) Evidence is still
    cross-referenced across the containing directory tree, since evidence
    for a file's claims legitimately lives in neighboring files.
    """
    if os.path.isdir(file_path):
        return scan_source(file_path)
    detector = ClaimDetector(file_path)
    result = detector.scan_all()
    evidence_root = os.path.dirname(os.path.abspath(file_path))
    evidence_map: Dict[int, Dict[str, bool]] = {}
    supported = 0
    for i, ev in enumerate(check_evidence_batch(result.matches, evidence_root)):
        evidence_map[i] = ev
        if any(ev.values()):
            supported += 1
    result.supported_count = supported
    result.unsupported_count = result.total_claims - supported
    result.evidence_summary = evidence_map
    result.score = compute_claim_score(result.matches, evidence_map)
    return result
