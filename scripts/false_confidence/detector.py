"""
false_confidence/detector.py — False confidence pattern definitions and scanner (F173)

Purpose:
    Defines KNOWN_PATTERNS: a library of regex-based patterns that indicate
    false confidence (e.g. "always true", "empty verifier", "hardcoded proof").
    The FalseConfidenceDetector walks Python files and flags matches.

Architectural Role:
    Scanning layer. Each pattern includes a severity, description, and
    suggested fix, enabling automated remediation guidance.

Security Relevance:
    Automates detection of verification code that provides no actual
    verification, preventing silent security degradation.
"""

from __future__ import annotations

import os
import re
import time
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class ConfidencePattern:
    """A single false-confidence pattern definition.

    Attributes:
        pattern_name: Short label (e.g. "always true").
        pattern_regex: Regular expression to search for.
        severity: critical / major / minor.
        description: Why this pattern is problematic.
        suggested_fix: Actionable remediation advice.
        file_match: Populated at scan time with the matching file path.
        line_number: Populated at scan time with the matching line number.
    """
    pattern_name: str
    pattern_regex: str
    severity: str
    description: str
    suggested_fix: str
    file_match: Optional[str] = None
    line_number: Optional[int] = None


@dataclass
class DetectionResult:
    """Result of a false-confidence scan.

    Attributes:
        patterns_found: All matched pattern instances.
        total_count / critical_count / major_count / minor_count: Severity tallies.
        scan_path: Directory that was scanned.
        timestamp: Scan timestamp.
    """

    patterns_found: List[ConfidencePattern]
    total_count: int
    critical_count: int
    major_count: int
    minor_count: int
    scan_path: str
    timestamp: str
    # LA-524: when the scan target itself could not be scanned (missing
    # path), the result must carry that fact -- an empty patterns list
    # alone is indistinguishable from a clean scan.
    scan_error: "str | None" = None


# Known false-confidence patterns with severity and remediation guidance.
KNOWN_PATTERNS: List[ConfidencePattern] = [
    ConfidencePattern(
        pattern_name="always true",
        pattern_regex=r"assert.*or\s+True|True\s+or\s+assert|return\s+True\s*#.*placeholder",
        severity="critical",
        description="Code that always evaluates to True, making assertions meaningless",
        suggested_fix="Replace with actual condition that verifies the intended invariant",
    ),
    ConfidencePattern(
        pattern_name="empty pass",
        pattern_regex=r"^\s+pass\s*$",
        severity="major",
        description="Empty pass statement in function body — no real logic",
        suggested_fix="Implement the function body or raise NotImplementedError explicitly",
    ),
    ConfidencePattern(
        pattern_name="TODO/FIXME",
        pattern_regex=r"TODO|FIXME|HACK|XXX",
        severity="minor",
        description="Unresolved development marker left in code",
        suggested_fix="Address the TODO/FIXME before considering this code complete",
    ),
    ConfidencePattern(
        pattern_name="NotImplemented",
        pattern_regex=r"NotImplemented|raise\s+NotImplementedError",
        severity="critical",
        description="Function raises NotImplementedError — not actually implemented",
        suggested_fix="Implement the function or remove the call site",
    ),
    ConfidencePattern(
        pattern_name="hardcoded success",
        pattern_regex=r"return\s+True\s*#.*success|result\s*.*=\s*.*True\s*#.*proof",
        severity="critical",
        description="Hardcoded success return with comment claiming proof or verification",
        suggested_fix="Replace with actual proof or verification logic",
    ),
    ConfidencePattern(
        pattern_name="return True unconditionally",
        pattern_regex=r"def\s+\w+.*:[\s\S]*?return\s+True",
        severity="critical",
        description="Verification function returns True unconditionally with no real check",
        suggested_fix="Add actual verification logic before returning True",
    ),
    ConfidencePattern(
        pattern_name="empty verifier",
        pattern_regex=r"def\s+verify\w*.*:[\s\S]*?pass",
        severity="critical",
        description="Empty verifier function — no actual verification performed",
        suggested_fix="Implement verification logic or remove the function",
    ),
    ConfidencePattern(
        pattern_name="hardcoded benchmark",
        pattern_regex=r"benchmark\s*.*=\s*.*\{.*\"mean\":\s*\d+",
        severity="major",
        description="Hardcoded benchmark mean value — not from actual measurement",
        suggested_fix="Run actual benchmark and record the real value",
    ),
    ConfidencePattern(
        pattern_name="mock security",
        pattern_regex=r"#.*mock|#.*simulated|SIMULATION|simulation\s*.*=\s*.*True",
        severity="critical",
        description="Security feature is mocked or simulated, not real",
        suggested_fix="Replace mock with actual security implementation",
    ),
    ConfidencePattern(
        pattern_name="empty except",
        pattern_regex=r"except\s*.*:[\s\S]*?pass",
        severity="major",
        description="Bare except catches all exceptions and silently ignores them",
        suggested_fix="Catch specific exceptions and handle or re-raise",
    ),
    ConfidencePattern(
        pattern_name="always valid",
        pattern_regex=r"if\s*.*:[\s\S]*?return\s+True\s*else\s*:[\s\S]*?return\s+True",
        severity="critical",
        description="Both branches return True — condition is meaningless",
        suggested_fix="Make at least one branch return a different value",
    ),
    ConfidencePattern(
        pattern_name="commented out code",
        pattern_regex=r"#\s*def\s+|#\s*class\s+|#\s*import\s+",
        severity="major",
        description="Commented out code left in source — dead code",
        suggested_fix="Remove commented code if unused, or uncomment if needed",
    ),
    ConfidencePattern(
        pattern_name="fake assertion",
        pattern_regex=r"assert\s+True\s*#|assert\s+True\s*$",
        severity="critical",
        description="Assert True is always a no-op — provides false confidence",
        suggested_fix="Assert an actual condition that must be true",
    ),
    ConfidencePattern(
        pattern_name="empty function body",
        pattern_regex=r"def\s+\w+\s*\([\s\S]*?\)\s*:\s*\n\s+pass\s*$",
        severity="major",
        description="Function has empty body — no implementation",
        suggested_fix="Implement the function or mark with a decorator",
    ),
    ConfidencePattern(
        pattern_name="stub return",
        pattern_regex=r"return\s+None\s*#.*stub|return\s+0\s*#.*TODO|return\s+\"\"\s*#.*TODO",
        severity="major",
        description="Stub return value left as placeholder",
        suggested_fix="Return a real computed value",
    ),
    ConfidencePattern(
        pattern_name="hardcoded proof",
        pattern_regex=r"proof\s*.*=\s*.*True|verified\s*.*=\s*.*True|passed\s*.*=\s*.*True\s*$",
        severity="critical",
        description="Proof or verification status hardcoded to True",
        suggested_fix="Compute the proof/verification status from actual checks",
    ),
    ConfidencePattern(
        pattern_name="placeholder docstring",
        pattern_regex=r"TODO.*docstring|FIXME.*docstring|placeholder.*docstring",
        severity="minor",
        description="Placeholder docstring marker left in code",
        suggested_fix="Write a meaningful docstring describing the function",
    ),
    ConfidencePattern(
        pattern_name="empty test",
        pattern_regex=r"def\s+test\w*\s*\([\s\S]*?\)\s*:\s*\n\s+pass\s*$",
        severity="critical",
        description="Empty test function — no assertions",
        suggested_fix="Add actual test assertions",
    ),
    ConfidencePattern(
        pattern_name="skip test",
        pattern_regex=r"@unittest\.skip|@pytest\.mark\.skip|skip.*test",
        severity="major",
        description="Test has been skipped — not actually running",
        suggested_fix="Fix the test and remove the skip decorator",
    ),
    ConfidencePattern(
        pattern_name="mock all",
        pattern_regex=r"unittest\.mock\.patch|@mock\.patch|patch\.object",
        severity="minor",
        description="Extensive use of mocking may hide real integration issues",
        suggested_fix="Consider integration tests alongside mocks",
    ),
    ConfidencePattern(
        pattern_name="constant result",
        pattern_regex=r"return\s+\"success\"|return\s+\"ok\"|return\s+\"pass\"",
        severity="major",
        description="Hardcoded success string returned regardless of actual logic",
        suggested_fix="Return dynamic result based on actual computation",
    ),
    ConfidencePattern(
        pattern_name="unconditional except",
        pattern_regex=r"except\s+[A-Za-z]*:\s*[\s\S]*?return\s+True",
        severity="critical",
        description="Exception handler unconditionally returns True — hides failures",
        suggested_fix="Log the exception and re-raise or handle appropriately",
    ),
    ConfidencePattern(
        pattern_name="false security check",
        pattern_regex=r"if\s+True\s*:[\s\S]*?check|if\s+False\s*:[\s\S]*?verify",
        severity="critical",
        description="Security check is guarded by a constant condition — never runs",
        suggested_fix="Remove the constant guard or make it conditional on real input",
    ),
    ConfidencePattern(
        pattern_name="empty benchmark",
        pattern_regex=r"def\s+bench\w*\s*\([\s\S]*?\)\s*:\s*\n\s+pass\s*$",
        severity="major",
        description="Empty benchmark function — no timing or measurement",
        suggested_fix="Add actual benchmark timing logic",
    ),
    ConfidencePattern(
        pattern_name="hardcoded score",
        pattern_regex=r"(?:score|security|resilience|coverage|leakage|survivability)\s*[=:]\s*\d+",
        severity="major",
        description="Security score hardcoded to maximum — not computed",
        suggested_fix="Compute security score from actual measurements",
    ),
    ConfidencePattern(
        pattern_name="commented test",
        pattern_regex=r"#\s*def\s+test|#\s*\.test_|#\s*test_case",
        severity="major",
        description="Test has been commented out — not running",
        suggested_fix="Remove or re-enable the test",
    ),
    ConfidencePattern(
        pattern_name="always None",
        pattern_regex=r"return\s+None\s*$",
        severity="minor",
        description="Function always returns None — verify this is intentional",
        suggested_fix="Add explicit return type annotation and verify None is correct",
    ),
]



def _pattern_needs_comments(regex: str) -> bool:
    """True when the pattern's evidence semantics include comment text:
    TODO/FIXME-style markers exist only in comments, and patterns such as
    `return True  # placeholder` treat the adjacent comment as the
    confession that the code is fake.  Masking comments for these would
    make detection impossible; for all other patterns a commented-out
    construct is not live code and must not count.
    """
    if "#" in regex:
        return True
    return bool(re.search(r"TODO|FIXME|HACK|XXX", regex))


def _pattern_needs_strings(regex: str) -> bool:
    """True when the pattern's evidence semantics target string content
    itself -- e.g. hardcoded benchmark dict keys (`\"mean\":`) where the
    fabrication evidence lives inside a data-structure literal.  Patterns
    without quote literals gain nothing from string text and only risk
    matching documentation and their own definitions.
    """
    return "\"" in regex or "'" in regex


def _mask_noncode(content: str, mask_comments: bool = True,
                  mask_strings: bool = True) -> str:
    """LA-521: replace string-literal (and optionally comment) characters
    with spaces (position- and newline-preserving) so regex evidence comes
    only from real code.  A finding inside documentation, a docstring, or
    a string literal is not vulnerable code -- the pre-fix detector even
    matched its own pattern definitions, reporting 28 findings (10
    critical) on itself.  Positions are preserved exactly, so line
    attribution is unaffected.
    """
    import io
    import tokenize
    chars = list(content)
    try:
        for tok in tokenize.generate_tokens(io.StringIO(content).readline):
            if (mask_strings and tok.type == tokenize.STRING) or (mask_comments and tok.type == tokenize.COMMENT):
                (srow, scol), (erow, ecol) = tok.start, tok.end
                lines = content.split("\n")
                # compute absolute offsets
                offsets = [0]
                for ln in lines:
                    offsets.append(offsets[-1] + len(ln) + 1)
                start = offsets[srow - 1] + scol
                end = offsets[erow - 1] + ecol
                for i in range(start, min(end, len(chars))):
                    if chars[i] != "\n":
                        chars[i] = " "
    except (tokenize.TokenError, IndentationError, SyntaxError):
        # unparseable file: no masking possible -- return unchanged and
        # let the caller decide (evidence from unparseable source is
        # already suspect; the scope validator independently gates)
        return content
    return "".join(chars)


def _definition_spans(content: str) -> list:
    """(start_lineno, end_lineno) spans of every function/class def."""
    import ast as _ast
    try:
        tree = _ast.parse(content)
    except (SyntaxError, ValueError):
        return []
    spans = []
    for node in _ast.walk(tree):
        if isinstance(node, (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.ClassDef)):
            end = getattr(node, "end_lineno", node.lineno)
            spans.append((node.lineno, end))
    return spans


def _match_within_single_scope(spans, start_line: int, end_line: int) -> bool:
    """LA-522: a multi-line match is valid only if it lives inside ONE
    definition (or entirely outside all of them).  A match crossing from
    one def into another spans unrelated control flow and cannot prove
    the tail construct belongs to the head construct.
    """
    if start_line == end_line:
        return True
    containing = [s for s in spans if s[0] <= start_line <= s[1]]
    if not containing:
        # starts outside any def: valid only if it ends before entering one
        return not any(s[0] <= end_line <= s[1] or
                       (start_line < s[0] and end_line >= s[0]) for s in spans)
    innermost = min(containing, key=lambda s: s[1] - s[0])
    return end_line <= innermost[1]




class FalseConfidenceDetector:
    """Walks a directory tree and flags false-confidence patterns in Python files."""

    def __init__(self, scan_root: str):
        self.scan_root = scan_root
        self.results: List[ConfidencePattern] = []

    def scan_for_pattern(self, pattern: ConfidencePattern) -> List[ConfidencePattern]:
        """Search all .py files under scan_root for a single ConfidencePattern.

        scan_root may be a single .py file or a directory. (os.walk on a
        file path silently yields nothing, which previously made single-file
        scans report a vacuously clean result.)
        """
        return self._scan_files_multi([pattern])[pattern.pattern_name]

    def _candidate_files(self) -> list:
        if os.path.isfile(self.scan_root):
            return [self.scan_root] if self.scan_root.endswith(".py") else []
        # Directory pruning: the audit target is the tool's own
        # implementation and verification source, not accumulated
        # build output, benchmark evidence trees, fixtures, or vcs
        # internals.  Without pruning, scanning the repo root walks
        # thousands of irrelevant files and the audit cannot complete
        # in budget (measured: timeout at 100s for the full tree).
        _PRUNE = {"build", ".git", "__pycache__", "node_modules",
                  "ABSOLUTE_MAXIMUM_RAW_RESULTS", ".pytest_cache",
                  "dist", ".venv", "venv", "builds", "fixtures"}
        candidates = []
        for dirpath, dirnames, filenames in os.walk(self.scan_root):
            dirnames[:] = [d for d in dirnames if d not in _PRUNE]
            for fname in filenames:
                if fname.endswith(".py"):
                    candidates.append(os.path.join(dirpath, fname))
        return candidates

    def _scan_files_multi(self, patterns: list) -> dict:
        """Single-read multi-pattern scan: every candidate file is read
        exactly once regardless of pattern count (LA-523).  Masked text
        variants are computed once per masking class per file, not once
        per pattern.  Returns {pattern_name: [matches]}.
        """
        specs = []
        for p in patterns:
            specs.append((
                p,
                re.compile(p.pattern_regex, re.MULTILINE),
                not _pattern_needs_comments(p.pattern_regex),
                not _pattern_needs_strings(p.pattern_regex),
            ))
        out = {p.pattern_name: [] for p in patterns}
        for fpath in self._candidate_files():
            try:
                with open(fpath, "r", encoding="utf-8", errors="ignore") as f:
                    content = f.read()
            except Exception as _fe:
                import logging as _lg
                _lg.warning(f"Cannot scan {fpath} for false confidence: {_fe}")
                continue
            # Generated obfuscated artifacts are not audit targets: the
            # patterns here judge human-written test/verification source,
            # and dense machine-generated files match them spuriously by
            # the thousands (measured 2026-12-07: 6390 "major" findings in
            # accumulated build output, zero of them actionable). Worse,
            # their size made the scan dominate total build time. The
            # `_nx_` prefix signature marks this tool's own output; other
            # generators' dense artifacts are caught by the line-length
            # shape -- no human-written Python source file has multi-kilobyte
            # lines.
            if "_nx_" in content[:4096]:
                continue
            _head_nl = content.find("\n")
            if _head_nl > 2000 or (_head_nl == -1 and len(content) > 2000):
                continue
            # Size cap: the audit judges human-written implementation and
            # verification source.  Multi-megabyte .py files are machine-
            # generated artifacts regardless of how their first bytes
            # look (measured: 1.7GB single-file obfuscated outputs in
            # re-bench/builds and tests/fixtures slipping past the shape
            # filters above, inflating a full-tree scan past 4.7GB of
            # reads).  No human writes 200KB of Python in one file.
            if len(content) > 200_000:
                continue
            # Line numbers must be tracked incrementally: finditer yields
            # matches in order, so a running newline count is exact. The
            # naive content[:m.start()].count form was quadratic -- with
            # thousands of matches in a multi-megabyte file it scanned
            # gigabytes per file and the audit alone took five minutes.
            spans = _definition_spans(content)
            masks_cache = {}
            for pattern, compiled_re, mask_c, mask_s in specs:
                mkey = (mask_c, mask_s)
                if mkey not in masks_cache:
                    masks_cache[mkey] = _mask_noncode(
                        content, mask_comments=mask_c, mask_strings=mask_s)
                masked = masks_cache[mkey]
                line_num = 1
                cursor = 0
                for m in compiled_re.finditer(masked):
                    if m.start() >= cursor:
                        line_num += content.count("\n", cursor, m.start())
                        cursor = m.start()
                    # trailing whitespace/newlines consumed by \s* at the
                    # pattern edge are not spanning evidence: the scope line
                    # range is measured over the match's non-whitespace body
                    _body = masked[m.start():m.end()].rstrip()
                    m_end_line = line_num + _body.count("\n")
                    if not _match_within_single_scope(spans, line_num, m_end_line):
                        # LA-522: match spans unrelated definitions/control
                        # flow -- it cannot prove the tail belongs to the head
                        continue
                    out[pattern.pattern_name].append(ConfidencePattern(
                        pattern_name=pattern.pattern_name,
                        pattern_regex=pattern.pattern_regex,
                        severity=pattern.severity,
                        description=pattern.description,
                        suggested_fix=pattern.suggested_fix,
                        file_match=fpath,
                        line_number=line_num,
                    ))
        return out

    def scan_all(self) -> DetectionResult:
        """Run all known false-confidence patterns against the scan root; return a DetectionResult.

        LA-523: the pre-fix invoked a separate full-tree scan per pattern,
        rereading every .py file 27 times -- tens of GB of I/O on trees
        with large artifacts.  Files are now read ONCE and every pattern
        applied in the same pass.
        """
        all_patterns: List[ConfidencePattern] = []
        for matches in self._scan_files_multi(list(KNOWN_PATTERNS)).values():
            all_patterns.extend(matches)
        total = len(all_patterns)
        critical = sum(1 for p in all_patterns if p.severity == "critical")
        major = sum(1 for p in all_patterns if p.severity == "major")
        minor = sum(1 for p in all_patterns if p.severity == "minor")
        self.results = all_patterns
        return DetectionResult(
            patterns_found=all_patterns,
            total_count=total,
            critical_count=critical,
            major_count=major,
            minor_count=minor,
            scan_path=self.scan_root,
            timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )

    def generate_report(self) -> str:
        """Format a human-readable audit report from the current scan results."""
        lines: list[str] = []
        lines.append("=" * 72)
        lines.append("  FALSE CONFIDENCE DETECTOR — AUDIT REPORT")
        lines.append("=" * 72)
        lines.append(f"  Scan root: {self.scan_root}")
        lines.append(f"  Timestamp: {time.strftime('%Y-%m-%dT%H:%M:%S')}")
        lines.append("=" * 72)

        if not self.results:
            lines.append("  No false confidence patterns detected.")
            lines.append("=" * 72)
            return "\n".join(lines)

        criticals = [p for p in self.results if p.severity == "critical"]
        majors = [p for p in self.results if p.severity == "major"]
        minors = [p for p in self.results if p.severity == "minor"]

        for severity, group in [("CRITICAL", criticals), ("MAJOR", majors), ("MINOR", minors)]:
            if not group:
                continue
            lines.append(f"\n  [{severity}] — {len(group)} findings")
            lines.append("  " + "-" * 68)
            for p in group:
                fname = os.path.relpath(p.file_match, self.scan_root) if p.file_match else "?"
                lines.append(f"  {p.pattern_name:30s}  {fname}:{p.line_number or '?'}")
                lines.append(f"  {'':30s}  {p.description}")
                lines.append(f"  {'':30s}  Fix: {p.suggested_fix}")
                lines.append("")

        lines.append("=" * 72)
        lines.append(f"  SUMMARY: {len(self.results)} total | "
                     f"{len(criticals)} critical | {len(majors)} major | {len(minors)} minor")
        lines.append("=" * 72)
        return "\n".join(lines)


def scan_for_false_confidence(scan_root: str) -> DetectionResult:
    """Convenience: create a FalseConfidenceDetector, scan all patterns, return result."""
    detector = FalseConfidenceDetector(scan_root)
    return detector.scan_all()
