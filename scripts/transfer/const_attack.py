"""Constant-literal attack (Experiment v2.0, T_const_split).

Registered instrument -- see ``docs/research/protocol-v2.md`` amendment 1,
corrected by amendment 2 (flatten folded sequences; pre-amendment numbers
are disclosed next to the corrected ones). The arm and the scoring rule
were frozen before any const-arm number was taken; this module implements
the frozen rule and nothing else.

Level: Python BYTECODE. Source is compiled with builtin ``compile()``
(never executed) and the constant pool is walked recursively through the
nested code objects. No AST, so nothing about the transform's source
shape leaks in: the measure sees exactly the literals a signature matcher
would see.

Amendment 2: CPython folds a constant sequence display (list/tuple/set
literal, dict keys) into a single tuple in ``co_consts``. Those nested
elements are flattened, because the searchable literal is the element,
not the container. Pass ``flatten=False`` to reproduce the amendment-1
extractor for the disclosed pre-amendment table.

Development ``P_i``: the distinct literal constants of build ``i``,
tagged by type so ``1`` and ``1.0`` cannot collapse into one another in a
Python set (they compare equal and hash equal).

Apply: the same extraction on ``B_j``.

``S(B_j | P_i) = |P_i & B_j| / |P_i|`` over distinct values, i.e. the
hit rate of a plain literal search.

``S(B_j | P_j)`` is 1.00 by construction (the extractor is deterministic
and complete for a build against itself), so the frozen denominator gate
is satisfied everywhere. The informative gate is C0->C0, which must stay
>= 0.80; if renaming-only builds stop transferring constants, the
instrument is broken and the arm is void.

Scope: this measures literal *search*. It does not measure value
recovery -- ``C`` split as ``C ^ m`` and ``m`` is algebraically
recoverable by an analyst who models the rule. A positive T here
supports "hides literals from search", never "hides values".
"""
import ast
import importlib.util
import platform
import sys
import types

#: Type tags keep equal-comparing values of different types apart.
_TAG_FOR = ((bool, None), (int, "i"), (float, "f"), (bytes, "b"), (str, "s"))

#: Minimum string/bytes length worth calling a literal. One-character
#: strings are structural glue (separators, format chars) and are noise
#: in every build; the rule is fixed here, before measurement.
MIN_TEXT_LEN = 2

#: Amendment 2: flatten tuple/frozenset constants into their elements.
#: Fixed before the corrected number; ``flatten=False`` reproduces the
#: amendment-1 instrument for disclosure.
FLATTEN_SEQUENCES = True


def _tag(value):
    """Return the type tag for *value*, or None when it is not a literal."""
    if isinstance(value, bool):
        return None          # True/False are syntax, not obfuscated literals
    if isinstance(value, int):
        return "i"
    if isinstance(value, float):
        return "f"
    if isinstance(value, bytes):
        return "b" if len(value) >= MIN_TEXT_LEN else None
    if isinstance(value, str):
        if len(value) < MIN_TEXT_LEN:
            return None
        if value.startswith("_"):
            # Sentinel/dunder-ish names are emitted by the toolchain and
            # would measure the toolchain, not the program's literals.
            return None
        return "s"
    return None


def _flatten(seq, flatten):
    """Yield scalars inside a folded sequence constant, recursively."""
    for item in seq:
        if isinstance(item, types.CodeType):
            continue
        if flatten and isinstance(item, (tuple, frozenset)):
            for inner in _flatten(item, flatten):
                yield inner
        else:
            yield item


def _walk(code, flatten=FLATTEN_SEQUENCES, stats=None):
    """Yield every non-code constant in *code*, recursing into nested codes.

    On 3.10 the compiler stores a def's qualname as a plain string
    constant right after the code object (``<code values>, 'values',
    ...``); 3.11+ moved it to ``co_qualname``.  Emitting it as a literal
    made the string pool -- and every S() denominator -- version
    dependent, so the qualname slot is skipped by position: a string that
    directly follows a code object and repeats its ``co_name`` is the
    compiler's qualname, not a literal.
    """
    consts = code.co_consts
    for index, const in enumerate(consts):
        if isinstance(const, types.CodeType):
            for inner in _walk(const, flatten, stats):
                yield inner
        elif isinstance(const, str) and index:
            prev = consts[index - 1]
            if isinstance(prev, types.CodeType) and const == prev.co_name:
                # LA-969: this suppression is POSITIONALLY AMBIGUOUS -- a
                # program that genuinely contains the string literal
                # equal to the enclosing function's name in the qualname
                # slot is indistinguishable from the compiler's qualname
                # emission.  The drop is counted and surfaced rather
                # than silent: consumers can see exactly how much of the
                # profile is missing by construction.
                if stats is not None:
                    stats["qualname_suppressed"] = (
                        stats.get("qualname_suppressed", 0) + 1)
                continue
            yield const
        elif flatten and isinstance(const, (tuple, frozenset)):
            for inner in _flatten(const, flatten):
                yield inner
        else:
            yield const


def _inline_small_ints(code):
    """Yield ints 3.14 keeps in the instruction stream, not in co_consts.

    Python 3.14 encodes 0..255 as ``LOAD_SMALL_INT`` operands, so a
    literal search over ``co_consts`` alone sees a *subset* of the pool
    on that interpreter -- measured here as {7} instead of {7, 11} for
    ``[[[7, 11]]]``.  The value is still a literal in the program, so it
    belongs in the profile; without this the S() denominator shrinks on
    3.14 and the arm is not comparable across the matrix.
    """
    try:
        import dis as _dis
        instructions = _dis.get_instructions(code)
    except Exception:
        return
    for ins in instructions:
        if ins.opname == "LOAD_SMALL_INT" and isinstance(ins.arg, int):
            yield ins.arg


def _inline_or_const_walk(code, flatten, stats=None):
    for value in _walk(code, flatten, stats):
        yield value
    # Inline operands live per code object, so walk the nested ones too.
    stack = [code]
    while stack:
        current = stack.pop()
        for value in _inline_small_ints(current):
            yield value
        stack.extend(c for c in current.co_consts
                     if isinstance(c, types.CodeType))


CONST_PROFILE_FORMAT = "cpython-constant-pool-canonical-v1"


def interpreter_metadata():
    """Compatibility provenance for compiler-dependent constant profiles."""
    return {
        "profile_format": CONST_PROFILE_FORMAT,
        "implementation": platform.python_implementation(),
        "python_version": sys.version.split()[0],
        "python_version_major_minor": list(sys.version_info[:2]),
        "bytecode_magic_hex": importlib.util.MAGIC_NUMBER.hex(),
        "compile_optimize": 0,
        "valid_comparison_scope": ("same Python implementation, major.minor "
                                   "version, bytecode magic, optimization, and profile format"),
    }


def profiles_compatible(p_i, b_j):
    """Whether two extracted profiles may validly be compared."""
    ea = (p_i or {}).get("environment") or {}
    eb = (b_j or {}).get("environment") or {}
    if not ea or not eb:
        return False
    keys = ("profile_format", "implementation", "python_version_major_minor",
            "bytecode_magic_hex", "compile_optimize")
    return all(ea.get(k) == eb.get(k) for k in keys)


def independent_literal_validation(source, flatten=None):
    """Non-circular comparison against AST-visible program literals.

    The bytecode self-score is tautological and cannot detect extraction
    loss.  This independent AST view is not the same representation (the
    compiler folds, drops, and rewrites literals), so equality is not
    demanded; the count deltas are quantitative uncertainty evidence.
    """
    prof = extract(source, flatten=flatten)
    if not prof.get("ok"):
        return {"ok": False, "reason": prof.get("reason")}
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError) as exc:
        return {"ok": False, "reason": "ast-unparseable: %s" % exc}
    ast_values = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant):
            tag = _tag(node.value)
            if tag is not None:
                ast_values.add((tag, node.value))
    compiler_values = set(prof["values"])
    missing = ast_values - compiler_values
    extra = compiler_values - ast_values
    return {
        "ok": True,
        "method": "independent-ast-cross-check",
        "ast_literal_count": len(ast_values),
        "compiler_profile_count": len(compiler_values),
        "ast_literals_missing_from_compiler_count": len(missing),
        "compiler_only_constants_count": len(extra),
        "qualname_suppressed_count": prof.get("qualname_suppressed_count", 0),
        "interpretation": ("quantified representation uncertainty; differences "
                           "include legitimate compiler folding/dropping and are "
                           "not automatic extraction errors"),
    }


def extract(source, flatten=None):
    """Extract the literal-constant profile of one build.

    ``flatten`` defaults to :data:`FLATTEN_SEQUENCES` (amendment 2).
    Returns ``{"ok": True, "values": set[(tag, value)], "by_tag": {...},
    "n": int}`` or ``{"ok": False, "reason": str}``.
    """
    if flatten is None:
        flatten = FLATTEN_SEQUENCES
    if not isinstance(source, str):
        return {"ok": False, "reason": "not-source"}
    try:
        top = compile(source, "<nxk-const>", "exec", optimize=0)
    except SyntaxError as exc:
        return {"ok": False, "reason": "uncompilable: %s" % (exc,)}
    except Exception as exc:                                  # pragma: no cover
        return {"ok": False, "reason": "compile-error: %s" % (exc,)}
    values = set()
    by_tag = {"i": set(), "f": set(), "b": set(), "s": set()}
    stats = {}
    for const in _inline_or_const_walk(top, flatten, stats):
        tag = _tag(const)
        if tag is None:
            continue
        try:
            values.add((tag, const))
        except TypeError:                                     # pragma: no cover
            continue
        by_tag[tag].add(const)
    # LA-968: the profile is a COMPILER-CONSTANT-POOL measurement, not a
    # pure program-literal set.  Compiler-generated constants (dead-code
    # remnants, optimized representations, metadata artifacts) are
    # inseparable from program literals at this representation; the
    # exclusion rules (underscore-prefixed strings, bools by design)
    # drop genuine literals when they collide with the rules.  These
    # semantics are declared machine-readably so no consumer can read
    # the profile as the literal set the program contains.
    return {"ok": True, "values": values, "by_tag": by_tag, "n": len(values),
            "profile_semantics": "compiler_constant_pool_proxy_not_pure_literal_set",
            "exclusion_rules_visible": {
                "underscore_prefixed_strings_excluded": True,
                "bools_excluded_by_design": True,
                "qualname_slots_suppressed_positionally": True,
            },
            "version_dependence": ("CPython bytecode representation, constant "
                                   "folding, and inline literal opcodes vary by "
                                   "interpreter version; cross-version comparisons "
                                   "carry unquantified uncertainty"),
            "qualname_suppressed_count": stats.get("qualname_suppressed", 0),
            "environment": interpreter_metadata(),
            "uncertainty_reporting": {
                "cross_version_comparisons_valid": False,
                "qualname_suppressed_count": stats.get("qualname_suppressed", 0),
                "independent_validation_method": "independent_literal_validation",
            }}


def score(p_i, b_j, tag=None):
    """Hit rate of ``P_i``'s literals inside build ``B_j``.

    ``tag`` restricts both sides to one type class (``"i"`` for the
    integer subset, ``"s"`` for the string specificity control).

    Returns ``(S, n_total, n_hit)``; ``S`` is ``None`` when ``P_i`` holds
    nothing of that class (nothing to measure, caller excludes).
    """
    if not p_i.get("ok") or not b_j.get("ok"):
        return None, 0, 0
    if not profiles_compatible(p_i, b_j):
        return None, 0, 0
    if tag is None:
        wanted, found = p_i["values"], b_j["values"]
    else:
        wanted = {(tag, v) for v in p_i["by_tag"].get(tag, ())}
        found = {(tag, v) for v in b_j["by_tag"].get(tag, ())}
    total = len(wanted)
    if total == 0:
        return None, 0, 0
    hits = len(wanted & found)
    return hits / total, total, hits


def self_score(source, flatten=None):
    """``S(B_j | P_j)``: must be 1.00 (denominator-gate sanity)."""
    prof = extract(source, flatten=flatten)
    if not prof["ok"]:
        return None, 0, 0, prof["reason"]
    s, total, hits = score(prof, prof)
    # LA-971: self-overlap is definitional.  It is not instrument
    # validation and must never be consumed as a denominator gate.
    return s, total, hits, "tautological-self-comparison-not-validation"


def transfer(p_i_source, b_j_source, tag=None, flatten=None):
    """Convenience: extract both sides and score in one call."""
    p_i = extract(p_i_source, flatten=flatten)
    b_j = extract(b_j_source, flatten=flatten)
    if not p_i.get("ok") or not b_j.get("ok"):
        return None, 0, 0, (p_i.get("reason") or b_j.get("reason") or "")
    s, total, hits = score(p_i, b_j, tag=tag)
    return s, total, hits, "ok"
