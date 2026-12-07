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
import hashlib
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



def _independent_mba_reference(value, rounds, seed_bits):
    """LA-1116: independently generated MBA-shape reference expressions.

    The probe's shipped-form measurement imports the emitter it judges --
    necessary for measuring what ships, but blind to emitter/probe co-drift.
    This generator implements the MBA identity shape from first principles
    (the published identities, not the emitter's code): x+y rewritten as
    (x^y) + 2*(x&y) and x-y as (x^y) - 2*((~x)&y), with one operand per
    identity replaced by a runtime slot.  Comparing shipped-form solve
    difficulty against this independent reference makes co-drift visible.
    """
    import random as _r
    rng = _r.Random(seed_bits)
    expr = str(value)
    slot_idx = 0
    for _ in range(rounds):
        v = rng.randint(1, 0xffff)
        op = rng.choice(("add", "sub"))
        slot = "__nx_mba_%d" % slot_idx
        slot_idx += 1
        if op == "add":
            # x + y == (x ^ y) + 2 * (x & y)
            expr = "((%s ^ %s) + 2 * (%s & %s))" % (expr, slot, expr, slot)
        else:
            # x - y == (x ^ y) - 2 * ((~x) & y)
            expr = "((%s ^ %s) - 2 * ((~%s) & %s))" % (expr, slot, expr, slot)
        # depth control: apply over a constant fold
        expr = "((%s) + %d - %d)" % (expr, v, v)
    return expr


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
            # LA-1117: MITM uses no DP table -- this dimension does not
            # exist for the algorithm in use.  Reporting a null measurement
            # as if it were an unmeasured dimension was misleading; the
            # field now says WHY there is no number.
            "dp_table_entries": "not-applicable: meet-in-the-middle uses sorted-half tables, no DP table exists for this algorithm",
        })

    if not rows:
        return {"probe": "subset_sum", "applicable": True, "measured": False,
                "reason": "no instances supplied"}
    spaces = {row["search_space"] for row in rows}
    worst = max(row["solve_seconds"] for row in rows)
    timed_out = sum(1 for row in rows if row["timed_out"])
    solved = sum(1 for row in rows if row["solved"])
    # LA-1117: instances that neither solved nor timed out are a distinct
    # outcome class (no-solution or budget-exhausted-without-answer), not a
    # solver-cost data point -- collapsing them into the verdict logic
    # silently changed what the report measures.
    unsolved_untimed = sum(1 for row in rows
                           if not row["solved"] and not row["timed_out"])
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
        "unsolved_untimed_out": unsolved_untimed,
        "all_solved": solved == len(rows),
        # The DECISIVE number, and it is not a solver time: the predicate is a
        # compile-time constant, so an analyst reads the emitted arrays and
        # never runs a solver at all. That is why widening n cannot help.
        # LA-1117: this is a declared property of the instance family
        # (compile-time-constant predicates by construction), not a per-run
        # measurement -- the field name now says so.
        "answer_predetermined": True,
        "answer_predetermined_basis": "declared-instance-property-not-measured",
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
    result = {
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

# LA-1116: independent cross-check -- measure the first-principles reference
# alongside the shipped form so emitter/probe co-drift is visible.
    if simplifier is not None:
        try:
            indep = _independent_mba_reference(expected_value, 3, 0xC0FFEE)
            indep_recovered, indep_secs = simplifier(indep)
            result["independent_reference"] = {
                "expression_length": len(indep),
                "recovered": indep_recovered,
                "correct": indep_recovered == expected_value,
                "simplify_seconds": round(indep_secs, 6),
                "purpose": ("first-principles MBA shape generated WITHOUT the "
                            "emitter; divergence between this and shipped-form "
                            "measurements exposes emitter/probe co-drift"),
            }
        except Exception as exc:  # noqa: BLE001 -- cross-check must never mask the primary measurement
            result["independent_reference"] = {
                "measurement_failed": True, "error": str(exc)[:160]}
    return result


# ── real MBA solver and emitted-binary measurements ─────────────────────

MBA_PROBE_SOURCE = """\
static int dummy = 0;
int helper(int x)
{
    int value = 12345;
    if (x > 0) {
        return value + x;
    }
    return x;
}
int main(void) { return helper(dummy); }
"""

MBA_Z3_TIMEOUT_MS = 5000
MBA_Z3_RLIMIT = 1_000_000
MBA_Z3_MAX_MEMORY = 512


def _mba_slot_names(expression):
    """Runtime-slot names in an emitted MBA expression, in numeric order."""
    return sorted(set(re.findall(r"__nx_mba_\d+", expression)),
                  key=lambda name: int(name.rsplit("_", 1)[1]))


def _z3_mba_bitvec(expression, z3, suffix=""):
    """Translate emitted MBA arithmetic to 32-bit Z3 bit-vector arithmetic.

    Honest bounds: this translator covers the emitter's arithmetic grammar
    (integer literals, ``+ - * & | ^`` and unary sign).  Division is rejected
    rather than silently given the wrong zero/overflow semantics, and literals
    outside signed 32-bit C ``int`` range are rejected rather than truncated.
    """
    tree = _check_expression_budget(expression)
    names = _mba_slot_names(expression)
    symbols = {name: z3.BitVec(name + suffix, 32) for name in names}
    binops = {
        ast.Add: lambda a, b: a + b,
        ast.Sub: lambda a, b: a - b,
        ast.Mult: lambda a, b: a * b,
        ast.BitXor: lambda a, b: a ^ b,
        ast.BitAnd: lambda a, b: a & b,
        ast.BitOr: lambda a, b: a | b,
    }

    def walk(node):
        literal = _integer_literal_value(node, expression)
        if literal is not None:
            if not (-(1 << 31) <= literal <= (1 << 31) - 1):
                raise ValueError("literal outside signed 32-bit C int range")
            return z3.BitVecVal(literal & 0xffffffff, 32)
        if isinstance(node, ast.Expression):
            return walk(node.body)
        if isinstance(node, ast.Name):
            symbol = symbols.get(node.id)
            if symbol is None:
                raise ValueError("disallowed name %r" % node.id)
            return symbol
        if isinstance(node, ast.BinOp):
            if type(node.op) not in binops:
                raise ValueError(
                    "operator %s is outside the measured MBA bit-vector grammar"
                    % type(node.op).__name__)
            return binops[type(node.op)](walk(node.left), walk(node.right))
        if isinstance(node, ast.UnaryOp):
            if isinstance(node.op, ast.USub):
                return -walk(node.operand)
            if isinstance(node.op, ast.UAdd):
                return walk(node.operand)
            raise ValueError(
                "unary operator %s is outside the measured MBA grammar"
                % type(node.op).__name__)
        raise ValueError("disallowed node %s" % type(node).__name__)

    return walk(tree), symbols


def z3_mba_simplifier(expression, slot_values=None, timeout_ms=MBA_Z3_TIMEOUT_MS):
    """Measure whether Z3 can reduce an emitted MBA expression to a constant.

    With ``slot_values=None`` the slots are free variables: the solver asks
    whether two assignments can make the expression differ.  With extracted
    slot values it measures the stronger artifact attack: substitute the values
    recovered from the emitted binary and reduce the now-concrete expression.

    The return shape is the ``probe_mba`` simplifier contract,
    ``(recovered_value_or_None, seconds)``.  Solver timeouts, missing values,
    translation failures, and absence of z3 raise instead of masquerading as
    a measured "constant not recovered" outcome.
    """
    started = time.perf_counter()
    try:
        import z3
    except ImportError as exc:
        raise RuntimeError("z3 is required for the MBA solver measurement") from exc

    expression_z3, symbols = _z3_mba_bitvec(expression, z3)

    if slot_values is not None:
        normalized = {}
        for key, value in slot_values.items():
            name = str(key)
            if re.fullmatch(r"\d+", name):
                name = "__nx_mba_" + name
            normalized[name] = int(value)
        missing = [name for name in _mba_slot_names(expression)
                   if name not in normalized]
        if missing:
            raise ValueError("runtime slot values missing: " + ",".join(missing))
        substitutions = []
        for name, symbol in symbols.items():
            value = normalized[name]
            if not (-(1 << 31) <= value <= (1 << 31) - 1):
                raise ValueError("slot value outside signed 32-bit C int range")
            substitutions.append((symbol, z3.BitVecVal(value & 0xffffffff, 32)))
        reduced = z3.simplify(z3.substitute(expression_z3, *substitutions))
        if not z3.is_bv_value(reduced):
            raise RuntimeError("z3 did not reduce a concrete MBA expression to a literal")
        return reduced.as_signed_long(), time.perf_counter() - started

    # Free-slot measurement: the expression is constant only if no pair of
    # slot assignments can make it differ.  This is a real solver query, not
    # the former textual "__nx_mba_ present => None" shortcut.
    other, _other_symbols = _z3_mba_bitvec(expression, z3, suffix="__alternate")
    solver = z3.Solver()
    solver.set(timeout=timeout_ms, rlimit=MBA_Z3_RLIMIT,
               max_memory=MBA_Z3_MAX_MEMORY)
    solver.add(expression_z3 != other)
    outcome = solver.check()
    if outcome == z3.unknown:
        raise RuntimeError("z3 could not decide MBA slot variability within budget")
    if outcome == z3.sat:
        return None, time.perf_counter() - started

    zero_substitutions = [
        (symbol, z3.BitVecVal(0, 32)) for symbol in symbols.values()
    ]
    reduced = z3.simplify(z3.substitute(expression_z3, *zero_substitutions))
    if not z3.is_bv_value(reduced):
        raise RuntimeError("z3 proved constancy but did not recover the constant")
    return reduced.as_signed_long(), time.perf_counter() - started


def extract_mba_slot_values_from_binary(binary_path):
    """Extract initialized ``__nx_mba_N`` values from an unstripped ELF binary.

    The measurement uses objdump's symbol table to locate each slot object and
    the section header/file offset to read its initialized four bytes.  This is
    deliberately bounded evidence: stripped binaries, non-ELF artifacts, packed
    images, and relocations that hide the symbols are reported as extraction
    failures rather than as protection.  It answers the exact question needed
    here for the compiler-emitted artifact this harness just produced.
    """
    objdump = shutil.which("objdump")
    if objdump is None:
        raise RuntimeError("objdump is required for emitted-binary slot extraction")
    with open(binary_path, "rb") as handle:
        ident = handle.read(6)
    if not ident.startswith(b"\x7fELF"):
        raise RuntimeError("MBA slot extraction is implemented for ELF artifacts only")
    if ident[5] == 1:
        endian = "little"
    elif ident[5] == 2:
        endian = "big"
    else:
        raise RuntimeError("ELF artifact has unknown data encoding")

    symbols_proc = subprocess.run(
        [objdump, "-t", binary_path], capture_output=True, text=True, timeout=30)
    if symbols_proc.returncode != 0:
        raise RuntimeError("objdump symbol extraction failed: %s"
                           % symbols_proc.stderr[-300:])
    headers_proc = subprocess.run(
        [objdump, "-h", binary_path], capture_output=True, text=True, timeout=30)
    if headers_proc.returncode != 0:
        raise RuntimeError("objdump section extraction failed: %s"
                           % headers_proc.stderr[-300:])

    sections = {}
    header_re = re.compile(
        r"^\s*\d+\s+(\S+)\s+([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+"
        r"([0-9a-fA-F]+)\s+([0-9a-fA-F]+)\s+")
    for line in headers_proc.stdout.splitlines():
        match = header_re.match(line)
        if not match:
            continue
        name, size, vma, _lma, file_offset = match.groups()
        sections[name] = {
            "size": int(size, 16),
            "vma": int(vma, 16),
            "file_offset": int(file_offset, 16),
        }

    symbols = {}
    for line in symbols_proc.stdout.splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        name = parts[-1]
        if re.fullmatch(r"__nx_mba_\d+", name) is None:
            continue
        if re.fullmatch(r"[0-9a-fA-F]+", parts[0]) is None:
            continue
        if re.fullmatch(r"[0-9a-fA-F]+", parts[-2]) is None:
            continue
        if "O" not in parts[1:-3]:
            continue  # not an object symbol
        symbols[name] = {
            "address": int(parts[0], 16),
            "section": parts[-3],
            "size": int(parts[-2], 16),
        }
    if not symbols:
        raise RuntimeError(
            "no __nx_mba object symbols found; stripped or symbol-hiding "
            "artifacts are outside this extraction measurement")

    values = {}
    with open(binary_path, "rb") as handle:
        for name, symbol in sorted(symbols.items()):
            if symbol["size"] < 4:
                raise RuntimeError("MBA slot %s has unexpected object size %d"
                                   % (name, symbol["size"]))
            section = sections.get(symbol["section"])
            if section is None:
                raise RuntimeError("MBA slot %s is in unknown section %s"
                                   % (name, symbol["section"]))
            delta = symbol["address"] - section["vma"]
            if delta < 0 or delta + 4 > section["size"]:
                raise RuntimeError("MBA slot %s lies outside its section" % name)
            handle.seek(section["file_offset"] + delta)
            raw = handle.read(4)
            if len(raw) != 4:
                raise RuntimeError("MBA slot %s is truncated in the artifact" % name)
            values[name] = int.from_bytes(raw, endian, signed=True)
    return values


def extract_mba_assignment_expression(source_text, variable="value"):
    """Extract the canonical integer assignment expression from probe C source."""
    pattern = re.compile(
        r"\bint\s+" + re.escape(variable) + r"\s*=\s*(.*?)\s*;\s*(?:\n|$)",
        re.DOTALL)
    match = pattern.search(source_text)
    if match is None:
        raise RuntimeError("canonical MBA probe assignment not found in emitted source")
    return match.group(1).strip()


def probe_mba_emitted_artifact(expected_value=12345, rounds=5, workdir=None,
                               seed=b"nx-mba-emitted-artifact"):
    """Measure the MBA transform end-to-end on the artifact it actually emits.

    Unlike the old summary path, nothing in this result is a test double: the
    real C transform runs, the output is compiled with gcc, initialized slot
    values are read back from the emitted ELF binary, and z3 measures both the
    free-slot expression and the concrete expression after extraction.

    Honest bounds: binary-slot extraction covers unstripped ELF artifacts with
    symbol tables, which is the artifact this harness compiles.  A stripped or
    packed binary is outside that evidence channel and must not be interpreted
    as proof of protection.  The solver model is 32-bit two's-complement C
    ``int`` arithmetic for the emitter's bitwise/arithmetic grammar.
    """
    def _measure(directory):
        import random as _fixture

        from scripts.c_transform import substitute_constants_mba

        rng = _fixture.Random(int.from_bytes(bytes(seed), "big") ^ rounds)
        transformed, count = substitute_constants_mba(
            MBA_PROBE_SOURCE, bytes(seed), rng, rounds=rounds, rate=1.0)
        if count != 1:
            raise RuntimeError(
                "canonical MBA probe was not transformed exactly once (count=%d)"
                % count)
        expression = extract_mba_assignment_expression(transformed)
        binary = _compile_c_source(transformed, directory, "mba_probe", "-O3",
                                   "MBA probe")
        slot_values = extract_mba_slot_values_from_binary(binary)
        free_result = probe_mba([expression], expected_value,
                                simplifier=z3_mba_simplifier)

        def extracted_slot_simplifier(text):
            return z3_mba_simplifier(text, slot_values=slot_values)

        extracted_result = probe_mba([expression], expected_value,
                                     simplifier=extracted_slot_simplifier)
        free_recovered = bool(free_result.get("constant_recovered"))
        extracted_recovered = bool(extracted_result.get("constant_recovered"))
        effective_recovered = free_recovered or extracted_recovered
        if free_recovered:
            channel = "free-slot z3 simplification"
        elif extracted_recovered:
            channel = "emitted-binary slot extraction plus z3 simplification"
        else:
            channel = "none"
        seconds = [row.get("simplify_seconds", 0.0)
                   for result in (free_result, extracted_result)
                   for row in result.get("rows", []) if row.get("measured")]
        worst = max(seconds) if seconds else 0.0
        rows = []
        for channel_name, result in (
                ("free_slot_z3", free_result),
                ("extracted_slot_z3", extracted_result)):
            for row in result.get("rows", []):
                row_copy = dict(row)
                row_copy["attack_channel"] = channel_name
                rows.append(row_copy)
        with open(binary, "rb") as handle:
            binary_sha256 = hashlib.sha256(handle.read()).hexdigest()
        verdict = (
            "WHOLLY INEFFECTIVE: constant recovered through %s in %.3fs"
            % (channel, worst)
            if effective_recovered else
            "constant not recovered by free-slot z3 or measured binary-slot extraction")
        return {
            "probe": "mba",
            "applicable": True,
            "measured": True,
            "expressions": 1,
            "rounds": rounds,
            "max_length": len(expression),
            "constant_recovered": effective_recovered,
            "constant_recovered_without_slots": free_recovered,
            "constant_recovered_with_extracted_slots": extracted_recovered,
            "constant_recovery_channel": channel,
            "sampled_form": "volatile-slots" if "__nx_mba_" in expression else "bare-constants",
            "simplify_seconds_max": round(worst, 6),
            "slot_extraction": {
                "measured": True,
                "slot_count": len(slot_values),
                "slot_names": sorted(
                    slot_values,
                    key=lambda name: int(name.rsplit("_", 1)[1])),
                "binary_sha256": binary_sha256,
                "evidence_bound": (
                    "unstripped ELF output produced by this probe; stripped, "
                    "packed, symbol-hiding, or non-ELF artifacts are outside "
                    "this extraction channel and are not evidence of protection"),
            },
            "verdict": verdict,
            "note": (
                "z3 measures the emitted 32-bit bit-vector arithmetic in two "
                "adversary positions: slots free, then slots recovered from "
                "the emitted binary.  Slot extraction evidence is bounded to "
                "the unstripped ELF artifact measured here; absence of "
                "extraction evidence elsewhere is not a protection claim."),
            "rows": rows,
        }

    if workdir is not None:
        return _measure(str(workdir))
    with tempfile.TemporaryDirectory() as directory:
        return _measure(directory)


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


def _compile_c_source(source_text, workdir, stem, opt, label):
    """Compile one C probe and return the executable path."""
    gcc = shutil.which("gcc")
    if gcc is None:
        raise RuntimeError("no C compiler available: gcc is required")
    os.makedirs(workdir, exist_ok=True)
    src = os.path.join(workdir, stem + ".c")
    exe = os.path.join(workdir, stem + (".exe" if os.name == "nt" else ""))
    with open(src, "w", encoding="utf-8") as handle:
        handle.write(source_text)
    compile_proc = subprocess.run(
        [gcc, opt, "-std=c99", src, "-o", exe],
        capture_output=True, text=True, timeout=30,
    )
    if compile_proc.returncode != 0:
        raise RuntimeError(
            "%s does not compile at %s: %s"
            % (label, opt, compile_proc.stderr[-500:]))
    return exe


def _compile_and_disassemble(source_text, workdir, opt):
    """Compile one C probe at ``opt`` and return its objdump disassembly."""
    if shutil.which("gcc") is None or shutil.which("objdump") is None:
        raise RuntimeError("no C compiler available: gcc and objdump are required")
    exe = _compile_c_source(source_text, workdir, "opaque_probe", opt,
                            "opaque probe")
    objdump_proc = subprocess.run(
        [shutil.which("objdump"), "-d", exe],
        capture_output=True, text=True, timeout=30,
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

    # LA-1120: the recursive _depth itself blew the interpreter recursion
    # limit on adversarially deep input -- the validation was the crash
    # surface.  Iterative post-order with an explicit stack.
    depths = {}
    stack = [(tree, False)]
    while stack:
        node, expanded = stack.pop()
        if not expanded:
            stack.append((node, True))
            for child in ast.iter_child_nodes(node):
                stack.append((child, False))
        else:
            depths[id(node)] = 1 + max(
                (depths[id(c)] for c in ast.iter_child_nodes(node)), default=0)
            if len(depths) > MAX_EXPRESSION_NODES * 4:
                raise ValueError("expression depth budget exceeded")
    if depths.get(id(tree), 0) > MAX_EXPRESSION_DEPTH:
        raise ValueError("expression depth budget exceeded")

    # LA-1120: iterative validation -- same per-node rules, explicit stack
    # instead of recursion so validation cannot itself exceed the limit.
    def _validate_one(node):
        """Validate a single node; returns child nodes needing validation."""
        literal = _integer_literal_value(node, text)
        if literal is not None:
            if not (_INT64_MIN <= literal <= _INT64_MAX):
                raise ValueError("integer width budget exceeded")
            return []
        if isinstance(node, ast.Expression):
            return [node.body]
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool):
                raise ValueError("bool constants are not supported")
            raise ValueError("disallowed node Constant")
        if isinstance(node, ast.Name):
            if re.fullmatch(r"__nx_mba_[0-9]+", node.id) is None:
                raise ValueError("disallowed name %r" % node.id)
            return []
        if isinstance(node, ast.BinOp):
            if type(node.op) not in _INTEGER_BINOPS:
                raise ValueError("disallowed node %s" % type(node.op).__name__)
            return [node.left, node.right]
        if isinstance(node, ast.UnaryOp):
            if type(node.op) not in _INTEGER_UNARY:
                raise ValueError("disallowed node %s" % type(node.op).__name__)
            return [node.operand]
        raise ValueError("disallowed node %s" % type(node).__name__)

    _pending = [tree]
    while _pending:
        _pending.extend(_validate_one(_pending.pop()))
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
