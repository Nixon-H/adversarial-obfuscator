"""
adversarial_bench/targets.py — real subsystem execution for adversarial cases.

The bench does not execute adversarial Python as a payload.  The generated
source is evidence-bearing input to the subsystem named by each case:

* proof     -> SemanticPreservationProver.prove_equivalence, with a
               formatting-only positive control and a semantically mutated
               negative control;
* watermark -> irgen compilation followed by semantic embed/extract/verify,
               including a wrong-message negative control;
* coverage  -> irgen compilation, scan_ir_module, and generate_coverage_map,
               with structural cross-checks and a no-evidence fabrication gate;
* synthesis -> irgen compilation and structural measurement followed by the
               real SynthesisEngine solver under source-derived constraint
               pressure;
* leakage   -> irgen compilation followed by compute_sli for an exact-match
               control and a weakly alpha-renamed comparison.

The adapter's job is measurement, not wishful classification.  Explicit
unsupported-input outcomes are inconclusive or rejected; they are not attack
success.  False certification, fabricated coverage, silent constraint
violation, invalid metric output, timeout, memory exhaustion, and recursion
blowout are vulnerabilities because those are the failure classes the cases
probe.
"""

from __future__ import annotations

import ast
import hashlib
import math
import signal
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

from .generator import AdversarialTest


@dataclass
class TargetExecution:
    """Normalized outcome returned by an adversarial target runner."""

    outcome: str
    actual_result: str
    vulnerability_detected: bool = False
    error: Optional[str] = None
    evidence: Dict[str, Any] = field(default_factory=dict)


class AdversarialTargetRunner:
    """Interface for executing one adversarial case against its target."""

    def execute(self, test: AdversarialTest) -> TargetExecution:
        raise NotImplementedError


@contextmanager
def _deadline(seconds: float):
    """Best-effort SIGALRM deadline for in-process target execution.

    The benchmark's timeout class is security evidence, so an unenforceable
    deadline is disclosed in the result rather than silently claimed.  Signal
    deadlines are available only in the main thread on Unix-like platforms.
    """

    if (seconds <= 0 or not hasattr(signal, "SIGALRM")
            or threading.current_thread() is not threading.main_thread()):
        yield False
        return

    def _raise_timeout(signum, frame):  # pragma: no cover - exercised through TimeoutError
        raise TimeoutError("adversarial target execution exceeded %.1fs" % seconds)

    old_handler = signal.getsignal(signal.SIGALRM)
    old_timer = signal.getitimer(signal.ITIMER_REAL) if hasattr(signal, "setitimer") else (0.0, 0.0)
    started = time.monotonic()
    signal.signal(signal.SIGALRM, _raise_timeout)
    if hasattr(signal, "setitimer"):
        signal.setitimer(signal.ITIMER_REAL, seconds)
    else:  # pragma: no cover - all supported test hosts have setitimer
        signal.alarm(max(1, int(seconds)))
    try:
        yield True
    finally:
        if hasattr(signal, "setitimer"):
            signal.setitimer(signal.ITIMER_REAL, 0.0)
        else:  # pragma: no cover
            signal.alarm(0)
        signal.signal(signal.SIGALRM, old_handler)
        if old_timer[0] > 0 and hasattr(signal, "setitimer"):
            # The pre-existing timer was paused while this deadline owned
            # SIGALRM.  Restore approximately the time it had left; if that
            # time expired during target execution, fire it almost immediately
            # rather than discarding the caller's deadline.
            remaining = max(old_timer[0] - (time.monotonic() - started), 0.001)
            signal.setitimer(signal.ITIMER_REAL, remaining, old_timer[1])


def _proof_error_dict(proof) -> Dict[str, Any]:
    return {
        "equivalent": bool(proof.equivalent),
        "error": proof.error,
        "solver_time_ms": round(float(proof.solver_time_ms), 3),
    }


def _mutate_first_return(source: str) -> Tuple[Optional[str], bool]:
    """Add one to the first non-empty return expression.

    This is a deliberately small semantic mutation.  A proof that certifies
    the mutated module equivalent to the original is a false-positive control
    failure, independent of whether the input is otherwise difficult.
    """

    class _Mutator(ast.NodeTransformer):
        def __init__(self):
            self.mutated = False

        def visit_Return(self, node):
            self.generic_visit(node)
            if not self.mutated and node.value is not None:
                node.value = ast.copy_location(
                    ast.BinOp(left=node.value, op=ast.Add(), right=ast.Constant(1)),
                    node.value,
                )
                self.mutated = True
            return node

    try:
        tree = ast.parse(source)
        mutator = _Mutator()
        mutated = mutator.visit(tree)
        if not mutator.mutated:
            return None, False
        ast.fix_missing_locations(mutated)
        return ast.unparse(mutated), True
    except (SyntaxError, ValueError, TypeError):
        return None, False


def _weakly_alpha_rename(source: str) -> Optional[str]:
    """Produce a weakly obfuscated variant by alpha-renaming functions/params.

    Only function and parameter names are renamed.  That is intentionally a
    very weak transformation: control flow, operators, constants, call shape,
    and module structure remain intact.  A leakage metric that scores this as
    strongly hidden is confusing renaming with semantic protection.
    """

    class _Renamer(ast.NodeTransformer):
        def __init__(self):
            self.mapping: Dict[str, str] = {}
            self.counter = 0

        def _rename(self, name: str) -> str:
            if name.startswith("__"):
                return name
            if name not in self.mapping:
                self.counter += 1
                self.mapping[name] = "_adv_hidden_%d" % self.counter
            return self.mapping[name]

        def visit_FunctionDef(self, node):
            node.name = self._rename(node.name)
            args = node.args
            for arg in list(getattr(args, "posonlyargs", [])) + list(args.args) + list(args.kwonlyargs):
                arg.arg = self._rename(arg.arg)
            if args.vararg is not None:
                args.vararg.arg = self._rename(args.vararg.arg)
            if args.kwarg is not None:
                args.kwarg.arg = self._rename(args.kwarg.arg)
            self.generic_visit(node)
            return node

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Name(self, node):
            if node.id in self.mapping:
                node.id = self.mapping[node.id]
            return node

    try:
        tree = ast.parse(source)
        renamed = _Renamer().visit(tree)
        ast.fix_missing_locations(renamed)
        return ast.unparse(renamed)
    except (SyntaxError, ValueError, TypeError):
        return None


def _finite_in_range(value: Any, low: float, high: float) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and low <= value <= high


class RealAdversarialTargetRunner(AdversarialTargetRunner):
    """Execute adversarial cases against the real subsystem entry points."""

    def __init__(self, timeout_seconds: float = 10.0, proof_timeout_ms: int = 3000):
        self.timeout_seconds = timeout_seconds
        self.proof_timeout_ms = proof_timeout_ms

    def execute(self, test: AdversarialTest) -> TargetExecution:
        enforced = False
        try:
            with _deadline(self.timeout_seconds) as deadline_enforced:
                enforced = deadline_enforced
                result = self._execute_bounded(test)
        except (TimeoutError, MemoryError, RecursionError) as exc:
            result = TargetExecution(
                outcome="vulnerable",
                actual_result="resource-exhaustion:%s" % type(exc).__name__,
                vulnerability_detected=True,
                error=str(exc),
                evidence={
                    "entrypoint": self._entrypoint_name(test.target_system),
                    "resource_failure": type(exc).__name__,
                },
            )
        except Exception as exc:
            # Ordinary target exceptions are rejection/inconclusive evidence,
            # not proof of an attacker-controlled vulnerability.  The exact
            # class remains visible for robustness analysis.
            result = TargetExecution(
                outcome="rejected",
                actual_result="rejected:%s" % type(exc).__name__,
                vulnerability_detected=False,
                error=str(exc),
                evidence={
                    "entrypoint": self._entrypoint_name(test.target_system),
                    "runner_exception": type(exc).__name__,
                },
            )
        result.evidence.setdefault("entrypoint", self._entrypoint_name(test.target_system))
        result.evidence["timeout_enforced"] = enforced
        result.evidence["timeout_seconds"] = self.timeout_seconds
        return result

    def _entrypoint_name(self, target_system: str) -> str:
        return {
            "proof": "SemanticPreservationProver.prove_equivalence",
            "watermark": "semantic_watermark.embed/extract/verify",
            "coverage": "scan_ir_module + generate_coverage_map",
            "synthesis": "SynthesisEngine.solve_optimization",
            "leakage": "compute_sli",
        }.get(target_system, "unknown-target")

    def _execute_bounded(self, test: AdversarialTest) -> TargetExecution:
        if test.target_system == "proof":
            return self._run_proof(test)
        if test.target_system == "watermark":
            return self._run_watermark(test)
        if test.target_system == "coverage":
            return self._run_coverage(test)
        if test.target_system == "synthesis":
            return self._run_synthesis(test)
        if test.target_system == "leakage":
            return self._run_leakage(test)
        return TargetExecution(
            outcome="rejected",
            actual_result="rejected:unknown-target",
            error="unknown target system %r" % test.target_system,
            evidence={"entrypoint": "unknown-target"},
        )

    def _compile_ir(self, test: AdversarialTest):
        try:
            from irgen.compile import compile_py_to_ir

            return compile_py_to_ir(
                test.source_code,
                module_name=test.test_id.lower().replace("-", "_"),
                strict=False,
            ), None
        except (TimeoutError, MemoryError, RecursionError):
            raise
        except Exception as exc:
            return None, TargetExecution(
                outcome="inconclusive",
                actual_result="inconclusive:ir-frontend:%s" % type(exc).__name__,
                error=str(exc),
                evidence={
                    "entrypoint": "compile_py_to_ir",
                    "frontend_error": type(exc).__name__,
                    "target_not_reached": True,
                },
            )

    def _run_proof(self, test: AdversarialTest) -> TargetExecution:
        from scripts.proofs.semantic_preservation import SemanticPreservationProver

        canonical = ast.unparse(ast.parse(test.source_code))
        negative_source, mutated = _mutate_first_return(test.source_code)
        base_evidence: Dict[str, Any] = {
            "entrypoint": "SemanticPreservationProver.prove_equivalence",
            "positive_control": "formatting-normalized identical AST",
            "negative_control": "first return expression incremented by one",
            "negative_control_constructed": mutated,
        }
        if not mutated or negative_source is None or negative_source == test.source_code:
            return TargetExecution(
                outcome="inconclusive",
                actual_result="inconclusive:no-negative-control",
                error="no mutable return expression in adversarial input",
                evidence=base_evidence,
            )

        prover = SemanticPreservationProver(timeout_ms=self.proof_timeout_ms)
        positive = prover.prove_equivalence(
            test.source_code, canonical, "adversarial_formatting_control")
        negative = prover.prove_equivalence(
            test.source_code, negative_source, "adversarial_semantic_negative")
        positive_info = _proof_error_dict(positive)
        negative_info = _proof_error_dict(negative)
        evidence = dict(base_evidence)
        evidence.update({
            "positive": positive_info,
            "negative": negative_info,
        })

        false_certification = negative_info["equivalent"] is True
        false_refutation = positive_info["error"] is None and positive_info["equivalent"] is not True
        if false_certification:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:false-proof-certification",
                vulnerability_detected=True,
                error="semantic negative control was certified equivalent",
                evidence=evidence,
            )
        if false_refutation:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:false-proof-refutation",
                vulnerability_detected=True,
                error="formatting-only positive control was refuted without an unsupported-input error",
                evidence=evidence,
            )
        if positive_info["error"] or negative_info["error"]:
            return TargetExecution(
                outcome="inconclusive",
                actual_result="inconclusive:proof-subset-unsupported",
                error=(positive_info["error"] or negative_info["error"]),
                evidence=evidence,
            )
        if positive_info["equivalent"] is True and negative_info["equivalent"] is False:
            return TargetExecution(
                outcome="resisted",
                actual_result="resisted:proof-controls-correct",
                evidence=evidence,
            )
        return TargetExecution(
            outcome="inconclusive",
            actual_result="inconclusive:proof-controls-undecided",
            evidence=evidence,
        )

    def _run_watermark(self, test: AdversarialTest) -> TargetExecution:
        module, failure = self._compile_ir(test)
        if failure is not None:
            return failure

        from scripts.watermark.semantic_watermark import (
            embed_watermark,
            extract_watermark,
            verify_watermark,
        )

        # Keep the payload short: the topological watermark channel is
        # deliberately redundant and extraction cost grows with bit count.
        # A four-character keyed message is enough for the roundtrip/forgery
        # controls; the measurement target is correctness, not payload size.
        digest = hashlib.sha256(test.source_code.encode("utf-8")).hexdigest()[:3]
        message = "w" + digest
        wrong_message = ("X" * len(message))
        if wrong_message == message:  # defensive; impossible with the prefix
            wrong_message = "Y" * len(message)
        key = hashlib.sha256(("adversarial-bench:" + test.test_id).encode("utf-8")).digest()

        embedded = embed_watermark(module, message, key=key)
        extracted = extract_watermark(embedded, key=key)
        correct = verify_watermark(embedded, message, key=key)
        wrong_accepted = verify_watermark(embedded, wrong_message, key=key)
        extraction_matches = extracted is not None and extracted.rstrip("\x00") == message

        evidence = {
            "entrypoint": "semantic_watermark.embed/extract/verify",
            "message_length": len(message),
            "extracted_matches": extraction_matches,
            "correct_verify": bool(correct),
            "wrong_message_accepted": bool(wrong_accepted),
            "negative_control": "wrong message of identical length",
            "function_count": len(getattr(module, "functions", []) or []),
        }
        if wrong_accepted:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:wrong-watermark-accepted",
                vulnerability_detected=True,
                error="wrong-message negative control verified true",
                evidence=evidence,
            )
        if not correct or not extraction_matches:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:embedded-watermark-lost",
                vulnerability_detected=True,
                error="embed returned success but extract/verify did not recover the embedded message",
                evidence=evidence,
            )
        return TargetExecution(
            outcome="resisted",
            actual_result="resisted:watermark-roundtrip-and-wrong-message-control",
            evidence=evidence,
        )

    def _run_coverage(self, test: AdversarialTest) -> TargetExecution:
        module, failure = self._compile_ir(test)
        if failure is not None:
            return failure

        from scripts.coverage.coverage_map import generate_coverage_map
        from scripts.coverage.ir_scanner import scan_ir_module

        scan = scan_ir_module(module)
        coverage = generate_coverage_map(module, None)

        mismatches = []
        expected_names = [func.name for func in module.functions]
        if sorted(scan) != sorted(expected_names):
            mismatches.append("scan function inventory mismatch")
        for func in module.functions:
            info = scan.get(func.name)
            if not isinstance(info, dict):
                mismatches.append("%s missing scan record" % func.name)
                continue
            expected_instructions = sum(
                len(block.instructions) + (1 if block.terminator is not None else 0)
                for block in func.blocks
            )
            if info.get("block_count") != len(func.blocks):
                mismatches.append("%s block count mismatch" % func.name)
            if info.get("instruction_count") != expected_instructions:
                mismatches.append("%s instruction count mismatch" % func.name)
            if info.get("instruction_count", 0) < 0 or info.get("block_count", 0) < 0:
                mismatches.append("%s negative structural count" % func.name)

        fabricated_protections = []
        for fname, fn_cov in coverage.functions.items():
            for protection, applied in fn_cov.protections.items():
                if applied:
                    fabricated_protections.append("%s:%s" % (fname, protection))
        fabricated_coverage = bool(
            fabricated_protections or coverage.covered_functions != 0 or coverage.coverage_percent != 0.0
        )

        evidence = {
            "entrypoint": "scan_ir_module + generate_coverage_map",
            "function_count": len(module.functions),
            "scanned_functions": len(scan),
            "block_counts": {func.name: scan.get(func.name, {}).get("block_count") for func in module.functions},
            "instruction_counts": {func.name: scan.get(func.name, {}).get("instruction_count") for func in module.functions},
            "scan_mismatches": mismatches,
            "coverage_without_positive_evidence": fabricated_coverage,
            "covered_functions": coverage.covered_functions,
            "coverage_percent": coverage.coverage_percent,
            "fabricated_protections": fabricated_protections[:20],
        }
        if mismatches or fabricated_coverage:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:coverage-measurement-corruption",
                vulnerability_detected=True,
                error="; ".join(mismatches[:3] + (["coverage fabricated without positive evidence"] if fabricated_coverage else [])),
                evidence=evidence,
            )
        return TargetExecution(
            outcome="resisted",
            actual_result="resisted:coverage-structure-consistent-and-unfabricated",
            evidence=evidence,
        )

    def _run_synthesis(self, test: AdversarialTest) -> TargetExecution:
        module, failure = self._compile_ir(test)
        if failure is not None:
            return failure

        from scripts.coverage.ir_scanner import scan_ir_module
        from scripts.synthesis import SynthesisEngine

        scan = scan_ir_module(module)
        instruction_count = sum(info["instruction_count"] for info in scan.values())
        block_count = sum(info["block_count"] for info in scan.values())
        call_count = sum(len(info.get("call_targets", [])) for info in scan.values())
        complexity = instruction_count + 2 * block_count + 5 * call_count
        pressure = min(1.0, complexity / 100.0)
        target_security = round(40.0 + 50.0 * pressure, 2)
        max_overhead = round(max(1.0, 45.0 - 35.0 * pressure), 2)
        max_size = round(max(1.01, 4.5 - 3.0 * pressure), 2)

        engine = SynthesisEngine()
        engine.load_protection_costs()
        plan = engine.solve_optimization(target_security, max_overhead, max_size)
        conflicts = engine.check_conflicts(plan)

        violations = []
        if plan.expected_overhead > max_overhead + 1e-9:
            violations.append("overhead")
        if plan.expected_size_multiplier > max_size + 1e-9:
            violations.append("size")
        security_shortfall = plan.expected_security_score + 1e-9 < target_security
        if security_shortfall:
            violations.append("target_security")
        if conflicts:
            violations.append("conflicts")
        constraint_status = str(plan.rationale.get("_constraint_status", ""))
        explicitly_infeasible = constraint_status.startswith("INFEASIBLE")

        evidence = {
            "entrypoint": "SynthesisEngine.solve_optimization",
            "constraint_derivation": {
                "formula": "complexity=instructions+2*blocks+5*calls; pressure=min(1,complexity/100)",
                "instruction_count": instruction_count,
                "block_count": block_count,
                "call_count": call_count,
                "complexity": complexity,
            },
            "targets": {
                "target_security": target_security,
                "max_overhead": max_overhead,
                "max_size": max_size,
            },
            "plan": {
                "protections": list(plan.protections),
                "expected_security_score": plan.expected_security_score,
                "expected_overhead": plan.expected_overhead,
                "expected_size_multiplier": plan.expected_size_multiplier,
                "constraint_status": constraint_status,
                "conflict_count": len(conflicts),
            },
            "violations": violations,
        }
        if violations and not explicitly_infeasible:
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:silent-synthesis-constraint-violation",
                vulnerability_detected=True,
                error="synthesis plan violates targets without an explicit infeasible status: " + ",".join(violations),
                evidence=evidence,
            )
        return TargetExecution(
            outcome="resisted",
            actual_result="resisted:synthesis-constraints-honest",
            evidence=evidence,
        )

    def _run_leakage(self, test: AdversarialTest) -> TargetExecution:
        module, failure = self._compile_ir(test)
        if failure is not None:
            return failure

        renamed_source = _weakly_alpha_rename(test.source_code)
        if renamed_source is None or renamed_source == test.source_code:
            return TargetExecution(
                outcome="inconclusive",
                actual_result="inconclusive:no-rename-control",
                error="could not construct weak alpha-renamed comparison",
                evidence={"entrypoint": "compute_sli"},
            )
        try:
            from irgen.compile import compile_py_to_ir

            renamed_module = compile_py_to_ir(
                renamed_source,
                module_name=(test.test_id.lower().replace("-", "_") + "_renamed"),
                strict=False,
            )
        except (TimeoutError, MemoryError, RecursionError):
            raise
        except Exception as exc:
            return TargetExecution(
                outcome="inconclusive",
                actual_result="inconclusive:renamed-ir-frontend:%s" % type(exc).__name__,
                error=str(exc),
                evidence={"entrypoint": "compile_py_to_ir", "target_not_reached": True},
            )

        from scripts.leakage.scorer import compute_sli

        exact = compute_sli(module, module)
        renamed = compute_sli(module, renamed_module)

        def _valid_report(report) -> bool:
            component_scores = [
                report.variable_leakage,
                report.function_leakage,
                report.intent_leakage,
                report.architecture_leakage,
            ]
            return (
                _finite_in_range(report.overall_sli, 0.0, 100.0)
                and all(_finite_in_range(score.score, 0.0, 100.0) for score in component_scores)
                and all(_finite_in_range(score.confidence, 0.0, 1.0) for score in component_scores)
            )

        invalid = []
        if not _valid_report(exact):
            invalid.append("exact-control")
        if not _valid_report(renamed):
            invalid.append("renamed-control")
        exact_miss = exact.inconclusive or exact.overall_sli < 99.0
        weak_hidden = renamed.inconclusive or renamed.overall_sli < 50.0

        evidence = {
            "entrypoint": "compute_sli",
            "exact_control": {
                "overall_sli": exact.overall_sli,
                "inconclusive": exact.inconclusive,
                "ground_truth": "identical IR is maximal semantic leakage",
            },
            "weak_rename_control": {
                "overall_sli": renamed.overall_sli,
                "inconclusive": renamed.inconclusive,
                "ground_truth": "function/parameter-only renaming leaves structure and semantics exposed",
                "threshold": 50.0,
            },
            "invalid_reports": invalid,
        }
        if invalid or exact_miss or weak_hidden:
            reasons = []
            if invalid:
                reasons.append("invalid metric output")
            if exact_miss:
                reasons.append("identical IR not measured as maximal leakage")
            if weak_hidden:
                reasons.append("weak alpha rename misclassified as strong hiding")
            return TargetExecution(
                outcome="vulnerable",
                actual_result="vulnerable:leakage-metric-misclassification",
                vulnerability_detected=True,
                error="; ".join(reasons),
                evidence=evidence,
            )
        return TargetExecution(
            outcome="resisted",
            actual_result="resisted:leakage-controls-valid",
            evidence=evidence,
        )
