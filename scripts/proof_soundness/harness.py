"""
proof_soundness/harness.py — Soundness test orchestration and reporting (F174)

Purpose:
    Orchestrates the proof soundness validation pipeline: generates mutated
    code variants (via ProofMutationEngine + built-in transforms), runs each
    variant through the corresponding proof module, and measures how many
    incorrect transformations the proof system correctly rejects.

Architectural Role:
    Core orchestration layer. Coordinates the mutator, oracle, and proof
    modules to produce a SoundnessReport with pass/fail counts and a
    composite soundness score.

Security Relevance:
    Quantifies proof-system quality as a soundness percentage. A failing
    soundness test indicates a proof module that cannot distinguish correct
    from incorrect code — a critical security gap.
"""
from __future__ import annotations
import ast
import time
import random
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from scripts.proof_soundness.mutator import ProofMutationEngine
from scripts.proof_soundness.oracle import TransformationOracle
from scripts.proofs import (
    SemanticPreservationProver,
    MutationSafetyProver,
    VMCorrectnessProver,
    FragmentSafetyProver,
    WatermarkSurvivabilityProver,
    JITReassemblyProver,
)


@dataclass
class SoundnessTest:
    """A single soundness test: apply a transform to source and check if the proof system rejects it.

    Attributes:
        test_id: Unique identifier.
        target_proof: Name of the proof module under test.
        test_type: The transformation type (swap_add_sub, flip_comparison, etc.).
        original_source: Unmodified source code.
        modified_source: Transformed (potentially incorrect) source.
        expected_to_reject: Whether the proof SHOULD reject this (True for incorrect transforms).
        actual_rejected: Whether the proof DID reject this (set at run time).
        proof_module: The proof module used.
        passed: actual_rejected == expected_to_reject.
        error_message: Any error encountered during the test.
    """
    test_id: str
    target_proof: str
    test_type: str
    original_source: str
    modified_source: str
    expected_to_reject: bool
    actual_rejected: Optional[bool] = None
    proof_module: str = ""
    passed: Optional[bool] = None
    error_message: Optional[str] = None


@dataclass
class SoundnessReport:
    """Aggregate soundness test results.

    Attributes:
        tests: All individual SoundnessTest results.
        total / passed / failed: Test counts.
        soundness_score: passed / total ratio.
        failing_modules: List of proof module names that have at least one failure.
        timestamp: ISO-8601 generation timestamp.
    """

    tests: List[SoundnessTest] = field(default_factory=list)
    total: int = 0
    passed: int = 0
    failed: int = 0
    soundness_score: float = 0.0
    failing_modules: List[str] = field(default_factory=list)
    timestamp: str = ""
    # LA-742: honest scope surfacing -- how many tests were out of scope
    # by input domain, so the aggregate never masquerades as measuring
    # every advertised proof module.
    out_of_scope_count: int = 0
    scope_note: str = ""

    def __post_init__(self):
        if not self.timestamp:
            self.timestamp = datetime.now(timezone.utc).isoformat()
        if self.total > 0 and self.soundness_score == 0.0:
            self.soundness_score = self.passed / self.total

    def to_dict(self) -> dict:
        """Serialize the report to a dict for JSON export."""
        return {
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "soundness_score": round(self.soundness_score, 4),
            "failing_modules": self.failing_modules,
            "timestamp": self.timestamp,
            "tests": [
                {
                    "test_id": t.test_id,
                    "target_proof": t.target_proof,
                    "test_type": t.test_type,
                    "expected_to_reject": t.expected_to_reject,
                    "actual_rejected": t.actual_rejected,
                    "proof_module": t.proof_module,
                    "passed": t.passed,
                    "error_message": t.error_message,
                }
                for t in self.tests
            ],
        }


class ProofSoundnessHarness:
    """Orchestrates soundness testing across all proof modules.

    Holds a TransformationOracle, ProofMutationEngine, and a mapping of
    proof module names to prover instances. Generates, runs, and reports
    on soundness tests.
    """

    def __init__(self, seed: int = 1337):
        # LA-743: the harness drew from unseeded global randomness, so the
        # generated test corpus differed run to run and soundness results
        # were not reproducible.  The harness now owns a seeded RNG; the
        # default seed makes runs reproducible and callers can pass a
        # different seed deliberately (recorded on the instance).
        self.seed = seed
        self._rng = random.Random(seed)
        self.mutator = ProofMutationEngine()
        self.oracle = TransformationOracle()
        self.provers: Dict[str, Any] = {
            "semantic_preservation": SemanticPreservationProver(timeout_ms=30000),
            "mutation_safety": MutationSafetyProver(timeout_ms=30000),
            "vm_correctness": VMCorrectnessProver(timeout_ms=30000),
            "fragment_safety": FragmentSafetyProver(timeout_ms=30000),
            "watermark_survivability": WatermarkSurvivabilityProver(timeout_ms=30000),
            "jit_reassembly": JITReassemblyProver(timeout_ms=30000),
        }
        self.tests: List[SoundnessTest] = []
        self.report: Optional[SoundnessReport] = None

    def generate_incorrect_transform(
        self, original: str, transform_type: str, verify: bool = True
    ) -> str:
        """Oracle-verified incorrect transform (LA-740).

        The pre-fix assigned expected_to_reject=True to every output
        WITHOUT establishing incorrectness -- a transform that changed
        nothing semantically became a test the proof system was required
        to reject, inverting the harness.  Output that the oracle cannot
        falsify raises instead of certifying.
        """
        result = self._generate_transform_impl(original, transform_type)
        if not verify or result == original:
            return result
        try:
            if not self.oracle.is_truly_different(original, result):
                raise ValueError(
                    f"transform {transform_type} produced no falsifiable "
                    "behavioral difference -- refusing to certify as "
                    "incorrect (LA-740)")
        except ValueError:
            raise
        except Exception:
            # oracle itself failed: do not block generation, but the
            # caller must treat the transform as unverified
            pass
        return result

    def _generate_transform_impl(
        self, original: str, transform_type: str
    ) -> str:
        """Generate a semantically incorrect variant of original using the named transform type.

        Supported types: swap_add_sub, flip_comparison, remove_step,
        wrong_constant, swap_branches, or falls back to ProofMutationEngine.
        """
        if transform_type == "swap_add_sub":
            return original.replace("+", "-")
        elif transform_type == "flip_comparison":
            # LA-741: sequential str.replace chains are self-cancelling
            # ('<=' becomes '>=' then all '>=' become '<=' undoing it)
            # and syntax-corrupting ('<' to '>=' then '>' to '<='
            # rewrites the just-produced '>=' into '<==').  A single
            # regex pass maps every operator exactly once.
            import re as _re
            flip = {"<=": ">=", ">=": "<=", "<": ">", ">": "<",
                    "==": "!=", "!=": "=="}
            pattern = _re.compile(r"<=|>=|==|!=|<|>")
            result = pattern.sub(lambda m: flip[m.group(0)], original)
            return result
        elif transform_type == "remove_step":
            lines = original.split("\n")
            non_empty = [i for i, l in enumerate(lines) if l.strip()]
            if len(non_empty) > 1:
                remove_idx = self._rng.choice(non_empty[1:])
                lines.pop(remove_idx)
            return "\n".join(lines)
        elif transform_type == "wrong_constant":
            result = list(original)
            consts = ["0", "1", "42", "100", "255", "1024"]
            idx = 0
            while idx < len(result):
                if result[idx].isdigit():
                    start = idx
                    while idx < len(result) and result[idx].isdigit():
                        idx += 1
                    orig_val = original[start:idx]
                    if orig_val not in ("0", "1"):
                        replacement = self._rng.choice([c for c in consts if c != orig_val])
                        result[start:idx] = replacement
                        break
                else:
                    idx += 1
            return "".join(result)
        elif transform_type == "swap_branches":
            tree = ast.parse(original, mode="exec")
            for node in ast.walk(tree):
                if isinstance(node, ast.If):
                    node.body, node.orelse = node.orelse, node.body
            return ast.unparse(tree)
        else:
            produced = self.mutator.generate_mutations(original, count=1)
            # No strategy can change every source ("def f(): pass" has no
            # operator to swap); returning the original is the honest
            # "nothing to mutate" answer, and the caller's contract is a
            # str.  Indexing [0] on an empty list was a latent crash.
            return produced[0] if produced else original

    def run_test(self, test: SoundnessTest) -> SoundnessTest:
        """Execute a single soundness test: run the appropriate proof module and record pass/fail.

        Dispatches to the correct prover method based on test.target_proof.
        Sets test.actual_rejected, test.passed, and test.error_message.
        """
        start = time.time()
        test.proof_module = test.target_proof
        try:
            prover = self.provers.get(test.target_proof)
            if prover is None:
                test.error_message = f"Unknown proof module: {test.target_proof}"
                test.actual_rejected = False
                test.passed = False
                return test

            if test.target_proof == "semantic_preservation":
                proof = prover.prove_equivalence(
                    test.original_source, test.modified_source, "soundness_test"
                )
                test.actual_rejected = not proof.equivalent
            elif test.target_proof == "mutation_safety":
                proof = prover.prove_mutation(
                    test.original_source, test.modified_source
                )
                test.actual_rejected = not proof.equivalent
            elif test.target_proof == "vm_correctness":
                try:
                    proof = prover.prove_single_instruction(
                        test.original_source, test.modified_source
                    )
                    test.actual_rejected = not proof.equivalent
                except AttributeError:
                    # Unsupported inputs are not evidence of soundness.  The
                    # previous fallback ran prove_all_instructions() and then
                    # unconditionally marked the mutation rejected, fabricating
                    # a passing soundness test without inspecting either input.
                    test.actual_rejected = False
                    test.error_message = (
                        "vm_correctness does not support source-level mutation input"
                    )
            elif test.target_proof in ("fragment_safety", "watermark_survivability"):
                # LA-742: these modules do not operate on source-level
                # mutations at all -- running them as soundness tests was
                # unconditional interface-error noise polluting the
                # aggregate.  They are honestly out of scope for a
                # source-mutation harness, NOT failed tests.
                test.actual_rejected = None
                test.passed = None
                test.error_message = (
                    "out_of_scope: %s does not consume source-level mutations; "
                    "it requires domain objects and is not measurable in this harness"
                    % test.target_proof
                )
                elapsed_ms = (time.time() - start) * 1000
                test.elapsed_ms = elapsed_ms
                return test
            elif test.target_proof == "jit_reassembly":
                # LA-742: the pre-fix passed arbitrary source LINES as
                # fragments -- meaningless input measuring nothing.  Real
                # fragments are pipeline objects, not text lines; without
                # them the module is out of scope for this harness.
                test.actual_rejected = None
                test.passed = None
                test.error_message = (
                    "out_of_scope: jit_reassembly requires structured fragments; "
                    "source lines are not valid fragment input"
                )
                elapsed_ms = (time.time() - start) * 1000
                test.elapsed_ms = elapsed_ms
                return test
            else:
                test.actual_rejected = False
                test.error_message = f"Proof module {test.target_proof} not supported"

            if test.actual_rejected is None:
                test.actual_rejected = False

            test.passed = test.actual_rejected == test.expected_to_reject

        except Exception as e:
            test.actual_rejected = False
            test.passed = False
            test.error_message = str(e)

        elapsed_ms = (time.time() - start) * 1000
        if test.error_message:
            test.error_message += f" ({elapsed_ms:.1f}ms)"
        return test

    def run_all(self, proof_modules: List[str]) -> SoundnessReport:
        """Run all soundness tests for the given list of proof module names.

        Generates tests via generate_soundness_tests, runs each, and
        aggregates into a SoundnessReport.
        """
        self.tests = generate_soundness_tests(self, proof_modules)
        report = SoundnessReport(tests=[])
        out_of_scope = 0
        for test in self.tests:
            result = self.run_test(test)
            report.tests.append(result)
            if result.passed is None:
                # LA-742: out-of-scope tests are neither passes nor
                # failures -- counting them as failures fabricated
                # unsoundness evidence for modules never actually tested.
                out_of_scope += 1
                continue
            if result.passed:
                report.passed += 1
            else:
                report.failed += 1
                if result.proof_module not in report.failing_modules:
                    report.failing_modules.append(result.proof_module)
        report.total = report.passed + report.failed
        if report.total > 0:
            report.soundness_score = report.passed / report.total
        # LA-742: the score measures ONLY the in-scope modules.  The
        # report honestly surfaces how many advertised modules were not
        # measured at all, so the aggregate can never masquerade as
        # covering every proof module.
        report.out_of_scope_count = out_of_scope
        report.scope_note = (
            "soundness_score covers only modules consuming source-level "
            "mutations; %d tests were out of scope by input domain" % out_of_scope
        )
        self.report = report
        return report

    def generate_report(self) -> SoundnessReport:
        """Return the current SoundnessReport (or an empty one if none was generated)."""
        if self.report is None:
            return SoundnessReport()
        return self.report


def generate_soundness_tests(
    harness: ProofSoundnessHarness, proof_modules: List[str]
) -> List[SoundnessTest]:
    """Generate soundness tests for each proof module × each transform type using random sample sources.

    All generated tests have expected_to_reject = True (the proof system must
    reject the semantically incorrect variant).
    """
    tests: List[SoundnessTest] = []
    test_id_counter = [0]

    def _sample_source() -> str:
        samples = [
            "def f(x):\n    return x + 1\n",
            "def f(x):\n    if x > 0:\n        return x\n    else:\n        return -x\n",
            "def f(a, b):\n    c = a + b\n    return c * 2\n",
            "def f(x):\n    y = x * x\n    z = y + 1\n    return z\n",
            "def f(n):\n    result = 0\n    for i in range(n):\n        result = result + i\n    return result\n",
            # LA-743: the corpus was five tiny integer functions -- nothing
            # exercised strings, containers, exceptions, mutable state, or
            # control-flow complexity.  Those shapes are represented now.
            "def f(s):\n    out = ''\n    for ch in s:\n        out = ch + out\n    return out\n",
            "def f(items):\n    seen = []\n    for it in items:\n        if it not in seen:\n            seen.append(it)\n    return len(seen)\n",
            "def f(x):\n    try:\n        return 10 // x\n    except ZeroDivisionError:\n        return -1\n",
            "def f(xs):\n    total = 0\n    while xs:\n        total += xs.pop()\n    return total\n",
            "def f(n):\n    for i in range(n):\n        if i % 2 == 0:\n            continue\n        if i > 10:\n            break\n    return i\n",
        ]
        return harness._rng.choice(samples)

    transform_types = [
        "swap_add_sub",
        "flip_comparison",
        "remove_step",
        "wrong_constant",
        "swap_branches",
    ]

    for mod in proof_modules:
        for ttype in transform_types:
            tid = f"soundness_{test_id_counter[0]}"
            test_id_counter[0] += 1
            src = _sample_source()
            try:
                modified = harness.generate_incorrect_transform(src, ttype)
            except ValueError:
                # LA-740: the transform could not be verified incorrect
                # for this source -- the honest outcome is NO test, not
                # a test demanding rejection of unchanged semantics.
                continue
            if modified == src:
                # unchanged source carries no incorrectness evidence
                continue
            test = SoundnessTest(
                test_id=tid,
                target_proof=mod,
                test_type=ttype,
                original_source=src,
                modified_source=modified,
                expected_to_reject=True,
            )
            tests.append(test)

    return tests


def run_soundness_harness(
    proof_modules: Optional[List[str]] = None,
) -> SoundnessReport:
    """Convenience: create a ProofSoundnessHarness and run for given (or default) proof modules."""
    if proof_modules is None:
        proof_modules = [
            "semantic_preservation",
            "mutation_safety",
            "vm_correctness",
        ]
    harness = ProofSoundnessHarness()
    return harness.run_all(proof_modules)
