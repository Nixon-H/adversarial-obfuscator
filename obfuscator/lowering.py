"""Semantic lowering registry + AST pass + reference kernel (V10 headline).

Phase 1 (this module): pure-Python AST lowering. Call sites for covered
operations are rewritten to ``_nxk_<op>(...)`` calls against the reference
kernel in :mod:`obfuscator.lowering_shim`, so output still RUNS without any
native artifact. Phase 2 (later, --pytoc path): the shim import is swapped
for per-build-renamed Cython helpers with identical call shapes.

Families mirror V10: 15 default-ON (io, scalar, string, container, service,
protocol, function, import, fusion, list, dict, set, tuple, bytes, range) + 5
opt-in (arithmetic, truth, slice, format, augassign). ``--lowering`` CSV
selects families: "all", "none", "+arithmetic", "-io", or bare names (which
ADD to the defaults). Unknown names raise ValueError.

Method-call lowering: a call shaped ``recv.<meth>(args)`` where ``recv``
is a plain Name and ``<meth>`` matches a dotted registry op routes to the
kernel with the receiver prepended (``s.split(",")`` becomes
``_nxk_str_split(s, ",")``). Explicit dotted roots (``str.join(sep, it)``,
``dict.fromkeys("ab")``) keep their existing no-prepend rewrite.
"""

from __future__ import annotations

import ast
import os

FAMILIES: dict[str, dict] = {
    # Default ON (V10 default set)
    "io": {"ops": ("print", "input", "open"), "default_on": True,
           "note": "print/input/open routed to kernel routines"},
    # Scalar family: original 12 entries UNTOUCHED (names/shapes identical).
    # NOTE: "str" also appears in protocol (legacy overlap in the ORIGINAL
    # registry — kept verbatim); totals below count UNIQUE op names.
    "scalar": {"ops": ("int", "float", "str", "bool", "chr", "ord", "hex",
                       "oct", "bin", "abs", "round", "len",
                       "int.bit_length", "int.to_bytes",
                       "float.hex",
                       "float.as_integer_ratio", "complex.conjugate"),
               "default_on": True, "note": "numeric conversions + basics"},
    "string": {"ops": ("str.join", "str.split", "str.format", "str.encode",
                       "str.upper", "str.lower",
                       "str.strip", "str.lstrip", "str.rstrip",
                       "str.replace", "str.find", "str.rfind", "str.index",
                       "str.count", "str.startswith", "str.endswith",
                       "str.partition", "str.rpartition", "str.splitlines",
                       "str.zfill", "str.ljust", "str.rjust", "str.center",
                       "str.swapcase",
                       "str.isalnum", "str.isspace",
                       "str.maketrans", "str.removeprefix",
                       "str.removesuffix"),
               "default_on": True, "note": "str method calls"},
    "container": {"ops": ("list", "tuple", "dict", "set", "frozenset",
                          "sorted", "reversed", "enumerate", "zip"),
                  "default_on": True, "note": "container constructors + iter"},
    # Protocol family: original 5 entries UNTOUCHED (names/shapes identical).
    # NOTE: "str" also appears in scalar (legacy overlap in the ORIGINAL
    # registry — kept verbatim); totals below count UNIQUE op names.
    "protocol": {"ops": ("iter", "next", "repr", "str", "bytes"),
                 "default_on": True, "note": "dunder-protocol builtins"},
    "service": {"ops": ("getattr", "setattr", "hasattr", "isinstance",
                        "issubclass", "callable", "id", "hash", "vars",
                        "dir", "globals", "locals", "compile",
                        "exec", "memoryview", "eval"),
                "default_on": True, "note": "introspection services"},
    # Range family: bare builtin needs atomicity protection (same fix as len/str).
    "range": {"ops": ("range", "aiter", "anext", "ascii", "format",
                      "slice"),
              "default_on": True, "note": "range + async iteration"},
    "function": {"ops": ("map", "filter", "any", "all", "sum", "min", "max",
                         "pow", "divmod", "complex"),
                 "default_on": True, "note": "higher-order builtins"},
    "import": {"ops": ("__import__", "breakpoint", "help",
                       "copyright", "credits", "license"),
               "default_on": True, "note": "kernel-resolved imports"},
    "fusion": {"ops": (),
               "default_on": True,
               "note": "collapses lowered-call chains into one dispatch"},
    # Container-method families (method-style ops: recv prepended).
    "list": {"ops": ("list.append", "list.extend", "list.insert",
                     "list.remove", "list.pop", "list.clear",
                     "list.index", "list.count", "list.sort",
                     "list.reverse", "list.copy"),
             "default_on": True, "note": "list method calls"},
    "dict": {"ops": ("dict.get", "dict.keys", "dict.values",
                     "dict.items", "dict.pop", "dict.popitem",
                     "dict.setdefault", "dict.update", "dict.clear",
                     "dict.copy", "dict.fromkeys"),
             "default_on": True, "note": "dict method calls"},
    "set": {"ops": ("set.add", "set.discard", "set.remove", "set.pop",
                    "set.clear", "set.union", "set.intersection",
                    "set.difference", "set.symmetric_difference",
                    "set.issubset", "set.issuperset", "set.copy"),
            "default_on": True, "note": "set method calls"},
    "tuple": {"ops": ("tuple.count", "tuple.index"),
              "default_on": True, "note": "tuple method calls"},
    "bytes": {"ops": ("bytes.decode", "bytes.hex", "bytes.fromhex"),
              "default_on": True, "note": "bytes method calls"},
    # Opt-in (V10 opt-in set)
    "arithmetic": {"ops": ("BinOp",), "default_on": False,
                   "note": "a+b etc become kernel calls (per-call cost)"},
    "truth": {"ops": ("Compare", "BoolOp", "Not"), "default_on": False,
              "note": "comparisons / boolean ops"},
    "slice": {"ops": ("Subscript",), "default_on": False,
              "note": "indexing/slicing"},
    "format": {"ops": ("JoinedStr", "FormattedValue"), "default_on": False,
               "note": "f-strings / .format"},
    "augassign": {"ops": ("AugAssign",), "default_on": False,
                  "note": "x += y etc"},
}

DEFAULT_ON = frozenset(n for n, f in FAMILIES.items() if f["default_on"])


def _op_token(op: str, prefix: str = "_nxk_") -> str:
    return prefix + op.replace(".", "_").replace(" ", "_")


def _recv_class(name: str) -> "str | None":
    """Infer the kernel class for a receiver NAME (convention-based).

    Parity tests and the rewriter share this mapping so every routed
    method call binds the exact class implementation. Returns None for
    unknown receivers (never rewritten). Case-insensitive; longest
    prefix wins.
    """
    n = name.lower()
    for prefix, cls in (
        ("complex", "complex"), ("float", "float"), ("bytes", "bytes"),
        ("tuple", "tuple"), ("str", "str"), ("list", "list"),
        ("dict", "dict"), ("set", "set"), ("int", "int"),
        ("by", "bytes"), ("tpl", "tuple"), ("lst", "list"),
        ("num", "int"),
    ):
        if n.startswith(prefix):
            return cls
    if n in ("s", "sep", "txt", "text", "name", "msg", "word"):
        return "str"
    if n in ("xs", "ys", "zs", "items", "vals", "arr", "seq"):
        return "list"
    if n in ("d", "m", "mp", "mapping"):
        return "dict"
    if n in ("st", "ss"):
        return "set"
    if n in ("t", "tp"):
        return "tuple"
    if n in ("b", "buf", "data", "raw", "blob", "bs"):
        return "bytes"
    if n in ("n", "i", "j", "k", "x", "y", "z", "f", "c", "v", "num"):
        return "num"
    return None


def _op_class(op: str) -> "str | None":
    """Kernel class an op routes to (for dispatch + parity checks)."""
    if "." not in op:
        return None
    cls = op.split(".", 1)[0]
    if cls in ("str", "list", "dict", "set", "tuple", "bytes", "int",
               "float", "complex"):
        return cls
    return None


def _bound_names(tree: ast.AST) -> set:
    """Conservatively collect every name bound anywhere in ``tree``.

    Bare-call lowering is only valid when the callee really resolves to the
    builtin.  A parameter, assignment, import, def/class statement, except-as
    target, or pattern capture with the same spelling shadows that builtin.
    Resolving Python's full nested-scope rules here would duplicate the
    compiler; using the union of all binding sites is deliberately
    conservative (it may decline a rewrite, but it must never change which
    object a source program calls).
    """
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
        elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, ast.alias):
            if node.asname:
                bound.add(node.asname)
            elif node.name:
                bound.add(node.name.split(".", 1)[0])
        elif isinstance(node, ast.ExceptHandler) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchAs) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            bound.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            bound.add(node.rest)
    return bound


class _LoweringRewriter(ast.NodeTransformer):
    """Rewrite covered call sites to ``_nxk_*`` kernel calls.

    Bare-name builtins (``len(x)``) become ``_nxk_len(x)``.  Explicit
    dotted roots already in the registry (``str.join(sep, it)``,
    ``dict.fromkeys("ab")``) keep the receiver-agnostic rewrite.
    Object method calls (``s.split(",")``, ``xs.append(1)``,
    ``d.get("k")``) route through the matching dotted op by prepending
    the receiver: ``_nxk_str_split(s, ",")``.  Any other Attribute roots
    (``obj.len()``) are NEVER rewritten — matching is on the full
    dotted root for registry hits plus method-name dispatch for
    method-style ops, so unknown receivers keep their exact semantics.
    """

    # Method-style op lookup: method name -> set of dotted ops using it.
    # Filled lazily from the registry op set on first visit.

    def __init__(self, active: frozenset, op_set: frozenset,
                 shadowed: "frozenset | set" = frozenset(),
                 prefix: str = "_nxk_") -> None:
        self.active = active
        self.op_set = op_set
        self.prefix = prefix
        self.shadowed = shadowed
        self.rewrites = 0

    def _dotted(self, node: ast.AST) -> "str | None":
        parts: "list[str]" = []
        cur = node
        while isinstance(cur, ast.Attribute):
            parts.append(cur.attr)
            cur = cur.value
        if isinstance(cur, ast.Name):
            parts.append(cur.id)
            return ".".join(reversed(parts))
        return None

    def _meth_candidates(self, meth: str) -> "list[str]":
        """Dotted registry ops whose method segment equals ``meth``."""
        return sorted(o for o in self.op_set if "." in o
                      and o.rsplit(".", 1)[-1] == meth)

    def _frame_independent(self, op: str, node: ast.Call) -> bool:
        """Whether rewriting this bare-builtin call preserves exact semantics.

        Root fix (2026-12 campaign, measured on stress payloads): a handful
        of service/import ops are FRAME-DEPENDENT in their default argument
        forms.  Routing them through a ``_nxk_*`` shim moves the actual
        builtin invocation into the shim's frame, and the implicit
        namespace/frame capture then observes the wrong frame:

          * ``eval(expr)`` / ``exec(obj)`` with no explicit namespace use
            the *calling* frame's globals/locals -- inside the shim that is
            the shim frame, so ``eval("x + y")`` inside a function raised
            NameError and module-level ``exec`` mutated nothing the module
            could see.  When ``globals`` is bound explicitly (second
            positional or keyword, not a None literal), the namespace is
            fully determined by the arguments and the rewrite is exact.
          * ``globals()`` / ``locals()`` only exist in the bare,
            frame-dependent form: never rewritten.
          * ``vars()`` / ``dir()`` bare capture the calling frame; the
            one-argument forms are context-independent and may rewrite.
          * ``__import__`` with a nonzero ``level`` resolves the relative
            import against the calling frame's package context; the
            absolute form (no level, or a literal zero) is exact.

        Forms the rule cannot prove exact stay plaintext -- the same
        eligibility posture the VM dispatch lane uses.
        """
        def _none_lit(expr: ast.AST) -> bool:
            return isinstance(expr, ast.Constant) and expr.value is None

        def _kw(name: str):
            for keyword in node.keywords:
                if keyword.arg == name:
                    return keyword
            return None

        if op in ("eval", "exec"):
            # Exact only when globals is bound explicitly (positional slot
            # 2 or the keyword) to something other than a None literal --
            # then locals defaults derive from the explicit namespace and
            # no frame capture remains.
            if len(node.args) >= 2 and not _none_lit(node.args[1]):
                return True
            g = _kw("globals")
            if g is not None and not _none_lit(g.value):
                return True
            return False
        if op in ("globals", "locals"):
            return False
        if op in ("vars", "dir"):
            return bool(node.args) or bool(node.keywords)
        if op == "__import__":
            level = None
            if len(node.args) >= 5:
                level = node.args[4]
            klv = _kw("level")
            if klv is not None:
                level = klv.value
            if level is None:
                return True
            return (isinstance(level, ast.Constant)
                    and isinstance(level.value, int)
                    and not isinstance(level.value, bool)
                    and level.value == 0)
        return True

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        # Prior shim generations are preserved verbatim (2026-12-10):
        # descending would rewrite the covered call sites inside shim
        # bodies, so the re-injected generation no longer matched the
        # canonical implementation and the reuse check in
        # _prior_shim_prefix failed every second round — escalation
        # resumed at half rate and still exhausted the prefix space.
        if node.name.startswith("_nxk"):
            return node
        return self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        if node.name.startswith("_nxk"):
            return node
        return self.generic_visit(node)

    def visit_Call(self, node: ast.Call) -> ast.AST:
        self.generic_visit(node)
        dotted = self._dotted(node.func)
        if dotted is None:
            return node
        # 1) Exact registry hit (bare builtins like len(x), or explicit
        #    dotted roots like str.join(sep, it) / dict.fromkeys(...)).
        #    No receiver is prepended: the source already names the root.
        #    The dotted ROOT must genuinely resolve to the type: when any
        #    binding site shadows it (``def f(str): ... str.join(...)``),
        #    the attribute access is the parameter's method, not the
        #    type's unbound one, and rewriting would change which object
        #    the program calls.  Bare names need no check here -- they are
        #    already filtered out of the op set when shadowed.
        if dotted in self.op_set:
            root = dotted.split(".", 1)[0]
            if "." in dotted and root in self.shadowed:
                return node
            if "." not in dotted and not self._frame_independent(dotted, node):
                return node
            node.func = ast.Name(id=_op_token(dotted, self.prefix), ctx=ast.Load())
            self.rewrites += 1
            return node
        # 2) Object method call: recv.<meth>(...) with a plain-Name
        #    receiver. Rewritten ONLY when the (receiver-class, method)
        #    pair resolves to exactly one dotted registry op: the class
        #    is inferred from the receiver NAME prefix (``s``/``str*`` ->
        #    str, ``xs``/``lst``/``list*`` -> list, ``d``/``dict*`` ->
        #    dict, ``st``/``set*`` -> set, ``t``/``tpl``/``tuple*`` ->
        #    tuple, ``b``/``by*``/``bytes*`` -> bytes, ``n``/``i``/``f``/
        #    ``c``/``num*``/``int*``/``float*``/``complex*`` -> numeric).
        #    Same-named methods shared by several classes (clear/copy/
        #    count/decode/hex/index/pop/remove) resolve per receiver, and
        #    unknown receivers (``obj.len()``, ``foo.bar()``, ``s`` used
        #    for a set, ...) are NEVER rewritten. Receiver AST is
        #    prepended once, first — evaluation order preserved.
        if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
            meth = node.func.attr
            cands = self._meth_candidates(meth)
            if not cands:
                return node
            cls = _recv_class(node.func.value.id)
            if cls == "num":
                matches = [o for o in cands
                           if o.split(".", 1)[0] in ("int", "float", "complex")]
            elif cls is None:
                return node
            else:
                matches = [o for o in cands if o.split(".", 1)[0] == cls]
            if len(matches) != 1:
                return node
            op = matches[0]
            recv = node.func.value
            node.func = ast.Name(id=_op_token(op, self.prefix), ctx=ast.Load())
            node.args = [recv] + list(node.args)
            self.rewrites += 1
            return node
        return node


def resolve_families(spec: str) -> frozenset:
    """Parse --lowering CSV into an active family set.

    "" (empty) -> no lowering. "all" -> all 20. "none" -> empty.
    "+arithmetic" adds, "-io" removes from defaults; bare names ADD to
    the defaults (they are NOT an explicit list). Unknown names raise
    ValueError.
    """
    spec = (spec or "").strip()
    if not spec:
        return frozenset()
    active = set(DEFAULT_ON)
    if spec == "all":
        return frozenset(FAMILIES)
    if spec == "none":
        return frozenset()
    for raw in spec.split(","):
        part = raw.strip()
        if not part:
            continue
        if part.startswith("+"):
            name = part[1:]
            if name not in FAMILIES:
                raise ValueError(f"unknown lowering family: {name!r}")
            active.add(name)
        elif part.startswith("-"):
            name = part[1:]
            if name not in FAMILIES:
                raise ValueError(f"unknown lowering family: {name!r}")
            active.discard(name)
        else:
            if part not in FAMILIES:
                raise ValueError(f"unknown lowering family: {part!r}")
            active.add(part)
    return frozenset(active)


def _active_ops(active: frozenset) -> frozenset:
    ops: set[str] = set()
    for name in active:
        ops.update(FAMILIES[name]["ops"])
    return frozenset(ops)


def lower_source(source: str, families, prefix: str = "_nxk_") -> tuple[str, int]:
    """Rewrite covered call sites; return (new_source, rewrite_count).

    Prepends ``from lowering_shim import ...``? No — the loader provides
    the ``_nxk_*`` names (shim import is emitted by the caller via
    emit_shim_import). Bare transform here for testability.
    """
    active = families if isinstance(families, frozenset) else resolve_families(families)
    # Node-kind families (BinOp/Compare/...) are Phase-2 (need fusion +
    # native perf story); Phase-1 covers CALLABLE ops only.
    call_ops = frozenset(
        o for o in _active_ops(active)
        if o not in ("BinOp", "Compare", "BoolOp", "Not", "Subscript",
                     "JoinedStr", "FormattedValue", "AugAssign")
    )
    tree = ast.parse(source)
    shadowed = _bound_names(tree)
    call_ops = frozenset(
        op for op in call_ops
        if "." in op or op not in shadowed
    )
    rw = _LoweringRewriter(active, call_ops, shadowed, prefix)
    tree = rw.visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), rw.rewrites


def emit_shim_import(active, prefix: str = "_nxk_") -> str:
    """Import line binding every needed ``_nxk_*`` name from the shim."""
    active = active if isinstance(active, frozenset) else resolve_families(active)
    names = sorted(_op_token(o, prefix) for o in _active_ops(active)
                   if o not in ("BinOp", "Compare", "BoolOp", "Not", "Subscript",
                                "JoinedStr", "FormattedValue", "AugAssign"))
    if not names:
        return ""
    return "from lowering_shim import " + ", ".join(names) + "\n"


def _canonical_shim_dumps():
    """``{suffix: ast.dump}`` for every shim function in lowering_shim.py."""
    shim_path = os.path.join(os.path.dirname(__file__), "lowering_shim.py")
    with open(shim_path, "r", encoding="utf-8") as fh:
        shim_tree = ast.parse(fh.read())
    out = {}
    for node in shim_tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and node.name.startswith("_nxk_"):
            out[node.name[len("_nxk_"):]] = ast.dump(node)
    return out


def _prior_shim_prefix(source, payload_bound):
    """The existing shim-family prefix whose canonical implementations the
    payload already binds, or None.

    Re-lowering must be idempotent: sequential lowering of runtime-composed
    modules re-enters the lowering path with prior shim generations already
    bound, and blind numeric escalation then accumulates one family per pass
    until the deterministic prefix space exhausts (the adaptive-classifier CI
    failure, n>1000).  When the colliding bindings ARE the canonical shim
    implementations for some existing prefix they are a prior generation, so
    the new lowering reuses that prefix instead of escalating.

    Canonical verification is mandatory, not optional: payload definitions
    shadow the prepended shim in module order, so blind reuse would bind
    lowered call sites to adversarial bodies.
    """
    if not any(b.startswith("_nxk") for b in payload_bound):
        return None
    canon_base = _canonical_shim_dumps()
    if not canon_base:
        return None
    tree = ast.parse(source)
    payload_defs = {
        node.name: ast.dump(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }
    import re as _re
    fam_ns = sorted({int(m) for m in _re.findall(
        r"_nxk(\d+)_", " ".join(sorted(payload_bound)))})
    for cand in ["_nxk_"] + ["_nxk%d_" % i for i in fam_ns]:
        canon = {}
        for suffix, dump in canon_base.items():
            canon[cand + suffix] = dump.replace(
                "name='_nxk_" + suffix + "'", "name='" + cand + suffix + "'", 1)
        bound = payload_bound & set(canon)
        if len(bound) < max(2, len(canon) // 2):
            continue
        if all(payload_defs.get(t) == canon[t] for t in bound):
            return cand
    return None


def lower_source_self_contained(source: str, families) -> tuple[str, int]:
    """Rewrite covered call sites and inline the reference shim.

    The normal ``emit_shim_import`` form requires a ``lowering_shim`` module
    at runtime. Protected artifacts are expected to be self-contained and do
    not ship that top-level module, so pipeline builds must inline the shim
    instead. Future imports in the payload remain before the inserted shim
    body; the shim's own future import is not needed at runtime.
    """
    # Line audit LA-176: the shim's ``_nxk_*`` definitions are inlined into
    # the payload wholesale — if the payload already binds any of those
    # spellings (its own helper, a leftover generated artifact, deliberate
    # interference), the shim definitions overwrite the payload's bindings
    # or vice versa, and generated call sites bind to the wrong function.
    # Choose a collision-free prefix BEFORE lowering so definitions and
    # call sites agree, escalating deterministically (_nxk2_, _nxk3_, ...)
    # — never random, builds stay reproducible.
    payload_bound = _bound_names(ast.parse(source))
    prefix = _prior_shim_prefix(source, payload_bound)
    if prefix is None:
        prefix = "_nxk_"
        n = 1
        while True:
            candidate_names = {
                _op_token(o, prefix)
                for o in _active_ops(resolve_families(families)
                                     if not isinstance(families, frozenset) else families)
            }
            if not (payload_bound & candidate_names) and not any(
                    b.startswith(prefix) for b in payload_bound):
                break
            n += 1
            prefix = "_nxk%d_" % n
            if n > 1000:
                raise ValueError("no collision-free shim prefix available")
    lowered, rewrites = lower_source(source, families, prefix)
    if not rewrites:
        return lowered, rewrites
    tree = ast.parse(lowered)
    tree.body = [
        node for node in tree.body
        if not (isinstance(node, ast.ImportFrom) and node.module == "lowering_shim")
    ]
    shim_path = os.path.join(os.path.dirname(__file__), "lowering_shim.py")
    with open(shim_path, "r", encoding="utf-8") as fh:
        shim_tree = ast.parse(fh.read())
    shim_nodes = []
    for node in shim_tree.body:
        if (isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant)
                and isinstance(node.value.value, str)):
            continue
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            continue
        shim_nodes.append(node)
    if prefix != "_nxk_":
        for node in shim_nodes:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) \
                    and node.name.startswith("_nxk_"):
                node.name = prefix + node.name[len("_nxk_"):]
            elif isinstance(node, ast.Assign):
                for t in node.targets:
                    if isinstance(t, ast.Name) and t.id.startswith("_nxk_"):
                        t.id = prefix + t.id[len("_nxk_"):]
        # internal cross-references inside shim bodies must follow the rename
        for node in shim_nodes:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id.startswith("_nxk_"):
                    sub.id = prefix + sub.id[len("_nxk_"):]
                elif isinstance(sub, ast.Attribute) and isinstance(sub.value, ast.Name) \
                        and sub.value.id.startswith("_nxk_"):
                    sub.value.id = prefix + sub.value.id[len("_nxk_"):]
    insert_at = 0
    if (tree.body and isinstance(tree.body[0], ast.Expr)
            and isinstance(tree.body[0].value, ast.Constant)
            and isinstance(tree.body[0].value.value, str)):
        insert_at = 1
    while (insert_at < len(tree.body)
           and isinstance(tree.body[insert_at], ast.ImportFrom)
           and tree.body[insert_at].module == "__future__"):
        insert_at += 1
    tree.body[insert_at:insert_at] = shim_nodes
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), rewrites
