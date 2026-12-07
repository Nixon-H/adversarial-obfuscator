"""
knowledge_base/database.py

Purpose:
Builds a security knowledge base by scanning six knowledge sources:
assumptions (scripts/assumptions/), failure patterns (tests/), fix history
(git log), attack discoveries (attack_report.md), verification history
(build/ reports), and regression data (regression_report.md).

Architectural Role:
Central repository for all security-relevant knowledge discovered during
meta-assurance. Consumed by the self-critique engine (F200) and the release
confidence scorer (F197).

Security Relevance:
A comprehensive knowledge base enables evidence-based security assessments.
Missing categories indicate knowledge gaps that could lead to blind spots.
"""
from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import subprocess
import time
from dataclasses import dataclass, field, asdict
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@dataclass
class KnowledgeEntry:
    """
    KnowledgeEntry

    Purpose:
    Stores a single piece of security knowledge — an assumption, failure
    pattern, fix record, attack discovery, verification report, or regression
    result.

    Lifecycle:
    Created by the various scan_* methods; aggregated in to_dict().
    """
    entry_id: str
    category: str
    title: str
    description: str
    source: str
    timestamp: str
    tags: list[str] = field(default_factory=list)
    # LA-643: every entry must declare what its knowledge claim rests on.
    # Keyword presence in a file is not a failure pattern; a JSON file
    # that parses is not verification knowledge; a declared assumption is
    # not a validated one.  Values: declared_unvalidated / commit_record /
    # report_content / tested_failure_modes / unvalidated_extraction.
    evidence_basis: str = "unvalidated_extraction"
    evidence: list[str] = field(default_factory=list)
    # LA-645: evidence time (artifact mtime) vs scan time (`timestamp`).
    # scan recurrence is not knowledge freshness; consumers must use
    # evidence_time to detect stale artifacts.  None when the source
    # has no filesystem evidence time.
    evidence_time: str | None = None
    # LA-646: structured per-source facts needed for downstream reasoning.
    # `evidence` remains the human/audit string projection; this additive
    # field preserves exact commit hashes, classifications, paths, and
    # regression-pin verification states without string scraping.
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_FIX_KIND_KEYWORDS: dict[str, tuple[str, ...]] = {
    # Ordered, transparent lexical labels.  They classify the recorded fix
    # evidence; they are not a claim that the commit was independently
    # re-reviewed or that the label is a formal root-cause taxonomy.
    "security_vulnerability": (
        "vulnerability", "vulnerable", "exploit", "attack", "attacker",
        "bypass", "tamper", "secret", "plaintext", "credential", "key leak",
        "authentication", "authorization", "privilege", "injection",
        "integrity", "cryptographic", "crypto", "security",
    ),
    "correctness": (
        "incorrect", "wrong", "off-by-one", "crash", "broken", "corrupt",
        "malformed", "invalid", "error", "exception", "failure", "regression",
        "misclassif", "false positive", "false negative",
    ),
    "platform_capability": (
        "linux", "procfs", "platform", "windows", "darwin", "macos",
        "kernel", "capability", "unsupported", "gpu", "backend", "ptrace",
    ),
    "performance_scaling": (
        "performance", "scaling", "quadratic", "complexity", "slow",
        "timeout", "memory usage", "duplicate scan", "single-pass",
    ),
    "state_lifecycle": (
        "stale", "duplicate", "deduplicat", "fresh", "state", "lifecycle",
        "leak", "race", "accumulat", "scope",
    ),
    "memory_safety": (
        "memory", "mprotect", "buffer", "overflow", "underflow", "guard",
        "isolation", "page-span", "allocation",
    ),
    "assurance_analysis": (
        "detection", "detector", "tautology", "invariant", "reviewer",
        "validation", "verifier", "proof", "metric", "scoring", "reachability",
        "classifier", "scan", "analysis",
    ),
    "interface_integration": (
        "binding", "boundary", "integration", "wiring", "invertible",
        "transform", "schema", "api", "caller", "interface", "facade",
    ),
    "documentation_evidence": (
        "document", "documentation", "docstring", "evidence", "provenance",
        "report", "audit trail", "citation",
    ),
}


def _evidence_timestamp(fpath):
    """LA-645: evidence time for a scanned artifact -- the artifact's own
    modification time where the filesystem provides one, else None."""
    try:
        mtime = os.path.getmtime(fpath)
        return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(mtime))
    except (OSError, TypeError):
        return None


def _stable_entry_id(category: str, *identity_parts: object) -> str:
    """Derive a deterministic entry ID from the knowledge item's identity.

    Scan order and repetition must not define identity.  The digest input uses
    source-specific natural keys (for example a commit hash or report plus
    feature ID), never timestamps or mutable descriptions.
    """
    category_codes = {
        "assumption": "ASSUME",
        "failure_pattern": "FAIL",
        "fix": "FIX",
        "attack_discovery": "ATTACK",
        "verification_history": "VERIFY",
        "regression": "REGRESS",
    }
    code = category_codes.get(
        category,
        re.sub(r"[^A-Z0-9]", "", category.upper())[:12] or "ENTRY",
    )
    canonical = "\x1f".join([category] + [str(part) for part in identity_parts])
    digest = hashlib.sha256(canonical.encode("utf-8", "surrogatepass")).hexdigest()[:16]
    return f"KB-{code}-{digest}"


def _dedupe_ordered(items: list[str]) -> list[str]:
    """Return items without duplicates while preserving first occurrence."""
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        if item and item not in seen:
            seen.add(item)
            out.append(item)
    return out


def _classify_fix_record(subject: str, body: str, files: list[str]) -> list[str]:
    """Classify a fix commit with transparent keyword/path heuristics.

    The result deliberately carries a heuristic basis in metadata.  It makes
    the recorded commit actionable without pretending that lexical labels are
    independent semantic adjudication of the commit.
    """
    text = (subject + "\n" + body).lower()
    labels: list[str] = []
    for label, keywords in _FIX_KIND_KEYWORDS.items():
        if any(keyword in text for keyword in keywords):
            labels.append(label)

    non_audit_files = [p for p in files if not p.startswith("audit/")]
    if non_audit_files and all(
        p.startswith(("tests/", "scripts/verify/", "scripts/self_check/"))
        or "/test" in p
        for p in non_audit_files
    ):
        labels.append("test_infrastructure")
    if not labels:
        # A commit selected by the fix miner is at least a recorded corrective
        # change.  Use the broad correctness label rather than pretending the
        # heuristic extracted a more specific root-cause class.
        labels.append("correctness")
    return _dedupe_ordered(labels)


def _components_from_paths(files: list[str]) -> list[str]:
    """Derive stable component names from changed repo-relative paths."""
    components: list[str] = []
    for path in files:
        normalized = path.strip().replace("\\", "/")
        if not normalized or normalized.startswith("audit/"):
            # Audit ledgers document the fix; they are bookkeeping evidence,
            # not a product component affected by the defect.
            continue
        no_suffix = re.sub(r"\.(?:py|rs|sh|md|json|ya?ml|toml)$", "", normalized)
        if no_suffix.startswith("scripts/"):
            components.append(no_suffix[len("scripts/"):])
        elif no_suffix.startswith("tests/"):
            stem = no_suffix[len("tests/"):]
            stem = re.sub(r"^(test(?:_linefix)?_)", "", stem)
            components.append("tested:" + stem)
        else:
            components.append(no_suffix)
    return _dedupe_ordered(components)


_FEATURE_MATCHER_CACHE: tuple[re.Pattern[str] | None, dict[str, str]] | None = None


def _feature_matcher() -> tuple[re.Pattern[str] | None, dict[str, str]]:
    """Compile the registry feature alternation once per process."""
    global _FEATURE_MATCHER_CACHE
    if _FEATURE_MATCHER_CACHE is not None:
        return _FEATURE_MATCHER_CACHE
    try:
        from scripts.knowledge_graph.feature_registry import FEATURE_NAMES
    except ImportError:
        _FEATURE_MATCHER_CACHE = (None, {})
        return _FEATURE_MATCHER_CACHE

    variant_to_feature: dict[str, str] = {}
    for feature_id, feature_name in FEATURE_NAMES.items():
        variants = {
            feature_id.lower(),
            feature_id.lower().replace("_", "-"),
            feature_id.lower().replace("_", " "),
            str(feature_name).lower(),
        }
        for variant in variants:
            if variant:
                variant_to_feature.setdefault(variant, feature_id)
    alternatives = sorted(variant_to_feature, key=len, reverse=True)
    if not alternatives:
        _FEATURE_MATCHER_CACHE = (None, {})
        return _FEATURE_MATCHER_CACHE
    pattern = re.compile(
        r"(?<![A-Za-z0-9_])("
        + "|".join(re.escape(v) for v in alternatives)
        + r")(?![A-Za-z0-9_])"
    )
    _FEATURE_MATCHER_CACHE = (pattern, variant_to_feature)
    return _FEATURE_MATCHER_CACHE


def _registry_feature_matches(text: str) -> list[str]:
    """Match known registry feature IDs/names mentioned in fix evidence.

    The registry is optional enrichment: repositories or isolated unit-test
    fixtures that cannot import it still receive exact path/audit links.  One
    combined literal alternation keeps comprehensive history scans linear in
    commit text rather than re-searching every feature independently.
    """
    pattern, variant_to_feature = _feature_matcher()
    if pattern is None:
        return []
    haystack = text.lower()
    return sorted({
        variant_to_feature[match.group(1)]
        for match in pattern.finditer(haystack)
    })


def _link_fix_record(subject: str, body: str, files: list[str]) -> dict[str, Any]:
    """Extract explicit audit/feature links and path-derived components."""
    text = subject + "\n" + body + "\n" + "\n".join(files)
    audit_ids = sorted(set(re.findall(r"\bLA-\d+\b", text)))
    explicit_feature_refs = sorted(set(re.findall(r"\bF\d{1,4}\b", text)))
    registry_ids = _registry_feature_matches(text)
    components = _components_from_paths(files)
    if audit_ids or explicit_feature_refs or registry_ids:
        basis = "explicit_identifier_or_registry_text_match"
    else:
        basis = "path_derived_component_only"
    return {
        "audit_finding_ids": audit_ids,
        "explicit_feature_references": explicit_feature_refs,
        "registry_feature_ids": registry_ids,
        "affected_components": components,
        "linkage_basis": basis,
    }


def _parse_git_log_name_only(output: str) -> list[dict[str, Any]]:
    """Parse NUL/record-separated `git log --name-only` output.

    Format contract (with `-z`):
    `%x1e%H%x00%aI%x00%an%x00%s%x00%b%x00` followed by NUL-separated
    file names.  Commit subjects/bodies cannot contain NUL in practice, so
    this avoids newline ambiguity in multi-line commit messages and file
    names.  Malformed fragments are skipped rather than silently merged into
    a neighbouring commit.
    """
    records: list[dict[str, Any]] = []
    for raw_record in output.split("\x1e"):
        raw_record = raw_record.strip("\x00")
        if not raw_record.strip():
            continue
        parts = raw_record.split("\x00", 4)
        if len(parts) != 5:
            continue
        commit_hash, author_date, author, subject, rest = parts
        body, separator, files_blob = rest.partition("\x00")
        if not separator:
            files_blob = ""
        files: list[str] = []
        for token in files_blob.split("\x00"):
            clean = token.strip("\x00\r\n").strip()
            if clean:
                files.append(clean)
        records.append({
            "commit_hash": commit_hash.strip(),
            "author_date": author_date.strip(),
            "author": author.strip(),
            "subject": subject.strip(),
            "body": body.strip(),
            "files": files,
        })
    return records


class SecurityKnowledgeBase:
    """
    SecurityKnowledgeBase

    Purpose:
    Scans six knowledge sources and consolidates findings into a structured,
    queryable knowledge base.

    Lifecycle:
    Created on demand; build() runs all scans; to_dict() returns results.
    """
    def __init__(self, root: str = "", *, fix_commit_limit: int | None = None) -> None:
        if fix_commit_limit is not None:
            if isinstance(fix_commit_limit, bool) or not isinstance(fix_commit_limit, int):
                raise TypeError("fix_commit_limit must be a positive integer or None")
            if fix_commit_limit < 1:
                raise ValueError("fix_commit_limit must be a positive integer or None")
        self.root = root or _ROOT
        self.entries: list[KnowledgeEntry] = []
        # None means comprehensive history.  A positive integer is an explicit
        # caller-selected recency window, not the previous hidden -50 cap.
        self._fix_commit_limit = fix_commit_limit

    def _add_entry(self, entry: KnowledgeEntry) -> None:
        """Add or replace an entry by stable identity, preserving order.

        Re-scanning a source updates the existing knowledge item instead of
        appending a duplicate.  Fresh-build stale-source removal is handled by
        build(), while this method makes individual scan methods idempotent.
        """
        for index, existing in enumerate(self.entries):
            if existing.entry_id == entry.entry_id:
                self.entries[index] = entry
                return
        self.entries.append(entry)

    def scan_assumptions(self) -> None:
        """
        scan_assumptions

        Purpose:
        Scans scripts/assumptions/ for Assumption() declarations and adds
        them as knowledge entries.

        Inputs:
        None

        Outputs:
        None (appends to self.entries)
        """
        assumptions_dir = os.path.join(self.root, "scripts", "assumptions")
        if not os.path.isdir(assumptions_dir):
            return
        for root_dir, dirs, files in os.walk(assumptions_dir):
            dirs.sort()
            for fname in sorted(files):
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(root_dir, fname)
                try:
                    with open(fpath, "r") as f:
                        content = f.read()
                except OSError:
                    continue
                matches = re.findall(
                    r'Assumption\("([^"]+)",\s*"([^"]+)"', content
                )
                for feature, assumption in matches:
                    self._add_entry(
                        KnowledgeEntry(
                            entry_id=_stable_entry_id(
                                "assumption", os.path.relpath(fpath, self.root), feature, assumption
                            ),
                            category="assumption",
                            title=f"Assumption: {feature} needs {assumption}",
                            description=f"Feature {feature} requires {assumption}",
                            source=os.path.relpath(fpath, self.root),
                            timestamp=time.strftime(
                                "%Y-%m-%dT%H:%M:%S", time.gmtime()
                            ),
                            evidence_time=_evidence_timestamp(fpath),
                            tags=[feature, assumption],
                            evidence_basis="declared_unvalidated",
                        )
                    )

    @staticmethod
    def _failure_test_facts(cont: str) -> dict[str, Any]:
        """Count real negative-test constructs in one Python test module.

        Source text is not executed here and must never be represented as an
        observed historical failure.  This AST pass therefore does only one
        honest thing: inventory executable negative-oracle constructs while
        excluding comments, strings, and prose.  The scan entry carries that
        basis explicitly so consumers cannot mistake it for a pytest result.
        """
        try:
            tree = ast.parse(cont)
        except (SyntaxError, ValueError):
            return {"raises_count": 0, "failure_tests": 0, "test_names": []}
        raises_count = 0
        failure_names: list[str] = []

        def _called_name(func):
            if isinstance(func, ast.Name):
                return func.id
            if isinstance(func, ast.Attribute):
                return func.attr
            return ""

        class Visitor(ast.NodeVisitor):
            def visit_Call(self, node):
                nonlocal raises_count
                if _called_name(node.func) in {"raises", "assertRaises"}:
                    raises_count += 1
                self.generic_visit(node)

            def visit_With(self, node):
                nonlocal raises_count
                for item in node.items:
                    if isinstance(item.context_expr, ast.Call) and                             _called_name(item.context_expr.func) == "raises":
                        # pytest.raises(...) as a context manager. The generic
                        # call visitor also sees it; avoid double-counting.
                        raises_count -= 1
                        raises_count += 1
                self.generic_visit(node)

            def visit_FunctionDef(self, node):
                if node.name.startswith("test_") and any(
                    token in node.name.lower()
                    for token in ("fail", "error", "invalid", "reject", "negative", "broken")
                ):
                    failure_names.append(node.name)
                self.generic_visit(node)

        Visitor().visit(tree)
        return {
            "raises_count": raises_count,
            "failure_tests": len(failure_names),
            "test_names": failure_names,
        }

    def scan_failures(self) -> None:
        """
        scan_failures

        Purpose:
        Scans test files for failure/error/exception keywords and adds
        entries for files containing such patterns.

        Inputs:
        None

        Outputs:
        None (appends to self.entries)
        """
        tests_dir = os.path.join(self.root, "tests")
        if not os.path.isdir(tests_dir):
            return
        for root_dir, dirs, files in os.walk(tests_dir):
            dirs.sort()
            for fname in sorted(files):
                if not fname.endswith(".py"):
                    continue
                fpath = os.path.join(root_dir, fname)
                try:
                    with open(fpath, "r") as f:
                        cont = f.read()
                except OSError:
                    continue
                # LA-643/LA-1376: comments and strings are not test intent,
                # and unexecuted test intent is not an observed historical
                # failure.  Parse executable AST constructs and label the
                # epistemic boundary explicitly.
                facts = self._failure_test_facts(cont)
                raises_count = facts["raises_count"]
                failure_tests = facts["failure_tests"]
                if not (raises_count or failure_tests):
                    continue
                self._add_entry(
                    KnowledgeEntry(
                        entry_id=_stable_entry_id(
                            "failure_pattern", os.path.relpath(fpath, self.root)
                        ),
                        category="failure_pattern",
                        title=f"Negative-test intent in {fname} (not executed)",
                        description=(
                            f"{raises_count} exception-assertion blocks, "
                            f"{failure_tests} failure-mode test functions"),
                        source=os.path.relpath(fpath, self.root),
                        timestamp=time.strftime(
                            "%Y-%m-%dT%H:%M:%S", time.gmtime()
                        ),
                        evidence_time=_evidence_timestamp(fpath),
                        tags=["failure", fname.replace(".py", "")],
                        evidence_basis="static_negative_test_intent_not_execution",
                        evidence=list(facts["test_names"]),
                        metadata={"execution_evidence": False, "raises_count": raises_count},
                    )
                )

    def _regression_pin_verification(
        self,
        subject: str,
        body: str,
        files: list[str],
        audit_ids: list[str],
    ) -> dict[str, Any]:
        """Statically verify regression-pin presence and explicit linkage.

        Knowledge-base construction must not execute arbitrary historical
        tests.  Verification here therefore means current-tree existence of
        the test files recorded by the commit and, when the commit names LA
        findings, whether those identifiers are visibly linked in the pin
        file.  The status is explicitly `not_executed` so downstream reasoning
        cannot mistake this for a fresh pytest pass.
        """
        text_pins = re.findall(
            r"tests/[A-Za-z0-9_./-]*test[A-Za-z0-9_./-]*\.py",
            subject + "\n" + body,
        )
        file_pins = [
            p for p in files
            if p.startswith("tests/") and p.endswith(".py") and "test" in os.path.basename(p)
        ]
        pins = _dedupe_ordered(file_pins + text_pins)
        rows: list[dict[str, Any]] = []
        for pin in pins:
            row: dict[str, Any] = {
                "path": pin,
                "present": False,
                "explicitly_linked": False,
                "content_inspected": False,
                "status": "unchecked",
            }
            if os.path.isabs(pin) or pin.startswith("../") or "/../" in pin:
                row["status"] = "invalid_repo_relative_path"
                rows.append(row)
                continue
            full_path = os.path.join(self.root, pin)
            if not os.path.isfile(full_path):
                row["status"] = "missing_in_current_tree"
                rows.append(row)
                continue
            row["present"] = True
            try:
                with open(full_path, encoding="utf-8", errors="replace") as f:
                    content = f.read()
                row["content_inspected"] = True
                row["explicitly_linked"] = bool(
                    audit_ids and any(audit_id in content for audit_id in audit_ids)
                )
                row["status"] = (
                    "present_explicitly_linked_not_executed"
                    if row["explicitly_linked"]
                    else "present_not_executed"
                )
            except OSError as exc:
                row["status"] = "unreadable_in_current_tree"
                row["error"] = str(exc)
            rows.append(row)

        if not rows:
            overall = "no_test_file_evidence_not_executed"
        elif any(row["status"] == "missing_in_current_tree" for row in rows):
            overall = "pin_file_missing"
        elif any(row["status"] == "unreadable_in_current_tree" for row in rows):
            overall = "pin_file_unreadable"
        elif any(row["explicitly_linked"] for row in rows):
            overall = "pin_files_present_and_explicitly_linked_not_executed"
        elif audit_ids:
            overall = "pin_files_present_not_executed_explicit_link_not_found"
        else:
            overall = "pin_files_present_not_executed_no_audit_id_to_link"
        return {
            "overall": overall,
            "scope": "static_pin_presence_and_linkage_only_not_test_execution",
            "pins": rows,
        }

    def scan_fixes(self) -> None:
        """
        scan_fixes

        Purpose:
        Mines fix-related commits as individual actionable knowledge records.
        Each record preserves the exact commit hash/date/message, changed
        files, transparent fix-type labels, audit/feature/component links, and
        current-tree regression-pin evidence.  The pre-fix aggregate count
        discarded all of that actionable structure.

        Inputs:
        None

        Outputs:
        None (appends one entry per mined fix commit)
        """
        try:
            git_cmd = [
                "git",
                "log",
                "-z",
                "-i",
                "--grep=fix",
                "--format=%x1e%H%x00%aI%x00%an%x00%s%x00%b%x00",
                "--name-only",
            ]
            if self._fix_commit_limit is not None:
                git_cmd.insert(2, f"--max-count={self._fix_commit_limit}")
            result = subprocess.run(
                git_cmd,
                capture_output=True,
                text=True, encoding="utf-8", errors="replace",
                cwd=self.root,
                timeout=30,
            )
        except (subprocess.SubprocessError, FileNotFoundError):
            return
        if result.returncode != 0:
            return

        for record in _parse_git_log_name_only(result.stdout):
            commit_hash = record["commit_hash"]
            if not commit_hash:
                continue
            subject = record["subject"]
            body = record["body"]
            files = record["files"]
            labels = _classify_fix_record(subject, body, files)
            links = _link_fix_record(subject, body, files)
            regression = self._regression_pin_verification(
                subject, body, files, links["audit_finding_ids"]
            )
            short_hash = commit_hash[:12]
            evidence = [
                "commit_hash=" + commit_hash,
                "author_date=" + record["author_date"],
                "subject=" + subject,
                "classification_basis=transparent_keyword_path_heuristic",
                "regression_scope=" + regression["scope"],
            ]
            evidence.extend("changed_file=" + path for path in files)
            evidence.extend(
                "regression_pin={path}:{status}".format(**row)
                for row in regression["pins"]
            )
            metadata: dict[str, Any] = {
                "commit_hash": commit_hash,
                "short_hash": short_hash,
                "author": record["author"],
                "author_date": record["author_date"],
                "subject": subject,
                "body": body,
                "files_changed": files,
                "file_count": len(files),
                "fix_kinds": labels,
                "classification_basis": "transparent_keyword_path_heuristic_not_semantic_adjudication",
                "scan_commit_limit": self._fix_commit_limit,
                **links,
                "regression_verification": regression,
            }
            self._add_entry(
                KnowledgeEntry(
                    entry_id=_stable_entry_id("fix", commit_hash),
                    category="fix",
                    title=f"Fix {short_hash}: {subject}",
                    description=(
                        f"Fix kinds: {', '.join(labels)}; "
                        f"files changed: {len(files)}; "
                        f"regression evidence: {regression['overall']}"
                    ),
                    source=f"git commit {commit_hash}",
                    # Fix evidence time is the commit's author time, not the
                    # later scan time.  Scan-time stamping would erase the
                    # temporal ordering needed for remediation reasoning.
                    timestamp=record["author_date"],
                    tags=_dedupe_ordered(
                        ["fix", "git"]
                        + labels
                        + links["audit_finding_ids"]
                        + links["registry_feature_ids"]
                    ),
                    evidence=evidence,
                    evidence_basis="commit_record",
                    metadata=metadata,
                )
            )

    def scan_attack_discoveries(self) -> None:
        """
        scan_attack_discoveries

        Purpose:
        Parses the attack report for feature sections and adds entries for
        each discovered attack.

        Inputs:
        None

        Outputs:
        None (appends to self.entries)
        """
        report_path = os.path.join(self.root, "attack_report.md")
        if not os.path.isfile(report_path):
            return
        with open(report_path, "r") as f:
            content = f.read()
        feature_sections = re.findall(r"##\s+(F\d+):\s+(.+?)\n", content)
        for feature_id, feature_name in feature_sections:
            self._add_entry(
                KnowledgeEntry(
                    entry_id=_stable_entry_id(
                        "attack_discovery", os.path.basename(report_path), feature_id
                    ),
                    category="attack_discovery",
                    title=f"Attack on {feature_id}: {feature_name.strip()}",
                    description=f"Red team assessment identified attacks on {feature_id}",
                    source=os.path.basename(report_path),
                    timestamp=time.strftime(
                        "%Y-%m-%dT%H:%M:%S", time.gmtime()
                    ),
                    evidence_time=_evidence_timestamp(report_path),
                    tags=[feature_id, "attack", "redteam"],
                )
            )

    def scan_verification_history(self) -> None:
        """
        scan_verification_history

        Purpose:
        Scans the build/ directory for verification report JSON files and
        adds entries for each found report.

        Inputs:
        None

        Outputs:
        None (appends to self.entries)
        """
        build_dir = os.path.join(self.root, "build")
        if not os.path.isdir(build_dir):
            return
        report_files = [
            "proof_coverage_report.json",
            "proof_soundness_report.json",
            "evidence_report.json",
            "security_gate_report.json",
            "confidence_interval_report.json",
        ]
        for rf in report_files:
            rpath = os.path.join(build_dir, rf)
            if not os.path.isfile(rpath):
                continue
            try:
                with open(rpath) as f:
                    data = json.load(f)
            except (OSError, json.JSONDecodeError):
                continue
            # LA-643: parsing as JSON is not knowledge.  Extract what the
            # report actually CONCLUDES -- verdicts, scores, pass/fail
            # tallies -- so the entry carries the verification content,
            # honestly labeled as report content (the report's own claims,
            # not re-validation).
            verdict_bits = []
            for key in ("passed", "overall_passed", "verdict", "result",
                        "overall_score", "score", "status", "coverage_pct"):
                if isinstance(data, dict) and key in data:
                    verdict_bits.append(f"{key}={data[key]}")
            if isinstance(data, dict):
                for key in ("total", "total_checks", "violations", "failures"):
                    if key in data:
                        verdict_bits.append(f"{key}={data[key]}")
            summary = "; ".join(str(b)[:80] for b in verdict_bits) if verdict_bits else \
                f"report parseable, no verdict fields ({len(data)} top-level keys)"
            self._add_entry(
                KnowledgeEntry(
                    entry_id=_stable_entry_id("verification_history", rf),
                    category="verification_history",
                    title=f"Verification report: {rf}",
                    description=summary,
                    source=rf,
                    timestamp=time.strftime(
                        "%Y-%m-%dT%H:%M:%S", time.gmtime()
                    ),
                    evidence_time=_evidence_timestamp(rpath),
                    tags=["verification", rf.replace(".json", "")],
                    evidence_basis="report_content",
                )
            )

    def scan_regressions(self) -> None:
        """
        scan_regressions

        Purpose:
        Parses the regression report for pass/fail counts and adds an entry.

        Inputs:
        None

        Outputs:
        None (appends to self.entries)
        """
        regression_path = os.path.join(self.root, "build", "regression_report.md")
        if not os.path.isfile(regression_path):
            return
        with open(regression_path) as f:
            content = f.read()
        passes = len(re.findall(r"✅ PASS", content))
        fails = len(re.findall(r"❌ FAIL|❌ MISSING", content))
        if passes or fails:
            self._add_entry(
                KnowledgeEntry(
                    entry_id=_stable_entry_id("regression", "build/regression_report.md"),
                    category="regression",
                    title=f"Regression scan: {passes} pass, {fails} fail",
                    description=f"Regression report shows {passes} passing and {fails} failing checks",
                    source="build/regression_report.md",
                    timestamp=time.strftime(
                        "%Y-%m-%dT%H:%M:%S", time.gmtime()
                    ),
                    evidence_time=_evidence_timestamp(regression_path),
                    tags=["regression", "baseline"],
                )
            )

    def build(self) -> None:
        """
        build

        Purpose:
        Runs all six knowledge scans in sequence: assumptions, failures,
        fixes, attack discoveries, verification history, regressions.

        Inputs:
        None

        Outputs:
        None (populates self.entries)
        """
        # A build is a fresh snapshot: repeated builds must neither duplicate
        # retained entries nor preserve entries whose source disappeared.
        self.entries = []
        self.scan_assumptions()
        self.scan_failures()
        self.scan_fixes()
        self.scan_attack_discoveries()
        self.scan_verification_history()
        self.scan_regressions()

    def by_category(self) -> dict[str, list[KnowledgeEntry]]:
        """
        by_category

        Purpose:
        Groups knowledge entries by their category.

        Inputs:
        None

        Outputs:
        Dict mapping category -> list of KnowledgeEntry.
        """
        cats: dict[str, list[KnowledgeEntry]] = {}
        for e in self.entries:
            cats.setdefault(e.category, []).append(e)
        return cats

    def knowledge_coverage(self) -> dict[str, Any]:
        """
        knowledge_coverage

        Purpose:
        Computes what percentage of expected knowledge categories have at
        least one entry.

        Inputs:
        None

        Outputs:
        Dict with covered_categories, total_categories, coverage_pct.
        """
        cats = self.by_category()
        expected_categories = [
            "assumption",
            "failure_pattern",
            "fix",
            "attack_discovery",
            "verification_history",
            "regression",
        ]
        covered = sum(1 for c in expected_categories if c in cats)
        # LA-644: the pre-fix scored each category as fully covered once
        # it had ANY entry -- one keyword match per category produced a
        # 100% "knowledge coverage" reading.  Coverage now carries
        # per-category depth (entry counts) and a depth-weighted score:
        # a category with a single shallow entry contributes a fraction
        # of its weight, scaling toward full weight at the depth
        # reference.  The measurement basis is declared machine-readably
        # because even depth-weighting is a proxy, not verified
        # completeness.
        depth_reference = 5  # entries per category for full weight
        depth = {c: len(cats.get(c, [])) for c in expected_categories}
        weighted = sum(min(depth[c] / depth_reference, 1.0)
                       for c in expected_categories)
        return {
            "covered_categories": covered,
            "total_categories": len(expected_categories),
            "coverage_pct": round(covered / len(expected_categories) * 100, 1),
            "category_depth": depth,
            "depth_weighted_pct": round(
                weighted / len(expected_categories) * 100, 1),
            "depth_reference": depth_reference,
            "measurement_basis": (
                "category-presence pct is shallow (LA-644): use "
                "depth_weighted_pct for depth-aware evidence; neither "
                "verifies entry quality, staleness, or completeness"),
        }

    def to_dict(self) -> dict[str, Any]:
        """
        to_dict

        Purpose:
        Serializes the full knowledge base to a plain dict.

        Inputs:
        None

        Outputs:
        Dict with entries, total_entries, by_category, knowledge_coverage.
        """
        return {
            "entries": [e.to_dict() for e in self.entries],
            "total_entries": len(self.entries),
            "by_category": {
                k: len(v) for k, v in self.by_category().items()
            },
            "knowledge_coverage": self.knowledge_coverage(),
        }


def build_knowledge_base(root: str = "") -> dict:
    """
    build_knowledge_base

    Purpose:
    Convenience function that creates a SecurityKnowledgeBase and runs
    the full build pipeline.

    Inputs:
    root — optional root directory override

    Outputs:
    Dict with entries, total_entries, by_category, knowledge_coverage.

    Security:
    Module entry point for F199.
    """
    kb = SecurityKnowledgeBase(root)
    kb.build()
    return {
        "entries": [e.to_dict() for e in kb.entries],
        "total_entries": len(kb.entries),
        "by_category": {k: len(v) for k, v in kb.by_category().items()},
        "knowledge_coverage": kb.knowledge_coverage(),
    }
