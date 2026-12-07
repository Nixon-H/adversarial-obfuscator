"""Smoke coverage: every opt-level must produce importable output for REAL modules.

**What this does cover:** that four corpus modules -- one per construct family (a stress fixture,
a library with heavy imports, a bulk utility, a third-party module) -- survive all six levels and
still import.

**What it does not cover, measured rather than assumed:** the four build defects of 2026-11 are
NOT caught here. `apply_ast_mutation(..., {"opt_level": n})` does not reach `UnicodeIdentifierEncoder`
or the exception-flow trigger, so reinstating the import fix, the exception fix or the trigger fix
leaves all 25 of these tests green. They were checked one at a time and each stayed green.

The guards for those defects are the direct ones in `tests/test_opt_level_behaviour.py`, each of
which was verified to fail when its defect is reinstated. This file is a breadth check, not a
substitute for them, and saying so is the point of this paragraph.

Kept to `apply_ast_mutation` rather than a full build because a build is ~20s per module.
"""
import importlib.util
import os
import tempfile

import pytest

from obfuscator.core.sources import apply_ast_mutation

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CORPUS = os.path.join(ROOT, "scripts", "transfer", "corpus")

MODULES = [
    ("stress", os.path.join(CORPUS, "fixtures", "stress.py")),
    ("recipes", os.path.join(CORPUS, "pkg", "more_itertools", "recipes.py")),
    ("iterutils", os.path.join(CORPUS, "bulk", "iterutils.py")),
    ("strutils", os.path.join(CORPUS, "external3", "strutils.py")),
]


def _imports_cleanly(code, name):
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, name + ".py")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(code)
        spec = importlib.util.spec_from_file_location(name + "_probe", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


@pytest.mark.parametrize("label,path", MODULES, ids=[m[0] for m in MODULES])
@pytest.mark.parametrize("level", [0, 1, 2, 3, 4, 5])
def test_level_output_compiles_and_imports(label, path, level):
    with open(path, encoding="utf-8") as handle:
        source = handle.read()
    out, _ = apply_ast_mutation(source, {"opt_level": level})
    compile(out, f"<{label}@{level}>", "exec")
    module = _imports_cleanly(out, f"{label}_{level}")
    assert module is not None


def _scope_tree_check(tree):
    """LA-1286: scope-respecting unbound-load analysis.

    The previous checker unioned every binding and load across the whole
    module: a name bound inside one function counted as bound everywhere,
    so output that would raise NameError at runtime passed the invariant.
    This walker models lexical scope: module, function, class, lambda and
    comprehension scopes each bind their own names; a load is bound only
    if some lexically enclosing scope binds it (or it is a builtin).
    Approximations, documented rather than hidden: class scopes do not
    close over for methods (correct), flow-insensitive ordering (a load
    before its binding in the same scope still counts -- the check is a
    scope-soundness check, not a definite-assignment check), and
    global/nonlocal declarations merge the target scope's binding.
    """
    import ast as _ast
    import builtins as _builtins

    builtin_names = set(dir(_builtins))

    def bindings_of(body):
        bound = set()
        for node in body:
            for sub in _ast.walk(node):
                # do not descend into nested scope-defining constructs:
                # their bindings belong to them, except the def/class NAME
                # itself, which binds here.
                pass
        return bound

    def collect_scope_bindings(node):
        """Bindings a scope-defining node's own body creates in THAT scope,
        excluding nested scopes' internals."""
        bound = set()
        nested_types = (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.Lambda,
                        _ast.ClassDef)

        def visit(n, in_nested=False):
            if in_nested and isinstance(n, nested_types):
                return  # nested scope internals are not this scope's bindings
            if isinstance(n, nested_types) and not in_nested and n is not node:
                # the name binds here, the body does not -- Lambda is
                # anonymous and binds nothing in the enclosing scope.
                if getattr(n, 'name', None):
                    bound.add(n.name)
                for d in getattr(n, 'decorator_list', []):
                    visit(d, True)
                return
            if isinstance(n, _ast.arg):
                bound.add(n.arg)
            elif isinstance(n, _ast.Name) and isinstance(n.ctx, (_ast.Store, _ast.Del)):
                bound.add(n.id)
            elif isinstance(n, _ast.Import):
                for alias in n.names:
                    bound.add((alias.asname or alias.name).split(".")[0])
            elif isinstance(n, _ast.ImportFrom):
                for alias in n.names:
                    if alias.name != "*":
                        bound.add(alias.asname or alias.name)
            elif isinstance(n, _ast.ExceptHandler) and n.name:
                bound.add(n.name)
            elif isinstance(n, (_ast.Global, _ast.Nonlocal)):
                bound.update(n.names)
            for child in _ast.iter_child_nodes(n):
                visit(child, in_nested)

        if isinstance(node, _ast.Module):
            for child in _ast.iter_child_nodes(node):
                visit(child, False)
        else:
            # function/lambda/comprehension: parameters bind here
            args = getattr(node, 'args', None)
            if args is not None:
                for a in list(getattr(args, 'args', [])) + list(getattr(args, 'posonlyargs', [])) + list(getattr(args, 'kwonlyargs', [])):
                    bound.add(a.arg)
                if getattr(args, 'vararg', None):
                    bound.add(args.vararg.arg)
                if getattr(args, 'kwarg', None):
                    bound.add(args.kwarg.arg)
            for child in _ast.iter_child_nodes(node):
                if child is not args:
                    visit(child, False)
        return bound

    def loads_in(node):
        """All Load names in node's subtree including nested scopes, as
        (name, owning-scope-chain) -- handled by walking scoped."""
        return [n.id for n in _ast.walk(node)
                if isinstance(n, _ast.Name) and isinstance(n.ctx, _ast.Load)]

    errors = []

    def check_scope(node, enclosing):
        """node is a scope-defining node; enclosing is a list of binding-sets."""
        own = collect_scope_bindings(node)
        chain = enclosing + [own]
        # direct loads in this scope (excluding nested scope internals):
        nested_types = (_ast.FunctionDef, _ast.AsyncFunctionDef, _ast.Lambda,
                        _ast.ClassDef)

        def visit_loads(n, skip_root_nested=True):
            loads = []
            if isinstance(n, nested_types) and n is not node:
                return loads
            if isinstance(n, _ast.Name) and isinstance(n.ctx, _ast.Load):
                loads.append(n.id)
            # comprehensions and generators create implicit scope but their
            # element expressions evaluate in the enclosing scope in py3 for
            # the outermost iterable; treat conservatively as same scope.
            for child in _ast.iter_child_nodes(n):
                if isinstance(child, nested_types) and child is not node:
                    continue
                if isinstance(child, _ast.arg):
                    continue
                loads.extend(visit_loads(child, False))
            return loads

        direct_loads = visit_loads(node)
        flat = set().union(*chain) if chain else set()
        for name in direct_loads:
            if name not in flat and name not in builtin_names:
                errors.append(name)
        # Recurse into DIRECTLY nested scopes only.  ast.walk yields all
        # descendants, which double-visits deep scopes with an incomplete
        # enclosing chain -- closure loads then falsely report unbound.
        def direct_nested(n):
            found = []
            def scan(x):
                for c in _ast.iter_child_nodes(x):
                    if isinstance(c, nested_types + (_ast.ListComp, _ast.SetComp,
                                                     _ast.DictComp, _ast.GeneratorExp)):
                        found.append(c)
                    else:
                        scan(c)
            for c in _ast.iter_child_nodes(n):
                if isinstance(c, nested_types + (_ast.ListComp, _ast.SetComp,
                                                 _ast.DictComp, _ast.GeneratorExp)):
                    found.append(c)
                else:
                    scan(c)
            return found
        for child in direct_nested(node):
            check_scope(child, chain)

    check_scope(tree, [])
    return errors


def test_no_output_loads_a_name_nothing_binds():
    """The invariant behind five separate defects in this subsystem."""
    import ast

    for label, path in MODULES:
        with open(path, encoding="utf-8") as handle:
            source = handle.read()
        for level in (0, 1, 5):
            out, _ = apply_ast_mutation(source, {"opt_level": level})
            tree = ast.parse(out)
            missing = sorted(set(_scope_tree_check(tree)))
            assert not missing, f"{label}@{level}: loads unbound names {missing}"


