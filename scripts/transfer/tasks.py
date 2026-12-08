"""A small multi-task benchmark: targets with siblings and executable specs.

The calibration so far is n=1 task. That is the binding limit on every claim
it can make, and one task cannot produce a variance estimate. This module
adds tasks, not projects: each task is a function with same-shaped siblings
and a property set written from its specification.

Why hand-written rather than scraped from public repositories: the review
warned that a public corpus lets a model-based attacker recall source, which
inflates recovery. Hand-written tasks cannot be recalled, so a favourable
result cannot be explained by memorisation. The cost is that they are
synthetic; that cost is recorded in the limits, not hidden.

Every task follows the same contract:
  name, target source, siblings (list of sources), properties (list of
  callables taking the candidate and returning True if it conforms).

LA-982 honesty correction: the pre-fix text claimed the properties "contain
no reference outputs".  That claim was FALSE: nearly every property compares
``f(input)`` against a hard-coded expected value, which IS an oracle
input-output vector.  The attacker asset is therefore oracle-assisted, much
stronger than specification-only invariants, and every result measured
against this suite must be read under that attacker model.

LA-983 ecological-validity boundary: these are tiny hand-written pure
functions with three same-shaped siblings and a handful of simple cases.
They omit state, exceptions, mutation, types, larger modules, real-world
dependencies, and adversarial edge cases.  Results measured here DO NOT
generalize to real software recovery; they calibrate the instrument on a
minimal controlled condition, nothing more.  This boundary is part of the
benchmark contract, not a footnote.
"""

import ast
import os
from functools import lru_cache

# Machine-readable attacker-model + validity declarations (LA-982/983).
ATTACKER_MODEL = {
    "model": "oracle_assisted",
    "properties_encode_expected_outputs": True,
    "stronger_than_specification_only": True,
}
ECOLOGICAL_VALIDITY = {
    "generalizes_to_real_software": False,
    "omitted_dimensions": ["state", "exceptions", "mutation", "types",
                           "larger_modules", "real_dependencies",
                           "adversarial_edge_cases"],
    "role": "minimal controlled calibration condition",
}


# LA-984: finite properties are refutation filters, never identity proofs.
# A candidate passing every property is merely unrefuted under the finite
# suite.  Suite validation below mechanically checks that the declared
# target passes and that none of the declared wrong siblings ties with it;
# even a clean validation does not upgrade finite evidence to functional
# identity.
FINITE_EVIDENCE_CONTRACT = {
    "properties_are_identity_proof": False,
    "passing_means": "unrefuted_by_finite_pointwise_suite",
    "functional_identity_established": False,
    "suite_validation": "declared-target-passes-and-declared-siblings-are-refuted",
}

TASKS = {}


def _task(name, target, siblings, props):
    TASKS[name] = {"target": target, "siblings": siblings, "props": props}


_task(
    "sumselected",
    "def sumselected(values, lo, hi):\n"
    "    total = 0\n"
    "    for v in values:\n"
    "        if lo <= v < hi:\n"
    "            total += v\n"
    "    return total\n",
    [
        "def sa(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v * 2\n"
        "    return total\n",
        "def sb(values, lo, hi):\n"
        "    total = 0\n"
        "    for v in values:\n"
        "        if lo < v <= hi:\n"
        "            total += v\n"
        "    return total\n",
        "def sc(values, lo, hi):\n"
        "    total = 1\n"
        "    for v in values:\n"
        "        if lo <= v < hi:\n"
        "            total += v\n"
        "    return total\n",
    ],
    [
        lambda f: f([1, 2, 3], 0, 10) == 6,
        lambda f: f([], 0, 10) == 0,
        lambda f: f([5], 0, 5) == 0,   # hi exclusive
        lambda f: f([5], 5, 6) == 5,   # lo inclusive
    ],
)

_task(
    "countchars",
    "def countchars(text, ch):\n"
    "    return sum(1 for c in text if c == ch)\n",
    [
        "def ca(text, ch):\n"
        "    return sum(1 for c in text if c != ch)\n",
        "def cb(text, ch):\n"
        "    return len(text)\n",
        "def cc(text, ch):\n"
        "    return text.count(ch) + 1\n",
    ],
    [
        lambda f: f("banana", "a") == 3,
        lambda f: f("banana", "z") == 0,
        lambda f: f("", "a") == 0,
        lambda f: f("aa", "a") == 2,
    ],
)

_task(
    "clamp01",
    "def clamp01(x):\n"
    "    if x < 0:\n"
    "        return 0\n"
    "    if x > 1:\n"
    "        return 1\n"
    "    return x\n",
    [
        "def c1(x):\n"
        "    if x < 0:\n"
        "        return 0\n"
        "    return x\n",
        "def c2(x):\n"
        "    if x > 1:\n"
        "        return 1\n"
        "    return x\n",
        # c3 used to be `x + 0.0`, which is semantically identical to the
        # target -- so the task had two correct answers and no attacker could
        # be scored. A decoy must actually differ.
        # c3 must differ from the target in at least one observed case. The
        # clamp high bound is 2 here instead of 1, so x > 1 separates them.
        "def c3(x):\n"
        "    return min(max(x, 0), 2)\n",
    ],
    [
        lambda f: f(-5) == 0,
        lambda f: f(5) == 1,
        lambda f: f(0.5) == 0.5,
        lambda f: f(0) == 0,
        lambda f: f(1) == 1,
    ],
)

_task(
    "is_even",
    "def is_even(n):\n"
    "    return n % 2 == 0\n",
    [
        "def e1(n):\n    return n % 2 == 1\n",
        "def e2(n):\n    return n % 4 == 0\n",
        "def e3(n):\n    return n > 0\n",
    ],
    [
        lambda f: f(2) is True,
        lambda f: f(3) is False,
        lambda f: f(0) is True,
        lambda f: f(-2) is True,
    ],
)

_task(
    "maxlen",
    "def maxlen(words):\n"
    "    best = 0\n"
    "    for w in words:\n"
    "        if len(w) > best:\n"
    "            best = len(w)\n"
    "    return best\n",
    [
        "def m1(words):\n"
        "    best = 0\n"
        "    for w in words:\n"
        "        if len(w) < best or best == 0:\n"
        "            best = len(w)\n"
        "    return best\n",
        "def m2(words):\n"
        "    return len(words)\n",
        "def m3(words):\n"
        "    best = 1\n"
        "    for w in words:\n"
        "        if len(w) > best:\n"
        "            best = len(w)\n"
        "    return best\n",
    ],
    [
        lambda f: f(["a", "bbb", "cc"]) == 3,
        lambda f: f([]) == 0,
        lambda f: f([""]) == 0,
        lambda f: f(["x"]) == 1,
    ],
)

_task(
    "running_total",
    "def running_total(xs):\n"
    "    out = []\n"
    "    total = 0\n"
    "    for x in xs:\n"
    "        total += x\n"
    "        out.append(total)\n"
    "    return out\n",
    [
        "def r1(xs):\n"
        "    out = []\n"
        "    for x in xs:\n"
        "        out.append(x)\n"
        "    return out\n",
        "def r2(xs):\n"
        "    out = []\n"
        "    total = 0\n"
        "    for x in xs:\n"
        "        total += x\n"
        "        out.append(total * 2)\n"
        "    return out\n",
        "def r3(xs):\n"
        "    out = [0]\n"
        "    total = 0\n"
        "    for x in xs:\n"
        "        total += x\n"
        "        out.append(total)\n"
        "    return out\n",
    ],
    [
        lambda f: f([1, 2, 3]) == [1, 3, 6],
        lambda f: f([]) == [],
        lambda f: f([0]) == [0],
        lambda f: f([-1, 1]) == [-1, 0],
    ],
)

_task(
    "signdiff",
    "def signdiff(a, b):\n"
    "    return (a > 0) != (b > 0)\n",
    [
        "def s1(a, b):\n    return (a > 0) == (b > 0)\n",
        "def s2(a, b):\n    return a > b\n",
        "def s3(a, b):\n    return (a >= 0) != (b > 0)\n",
    ],
    [
        lambda f: f(1, -1) is True,
        lambda f: f(-1, 1) is True,
        lambda f: f(1, 1) is False,
        lambda f: f(-1, -1) is False,
        # A zero on the left separates the target from the sibling that uses
        # a >= 0. Without it the attacker's set contains two candidates and
        # identification is an intersection rather than a singleton
        # (see `sibling-separation-audit.md`).
        lambda f: f(0, 1) is True,
    ],
)

_task(
    "first_negative",
    "def first_negative(xs):\n"
    "    for i, x in enumerate(xs):\n"
    "        if x < 0:\n"
    "            return i\n"
    "    return -1\n",
    [
        "def fn1(xs):\n"
        "    for i, x in enumerate(xs):\n"
        "        if x > 0:\n"
        "            return i\n"
        "    return -1\n",
        "def fn2(xs):\n"
        "    for i, x in enumerate(xs):\n"
        "        if x < 0:\n"
        "            return i\n"
        "    return 0\n",
        "def fn3(xs):\n"
        "    for i, x in enumerate(xs):\n"
        "        if x <= 0:\n"
        "            return i\n"
        "    return -1\n",
    ],
    [
        lambda f: f([1, -2, 3]) == 1,
        lambda f: f([1, 2]) == -1,
        lambda f: f([-1]) == 0,
        lambda f: f([0, -1]) == 1,   # zero is not negative
    ],
)

_task(
    "count_above",
    "def count_above(values, limit):\n"
    "    n = 0\n"
    "    for v in values:\n"
    "        if v > limit:\n"
    "            n += 1\n"
    "    return n\n",
    [
        "def ca1(values, limit):\n"
        "    n = 0\n"
        "    for v in values:\n"
        "        if v >= limit:\n"
        "            n += 1\n"
        "    return n\n",
        "def ca2(values, limit):\n"
        "    n = 0\n"
        "    for v in values:\n"
        "        if v < limit:\n"
        "            n += 1\n"
        "    return n\n",
        "def ca3(values, limit):\n"
        "    return len(values)\n",
    ],
    [
        lambda f: f([1, 2, 3], 1) == 2,
        lambda f: f([], 5) == 0,
        lambda f: f([5], 5) == 0,      # strict comparison
        lambda f: f([6], 5) == 1,
    ],
)



def _defined_function_name(source):
    """First function name in one small task/sibling source snippet."""
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return node.name
    raise ValueError("task snippet defines no module-level function")


def _validate_task_record(task_name, task, module_path=None, timeout=30):
    """Validate one task record; module_path must expose it for the child."""
    target_name = _defined_function_name(task["target"])
    sibling_names = [_defined_function_name(src) for src in task["siblings"]]
    artifact = task["target"] + "\n" + "\n".join(task["siblings"])
    from scripts.transfer.isolated_eval import evaluate_cell
    row = evaluate_cell({
        "artifact_source": artifact,
        "reference_source": task["target"],
        "reference_target": target_name,
        "eval_inputs": [],
        "supplementary": False,
        "arity_controlled": False,
        "with_attack": True,
        "task_module_path": os.path.abspath(module_path or __file__),
        "table_name": "TASKS",
        "task_name": task_name,
    }, timeout=timeout)
    base = {
        "task": task_name,
        "target_name": target_name,
        "sibling_names": sibling_names,
        "finite_evidence_contract": dict(FINITE_EVIDENCE_CONTRACT),
    }
    if not row.get("ok"):
        return dict(base, valid=False, target_passes=False,
                    tied_siblings=sibling_names,
                    invalid_reason="suite-validation-measurement-failed",
                    error=row.get("error"))
    attack = row.get("attack") or {}
    passing = set(attack.get("passing") or [])
    target_passes = target_name in passing
    tied = [name for name in sibling_names if name in passing]
    valid = bool(target_passes and not tied)
    return dict(base, valid=valid, target_passes=target_passes,
                tied_siblings=tied, passing=sorted(passing),
                invalid_reason=None if valid else
                ("target-refuted" if not target_passes else "sibling-tie"),
                evidence_scope="declared finite sibling universe only")


@lru_cache(maxsize=None)
def validate_suite_discrimination(task_name, timeout=30):
    """Validate one finite property suite against its declared siblings.

    LA-984 root mechanism: the suite can never prove functional identity in
    general, but it must at least separate the benchmark's declared wrong
    siblings from the declared target.  The check executes in the standard
    isolated cell boundary; results are data.  ``valid`` is false when the
    target fails any property, a wrong sibling survives every property, or
    the measurement itself fails.
    """
    if task_name not in TASKS:
        raise KeyError(task_name)
    return _validate_task_record(task_name, TASKS[task_name], timeout=timeout)
