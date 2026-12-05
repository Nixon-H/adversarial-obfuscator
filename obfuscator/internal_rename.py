"""Proven-internal method/attribute analysis (V10 gap, opt-in).

A ``(class_name, method_name)`` pair is *proven internal* iff all of:

(a) the method is defined in a class body (``class C: def m(...)``,
    including ``async def``);
(b) the name does NOT start with ``__`` (dunder exempt: ``__init__``,
    ``__class__`` cells, zero-arg ``super()``, operator protocol);
(c) every *use* of that attribute name resolves inside the same class
    body — i.e. no ``obj.m`` / ``instance.m`` access outside the class,
    no ``getattr(obj, "m")`` / ``setattr`` / ``hasattr`` / ``delattr``
    string reference, no export via module-level ``__all__``, and no
    decorator implying an external contract (anything other than a
    plain ``@staticmethod`` / ``@classmethod`` used internally blocks
    the rename — ``@property``, ``@override``, custom decorators,
    ``@functools.*``, etc. block it).

Conservative by design: fewer renames, never break. Any doubt -> the
method is NOT internal (stays preserved). Whole-module analysis only:
no cross-file reasoning (an external module importing the class and
calling ``obj.m()`` cannot be seen, so the proof is necessarily
within one compilation unit).

Wiring: ``apply_ast_mutation(..., {"rename_internal": True})``
(default OFF) runs :func:`find_internal_methods` first and hands the
result to ``SymbolRenamer`` / ``UnicodeIdentifierEncoder`` so only
proven-internal names are renamed; every other public method stays
preserved (default = safe: external API preserved).

Python 3.10 compatible: no match statements, no X|Y annotations.
"""

from __future__ import annotations

import ast


# Decorators that do NOT imply an external contract. Only these (used
# alone) keep a method eligible; any other decorator blocks the rename.
_PLAIN_DECOS = frozenset(["staticmethod", "classmethod"])

# Builtin names that take a string attribute reference:
# getattr(obj, "m") / setattr(obj, "m", v) / hasattr(obj, "m") /
# delattr(obj, "m") / vars(obj)["m"]-style via string constants.
_DYNAMIC_REF_FUNCS = frozenset(["getattr", "setattr", "hasattr", "delattr"])

# Special first-arg names whose ``self.m`` / ``cls.m`` receivers count
# as same-class access. Anything else (``obj.m`` where obj is not
# self/cls) is treated as potentially external -- UNLESS the receiver is a
# local variable that provably never escapes this module (see
# _local_instance_names).
_SELF_NAMES = frozenset(["self", "cls", "mcs"])


def _local_instance_names(tree):
    # type: (ast.Module) -> Dict[str, str]
    """Map local variable -> class name for non-escaping local instances.

    PEER-REVIEW GAP (found by PyDeObsBench 2026-11-18).  The proof only
    accepted ``self.m()`` / ``cls.m()`` receivers, so the most ordinary
    pattern in real code --

        rec = InventoryReconciler(url, token)
        rec.reconcile("SKU-1", 40)

    -- counted as EXTERNAL use and blocked the rename.  Measured: the native
    blob shipped ``payload._nx_b4b307.reconcile`` and
    ``__pyx_pf_..._4reconcile`` for a class whose method was reached only
    from ``main()`` in the same file.

    A name qualifies when ALL of the following hold (otherwise it is left
    out and the method stays preserved -- the conservative default):

      (a) it is bound exactly once, by ``name = ClassName(...)`` where
          ClassName is a class defined in this module;
      (b) that binding is inside a function body (not module level, where
          the instance could be exported as a global);
      (c) the name is never stored to again (no reassignment, no
          augmented assign, no ``for name in``, no ``with ... as name``);
      (d) the name is never passed as a call argument, returned, yielded,
          stored in a container, or captured by a nested function -- i.e.
          it does not escape the function that created it.
    """
    import ast as _ast

    classes = set()
    for node in _ast.walk(tree):
        if isinstance(node, _ast.ClassDef):
            classes.add(node.name)
    if not classes:
        return {}

    # (a)+(b) candidate bindings, with the enclosing function
    bindings = {}   # type: Dict[str, List[Tuple[int, str, Any]]]
    escapes = set()
    rebinds = set()

    class _Binder(_ast.NodeVisitor):
        def __init__(self):
            self.fn_depth = 0  # >0 inside a function body
            self.fn_node = None

        def visit_FunctionDef(self, node):
            prev = self.fn_node
            self.fn_node = node
            self.fn_depth += 1
            self.generic_visit(node)
            self.fn_depth -= 1
            self.fn_node = prev

        def visit_AsyncFunctionDef(self, node):
            self.visit_FunctionDef(node)

        def visit_Lambda(self, node):
            self.fn_depth += 1
            self.generic_visit(node)
            self.fn_depth -= 1

        def visit_Assign(self, node):
            for tgt in node.targets:
                if not isinstance(tgt, _ast.Name):
                    if isinstance(tgt, (_ast.Tuple, _ast.List)):
                        for elt in _ast.walk(tgt):
                            if isinstance(elt, _ast.Name):
                                rebinds.add(elt.id)
                    continue
                val = node.value
                is_ctor = (
                    isinstance(val, _ast.Call)
                    and isinstance(val.func, _ast.Name)
                    and val.func.id in classes)
                if is_ctor and self.fn_depth > 0:
                    bindings.setdefault(tgt.id, []).append(
                        (id(self.fn_node), val.func.id, self.fn_node))
                else:
                    rebinds.add(tgt.id)
            self.generic_visit(node)

        def visit_AugAssign(self, node):
            if isinstance(node.target, _ast.Name):
                rebinds.add(node.target.id)
            self.generic_visit(node)

        def visit_AnnAssign(self, node):
            if isinstance(node.target, _ast.Name):
                rebinds.add(node.target.id)
            self.generic_visit(node)

        def visit_For(self, node):
            for elt in _ast.walk(node.target):
                if isinstance(elt, _ast.Name):
                    rebinds.add(elt.id)
            self.generic_visit(node)

        visit_AsyncFor = visit_For

        def visit_With(self, node):
            for item in node.items:
                if item.optional_vars is not None:
                    for elt in _ast.walk(item.optional_vars):
                        if isinstance(elt, _ast.Name):
                            rebinds.add(elt.id)
            self.generic_visit(node)

        visit_AsyncWith = visit_With

        def visit_ExceptHandler(self, node):
            if node.name:
                rebinds.add(node.name)
            self.generic_visit(node)

        def visit_Call(self, node):
            # (d) any appearance as a bare argument value is an escape
            for a in list(node.args) + [k.value for k in node.keywords]:
                if isinstance(a, _ast.Name):
                    escapes.add(a.id)
            self.generic_visit(node)

        def visit_Return(self, node):
            for elt in _ast.walk(node.value) if node.value else []:
                if isinstance(elt, _ast.Name):
                    escapes.add(elt.id)
            self.generic_visit(node)

        def visit_Yield(self, node):
            if node.value is not None:
                for elt in _ast.walk(node.value):
                    if isinstance(elt, _ast.Name):
                        escapes.add(elt.id)
            self.generic_visit(node)

        visit_YieldFrom = visit_Yield

        def visit_Subscript(self, node):
            # storing into a container: `store[name] = ...`
            if isinstance(node.ctx, _ast.Store) and isinstance(node.slice, _ast.Name):
                escapes.add(node.slice.id)
            self.generic_visit(node)

        def visit_Dict(self, node):
            for k in node.keys:
                if isinstance(k, _ast.Name):
                    escapes.add(k.id)
            self.generic_visit(node)

        def visit_List(self, node):
            if isinstance(node.ctx, _ast.Load):
                for elt in node.elts:
                    if isinstance(elt, _ast.Name):
                        escapes.add(elt.id)
            self.generic_visit(node)

        visit_Tuple = visit_List
        visit_Set = visit_List

    try:
        _Binder().visit(tree)
    except Exception:
        return {}

    result = {}  # type: Dict[str, str]
    for name, hits in bindings.items():
        if name in rebinds or name in escapes:
            continue
        if len(hits) != 1:
            continue
        _fn_id, cls_name, _fn = hits[0]
        # (d, continued) a closure capture: the name is loaded inside a
        # DIFFERENT function than the one that bound it.  Loading it in the
        # binding function is fine; anything else may leak it.
        captured = [False]

        class _CaptureCheck(_ast.NodeVisitor):
            def __init__(self):
                self.cur = None

            def visit_FunctionDef(self, node):
                prev = self.cur
                self.cur = id(node)
                self.generic_visit(node)
                self.cur = prev

            visit_AsyncFunctionDef = visit_FunctionDef

            def visit_Lambda(self, node):
                prev = self.cur
                self.cur = id(node)
                self.generic_visit(node)
                self.cur = prev

            def visit_Name(self, node):
                if (node.id == name and isinstance(node.ctx, _ast.Load)
                        and self.cur != _fn_id):
                    captured[0] = True

        try:
            _CaptureCheck().visit(tree)
        except Exception:
            continue
        if captured[0]:
            continue

        # (d, final) Line audit LA-186: the escape check ran as a blocklist
        # and missed ordinary aliasing -- `alias = rec` copies the reference
        # into a name the proof does not track, after which the object can
        # reach external code while `rec` itself appears clean.  Soundness
        # needs an ALLOWLIST: every use of the candidate must be one of --
        #   * the binding store itself (`rec = ClassName(...)` target);
        #   * `rec.method(...)` -- attribute access directly called;
        #   * `rec.attr` data-attribute load (the attribute object is a
        #     different object; the instance does not escape by being
        #     read) -- but NOT `rec.method` used as a value, since a bound
        #     method carries the instance with it.
        # Anything else -- aliasing, binary operands, dict values, boolean
        # casts, comparisons, subscript stores -- is an escape.
        unsafe = [False]

        class _UseCheck(_ast.NodeVisitor):
            def __init__(self):
                self.stack = []

            def generic_visit(self, node):
                self.stack.append(node)
                super().generic_visit(node)
                self.stack.pop()

            def visit_Name(self, node):
                if node.id != name:
                    return
                # locate the immediate parent and the role node plays
                parent = self.stack[-1] if self.stack else None
                # binding store: target of the ctor assignment
                if isinstance(node.ctx, _ast.Store):
                    return  # the binding store (rebinds already excluded)
                # attribute access: rec.<attr>
                if isinstance(parent, _ast.Attribute) and parent.value is node:
                    grand = self.stack[-2] if len(self.stack) >= 2 else None
                    # rec.m(...) directly called -- safe
                    if (isinstance(grand, _ast.Call)
                            and grand.func is parent):
                        return
                    # data-attribute load (not a call): the attribute value
                    # is read but the instance itself stays put.  A bound
                    # method taken as a value cannot be distinguished from
                    # a data attribute statically, so only allow non-call
                    # attribute loads when their own use is equally local:
                    # conservatively require the attribute access to be the
                    # object of ANOTHER attribute access or the operand of
                    # a comparison/print-style read.  Simplest sound rule:
                    # allow data-attribute loads only when the result is
                    # not itself passed as a call argument.
                    if isinstance(grand, _ast.Attribute) and grand.value is parent:
                        return
                    # rec.attr anywhere else: treat as escape unless it is
                    # a bare read feeding a comparison or arithmetic on the
                    # VALUE.  Sound simplification: escape.
                    unsafe[0] = True
                    return
                # any other position: escape
                unsafe[0] = True

        try:
            uc = _UseCheck()
            uc.visit(tree)
        except Exception:
            continue
        if unsafe[0]:
            continue
        result[name] = cls_name
    return result


def _decorator_names(node):
    # type: (ast.FunctionDef) -> Optional[List[str]]
    """Return dotted decorator names, or None if any is unresolvable."""
    names = []  # type: List[str]
    for deco in node.decorator_list:
        if isinstance(deco, ast.Name):
            names.append(deco.id)
        elif isinstance(deco, ast.Attribute):
            parts = []  # type: List[str]
            cur = deco  # type: ast.AST
            while isinstance(cur, ast.Attribute):
                parts.append(cur.attr)
                cur = cur.value
            if isinstance(cur, ast.Name):
                parts.append(cur.id)
                parts.reverse()
                names.append(".".join(parts))
            else:
                return None
        elif isinstance(deco, ast.Call):
            func = deco.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                parts2 = []  # type: List[str]
                cur2 = func  # type: ast.AST
                while isinstance(cur2, ast.Attribute):
                    parts2.append(cur2.attr)
                    cur2 = cur2.value
                if isinstance(cur2, ast.Name):
                    parts2.append(cur2.id)
                    parts2.reverse()
                    names.append(".".join(parts2))
                else:
                    return None
            else:
                return None
        else:
            return None
    return names


def _is_eligible_definition(node):
    # type: (ast.AST) -> bool
    """Check rule (b) + decorator rule for one FunctionDef/AsyncFunctionDef."""
    name = getattr(node, "name", "")
    if not isinstance(name, str) or not name:
        return False
    if name.startswith("__"):
        return False
    decos = _decorator_names(node)
    if decos is None:
        return False
    for deco in decos:
        base = deco.split(".")[-1]
        if deco in _PLAIN_DECOS or base in _PLAIN_DECOS:
            continue
        return False
    return True


class _MethodCollector(ast.NodeVisitor):
    """Collect per-class method definitions: class -> {name: node}."""

    def __init__(self):
        # type: () -> None
        self.class_stack = []  # type: List[str]
        self.methods = {}  # type: Dict[str, Dict[str, ast.AST]]
        self.class_nodes = {}  # type: Dict[str, ast.AST]

    def visit_ClassDef(self, node):
        # type: (ast.ClassDef) -> None
        self.class_stack.append(node.name)
        if node.name not in self.methods:
            self.methods[node.name] = {}
            self.class_nodes[node.name] = node
        for stmt in node.body:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if stmt.name not in self.methods[node.name]:
                    self.methods[node.name][stmt.name] = stmt
        self.generic_visit(node)
        self.class_stack.pop()


class _UsageScanner(ast.NodeVisitor):
    """Scan every *use* of attribute names and dynamic string refs.

    Records, per attribute name:
    - external attribute access: ANY ``x.name`` / ``self.name`` use
      occurring OUTSIDE the owning class body (module level, another
      class, a free function). NOTE: ``self.name`` uses inside the
      owning class body do NOT count (they are the internal pattern).
      Rationale: external ``obj.name`` proves external reachability;
      internal-only ``self.name`` proves nothing either way — the
      method is internal iff no use exists anywhere else.
    - dynamic string references (getattr/setattr/hasattr/delattr with a
      string-literal name argument);
    - bare ``Name`` loads of the method name outside the class body
      (e.g. ``handler = obj.method`` passed around, or a module-level
      function aliasing it).
    """

    def __init__(self, defined):
        # type: (Dict[str, Dict[str, ast.AST]]) -> None
        self.defined = defined
        self.name_to_classes = {}  # type: Dict[str, Set[str]]
        for cls_name, meths in defined.items():
            for meth_name in meths:
                self.name_to_classes.setdefault(meth_name, set()).add(cls_name)
        self.class_stack = []  # type: List[str]
        # Per attribute name: set of class names whose body the use is
        # "inside of" is tracked at visit time; external uses recorded:
        self.external_attr = set()  # type: Set[str]
        self.dynamic_refs = set()  # type: Set[str]
        self.external_name_load = set()  # type: Set[str]
        self._in_attr_value = 0
        # local variable -> class name, for non-escaping instances created
        # in this module (see _local_instance_names).  `rec = C(); rec.m()`
        # is an in-module use: the renamer rewrites the attribute, so it is
        # not evidence of external reachability.
        self.local_instances = {}  # type: Dict[str, str]

    def visit_ClassDef(self, node):
        # type: (ast.ClassDef) -> None
        self.class_stack.append(node.name)
        self.generic_visit(node)
        self.class_stack.pop()

    def visit_Attribute(self, node):
        # type: (ast.Attribute) -> None
        attr = node.attr
        if attr in self.name_to_classes:
            owners = self.name_to_classes[attr]
            # Position inside the owning class is not enough. `obj.m` in a
            # method body may be a duck-typed object of another class, while
            # the renamer rewrites every `.m` attribute regardless of
            # receiver. Only a same-class self/cls receiver, or a proven
            # non-escaping local instance of an owning class, is internal.
            _recv_ok = False
            if isinstance(node.value, ast.Name):
                if (node.value.id in _SELF_NAMES and self.class_stack
                        and self.class_stack[-1] in owners):
                    _recv_ok = True
                else:
                    _cls = self.local_instances.get(node.value.id)
                    if _cls and _cls in owners:
                        _recv_ok = True
            if not _recv_ok:
                self.external_attr.add(attr)
        self._in_attr_value += 1
        self.visit(node.value)
        self._in_attr_value -= 1
        # Do not generic_visit (would revisit value); ctx/keywds hold
        # no further attribute uses beyond value already visited, but
        # visit child ctx safely:
        for child in ast.iter_child_nodes(node):
            if child is not node.value:
                self.visit(child)

    def visit_Name(self, node):
        # type: (ast.Name) -> None
        if isinstance(node.ctx, ast.Load) and node.id in self.name_to_classes:
            if self._in_attr_value > 0:
                # Receiver of an attribute access (obj in obj.m) — not
                # a use of the method name itself.
                return
            owners = self.name_to_classes[node.id]
            if not (set(self.class_stack) & owners):
                self.external_name_load.add(node.id)
        # No children to visit for Name.

    def visit_Call(self, node):
        # type: (ast.Call) -> None
        func = node.func
        func_name = None  # type: Optional[str]
        if isinstance(func, ast.Name):
            func_name = func.id
        elif isinstance(func, ast.Attribute):
            func_name = func.attr
        if func_name in _DYNAMIC_REF_FUNCS and len(node.args) >= 2:
            str_arg = node.args[1]
            if isinstance(str_arg, ast.Constant) and isinstance(str_arg.value, str):
                if str_arg.value in self.name_to_classes:
                    self.dynamic_refs.add(str_arg.value)
            else:
                # Non-literal name argument (variable / f-string / ...):
                # cannot prove which attribute is referenced -> every
                # candidate method name is tainted (conservative).
                self.dynamic_refs.update(self.name_to_classes.keys())
        self.generic_visit(node)

    def visit_Subscript(self, node):
        # type: (ast.Subscript) -> None
        # vars(C)["m"], a mapping returned from vars(obj), or any other
        # string-keyed lookup is a dynamic reference the attribute rewrite
        # cannot update. The class/method proof cannot prove the mapping's
        # origin in general, so a matching string key conservatively taints
        # the method name exactly as getattr(..., "m") does.
        slice_node = node.slice
        if (isinstance(slice_node, ast.Constant)
                and isinstance(slice_node.value, str)
                and slice_node.value in self.name_to_classes):
            self.dynamic_refs.add(slice_node.value)
        self.generic_visit(node)


def find_internal_methods(tree, all_names=None):
    # type: (ast.Module, Optional[List[str]]) -> Set[Tuple[str, str]]
    """Return ``{(class_name, method_name)}`` proven internal to one file.

    ``all_names``: module-level ``__all__`` export names (see
    ``obfuscator.all_preserve.extract_all_names``); any method whose
    name appears there is never internal.
    """
    exported = set(all_names or [])
    collector = _MethodCollector()
    try:
        collector.visit(tree)
    except Exception:
        return set()
    defined = collector.methods
    if not defined:
        return set()
    scanner = _UsageScanner(defined)
    # Learn non-escaping local instances BEFORE scanning uses, so
    # `rec = C(); rec.m()` counts as an in-module use of m.
    try:
        scanner.local_instances = _local_instance_names(tree)
    except Exception:
        scanner.local_instances = {}
    try:
        scanner.visit(tree)
    except Exception:
        return set()
    blocked = (
        set(scanner.external_attr)
        | set(scanner.dynamic_refs)
        | set(scanner.external_name_load)
    )
    result = set()  # type: Set[Tuple[str, str]]
    for cls_name, meths in defined.items():
        for meth_name, meth_node in meths.items():
            if meth_name in exported:
                continue
            if meth_name in blocked:
                continue
            try:
                if not _is_eligible_definition(meth_node):
                    continue
            except Exception:
                continue
            result.add((cls_name, meth_name))
    # Soundness filters for name collisions.  The proof keys classes by
    # bare name, so two same-named classes (nested or not) share one entry
    # and neither can be proven cleanly; and the consumers flatten pairs to
    # bare method names, so a name defined by several classes is only safe
    # when EVERY defining class proves it internal.  Both filters only
    # ever shrink the result -- declining a rename is always sound.
    class_def_counts = {}  # type: Dict[str, int]
    for _n in ast.walk(tree):
        if isinstance(_n, ast.ClassDef):
            class_def_counts[_n.name] = class_def_counts.get(_n.name, 0) + 1
    duplicated = {c for c, k in class_def_counts.items() if k > 1}
    if duplicated:
        result = {(c, m) for (c, m) in result if c not in duplicated}
    owners = {}  # type: Dict[str, set]
    for cls_name, meths in defined.items():
        for meth_name in meths:
            owners.setdefault(meth_name, set()).add(cls_name)
    for meth_name, classes in owners.items():
        if len(classes) > 1 and any((c, meth_name) not in result for c in classes):
            result = {(c, m) for (c, m) in result if m != meth_name}
    return result
