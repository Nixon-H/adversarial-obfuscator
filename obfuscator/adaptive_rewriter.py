"""
Item 74: Adaptive Adversarial Rewriting - Applies replacement protections
based on WeaknessProfile from benchmark feedback.
"""

import ast
import hashlib
import base64
import json
import os
import random


def _leading_docstring_index(body):
    """Index just past a leading docstring in a function body (0 or 1).

    Line audit LA-181: Python recognizes __doc__ only when the constant
    string expression is the FIRST statement of the body. Every adaptive
    injection that prepends at index 0 -- opaque wrapping, exec/eval junk --
    silently stripped the docstring from the transformed function."""
    if (body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)):
        return 1
    return 0

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_DEFAULT_HISTORY = os.path.join(_ROOT, "build", "feedback_history.json")


# ---------------------------------------------------------------------------
# Scope-correct renaming support (line audit LA-179)
#
# The original pass built one module-wide rename map and rewrote every
# matching ast.Name anywhere in the file.  Python names are binding-scoped:
# a parameter `x` in one function and an unrelated local `x` in another are
# different bindings, and rewriting both to the same homoglyph silently
# changes which object each reference resolves to.  Correct renaming is
# per-BINDING: every occurrence resolving to a renamed binding changes,
# every other occurrence is untouched.
# ---------------------------------------------------------------------------

_SCOPE_TYPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def _scope_bindings(node):
    """Names bound directly in one scope's region, plus global/nonlocal
    declarations.  Descends into control-flow but NOT into nested
    function/lambda/comprehension scopes (those are different scopes).
    Conservative over-approximation is safe: it only ever makes us skip a
    rename, never misapply one."""
    bound, decl_global, decl_nonlocal = set(), set(), set()

    def walk(n):
        for child in ast.iter_child_nodes(n):
            if isinstance(child, _SCOPE_TYPES) or isinstance(
                    child, (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)):
                if isinstance(child, _SCOPE_TYPES):
                    # the def NAME binds in this scope even though the body
                    # is a different scope
                    if hasattr(child, "name"):
                        bound.add(child.name)
                continue
            if isinstance(child, ast.Name) and isinstance(child.ctx, (ast.Store, ast.Del)):
                bound.add(child.id)
            elif isinstance(child, ast.arg):
                bound.add(child.arg)
            elif isinstance(child, (ast.Import, ast.ImportFrom)):
                for a in child.names:
                    bound.add((a.asname or a.name).split(".")[0])
            elif isinstance(child, ast.ClassDef):
                bound.add(child.name)
                continue  # class body is its own scope
            elif isinstance(child, ast.Global):
                decl_global.update(child.names)
            elif isinstance(child, ast.Nonlocal):
                decl_nonlocal.update(child.names)
            elif isinstance(child, ast.NamedExpr) and isinstance(child.target, ast.Name):
                bound.add(child.target.id)
            walk(child)

    # function parameters bind in the function scope
    args = getattr(node, "args", None)
    if args is not None:
        for group in (getattr(args, "posonlyargs", []), args.args,
                      getattr(args, "kwonlyargs", [])):
            for a in group:
                bound.add(a.arg)
        for special in (args.vararg, args.kwarg):
            if special is not None:
                bound.add(special.arg)
    # comprehension targets bind in the comprehension scope
    for gen in getattr(node, "generators", []):
        for t in ast.walk(gen.target):
            if isinstance(t, ast.Name):
                bound.add(t.id)
    walk(node)
    return bound, decl_global, decl_nonlocal


class _ScopeNode:
    __slots__ = ("node", "parent", "bound", "decl_global", "decl_nonlocal",
                 "is_class", "children")

    def __init__(self, node, parent, is_class=False):
        self.node = node
        self.parent = parent
        self.bound, self.decl_global, self.decl_nonlocal = _scope_bindings(node)
        self.is_class = is_class
        self.children = []


class _BindingRenamer(ast.NodeTransformer):
    """Renames occurrences per binding, resolving each name through the
    lexical scope chain exactly as Python does (LEGB, minus builtins which
    are never renamed)."""

    def __init__(self, mapping):
        # mapping: (id(scope_node), name) -> new name, keyed on the AST node
        # object identity of the binding scope
        self.mapping = mapping
        self.stack = []  # list of _ScopeNode, innermost last

    # -- scope entry/exit ---------------------------------------------------
    def _push(self, node, is_class=False):
        sc = _ScopeNode(node, self.stack[-1] if self.stack else None, is_class)
        self.stack.append(sc)
        return sc

    def _pop(self):
        self.stack.pop()

    # -- resolution ---------------------------------------------------------
    def _resolve(self, name):
        """Return the binding scope node for `name`, or None for module/
        builtin resolution."""
        for sc in reversed(self.stack):
            if name in sc.decl_global:
                return "module"
            if name in sc.decl_nonlocal:
                # skip one scope, then resolve in enclosing non-class scopes
                outer = sc.parent
                if outer is not None and name in outer.bound:
                    return outer
                continue
            if name in sc.bound:
                return sc
            if sc.is_class:
                continue  # class scopes don't capture for nested lookups
        return "module"

    def _maybe_rename(self, name):
        binding = self._resolve(name)
        if binding == "module":
            key = (id(self._module_node), name)
        elif binding is None:
            return name
        else:
            key = (id(binding.node), name)
        return self.mapping.get(key, name)

    # -- visitors -----------------------------------------------------------
    def visit_Call(self, node):
        # Keyword arguments name the CALLEE's parameters, so they belong to
        # the callee's scope namespace, not the caller's: renaming the
        # parameter at the def without the keyword here produces
        # "unexpected keyword argument" at runtime.  Resolve the callee the
        # same way _maybe_rename does and rewrite each explicit keyword
        # through the callee scope's mapping.  Attribute calls (methods)
        # and unresolvable callees are left untouched -- conservative
        # identity is the only safe answer when the callee namespace is
        # not statically known.
        func = node.func
        if isinstance(func, ast.Name):
            # The keyword names a parameter of the callee, whose mapping is
            # keyed on the callee's OWN def node -- not the scope where the
            # function name happens to bind.  Index every def once, keyed
            # by (binding scope, original name), then resolve the callee's
            # def node exactly the way _maybe_rename resolves the name.
            binding = self._resolve(func.id)
            if binding == "module":
                name_scope = self._module_node
            else:
                name_scope = getattr(binding, "node", None)
            defnode = self._def_index.get((id(name_scope), func.id)) if name_scope is not None else None
            if defnode is not None:
                for kw in node.keywords:
                    if kw.arg is not None:
                        key = (id(defnode), kw.arg)
                        if key in self.mapping:
                            kw.arg = self.mapping[key]
        self.generic_visit(node)
        return node

    def visit_Name(self, node):
        node.id = self._maybe_rename(node.id)
        return node

    def visit_arg(self, node):
        if self.stack:
            key = (id(self.stack[-1].node), node.arg)
            if key in self.mapping:
                node.arg = self.mapping[key]
        return node

    def _rename_bound_in_current_scope(self, name):
        if not self.stack:
            return name
        key = (id(self.stack[-1].node), name)
        return self.mapping.get(key, name)

    def visit_Global(self, node):
        # a global declaration binds the MODULE-scope spelling
        node.names = [self.mapping.get((id(self._module_node), n), n)
                      for n in node.names]
        return node

    def visit_Import(self, node):
        for a in node.names:
            if a.asname:
                a.asname = self._rename_bound_in_current_scope(a.asname)
            else:
                # `import a.b` binds `a` in this scope
                head = a.name.split(".")[0]
                renamed = self._rename_bound_in_current_scope(head)
                if renamed != head:
                    # cannot rename the module being imported -- the binding
                    # must stay spelled like the module.  Introduce asname:
                    # `import a.b` -> `import a.b as <renamed>` is WRONG
                    # semantically (asname binds a.b, not a).  The correct
                    # conservative answer is to leave it; correctness first.
                    pass
        return node

    def visit_ImportFrom(self, node):
        for a in node.names:
            if a.asname:
                a.asname = self._rename_bound_in_current_scope(a.asname)
        return node

    def visit_ExceptHandler(self, node):
        if node.type is not None:
            self.visit(node.type)
        if node.name:
            # py3 stores the binding as a plain string, not a Name node
            node.name = self._rename_bound_in_current_scope(node.name)
        for stmt in node.body:
            self.visit(stmt)
        return node

    def _rename_def_name(self, node):
        # the def name binds in the ENCLOSING scope
        if self.stack:
            key = (id(self.stack[-1].node), node.name)
            if key in self.mapping:
                node.name = self.mapping[key]

    def visit_FunctionDef(self, node):
        self._rename_def_name(node)
        # decorators and defaults evaluate in the ENCLOSING scope
        for dec in node.decorator_list:
            self.visit(dec)
        for d in node.args.defaults:
            self.visit(d)
        for d in node.args.kw_defaults:
            if d is not None:
                self.visit(d)
        self._push(node)
        for a in (getattr(node.args, "posonlyargs", []) + node.args.args
                  + getattr(node.args, "kwonlyargs", [])):
            self.visit_arg(a)
        for special in (node.args.vararg, node.args.kwarg):
            if special is not None:
                self.visit_arg(special)
        for stmt in node.body:
            self.visit(stmt)
        self._pop()
        return node

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        for d in node.args.defaults:
            self.visit(d)
        for d in node.args.kw_defaults:
            if d is not None:
                self.visit(d)
        self._push(node)
        for a in (getattr(node.args, "posonlyargs", []) + node.args.args
                  + getattr(node.args, "kwonlyargs", [])):
            self.visit_arg(a)
        for special in (node.args.vararg, node.args.kwarg):
            if special is not None:
                self.visit_arg(special)
        self.visit(node.body)
        self._pop()
        return node

    def visit_ClassDef(self, node):
        self._rename_def_name(node)
        for dec in node.decorator_list:
            self.visit(dec)
        for b in node.bases:
            self.visit(b)
        for kw in node.keywords:
            self.visit(kw)
        self._push(node, is_class=True)
        for stmt in node.body:
            self.visit(stmt)
        self._pop()
        return node

    def _visit_comprehension(self, node):
        # first iterable evaluates in the enclosing scope
        self.visit(node.generators[0].iter)
        self._push(node)
        self.visit(node.generators[0].target)
        for cond in node.generators[0].ifs:
            self.visit(cond)
        for gen in node.generators[1:]:
            self.visit(gen.iter)
            self.visit(gen.target)
            for cond in gen.ifs:
                self.visit(cond)
        if hasattr(node, "elt"):
            self.visit(node.elt)
        if isinstance(node, ast.DictComp):
            self.visit(node.value)
        self._pop()
        return node

    visit_ListComp = _visit_comprehension
    visit_SetComp = _visit_comprehension
    visit_DictComp = _visit_comprehension
    visit_GeneratorExp = _visit_comprehension

    def rename_module(self, tree, mapping):
        self._module_node = tree
        # The def index must be built BEFORE any renaming mutates names in
        # place: keyword lookup resolves callees by their original names.
        self._def_index = {}
        def index_defs(scope, container):
            for child in ast.iter_child_nodes(container):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self._def_index[(id(scope), child.name)] = child
                    index_defs(child, child)
                elif isinstance(child, ast.stmt):
                    index_defs(scope, child)
        index_defs(tree, tree)
        self._push(tree)
        for stmt in tree.body:
            self.visit(stmt)
        self._pop()
        return tree


def _collect_scopes(tree):
    """Yield (scope_node, parent_scope_node, is_class) for the module and
    every nested scope, mirroring the transformer's descent. The module
    scope's parent is None; every other scope's parent is the nearest
    enclosing scope node."""
    out = []

    def descend(node, scope_node, is_class, parent_scope):
        out.append((scope_node, parent_scope, is_class))
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.Lambda)):
                descend(child, child, False, scope_node)
            elif isinstance(child, ast.ClassDef):
                descend(child, child, True, scope_node)
            elif isinstance(child, (ast.ListComp, ast.SetComp, ast.DictComp,
                                    ast.GeneratorExp)):
                descend(child, child, False, scope_node)
            else:
                descend_shallow(child, scope_node)

    def descend_shallow(node, scope_node):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                  ast.Lambda)):
                descend(child, child, False, scope_node)
            elif isinstance(child, ast.ClassDef):
                descend(child, child, True, scope_node)
            elif isinstance(child, (ast.ListComp, ast.SetComp, ast.DictComp,
                                    ast.GeneratorExp)):
                descend(child, child, False, scope_node)
            else:
                descend_shallow(child, scope_node)

    descend(tree, tree, False, None)
    return out


def build_binding_rename_map(tree, repl, builtin_names):
    """Construct the per-binding rename map keyed by (id(scope), name).

    Conservative correctness rules (LA-179):
    * names declared nonlocal anywhere are never renamed (resolution is
      cross-scope and the safe answer is to leave them alone);
    * names declared global but not bound at module level are never
      renamed (cross-function globals);
    * a candidate colliding with any spelling already present in its own
      scope is skipped (homoglyph collapse protection);
    * builtins never rename.
    Everything else renames per binding: the resolver in _BindingRenamer
    finds the correct binding scope for every occurrence, so shadowed and
    cross-scope uses each follow their own binding.
    """
    nonlocal_names, global_names = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Nonlocal):
            nonlocal_names.update(node.names)
        elif isinstance(node, ast.Global):
            global_names.update(node.names)

    module_bound, _, _ = _scope_bindings(tree)

    # names bound by `import x` / `import x.y` without asname cannot be
    # renamed at their binding site (the spelling IS the module name), so
    # they must never enter the map -- renaming only the uses orphans them.
    unrenamable = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                if not a.asname:
                    unrenamable.add(a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if not a.asname:
                    unrenamable.add(a.name)

    # Scope-tree-aware collision detection. Renaming a binding to a
    # spelling bound in an ANCESTOR scope shadows that outer binding for
    # every inner reference that keeps its original spelling (the collapse
    # that turned `a + <cyrillic-a-global>` into `param + param`); renaming
    # to a spelling bound in a DESCENDANT scope makes the descendant's own
    # binding capture references that resolve to the renamed outer one.
    # Both directions are silent semantic corruption, so the candidate is
    # rejected when its spelling is bound anywhere in the scope chain,
    # either direction. Independent sibling subtrees cannot interact and
    # do not restrict the map.
    scope_entries = []  # (scope_node, parent, is_class, bound)
    for scope_node, parent_scope, is_class in _collect_scopes(tree):
        bound, _dg, _dn = _scope_bindings(scope_node)
        scope_entries.append((scope_node, parent_scope, is_class, bound))
    parent_of = {id(se[0]): se[1] for se in scope_entries}
    bound_of = {id(se[0]): set(se[3]) for se in scope_entries}
    children_of = {}
    for se in scope_entries:
        children_of.setdefault(id(se[1]) if se[1] is not None else None, []).append(se[0])

    def _ancestor_bindings(scope_node):
        names = set()
        node = parent_of.get(id(scope_node))
        while node is not None:
            names |= bound_of.get(id(node), set())
            node = parent_of.get(id(node))
        return names

    def _descendant_bindings(scope_node):
        names = set()
        stack = list(children_of.get(id(scope_node), []))
        while stack:
            node = stack.pop()
            names |= bound_of.get(id(node), set())
            stack.extend(children_of.get(id(node), []))
        return names

    mapping = {}
    for scope_node, parent_scope, _is_class, bound in scope_entries:
        if _is_class:
            # Line audit LA-180: class-body bindings are the object's
            # ATTRIBUTE interface. Attribute access is dynamic in Python --
            # getattr/hasattr, external receivers, duck typing -- so no
            # static analysis can prove every access spelling. Renaming a
            # method definition while attribute access sites keep the
            # original spelling breaks the object's own interface
            # (AttributeError on `w.close()`), and renaming every attribute
            # spelling rewrites external objects' interfaces instead. Both
            # directions are unsound without receiver-type proof Python
            # cannot provide, so class-scope bindings never enter the map.
            continue
        existing = set(bound)
        chain_bindings = _ancestor_bindings(scope_node) | _descendant_bindings(scope_node)
        used_targets = set()
        for name in sorted(bound):
            if name in builtin_names or name in nonlocal_names or name in unrenamable:
                continue
            if name in global_names and name not in module_bound:
                continue
            # The ``_nx`` machinery namespace is emitted by the protection
            # pipeline itself (VM scaffolding, dispatcher units, runtime
            # helpers, the module-globals capture) and referenced from
            # inside encrypted instruction tables and opaque runtime layers
            # that no source-level rewrite can reach. This pass runs AFTER
            # the VM transform and its reservation machinery, so renaming
            # these bindings — even consistently in the plaintext — orphans
            # the opaque references and the artefact dies at startup with
            # NameError (the --vm-dispatch matrix lane failure shape:
            # `_nx_vm_module_globals` rewritten while encrypted scaffolding
            # keeps the original spelling). Machinery names carry no
            # payload semantics, so leaving them costs nothing.
            if name.startswith('_nx'):
                continue
            candidate = repl(name)
            # collision iff the target spelling is ALREADY a different
            # binding in this scope, anywhere in the enclosing/nested
            # scope chain (shadowing either direction), or two source
            # names map to one target.
            if (candidate == name or candidate in existing
                    or candidate in chain_bindings
                    or candidate in used_targets):
                continue
            mapping[(id(scope_node), name)] = candidate
            used_targets.add(candidate)
    return mapping


class AdaptiveRewriter:
    def __init__(self, history_path: str = _DEFAULT_HISTORY, nonce=None):
        self.history_path = history_path
        self._nonce = nonce
        self._history: list[dict] = []
        self._load_history()

    def _load_history(self):
        if os.path.exists(self.history_path):
            try:
                with open(self.history_path) as f:
                    self._history = json.load(f)
            except (json.JSONDecodeError, IOError):
                self._history = []

    def _save_history(self):
        os.makedirs(os.path.dirname(self.history_path), exist_ok=True)
        with open(self.history_path, "w", encoding="utf-8") as f:
            json.dump(self._history, f, indent=2)

    def rewrite(self, profile, source: str) -> str:
        try:
            tree = ast.parse(source)
        except SyntaxError as _e:
            import logging as _lg
            _lg.warning(f"Adaptive rewriter: SyntaxError in source, returning original: {_e}")
            return source

        if self._nonce is None:
            _nonce = os.urandom(8)
        else:
            _nonce = self._nonce
        entry = {
            "profile": profile.to_dict(),
            # Per-BUILD, not per-source.
            #
            # A plain sha256 of the source is stable, which made two builds of the
            # same input produce the same generated names. An analyst holding both
            # can diff them and cancel the naming entirely -- the polymorphism
            # that makes the output expensive to study disappears.
            #
            # So a fresh nonce is mixed in by default. Passing --seed supplies a
            # fixed nonce instead, which restores byte-reproducible builds for
            # anyone who needs them (debugging, bisection, release verification).
            "source_hash": int.from_bytes(
                hashlib.sha256(
                    source.encode("utf-8", "replace") + _nonce
                ).digest()[:4], "little"),
        }

        for action in profile.recommended_actions:
            if action == "strengthen_symbol_renaming":
                tree = self._apply_homoglyph_renaming(tree)
            elif action == "add_opaque_predicates":
                tree = self._inject_opaque_predicates(tree)
            elif action == "add_exec_eval_patterns":
                tree = self._inject_exec_eval(tree)
            elif action == "add_junk_ast_patterns":
                tree = self._inject_mimicking_junk(tree)
            elif action == "add_decoy_apis":
                tree = self._inject_decoy_apis(tree)
            elif action == "add_misleading_imports":
                tree = self._inject_misleading_imports(tree)
            elif action == "increase_dispatch_fan_out":
                tree = self._duplicate_dispatch(tree)
            elif action == "add_string_encoding":
                tree = self._encode_strings(tree)

        ast.fix_missing_locations(tree)
        result = ast.unparse(tree)

        self._history.append(entry)
        self._save_history()
        return result

    BUILTIN_NAMES = {
        "print", "len", "str", "int", "float", "bool", "list", "dict", "set", "tuple",
        "range", "enumerate", "zip", "map", "filter", "sorted", "reversed",
        "min", "max", "abs", "round", "pow", "divmod", "chr", "ord", "hex", "oct", "bin",
        "ascii", "repr", "type", "isinstance", "issubclass", "callable",
        "hasattr", "getattr", "setattr", "delattr", "open", "input",
        "eval", "exec", "compile", "globals", "locals", "vars", "dir",
        "id", "hash", "object", "super", "bytes", "bytearray", "memoryview",
        "format", "slice", "iter", "next", "any", "all", "complex", "frozenset",
        "Exception", "ValueError", "TypeError", "KeyError", "IndexError",
        "AttributeError", "RuntimeError", "StopIteration", "ImportError",
        "NameError", "OSError", "True", "False", "None",
        "__import__",
    }

    def _apply_homoglyph_renaming(self, tree: ast.AST) -> ast.AST:
        homoglyphs = {
            "a": "а", "c": "с", "e": "е", "o": "о", "p": "р",
            "A": "А", "B": "В", "C": "С", "E": "Е", "H": "Н",
        }

        def _repl(name: str) -> str:
            if name in self.BUILTIN_NAMES:
                return name
            for orig, repl in homoglyphs.items():
                name = name.replace(orig, repl)
            return name

        # Line audit LA-179: the old pass keyed one map by bare name and
        # rewrote every matching ast.Name in the module -- a parameter in
        # one function rewrote unrelated same-named locals everywhere else,
        # silently changing which object references resolve to.  Renaming
        # is now per-BINDING: the map is keyed by (scope, name) and every
        # occurrence resolves through the lexical scope chain before it is
        # rewritten.  See build_binding_rename_map / _BindingRenamer.
        mapping = build_binding_rename_map(tree, _repl, self.BUILTIN_NAMES)
        renamer = _BindingRenamer(mapping)
        return renamer.rename_module(tree, mapping)

    def _inject_opaque_predicates(self, tree: ast.AST) -> ast.AST:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and len(node.body) >= 2:
                a = random.randint(2, 50)
                pred = ast.Compare(
                    left=ast.BinOp(
                        left=ast.Constant(value=a * a + a),
                        op=ast.Mod(),
                        right=ast.Constant(value=2),
                    ),
                    ops=[ast.Eq()],
                    comparators=[ast.Constant(value=0)],
                )
                _doff = _leading_docstring_index(node.body)
                if _doff:
                    # docstring stays the first statement; the opaque
                    # predicate wraps only the real body (LA-181)
                    wrapper = ast.If(test=pred, body=list(node.body[_doff:]),
                                     orelse=[ast.Pass()])
                    node.body = [node.body[0], wrapper]
                else:
                    wrapper = ast.If(test=pred, body=list(node.body), orelse=[ast.Pass()])
                    node.body = [wrapper]
        return tree

    def _inject_exec_eval(self, tree: ast.AST) -> ast.AST:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and len(node.body) >= 2:
                enc = base64.b64encode(b"pass").decode()
                # b64decode() returns bytes; eval() requires str, so decode
                # first. Guarded with try/except like the module-path
                # injection so a failure can never break the host function.
                guarded = ast.Try(
                    body=[
                        ast.Expr(
                            value=ast.Call(
                                func=ast.Name(id="eval", ctx=ast.Load()),
                                args=[
                                    ast.Call(
                                        func=ast.Attribute(
                                            value=ast.Call(
                                                func=ast.Attribute(
                                                    value=ast.Call(
                                                        func=ast.Name(id="__import__", ctx=ast.Load()),
                                                        args=[ast.Constant(value="base64")],
                                                        keywords=[],
                                                    ),
                                                    attr="b64decode",
                                                    ctx=ast.Load(),
                                                ),
                                                args=[ast.Constant(value=enc)],
                                                keywords=[],
                                            ),
                                            attr="decode",
                                            ctx=ast.Load(),
                                        ),
                                        args=[],
                                        keywords=[],
                                    )
                                ],
                                keywords=[],
                            )
                        ),
                    ],
                    handlers=[
                        ast.ExceptHandler(
                            type=ast.Name(id="Exception", ctx=ast.Load()),
                            name=None,
                            body=[ast.Pass()],
                        )
                    ],
                    orelse=[],
                    finalbody=[],
                )
                node.body.insert(_leading_docstring_index(node.body), guarded)
        return tree

    def _inject_mimicking_junk(self, tree: ast.AST) -> ast.AST:
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for _ in range(random.randint(1, 3)):
                    # Derive the name from the GLOBAL random state, which --seed
                    # pins, instead of secrets. The adaptive pass was the last
                    # source of non-determinism in the ladder: every build picked
                    # different junk names, so two seeded builds differed and a
                    # Windows failure could not be reproduced.
                    junk_var = "_nx_junk_%04x" % random.getrandbits(16)
                    node.body.insert(
                        _leading_docstring_index(node.body),
                        ast.Assign(
                            targets=[ast.Name(id=junk_var, ctx=ast.Store())],
                            value=ast.Call(
                                func=ast.Name(id="len", ctx=ast.Load()),
                                args=[ast.Constant(value="a")],
                                keywords=[],
                            ),
                        ),
                    )
        return tree

    def _inject_decoy_apis(self, tree: ast.AST) -> ast.AST:
        try:
            from obfuscator.decoy_apis import SemanticDecoyApiInjector
            injector = SemanticDecoyApiInjector(count=2)
            if isinstance(tree, ast.Module):
                tree = injector.inject(tree)
        except ImportError:
            pass
        return tree

    def _inject_misleading_imports(self, tree: ast.AST) -> ast.AST:
        if not isinstance(tree, ast.Module):
            return tree
        from obfuscator.core.ast_prologue import insert_module_prologue
        misleading = ["cryptography", "requests", "ssl", "nacl"]
        # Line audit LA-182: these used to be real module-level guarded
        # imports.  When the packages were installed, their import-time
        # initialization genuinely executed — the protected program gained
        # real third-party dependencies, startup cost, and arbitrary
        # import-time side effects, and the swallowed ImportError made
        # behavior environment-dependent.  The deception value of this
        # feature is STATIC: an analyst reading the bytecode sees import
        # machinery referencing plausible security/networking libraries.
        # That value is fully preserved by placing the imports inside a
        # never-called function body — the import statements still exist in
        # the compiled module's code objects, but because the function never
        # runs, nothing is ever imported, no third-party code ever executes,
        # and runtime behavior is identical on every host.
        fn = ast.FunctionDef(
            name="_nixon_misleading_imports",
            args=ast.arguments(
                posonlyargs=[], args=[], vararg=None, kwonlyargs=[],
                kw_defaults=[], kwarg=None, defaults=[]),
            body=[ast.Import(names=[ast.alias(name=imp, asname=None)])
                  for imp in misleading],
            decorator_list=[],
            returns=None,
        )
        insert_module_prologue(tree, [fn])
        # synthesized nodes carry no source positions; fill them so the
        # tree compiles standalone as well as inside the pipeline.
        ast.fix_missing_locations(tree)
        return tree

    @staticmethod
    def _is_duplication_safe(stmts: list[ast.stmt]) -> bool:
        """True if every statement is provably pure (re-execution harmless)."""
        for s in stmts:
            if isinstance(s, ast.Pass):
                continue
            if isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant):
                continue
            if (
                isinstance(s, ast.Assign)
                and isinstance(s.value, ast.Constant)
                and all(isinstance(t, ast.Name) for t in s.targets)
            ):
                continue
            return False
        return True

    def _duplicate_dispatch(self, tree: ast.AST) -> ast.AST:
        import copy
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and len(node.body) >= 2:
                # Duplicating arbitrary bodies runs side effects twice.
                # Only duplicate provably-pure bodies; otherwise skip.
                if not self._is_duplication_safe(node.body):
                    continue
                dup = copy.deepcopy(node.body)
                node.body.extend(dup)
        return tree

    _DECODER_NAME = "_nx_rev_b64d"

    def _ensure_b64_decoder(self, tree: ast.AST) -> None:
        """Inject the reversible decoder once at module top."""
        import ast as _ast
        for node in tree.body:
            if isinstance(node, _ast.FunctionDef) and node.name == self._DECODER_NAME:
                return
        decoder = _ast.FunctionDef(
            name=self._DECODER_NAME,
            args=_ast.arguments(
                posonlyargs=[],
                args=[_ast.arg(arg="s", annotation=None)],
                kwonlyargs=[], kw_defaults=[], defaults=[]),
            body=[
                _ast.Return(
                    value=_ast.Call(
                        func=_ast.Attribute(
                            value=_ast.Call(
                                func=_ast.Attribute(
                                    value=_ast.Call(
                                        func=_ast.Name(id="__import__", ctx=_ast.Load()),
                                        args=[_ast.Constant(value="base64")],
                                        keywords=[]),
                                    attr="b64decode", ctx=_ast.Load()),
                                args=[_ast.Name(id="s", ctx=_ast.Load())],
                                keywords=[]),
                            attr="decode", ctx=_ast.Load()),
                        args=[_ast.Constant(value="utf-8")],
                        keywords=[]))
            ],
            decorator_list=[],
            returns=None,
            type_params=[],
        )
        from obfuscator.core.ast_prologue import insert_module_prologue
        insert_module_prologue(tree, [_ast.fix_missing_locations(decoder)])

    def _encode_strings(self, tree: ast.AST) -> ast.AST:
        import base64
        skip_ids = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.JoinedStr):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant):
                        skip_ids.add(id(part))
            # A `case "literal":` pattern must stay a literal: wrapping it
            # in a call turns a value pattern into a class pattern and the
            # match raises "called match pattern must be a class".
            if hasattr(ast, "pattern") and isinstance(node, ast.pattern):
                for part in ast.walk(node):
                    if isinstance(part, ast.Constant):
                        skip_ids.add(id(part))
            if isinstance(node, (ast.Module, ast.FunctionDef,
                                 ast.AsyncFunctionDef, ast.ClassDef)):
                body = getattr(node, "body", [])
                if (body and isinstance(body[0], ast.Expr)
                        and isinstance(body[0].value, ast.Constant)
                        and isinstance(body[0].value.value, str)):
                    skip_ids.add(id(body[0].value))
            if isinstance(node, (ast.Assign, ast.AugAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                for t in targets:
                    if isinstance(t, ast.Name) and t.id == "__all__":
                        for elt in ast.walk(node.value):
                            if isinstance(elt, ast.Constant):
                                skip_ids.add(id(elt))
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == '__import__':
                for arg in node.args:
                    if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                        skip_ids.add(id(arg))
                for kw in node.keywords:
                    if isinstance(kw.value, (ast.List, ast.Tuple)):
                        for elt in ast.walk(kw.value):
                            if isinstance(elt, ast.Constant) and isinstance(elt.value, str):
                                skip_ids.add(id(elt))
        class _Encode(ast.NodeTransformer):
            def __init__(self, skip_ids, decoder_name):
                self._skip = skip_ids
                self._decoder_name = decoder_name

            def visit_Constant(self, node: ast.Constant) -> ast.AST:
                if (isinstance(node.value, str) and len(node.value) >= 4
                        and id(node) not in self._skip
                        and not all(c in '0123456789abcdefABCDEF'
                                    for c in node.value)):
                    # Reversible: wrap in a decoder call instead of
                    # corrupting the constant in place with no decode step.
                    encoded = base64.b64encode(node.value.encode()).decode()
                    return ast.copy_location(ast.Call(
                        func=ast.Name(id=self._decoder_name, ctx=ast.Load()),
                        args=[ast.Constant(value=encoded)],
                        keywords=[]), node)
                return node

        tree = _Encode(skip_ids, self._DECODER_NAME).visit(tree)
        ast.fix_missing_locations(tree)
        # Injected AFTER encoding so the decoder's own literals ("utf-8")
        # are never fed through the encoder (that would recurse at runtime).
        self._ensure_b64_decoder(tree)
        ast.fix_missing_locations(tree)
        return tree

    def get_history(self) -> list[dict]:
        return list(self._history)
