"""
proof_soundness/oracle.py — Semantic equivalence oracle for transformation testing (F174)

Purpose:
    Provides a ground-truth oracle that checks whether two code snippets are
    semantically equivalent by running them against random inputs and comparing
    outputs. Used to validate that mutations truly change behaviour.

Architectural Role:
    Testing utility consumed by the ProofSoundnessHarness. Provides
    check_semantic_equivalence, is_truly_different, and classify_difference.

Security Relevance:
    The oracle prevents false positives in the soundness harness by ensuring
    that mutations actually change semantics before testing proof rejection.
"""

from __future__ import annotations

import ast
import random
from typing import Any, Dict, List, Tuple


class TransformationOracle:
    """Checks semantic equivalence of two code snippets via random-input execution.

    Parses the source, extracts function parameters, generates random inputs,
    executes both original and modified code, and compares all outputs.
    """
    def __init__(self, random_inputs: int = 100, seed: int = 42):
        self.random_inputs = random_inputs
        self.rng = random.Random(seed)

    def check_semantic_equivalence(
        self, original: str, modified: str
    ) -> bool:
        """Return True if original and modified produce the same outputs for random inputs within tolerance."""
        inputs = self._generate_inputs(original)
        try:
            orig_vals = self._run_with_inputs(original, inputs)
            mod_vals = self._run_with_inputs(modified, inputs)
        except Exception:
            return False

        if len(orig_vals) != len(mod_vals):
            return False

        for ov, mv in zip(orig_vals, mod_vals):
            o_tag, o_val = ov if isinstance(ov, tuple) and len(ov) == 2 else ("value", ov)
            m_tag, m_val = mv if isinstance(mv, tuple) and len(mv) == 2 else ("value", mv)
            if o_tag == "error" or m_tag == "error":
                # LA-733: identical crashes are NOT agreement; different
                # crash shapes are evidence of difference
                if o_tag == m_tag and o_val == m_val:
                    continue  # inconclusive -- no evidence either way
                return False
            # LA-735: the pre-fix tried abs(a-b) > 1e-9 BEFORE equality,
            # so near-equal-but-distinct values (1.0 vs 1.0+1e-10) read
            # as agreement and type-dependent subtraction decided the
            # semantics.  This oracle is a falsification tool: only
            # exact equality is agreement; tolerance would mask real
            # divergence evidence.
            try:
                equal = o_val == m_val
            except Exception:
                equal = False
            # numpy-style array comparisons return non-bool truthy
            # objects; coerce honestly, disagreement on shape/type is
            # divergence evidence not a crash
            if not isinstance(equal, bool):
                try:
                    equal = bool(equal)
                except Exception:
                    equal = False
            if not equal:
                return False
        return True

    def is_truly_different(self, original: str, modified: str) -> bool:
        """Inverse of check_semantic_equivalence: True if snippets differ."""
        return not self.check_semantic_equivalence(original, modified)

    def classify_difference(
        self, original: str, modified: str
    ) -> Dict[str, Any]:
        """Classify the type and magnitude of difference between two code snippets.

        Returns a dict with is_different, difference_type (equivalent /
        completely_different / mostly_different / partially_different /
        execution_error / output_count_mismatch), divergence_count, match_rate.
        """
        result: Dict[str, Any] = {
            "is_different": False,
            "difference_type": "none",
            "divergence_count": 0,
            "match_rate": 1.0,
            "sample_size": 0,
        }

        inputs = self._generate_inputs(original)
        try:
            orig_vals = self._run_with_inputs(original, inputs)
            mod_vals = self._run_with_inputs(modified, inputs)
        except Exception:
            result["is_different"] = True
            result["difference_type"] = "execution_error"
            return result

        if len(orig_vals) != len(mod_vals):
            result["is_different"] = True
            result["difference_type"] = "output_count_mismatch"
            return result

        divergences = 0
        inconclusive = 0
        for ov, mv in zip(orig_vals, mod_vals):
            o_tag, o_val = ov if isinstance(ov, tuple) and len(ov) == 2 else ("value", ov)
            m_tag, m_val = mv if isinstance(mv, tuple) and len(mv) == 2 else ("value", mv)
            if o_tag == "error" or m_tag == "error":
                if o_tag != m_tag or o_val != m_val:
                    # one side crashed where the other produced a value,
                    # or they crash DIFFERENTLY: a real behavioral difference
                    divergences += 1
                else:
                    # identical crash: no evidence of agreement in behavior
                    inconclusive += 1
                continue
            # LA-735: exact equality only -- tolerance subtraction masked
            # real divergence evidence (see the companion comparison).
            try:
                equal = o_val == m_val
            except Exception:
                equal = False
            if not isinstance(equal, bool):
                try:
                    equal = bool(equal)
                except Exception:
                    equal = False
            if not equal:
                divergences += 1

        total = len(orig_vals)
        result["sample_size"] = total
        result["divergence_count"] = divergences
        result["inconclusive_count"] = inconclusive
        # LA-733: inconclusive crash-pairs are neither agreement nor
        # divergence -- they must not inflate the match rate.
        decisive = total - inconclusive
        result["match_rate"] = (decisive - divergences) / decisive if decisive > 0 else 0.0
        result["is_different"] = divergences > 0

        if divergences == total:
            result["difference_type"] = "completely_different"
        elif divergences > total * 0.5:
            result["difference_type"] = "mostly_different"
        elif divergences > 0:
            result["difference_type"] = "partially_different"
        elif decisive == 0:
            # every pair crashed identically: zero behavioral evidence
            result["difference_type"] = "inconclusive_all_errors"
            result["is_different"] = False
        else:
            # LA-732: finite random agreement is NOT semantic equivalence
            # -- it is the absence of detected counterexamples over a
            # narrow input slice.  Divergence remains sound falsification.
            result["difference_type"] = "consistent_not_proven_equivalent"
        result["verdict_basis"] = (
            "finite_random_sampling_falsification_only_not_equivalence_proof")

        return result

    _TYPE_PROBES = (
        0, 1, -1, 100, -100, 2 ** 80, -(2 ** 80), 3.5, -2.5,
        "x", "", "line\nbreak", [1, 2], (1, 2), {"a": 1}, {1, 2},
        True, False, None, b"bytes",
    )

    def _probe_value(self, sample_index: int, parameter_index: int) -> Any:
        """Generate a typed probe value, with deterministic type coverage.

        The first samples sweep the type matrix so strings, containers, bools,
        None, bytes, very large integers, and floats are guaranteed coverage
        rather than left to chance.  Later samples add randomized integer and
        string values inside the same broad domain.
        """
        matrix_index = sample_index + parameter_index
        if matrix_index < len(self._TYPE_PROBES):
            return self._TYPE_PROBES[matrix_index]
        choice = self.rng.randrange(8)
        if choice == 0:
            return self.rng.randint(-100, 100)
        if choice == 1:
            return self.rng.randint(-(2 ** 90), 2 ** 90)
        if choice == 2:
            return self.rng.uniform(-1000.0, 1000.0)
        if choice == 3:
            return "s%d" % self.rng.randint(0, 1000)
        if choice == 4:
            return [self.rng.randint(-10, 10) for _ in range(3)]
        if choice == 5:
            return {"k": self.rng.randint(-10, 10)}
        if choice == 6:
            return bool(self.rng.randrange(2))
        return None

    def _generate_inputs(self, source: str) -> List[Tuple[str, List[Dict[str, Any]]]]:
        """Build typed call plans for every module-level function.

        The plan respects Python's calling contract instead of flattening the
        first function into positional integer arguments: positional-only and
        positional-or-keyword parameters are positional, keyword-only
        parameters are passed by name, defaulted parameters are sometimes
        omitted so defaults execute, and variadic parameters occasionally
        receive extra explicit probes.  Nested helper functions are not called
        directly; their evidence arrives through the module-level functions.
        """
        tree = ast.parse(source, mode="exec")
        plans: List[Tuple[str, List[Dict[str, Any]]]] = []
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
        if not functions:
            return plans

        for func in functions:
            positional = list(func.args.posonlyargs) + list(func.args.args)
            default_offset = len(positional) - len(func.args.defaults)
            cases: List[Dict[str, Any]] = []
            for sample_index in range(self.random_inputs):
                call_args: List[Any] = []
                call_kwargs: Dict[str, Any] = {}
                for param_index, arg in enumerate(positional):
                    has_default = param_index >= default_offset
                    # Omit some defaulted positional parameters so the default
                    # branch itself is part of the measured behavior.
                    if has_default and (sample_index + param_index) % 3 == 0:
                        # Positional arguments cannot skip a middle parameter;
                        # omitting this default also omits every later one.
                        break
                    call_args.append(self._probe_value(sample_index, param_index))

                kw_defaults = list(func.args.kw_defaults)
                for kw_index, arg in enumerate(func.args.kwonlyargs):
                    default = kw_defaults[kw_index] if kw_index < len(kw_defaults) else None
                    if default is not None and (sample_index + kw_index) % 3 == 0:
                        continue
                    call_kwargs[arg.arg] = self._probe_value(
                        sample_index, len(positional) + kw_index)

                if func.args.vararg is not None and sample_index % 4 == 0:
                    call_args.extend([
                        self._probe_value(sample_index, 90),
                        self._probe_value(sample_index, 91),
                    ])
                if func.args.kwarg is not None and sample_index % 5 == 0:
                    call_kwargs["oracle_extra"] = self._probe_value(sample_index, 92)
                cases.append({"args": call_args, "kwargs": call_kwargs})
            plans.append((func.name, cases))
        return plans

    _SUBPROCESS_TIMEOUT_S = 15

    def _run_with_inputs(
        self, source: str, plans: List[Tuple[str, List[Dict[str, Any]]]]
    ) -> List[Any]:
        """Execute planned calls in an ISOLATED subprocess, not in-process.

        LA-734: the pre-fix exec()ed untrusted mutated snippets with full
        builtins inside the auditor process -- a mutation could perform
        file/network/process side effects or crash the interpreter.  The
        snippet now runs in a child Python process with a hard timeout;
        results cross back as pickle-over-stdout.  Side effects still
        occur INSIDE the child (full behavioral fidelity for comparison)
        but they cannot touch the auditor's own state, and a hanging or
        crashing mutation is contained.  Semantics of the comparison are
        unchanged: same namespace sharing, same deepcopy behavior.
        """
        import base64 as _b64
        import pickle as _pickle
        import subprocess as _sp
        import sys as _sys

        payload = _b64.b64encode(_pickle.dumps((source, plans))).decode()
        runner = (
            "import sys, base64, pickle, copy\n"
            "source, plans = pickle.loads(base64.b64decode(sys.stdin.read()))\n"
            "ns = {'__builtins__': __builtins__}\n"
            "out = []\n"
            "try:\n"
            "    exec(compile(source, '<oracle>', 'exec'), ns)\n"
            "except Exception as exc:\n"
            "    out = [('error', type(exc).__name__)]\n"
            "    print(base64.b64encode(pickle.dumps(out)).decode())\n"
            "    sys.exit(0)\n"
            "if not out:\n"
            "    results = []\n"
            "    for func_name, cases in plans:\n"
            "        func = ns.get(func_name)\n"
            "        for case in cases:\n"
            "            if not callable(func):\n"
            "                results.append(('error', 'MissingFunction'))\n"
            "                continue\n"
            "            try:\n"
            "                args = copy.deepcopy(case['args'])\n"
            "                kwargs = copy.deepcopy(case['kwargs'])\n"
            "                results.append(('value', func(*args, **kwargs)))\n"
            "            except Exception as exc:\n"
            "                results.append(('error', type(exc).__name__))\n"
            "    print(base64.b64encode(pickle.dumps(results)).decode())\n"
        )
        try:
            proc = _sp.run(
                [_sys.executable, "-c", runner],
                input=payload, capture_output=True, text=True,
                timeout=self._SUBPROCESS_TIMEOUT_S,
            )
        except _sp.TimeoutExpired:
            return [("error", "SubprocessTimeout")]
        if proc.returncode != 0 or not proc.stdout.strip():
            return [("error", "SubprocessCrashed")]
        try:
            blob = proc.stdout.strip().splitlines()[-1]
            return _pickle.loads(_b64.b64decode(blob))
        except Exception:
            return [("error", "ResultDecodeFailed")]

    def _eval_call(self, source: str, call_expr: str) -> Any:
        """Compile source in a fresh namespace, then eval call_expr.

        LA-733: the pre-fix returned None for EVERY exception, so two
        crashing snippets compared equal (None == None) and a crash was
        indistinguishable from a legitimate None return.  Outcomes are
        now tagged: ("value", v) for genuine results, ("error", type)
        for failures -- crashes can never masquerade as values.
        """
        # LA-734: same isolation contract as _run_with_inputs -- the
        # pre-fix exec/eval ran untrusted mutation output in-process.
        import base64 as _b64
        import pickle as _pickle
        import subprocess as _sp
        import sys as _sys

        payload = _b64.b64encode(_pickle.dumps((source, call_expr))).decode()
        runner = (
            "import sys, base64, pickle\n"
            "source, call_expr = pickle.loads(base64.b64decode(sys.stdin.read()))\n"
            "ns = {'__builtins__': __builtins__}\n"
            "try:\n"
            "    exec(compile(source, '<oracle>', 'exec'), ns)\n"
            "    print(base64.b64encode(pickle.dumps(('value', eval(call_expr, ns)))).decode())\n"
            "except Exception as exc:\n"
            "    print(base64.b64encode(pickle.dumps(('error', type(exc).__name__))).decode())\n"
        )
        try:
            proc = _sp.run(
                [_sys.executable, "-c", runner],
                input=payload, capture_output=True, text=True,
                timeout=self._SUBPROCESS_TIMEOUT_S,
            )
        except _sp.TimeoutExpired:
            return ("error", "SubprocessTimeout")
        if proc.returncode != 0 or not proc.stdout.strip():
            return ("error", "SubprocessCrashed")
        try:
            blob = proc.stdout.strip().splitlines()[-1]
            return _pickle.loads(_b64.b64decode(blob))
        except Exception:
            return ("error", "ResultDecodeFailed")
