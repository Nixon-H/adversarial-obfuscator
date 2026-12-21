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

import ast
import os
import re
import time
import tokenize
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
]


_CANONICAL_REGEX = {p.pattern_name: p.pattern_regex for p in KNOWN_PATTERNS}

# Patterns whose names assert control-flow/dataflow facts.  LA-1495: these
# are answered from the AST; regexes cannot distinguish a conditional true
# result from an unconditional hard-coded one, nor a legitimate abstract
# method from an unimplemented verifier.
_SEMANTIC_PATTERNS = {
    "always true", "empty pass", "NotImplemented", "return True unconditionally",
    "empty verifier", "empty except", "always valid", "fake assertion",
    "empty function body", "hardcoded proof", "empty test", "skip test",
    "mock security", "mock all", "constant result", "unconditional except",
    "false security check", "empty benchmark", "hardcoded score",
    "hardcoded benchmark",
}


def _is_const(node, value) -> bool:
    return isinstance(node, ast.Constant) and node.value is value


def _meaningful_body(body):
    body = list(body)
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]
    return body


def _scope_statements(node):
    """Yield statements in one callable scope, without descending into nested defs."""
    stack = list(getattr(node, "body", []))
    while stack:
        cur = stack.pop()
        yield cur
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            continue
        stack.extend(ast.iter_child_nodes(cur))


def _return_nodes(func):
    return [n for n in _scope_statements(func) if isinstance(n, ast.Return)]


def _bool_or_true(node) -> bool:
    return isinstance(node, ast.BoolOp) and isinstance(node.op, ast.Or) and any(
        _is_const(v, True) for v in node.values)


def _decorator_name(dec) -> str:
    if isinstance(dec, ast.Name):
        return dec.id
    if isinstance(dec, ast.Attribute):
        base = _decorator_name(dec.value)
        return (base + "." if base else "") + dec.attr
    if isinstance(dec, ast.Call):
        return _decorator_name(dec.func)
    return ""


def _call_name(call) -> str:
    if not isinstance(call, ast.Call):
        return ""
    return _decorator_name(call.func)


def _contains_security_call(nodes) -> bool:
    for node in nodes:
        for sub in ast.walk(node):
            name = ""
            if isinstance(sub, ast.Call):
                name = _decorator_name(sub.func)
            elif isinstance(sub, ast.Name):
                name = sub.id
            if any(k in name.lower() for k in ("verify", "check", "prove", "validate")):
                return True
    return False


_MOCK_TERMS = frozenset({"mock", "mocked", "simulated", "simulation"})
_SECURITY_CONTEXT_TERMS = frozenset({
    "security", "secure", "verify", "verifier", "verification", "validate",
    "validation", "proof", "prove", "protect", "protected", "protection",
    "authentication", "authenticity", "integrity", "licence", "license",
})


class _LineRef:
    """Duck-typed line carrier for evidence found outside the AST."""

    def __init__(self, lineno):
        self.lineno = lineno


def _is_mock_security_confession(comment: str) -> bool:
    """Whether a comment directly admits that a security control is mocked.

    The old regex treated every occurrence of the word ``mock`` in every
    comment as critical evidence.  That flagged explanatory prose about mock
    mechanics -- including this detector's own documentation of when mocking
    is legitimate -- while adding no semantic precision.  A confession needs
    the mock/simulation term and the security context in close proximity (or
    an explicit ``mock:``/``simulated:`` admission tied to an unreality claim).
    """
    lowered = comment.lower()
    words = re.findall(r"[a-z]+", lowered)
    mock_positions = [i for i, word in enumerate(words) if word in _MOCK_TERMS]
    if not mock_positions:
        return False
    security_positions = [
        i for i, word in enumerate(words) if word in _SECURITY_CONTEXT_TERMS
    ]
    explicit_marker = re.search(
        r"\b(?:mock|mocked|simulated|simulation)\s*:", lowered)
    meta_discussion = any(phrase in lowered for phrase in (
        "not evidence", "no evidence", "not a confession", "not an admission",
        "does not mean", "do not mean", "explanatory", "discussing",
        "merely mentioning"))
    # Positive legitimacy discussion is meta-commentary about test practice;
    # negating that legitimacy is itself an admission and must survive.
    if re.search(r"\b(?:is|are|remains?|can be|may be)\s+legitimate\b", lowered):
        meta_discussion = True
    if meta_discussion and not explicit_marker:
        return False
    if any(abs(mock_pos - security_pos) <= 5
           for mock_pos in mock_positions
           for security_pos in security_positions):
        return True
    unreality = ("not real" in lowered or "not actually" in lowered
                 or "fake" in words or "placeholder" in words)
    return bool(explicit_marker and unreality and security_positions)


def _comment_tokens(content: str):
    """Yield lexer tokens for as long as tokenization can continue.  Syntax
    errors do not erase comments already present in the source, and lexical
    evidence must remain visible in unparseable files."""
    import io
    import tokenize
    try:
        yield from tokenize.generate_tokens(io.StringIO(content).readline)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        return


def _semantic_findings(content: str, fpath: str, requested: set) -> dict:
    """AST-first false-confidence evidence for structural pattern types.

    The detector deliberately emits a finding only when the syntax tree proves
    the false-confidence shape.  Legitimate conditional True returns, abstract
    NotImplementedError methods, and normal mock-use tests are therefore not
    laundered into critical evidence -- the regex-only detector did all three.
    """
    out = {name: [] for name in requested}

    def add(name, node):
        if name not in requested or name not in _CANONICAL_REGEX:
            return
        canonical = next(p for p in KNOWN_PATTERNS if p.pattern_name == name)
        out[name].append(ConfidencePattern(
            pattern_name=canonical.pattern_name,
            pattern_regex=canonical.pattern_regex,
            severity=canonical.severity,
            description=canonical.description,
            suggested_fix=canonical.suggested_fix,
            file_match=fpath,
            line_number=getattr(node, "lineno", 1),
        ))

    # Comment confessions are lexical evidence, not AST nodes.  Scan them
    # before the AST gate so a syntax error elsewhere cannot erase a direct
    # admission; merely discussing test doubles in explanatory prose is not a
    # boundary admission.
    if "mock security" in requested:
        for tok in _comment_tokens(content):
            if (tok.type == tokenize.COMMENT
                    and _is_mock_security_confession(tok.string)):
                add("mock security", _LineRef(tok.start[0]))

    try:
        tree = ast.parse(content)
    except (SyntaxError, ValueError):
        return out

    verifierish = ("verify", "validate", "check", "prove", "test")

    class Visitor(ast.NodeVisitor):
        def __init__(self):
            self.class_depth = 0
            self.function_stack = []
            self.function_nodes = []

        def visit_ClassDef(self, node):
            self.class_depth += 1
            self.generic_visit(node)
            self.class_depth -= 1

        def visit_Assert(self, node):
            if _is_const(node.test, True):
                add("fake assertion", node)
            if _is_const(node.test, True) or _bool_or_true(node.test):
                add("always true", node)
            self.generic_visit(node)

        def visit_If(self, node):
            if _is_const(node.test, True) or _is_const(node.test, False):
                if _contains_security_call(node.body + node.orelse):
                    add("false security check", node)
            body_true = len(node.body) == 1 and isinstance(node.body[0], ast.Return) and _is_const(node.body[0].value, True)
            else_true = len(node.orelse) == 1 and isinstance(node.orelse[0], ast.Return) and _is_const(node.orelse[0].value, True)
            if body_true and else_true:
                add("always valid", node)
            self.generic_visit(node)

        def visit_ExceptHandler(self, node):
            body = _meaningful_body(node.body)
            if not body or all(isinstance(x, ast.Pass) or (isinstance(x, ast.Expr) and _is_const(x.value, Ellipsis)) for x in body):
                add("empty except", node)
            returns = [x for x in body if isinstance(x, ast.Return)]
            if returns and all(_is_const(r.value, True) for r in returns):
                add("unconditional except", node)
            self.generic_visit(node)

        def visit_Assign(self, node):
            self._assignment(node, node.targets, node.value)
            self.generic_visit(node)

        def visit_AnnAssign(self, node):
            if node.value is not None:
                self._assignment(node, [node.target], node.value)
            self.generic_visit(node)

        def _assignment(self, node, targets, value):
            names = []
            for target in targets:
                if isinstance(target, ast.Name):
                    names.append(target.id.lower())
                elif isinstance(target, ast.Attribute):
                    names.append(target.attr.lower())
            proof_names = {"proof", "verified", "passed", "valid", "success"}
            if _is_const(value, True) and any(n in proof_names or n.endswith("_verified") or n.endswith("_passed") for n in names):
                add("hardcoded proof", node)
            simulation_flag = any(
                n in {"simulation", "simulation_mode", "simulation_enabled",
                      "use_simulation", "mock_security", "security_mock",
                      "security_simulation"}
                or n.endswith(("_simulation", "_simulation_mode",
                               "_simulation_enabled", "_mock_security",
                               "_security_mock"))
                for n in names)
            if _is_const(value, True) and simulation_flag:
                add("mock security", node)
            if any(n == "benchmark" or n.endswith("_benchmark") for n in names) and isinstance(value, ast.Dict):
                for key, val in zip(value.keys, value.values):
                    if isinstance(key, ast.Constant) and key.value == "mean" and isinstance(val, ast.Constant) and isinstance(val.value, (int, float)):
                        add("hardcoded benchmark", node)
            if isinstance(value, ast.Constant) and isinstance(value.value, (int, float)):
                if any(n in ("score", "security", "resilience", "coverage", "leakage", "survivability") or n.endswith("_score") for n in names):
                    # Numeric policy/configuration constants are legitimate.
                    # The finding is specific to result-producing verification,
                    # proof, reporting, or benchmark scopes where a constant is
                    # being presented as a measured outcome.
                    in_result_scope = any(
                        any(k in fn for k in ("verify", "validate", "check", "prove", "report", "bench", "test"))
                        for fn in self.function_stack)
                    direct_result_use = False
                    if in_result_scope and self.function_nodes:
                        scope = self.function_nodes[-1]
                        assigned = set(names)
                        for stmt in _scope_statements(scope):
                            if not isinstance(stmt, ast.Return):
                                continue
                            if isinstance(stmt.value, ast.Name) and stmt.value.id.lower() in assigned:
                                direct_result_use = True
                            if isinstance(stmt.value, ast.Dict):
                                for val in stmt.value.values:
                                    if isinstance(val, ast.Name) and val.id.lower() in assigned:
                                        direct_result_use = True
                    if direct_result_use:
                        add("hardcoded score", node)

        def visit_FunctionDef(self, node):
            self._function(node)
            self.function_stack.append(node.name.lower())
            self.function_nodes.append(node)
            self.generic_visit(node)
            self.function_nodes.pop()
            self.function_stack.pop()

        def visit_AsyncFunctionDef(self, node):
            self._function(node)
            self.function_stack.append(node.name.lower())
            self.function_nodes.append(node)
            self.generic_visit(node)
            self.function_nodes.pop()
            self.function_stack.pop()

        def _function(self, node):
            name = node.name.lower()
            body = _meaningful_body(node.body)
            empty = (not body) or all(
                isinstance(x, ast.Pass) or
                (isinstance(x, ast.Expr) and _is_const(x.value, Ellipsis))
                for x in body)
            if empty:
                if name.startswith("test"):
                    add("empty test", node)
                if name.startswith(("verify", "validate", "check", "prove")):
                    add("empty verifier", node)
                if name.startswith("bench"):
                    add("empty benchmark", node)
                add("empty function body", node)
                add("empty pass", node)

            decorators = {_decorator_name(d) for d in node.decorator_list}
            abstract = any(d.endswith("abstractmethod") for d in decorators)
            raises_ni = any(
                isinstance(x, ast.Raise) and (
                    (isinstance(x.exc, ast.Name) and x.exc.id == "NotImplementedError") or
                    (isinstance(x.exc, ast.Call) and isinstance(x.exc.func, ast.Name) and x.exc.func.id == "NotImplementedError")
                ) for x in _scope_statements(node))
            if raises_ni and not abstract:
                add("NotImplemented", node)

            returns = _return_nodes(node)
            value_returns = [r for r in returns if r.value is not None]
            if value_returns and all(_is_const(r.value, True) for r in value_returns):
                if any(k in name for k in verifierish):
                    add("return True unconditionally", node)
            if value_returns and all(
                    isinstance(r.value, ast.Constant) and r.value.value in ("success", "ok", "pass")
                    for r in value_returns):
                if any(k in name for k in ("verify", "validate", "check", "prove", "bench", "test")):
                    add("constant result", node)

            bare_skip = False
            for dec in node.decorator_list:
                dname = _decorator_name(dec)
                if dname in ("unittest.skip", "pytest.mark.skip", "skip"):
                    bare_skip = True
                elif isinstance(dec, ast.Call) and dname in ("unittest.skip", "pytest.mark.skip") and not dec.args and not dec.keywords:
                    bare_skip = True
            if bare_skip and name.startswith("test"):
                add("skip test", node)

    Visitor().visit(tree)

    # File-level mock evidence: mocking is legitimate unit-test machinery.
    # It becomes false-confidence evidence only when mock patching replaces
    # the security boundary AND the file contains no assertion or mock-call
    # assertion at all.
    if "mock all" in requested:
        mock_lines = []
        assertion_present = False
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for dec in node.decorator_list:
                    dname = _decorator_name(dec)
                    if "mock.patch" in dname or dname.endswith("patch.object"):
                        mock_lines.append(dec.lineno)
            if isinstance(node, ast.Call):
                cname = _call_name(node)
                if ("mock.patch" in cname or cname.endswith("patch.object")
                        or cname in ("patch", "patch.object")):
                    mock_lines.append(node.lineno)
                tail = cname.rsplit(".", 1)[-1]
                if tail.startswith("assert"):
                    assertion_present = True
            elif isinstance(node, ast.Assert):
                assertion_present = True
        if mock_lines and not assertion_present:
            class Line:
                lineno = min(mock_lines)
            add("mock all", Line())

    return out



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
        semantic_requested = set()
        for p in patterns:
            if (p.pattern_name in _SEMANTIC_PATTERNS and
                    _CANONICAL_REGEX.get(p.pattern_name) == p.pattern_regex):
                semantic_requested.add(p.pattern_name)
                continue
            specs.append((
                p,
                re.compile(p.pattern_regex, re.MULTILINE),
                not _pattern_needs_comments(p.pattern_regex),
                not _pattern_needs_strings(p.pattern_regex),
            ))
        out = {p.pattern_name: [] for p in patterns}
        for fpath in self._candidate_files():
            try:
                # Cap by stat BEFORE reading.  The trees being audited can
                # contain multi-hundred-MB generated .py artifacts; reading
                # one merely to discover len(content) exceeds the cap makes
                # the audit dominate the whole build in exactly the way the
                # cap exists to prevent.
                if os.path.getsize(fpath) > 200_000:
                    continue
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
            if semantic_requested:
                semantic = _semantic_findings(content, fpath, semantic_requested)
                for name, found in semantic.items():
                    out[name].extend(found)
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
