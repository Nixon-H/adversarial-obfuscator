"""Controlled candidate-universe construction for the transfer evaluations.

LA-989 root fix: the pre-fix candidate universe was every types.FunctionType
binding in a whole vendored module, so universe composition -- module size,
imported helpers, arity spread, aliases -- dominated probe counts and made
cross-task results incomparable.  The attacker model is spec-informed: the
specification pins the target's calling convention, and any real attacker
filters out candidates that cannot even be called with the spec'd inputs at
zero cost, before spending a single probe.  This module implements that
controlled construction mechanically instead of by author choice:

  * candidates are functions the artifact itself DEFINES (ast.FunctionDef /
    AsyncFunctionDef names), never imported or merely-aliased callables
    (the LA-974 boundary, now shared by evaluator and attacker);
  * aliases of one implementation dedup to a single candidate keyed by the
    public name when one exists (the LA-994 boundary);
  * when input arities are supplied, candidates whose positional calling
    convention cannot accept the spec'd input shapes are excluded and
    accounted -- the zero-cost filter any spec-informed attacker applies.

The universe construction is shared by the evaluator and the attacker so the
two universes cannot drift apart again (LA-994 consistency).

LA-996 support: mutate_eval_inputs derives supplementary edge inputs
deterministically from the hand-picked evaluator inputs, strengthening
finite pointwise evidence beyond the few spec examples.  The evidence
remains finite pointwise -- the label is honest -- but coincidental matches
and partial implementations are now exposed on mutated boundary shapes
instead of passing untested.
"""

import ast
import inspect
import types


def positional_arity_bounds(fn):
    """(min_positional, max_positional) for a Python function.

    max_positional is None when the function accepts unbounded positional
    arguments (*args).  Keyword-only parameters do not affect positional
    compatibility.
    """
    try:
        sig = inspect.signature(fn)
    except (TypeError, ValueError):
        return 0, None
    positional = [
        p for p in sig.parameters.values()
        if p.kind in (inspect.Parameter.POSITIONAL_ONLY,
                      inspect.Parameter.POSITIONAL_OR_KEYWORD)
    ]
    required = [p for p in positional if p.default is inspect.Parameter.empty]
    unbounded = any(p.kind is inspect.Parameter.VAR_POSITIONAL
                    for p in sig.parameters.values())
    return len(required), (None if unbounded else len(positional))


def compatible_with_arities(fn, arities):
    """True when fn can be called with every arity in ``arities``.

    This is the mechanical zero-cost filter of the spec-informed attacker:
    the specification fixes how many arguments the target takes, so a
    candidate that cannot even be called with that shape is not a real
    candidate -- probing it would measure noise, not obfuscation.
    """
    min_pos, max_pos = positional_arity_bounds(fn)
    for n in arities:
        if n < min_pos:
            return False
        if max_pos is not None and n > max_pos:
            return False
    return True


def defined_function_names(source_text):
    """Names of functions the artifact source itself defines (LA-974)."""
    try:
        tree = ast.parse(source_text)
    except (SyntaxError, ValueError):
        return set()
    return {n.name for n in ast.walk(tree)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}


def enumerate_universe(source_text, namespace, input_arities=()):
    """The controlled candidate universe for one executed artifact.

    Inputs:
      source_text -- the artifact source (for the defined-names AST filter)
      namespace   -- the executed module namespace
      input_arities -- distinct positional arities of the spec'd inputs;
        when non-empty, incompatible candidates are excluded and accounted.

    Returns a dict with the candidate mapping plus full exclusion accounting,
    so universe composition is reported rather than implicit.
    """
    defined = defined_function_names(source_text)
    all_funcs = {n: v for n, v in namespace.items()
                 if isinstance(v, types.FunctionType) and not n.startswith("__")}
    excluded_not_defined = sorted(n for n in all_funcs if n not in defined)
    in_scope = {n: v for n, v in all_funcs.items() if n in defined}

    # LA-994: aliases of one implementation dedup to a single candidate,
    # keyed by the public name when one exists.
    by_impl = {}
    for name, fn in in_scope.items():
        by_impl.setdefault(id(fn.__code__), []).append((name, fn))
    deduped = {}
    aliases_deduped = 0
    for bindings in by_impl.values():
        names = sorted(n for n, _ in bindings)
        canon = next((n for n in names if not n.startswith("_")), names[0])
        deduped[canon] = dict(bindings)[canon]
        aliases_deduped += len(bindings) - 1

    arity_excluded = []
    candidates = {}
    for name, fn in sorted(deduped.items()):
        if input_arities and not compatible_with_arities(fn, set(input_arities)):
            arity_excluded.append(name)
            continue
        candidates[name] = fn

    return {
        "candidates": candidates,
        "candidates_count": len(candidates),
        "defined_in_artifact": len(in_scope),
        "excluded_not_defined_names": excluded_not_defined,
        "aliases_deduped": aliases_deduped,
        "arity_excluded": len(arity_excluded),
        "arity_excluded_names": arity_excluded,
        "arity_controlled": bool(input_arities),
    }


# --------------------------------------------------------------------------
# LA-996: deterministic supplementary edge inputs
# --------------------------------------------------------------------------

def _mutants(value):
    """Type-shape-preserving boundary mutants for one input value."""
    if isinstance(value, bool):
        return [not value]
    if isinstance(value, int):
        out = [0, -value if value else 1]
    elif isinstance(value, float):
        out = [0.0, -value if value else 1.0]
    elif isinstance(value, str):
        out = ["", value[::-1]]
    elif isinstance(value, list):
        out = [[], list(reversed(value))]
    elif isinstance(value, tuple):
        out = [(), tuple(reversed(value))]
    elif isinstance(value, dict):
        out = [{}]
    else:
        return []
    return [m for m in out if type(m) is type(value) and m != value]


def mutate_eval_inputs(eval_inputs, cap=24):
    """Supplementary inputs derived mechanically from the evaluator inputs.

    For each input tuple, each position is substituted one at a time with
    type-shape-preserving boundary mutants (empty/reversed/zero/negated).
    Deterministic -- no randomness -- so runs reproduce exactly.  Inputs on
    which the reference raises are still usable evidence: raising is a
    behavioral outcome a correct candidate must reproduce.

    The cap bounds evaluation cost; the deterministic prefix is kept.
    """
    supplementary = []
    seen = set()

    def key(tup):
        try:
            return repr(tup)
        except Exception:
            return str(id(tup))

    for args in eval_inputs:
        args = tuple(args)
        seen.add(key(args))
    for args in eval_inputs:
        args = tuple(args)
        for pos, value in enumerate(args):
            for mutant in _mutants(value):
                new = list(args)
                new[pos] = mutant
                new = tuple(new)
                k = key(new)
                if k in seen:
                    continue
                seen.add(k)
                supplementary.append(new)
                if len(supplementary) >= cap:
                    return supplementary
    return supplementary
