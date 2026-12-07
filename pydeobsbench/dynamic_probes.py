"""Dynamic and symbolic probes.

Dynamic: run the artefact and capture what its own process leaks (stdout,
stderr, tracebacks, temp files, memory maps).

Symbolic: Z3 on the recovered opaque predicates and MBA expressions -- the
reviewer's explicit challenge ("a transform is not a security mechanism until
it survives automated simplification").
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

from .transform_solvers import (
    MAX_EXPRESSION_DEPTH,
    MAX_EXPRESSION_LENGTH,
    MAX_EXPRESSION_NODES,
    _check_expression_budget,
    _integer_literal_value,
)

#: Per-solver ceilings. z3.unknown is reported as a timeout, never as proof of
#: constancy. timeout is milliseconds; max_memory is MiB, matching Z3's options.
Z3_SOLVER_TIMEOUT_MS = 5000
Z3_SOLVER_RLIMIT = 1_000_000
Z3_SOLVER_MAX_MEMORY = 512


def probe_runtime_output(artefact_path, timeout=180):
    """Run the artefact and record everything it prints.

    A payload that prints its own identifiers/constants is leaking them; the
    build already warns about this, so measure it.
    """
    env = dict(os.environ, NIXON_LOG_REDIRECT="0")
    d = os.path.dirname(os.path.abspath(artefact_path))
    try:
        p = subprocess.run([sys.executable, artefact_path], cwd=d,
                           capture_output=True, text=True, timeout=timeout,
                           env=env)
        out, err, rc = p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired:
        return {"probe": "runtime_output", "timed_out": True}
    # LA-1101: the pre-fix kept only the final 4000 chars -- plaintext
    # identifiers printed EARLY in the run were invisible, so the leakage
    # measurement was a false negative by construction.  Output is now
    # retained in full up to a generous bound with machine-readable
    # truncation accounting.
    cap = 1 << 20
    return {
        "probe": "runtime_output",
        "returncode": rc,
        "stdout": out[-cap:],
        "stderr": err[-cap:],
        "stdout_bytes": len(out),
        "stderr_bytes": len(err),
        "output_truncated": len(out) > cap or len(err) > cap,
        "timed_out": False,
    }


def probe_temp_files(artefact_path, timeout=180):
    """Does the run leave plaintext on disk?"""
    env = dict(os.environ, NIXON_LOG_REDIRECT="0")
    d = os.path.dirname(os.path.abspath(artefact_path))
    import tempfile as _tf
    sys_tmp = _tf.gettempdir()
    # LA-1101: the pre-fix watched only the artefact directory's top level,
    # missing writes to the system temp dir -- the commonest place for
    # dropped plaintext.  Both locations are now diffed; nested paths and
    # create-then-delete transients remain unmeasured and are declared so.
    before = set(os.listdir(d))
    before_tmp = set(os.listdir(sys_tmp))
    try:
        subprocess.run([sys.executable, artefact_path], cwd=d,
                       capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"probe": "temp_files", "timed_out": True, "new_files": []}
    after = set(os.listdir(d))
    after_tmp = set(os.listdir(sys_tmp))
    return {"probe": "temp_files",
            "new_files": sorted(after - before),
            "new_files_in_system_temp": sorted(after_tmp - before_tmp),
            "coverage_note": ("top-level of artefact dir and system temp "
                              "only; nested paths and create-then-delete "
                              "transients are NOT measured"),
            "unmeasured_dimensions": ["nested_paths", "transient_files"]}


def probe_memory_maps(artefact_path, timeout=180):
    """Can a debugger-adjacent read of the process see plaintext?

    Approximates a memory dump: start the artefact, read /proc/<pid>/maps and
    look for executable mappings created at run time (RWX or private exec),
    which is where a JIT-style decryptor would live.
    """
    # LA-1103: this probe is Linux-specific by construction -- it reads
    # /proc/<pid>/maps.  On macOS/Windows every open raises OSError and the
    # old shape reported max_maps=0/rwx=0, which reads as "no evidence
    # found" when the truth is "probe cannot run here".  Fail honest, not
    # zero: report applicability before measuring anything.
    if not os.path.isdir("/proc"):
        return {"probe": "memory_maps", "applicable": False,
                "platform": sys.platform,
                "note": ("memory-maps evidence requires Linux /proc; this "
                         "platform cannot produce it, so the probe reports "
                         "nothing rather than zeros that read as absence "
                         "of evidence")}
    env = dict(os.environ, NIXON_LOG_REDIRECT="0")
    d = os.path.dirname(os.path.abspath(artefact_path))
    # LA-1102 root fix: reading another process's memory requires ptrace
    # authority under Yama.  The parent PTRACE_ATTACHes the child (parent
    # tracing own child is permitted at yama scope 1), waits for the
    # attach-stop, reads memory while stopped, then CONTINUES it -- the
    # artefact still runs to completion, and the memory reads are real.
    # Without attach authority /proc/<pid>/mem opens but every read fails
    # EIO and "memory inspection" measured nothing.
    import ctypes
    _libc = ctypes.CDLL(None, use_errno=True)
    _PTRACE_ATTACH, _PTRACE_CONT, _PTRACE_DETACH = 16, 7, 11
    proc = subprocess.Popen([sys.executable, artefact_path], cwd=d,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            env=env)
    import time
    rwx_addrs = set()
    maps_seen = 0
    reads_ok = 0
    mem_reads_ok = 0
    plaintextish_regions = 0
    plaintext_samples = []
    mem_access = "not_attempted"
    try:
        for _ in range(40):
            if proc.poll() is not None:
                break
            try:
                with open("/proc/%d/maps" % proc.pid) as fh:
                    rows = fh.readlines()
                reads_ok += 1
                maps_seen = max(maps_seen, len(rows))
                for row in rows:
                    parts = row.split()
                    perms = parts[1] if len(parts) > 1 else ""
                    # LA-1102: count DISTINCT rwx mappings (by address
                    # range), not mapping-sightings -- the pre-fix
                    # incremented once per mapping per poll, making the
                    # count time-dependent and inflated.
                    if "x" in perms and "w" in perms:
                        rwx_addrs.add(parts[0])
            except OSError:
                break
            time.sleep(0.02)
        # LA-1102 sequencing fix: memory is inspected when the artefact
        # is WARM.  Attaching at spawn caught early-startup maps (14
        # loader rows, no python heap, no rwx regions) -- the regions
        # that matter appear later.  The warmup poll above runs first;
        # this single attach/detach cycle then reads real contents.: attach, snapshot memory contents
        # while the child is stopped, detach so it keeps running.  One
        # thorough pass avoids the stop-continue dance inside the poll loop.
        mem_rows = []
        if _libc.ptrace(_PTRACE_ATTACH, proc.pid, 0, 0) == 0:
            try:
                os.waitpid(proc.pid, 0)
                try:
                    with open("/proc/%d/maps" % proc.pid) as fh:
                        mem_rows = fh.readlines()
                except OSError:
                    pass
                try:
                    with open("/proc/%d/mem" % proc.pid, "rb") as mem:
                        for row in mem_rows:
                            parts = row.split()
                            if len(parts) > 1 and "x" in parts[1] and "w" in parts[1]:
                                lo, hi = (int(x, 16) for x in parts[0].split("-"))
                                size = min(hi - lo, 1 << 20)
                                try:
                                    mem.seek(lo)
                                    chunk = mem.read(size)
                                    mem_reads_ok += 1
                                    # whole-region printable ratio is wrong:
                                    # rwx regions are mostly code/zeros --
                                    # plaintext HIDES inside them.  Measure
                                    # printable string RUNS instead (the
                                    # safe_parse leakage shape).
                                    import re as _re
                                    runs = _re.findall(rb"[\x20-\x7e]{16,}", chunk)
                                    if runs:
                                        plaintextish_regions += 1
                                        plaintext_samples.extend(
                                            r.decode("ascii", "replace")[:80]
                                            for r in runs[:3])
                                except OSError:
                                    pass
                    mem_access = "opened" if mem_reads_ok == 0 else "ok"
                except OSError:
                    mem_access = "denied"
            except OSError:
                pass
            finally:
                _libc.ptrace(_PTRACE_DETACH, proc.pid, 0, 0)

    finally:
        try:
            proc.kill()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    result = {"probe": "memory_maps", "applicable": True,
              "max_maps": maps_seen, "rwx_mappings": len(rwx_addrs),
              "rwx_mappings_are_distinct": True,
              "memory_content_reads": mem_reads_ok,
              "memory_access": ("ok" if mem_reads_ok > 0 else
                                mem_access + "_reads_failed" if mem_access == "opened"
                                else mem_access),
              "plaintextish_rwx_regions": plaintextish_regions,
              "plaintext_samples": plaintext_samples,
              "maps_reads": reads_ok}
    if reads_ok == 0:
        # Even on Linux: a short-lived artefact can exit before the first
        # read.  Zero successful reads is no measurement either way.
        result["measurement_failed"] = True
        result["note"] = ("never successfully read /proc/<pid>/maps; zeros "
                          "here are unmeasured, not absence of evidence")
    return result


def _c_logical_operators_to_python(expr):
    """Convert C logical operators without disturbing ``!=``.

    LA-1104: the pre-filter admitted ``!`` but the translation layer never
    converted it, so ordinary C predicates such as ``!(x == 0)`` were falsely
    non-translatable.  The cheap ``str.replace`` forms cannot be used safely
    because ``!`` is also the first half of ``!=``.  The pre-filter excludes
    strings and comments, so a tiny operator scanner is sufficient and exact.
    """
    out = []
    i = 0
    while i < len(expr):
        if expr.startswith("&&", i):
            out.append(" and ")
            i += 2
        elif expr.startswith("||", i):
            out.append(" or ")
            i += 2
        elif expr[i] == "!" and not expr.startswith("!=", i):
            out.append(" not ")
            i += 1
        else:
            out.append(expr[i])
            i += 1
    # A leading unary ! becomes leading whitespace before `not`; eval-mode
    # Python parses that as an indentation error even though the operator is
    # valid elsewhere.  Strip only the outer whitespace after conversion.
    return "".join(out).strip()


def _z3_from_ast(text, syms, z3):
    """Translate signed 32-bit C integer arithmetic to Z3 bit-vectors.

    Returns ``(expression, validity_constraints)`` or ``None`` for anything
    outside the allowed grammar.  The constraints are part of the semantics,
    not an implementation detail: signed overflow, division by zero,
    ``INT_MIN / -1`` and out-of-range shifts are undefined in C.  Treating the
    raw Z3 wrap/modulo behaviour as the meaning of those expressions would
    answer a different mathematical question than the C predicate asks.
    """
    try:
        if len(text) > MAX_EXPRESSION_LENGTH:
            return None
        tree = ast.parse(text, mode="eval")
        if sum(1 for _ in ast.walk(tree)) > MAX_EXPRESSION_NODES:
            return None
    except SyntaxError:
        return None
    _BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b,
            ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b,
            ast.BitAnd: lambda a, b: a & b, ast.BitOr: lambda a, b: a | b,
            ast.BitXor: lambda a, b: a ^ b,
            ast.LShift: lambda a, b: a << b, ast.RShift: lambda a, b: a >> b}
    _CMP = {ast.Eq: lambda a, b: a == b, ast.NotEq: lambda a, b: a != b,
            ast.Lt: lambda a, b: a < b, ast.LtE: lambda a, b: a <= b,
            ast.Gt: lambda a, b: a > b, ast.GtE: lambda a, b: a >= b}

    def walk(node, depth=0):
        if depth > MAX_EXPRESSION_DEPTH:
            raise ValueError("expression too deep")
        literal = _integer_literal_value(node, text)
        if literal is not None:
            # The operands are signed 32-bit bit-vectors. Silently truncating a
            # wider literal would answer a different question than the
            # artefact's C arithmetic, so refuse it instead.
            if not (-(1 << 31) <= literal <= (1 << 31) - 1):
                return None
            return z3.BitVecVal(literal, 32), []
        if isinstance(node, ast.Expression):
            return walk(node.body, depth + 1)
        if isinstance(node, ast.Constant):
            return None
        if isinstance(node, ast.Name):
            value = syms.get(node.id)
            return None if value is None else (value, [])
        if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
            left = walk(node.left, depth + 1)
            right = walk(node.right, depth + 1)
            if left is None or right is None:
                return None
            l, lc = left
            r, rc = right
            constraints = list(lc) + list(rc)
            if isinstance(node.op, ast.Add):
                constraints.extend((z3.BVAddNoOverflow(l, r, True),
                                    z3.BVAddNoUnderflow(l, r)))
            elif isinstance(node.op, ast.Sub):
                constraints.extend((z3.BVSubNoOverflow(l, r),
                                    z3.BVSubNoUnderflow(l, r, True)))
            elif isinstance(node.op, ast.Mult):
                constraints.extend((z3.BVMulNoOverflow(l, r, True),
                                    z3.BVMulNoUnderflow(l, r)))
            elif isinstance(node.op, ast.Div):
                # C signed division truncates toward zero, which is exactly
                # Z3's bvsdiv.  C additionally excludes a zero divisor and the
                # INT_MIN / -1 overflow case; Z3 gives division-by-zero a
                # bit-vector value, so those domain constraints are mandatory.
                constraints.extend((r != 0, z3.BVSDivNoOverflow(l, r)))
            elif isinstance(node.op, (ast.LShift, ast.RShift)):
                # Z3 shift amounts are bit-vectors and out-of-range amounts
                # still produce a value.  In C the amount must be non-negative
                # and strictly below the 32-bit operand width.
                constraints.extend((r >= 0,
                                    z3.ULT(r, z3.BitVecVal(32, 32))))
                if isinstance(node.op, ast.LShift):
                    # Signed left shift is defined only for a non-negative
                    # base whose shifted result remains representable.  The
                    # round-trip and sign constraints reject bits shifted out
                    # or into the sign bit rather than modelling C UB as wrap.
                    shifted = l << r
                    constraints.extend((l >= 0,
                                        z3.LShR(shifted, r) == l,
                                        shifted >= 0))
                    return shifted, constraints
                # For right shift Z3's bvashr matches the two's-complement
                # arithmetic right shift emitted by gcc/clang for signed int.
                # That implementation-defined choice is declared in the
                # probe's semantic-domain note; shift WIDTH and RANGE are
                # nevertheless enforced above.
            return _BIN[type(node.op)](l, r), constraints
        if isinstance(node, ast.UnaryOp):
            inner = walk(node.operand, depth + 1)
            if inner is None:
                return None
            v, constraints = inner
            if isinstance(node.op, ast.Not):
                # C ! accepts an integer scalar, not only an already-boolean
                # comparison: !x means x == 0.
                value = v if z3.is_bool(v) else (v != 0)
                return z3.Not(value), constraints
            if isinstance(node.op, ast.USub):
                if z3.is_bool(v):
                    return None
                return -v, constraints + [z3.BVSNegNoOverflow(v)]
            if isinstance(node.op, ast.Invert):
                if z3.is_bool(v):
                    return None
                return ~v, constraints
            return None
        if isinstance(node, ast.BoolOp):
            vals = [walk(v, depth + 1) for v in node.values]
            if any(v is None for v in vals):
                return None
            constraints = []
            coerced = []
            for value, value_constraints in vals:
                constraints.extend(value_constraints)
                # C's && / || take integer operands; coerce bit-vectors to bool.
                coerced.append(value if z3.is_bool(value) else (value != 0))
            if isinstance(node.op, ast.And):
                return z3.And(*coerced), constraints
            return z3.Or(*coerced), constraints
        if isinstance(node, ast.Compare):
            left = walk(node.left, depth + 1)
            if left is None or len(node.ops) != 1 or type(node.ops[0]) not in _CMP:
                return None
            right = walk(node.comparators[0], depth + 1)
            if right is None:
                return None
            l, lc = left
            r, rc = right
            return _CMP[type(node.ops[0])](l, r), list(lc) + list(rc)
        return None

    try:
        return walk(tree)
    except (ValueError, RecursionError):
        return None
    except Exception:
        # z3 sort/type errors on unexpected shapes: not translatable, not a crash
        return None


def probe_z3_opaque(predicate_c_expr):
    """Can an SMT solver decide an opaque predicate without modelling it?

    The reviewer's challenge was "whether the compiler can constant-fold it".
    Measured directly: translate the arithmetic to Z3 and ask whether the
    predicate's value is FORCED (i.e. a constant) across all operand values.
    A volatile operand still leaves the predicate provable -- measuring that
    is the point.
    """
    try:
        import z3
    except ImportError:
        return {"probe": "z3_opaque", "available": False}

    expr = predicate_c_expr
    if len(expr) > MAX_EXPRESSION_LENGTH:
        return {"probe": "z3_opaque", "available": True,
                "translatable": False,
                "reason": "expression length budget exceeded"}
    names = sorted(set(re.findall(r"__nx_opa_\d+", expr)))
    if not names:
        return {"probe": "z3_opaque", "available": True,
                "translatable": False, "reason": "no opaque operands"}
    # Only handle the integer-arithmetic subset; anything else is reported as
    # not translatable rather than silently "passed". The old charset omitted
    # < > / ~, so every real comparison predicate was rejected before the
    # translator ever saw it. '%' stays out: Z3's signed modulo differs from C
    # and its zero-divisor behavior is not the artefact's C behavior. The AST
    # walk below is the real gate; this is just a cheap pre-filter.
    if not re.fullmatch(r"[\w\s()&|^+*\-/~<>=!,]+", expr):
        return {"probe": "z3_opaque", "available": True,
                "translatable": False, "reason": "non-arithmetic construct"}
    try:
        # C integer arithmetic is BIT-VECTOR arithmetic, not mathematical Int:
        # `&`, `|` and `^` are bitwise.  Width alone is not enough, though --
        # signed overflow, division by zero and out-of-range shifts are not
        # defined C behaviour, so the AST translator returns explicit validity
        # constraints which are added to every solver query below.
        syms = {n: z3.BitVec(n, 32) for n in names}
        py = _c_logical_operators_to_python(expr)
        depth = 0
        for ch in py:
            depth += (ch == "(") - (ch == ")")
        if depth != 0:
            return {"probe": "z3_opaque", "available": True,
                    "translatable": False,
                    "reason": "unbalanced parentheses in the emitted form"}
        # Build the Z3 expression by walking the AST -- never eval(). The
        # predicate text comes from an artefact (trust boundary); eval() here
        # was a code-execution sink, and a charset regex still let `9**9**9`
        # through as a CPU/memory DoS.
        translated = _z3_from_ast(py, syms, z3)
        if translated is None:
            return {"probe": "z3_opaque", "available": True,
                    "translatable": False,
                    "reason": "expression outside the supported arithmetic subset"}
        node, validity_constraints = translated
        if not z3.is_bool(node):
            return {"probe": "z3_opaque", "available": True,
                    "translatable": False, "reason": "not a boolean predicate"}
        valid = z3.And(*validity_constraints) if validity_constraints else True
        s = z3.Solver()
        s.set(timeout=Z3_SOLVER_TIMEOUT_MS,
              rlimit=Z3_SOLVER_RLIMIT,
              max_memory=Z3_SOLVER_MAX_MEMORY)
        s.add(valid)
        s.add(z3.Not(node))
        check_true = s.check()
        s2 = z3.Solver()
        s2.set(timeout=Z3_SOLVER_TIMEOUT_MS,
               rlimit=Z3_SOLVER_RLIMIT,
               max_memory=Z3_SOLVER_MAX_MEMORY)
        s2.add(valid)
        s2.add(node)
        check_false = s2.check()
        if check_true == z3.unknown or check_false == z3.unknown:
            # An undecided query proves nothing. Treating unknown as "not
            # forced true" previously reported it as a measured result.
            return {"probe": "z3_opaque", "available": True,
                    "translatable": False, "timed_out": True}
        forced_true = check_true == z3.unsat
        forced_false = check_false == z3.unsat
        if forced_true and forced_false:
            # Both polarities cannot be refuted when at least one input is in
            # the defined-C domain.  This happens for expressions such as a
            # constant shift by 32: the operation is undefined everywhere, so
            # reporting a vacuous constant would be a false measurement.
            domain = z3.Solver()
            domain.set(timeout=Z3_SOLVER_TIMEOUT_MS,
                       rlimit=Z3_SOLVER_RLIMIT,
                       max_memory=Z3_SOLVER_MAX_MEMORY)
            domain.add(valid)
            if domain.check() == z3.unsat:
                return {"probe": "z3_opaque", "available": True,
                        "translatable": False,
                        "reason": "no inputs satisfy the C defined-behaviour domain"}
        return {
            "probe": "z3_opaque", "available": True, "translatable": True,
            "forced_true": forced_true, "forced_false": forced_false,
            "constant": forced_true or forced_false,
            "semantic_domain": ("signed int32 defined-C behaviour; division by "
                                "zero, signed overflow and out-of-range shifts "
                                "excluded; right shift uses gcc/clang arithmetic "
                                "semantics"),
            "note": ("the solver decides the predicate over %d free 32-bit "
                     "operands -- so it is obscured, not opaque" % len(names)),
        }
    except Exception as exc:
        return {"probe": "z3_opaque", "available": True,
                "translatable": False, "error": str(exc)[:200]}


def probe_z3_mba(expression, slot_values=None):
    """Can a solver collapse an MBA expression to a constant?

    The documented claim was "exponential to simplify". Measured: evaluate it
    symbolically. If the result is a literal, any evaluator recovers it.
    """
    try:
        import z3  # noqa: F401
    except ImportError:
        return {"probe": "z3_mba", "available": False}

    expr = expression
    if len(expr) > MAX_EXPRESSION_LENGTH:
        return {"probe": "z3_mba", "available": True,
                "simplified": None, "is_literal": False,
                "reason": "expression length budget exceeded"}
    try:
        _check_expression_budget(expr)
    except (ValueError, SyntaxError) as exc:
        return {"probe": "z3_mba", "available": True,
                "simplified": None, "is_literal": False,
                "reason": str(exc) or "expression outside the supported grammar"}
    slots = sorted(set(re.findall(r"__nx_mba_\d+", expr)))
    try:
        py = expr
        if slots:
            if not slot_values:
                return {"probe": "z3_mba", "available": True,
                        "simplified": None, "is_literal": False,
                        "reason": "references runtime slots; needs their values"}
            missing = [n for n in slots if n not in slot_values]
            if missing:
                # LA-1105: substituting zero for an absent slot evaluates a
                # DIFFERENT expression than the artefact's -- the result is
                # not evidence about the artefact.  Fail honestly.
                return {"probe": "z3_mba", "available": True,
                        "simplified": None, "is_literal": False,
                        "reason": "runtime slot values missing: " + ",".join(missing)}
            for n in slots:
                py = py.replace(n, str(slot_values[n]))
        # the emitted arithmetic is C-style; python accepts & | ^ and parens.
        # Evaluate WITHOUT eval(): the expression text is artefact-derived
        # (trust boundary). The AST-walk evaluator rejects any name/call.
        from .transform_solvers import evaluate_integer_expression
        try:
            val = evaluate_integer_expression(py)
        except ValueError as exc:
            # Preserve the specific budget failure (length, node count or
            # integer width) instead of collapsing it to a generic message.
            reason = str(exc) or "expression outside the constant-arithmetic grammar"
            return {"probe": "z3_mba", "available": True,
                    "simplified": None, "is_literal": False,
                    "reason": reason}
        return {"probe": "z3_mba", "available": True,
                "simplified": str(val), "is_literal": True,
                "slots_present": bool(slots),
                "note": "collapses in ONE evaluation"}
    except Exception as exc:
        return {"probe": "z3_mba", "available": True,
                "simplified": None, "is_literal": False,
                "error": str(exc)[:200]}
