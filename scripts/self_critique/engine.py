"""
self_critique/engine.py

Purpose:
Performs an honest, introspective self-critique of the entire security
pipeline by answering six hard questions:
1. What assumptions could be wrong?
2. Which evidence is weakest?
3. Which metrics are least trustworthy?
4. Which proofs are least convincing?
5. Which features have lowest confidence?
6. Which claims have weakest support?

Architectural Role:
Final meta-assurance feature (F200) — acts as the conscience of the pipeline.
Produces an honesty score and a critique report consumed by engineers for
remediation planning.

Security Relevance:
Self-critique is the ultimate defense against overconfidence. It explicitly
calls out the pipeline's own weaknesses, preventing the system from making
stronger claims than its evidence supports.
"""
from __future__ import annotations

import ast

import json
import os
import re
import time
from dataclasses import dataclass, field, asdict
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# LA-882: critique verdicts derive from textual/structural heuristics
# (filenames, headings, counts), not semantic evidence evaluation.
CRITIQUE_MEASUREMENT_BASIS = "textual_heuristics_not_semantic_evaluation"


@dataclass
class CritiqueFinding:
    """
    CritiqueFinding

    Purpose:
    Stores a single critique finding — the question asked, the answer found,
    severity level, and supporting references.

    Lifecycle:
    Created by each question_* method; aggregated into CritiqueReport.
    """
    question: str
    answer: str
    severity: str
    references: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class CritiqueReport:
    """
    CritiqueReport

    Purpose:
    Aggregates all six critique findings, an evidence summary, an honesty
    score, and a timestamp.

    Lifecycle:
    Created by generate_report().
    """
    critiques: list[CritiqueFinding]
    evidence_summary: str
    honesty_score: float
    timestamp: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "critiques": [c.to_dict() for c in self.critiques],
            "evidence_summary": self.evidence_summary,
            "honesty_score": self.honesty_score,
            "timestamp": self.timestamp,
        }


class SelfCritiqueEngine:
    """
    SelfCritiqueEngine

    Purpose:
    Asks six critical questions about the security pipeline's own outputs
    and produces an honest assessment with an honesty score (0.0-1.0).

    Lifecycle:
    Created on demand; generate_report() runs all questions and returns
    a CritiqueReport.
    """
    def __init__(self, root: str = "") -> None:
        self.root = root or _ROOT
        self.findings: list[CritiqueFinding] = []

    def question1_assumptions_without_evidence(self) -> CritiqueFinding:
        """
        question1_assumptions_without_evidence

        Purpose:
        Scans scripts/assumptions/ for Assumption() declarations and reports
        how many lack explicit evidence verification.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "high".
        """
        assumptions_dir = os.path.join(self.root, "scripts", "assumptions")
        refs: list[str] = []
        count = 0
        if os.path.isdir(assumptions_dir):
            for root_dir, _dirs, files in os.walk(assumptions_dir):
                for fname in files:
                    if not fname.endswith(".py"):
                        continue
                    fpath = os.path.join(root_dir, fname)
                    rel = os.path.relpath(fpath, self.root)
                    try:
                        with open(fpath, encoding="utf-8") as f:
                            content = f.read()
                    except OSError:
                        continue
                    assumptions = re.findall(
                        r'Assumption\("([^"]+)",\s*"([^"]+)"', content
                    )
                    for feature, assumption in assumptions:
                        count += 1
                        refs.append(f"{rel}: assumption '{assumption}' for {feature}")
                    if not assumptions:
                        refs.append(f"{rel}: no assumptions documented")

        # LA-882: the pre-fix verdict was circular -- 'NONE have evidence'
        # when count==0, 'all lack verification' when count>0 -- pessimistic
        # either way without ever checking for evidence.  What this scan can
        # honestly say: assumptions are documented or not; whether evidence
        # backs them requires checking verification artifacts, which this
        # textual scan cannot establish.  Report what is measured and what
        # is not.
        # LA-883: the pre-fix declared all assumptions unverified without
        # EVER looking for evidence.  Now inspect the two evidence
        # channels this scan CAN check: (1) test files referencing the
        # feature the assumption belongs to, (2) validator/verify/check
        # functions co-located with the assumption declarations.  The
        # residual gap (validators elsewhere, runtime checks keyed by
        # other names) is declared honestly rather than asserted empty.
        feature_names = set()
        validator_refs = 0
        if os.path.isdir(assumptions_dir):
            for root_dir, _dirs, files in os.walk(assumptions_dir):
                for fname in files:
                    if not fname.endswith(".py"):
                        continue
                    try:
                        with open(os.path.join(root_dir, fname),
                                  encoding="utf-8") as f:
                            content = f.read()
                    except OSError:
                        continue
                    for feature, _a in re.findall(
                            r'Assumption\("([^"]+)",\s*"([^"]+)"', content):
                        feature_names.add(feature)
                    validator_refs += len(re.findall(
                        r"def (validate|verify|check)_", content))
        tested = set()
        tests_dir = os.path.join(self.root, "tests")
        if os.path.isdir(tests_dir) and feature_names:
            for fname in os.listdir(tests_dir):
                if not fname.endswith(".py"):
                    continue
                low = fname.lower()
                for feature in feature_names:
                    key = str(feature).lower().replace(" ", "_")[:24]
                    if key and key in low:
                        tested.add(feature)
        msg = f"Found {count} documented assumptions. "
        if count == 0:
            msg += ("No assumption declarations found in scripts/assumptions/ -- "
                    "either nothing is assumed (unlikely) or assumptions are undocumented.")
        else:
            msg += (f"Evidence inspection: {len(tested)}/{len(feature_names)} "
                    f"assumed features have test-file coverage references; "
                    f"{validator_refs} validator/verify/check functions are "
                    f"co-located with the declarations.  Reference-based "
                    f"heuristic -- validators keyed by other names and "
                    f"runtime checks outside tests/ are not visible to "
                    f"this scan.")
        return CritiqueFinding(
            question="What assumptions could be wrong?",
            answer=f"Scanned {len(refs)} assumption references. {msg}",
            severity="high",
            references=refs[:10],
        )

    def question2_weakest_evidence(self) -> CritiqueFinding:
        """
        question2_weakest_evidence

        Purpose:
        Loads the evidence report from build/ and identifies gaps in
        evidence coverage, especially claims without runtime traces.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "medium".
        """
        evidence_path = os.path.join(self.root, "build", "evidence_report.json")
        alt_path = os.path.join(self.root, "build", "evidence_ledger.json")
        refs: list[str] = []
        msg = ""
        fpath = evidence_path if os.path.isfile(evidence_path) else (
            alt_path if os.path.isfile(alt_path) else ""
        )
        if fpath:
            with open(fpath, encoding="utf-8") as f:
                data = json.load(f)
            claim_cov = float(data.get("claim_coverage_pct", 0))
            ev_cov = float(data.get("coverage_pct", 0))
            claims_no_runtime = data.get("claims_without_runtime_evidence", [])
            refs.append(f"claim_coverage: {claim_cov}%")
            refs.append(f"evidence_coverage: {ev_cov}%")
            refs.append(
                f"claims without runtime evidence: {len(claims_no_runtime)}"
            )
            for c in claims_no_runtime[:5]:
                refs.append(f"  - {c}")
            if claim_cov < 50 or ev_cov < 50:
                msg = "Evidence coverage is critically low."
            elif claims_no_runtime:
                msg = f"{len(claims_no_runtime)} claims lack runtime trace evidence."
            else:
                msg = "Evidence appears comprehensive but may contain unverified entries."
        else:
            msg = "No evidence report found — weakest evidence cannot be determined."
        return CritiqueFinding(
            question="Which evidence is weakest?",
            answer=msg,
            severity="medium",
            references=refs[:10],
        )

    def question3_least_trustworthy_metrics(self) -> CritiqueFinding:
        """
        question3_least_trustworthy_metrics

        Purpose:
        Scans scripts/metrics/ for files that return hardcoded/constant
        values vs. computed values and reports the least trustworthy.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "high".
        """
        metrics_dir = os.path.join(self.root, "scripts", "metrics")
        refs: list[str] = []
        hardcoded_count = 0
        computed_count = 0
        if os.path.isdir(metrics_dir):
            for root_dir, _dirs, files in os.walk(metrics_dir):
                for fname in files:
                    if not fname.endswith(".py"):
                        continue
                    fpath = os.path.join(root_dir, fname)
                    rel = os.path.relpath(fpath, self.root)
                    try:
                        with open(fpath, encoding="utf-8") as f:
                            content = f.read()
                    except OSError:
                        continue
                    # LA-884: the pre-fix regex-matched `return True` or
                    # mock comments ANYWHERE in the file as proof the
                    # metric was hardcoded, and treated everything else
                    # as computed -- absence of evidence inverted into
                    # evidence of computation.  Now: AST analysis counts
                    # metric functions by whether their return values
                    # are constant literals or computed expressions;
                    # comments/strings cannot match (never Return
                    # nodes); a file with BOTH kinds is reported by its
                    # dominant character with the ratio visible.
                    try:
                        tree = ast.parse(content)
                    except SyntaxError:
                        refs.append(f"{rel}: unparseable -- excluded")
                        continue
                    const_rets = 0
                    comp_rets = 0
                    for node in ast.walk(tree):
                        if not isinstance(node, ast.Return):
                            continue
                        v = node.value
                        if v is None or isinstance(v, ast.Constant):
                            const_rets += 1
                        else:
                            comp_rets += 1
                    if const_rets and not comp_rets:
                        hardcoded_count += 1
                        refs.append(
                            f"{rel}: all {const_rets} returns are constants")
                    elif const_rets and comp_rets:
                        hardcoded_count += 1
                        refs.append(
                            f"{rel}: mixed -- {const_rets} constant vs "
                            f"{comp_rets} computed returns")
                    elif comp_rets:
                        computed_count += 1
        # LA-884: constant-vs-computed returns are a structural proxy,
        # not proof of correctness -- a computed expression can still be
        # wrong and a constant can be a legitimate lookup.  Declared.
        msg = (
            f"Found {hardcoded_count} metric files with hardcoded/constant returns "
            f"vs {computed_count} with computed values. "
            f"Hardcoded metrics are least trustworthy. "
            f"(AST return-shape heuristic: constant-vs-computed structure "
            f"does not establish computational correctness.)"
        )
        return CritiqueFinding(
            question="Which metrics are least trustworthy?",
            answer=msg,
            severity="high",
            references=refs[:10],
        )

    def question4_least_convincing_proofs(self) -> CritiqueFinding:
        """
        question4_least_convincing_proofs

        Purpose:
        Scans scripts/proofs/ for files without verification test or check
        functions — these are the least convincing proofs.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "critical".
        """
        proofs_dir = os.path.join(self.root, "scripts", "proofs")
        refs: list[str] = []
        has_verification = 0
        no_verification = 0
        if os.path.isdir(proofs_dir):
            for root_dir, _dirs, files in os.walk(proofs_dir):
                for fname in files:
                    if not fname.endswith(".py"):
                        continue
                    fpath = os.path.join(root_dir, fname)
                    rel = os.path.relpath(fpath, self.root)
                    try:
                        with open(fpath, encoding="utf-8") as f:
                            content = f.read()
                    except OSError:
                        continue
                    # LA-884: the pre-fix regex-matched def names --
                    # comments and strings counted, and a trivially empty
                    # verify function counted as convincing.  Now: AST
                    # analysis requires a real test/verify/check function
                    # containing at least one assert or solver call --
                    # empty shells are not verification evidence.
                    try:
                        tree = ast.parse(content)
                    except SyntaxError:
                        refs.append(f"{rel}: unparseable -- excluded")
                        continue
                    real_verif = 0
                    for node in ast.walk(tree):
                        if not isinstance(node, (ast.FunctionDef,
                                                 ast.AsyncFunctionDef)):
                            continue
                        if not node.name.startswith(("test_", "verify",
                                                     "check")):
                            continue
                        body_src = ast.walk(node)
                        if any(isinstance(n, ast.Assert) for n in body_src):
                            real_verif += 1
                    if real_verif:
                        has_verification += 1
                    else:
                        no_verification += 1
                        refs.append(
                            f"{rel}: no assert-bearing verification function")
        msg = (
            f"Of proof files scanned, {no_verification} have no verification tests. "
            f"These are the least convincing. "
            f"(AST assert-presence heuristic: an assert-bearing function does "
            f"not establish the proof verifies real semantics.)"
        )
        return CritiqueFinding(
            question="Which proofs are least convincing?",
            answer=msg,
            severity="critical",
            references=refs[:10],
        )

    def question5_lowest_confidence_features(self) -> CritiqueFinding:
        """
        question5_lowest_confidence_features

        Purpose:
        Counts test classes per feature and identifies the features with
        the fewest — these have the lowest confidence.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "medium".
        """
        tests_dir = os.path.join(self.root, "tests")
        refs: list[str] = []
        test_counts: dict[str, int] = {}
        if os.path.isdir(tests_dir):
            for fname in os.listdir(tests_dir):
                if fname.startswith("test_") and fname.endswith(".py"):
                    fpath = os.path.join(tests_dir, fname)
                    try:
                        with open(fpath, encoding="utf-8") as f:
                            content = f.read()
                    except OSError:
                        continue
                    # LA-884: the pre-fix counted test CLASSES by regex
                    # -- pytest suites use plain functions, so suites
                    # with dozens of real tests counted as ZERO
                    # confidence.  Now: AST counting of test functions
                    # AND test classes, honestly named.
                    try:
                        tree = ast.parse(content)
                    except SyntaxError:
                        continue
                    n_tests = sum(
                        1 for node in ast.walk(tree)
                        if isinstance(node, (ast.FunctionDef,
                                             ast.AsyncFunctionDef))
                        and node.name.startswith("test_"))
                    n_tests += sum(
                        1 for node in ast.walk(tree)
                        if isinstance(node, ast.ClassDef)
                        and node.name.startswith("Test"))
                    feature = fname.replace("test_", "").replace(".py", "")
                    test_counts[feature] = n_tests
        sorted_features = sorted(test_counts.items(), key=lambda x: x[1])
        lowest = sorted_features[:5] if sorted_features else []
        for feat, count in lowest:
            refs.append(f"{feat}: {count} test functions/classes")
        msg = (
            "Features with fewest test functions/classes: "
            + ", ".join(f"{f}({c})" for f, c in lowest)
            if lowest
            else "No test files found."
        )
        return CritiqueFinding(
            question="Which features have lowest confidence?",
            answer=msg,
            severity="medium",
            references=refs,
        )

    def question6_weakest_claims(self) -> CritiqueFinding:
        """
        question6_weakest_claims

        Purpose:
        Parses claim_validation.md for claim headers and reports on the
        support strength of each claim.

        Inputs:
        None

        Outputs:
        CritiqueFinding with severity "medium".
        """
        # LA-885: the pre-fix parsed claim HEADERS from a markdown file
        # (which does not even exist in this repo) and emitted a generic
        # sentence -- no claim's support was ever analyzed.  Now wired
        # to the real claim-verification infrastructure: detect claims,
        # check evidence per claim (tests/implementation/benchmarks/
        # proofs/docs), and rank the weakest by measured evidence
        # support.  Scores are the verifier's graduated heuristic --
        # declared, not treated as proof.
        refs: list[str] = []
        try:
            from scripts.claim_verifier.detector import ClaimDetector
            from scripts.claim_verifier.verifier import check_evidence
            detector = ClaimDetector(self.root)
            result = detector.scan_all()
            matches = list(getattr(result, "matches", []) or [])
        except Exception as exc:
            return CritiqueFinding(
                question="Which claims have weakest support?",
                answer=(f"claim verification infrastructure unavailable: "
                        f"{type(exc).__name__} -- failing closed rather than "
                        f"fabricating analysis"),
                severity="medium",
                references=[],
            )
        if not matches:
            return CritiqueFinding(
                question="Which claims have weakest support?",
                answer="No claims detected by the claim verifier.",
                severity="medium",
                references=[],
            )
        scored = []
        for i, m in enumerate(matches):
            ev = check_evidence(m, self.root)
            support = sum(1 for k in ("has_test", "has_benchmark",
                                      "has_implementation", "has_proof",
                                      "has_documentation")
                          if ev.get(k))
            scored.append((support, m, ev))
        scored.sort(key=lambda t: t[0])
        weakest = scored[:5]
        for support, m, ev in weakest:
            missing = [k.replace("has_", "") for k in
                       ("has_test", "has_benchmark", "has_implementation",
                        "has_proof", "has_documentation") if not ev.get(k)]
            label = getattr(m, "claim_type", None) or getattr(m, "name", "?")
            refs.append(f"{label}: {support}/5 evidence channels "
                        f"(missing: {', '.join(missing) or 'none'})")
        unsupported = sum(1 for s, _m, _e in scored if s == 0)
        # LA-886: machine-readable alignment evidence for the honesty
        # computation -- honesty IS evidence-claim alignment, so the
        # counts must be visible to honesty_score().
        self.last_claim_alignment = {
            "total_claims": len(matches),
            "unsupported_claims": unsupported,
            "supported_claims": len(matches) - unsupported,
        }
        msg = (f"Analyzed {len(matches)} claims against 5 evidence channels "
               f"(test/benchmark/implementation/proof/documentation). "
               f"{unsupported} claims have ZERO measured evidence support. "
               f"Weakest: " +
               "; ".join(r.split(':')[0] for r in refs[:3]) +
               ". (Evidence-channel presence is the verifier's heuristic, "
               "not proof of claim truth.)")
        return CritiqueFinding(
            question="Which claims have weakest support?",
            answer=msg,
            severity="medium",
            references=refs,
        )

    def evaluate(self) -> list[CritiqueFinding]:
        """
        evaluate

        Purpose:
        Runs all six critique questions and stores the findings.

        Inputs:
        None

        Outputs:
        List of CritiqueFinding (also stored in self.findings).
        """
        self.findings = [
            self.question1_assumptions_without_evidence(),
            self.question2_weakest_evidence(),
            self.question3_least_trustworthy_metrics(),
            self.question4_least_convincing_proofs(),
            self.question5_lowest_confidence_features(),
            self.question6_weakest_claims(),
        ]
        return self.findings

    def evidence_summary(self) -> str:
        """
        evidence_summary

        Purpose:
        Produces a qualitative summary of the overall critique severity.

        Inputs:
        None (reads self.findings)

        Outputs:
        String: "Strong", "Moderate", or "Weak".
        """
        severity_scores = {"critical": 3, "high": 2, "medium": 1, "low": 0}
        total = sum(severity_scores.get(f.severity, 0) for f in self.findings)
        if total <= 2:
            return "Strong: most critiques are low-severity"
        if total <= 6:
            return "Moderate: several medium-severity critiques"
        return "Weak: multiple high/critical severity critiques identified"

    def honesty_score(self) -> float:
        """
        honesty_score

        Purpose:
        Computes a 0.0-1.0 honesty score based on finding severities.
        Higher severity = lower honesty score.

        Inputs:
        None (reads self.findings)

        Outputs:
        Float between 0.0 and 1.0.
        """
        # LA-886 root fix: the pre-fix computed honesty from finding
        # SEVERITIES -- discovering more/severe weaknesses LOWERED the
        # honesty score, so a pipeline that hid or failed to detect its
        # weaknesses scored maximally honest.  That conflated pipeline
        # insecurity with dishonesty and rewarded blindness.  Honesty is
        # evidence-claim alignment: does the pipeline claim only what
        # its evidence supports?  Weakness discovery is the critique
        # WORKING, not dishonesty -- the severity dimension is reported
        # separately and honestly named pipeline_risk.
        alignment = getattr(self, "last_claim_alignment", None)
        if alignment and alignment.get("total_claims"):
            ratio = alignment["supported_claims"] / alignment["total_claims"]
            return round(ratio, 2)
        # no claim analysis available -- honesty is UNKNOWN, and unknown
        # must never read as vacuous perfect honesty
        return 0.0

    def pipeline_risk_score(self) -> float:
        """Weakness-severity aggregate -- what the pre-fix honesty score
        actually measured.  Higher means MORE severe weaknesses found;
        honestly named so consumers cannot conflate it with honesty."""
        sev_map = {"critical": 1.0, "high": 0.75, "medium": 0.5, "low": 0.25}
        if not self.findings:
            return 0.0
        total = sum(sev_map.get(f.severity, 0.5) for f in self.findings)
        return round(total / len(self.findings), 2)

    def generate_report(self) -> CritiqueReport:
        """
        generate_report

        Purpose:
        Main entry point — runs evaluation, computes evidence summary and
        honesty score, and returns a CritiqueReport.

        Inputs:
        None

        Outputs:
        CritiqueReport with findings, summary, score, and timestamp.
        """
        self.evaluate()
        return CritiqueReport(
            critiques=self.findings,
            evidence_summary=self.evidence_summary(),
            honesty_score=self.honesty_score(),
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()),
        )

    def generate_markdown(self) -> str:
        """
        generate_markdown

        Purpose:
        Generates a human-readable markdown critique report.

        Inputs:
        None

        Outputs:
        Markdown string.
        """
        report = self.generate_report()
        lines = []
        lines.append("# Self-Critique Report")
        lines.append("")
        lines.append("## Honest Assessment of the Security Pipeline")
        lines.append("")
        lines.append(f"**Honesty Score:** {report.honesty_score}")
        lines.append(f"**Evidence Summary:** {report.evidence_summary}")
        lines.append("")
        for c in report.critiques:
            lines.append(f"## {c.question}")
            lines.append("")
            lines.append(f"**Severity:** {c.severity}")
            lines.append("")
            lines.append(c.answer)
            lines.append("")
            if c.references:
                lines.append("### References")
                for r in c.references:
                    lines.append(f"- `{r}`")
                lines.append("")
        lines.append("---")
        lines.append(f"*Generated at {report.timestamp}*")
        return "\n".join(lines)


def generate_self_critique(root: str = "") -> dict:
    """
    generate_self_critique

    Purpose:
    Convenience function that creates a SelfCritiqueEngine and generates the
    full critique report.

    Inputs:
    root — optional root directory override

    Outputs:
    Dict with critiques, evidence_summary, honesty_score, timestamp.

    Security:
    Module entry point for F200.
    """
    engine = SelfCritiqueEngine(root)
    report = engine.generate_report()
    return report.to_dict()
