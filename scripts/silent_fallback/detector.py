"""
silent_fallback/detector.py

Purpose:
Detects "silent fallbacks" — try/except blocks that catch exceptions without
logging, re-raising, or otherwise reporting the failure. Such blocks silently
swallow errors, making debugging and auditing impossible.

Architectural Role:
Consumed by the Security Invariant Engine (F190) and the Runtime Truth
Monitor (F192) to quantify error-reporting hygiene.

Security Relevance:
Silent fallbacks can hide security-relevant errors (e.g., attestation failures,
verification exceptions) from operators and auditors, creating blind spots.
"""
from __future__ import annotations

import ast
import os
import sys
from collections import Counter
from dataclasses import dataclass
from enum import Enum
from typing import Any

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

# Functions considered as logging/reporting calls for fallback classification.
LOG_FUNCTIONS = {"log", "logging", "warn", "warning", "info", "error", "critical", "debug"}
# LA-1468: bare print() is unstructured stdout, not operator-grade logging.


class Classification(Enum):
    """
    Classification

    Purpose:
    Enumerates the three categories of try/except blocks:
    - SILENT: no logging or re-raise (dangerous)
    - LOGGED: has logging but no re-raise
    - REPORTED: re-raises the exception
    """
    SILENT = "silent"
    LOGGED = "logged"
    REPORTED = "reported"


@dataclass
class SilentFallbackFinding:
    """
    SilentFallbackFinding

    Purpose:
    Records a single silent-fallback finding — the file, line numbers,
    classification, exception type, and whether logging was present.

    Lifecycle:
    Created by _scan_file(); aggregated into the final report.
    """
    file_path: str
    line_number: int
    classification: Classification
    try_line: int
    except_line: int
    exception_type: str | None
    has_logging: bool
    snippet: str = ""


class SilentFallbackDetector:
    """
    SilentFallbackDetector

    Purpose:
    Scans Python files for try/except blocks that catch broad exceptions
    (bare or Exception) without logging or re-raising.

    Lifecycle:
    Created on demand; detect_silent_fallbacks() drives the full scan.
    """
    def __init__(self, scan_root: str):
        self.scan_root = scan_root
        self.findings: list[SilentFallbackFinding] = []
        # LA-1471: parse/read failures are unverified coverage, not silence.
        self.scan_errors: list[dict[str, str]] = []

    def detect_silent_fallbacks(self) -> dict[str, Any]:
        """
        detect_silent_fallbacks

        Purpose:
        Main entry point — walks all .py files, scans for silent fallbacks,
        and produces a report with per-file findings and classification stats.

        Inputs:
        None

        Outputs:
        Dict with findings, classification_stats, total_silent,
        total_findings, silent_fallback_score.
        """
        findings = []
        py_files = sorted(
            os.path.join(root, f)
            for root, _dirs, files in os.walk(self.scan_root)
            for f in files
            if f.endswith(".py")
        )
        self.scan_errors = []
        for file_path in py_files:
            findings.extend(self._scan_file(file_path))

        self.findings = findings
        per_file: dict[str, list[dict]] = {}
        for f in findings:
            per_file.setdefault(f.file_path, []).append({
                "line_number": f.line_number,
                "classification": f.classification.value,
                "try_line": f.try_line,
                "except_line": f.except_line,
                "exception_type": f.exception_type,
                "has_logging": f.has_logging,
                "snippet": f.snippet,
            })

        stats = dict(Counter(f.classification.value for f in findings))
        total_silent = sum(1 for f in findings if f.classification == Classification.SILENT)
        total = len(findings)
        silent_fallback_score = round((total_silent / max(total, 1)) * 100, 2)

        return {
            "findings": per_file,
            "classification_stats": stats,
            "total_silent": total_silent,
            "total_findings": total,
            "silent_fallback_score": silent_fallback_score,
            "scan_errors": list(self.scan_errors),
        }

    def _scan_file(self, file_path: str) -> list[SilentFallbackFinding]:
        """
        _scan_file

        Purpose:
        Parses a single .py file and scans for try/except patterns.

        Inputs:
        file_path — absolute path to the .py file

        Outputs:
        List of SilentFallbackFinding for each suspicious handler found.
        """
        findings: list[SilentFallbackFinding] = []
        try:
            with open(file_path, encoding="utf-8", errors="replace") as f:
                source = f.read()
            tree = ast.parse(source, filename=file_path)
        except (SyntaxError, UnicodeDecodeError, OSError) as exc:
            self.scan_errors.append({
                "file_path": file_path,
                "error_type": type(exc).__name__,
                "error": str(exc)[:200],
            })
            return findings

        for node in ast.walk(tree):
            if not isinstance(node, ast.Try):
                continue
            for handler in node.handlers:
                if not isinstance(handler, ast.ExceptHandler):
                    continue
                self._inspect_handler(file_path, source, node, handler, findings)

        return findings

    def _inspect_handler(
        self,
        file_path: str,
        source: str,
        try_node: ast.Try,
        handler: ast.ExceptHandler,
        findings: list[SilentFallbackFinding],
    ) -> None:
        """
        _inspect_handler

        Purpose:
        Inspects a single ExceptHandler node, extracts exception type,
        checks for logging and re-raise, and appends a finding.

        Inputs:
        file_path — source file path
        source — raw source text
        try_node — parent Try node
        handler — the ExceptHandler node
        findings — list to append results to
        """

        def _dotted_name(node):
            parts = []
            while isinstance(node, ast.Attribute):
                parts.append(node.attr)
                node = node.value
            if isinstance(node, ast.Name):
                parts.append(node.id)
                return ".".join(reversed(parts))
            return None

        except_type = None
        if handler.type is None:
            except_type = "bare"
        elif isinstance(handler.type, ast.Name):
            except_type = handler.type.id
        elif isinstance(handler.type, ast.Attribute):
            # LA-889: nested exception attributes such as
            # ``pkg.exceptions.ValidationError`` have another Attribute in
            # ``.value``; assuming ``.value.id`` crashed the whole scan.
            except_type = _dotted_name(handler.type) or ast.unparse(handler.type)
        elif isinstance(handler.type, ast.Tuple):
            types = []
            for elt in handler.type.elts:
                if isinstance(elt, ast.Name):
                    types.append(elt.id)
                elif isinstance(elt, ast.Attribute):
                    types.append(_dotted_name(elt) or ast.unparse(elt))
            except_type = "(" + ", ".join(types) + ")"

        downgrade = self._is_security_downgrade(try_node, handler)
        if except_type not in ("bare", "Exception") and except_type is not None:
            # LA-887: BaseException catches and tuples CONTAINING
            # Exception are broad silent-catch forms -- they must enter
            # numerator and denominator like bare/except-Exception,
            # never silently escape the score.
            broad_tuple = except_type.startswith("(") and "Exception" in except_type
            if except_type == "BaseException" or broad_tuple:
                pass  # counted below like bare/Exception handlers
            elif not downgrade:
                # LA-1467: specificity does not excuse a security
                # downgrade -- only non-downgrade specific handlers skip.
                return

        has_logging = self._handler_has_logging(handler)
        has_raise = self._handler_has_raise(handler)

        if has_raise:
            classification = Classification.REPORTED
        elif has_logging:
            classification = Classification.LOGGED
        else:
            classification = Classification.SILENT

        snippet = self._extract_snippet(source, handler.lineno, handler.end_lineno or handler.lineno)

        findings.append(SilentFallbackFinding(
            file_path=file_path,
            line_number=handler.lineno,
            classification=classification,
            try_line=try_node.lineno,
            except_line=handler.lineno,
            exception_type=except_type,
            has_logging=has_logging,
            snippet=snippet,
        ))

    _SECURE_HINTS = ("secure", "safe", "strong", "protected", "encrypt",
                     "verified", "hardened", "sealed")
    _INSECURE_HINTS = ("insecure", "unsafe", "weak", "legacy", "plain",
                       "unprotected", "unverified", "raw", "cleartext")

    def _call_names(self, node) -> list:
        names = []
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                fn = sub.func
                if isinstance(fn, ast.Name):
                    names.append(fn.id.lower())
                elif isinstance(fn, ast.Attribute):
                    names.append(fn.attr.lower())
        return names

    def _is_security_downgrade(self, try_node, handler) -> bool:
        """LA-1467: try-body invokes a secure-looking function while the
        handler invokes an insecure-looking one -- a fail-open downgrade
        whatever the exception specificity."""
        try_calls = self._call_names(try_node)
        handler_calls = self._call_names(handler)
        try_secure = any(any(h in n for h in self._SECURE_HINTS) for n in try_calls)
        handler_insecure = any(any(h in n for h in self._INSECURE_HINTS) for n in handler_calls)
        return try_secure and handler_insecure

    def _handler_has_logging(self, handler: ast.ExceptHandler) -> bool:
        """
        _handler_has_logging

        Purpose:
        Checks whether a handler body contains any logging function calls.

        Inputs:
        handler — the ExceptHandler AST node

        Outputs:
        True if a logging call is found and no raise statement is present.
        """
        for node in ast.walk(handler):
            if isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name) and node.func.id in LOG_FUNCTIONS:
                    return True
                if isinstance(node.func, ast.Attribute) and node.func.attr in LOG_FUNCTIONS:
                    return True
            if isinstance(node, ast.Raise):
                return False
        return False

    def _handler_has_raise(self, handler: ast.ExceptHandler) -> bool:
        """
        _handler_has_raise

        Purpose:
        Checks whether a handler body contains any raise statement.

        Inputs:
        handler — the ExceptHandler AST node

        Outputs:
        True if a raise is found.
        """
        # LA-888: the pre-fix ast.walk()ed the whole handler -- a raise
        # inside a NESTED function body (never executed on the handler
        # path) or inside an unreachable constant-false branch converted
        # truly silent handlers into REPORTED.  Only raises reachable
        # along the handler's own execution path count: direct body
        # statements, recursing through control flow but never into
        # nested function/class definitions, and pruning statically
        # dead branches.
        def _scan(stmts):
            for stmt in stmts:
                if isinstance(stmt, ast.Raise):
                    return True
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                    continue
                if isinstance(stmt, ast.If):
                    test = stmt.test
                    if isinstance(test, ast.Constant):
                        branches = stmt.body if test.value else stmt.orelse
                        if _scan(branches):
                            return True
                        continue
                    if _scan(stmt.body) or _scan(stmt.orelse):
                        return True
                    continue
                for child in ast.iter_child_nodes(stmt):
                    if isinstance(child, ast.Raise):
                        return True
                    body = getattr(child, "body", None)
                    if isinstance(body, list) and not isinstance(
                            child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        if _scan(body):
                            return True
                    orelse = getattr(child, "orelse", None)
                    if isinstance(orelse, list) and orelse:
                        if _scan(orelse):
                            return True
                    finalbody = getattr(child, "finalbody", None)
                    if isinstance(finalbody, list) and finalbody:
                        if _scan(finalbody):
                            return True
            return False
        return _scan(handler.body)

    def _extract_snippet(self, source: str, start: int, end: int) -> str:
        """
        _extract_snippet

        Purpose:
        Extracts a code snippet from the source spanning the given line range.

        Inputs:
        source — raw source text
        start — start line (1-indexed)
        end — end line (1-indexed)

        Outputs:
        String of the extracted lines joined by newlines.
        """
        lines = source.splitlines()
        return "\n".join(lines[max(0, start - 1):end])
