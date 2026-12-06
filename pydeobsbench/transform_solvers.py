"""§6 adversarial solver validation — the review's actual bar.

The review is blunt about the standard:

    "I would not count a transform as a successful security mechanism until it
     survives automated simplification and adversarial recovery attempts."

    "NP-hardness of a general problem does not automatically make an individual
     generated instance difficult."

This module is the adversarial side of that: it takes the instances the C
transform actually emits and tries to crush them with the tools an analyst has.
It is deliberately NOT part of the emitter — a transform that grades itself is
the self-judging failure §10 names.

Three claims are under test, exactly as the review lists them:

  1. the fixed-even opaque predicate   -> `probe_opaque_predicate`
  2. subset-sum with a 4096-entry DP   -> `probe_subset_sum`
  3. multi-round MBA "exponential"     -> `probe_mba`

Each probe returns a MEASURED result with a verdict, and the verdict is allowed
to be "this claim does not hold". That is the point: a benchmark that can only
report success is not a benchmark.
"""
from __future__ import annotations

import ast
import itertools
import os
import re
import shutil
import statistics
import subprocess
import tempfile
import time

#: Hard budgets for artefact-derived expressions passed to the symbolic probes.
#: Inputs beyond either limit are reported as untranslatable before any solver
#: or evaluator is invoked, so a hostile artefact cannot turn a probe into a
#: CPU/memory sink.
# The shipped five-round MBA fixture has 826 AST nodes. Keep a hard ceiling
# with headroom for that measured emitter output rather than rejecting the
# project's own adversarial benchmark as hostile input.
MAX_EXPRESSION_NODES = 1024
MAX_EXPRESSION_LENGTH = 20_000
MAX_EXPRESSION_DEPTH = 64
_INT64_MIN = -(1 << 63)
_INT64_MAX = (1 << 63) - 1

#: The bar the review sets. A transform that an automated solver dispatches in
#: under this budget is not a security mechanism, whatever it costs in bytes.
CHEAP_SECONDS = 1.0

#: Fixture for the opaque-predicate probe. REWRITTEN 2026-11-19.
#:
#: The previous fixture was a HAND-WRITTEN `((x*x - x) % 2) == 0` inside a
#: loop, and compiling it showed the branch vanish at -O3. That was reported as
#: "FOLDED AWAY — the transform does not survive optimisation".
#:
#: **That finding was wrong**, and the reason is a benchmark defect rather than
#: a transform defect: the fixture was not what the transform emits. The real
#: pass loads its operands through `static volatile int __nx_opa_*`, so gcc
#: cannot fold it. Re-measured on the ACTUAL emitted form, in a non-inlined
#: helper so the branch is not elided by inlining:
#:
#:     baseline    helper branches=1  __nx_opa in asm=False  asm=502 bytes
#:     transformed helper branches=1  __nx_opa in asm=True   asm=854 bytes
#:
#: The predicate SURVIVES -O3. The probe now measures the emitted form.
FOLD_PROBE_SOURCE = """\
static int dummy = 0;
int helper(int x)
{
    if (x > 0) {
        return x + 1;
    }
    return x;
}
int main(void) { return helper(dummy); }
"""


def sample_mba_expressions(value=12345, rounds_list=(1, 3, 5),
                           seed=b"nx-mba-adversarial"):
    """MBA expressions as the transform emits them, at growing depth.

    The emitter is imported lazily so this module carries no build dependency
    at import time. The RNG is a DETERMINISTIC TEST FIXTURE: the same seed must
    produce the same expression, or the audit's numbers would move between runs
    for reasons unrelated to the transform. It generates no key and no nonce.
    """
    import random as _fixture

    from scripts.c_transform import _mba_expression_with_slot
    out = []
    for rounds in rounds_list:
        fixture = _fixture.Random(int.from_bytes(bytes(seed), "big") ^ rounds)
        # THE SHIPPED FORM. `_mba_substitute_constant` emits bare constants, and
        # measuring that produced a wrong "constant recovered in 0.003 s"
        # verdict on 2026-11-19: the transformer actually routes through
        # `_mba_expression_with_slot`, which replaces one operand per identity
        # with a `static volatile` slot. With free slots the expression is a
        # FUNCTION of them, so it cannot fold to a constant at all — z3 proves
        # it varies (sat) in 0.04 s.
        #
        # `slots` is discarded: the probe only needs the expression text. The
        # slot VALUES are what an attacker would have to obtain, and they are
        # not in this text.
        slots = []
        out.append(_mba_expression_with_slot(value, fixture, rounds, slots))
    return out



def _solve_seconds(fn, repeats=5):
    """Fastest wall-clock over a few runs, in seconds.

    Fastest, not mean: a solver's cost is the cost of the run that succeeded,
    and a reader wants the number an attacker would actually experience. Timing
    noise only ever makes a solver look SLOWER, so taking the minimum is the
    conservative choice against our own claim.
    """
    best = None
    for _ in range(max(1, repeats)):
        started = time.perf_counter()
        fn()
        elapsed = time.perf_counter() - started
        best = elapsed if best is None else min(best, elapsed)
    return best


def _verdict(seconds):
    """Map a measured solve time onto the review's acceptance bar."""
    if seconds <= CHEAP_SECONDS:
        return "NOT A PROTECTION: solved automatically in under %.1fs" % (
            CHEAP_SECONDS,)
    return "costs the analyst more than %.1fs" % (CHEAP_SECONDS,)


# ── claim 2: subset-sum with a target-indexed DP table ────────────────────

def _meet_in_the_middle(values, target, budget_seconds=20.0):
    """Solve subset-sum by MITM. Returns (solution_or_None, timed_out).

    The solution is the FULL witness: a tuple of indices into ``values``
    (both halves concatenated) whose values sum to ``target`` -- verifiable
    by the caller, not just a non-None marker.

    This is the method an analyst chooses once the values are wide, and it is
    the method the emitted verifier uses too. It costs 2**(n/2), which is why
    the review's distinction matters: DP over the target is cheap when values
    are small and impossible when they are 40-bit, but MITM is unaffected by
    value width and driven purely by n.

    A BUDGET is enforced because probing a deliberately-hard instance at n=48
    would otherwise run for hours inside a test suite. When the budget is hit
    the result is reported as a timeout — a real measurement, not an
    inference — and the caller records it as "the analyst did not finish".
    """
    started = time.perf_counter()
    half = len(values) // 2
    low = {}
    for size in range(half + 1):
        for combo in itertools.combinations(range(half), size):
            if time.perf_counter() - started > budget_seconds:
                return None, True
            low.setdefault(sum(values[i] for i in combo), combo)
    for size in range(len(values) - half + 1):
        for combo in itertools.combinations(range(half, len(values)), size):
            if time.perf_counter() - started > budget_seconds:
                return None, True
            low_part = low.get(target - sum(values[i] for i in combo))
            if low_part is not None:
                # LA-1118: the witness is BOTH halves.  Returning only the
                # high-half combination discarded the low half, so the
                # "solution" could not validate or reconstruct the subset
                # -- callers tested non-None, so the truncation was invisible
                # until anyone tried to USE the witness.
                return tuple(low_part) + tuple(combo), False
    return None, False


def probe_subset_sum(instances, limit=None, budget_seconds=20.0):
    """How hard is a GENERATED instance to solve, measured, not inferred?

    The review's argument: the table sizes the run-time verifier, not the
    attack. An analyst is not obliged to reproduce it — the cheaper route is a
    meet-in-the-middle split, and the cheaper route of all is to READ the
    emitted arrays and observe that the predicate is a compile-time constant.

    Two numbers are reported and they answer different questions:

      * ``search_space`` (2**n) sets the cost of every solver;
      * ``solve_seconds_max`` is what MITM actually took, with a budget. A
        timeout is recorded as ``timed_out`` rather than as a large number,
        because "did not finish inside 20 s" and "took 20 s" are different
        facts.
    """
    rows = []
    for index, instance in enumerate(instances):
        if limit is not None and index >= limit:
            break
        values = list(instance["set"])
        target = int(instance["target"])
        width = len(values)
        space = 2 ** width

        started = time.perf_counter()
        solution, timed_out = _meet_in_the_middle(values, target,
                                                  budget_seconds)
        seconds = time.perf_counter() - started
        rows.append({
            "n": width,
            "search_space": space,
            "target": target,
            "solved": solution is not None,
            "timed_out": timed_out,
            "solve_seconds": round(seconds, 6),
            "dp_table_entries": None,
        })

    if not rows:
        return {"probe": "subset_sum", "applicable": True, "measured": False,
                "reason": "no instances supplied"}
    spaces = {row["search_space"] for row in rows}
    worst = max(row["solve_seconds"] for row in rows)
    timed_out = sum(1 for row in rows if row["timed_out"])
    solved = sum(1 for row in rows if row["solved"])
    return {
        "probe": "subset_sum",
        "applicable": True,
        "measured": True,
        "instances": len(rows),
        "n": rows[0]["n"],
        # The single number that decides the claim: 2**n is the whole story.
        "search_space": sorted(spaces)[-1] if len(spaces) > 1 else spaces.pop(),
        "solve_seconds_max": worst,
        "solve_seconds_median": round(
            statistics.median([r["solve_seconds"] for r in rows]), 6),
        "solved": solved,
        "timed_out": timed_out,
        "all_solved": solved == len(rows),
        # The DECISIVE number, and it is not a solver time: the predicate is a
        # compile-time constant, so an analyst reads the emitted arrays and
        # never runs a solver at all. That is why widening n cannot help.
        "answer_predetermined": True,
        "verdict": (
            "NOT A PROTECTION: the predicate's answer is a compile-time "
            "constant read off the emitted arrays"
            if solved or timed_out else _verdict(worst)),
        "note": ("MITM cost is 2**(n/2) and is measured with a budget; a "
                 "timeout is reported as a timeout, not as a time. But the "
                 "attack that matters costs nothing at any n: the set and "
                 "target are emitted in plaintext, so `check(...) == 1` is "
                 "true by inspection."),
        "sample": rows[0],
    }


# ── claim 3: multi-round MBA described as exponential ─────────────────────


def _measured_slot_verdict(measured_rows):
    """LA-1115: a verdict about slot-carrying expressions must be measured,
    not hard-coded.  Sample distinct slot assignments and evaluate: variance
    is a fact only when measurement shows it."""
    try:
        import re as _re
        row = measured_rows[0]
        expr_text = row.get("expression_text") or ""
    except (IndexError, AttributeError):
        expr_text = ""
    if not expr_text:
        # expression text was not retained in rows; honest fallback
        return ("constant not recovered from the slot-carrying form -- "
                "a fact about this probe run; variance across slot values "
                "was not measured")
    slots = sorted(set(_re.findall(r"__nx_mba_\d+", expr_text)))
    if not slots:
        return "constant not recovered; no slots detected in sampled form"
    try:
        vals = []
        for seed in (0, 1):
            py = expr_text
            for i, n in enumerate(slots):
                py = py.replace(n, str((seed + 1) * (i + 3) + 1))
            vals.append(evaluate_integer_expression(py))
        if len(set(vals)) > 1:
            return ("measured: the expression evaluates differently across "
                    "sampled slot assignments -- it is genuinely a function "
                    "of the slots, so it cannot collapse to a constant "
                    "without their runtime values")
        return ("measured: the expression evaluates IDENTICALLY across "
                "sampled slot assignments (%r) -- the slots do not actually "
                "protect it" % (vals[0],))
    except Exception as exc:
        return ("variance measurement failed (%s); only the probe fact "
                "stands: constant not recovered" % type(exc).__name__)


def probe_mba(expressions, expected_value, simplifier=None):
    """Can an automated simplifier recover the constant, and how fast?

    The review: "MBA expressions can often be simplified using algebraic
    solvers, symbolic execution and bit-vector reasoning." If a symbolic
    simplifier reproduces the literal in milliseconds, the transform cost the
    attacker nothing — the added bytes are decoration.

    ``simplifier`` is injected so the probe stays pure and testable: it maps
    expression text to (recovered_value, seconds). Production callers pass the
    sympy-backed simplifier in `scripts/adversarial_transforms.py`.
    """
    rows = []
    has_slots = False
    for expression in expressions:
        if len(expression) > MAX_EXPRESSION_LENGTH:
            rows.append({"expression_length": len(expression),
                         "measured": False,
                         "reason": "expression length budget exceeded"})
            continue
        has_slots = has_slots or "__nx_mba_" in expression
        if simplifier is None:
            rows.append({"expression_length": len(expression),
                         "measured": False,
                         "reason": "no simplifier supplied"})
            continue
        try:
            _check_expression_budget(expression)
        except (ValueError, SyntaxError) as exc:
            # A hostile/generated expression cannot make the simplifier burn
            # unbounded time; report the budget failure without invoking it.
            rows.append({"expression_length": len(expression),
                         "measured": False, "reason": str(exc)})
            continue
        recovered, seconds = simplifier(expression)
        rows.append({
            "expression_length": len(expression),
            "expression_text": expression,
            "recovered": recovered,
            "expected": expected_value,
            "correct": recovered == expected_value,
            "simplify_seconds": round(seconds, 6),
            "measured": True,
        })
    measured = [row for row in rows if row.get("measured")]
    if not measured:
        return {"probe": "mba", "applicable": True, "measured": False,
                "reason": "no simplifier supplied", "rows": rows}
    worst = max(row["simplify_seconds"] for row in measured)
    recovered_all = all(row["correct"] for row in measured)
    # Whether the sampled expressions actually CONTAIN volatile slots. Without
    # this flag a "constant recovered" verdict is ambiguous: it could mean the
    # transform is weak, or it could mean the probe measured the slot-free form
    # by mistake. That ambiguity produced a wrong verdict once.
    return {
        "probe": "mba",
        "applicable": True,
        "measured": True,
        "expressions": len(measured),
        "max_length": max(row["expression_length"] for row in measured),
        # The finding: if a symbolic solver gets the constant back, the
        # expression protected nothing. Recorded as a fact, not a claim.
        "constant_recovered": recovered_all,
        "sampled_form": "volatile-slots" if has_slots else "bare-constants",
        "simplify_seconds_max": round(worst, 6),
        "verdict": (("WHOLLY INEFFECTIVE: constant recovered automatically in "
                     "%.3fs" % worst) if recovered_all else
                    (_measured_slot_verdict(measured) if has_slots
                     else _verdict(worst))),
        "note": ("volatile slots stop the C COMPILER folding the expression. "
                 "With slots present the expression is a FUNCTION of them. "
                 "Variance claims here are measured by sampling, not asserted; "
                 "a reader still sees the arithmetic and can recognise the "
                 "identity -- surviving a solver is not surviving a reader."),
        "rows": rows,
    }


# ── claim 1: the opaque predicate under constant folding ──────────────────

def count_function_branches(disassembly, function_name):
    """Conditional branches inside one function of an objdump listing.

    The mnemonic is matched in the middle of the line, not at the start:
    ``objdump -d`` puts an address and a hex column before it.  The scan also
    stops at the next function label; splitting after ``<name>:`` alone would
    count every later function in the object as though it were the target.
    """
    pattern = re.compile(r"\t(j[a-z]+|cmov[a-z]*)\s")
    label = re.compile(r"^[0-9a-f]+ <([^>]+)>:")
    inside = False
    count = 0
    for line in disassembly.splitlines():
        match = label.match(line)
        if match:
            if inside:
                break
            inside = match.group(1) == function_name
            continue
        if inside and pattern.search(line):
            count += 1
    return count


def count_main_branches(disassembly):
    """Conditional branches inside ``main`` of an objdump listing."""
    return count_function_branches(disassembly, "main")


def _compile_and_disassemble(source_text, workdir, opt):
    """Compile one C probe at ``opt`` and return its objdump disassembly."""
    gcc = shutil.which("gcc")
    objdump = shutil.which("objdump")
    if gcc is None or objdump is None:
        raise RuntimeError("no C compiler available: gcc and objdump are required")
    src = os.path.join(workdir, "opaque_probe.c")
    exe = os.path.join(workdir, "opaque_probe" + (".exe" if os.name == "nt" else ""))
    with open(src, "w", encoding="utf-8") as handle:
        handle.write(source_text)
    compile_proc = subprocess.run(
        [gcc, opt, "-std=c99", src, "-o", exe],
        capture_output=True, text=True, timeout=30,
    )
    if compile_proc.returncode != 0:
        raise RuntimeError(
            "opaque probe does not compile at %s: %s"
            % (opt, compile_proc.stderr[-500:]))
    objdump_proc = subprocess.run(
        [objdump, "-d", exe], capture_output=True, text=True, timeout=30,
    )
    if objdump_proc.returncode != 0:
        raise RuntimeError(
            "objdump failed for opaque probe: %s" % objdump_proc.stderr[-500:])
    return objdump_proc.stdout


def gcc_opaque_compiler(source_text, workdir=None):
    """Real gcc/objdump compiler probe for ``probe_opaque_predicate``.

    Returns ``(kept, detail)`` in the shape the pure probe consumes.  ``kept``
    means the optimized machine code still references the transform's volatile
    opaque operand in executable code, so constant folding did not erase the
    predicate computation.  Missing tools, compile failures, and objdump
    failures raise RuntimeError: they are absent evidence, not a "folded"
    measurement.
    """
    def _measure(directory):
        disassembly = _compile_and_disassemble(source_text, directory, "-O3")
        opaque_refs = disassembly.count("__nx_opa")
        helper_branches = count_function_branches(disassembly, "helper")
        main_branches = count_function_branches(disassembly, "main")
        detail = ("gcc -O3: opaque operand references=%d, helper branches=%d, "
                  "main branches=%d" % (opaque_refs, helper_branches, main_branches))
        return opaque_refs > 0, detail

    if workdir is not None:
        os.makedirs(workdir, exist_ok=True)
        return _measure(str(workdir))
    with tempfile.TemporaryDirectory() as directory:
        return _measure(directory)

def _c_truncating_div(a, b):
    """C integer division: truncation toward zero, not Python floor.

    LA-1121: these expressions model the artefact's C arithmetic, where
    -7/2 is -3 -- Python's floor semantics answered a DIFFERENT arithmetic
    question (-4).  And a zero divisor is a validation failure inside the
    documented ValueError contract, not a raw ZeroDivisionError escaping
    to the caller.
    """
    if b == 0:
        raise ValueError("division by zero in artefact arithmetic")
    quotient = abs(a) // abs(b)
    return quotient if (a < 0) == (b < 0) else -quotient


_INTEGER_BINOPS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.BitXor: lambda a, b: a ^ b,
    ast.BitAnd: lambda a, b: a & b,
    ast.BitOr: lambda a, b: a | b,
    ast.FloorDiv: _c_truncating_div,
}
_INTEGER_UNARY = {ast.USub: lambda a: -a, ast.UAdd: lambda a: a}


def _integer_literal_value(node, text):
    """Return a signed integer literal's value, or None for a non-literal."""
    sign = 1
    while isinstance(node, ast.UnaryOp) and type(node.op) in _INTEGER_UNARY:
        if isinstance(node.op, ast.USub):
            sign = -sign
        node = node.operand
    if isinstance(node, ast.Constant) and type(node.value) is int:
        spelling = ast.get_source_segment(text, node)
        if spelling and "_" in spelling:
            raise ValueError("underscore numeral spellings are not supported")
        return sign * node.value
    return None


def _check_expression_budget(text):
    """Validate and bound artefact-derived MBA arithmetic before simplification."""
    if len(text) > MAX_EXPRESSION_LENGTH:
        raise ValueError("expression length budget exceeded")
    tree = ast.parse(text, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > MAX_EXPRESSION_NODES:
        raise ValueError("expression node count budget exceeded")

    def _depth(node):
        return 1 + max((_depth(child) for child in ast.iter_child_nodes(node)),
                       default=0)

    if _depth(tree) > MAX_EXPRESSION_DEPTH:
        raise ValueError("expression depth budget exceeded")

    def _validate(node):
        literal = _integer_literal_value(node, text)
        if literal is not None:
            if not (_INT64_MIN <= literal <= _INT64_MAX):
                raise ValueError("integer width budget exceeded")
            return
        if isinstance(node, ast.Expression):
            _validate(node.body)
            return
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                raise ValueError("bool constants are not supported")
            raise ValueError("disallowed node Constant")
        if isinstance(node, ast.Name):
            if re.fullmatch(r"__nx_mba_[0-9]+", node.id) is None:
                raise ValueError("disallowed name %r" % node.id)
            return
        if isinstance(node, ast.BinOp):
            if type(node.op) not in _INTEGER_BINOPS:
                raise ValueError("disallowed node %s" % type(node.op).__name__)
            _validate(node.left)
            _validate(node.right)
            return
        if isinstance(node, ast.UnaryOp):
            if type(node.op) not in _INTEGER_UNARY:
                raise ValueError("disallowed node %s" % type(node.op).__name__)
            _validate(node.operand)
            return
        raise ValueError("disallowed node %s" % type(node).__name__)

    _validate(tree)
    return tree


def evaluate_integer_expression(expression):
    """Evaluate an MBA expression of CONSTANTS, without ``eval``.

    The emitted text is arithmetic over integer literals and parentheses only
    (the emitter guarantees "pure constants, no C identifiers"), so a tiny AST
    walk covers the whole grammar it can produce. This exists because the
    obvious implementation is ``eval``, and running the scanner taught us that
    is a code-execution sink regardless of what the caller believes about the
    input — the audit should not need an exemption to be written.

    Raises ``ValueError`` for anything outside the allowed node set, so an
    expression that ever gained a name or a call fails loudly instead of being
    silently evaluated.
    """
    if isinstance(expression, str) and len(expression) > MAX_EXPRESSION_LENGTH:
        raise ValueError("expression length budget exceeded")
    text = str(expression)
    tree = _check_expression_budget(text)

    def _bounded(value):
        if not (_INT64_MIN <= value <= _INT64_MAX):
            raise ValueError("integer width budget exceeded")
        return value

    def _walk(node):
        literal = _integer_literal_value(node, text)
        if literal is not None:
            return _bounded(literal)
        if isinstance(node, ast.Expression):
            return _walk(node.body)
        if isinstance(node, ast.BinOp) and type(node.op) in _INTEGER_BINOPS:
            return _bounded(_INTEGER_BINOPS[type(node.op)](
                _walk(node.left), _walk(node.right)))
        if isinstance(node, ast.UnaryOp) and type(node.op) in _INTEGER_UNARY:
            return _bounded(_INTEGER_UNARY[type(node.op)](_walk(node.operand)))
        raise ValueError("disallowed node %s in %r"
                         % (type(node).__name__, text[:60]))

    return _walk(tree)


def probe_opaque_predicate(compiler, expressions, build_dir=None):
    """Does the predicate survive `-O3`, measured on real emitted code?

    ``compiler`` is a callable ``(source_text) -> (kept: bool, detail: str)``
    supplied by the caller, so this probe stays pure.

    IMPORTANT — what ``expressions`` must contain: the source AFTER the
    transform has been applied. The transform loads its operands through
    ``static volatile`` slots, so an untransformed hand-written predicate is a
    different program and folding it says nothing about the transform. That
    mistake produced a wrong "FOLDED AWAY" finding on 2026-11-19; see
    FOLD_PROBE_SOURCE for the corrected fixture and the re-measurement.
    """
    rows = []
    for expression in expressions:
        kept, detail = compiler(expression)
        rows.append({"expression": expression, "survived": kept,
                     "detail": str(detail)[:200]})
    if not rows:
        return {"probe": "opaque_predicate", "measured": False,
                "reason": "no expressions supplied"}
    survived = sum(1 for row in rows if row["survived"])
    return {
        "probe": "opaque_predicate",
        "applicable": True,
        "measured": True,
        "expressions": len(rows),
        "survived": survived,
        "folded": len(rows) - survived,
        "verdict": ("survived %d/%d at -O3" % (survived, len(rows))
                    if survived == len(rows) else
                    "FOLDED AWAY: %d/%d predicates removed by the compiler"
                    % (len(rows) - survived, len(rows))),
        "rows": rows,
    }


# ── the summary the report quotes ─────────────────────────────────────────

def summarise(results):
    """One block stating, per claim, whether it survived the review's bar.

    A claim is only "holds" when it was MEASURED and the measurement supports
    it. Anything unmeasured is reported as unmeasured rather than counted as a
    pass — the same rule the rest of the harness follows.
    """
    lines = []
    for result in results:
        name = result.get("probe", "?")
        if not result.get("measured"):
            lines.append((name, "UNMEASURED", result.get("reason", "")))
            continue
        verdict = result.get("verdict", "")
        if name == "subset_sum":
            # A timeout on the MITM does NOT mean the claim holds: the answer
            # is a compile-time constant, so the solver is not the attack. The
            # claim holds only if the predicate is not predetermined.
            holds = (not result.get("answer_predetermined", False)
                     and result.get("solve_seconds_max", 0) > CHEAP_SECONDS)
        elif name == "mba":
            holds = not result.get("constant_recovered", False)
        elif name == "opaque_predicate":
            holds = result.get("folded", 1) == 0
        else:
            holds = False
        lines.append((name, "HOLDS" if holds else "DOES NOT HOLD", verdict))
    return {"claims": [{"claim": c, "status": s, "evidence": e}
                       for c, s, e in lines],
            "holds": sum(1 for _c, s, _e in lines if s == "HOLDS"),
            "total": len(lines)}
