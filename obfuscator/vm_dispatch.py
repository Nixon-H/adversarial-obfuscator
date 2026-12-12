"""Function-level virtualization with two dispatcher organizations (G2-H3/H4).

Compiles eligible Python functions to a stack-VM bytecode executed by an
emitted interpreter. Two materially different families:

  VM-A (switch dispatcher): one while loop over an if/elif opcode chain.
  VM-B (threaded dispatcher): table of per-opcode handler closures
      invoked indirectly (handlers[op](state)).

Per-build diversification: opcode numbers are a sha256-seeded permutation
per build; VM-A elif order shuffled; VM-B handler definition/table order
shuffled; constants masked; instruction tables are numeric data with no
recoverable Python-level structure — payload logic is no longer Python
bytecode in any form pycdc-class tools can process.

Eligibility — conservative; anything outside the compilable set passes
through UNMODIFIED (never miscompiled):
- signatures: posonly/positional/defaults correct by construction (the
  emitted dispatchers are real Python functions); *args/**kwargs/kwonly
  bind natively for the same reason.
- statements: assign/augassign (Name/Subscript/Attribute/tuple-destructure
  targets), expression statements, if/while/for (general iteration via
  ITER/ITER_NEXT, tuple loop targets, break/continue with exact loop-else),
  return, try/except/else/raise with CPython-exact stack-depth unwinding,
  try/finally (inline-copy, nested exactly through return-path chaining),
  del (sentinel-exact), assert, import/from-import in body.
- expressions: arithmetic incl. floor-div and bitwise, comparisons incl.
  chained and in/not-in (lazy exactness), boolean ops, ifexp, calls
  (positional/starred/keyword via CALL_EX), attribute load/store,
  subscript load/store incl. slices, dict/list/set/tuple displays incl.
  starred and double-starred (dict-unpack) displays, comprehensions
  (list/set/dict; tuple targets via UNPACK; non-leak via mangled slots),
  f-strings, walrus.
- generator expressions: ONLY in strict-consumer position — f(genexp)
  where f in _STRICT_CONSUMERS (bytes/bytearray/list/tuple/set/frozenset/
  sum/min/max/sorted) converts to the provably equivalent eager
  comprehension because total consumption makes laziness unobservable
  (same element sequence, same exception propagation). Sound only when
  the consumer is the true builtin: any binding of the consumer name
  anywhere in the module disables the conversion module-wide. any/all
  are permanently excluded (short-circuiting makes laziness observable).

Generators: yield and yield-from compile to native yield / yield-from
in the emitted dispatcher — the dispatcher itself becomes a real Python
generator, so suspension, laziness, send-values, close/throw, PEP 380
delegation and return-value surfacing are correct by construction. The
branches are emitted only when the payload uses them: plain functions are
never contaminated into generators. Both families support generators:
VM-A emits the branches in its elif chain; VM-B executes yield ops inline
in the dispatcher frame (never in a handler closure — a yield inside a
closure would make the closure, not the dispatcher, the generator) while
every other op stays threaded through the handler table.

Decorated functions: eligible. The decorator list applies at def-time to
the real emitted dispatcher, so black-box decorators (property, static-,
classmethod, cache, registration) behave exactly as they would on the
original. Decorator expressions themselves are never compiled into the VM.
Bytecode/source-introspecting decorators are outside the semantic contract
by necessity — defeating introspection is the point of the transform.

Nested defs and lambdas (closure conversion): eligible under the write-once
capture fragment. Captured variables must be outer parameters never reassigned
or names with exactly one top-level store textually preceding the def/lambda —
dominance-proven, so the closure cell is indistinguishable from a value copy.
Captures compile as leading positional params of the inner dispatcher unit,
bound at payload def-time through real factory closures. Exact by construction
for the fragment; everything else (reassigned captures, forward references,
nonlocal, nested-in-nested, recursion) refuses conservatively and passes
through unmodified. Family-B nested-bearing payloads pass through for now —
VM-B closure handler wiring is future work.

Never eligible (pass through unmodified): async functions (the VM cannot
suspend across await), class bodies, global/nonlocal, match statements using
shapes outside the compilable set.

Correctness contract: differential tests pin original-vs-VM-A-vs-VM-B
exact agreement (values AND exception types/messages) across seeds for
every feature above — a protection that changes semantics is a broken
compiler. See tests/test_vm_dispatch.py.
"""
import sys

import ast
import random

# Canonical op names. Per-build numeric encoding is shuffled.
OPS = ("CONST", "LOAD", "STORE", "ADD", "SUB", "MUL", "DIV", "MOD",
       "POW", "NEG", "NOT", "EQ", "NE", "LT", "LE", "GT", "GE",
       "BAND", "BOR", "BXOR", "LSH", "RSH", "FDIV", "INV", "POS",
       "IN", "NOTIN", "BUILD_DICT", "BUILD_SET",
       "PUSH_H", "POP_H", "MATCH_EXC", "RERAISE", "RAISE", "ITER", "BUILD_SLICE", "STORE_ATTR",
       "CALL_EX", "BUILD_LIST_EX", "BUILD_TUPLE_EX", "BUILD_SET_EX", "BUILD_DICT_EX",
       "IS", "ISNOT", "AND", "OR", "JMP", "JMP_FALSE", "POP", "RETURN", "DEL", "DEL_SUBSCR",
       "RANGE", "ITER_NEXT", "BUILD_TUPLE", "UNPACK", "BUILD_LIST",
       "IADD", "ISUB", "IMUL", "IDIV", "IMOD", "IPOW",
       "IBAND", "IBOR", "IBXOR", "ILSH", "IRSH", "IFDIV",
       "LOAD_GLOBAL", "STORE_GLOBAL", "DEL_GLOBAL", "LOAD_ATTR", "CALL", "LOAD_SUBSCR", "STORE_SUBSCR",
       "YIELD", "YIELD_FROM", "MAKE_CLOSURE", "FORMAT",
       "MAKE_CELL", "LOAD_CELL", "STORE_CELL", "DEL_CELL")


# Symbolic-reference operand typing.  Instruction-table operands carry two
# disjoint kinds of strings: payload DATA (a CONST string is just a value)
# and symbolic references resolved at runtime (LOAD_GLOBAL / LOAD_ATTR and
# their store/delete counterparts).  They must never share one rewrite
# channel: a local variable, a module global and an attribute of the same
# spelling are three different namespaces.  The compiler therefore tags
# every symbolic operand as ("g", name) or ("a", name); CONST data stays a
# bare string.  The rename-consistency pass downstream rewrites only the
# tagged namespace it can prove was renamed.  One-letter tags deliberately
# stay below the string-sealer length floor so the tag shape itself is
# stable through the pipeline.
_REF_TAG_GLOBAL = "g"
_REF_TAG_ATTR = "a"
_REF_OPERAND_KINDS = {
    "LOAD_GLOBAL": _REF_TAG_GLOBAL,
    "STORE_GLOBAL": _REF_TAG_GLOBAL,
    "DEL_GLOBAL": _REF_TAG_GLOBAL,
    "LOAD_ATTR": _REF_TAG_ATTR,
    "STORE_ATTR": _REF_TAG_ATTR,
}


def _ref_operand_parts(arg):
    """(kind, name) for a tagged symbolic operand, otherwise (None, None)."""
    if (isinstance(arg, tuple) and len(arg) == 2
            and arg[0] in (_REF_TAG_GLOBAL, _REF_TAG_ATTR)
            and isinstance(arg[1], str)):
        return arg[0], arg[1]
    return None, None


class _Unsupported(Exception):
    pass


def _for_range_parts(node):
    """If node is `for x in range(...)`, return (target, start, end, step)
    name-ASTs, else None. Only Name target, range() call only."""
    if not isinstance(node, ast.For):
        return None
    if not (isinstance(node.target, ast.Name) and isinstance(node.iter, ast.Call)):
        return None
    fn = node.iter.func
    if not (isinstance(fn, ast.Name) and fn.id == "range"):
        return None
    args = node.iter.args
    if node.iter.keywords or not (1 <= len(args) <= 3):
        return None
    if len(args) == 1:
        start, end, step = ast.Constant(value=0), args[0], ast.Constant(value=1)
    elif len(args) == 2:
        start, end, step = args[0], args[1], ast.Constant(value=1)
    else:
        start, end, step = args
    return node.target.id, start, end, step


#: Nodes the VM cannot compile.  ``ast.TryStar`` (except*, PEP 654) only
#: exists on 3.11+, so it is appended when available: referencing it
#: directly raised AttributeError on 3.10, every call to _eligible()
#: swallowed that as "ineligible", and the whole VM corpus reported zero
#: eligible functions there.
_BANNED_NODES = (
    ast.Await,
    ast.Lambda,
    ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Starred,
    ast.Delete,  # Slice compiles via BUILD_SLICE — exact object semantics
)
if hasattr(ast, "TryStar"):
    _BANNED_NODES = _BANNED_NODES + (ast.TryStar,)


def _check_supported(tree):
    """Raise _Unsupported unless every FunctionDef body is VM-compilable."""
    # range() calls that are direct For headers execute natively via
    # RANGE/ITER_NEXT (never slot-loaded): exempt those exact Call nodes.
    # Anything else callable (including range() used as a VALUE, whose
    # result object would need a slot type the VM does not model) is out.
    # Calls inside range bounds are also out (bound exprs must be pure).
    # range-bound purity restriction removed 2026-12-12: bounds compile
    # through compile_expr and evaluate exactly once at loop entry, so
    # calls in bounds are exact. allowed_calls retained structurally for
    # the scan shape only.
    allowed_calls = set()
    # Starred nodes directly inside call args compile through CALL_EX —
    # exempt exactly those from the blanket ban; starred anywhere else
    # (displays compile piecewise below, targets stay banned) still hits.
    allowed_starred = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            for _a in node.args:
                if isinstance(_a, ast.Starred):
                    allowed_starred.add(id(_a))
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            for _e in node.elts:
                if isinstance(_e, ast.Starred):
                    allowed_starred.add(id(_e))
    for node in ast.walk(tree):
        if isinstance(node, ast.For) and _for_range_parts(node) is not None:
            allowed_calls.add(id(node.iter))
    # closure-fragment exemption: nested FunctionDefs the write-once
    # analysis accepts are compilable — exempt them (and their bodies'
    # contents are validated by the recursive compile instead).
    allowed_nested = set()
    for _f in ast.walk(tree):
        if isinstance(_f, ast.FunctionDef):
            try:
                for _nd, _caps in _nested_fragment(_f):
                    allowed_nested.add(_nd.name)  # by name: eligibility reparses the tree, ids don't survive
            except _Unsupported:
                pass
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Del):
            raise _Unsupported("attribute delete")
        # calls need no gating: any callable-valued expression may be called —
        # compile_expr handles node.func recursively and CALL invokes whatever
        # object lands on the stack — exact by construction.
        if isinstance(node, _BANNED_NODES):
            if isinstance(node, ast.Starred) and id(node) in allowed_starred:
                continue
            if isinstance(node, ast.Delete):
                # Name-target deletes compile through the DEL op exactly;
                # compile validates locality — failure is pass-through.
                # Subscript-target deletes compile through DEL_SUBSCR —
                # the container's own delitem, errors propagating exact.
                if all(isinstance(t, (ast.Name, ast.Subscript)) for t in node.targets):
                    continue
            if isinstance(node, (ast.FunctionDef, ast.Lambda)):
                # the scan tree is the bare body — the parent wrapper is
                # absent, so per-parent fragment analysis cannot run here.
                # compile_function re-validates via _nested_fragment /
                # _lambda_captures on the real parent and refuses exactly;
                # failure is pass-through.
                continue
            if isinstance(node, ast.ClassDef):
                # same validation-by-compile shape: the compile gate accepts
                # only the conservative methods-only subset (no keywords,
                # no decorators, simple bases, FunctionDef/Pass/simple-Assign
                # bodies) and refuses everything else exactly — pass-through
                # preserves exactness by construction.
                continue
            # FunctionDef/ClassDef handled at top level; nested ones banned.
            # (Top-level scan below exempts the root function itself.)
            raise _Unsupported(type(node).__name__)


class _Compiler:
    """Function body -> (slots, code) with jump fixups."""

    def __init__(self, encoding, mask_rng=None):
        self.enc = encoding  # opname -> number
        self.local_names = frozenset()  # set by compile_function before use
        self.slots = {}      # var name -> slot index
        self.code = []       # (number, arg) list
        self._loops = []     # active loop contexts for break/continue fixups
        # compile-time try-region stack: entries {"finally": bool} pushed
        # while compiling a try BODY, popped before handlers/orelse compile
        # (matching the runtime POP_H/redirect-pop lifecycle exactly).
        self._regions = []
        # active-handler exception slots: one entry per lexically enclosing
        # except-handler compile. Bare raise is exact through this because
        # the active exception within a single frame is lexically scoped:
        # inner handlers shadow outer ones and the stack pops back on exit.
        self._exc_handlers = []
        self._next_slot = 0  # dense monotonic slot-index source
        # try/finally return-rewrite contexts: entries are
        # [ret_fixups(list), retval_slot]. A Return inside a try/finally
        # body must run the finally before leaving — compiled as
        # store-then-jump into the finally's return path.
        self._final_ctx = []
        # Hardening A4: masks INT CONST args as (v^m, m) pairs so table
        # literals never carry original integers in clear. Bools excluded
        # (True/1 identity semantics under `is`); Nones/floats/strings
        # pass through (strings are sealed upstream; floats documented).
        self.mask_rng = mask_rng

    _strict_scan_done = False

    def _binds_name(self, name):
        """True if *name* is bound anywhere in the function being compiled.

        Conservative: any assignment, loop target, with-as, except-as,
        import, or comprehension target counts. Walrus in nested scopes
        is covered because we scan the whole function tree once.
        """
        if not hasattr(self, '_fn_bindings'):
            binds = set()
            tree = getattr(self, '_func_tree', None)
            if tree is not None:
                for _n in ast.walk(tree):
                    if isinstance(_n, ast.Name) and isinstance(
                            _n.ctx, (ast.Store, ast.Del)):
                        binds.add(_n.id)
                    elif isinstance(_n, (ast.Import, ast.ImportFrom)):
                        for _a in _n.names:
                            binds.add((_a.asname or _a.name).split('.')[0])
                    elif isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        binds.add(_n.name)
            self._fn_bindings = binds
        return name in self._fn_bindings

    def _load_name(self, name):
        """Load a user-visible binding: global-declared names read the
        module namespace (mirroring _store_name), everything else slots."""
        if name in getattr(self, "_global_names", ()):
            self.emit("LOAD_GLOBAL", name)
        elif name in getattr(self, "_cell_names", ()):
            # nonlocal-shared names live in a one-element cell shared by
            # object identity with every capturing closure — reads indirect.
            self.emit("LOAD_CELL", self.slot(name))
        else:
            self.emit("LOAD", self.slot(name))

    def _store_name(self, name):
        """Store top-of-stack into a user-visible binding: global-declared
        names write the module namespace (exact — the dispatcher is a
        module-level function in the same namespace), everything else slots."""
        if name in getattr(self, "_global_names", ()):
            self.emit("STORE_GLOBAL", name)
        elif name in getattr(self, "_cell_names", ()):
            # writes route through the shared cell — visible to every
            # closure holding it, exactly like a CPython cell write.
            self.emit("STORE_CELL", self.slot(name))
        else:
            self.emit("STORE", self.slot(name))

    def slot(self, name):
        # Monotonic counter, NOT len(slots): comprehension compilation
        # temporarily aliases the loop variable's name onto the mangled
        # binding slot, so key count and index space diverge by design.
        if name not in self.slots:
            self.slots[name] = self._next_slot
            self._next_slot += 1
        return self.slots[name]

    def emit(self, op, arg=None):
        # Symbolic references are typed operands, never bare strings: the
        # downstream rename pass must not confuse them with payload string
        # data of the same spelling (the attrs `_make` miscompile).
        if op in _REF_OPERAND_KINDS and isinstance(arg, str):
            arg = (_REF_OPERAND_KINDS[op], arg)
        self.code.append((self.enc[op], arg))
        return len(self.code) - 1

    def patch(self, pos, target):
        op, _ = self.code[pos]
        self.code[pos] = (op, target)

    def compile_nested_def(self, node):
        """Compile a nested def statement: capture write-once values into
        copies bound as leading params of the inner dispatcher. Exact for
        the dominance-proven fragment — see _nested_fragment."""
        idx, captures = self._nested_map[node.name]
        # universal capture cells: the recursion self-name passes at
        # construction exactly like every other capture — the cell exists
        # from frame entry and the def binds the closure into it below,
        # so recursive calls read the finished object at call time.
        ncaps = list(captures)
        for cap in ncaps:
            self.emit("LOAD", self.slot(cap))
        self.emit("BUILD_TUPLE", len(ncaps))
        self.emit("MAKE_CLOSURE", idx)
        if node.decorator_list:
            # exactness: decorator expressions evaluate outermost-first and
            # applications innermost-first — the synthetic chain d1(d2(tmp))
            # reproduces that ordering precisely (d1-expr, d2-expr, then
            # inner-then-outer calls). Construction preceding the decorator
            # expression evaluation is unobservable: closure construction
            # has no side effects and capture loads cannot raise under the
            # dominance floor.
            tmp = "\x00ndeco%d" % len(self.code)
            self.local_names.add(tmp)
            self._store_name(tmp)
            expr = ast.Name(id=tmp, ctx=ast.Load())
            for _dec in reversed(node.decorator_list):
                expr = ast.Call(func=_dec, args=[expr], keywords=[])
            self.compile_expr(expr)
        self._store_name(node.name)

    def compile_expr(self, node):
        if isinstance(node, ast.Constant):
            v = node.value
            if isinstance(v, tuple):
                raise _Unsupported("tuple constant passthrough")
            if (isinstance(v, int) and not isinstance(v, bool)
                    and self.mask_rng is not None):
                m = self.mask_rng.randrange(1 << 30) or 1
                self.emit("CONST", (v ^ m, m))
            else:
                self.emit("CONST", v)
        elif isinstance(node, ast.Name):
            if not isinstance(node.ctx, ast.Load):
                raise _Unsupported("non-load name in expr")
            if node.id in self.local_names:
                if node.id in getattr(self, "_cell_names", ()):
                    self.emit("LOAD_CELL", self.slot(node.id))
                else:
                    self.emit("LOAD", self.slot(node.id))
            else:
                # module-global or builtin: resolved at runtime by the
                # handler through the module-scope namespace capture.  The
                # capture is the live dict the emitted dispatcher's module
                # uses; indirect builtins.globals() is not reliable inside
                # the Cython-compiled artifact.
                self.emit("LOAD_GLOBAL", node.id)
        elif isinstance(node, ast.Call):
            # Strict-consumer genexp conversion: for consumers that iterate
            # their argument exactly once to exhaustion, f(x for x in it)
            # is observably identical to f([x for x in it]) — same element
            # evaluation sequence, same exception propagation, since total
            # consumption makes laziness unobservable. Sound ONLY when the
            # callee is the true builtin: refuse the conversion when the
            # name is bound anywhere in the function or module (the
            # transformer threads module-level bindings through
            # module_binds). any/all are EXCLUDED (short-circuiting makes
            # laziness observable); min/max/sum/sorted/bytes/list/tuple/
            # set/frozenset consume totally.
            if (len(node.args) == 1 and not node.keywords
                    and isinstance(node.args[0], ast.GeneratorExp)
                    and isinstance(node.func, ast.Name)
                    and node.func.id in _STRICT_CONSUMERS
                    and node.func.id not in getattr(self, 'module_binds', frozenset())
                    and not self._binds_name(node.func.id)):
                gx = node.args[0]
                node = ast.copy_location(ast.Call(
                    func=node.func,
                    args=[ast.copy_location(ast.ListComp(
                        elt=gx.elt, generators=gx.generators), gx)],
                    keywords=[]), node)
            _has_star = any(isinstance(a, ast.Starred) for a in node.args)
            if not node.keywords and not _has_star:
                self.compile_expr(node.func)
                for a in node.args:
                    self.compile_expr(a)
                self.emit("CALL", len(node.args))
            else:
                # full call shape: positional pieces (starred pieces
                # compile their inner iterable; the handler extends),
                # then keyword values in source order. Exactness: func
                # evaluates first, pieces left-to-right, matching
                # CPython for the standard pos-then-kw shape; duplicate
                # keywords and type errors surface from the real call.
                self.compile_expr(node.func)
                star_flags = []
                for a in node.args:
                    if isinstance(a, ast.Starred):
                        star_flags.append(True)
                        self.compile_expr(a.value)
                    else:
                        star_flags.append(False)
                        self.compile_expr(a)
                kw_names = []
                for kw in node.keywords:
                    # ** pieces encode as None placeholders in source order;
                    # the runtime merge replicates CPython's exact keyword
                    # merge (mapping check, string keys, duplicate detection)
                    # before the real call performs final binding.
                    kw_names.append(kw.arg)
                    self.compile_expr(kw.value)
                self.emit("CALL_EX", (len(node.args), tuple(star_flags), tuple(kw_names)))
        elif isinstance(node, ast.NamedExpr):
            # (target := value): value evaluates once, binds the name, and
            # the expression result IS the value — STORE-then-LOAD exact.
            # Comprehension-scope walrus binds in the ENCLOSING function
            # per PEP 572; inline-compiled comprehensions share this slot
            # namespace so they are exact by construction. Genexp-hoisted
            # units would bind in the wrong frame — hoisting refuses them
            # (guard at the hoist scan).
            self.compile_expr(node.value)
            self._store_name(node.target.id)
            self._load_name(node.target.id)
        elif isinstance(node, ast.Lambda):
            if not hasattr(self, "_lambda_map") or id(node) not in self._lambda_map:
                raise _Unsupported("lambda outside closure fragment")
            _ix, _caps = self._lambda_map[id(node)]
            for _cap in _caps:
                self.emit("LOAD", self.slot(_cap))
            self.emit("BUILD_TUPLE", len(_caps))
            self.emit("MAKE_CLOSURE", _ix)
        elif isinstance(node, ast.Yield):
            # The emitted dispatcher carries a native `yield` in its YIELD
            # branch, making it a real generator function — suspension,
            # resumption, send-values, close/throw correct by construction.
            if node.value is not None:
                self.compile_expr(node.value)
            else:
                self.emit("CONST", None)
            self.emit("YIELD")
        elif isinstance(node, ast.YieldFrom):
            # PEP 380 delegation: native `yield from` in the dispatcher —
            # send/throw/close delegation and the subgenerator return value
            # all correct by construction.
            self.compile_expr(node.value)
            self.emit("YIELD_FROM")
        elif isinstance(node, ast.Attribute):
            if not isinstance(node.ctx, ast.Load):
                raise _Unsupported("non-load attribute in expr")
            self.compile_expr(node.value)
            self.emit("LOAD_ATTR", node.attr)
        elif isinstance(node, ast.Subscript):
            if not isinstance(node.ctx, ast.Load):
                raise _Unsupported("non-load subscript in expr")
            self.compile_expr(node.value)
            self.compile_expr(node.slice)
            self.emit("LOAD_SUBSCR")
        elif isinstance(node, ast.BinOp):
            _bop = {"Add": "ADD", "Sub": "SUB", "Mult": "MUL",
                    "Div": "DIV", "Mod": "MOD", "Pow": "POW",
                    "BitAnd": "BAND", "BitOr": "BOR", "BitXor": "BXOR",
                    "LShift": "LSH", "RShift": "RSH",
                    "FloorDiv": "FDIV"}.get(
                        type(node.op).__name__)
            if _bop is None:
                # Bitwise/shift/floor-div operators: explicit skip, never
                # silent miscompilation (KeyError would also skip via the
                # eligibility guard, but this states intent).
                raise _Unsupported("binop %s" % type(node.op).__name__)
            self.compile_expr(node.left)
            self.compile_expr(node.right)
            self.emit(_bop)
        elif isinstance(node, ast.UnaryOp):
            self.compile_expr(node.operand)
            if isinstance(node.op, ast.USub):
                self.emit("NEG")
            elif isinstance(node.op, ast.UAdd):
                self.emit("POS")
            elif isinstance(node.op, ast.Invert):
                self.emit("INV")
            elif isinstance(node.op, ast.Not):
                self.emit("NOT")
            else:
                # never silent miscompilation — unsupported shapes skip
                raise _Unsupported("unary %s" % type(node.op).__name__)
        elif isinstance(node, ast.BoolOp):
            # Short-circuit with the OPERAND as the result, exactly like
            # CPython. The first eager version evaluated every operand: even
            # without calls that is observable (`False and 1/0` must return
            # False, not raise). One hidden slot is enough: whenever control
            # jumps to the shared result load, every later write to that slot
            # was skipped, so the slot still holds the deciding operand.
            is_and = isinstance(node.op, ast.And)
            tmp = self.slot("<vm-bool-operand>")
            result_jumps = []
            values = list(node.values)
            for value in values[:-1]:
                self.compile_expr(value)
                self.emit("STORE", tmp)
                self.emit("LOAD", tmp)
                jfalse = self.emit("JMP_FALSE", None)
                if is_and:
                    # False decides the result; true falls through to the
                    # next operand.
                    result_jumps.append(jfalse)
                else:
                    # True decides the result. False continues at the next
                    # operand (the instruction after this unconditional jump).
                    jtrue = self.emit("JMP", None)
                    self.patch(jfalse, len(self.code))
                    result_jumps.append(jtrue)
            self.compile_expr(values[-1])
            jend = self.emit("JMP", None)
            result_pos = len(self.code)
            self.emit("LOAD", tmp)
            end_pos = len(self.code)
            self.patch(jend, end_pos)
            for pos in result_jumps:
                self.patch(pos, result_pos)
        elif isinstance(node, ast.Compare) and len(node.ops) > 1:
            # chained comparison a < b < c: exact CPython semantics —
            # each operand evaluated at most once, left-to-right, and
            # evaluation short-circuits on the first false comparison
            # (later comparators never evaluate). Temp slots carry the
            # shared middle operands; the final bool is the result.
            _cops = []
            for _o in node.ops:
                _op = {"Eq": "EQ", "NotEq": "NE", "Lt": "LT", "LtE": "LE",
                       "Gt": "GT", "GtE": "GE", "Is": "IS", "In": "IN",
                       "NotIn": "NOTIN", "IsNot": "ISNOT"}.get(type(_o).__name__)
                if _op is None:
                    raise _Unsupported("chained compare op")
                _cops.append(_op)
            cur = self.slot("\x00cc%d" % len(self.code))
            nxt = self.slot("\x00cn%d" % len(self.code))
            self.compile_expr(node.left)
            self.emit("STORE", cur)
            end_jumps = []
            false_jumps = []
            for i, cop in enumerate(_cops):
                self.compile_expr(node.comparators[i])
                self.emit("STORE", nxt)
                self.emit("LOAD", cur)
                self.emit("LOAD", nxt)
                self.emit(cop)
                if i < len(_cops) - 1:
                    false_jumps.append(self.emit("JMP_FALSE", None))
                    cur, nxt = nxt, cur
                else:
                    end_jumps.append(self.emit("JMP", None))
            false_label = len(self.code)
            for pos in false_jumps:
                self.patch(pos, false_label)
            self.emit("CONST", False)
            end = len(self.code)
            for pos in end_jumps:
                self.patch(pos, end)
        elif isinstance(node, ast.Compare) and len(node.ops) == 1:
            _cop = {"Eq": "EQ", "NotEq": "NE", "Lt": "LT", "LtE": "LE",
                    "Gt": "GT", "GtE": "GE", "Is": "IS", "In": "IN", "NotIn": "NOTIN",
                    "IsNot": "ISNOT"}.get(type(node.ops[0]).__name__)
            if _cop is None:
                # In/NotIn and chained comparisons: explicit skip.
                raise _Unsupported("compare %s" % type(node.ops[0]).__name__)
            self.compile_expr(node.left)
            self.compile_expr(node.comparators[0])
            self.emit(_cop)
        elif isinstance(node, ast.IfExp):
            self.compile_expr(node.test)
            jfalse = self.emit("JMP_FALSE", None)
            self.compile_expr(node.body)
            jend = self.emit("JMP", None)
            self.patch(jfalse, len(self.code))
            self.compile_expr(node.orelse)
            self.patch(jend, len(self.code))
        elif isinstance(node, (ast.ListComp, ast.SetComp, ast.DictComp)):
            # Comprehensions desugar into the exact loop CPython runs:
            # evaluate the outermost iterable ONCE (in the enclosing
            # scope), iterate, filter in source order, collect. Loop
            # variables bind to collision-proof mangled slots — Python 3
            # comprehension variables never leak to function scope, and
            # the mangled names are unreferenceable from payload code,
            # so the non-leak semantics are unobservable. Bare generator
            # expressions stay unsupported (lazy semantics are not
            # approximated by eager loops) — EXCEPT in strict-consumer
            # position, where the Call branch converts f(genexp) to the
            # provably equivalent eager comprehension for consumers that
            # iterate exactly once to exhaustion; see _STRICT_CONSUMERS.
            is_dict = isinstance(node, ast.DictComp)
            coll_slot = self.slot("\x00coll%d" % len(self.code))
            if is_dict:
                self.emit("BUILD_DICT", 0)
            elif isinstance(node, ast.SetComp):
                self.emit("BUILD_SET", 0)
            else:
                self.emit("BUILD_LIST", 0)
            self.emit("STORE", coll_slot)

            def _comp_levels(comp_node, gens, idx):
                if idx >= len(gens):
                    # collection step
                    if is_dict:
                        self.compile_expr(comp_node.key)
                        ktmp = self.slot("\x00ck%d" % len(self.code))
                        self.emit("STORE", ktmp)
                        self.compile_expr(comp_node.value)
                        vtmp = self.slot("\x00cv%d" % len(self.code))
                        self.emit("STORE", vtmp)
                        # STORE_SUBSCR pops index, obj, value in that
                        # order — stack must be [.., value, obj, index]
                        self.emit("LOAD", vtmp)
                        self.emit("LOAD", coll_slot)
                        self.emit("LOAD", ktmp)
                        self.emit("STORE_SUBSCR")
                    else:
                        self.compile_expr(comp_node.elt)
                        etmp = self.slot("\x00ce%d" % len(self.code))
                        self.emit("STORE", etmp)
                        self.emit("LOAD", coll_slot)
                        self.emit("LOAD_ATTR", "add" if isinstance(node, ast.SetComp) else "append")
                        self.emit("LOAD", etmp)
                        self.emit("CALL", 1)
                        self.emit("POP")
                    return
                gen = gens[idx]
                if gen.is_async:
                    raise _Unsupported("async comprehension")
                # Tuple destructuring targets (`for a, b in zip(...)`):
                # every element must be a plain Name (nested tuples and
                # starred shapes stay unsupported). UNPACK replicates
                # CPython exactly — tuple(item), length check, identical
                # messages. Each element binds through its own mangled
                # slot so comprehension non-leak semantics hold for the
                # whole destructure.
                def _comp_leaves(t):
                    if isinstance(t, ast.Name):
                        return [t.id]
                    if isinstance(t, (ast.Tuple, ast.List)):
                        out = []
                        for e in t.elts:
                            r = _comp_leaves(e)
                            if r is None:
                                return None
                            out.extend(r)
                        return out
                    return None
                leaf_names = _comp_leaves(gen.target)
                if leaf_names is None:
                    raise _Unsupported("comprehension non-name target")
                tgt_names = leaf_names
                self.compile_expr(gen.iter)
                self.emit("ITER")
                top = len(self.code)
                self._loops.append([[], top])
                jout = self.emit("ITER_NEXT", None)
                # recursive target emission — stack-discipline correct by
                # construction: each element consumes exactly one stack
                # value regardless of nesting depth (UNPACK pops one and
                # pushes n which the nested recursion then drains).
                # List targets are semantically identical to Tuple in
                # comprehension position exactly as in assignment.
                def _emit_comp_target(t):
                    if isinstance(t, ast.Name):
                        self.emit("STORE", self.slot("\x00comp_" + t.id))
                        return
                    self.emit("UNPACK", len(t.elts))
                    for elt in reversed(t.elts):
                        _emit_comp_target(elt)
                _emit_comp_target(gen.target)
                # loop-variable binding must be visible under the real
                # name inside the body: alias via the mangled slot is
                # NOT needed — compile the body with the real name bound
                # to the same slot index.
                real_slots = {}
                for nm in tgt_names:
                    real_slots[nm] = self.slots.get(nm)
                    self.slots[nm] = self.slots["\x00comp_" + nm]
                for cond in gen.ifs:
                    self.compile_expr(cond)
                    jf = self.emit("JMP_FALSE", None)
                    self.patch(jf, top)  # filter fail: next iteration
                _comp_levels(comp_node, gens, idx + 1)
                self.emit("JMP", top)
                self.patch(jout, len(self.code))
                for nm in tgt_names:
                    if real_slots[nm] is None:
                        del self.slots[nm]
                    else:
                        self.slots[nm] = real_slots[nm]
                ctx = self._loops.pop()
                end = len(self.code)
                for pos in ctx[0]:
                    self.patch(pos, end)

            _comp_levels(node, node.generators, 0)
            self.emit("LOAD", coll_slot)
        elif isinstance(node, ast.Slice):
            if node.lower is not None:
                self.compile_expr(node.lower)
            else:
                self.emit("CONST", None)
            if node.upper is not None:
                self.compile_expr(node.upper)
            else:
                self.emit("CONST", None)
            if node.step is not None:
                self.compile_expr(node.step)
            else:
                self.emit("CONST", None)
            self.emit("BUILD_SLICE", 3)
        elif isinstance(node, ast.Tuple) and not any(
                isinstance(e, ast.Starred) for e in node.elts):
            # Tuple display: evaluate left-to-right, pack. Exact
            # (evaluation order and packing match CPython display).
            for elt in node.elts:
                self.compile_expr(elt)
            self.emit("BUILD_TUPLE", len(node.elts))
        elif isinstance(node, ast.List) and not any(
                isinstance(e, ast.Starred) for e in node.elts):
            for elt in node.elts:
                self.compile_expr(elt)
            self.emit("BUILD_LIST", len(node.elts))
        elif isinstance(node, (ast.List, ast.Tuple, ast.Set)) and any(
                isinstance(e, ast.Starred) for e in node.elts):
            # piecewise construction: plain pieces append, starred pieces
            # extend — exact unpacking semantics in source order.
            flags = []
            for e in node.elts:
                if isinstance(e, ast.Starred):
                    flags.append(True)
                    self.compile_expr(e.value)
                else:
                    flags.append(False)
                    self.compile_expr(e)
            op = {"List": "BUILD_LIST_EX", "Tuple": "BUILD_TUPLE_EX",
                  "Set": "BUILD_SET_EX"}[type(node).__name__]
            self.emit(op, (len(node.elts), tuple(flags)))
        elif isinstance(node, ast.Dict):
            # dict display: keys/values evaluated pairwise in source order
            # (exact CPython order), then BUILD_DICT zips them off.
            if any(k is None for k in node.keys):
                # dict-unpack pieces `{**m, "k": v}`: piecewise construction
                # exactly like starred list displays — each piece compiles
                # to ONE stack item ((key, value) tuple for plain pieces,
                # the mapping for unpack pieces) in source order, then
                # BUILD_DICT_EX assembles forward with exact merge order.
                flags = []
                for k, v in zip(node.keys, node.values):
                    if k is None:
                        flags.append(True)
                        self.compile_expr(v)
                    else:
                        flags.append(False)
                        self.compile_expr(k)
                        self.compile_expr(v)
                        self.emit("BUILD_TUPLE", 2)
                self.emit("BUILD_DICT_EX", (len(node.keys), tuple(flags)))
            else:
                for k, v in zip(node.keys, node.values):
                    self.compile_expr(k)
                    self.compile_expr(v)
                self.emit("BUILD_DICT", len(node.keys))
        elif isinstance(node, ast.Set):
            for e in node.elts:
                self.compile_expr(e)
            self.emit("BUILD_SET", len(node.elts))
        elif isinstance(node, ast.JoinedStr):
            # f-string: every piece evaluated exactly once in source order.
            # FormattedValue: value first, then the spec (itself possibly a
            # nested JoinedStr — recursion handles it), then FORMAT applies
            # the conversion and format(). Pieces concatenate left-to-right;
            # string concat associativity makes the reduction order invisible.
            npieces = len(node.values)
            if npieces == 0:
                # degenerate spec position `f"{x:}"` parses as an empty
                # JoinedStr — evaluates to the empty string.
                self.emit("CONST", "")
            for piece in node.values:
                if isinstance(piece, ast.Constant):
                    self.emit("CONST", piece.value)
                elif isinstance(piece, ast.FormattedValue):
                    self.compile_expr(piece.value)
                    if piece.format_spec is not None:
                        if isinstance(piece.format_spec, ast.JoinedStr):
                            self.compile_expr(piece.format_spec)
                        else:
                            raise _Unsupported("format spec shape")
                    else:
                        self.emit("CONST", "")
                    self.emit("FORMAT", piece.conversion)
                else:
                    raise _Unsupported("joinedstr piece")
            for _ in range(npieces - 1):
                self.emit("ADD")
        else:
            raise _Unsupported("expr %s" % type(node).__name__)

    def _unwind_regions(self, kind=None):
        """Unwind the region frames an escaping break/continue crosses.
        Regions strictly nest and the loop context recorded the region
        depth at loop entry, so regions[depth:] is exactly the set being
        exited. Pure except-region escapes: emit POP_H per frame — the
        bookkeeping is value-stack-neutral, exact semantics. Finally
        regions must EXECUTE their bodies, not just pop: chain into the
        innermost crossed finally's dedicated transfer copy, which runs
        the body and re-chains outward — the same pending-transfer design
        as the return-path chaining. Returns True when the escape was
        chained (the jump emission happened here), False for the direct
        case (caller emits the loop jump as before)."""
        if not self._loops:
            return False
        if (kind == "break" and len(self._loops[-1]) > 3
                and self._loops[-1][3] == "for"):
            # orphaned-iterator cleanup: the iterator of the loop being
            # escaped sits on the value-stack top at statement boundaries.
            # Break exits skip the exhaustion path that would pop it, so
            # it must be dropped here — exactly like CPython's unwind.
            # Continue must NOT pop: it jumps back to ITER_NEXT, which
            # reads that same iterator from the stack top.
            self.emit("POP")
        depth = self._loops[-1][2]
        escape = self._regions[depth:]
        if not any(r["finally"] for r in escape):
            for _ in escape:
                self.emit("POP_H")
            return False
        # chained case: the escape slice is ordered shallow-to-deep
        # (regions append on entry), so the INNERMOST crossed finally is
        # the LAST one in the slice — the chain must execute it first and
        # propagate outward. Except regions deeper than it (inside it)
        # pop first, deepest-first to match the runtime stack order; the
        # shallower ones are handled per-level by the chain copies.
        fin_idx = None
        for i, r in enumerate(escape):
            if r["finally"]:
                fin_idx = i  # keep the last — innermost
        for _ in reversed(escape[fin_idx + 1:]):
            self.emit("POP_H")
        # correlate the region to its compile context: the finally pushed
        # its region right after recording len(regions) in ctx[2], so the
        # region index IS ctx[2].
        abs_idx = depth + fin_idx
        target_ctx = None
        for c in self._final_ctx:
            if c[2] == abs_idx:
                target_ctx = c
                break
        if target_ctx is None:
            raise _Unsupported("break/continue escape: finally ctx missing")
        loop = self._loops[-1]
        key = (kind, id(loop))
        if key not in target_ctx[3]:
            target_ctx[3][key] = (loop, [])
        pos = self.emit("JMP", None)
        target_ctx[3][key][1].append(pos)
        return True

    def _emit_unpack_target_stores(self, elts, depth=0):
        """After UNPACK n has pushed the n elements (forward order, last on
        top): drain into positional temps in reverse, then store into the
        targets strictly left-to-right — CPython's observable order for
        non-name targets (object expressions evaluate just before their own
        store, after the full unpack)."""
        n = len(elts)
        temps = [self.slot("\x00ut%d_%d" % (depth, i)) for i in range(n)]
        for i in range(n - 1, -1, -1):
            self.emit("STORE", temps[i])
        for i, elt in enumerate(elts):
            if isinstance(elt, ast.Name):
                self.emit("LOAD", temps[i])
                self._store_name(elt.id)
            elif isinstance(elt, ast.Attribute):
                self.compile_expr(elt.value)
                ot4 = self.slot("\x00uo%d_%d" % (depth, i))
                self.emit("STORE", ot4)
                self.emit("LOAD", temps[i])
                self.emit("LOAD", ot4)
                self.emit("STORE_ATTR", elt.attr)
            elif isinstance(elt, ast.Subscript):
                self.emit("LOAD", temps[i])
                self.compile_expr(elt.value)
                self.compile_expr(elt.slice)
                self.emit("STORE_SUBSCR")
            elif isinstance(elt, ast.Tuple):
                self.emit("LOAD", temps[i])
                self.emit("UNPACK", len(elt.elts))
                self._emit_unpack_target_stores(elt.elts, depth + 1)
            else:
                raise _Unsupported("unpack target shape")

    def compile_stmt(self, node):
        if isinstance(node, ast.Expr):
            # bare expression statement: evaluate, discard result.
            # Semantically exact — CPython does precisely POP_TOP —
            # and it is the most common statement shape in real code
            # (method calls like xs.append(v), print(...), ...).
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                return  # docstring: no evaluation semantics at all
            self.compile_expr(node.value)
            self.emit("POP")
        elif isinstance(node, ast.AnnAssign):
            # annotations carry no runtime semantics in function bodies
            # (never evaluated, never stored) — only the value assignment
            # is real, and a bare annotated declaration is a no-op.
            if node.value is None:
                pass  # bare annotated declaration: complete no-op
            elif isinstance(node.target, ast.Name):
                self.compile_expr(node.value)
                self._store_name(node.target.id)
            else:
                # non-name targets — self.x: T = v and d[k]: T = v are
                # exactly the plain assignments in function bodies
                # (annotation never evaluated: verified empirically
                # 2026-12-04 — undefined annotation names raise nothing).
                # Delegate through the verified Assign target machinery.
                self.compile_stmt(ast.Assign(targets=[node.target], value=node.value))
        elif isinstance(node, ast.FunctionDef):
            if not hasattr(self, "_nested_map") or node.name not in self._nested_map:
                raise _Unsupported("nested def outside closure fragment")
            self.compile_nested_def(node)
        elif isinstance(node, ast.ClassDef):
            # Conservative methods-only subset — the exactness argument:
            # methods in a class body cannot see class-namespace names
            # (Python has no class-cell scoping), so they capture only
            # enclosing-function locals — precisely the write-once closure
            # fragment case already compiled exactly. The class body
            # executes its statements in order into a fresh namespace
            # dict, then type(name, bases, ns) constructs the class —
            # CPython's own construction for the no-metaclass-keyword case
            # (type is the metaclass whenever every base's metaclass is
            # type; custom-metaclass bases are an accepted divergence
            # documented in the round-8 design note).
            if node.keywords:
                raise _Unsupported("classdef keywords")
            if node.decorator_list:
                raise _Unsupported("classdef decorators")
            for _b in node.bases:
                if not isinstance(_b, (ast.Name, ast.Attribute)):
                    raise _Unsupported("classdef complex base")
            for _st in node.body:
                if isinstance(_st, ast.FunctionDef):
                    if (not hasattr(self, "_nested_map")
                            or _st.name not in self._nested_map):
                        raise _Unsupported("classdef method outside fragment")
                elif isinstance(_st, ast.Pass):
                    pass
                elif (isinstance(_st, ast.Assign) and len(_st.targets) == 1
                        and isinstance(_st.targets[0], ast.Name)):
                    pass
                else:
                    raise _Unsupported("classdef body shape")
            # CPython order: bases evaluate first, then the body executes,
            # then the class is constructed and bound.
            _bt = "\x00cb%d" % len(self.code)
            self.local_names.add(_bt)
            for _b in node.bases:
                self.compile_expr(_b)
            self.emit("BUILD_TUPLE", len(node.bases))
            self.emit("STORE", self.slot(_bt))
            _ns = "\x00cn%d" % len(self.code)
            self.local_names.add(_ns)
            self.emit("BUILD_DICT", 0)
            self.emit("STORE", self.slot(_ns))
            for _st in node.body:
                if isinstance(_st, ast.Pass):
                    continue
                if isinstance(_st, ast.Assign):
                    self.compile_expr(_st.value)
                else:
                    # method closure construction inline — the value must
                    # sit deepest for STORE_SUBSCR; using a temp local
                    # named after the method would collide observably with
                    # an enclosing local of the same name.
                    _ix, _caps = self._nested_map[_st.name]
                    for _cap in _caps:
                        self.emit("LOAD", self.slot(_cap))
                    self.emit("BUILD_TUPLE", len(_caps))
                    self.emit("MAKE_CLOSURE", _ix)
                self.emit("LOAD", self.slot(_ns))
                _key = _st.targets[0].id if isinstance(_st, ast.Assign) else _st.name
                self.compile_expr(ast.Constant(value=_key))
                self.emit("STORE_SUBSCR")
            # type(name, bases, ns) — bare Name compiles through the
            # runtime global resolution path, exactly as user code's own
            # type references do.
            self.compile_expr(ast.Name(id="type", ctx=ast.Load()))
            self.compile_expr(ast.Constant(value=node.name))
            self.emit("LOAD", self.slot(_bt))
            self.emit("LOAD", self.slot(_ns))
            self.emit("CALL", 3)
            self._store_name(node.name)
        elif isinstance(node, ast.Assign):
            if len(node.targets) != 1:
                # a = b = v: value evaluates ONCE, targets bind left-to-right
                # to the same object. Correct desugar through a temp slot,
                # delegating each target store to the verified single-target
                # machinery as a synthetic Assign — attribute/subscript/
                # unpack targets replicate exactly, including store-time
                # subexpression evaluation order (the temp load is a pure
                # slot read, unobservable).
                if not all(isinstance(t, (ast.Name, ast.Attribute, ast.Subscript, ast.Tuple))
                           for t in node.targets):
                    raise _Unsupported("multi-target assign")
                tmp = "\x00mt%d" % len(self.code)
                self.local_names.add(tmp)
                self.compile_expr(node.value)
                self.emit("STORE", self.slot(tmp))
                for t in node.targets:
                    self.compile_stmt(ast.Assign(
                        targets=[t], value=ast.Name(id=tmp, ctx=ast.Load())))
                return
            tgt = node.targets[0]
            if isinstance(tgt, ast.Name):
                self.compile_expr(node.value)
                self._store_name(tgt.id)
            elif isinstance(tgt, (ast.Tuple, ast.List)):
                # Destructuring: List targets are semantically identical to
                # Tuple targets in assignment position (CPython compiles
                # both to the same UNPACK_SEQUENCE shape). Starred banned
                # by _check_supported. UNPACK replicates CPython exactly:
                # tuple(value), length check with identical messages.
                for elt in tgt.elts:
                    if not isinstance(elt, (ast.Name, ast.Attribute,
                                            ast.Subscript, ast.Tuple)):
                        raise _Unsupported("non-name unpack target")
                self.compile_expr(node.value)
                self.emit("UNPACK", len(tgt.elts))
                self._emit_unpack_target_stores(tgt.elts)
            elif isinstance(tgt, ast.Subscript):
                self.compile_expr(node.value)
                self.compile_expr(tgt.value)
                self.compile_expr(tgt.slice)
                self.emit("STORE_SUBSCR")
            elif isinstance(tgt, ast.Attribute):
                self.compile_expr(node.value)
                vt2 = self.slot("\x00av%d" % len(self.code))
                self.emit("STORE", vt2)
                self.compile_expr(tgt.value)
                ot2 = self.slot("\x00ao%d" % len(self.code))
                self.emit("STORE", ot2)
                self.emit("LOAD", vt2)
                self.emit("LOAD", ot2)
                self.emit("STORE_ATTR", tgt.attr)
            else:
                raise _Unsupported("assign target")
        elif isinstance(node, ast.AugAssign):
            _iaop = {"Add": "IADD", "Sub": "ISUB", "Mult": "IMUL",
                     "Div": "IDIV", "Mod": "IMOD", "Pow": "IPOW",
                     "BitAnd": "IBAND", "BitOr": "IBOR", "BitXor": "IBXOR",
                     "LShift": "ILSH", "RShift": "IRSH",
                     "FloorDiv": "IFDIV"}.get(
                         type(node.op).__name__)
            if _iaop is None:
                # MatMult (@=) has no operator-module in-place spelling in
                # this table and no real-world payload use — conservative.
                raise _Unsupported("augassign op")
            if isinstance(node.target, ast.Name):
                self._load_name(node.target.id)
                self.compile_expr(node.value)
                self.emit(_iaop)
                self._store_name(node.target.id)
            elif isinstance(node.target, ast.Subscript):
                # exact evaluation-once: obj and index evaluate one time
                # each into temps, then load/combine/store-back.
                ot = self.slot("\x00ao%d" % len(self.code))
                it = self.slot("\x00ai%d" % len(self.code))
                self.compile_expr(node.target.value)
                self.emit("STORE", ot)
                self.compile_expr(node.target.slice)
                self.emit("STORE", it)
                self.emit("LOAD", ot)
                self.emit("LOAD", it)
                self.emit("LOAD_SUBSCR")
                self.compile_expr(node.value)
                self.emit(_iaop)
                vt = self.slot("\x00av%d" % len(self.code))
                self.emit("STORE", vt)
                self.emit("LOAD", vt)
                self.emit("LOAD", ot)
                self.emit("LOAD", it)
                self.emit("STORE_SUBSCR")
            elif isinstance(node.target, ast.Attribute):
                ot = self.slot("\x00ao%d" % len(self.code))
                self.compile_expr(node.target.value)
                self.emit("STORE", ot)
                self.emit("LOAD", ot)
                self.emit("LOAD_ATTR", node.target.attr)
                self.compile_expr(node.value)
                self.emit(_iaop)
                vt = self.slot("\x00av%d" % len(self.code))
                self.emit("STORE", vt)
                self.emit("LOAD", vt)
                self.emit("LOAD", ot)
                self.emit("STORE_ATTR", node.target.attr)
            else:
                raise _Unsupported("augassign target")
        elif isinstance(node, ast.Return):
            if node.value is not None:
                self.compile_expr(node.value)
            else:
                self.emit("CONST", None)
            if self._final_ctx:
                # inside a try/finally body: the finally must execute
                # before the function leaves. Stash the value and jump
                # into the finally's return path (fixup patched when the
                # finally compiles); fallthrough there re-raises/returns.
                ctx = self._final_ctx[-1]
                self.emit("STORE", ctx[1])
                # the jump into the finally's return path crosses every
                # region entered since this try/finally began (nested
                # except-regions leak their frames on a raw jump exactly
                # like escaping break/continue) — unwind them first.
                escape = self._regions[ctx[2]:]
                # escape[0] is this try/finally's OWN region — popped exactly
                # like the fallthrough path's POP_H before the finally copy.
                # only NESTED finally regions are forbidden to cross.
                for r in escape[1:]:
                    if r["finally"]:
                        raise _Unsupported("return crossing nested finally region")
                for _ in escape:
                    self.emit("POP_H")
                pos = self.emit("JMP", None)
                ctx[0].append(pos)
            else:
                self.emit("RETURN")
        elif isinstance(node, ast.If):
            self.compile_expr(node.test)
            jfalse = self.emit("JMP_FALSE", None)
            for s in node.body:
                self.compile_stmt(s)
            jend = self.emit("JMP", None)
            self.patch(jfalse, len(self.code))
            for s in node.orelse:
                self.compile_stmt(s)
            self.patch(jend, len(self.code))
        elif isinstance(node, ast.While):
            top = len(self.code)
            # continue target = the test evaluation point (re-test semantics)
            self._loops.append([[], top, len(self._regions), "while"])
            self.compile_expr(node.test)
            jfalse = self.emit("JMP_FALSE", None)
            for s in node.body:
                self.compile_stmt(s)
            self.emit("JMP", top)
            self.patch(jfalse, len(self.code))
            for s in node.orelse:
                self.compile_stmt(s)
            ctx = self._loops.pop()
            end = len(self.code)
            for pos in ctx[0]:
                self.patch(pos, end)
        elif isinstance(node, ast.For):
            parts = _for_range_parts(node)
            if parts is not None:
                tname, start, end, step = parts
                # Exact range() semantics via the REAL range object: bounds,
                # int validation, zero-step ValueError all come from CPython
                # itself. RANGE pops (start, end, step), pushes an iterator;
                # ITER_NEXT advances it (StopIteration -> jump out).
                self.compile_expr(start)
                self.compile_expr(end)
                self.compile_expr(step)
                self.emit("RANGE")
                target = ast.Name(id=tname, ctx=ast.Store())
            else:
                # general iteration: evaluate the iterable once, ITER it,
                # same advance loop — ITER_NEXT is already fully generic.
                self.compile_expr(node.iter)
                self.emit("ITER")
                target = node.target
            if not isinstance(target, (ast.Name, ast.Attribute, ast.Subscript)) and not (
                    isinstance(target, ast.Tuple) and
                    all(isinstance(e, (ast.Name, ast.Attribute, ast.Subscript, ast.Tuple))
                        for e in target.elts)):
                raise _Unsupported("for target shape")
            top = len(self.code)
            # continue target = iterator advance (top), matching CPython:
            # continue in a for-loop fetches the next item, does not re-enter
            # the body with the stale one
            self._loops.append([[], top, len(self._regions), "for"])
            jout = self.emit("ITER_NEXT", None)
            if isinstance(target, ast.Name):
                self._store_name(target.id)
            elif isinstance(target, ast.Attribute):
                # item on the stack is the iteration-produced value — the
                # same value-first ordering as the assignment statement
                # (iteration inherently precedes the object evaluation).
                vt3 = self.slot("\x00fv%d" % len(self.code))
                self.emit("STORE", vt3)
                self.compile_expr(target.value)
                ot3 = self.slot("\x00fo%d" % len(self.code))
                self.emit("STORE", ot3)
                self.emit("LOAD", vt3)
                self.emit("LOAD", ot3)
                self.emit("STORE_ATTR", target.attr)
            elif isinstance(target, ast.Subscript):
                # item already occupies the value position; object and
                # slice compile after it exactly like the assign path.
                self.compile_expr(target.value)
                self.compile_expr(target.slice)
                self.emit("STORE_SUBSCR")
            else:
                self.emit("UNPACK", len(target.elts))
                self._emit_unpack_target_stores(target.elts)
            for s in node.body:
                self.compile_stmt(s)
            self.emit("JMP", top)
            self.patch(jout, len(self.code))
            # NOTE: no POP here — ITER_NEXT already popped the exhausted
            # iterator on the exit path; an extra POP would unbalance
            # the stack (was IndexError on every counted loop).
            for s in node.orelse:
                self.compile_stmt(s)
            ctx = self._loops.pop()
            end = len(self.code)
            for pos in ctx[0]:
                self.patch(pos, end)
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            self.compile_expr(node.value)
            self.emit("POP")
        elif isinstance(node, ast.Pass):
            pass
        elif isinstance(node, ast.Import):
            # Compiled through __import__ itself — the exact machinery
            # CPython's IMPORT_NAME uses, so module caching/path semantics
            # are exact by construction. `import a.b` binds the top package
            # (empty-fromlist __import__ behaviour); `import a.b as c`
            # binds the leaf via the attribute chain, matching IMPORT_FROM.
            for alias in node.names:
                self.emit("LOAD_GLOBAL", "__import__")
                self.emit("CONST", alias.name)
                self.emit("CALL", 1)
                parts = alias.name.split(".")
                if alias.asname is not None:
                    # leaf-module binding: walk the attribute chain
                    if len(parts) > 1:
                        tmp = self.slot("\x00imp%d" % len(self.code))
                        self.emit("STORE", tmp)
                        self.emit("LOAD", tmp)
                        for p in parts[1:]:
                            self.emit("LOAD_ATTR", p)
                        self._store_name(alias.asname)
                    else:
                        self._store_name(alias.asname)
                else:
                    # binds the TOP-level package object
                    self._store_name(parts[0])
        elif isinstance(node, ast.ImportFrom):
            if any(a.name == "*" for a in node.names):
                raise _Unsupported("star import")
            # fromlist protocol: __import__(name, ..., fromlist) returns
            # the leaf module with the names importable; attribute reads
            # bind them, matching IMPORT_FROM's getattr semantics.
            # Relative imports (level>0) are exact through the same call
            # with the caller's module globals and level.  The VM uses its
            # module-scope namespace capture rather than a runtime
            # builtins.globals() call: that indirect builtin form is not
            # frame-correct inside the Cython blob, while the capture is
            # the same live dict CPython's IMPORT_NAME protocol expects.
            for alias in node.names:
                self.emit("LOAD_GLOBAL", "__import__")
                self.emit("CONST", node.module or "")
                if node.level:
                    capture = getattr(self, "_module_globals_capture", None)
                    if capture:
                        self.emit("LOAD_GLOBAL", capture)
                    else:
                        self.emit("LOAD_GLOBAL", "globals")
                        self.emit("CALL", 0)
                    self.emit("CONST", None)
                    self.emit("CONST", (alias.name,))
                    self.emit("CONST", node.level)
                    self.emit("CALL", 5)
                else:
                    self.emit("CONST", None)
                    self.emit("CONST", None)
                    self.emit("CONST", (alias.name,))
                    self.emit("CALL", 4)
                tmp = self.slot("\x00impf%d" % len(self.code))
                self.emit("STORE", tmp)
                self.emit("LOAD", tmp)
                self.emit("LOAD_ATTR", alias.name)
                self._store_name(alias.asname or alias.name)
        elif isinstance(node, ast.Assert):
            # assert test[, msg] is exactly `if not test: raise AssertionError[(msg)]`
            # — the language reference defines it so; compile through the
            # verified If/Raise machinery. Test evaluates once, truthiness
            # exact, class-vs-instance raise observably identical (bare
            # AssertionError instantiates with empty args either way).
            if node.msg is not None:
                exc = ast.Call(func=ast.Name(id='AssertionError', ctx=ast.Load()),
                               args=[node.msg], keywords=[])
            else:
                exc = ast.Name(id='AssertionError', ctx=ast.Load())
            desugared = ast.If(
                test=ast.UnaryOp(op=ast.Not(), operand=node.test),
                body=[ast.Raise(exc=exc)], orelse=[])
            desugared = ast.fix_missing_locations(desugared)
            self.compile_stmt(desugared)
        elif isinstance(node, ast.Global):
            # pure compile-time declaration — zero runtime semantics; the
            # global-name set was collected in compile_function and routes
            # all binding/load operations. Correct-by-construction no-op.
            pass
        elif isinstance(node, ast.Raise):
            if node.exc is None:
                # bare raise re-raises the active exception. Within one
                # frame that is exactly the innermost lexically enclosing
                # handler's exception — the per-handler slot holds the same
                # object the redirect pushed, so identity and re-raise
                # semantics are exact. Outside any handler CPython raises
                # RuntimeError, but dynamic-exception-state edges (finally
                # propagation etc.) make the general shape unsafe — refuse.
                if not self._exc_handlers:
                    raise _Unsupported("bare raise outside handler")
                self.emit("LOAD", self._exc_handlers[-1])
                self.emit("RAISE")
                return
            self.compile_expr(node.exc)
            self.emit("RAISE")
        elif isinstance(node, ast.Delete):
            # del NAME: the slot returns to the _missing sentinel — the LOAD
            # machinery then raises UnboundLocalError with exact messages,
            # matching native unbound semantics. del of an already-unbound
            # local raises at the DEL itself (runtime check in the op).
            # Non-name targets (subscript/attribute) stay refused — those
            # are container/object mutations, not binding deletions.
            for target in node.targets:
                if isinstance(target, ast.Subscript):
                    # del d[k]: object then index evaluate in source order
                    # (exact CPython), deletion is the container's own
                    # delitem — KeyError/typing errors propagate exact.
                    self.compile_expr(target.value)
                    self.compile_expr(target.slice)
                    self.emit("DEL_SUBSCR")
                    continue
                if not isinstance(target, ast.Name):
                    raise _Unsupported("delete target shape")
                if target.id in getattr(self, "_global_names", ()):
                    # del of a global-declared name removes the MODULE
                    # binding — exact through the shared namespace.
                    self.emit("DEL_GLOBAL", target.id)
                    continue
                if target.id not in self.local_names and target.id not in self.slots:
                    raise _Unsupported("delete non-local")
                if target.id in getattr(self, "_cell_names", ()):
                    # cell-shared del empties the shared cell in place —
                    # every capturing frame observes the deletion, exactly
                    # CPython. Plain DEL would overwrite the slot itself,
                    # orphaning the live cell object (silent divergence).
                    self.emit("DEL_CELL", self.slot(target.id))
                else:
                    self.emit("DEL", self.slot(target.id))
        elif isinstance(node, ast.Try):
            if node.finalbody and node.handlers:
                # Python defines combined try/except/finally as exactly the
                # nesting `try: try/except[/else] finally: end` — desugar into
                # that shape and compile through the two verified machines
                # (handler regions inside, inline-finally outside). Correct
                # by construction: else-clause exceptions propagate past the
                # handlers but are covered by the finally, exactly like the
                # language reference specifies.
                inner = ast.Try(body=node.body, handlers=node.handlers,
                                orelse=node.orelse, finalbody=[])
                outer = ast.Try(body=[inner], handlers=[], orelse=[],
                                finalbody=node.finalbody)
                self.compile_stmt(outer)
                return
            if node.finalbody:
                # pure try/finally, single-level (nested stays banned):
                # CPython inlines the finally at every exit; so do we —
                # three copies: fallthrough, return-path, exception-path.
                # The exception path relies on the handler-region redirect
                # (frame popped on entry, stack truncated to recorded depth,
                # exc pushed): finally code is stack-neutral above it and
                # RERAISE rethrows afterwards — exact semantics.
                # nesting is exact through chaining: the return-path copy
                # of an inner finally ends by propagating the value into
                # the outer context's slot and jumping (forward-fixed) into
                # the outer return path, unwinding the frames in between —
                # the same rewrite a Return statement performs. Exception
                # paths need no chaining code at all: the handler frames
                # stack at runtime, so the inner RERAISE redirects into the
                # outer exception-path copy by itself.
                # break/continue escaping the body would bypass the
                # finally entirely in this model (raw pc jumps) — banned
                # exactly like the except-region scan, never approximated.
                def _fin_escaping(stmts, depth=0):
                    for st in stmts:
                        if isinstance(st, (ast.Break, ast.Continue)) and depth == 0:
                            return True
                        if isinstance(st, (ast.While, ast.For)):
                            if _fin_escaping(st.orelse, depth):
                                return True
                        elif isinstance(st, ast.If):
                            if _fin_escaping(st.body, depth) or _fin_escaping(st.orelse, depth):
                                return True
                        elif isinstance(st, ast.Try):
                            if (_fin_escaping(st.body, depth) or
                                    _fin_escaping(st.orelse, depth) or
                                    any(_fin_escaping(h.body, depth) for h in st.handlers)):
                                return True
                    return False
                if _fin_escaping(node.finalbody):
                    # escaping break/continue INSIDE the finally body itself
                    # stays refused: the transfer copies recompile the body
                    # per chain level and a recursive escape inside the copy
                    # has no fixed point in this model. Body escapes compile
                    # exactly through the chained transfer copies below.
                    raise _Unsupported("break/continue in try/finally")
                rv = self.slot("\x00rv%d" % len(self.code))
                ctx = [[], rv, len(self._regions), {}]
                self._final_ctx.append(ctx)
                push = self.emit("PUSH_H", None)
                self._regions.append({"finally": True})
                for s in node.body:
                    self.compile_stmt(s)
                self._regions.pop()
                self._final_ctx.pop()
                self.emit("POP_H")
                fin = node.finalbody
                def _compile_fin():
                    for s in fin:
                        self.compile_stmt(s)
                _compile_fin()  # copy 1: normal fallthrough
                jmp_end = self.emit("JMP", None)
                ret_fin = len(self.code)
                for pos in ctx[0]:
                    self.patch(pos, ret_fin)
                _compile_fin()  # copy 2: return path
                if self._final_ctx:
                    # nested: the outer finally must also run before the
                    # function leaves. Propagate the value into the outer
                    # context's slot and chain into its return path —
                    # forward-fixed exactly like a Return rewrite. The
                    # frames unwound here are those a Return at this try's
                    # own position would cross (outer's own included).
                    outer = self._final_ctx[-1]
                    self.emit("LOAD", rv)
                    self.emit("STORE", outer[1])
                    escape = self._regions[outer[2]:]
                    for r in escape[1:]:
                        if r["finally"]:
                            raise _Unsupported("chained return crossing nested finally")
                    for _ in escape:
                        self.emit("POP_H")
                    pos = self.emit("JMP", None)
                    outer[0].append(pos)
                else:
                    self.emit("LOAD", rv)
                    self.emit("RETURN")
                fin_exc = len(self.code)
                self.patch(push, fin_exc)
                _compile_fin()  # copy 3: exception path, exc under the frame
                self.emit("RERAISE")
                # transfer copies: break/continue escapes chained through
                # this finally. Each pops its own frame, executes the body,
                # then continues outward — popping intermediate except
                # regions, re-chaining into the next enclosing finally's
                # own transfer copy (forward-fixed at its tail), or making
                # the final loop jump. Exactly the return-path chaining
                # discipline applied to loop transfers.
                for (kind, _lid), (loop, positions) in ctx[3].items():
                    copy_start = len(self.code)
                    for pos in positions:
                        self.patch(pos, copy_start)
                    self.emit("POP_H")
                    _compile_fin()
                    remaining = self._regions[loop[2]:]
                    # the slice is ordered shallow-to-deep; the chain must
                    # reach the DEEPEST enclosing finally still present —
                    # each level handles exactly one hop outward.
                    fin_next = None
                    for _i, _r in enumerate(remaining):
                        if _r["finally"]:
                            fin_next = _i  # keep the last — innermost remaining
                    # pop except regions deeper than the chain target
                    # (they sit inside it), deepest-first, before the jump.
                    if fin_next is not None:
                        for _ in reversed(remaining[fin_next + 1:]):
                            self.emit("POP_H")
                    else:
                        for _ in reversed(remaining):
                            self.emit("POP_H")
                    if fin_next is not None:
                        abs_idx = loop[2] + fin_next
                        outer_ctx = None
                        for c in self._final_ctx:
                            if c[2] == abs_idx:
                                outer_ctx = c
                                break
                        if outer_ctx is None:
                            raise _Unsupported("chained transfer ctx missing")
                        pos = self.emit("JMP", None)
                        key = (kind, id(loop))
                        if key not in outer_ctx[3]:
                            outer_ctx[3][key] = (loop, [])
                        outer_ctx[3][key][1].append(pos)
                    elif kind == "break":
                        pos = self.emit("JMP", None)
                        loop[0].append(pos)
                    else:
                        self.emit("JMP", loop[1])
                self.patch(jmp_end, len(self.code))
                # note: the try-body scan below still applies (break/
                # continue escaping is rejected); the finally copies are
                # compiled OUTSIDE the escaping-jump scan deliberately —
                # a return inside the finally itself is a genuine return
                # and compiles without rewriting since _final_ctx popped.
                return
            push = self.emit("PUSH_H", None)
            self._regions.append({"finally": False})
            for s in node.body:
                self.compile_stmt(s)
            self._regions.pop()
            self.emit("POP_H")
            jmp_else = self.emit("JMP", None)
            dispatch = len(self.code)
            self.patch(push, dispatch)
            end_jumps = []
            for h in node.handlers:
                if h.type is not None:
                    self.compile_expr(h.type)
                    self.emit("MATCH_EXC")
                    jnext = self.emit("JMP_FALSE", None)
                else:
                    jnext = None
                exc_slot = self.slot("\x00hxc%d" % len(self.code))
                self._exc_handlers.append(exc_slot)
                self.emit("STORE", exc_slot)
                if h.name:
                    self.emit("LOAD", exc_slot)
                    self._store_name(h.name)
                for s in h.body:
                    self.compile_stmt(s)
                self._exc_handlers.pop()
                end_jumps.append(self.emit("JMP", None))
                if jnext is not None:
                    self.patch(jnext, len(self.code))
            # no handler matched: re-raise to outer frames / propagate
            self.emit("RERAISE")
            self.patch(jmp_else, len(self.code))
            for s in node.orelse:
                self.compile_stmt(s)
            end = len(self.code)
            for pos in end_jumps:
                self.patch(pos, end)
        elif isinstance(node, ast.Break):
            if not self._loops:
                raise _Unsupported("break outside loop")
            # patched when the innermost loop finishes: target = after the
            # entire loop INCLUDING any else clause (else is skipped on break,
            # exactly like CPython — the fallthrough path enters else instead)
            if not self._unwind_regions("break"):
                pos = self.emit("JMP", None)
                self._loops[-1][0].append(pos)
        elif isinstance(node, ast.Continue):
            if not self._loops:
                raise _Unsupported("continue outside loop")
            if not self._unwind_regions("continue"):
                self.emit("JMP", self._loops[-1][1])
        elif isinstance(node, ast.With):
            # PEP 343 desugaring into the verified try/except/finally machine.
            # Special-method lookup on the TYPE (not the instance), the
            # (type, value, traceback) triple, suppression on truthy __exit__,
            # and the no-double-call guard all match the reference semantics.
            # `with a, b:` nests left-to-right by recursion. Non-name `as`
            # targets and break/continue escaping the body are conservative
            # refusals (the latter via the try/finally escaping-scan).
            if len(node.items) > 1:
                # multiple items: exactly equivalent to nesting
                inner = ast.With(items=node.items[1:], body=node.body)
                outer = ast.With(items=node.items[:1], body=[inner])
                self.compile_stmt(outer)
                return
            item = node.items[0]
            seq = getattr(self, "_with_seq", 0)
            self._with_seq = seq + 1
            pfx = "\x00w%d_" % seq
            # the desugared temps are compile-time inventions absent from the
            # original-AST local_names prescan — register them or every load
            # resolves as a global (NameError at runtime). \x00-prefixed:
            # no collision with user names is possible.
            for tmp in ("mgr", "exit", "enter", "value", "hit", "exc"):
                self.local_names.add(pfx + tmp)
            def _n(nm, ctx):
                return ast.Name(id=pfx + nm, ctx=ctx)
            body_stmts = []
            if item.optional_vars is not None:
                if not isinstance(item.optional_vars, ast.Name):
                    raise _Unsupported("with-as non-name target")
                body_stmts.append(ast.Assign(
                    targets=[ast.Name(id=item.optional_vars.id, ctx=ast.Store())],
                    value=_n("value", ast.Load())))
            body_stmts.extend(node.body)
            exit_args = lambda triple: ast.Call(
                func=_n("exit", ast.Load()),
                args=[_n("mgr", ast.Load())] + triple, keywords=[])
            none3 = [ast.Constant(None), ast.Constant(None), ast.Constant(None)]
            exc_triple = [
                ast.Call(func=ast.Name(id="type", ctx=ast.Load()),
                         args=[_n("exc", ast.Load())], keywords=[]),
                _n("exc", ast.Load()),
                ast.Attribute(value=_n("exc", ast.Load()),
                              attr="__traceback__", ctx=ast.Load())]
            desugared = [
                ast.Assign(targets=[ast.Name(id=pfx + "mgr", ctx=ast.Store())],
                           value=item.context_expr),
                ast.Assign(targets=[ast.Name(id=pfx + "exit", ctx=ast.Store())],
                           value=ast.Attribute(
                               value=ast.Call(func=ast.Name(id="type", ctx=ast.Load()),
                                              args=[_n("mgr", ast.Load())], keywords=[]),
                               attr="__exit__", ctx=ast.Load())),
                ast.Assign(targets=[ast.Name(id=pfx + "enter", ctx=ast.Store())],
                           value=ast.Attribute(
                               value=ast.Call(func=ast.Name(id="type", ctx=ast.Load()),
                                              args=[_n("mgr", ast.Load())], keywords=[]),
                               attr="__enter__", ctx=ast.Load())),
                ast.Assign(targets=[ast.Name(id=pfx + "value", ctx=ast.Store())],
                           value=ast.Call(func=_n("enter", ast.Load()),
                                          args=[_n("mgr", ast.Load())], keywords=[])),
                ast.Assign(targets=[ast.Name(id=pfx + "hit", ctx=ast.Store())],
                           value=ast.Constant(False)),
                ast.Try(
                    body=body_stmts,
                    handlers=[ast.ExceptHandler(
                        type=ast.Name(id="BaseException", ctx=ast.Load()),
                        name=pfx + "exc",
                        body=[
                            ast.Assign(targets=[ast.Name(id=pfx + "hit", ctx=ast.Store())],
                                       value=ast.Constant(True)),
                            ast.If(test=ast.UnaryOp(op=ast.Not(),
                                                    operand=exit_args(exc_triple)),
                                   body=[ast.Raise(exc=_n("exc", ast.Load()))],
                                   orelse=[]),
                        ])],
                    orelse=[],
                    finalbody=[
                        ast.If(test=ast.UnaryOp(op=ast.Not(),
                                                operand=_n("hit", ast.Load())),
                               body=[ast.Expr(value=exit_args(none3))],
                               orelse=[])]),
            ]
            for st in desugared:
                self.compile_stmt(st)
        else:
            raise _Unsupported("stmt %s" % type(node).__name__)



def _eligible(func):
    """Conservative eligibility: bizarre functions untouched.

    Decorated functions ARE eligible: the emitted dispatcher is a real
    Python function, so decorator application at def-time is correct by
    construction for black-box decorators (property, staticmethod,
    classmethod, cache, routing registrations — the overwhelming
    majority). The decorator expressions themselves are never compiled
    into the VM; they evaluate in module scope exactly as before, and the
    rewritten def re-acquires the original decorator_list. Decorators
    that introspect function bytecode/source are outside the semantic
    contract by necessity — defeating introspection is the point."""
    # vararg/kwarg/kwonly correct by construction: emitted dispatchers
    # are real Python functions whose signatures carry them natively.
    # nonlocal is exact through shared-cell capture passing — the scan
    # gate that predated the machinery is removed; compile revalidates.
    try:
        # nested defs must fit the write-once closure fragment precisely —
        # eligibility is a contract, not just a prefilter.
        if any(isinstance(_n, ast.FunctionDef) and _n is not func for _n in ast.walk(func)):
            _nested_fragment(func)
        for _ln in ast.walk(func):
            if isinstance(_ln, ast.Lambda):
                _lambda_captures(_ln, func)
        probe = ast.parse(ast.unparse(func))
        # Scan the BODY only: the root def itself is not a nested def.
        body_mod = ast.Module(body=list(probe.body[0].body), type_ignores=[])
        _check_supported(body_mod)
        _check_loads_resolve(probe.body[0])
    except _Unsupported:
        return False
    except Exception:
        return False
    return True


def _check_loads_resolve(func, module_binds=frozenset()):
    """Every Name Load must resolve to a param or a function-local Store.

    Otherwise the VM slot would read None where the original read a
    module global / closure cell / builtin value — silent miscompilation.
    range() in For headers is exempt (executed by the real builtin via
    RANGE/ITER_NEXT, never slot-loaded).
    """
    assigned = set()
    body_assigned = set()
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(
                node.ctx, (ast.Store, ast.Del)):
            assigned.add(node.id)
            body_assigned.add(node.id)
        if isinstance(node, ast.arg):
            assigned.add(node.arg)
    # For-target names are assigned by the loop itself.
    for node in ast.walk(func):
        if isinstance(node, ast.For):
            parts = _for_range_parts(node)
            if parts is not None:
                assigned.add(parts[0])
                body_assigned.add(parts[0])
    params = {a.arg for a in list(func.args.posonlyargs) + list(func.args.args)}
    allowed = set(assigned) | set(params)
    range_callees = set()
    for fnode in ast.walk(func):
        if isinstance(fnode, ast.For) and _for_range_parts(fnode) is not None:
            callee = fnode.iter.func
            if isinstance(callee, ast.Name):
                range_callees.add(id(callee))
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            # range() callees of valid For headers execute natively
            # (RANGE op), never through slots: exempt those exact nodes.
            # A body assignment to `range` makes the name function-local in
            # CPython, while the generated wrapper keeps VM locals in slots;
            # resolving it there would still reach the builtin/parameter and
            # miscompile the loop. That shape is unsupported instead.
            if node.id == "range" and id(node) in range_callees:
                # Line audit LA-193: the shadow check consulted only Store-
                # context bindings, so a PARAMETER named `range` slipped
                # through — the RANGE op then executed the real builtin
                # where the original called the parameter, silently
                # miscompiling a valid function. `assigned` already carries
                # every binding shape including parameters (ast.arg above);
                # module-level `range` bindings are equally disqualifying
                # since the callee resolves through the module first.
                if node.id in assigned or node.id in module_binds:
                    raise _Unsupported("local range shadows builtin")
                continue
            if node.id in allowed or node.id in ("True", "False", "None"):
                continue
            # non-local loads resolve at runtime through the wrapper's
            # module globals -> builtins chain, matching CPython semantics
            # for module-level functions exactly. Nothing to reject here.



def _in_tree(root, node):
    return any(n is node for n in ast.walk(root))


def _binding_sites(func):
    """All binding sites of names in the outer function frame, excluding
    nested-def/lambda interiors (separate frames) and classdef interiors
    (separate namespace). Returns {name: [(lineno, in_loop)]}.

    Binding forms: Name Store/Del, for-targets, with-as, except-as, walrus,
    imports, def/class statements. Used by the capture exactness analysis:
    copy-at-closure-construction is exact iff no binding site can execute
    after the construction point.
    """
    sites = {}
    def add(name, lineno, in_loop):
        sites.setdefault(name, []).append((lineno, in_loop))
    def walk_stmtList(stmts, in_loop):
        for st in stmts:
            walk_node(st, in_loop)
    def walk_node(n, in_loop):
        # prune: nested function/lambda interiors are separate frames;
        # class bodies bind their own namespace (walrus excepting — those
        # shapes refuse elsewhere).
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            return
        loop_now = in_loop or isinstance(n, (ast.For, ast.While))
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id, n.lineno, loop_now)
        elif isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name, n.lineno, loop_now)
            # exactness-critical: CPython implicitly DELETES the except-as
            # binding when the handler block ends — a post-def binding event
            # invisible in the AST. Closures capturing it read an unbound
            # cell where a copy would hold the exception object — divergent.
            # The sentinel lineno forces the post-def refusal for every
            # capture of an except-as name (conservative: closures fully
            # consumed inside the handler would be exact, but the analysis
            # cannot prove consumption ordering).
            add(n.name, 10 ** 9, loop_now)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for alias in n.names:
                add((alias.asname or alias.name).split('.')[0], n.lineno, loop_now)
        elif isinstance(n, ast.NamedExpr) and isinstance(n.target, ast.Name):
            add(n.target.id, n.lineno, loop_now)
        for child in ast.iter_child_nodes(n):
            walk_node(child, loop_now)
    walk_stmtList(func.body, False)
    # def/class statements bind their own names in the outer frame — the
    # pruning above skips interiors but the binding itself must register.
    for n in ast.walk(func):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n is not func:
            # linenos here are the statement's own; loop containment of the
            # def-binding is approximated by any loop enclosing the def —
            # computed in the walker above conservatively as False; nested
            # defs inside loops refuse on the def side anyway.
            sites.setdefault(n.name, []).append((n.lineno, False))
    return sites


def _in_loop_enclosing(func, target):
    """True if the def statement is lexically inside a loop body/orelse."""
    path = []

    def find(n, stack):
        if n is target:
            path.extend(stack)
            return True
        for child in ast.iter_child_nodes(n):
            if find(child, stack + [n]):
                return True
        return False
    find(func, [])
    return any(isinstance(n, (ast.For, ast.While)) for n in path)


def _frame_scoped_nodes(func):
    """Nodes belonging to func's own frame for capture analysis, pruning
    nested interiors: nested def/class bodies and lambda bodies are
    separate frames/namespaces — their interior loads are NOT this frame's
    free variables and their interior stores are NOT this frame's
    bindings. Decorator expressions, def default expressions, class base/
    keyword expressions DO evaluate in this frame and are included. The
    nested def/class statement nodes themselves are included (their names
    bind in this frame)."""
    nodes = []
    def walk(n):
        if n is not func and isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            nodes.append(n)
            for d in n.decorator_list:
                walk(d)
            for d in list(n.args.defaults) + [x for x in n.args.kw_defaults if x is not None]:
                walk(d)
            return
        if isinstance(n, ast.Lambda):
            return
        if isinstance(n, ast.ClassDef):
            nodes.append(n)
            for b in n.bases:
                walk(b)
            for k in n.keywords:
                walk(k)
            for d in n.decorator_list:
                walk(d)
            return
        nodes.append(n)
        for c in ast.iter_child_nodes(n):
            walk(c)
    for st in func.body:
        walk(st)
    return nodes


def _capture_needs(node):
    """Names node requires from its enclosing frame, transitively: its own
    frame-scoped free variables plus the needs of its direct nested defs
    that are not bound in node's own frame. Copy-semantics closure
    conversion requires the intermediate frame to re-export captures it
    never uses itself — in CPython the inner closure reads the outer cell
    through the scope chain, but the copy architecture can only copy what
    the intermediate frame actually holds."""
    params = {a.arg for a in (list(node.args.posonlyargs) + list(node.args.args)
                              + list(node.args.kwonlyargs))}
    if node.args.vararg:
        params.add(node.args.vararg.arg)
    if node.args.kwarg:
        params.add(node.args.kwarg.arg)
    fnodes = _frame_scoped_nodes(node)
    bound = set(params)
    for n in fnodes:
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            bound.add(n.id)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for _a in n.names:
                bound.add((_a.asname or _a.name).split('.')[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            bound.add(n.name)
    needs = {n.id for n in fnodes
             if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
             and n.id not in bound}
    for inner in fnodes:
        if isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef)) and inner is not node:
            for req in _capture_needs(inner):
                if req not in bound:
                    needs.add(req)
    return needs


def _nested_fragment(func, capture_params=()):
    """Analyze nested FunctionDefs for the write-once closure fragment.

    Returns [(node, captures)] or raises _Unsupported. Fragment rules:
    - captures are outer params never reassigned, or names with exactly one
      store that textually precedes the def at the outer body's top statement
      level (dominance-secure: no control-flow reordering hazard);
    - no nonlocal/global/decorators on the inner; inner is itself compilable
      and contains no further nested defs (single-level fragment);
    - the inner def never rebinds a captured name (that would be nonlocal
      semantics — refused) and is not recursive (its own name is not free).
    Exactness argument: write-once capture-by-dominant-store makes the
    closure cell indistinguishable from a value copy taken at def time, so
    binding copies as leading positional params of the inner dispatcher is
    observably exact. Anything uncertain refuses — the outer then passes
    through unmodified, preserving exactness by construction.
    """
    nested = []
    _declared_global = set()
    for _gn in ast.walk(func):
        if isinstance(_gn, ast.Global):
            _declared_global.update(_gn.names)
    outer_params = {a.arg for a in (list(func.args.posonlyargs) + list(func.args.args)
                                    + list(func.args.kwonlyargs))}
    if func.args.vararg:
        outer_params.add(func.args.vararg.arg)
    if func.args.kwarg:
        outer_params.add(func.args.kwarg.arg)
    # capture params of THIS frame are available bindings for its nested
    # defs — the transitive copy chain places them in slots exactly like
    # real params (bound at entry, before any nested construction).
    outer_params |= set(capture_params)
    # names reassigned anywhere in the outer body disqualify param captures
    param_reassigned = set()
    top_stores = {}   # name -> lineno of first top-level store
    def_stores = {}   # name -> lineno of top-level def-binding statement
    n_topstore = {}
    for st in func.body:
        for n in ast.walk(st):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                if n.id in outer_params:
                    param_reassigned.add(n.id)
                n_topstore[n.id] = n_topstore.get(n.id, 0) + 1
            elif isinstance(n, ast.ExceptHandler) and n.name:
                # except-as bindings are plain strings on the handler, not
                # Store-context Name nodes — invisible to the scan above.
                # Missing them compiled captures as broken globals (2026-12-04).
                n_topstore[n.name] = n_topstore.get(n.name, 0) + 1
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for alias in n.names:
                    bound = (alias.asname or alias.name).split('.')[0]
                    n_topstore[bound] = n_topstore.get(bound, 0) + 1
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if n is not func:
                    n_topstore[n.name] = n_topstore.get(n.name, 0) + 1
        # top-level straight-line stores only (Assign/AnnAssign to a Name,
        # not nested inside control flow)
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            top_stores.setdefault(st.targets[0].id, st.lineno)
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name) and st.value is not None:
            top_stores.setdefault(st.target.id, st.lineno)
        elif isinstance(st, (ast.Import, ast.ImportFrom)):
            # top-level import bindings dominate exactly like assigns —
            # needed by the capture dominance floor (unbound-at-construction
            # divergence guard)
            for _a in st.names:
                top_stores.setdefault((_a.asname or _a.name).split('.')[0], st.lineno)
        elif isinstance(st, ast.FunctionDef):
            # def-bindings are equally write-once when unique: binds exactly
            # once at execution, closure object immutable — sibling closures
            # become valid captures (genexp synthetic defs referencing user
            # nested defs is the motivating shape).
            def_stores.setdefault(st.name, st.lineno)
    _sites = _binding_sites(func)
    # direct nested defs only: transitive ones (h inside g inside f)
    # belong to their own enclosing frame — analyzing them here misreads
    # their captures against the wrong frame's bindings. The frame-scoped
    # walk includes nested def statement nodes but prunes their interiors,
    # so its FunctionDef members are exactly the direct nested defs.
    # Class bodies are pruned too, but their direct methods ARE this
    # frame's closure-fragment members: Python methods capture enclosing-
    # function locals, never class-namespace names — their analysis
    # belongs here exactly as sibling nested defs do.
    _direct = []
    for _fn in _frame_scoped_nodes(func):
        if isinstance(_fn, ast.FunctionDef) and _fn is not func:
            _direct.append(_fn)
        elif isinstance(_fn, ast.ClassDef):
            for _st in _fn.body:
                if isinstance(_st, ast.FunctionDef):
                    _direct.append(_st)
    for node in _direct:
        if node is func:
            continue


        # free variables of the inner
        bound_inner = {a.arg for a in (list(node.args.posonlyargs) + list(node.args.args)
                                       + list(node.args.kwonlyargs))}
        if node.args.vararg:
            bound_inner.add(node.args.vararg.arg)
        if node.args.kwarg:
            bound_inner.add(node.args.kwarg.arg)
        _frame_nodes = _frame_scoped_nodes(node)
        for n in _frame_nodes:
            if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
                bound_inner.add(n.id)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                bound_inner.add(n.name)
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for _a in n.names:
                    bound_inner.add((_a.asname or _a.name).split('.')[0])
            elif isinstance(n, ast.ExceptHandler) and n.name:
                bound_inner.add(n.name)
        _node_nonlocal = set()
        for n in ast.walk(node):
            if isinstance(n, ast.Global):
                raise _Unsupported("nonlocal/global in nested def")
            if isinstance(n, ast.Nonlocal):
                # nonlocal is exact through shared-cell passing — the cell
                # object is the capture, writes visible by identity. The
                # resolution frame cell-routes the name; copy-exactness
                # validation does not apply because no copy is taken.
                _node_nonlocal.update(n.names)
        # write-only nonlocal use never loads the name — but the write
        # needs the shared cell exactly as a read does: every nonlocal
        # name is a mandatory capture.
        if isinstance(node.args, ast.arguments):
            for d in list(node.args.defaults) + [d for d in node.args.kw_defaults if d is not None]:
                pass  # default exprs compile in outer scope — handled below
        # Default expressions are evaluated EAGERLY in the enclosing frame
        # at the payload def statement.  The nested-dispatcher architecture
        # defines its implementation once at outer-frame entry, so an outer
        # local referenced from a default (`for i ...: def f(x=i)`) is not
        # merely a cell capture: it is a per-construction value the hoisted
        # Python signature cannot express.  Compiling it as a bare name
        # produced NameError inside attrs `_make_attr_tuple_class`.  The
        # exact outcome is refusal/pass-through for this shape; global and
        # builtin references remain eligible because the hoisted def resolves
        # them in the same module namespace.
        for _d in list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None]:
            for _dn in ast.walk(_d):
                if (isinstance(_dn, ast.Name)
                        and isinstance(_dn.ctx, ast.Load)
                        and (_dn.id in outer_params or _sites.get(_dn.id))):
                    raise _Unsupported("nested default captures outer local")
        # transitive capture requirements: own frame-scoped free variables
        # plus anything the inner's own nested defs need that the inner
        # does not itself bind — the inner must re-export them for the
        # copy chain to reach through.
        free = set(_capture_needs(node)) | set(_node_nonlocal)
        # recursion needs no special machinery under universal capture
        # cells (2026-12-04): the recursive name is an ordinary cell
        # capture — the cell exists from frame entry, the def binds the
        # closure INTO it, and recursive calls read the cell at call
        # time. Exactly CPython — including rebound recursion (a later
        # rebind is what the cell would show), loop construction, and
        # decorated recursion (the cell holds the decorated object).
        # The call-time self-passage fixpoint it replaces could take
        # none of those shapes.
        captures = []
        for name in sorted(free):
            if name in _node_nonlocal:
                # cell-shared: the capture IS the cell object — exact at
                # any construction point, immune to rebinding order.
                captures.append(name)
                continue
            # Exactness rule (2026-12-04 relaxation): copy-at-construction is
            # exact iff NO binding of the name can execute after the closure
            # is constructed — the cell then never changes after the copy is
            # taken, making copy and cell indistinguishable at every read.
            # Conservative static rule: refuse if the def or any binding site
            # is loop-contained (re-execution makes ordering intractable) or
            # any binding site is textually at/after the def. Everything else
            # is exact regardless of store count or branch structure, because
            # structured control flow without loops cannot re-execute the
            # textual prefix — whatever value the name holds at construction
            # is what the cell would hold forever after.
            # universal capture cells (2026-12-04): every capture routes
            # through the shared cell — the semantics CPython implements —
            # so copy-exactness ordering analysis is unnecessary: loop
            # stores, post-def rebinding, construction inside loops, and
            # unbound-at-construction paths are ALL exact through the
            # cell, including error timing (the cell's missing sentinel
            # raises lazily at call time exactly like CPython's cell).
            sites = _sites.get(name, [])
            if sites or name in outer_params:
                # bound in this frame (or a capture param of it): a genuine
                # cell capture. Pass-throughs count through capture_params
                # membership in outer_params.
                captures.append(name)
            # else: genuinely not an outer local — a global/builtin free
            # name resolves through the module namespace, never a cell.
            continue
        nested.append((node, tuple(captures)))
    for _nd2, _caps2 in nested:
        for _cn in _caps2:
            if _cn in _declared_global:
                # a global-declared capture is module-namespace shared mutable
                # state, never a write-once cell — copy semantics diverge.
                raise _Unsupported("capture-global diverges")
    return nested


def _lambda_captures_free(lam):
    """Free variable names of one lambda body — the capture candidates.
    Excludes the lambda's own params; nested-in-lambda is refused
    elsewhere so no frame pruning is needed here."""
    bound = set()
    for a in (lam.args.posonlyargs + lam.args.args + lam.args.kwonlyargs):
        bound.add(a.arg)
    if lam.args.vararg:
        bound.add(lam.args.vararg.arg)
    if lam.args.kwarg:
        bound.add(lam.args.kwarg.arg)
    return {n.id for n in ast.walk(lam.body)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
            and n.id not in bound}


def _lambda_captures(lam, func):
    """Write-once-dominant captures of one lambda within outer func — same
    fragment rules as nested defs. Returns sorted capture tuple, or raises
    _Unsupported."""
    outer_params = {a.arg for a in (list(func.args.posonlyargs) + list(func.args.args)
                                    + list(func.args.kwonlyargs))}
    if func.args.vararg:
        outer_params.add(func.args.vararg.arg)
    if func.args.kwarg:
        outer_params.add(func.args.kwarg.arg)
    param_reassigned = set()
    top_stores = {}
    def_stores = {}
    n_topstore = {}
    for st in func.body:
        for n in ast.walk(st):
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                if n.id in outer_params:
                    param_reassigned.add(n.id)
                n_topstore[n.id] = n_topstore.get(n.id, 0) + 1
            elif isinstance(n, ast.ExceptHandler) and n.name:
                # except-as bindings are plain strings on the handler, not
                # Store-context Name nodes — invisible to the scan above.
                # Missing them compiled captures as broken globals (2026-12-04).
                n_topstore[n.name] = n_topstore.get(n.name, 0) + 1
            elif isinstance(n, (ast.Import, ast.ImportFrom)):
                for alias in n.names:
                    bound = (alias.asname or alias.name).split('.')[0]
                    n_topstore[bound] = n_topstore.get(bound, 0) + 1
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if n is not func:
                    n_topstore[n.name] = n_topstore.get(n.name, 0) + 1
        if isinstance(st, ast.Assign) and len(st.targets) == 1 and isinstance(st.targets[0], ast.Name):
            top_stores.setdefault(st.targets[0].id, st.lineno)
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name) and st.value is not None:
            top_stores.setdefault(st.target.id, st.lineno)
        elif isinstance(st, (ast.Import, ast.ImportFrom)):
            for _a in st.names:
                top_stores.setdefault((_a.asname or _a.name).split('.')[0], st.lineno)
        elif isinstance(st, ast.FunctionDef):
            def_stores.setdefault(st.name, st.lineno)
    bound = {a.arg for a in (list(lam.args.posonlyargs) + list(lam.args.args)
                             + list(lam.args.kwonlyargs))}
    if lam.args.vararg:
        bound.add(lam.args.vararg.arg)
    if lam.args.kwarg:
        bound.add(lam.args.kwarg.arg)
    # no nested functions inside the lambda body (single-level fragment)
    for sub in ast.walk(lam.body):
        if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            raise _Unsupported("nested-in-lambda")
    free = {n.id for n in ast.walk(lam.body)
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id not in bound}
    captures = []
    sites = _binding_sites(func)
    for name in sorted(free):
        if name in outer_params:
            captures.append(name)
            continue
        if not sites.get(name) and name not in outer_params:
            # never bound in the outer frame: global/builtin load, not a
            # capture — resolved at runtime through the globals chain.
            continue
        # universal capture cells: no ordering analysis — the capture IS
        # the shared cell, exact under rebinding, loop construction, and
        # unbound-at-construction error timing. Reassigned params capture
        # exactly too: the param cell-init moves the argument into the
        # cell and later stores update it in place.
        captures.append(name)
    return tuple(captures)

def _hoist_genexps(func):
    """PEP 289 conversion, correct by construction: rewrite generator
    expressions as calls to synthetic nested generator functions hoisted
    before the enclosing top-level statement.

        f(x*2 for x in xs)
        =>
        def \x00ge0(\x00it0):          # capture params prepend at compile
            for x in \x00it0:
                yield x*2
        f(\x00ge0(xs))

    - the outermost iterable becomes the call argument: it evaluates inline
      at exactly the genexp's original expression position (eager-eval
      ordering exact); nested-clause iterables stay lazy inside the body
    - calling a generator function creates the generator object without
      running body code — exactly genexp creation semantics
    - comprehension loop variables are for-targets inside the synthetic def:
      local, non-leaking — exactly py3 genexp scoping
    - free names resolve through the closure write-once fragment: copies
      unobservable under dominance, anything else refused conservatively
    - def hoisting before the top-level statement is exact because write-once
      dominance makes capture-binding timing unobservable; defs themselves
      are side-effect-free

    Conservative exclusions (left for compile refusal): genexps inside
    nested def/lambda subtrees (their own compile recursion hoists them),
    genexps containing other genexps or lambdas anywhere in their clauses,
    async genexp shapes.
    """
    counter = [0]
    # synthetic names become literal identifiers in emitted dispatcher
    # source (the iterable param is a real parameter of the inner
    # dispatcher) — they must be valid Python identifiers, so \x00-prefixing
    # is impossible here. Collision-safety instead: scan every identifier in
    # the function and extend the prefix until no user name shares it.
    used_names = set()
    for _sn in ast.walk(func):
        if isinstance(_sn, ast.Name):
            used_names.add(_sn.id)
        elif isinstance(_sn, (ast.FunctionDef, ast.arg)):
            used_names.add(_sn.name if hasattr(_sn, "name") else _sn.arg)
        elif isinstance(_sn, ast.arg):
            used_names.add(_sn.arg)
    pfx = "_vmg"
    while any(nm.startswith(pfx) for nm in used_names):
        pfx = "_" + pfx

    def _contains_barrier(node):
        for sub in ast.walk(node):
            if isinstance(sub, (ast.GeneratorExp, ast.Lambda,
                                ast.FunctionDef, ast.AsyncFunctionDef,
                                ast.Await, ast.NamedExpr)):
                return True
        return False

    def _expand_clauses(elt, generators):
        """desugar comprehension clauses into nested for/if statements
        ending in yield — each clause's ifs gate the remainder of its
        iteration, exactly language-reference semantics."""
        first = generators[0]
        if first.iter is None:
            raise _Unsupported("genexp clause shape")
        inner = []
        rest = generators[1:]
        if rest:
            inner = _expand_clauses(elt, rest)
        else:
            inner = [ast.Expr(value=ast.Yield(value=elt))]
        body = inner
        for cond in reversed(first.ifs):
            body = [ast.If(test=cond, body=body, orelse=[])]
        return [ast.For(target=first.target, iter=first.iter,
                        body=body, orelse=[])]

    def _scan_statement(stmt):
        """find hoistable genexps in stmt, skipping nested def/lambda
        subtrees. Returns list of (parent, child) in deterministic order."""
        found = []

        def visit(node, inside_barrier):
            for child in ast.iter_child_nodes(node):
                if isinstance(child, ast.GeneratorExp):
                    if not inside_barrier:
                        # hoistable position: verify clauses/element contain
                        # no nested genexp/lambda (their own compile handles
                        # those; mixing is conservative refusal)
                        sub_barrier = False
                        for cl in child.generators:
                            for sub in ast.walk(cl.iter):
                                if isinstance(sub, (ast.GeneratorExp, ast.Lambda)):
                                    sub_barrier = True
                            for c in cl.ifs:
                                for sub in ast.walk(c):
                                    if isinstance(sub, (ast.GeneratorExp, ast.Lambda)):
                                        sub_barrier = True
                        for sub in ast.walk(child.elt):
                            if isinstance(sub, (ast.GeneratorExp, ast.Lambda)):
                                sub_barrier = True
                        if not sub_barrier:
                            found.append((node, child))
                            continue
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                      ast.Lambda)):
                    visit(child, True)
                else:
                    visit(child, inside_barrier)
        visit(stmt, False)
        return found

    def _replace_child(parent, old, new):
        for field in parent._fields:
            v = getattr(parent, field)
            if v is old:
                setattr(parent, field, new)
                return True
            if isinstance(v, list):
                for i, item in enumerate(v):
                    if item is old:
                        v[i] = new
                        return True
        return False

    new_body = []
    for stmt in func.body:
        pairs = _scan_statement(stmt)
        for parent, ge in pairs:
            idx = counter[0]
            counter[0] += 1
            name = "%se%d" % (pfx, idx)
            itparam = "%sit%d" % (pfx, idx)
            gens = ge.generators
            if not gens:
                continue
            # build synthetic def: outermost iterable becomes the param;
            # remaining clauses expand into nested for/if with yield
            outer_iter = gens[0].iter
            first_target = gens[0].target
            first_ifs = gens[0].ifs
            rest = gens[1:]
            if rest:
                innermost = _expand_clauses(ge.elt, rest)
            else:
                innermost = [ast.Expr(value=ast.Yield(value=ge.elt))]
            body = innermost
            for cond in reversed(first_ifs):
                body = [ast.If(test=cond, body=body, orelse=[])]
            forloop = ast.For(target=first_target,
                              iter=ast.Name(id=itparam, ctx=ast.Load()),
                              body=body, orelse=[])
            defnode = ast.FunctionDef(
                name=name,
                args=ast.arguments(
                    posonlyargs=[], args=[ast.arg(arg=itparam)],
                    vararg=None, kwonlyargs=[], kw_defaults=[],
                    kwarg=None, defaults=[]),
                body=[forloop], decorator_list=[], returns=None)
            # synthetic nodes carry no source locations; several analyses
            # (capture dominance ordering, unparsers) read lineno. Copy the
            # genexp's own position as the closest truthful answer.
            for _sn in ast.walk(defnode):
                if not hasattr(_sn, "lineno"):
                    _sn.lineno = getattr(ge, "lineno", 0)
                if not hasattr(_sn, "col_offset"):
                    _sn.col_offset = getattr(ge, "col_offset", 0)
            new_body.append(defnode)
            # replace the genexp inline with the factory call — the outer
            # iterable expression moves to the call argument position,
            # preserving exact evaluation order
            callnode = ast.Call(func=ast.Name(id=name, ctx=ast.Load()),
                                args=[outer_iter], keywords=[])
            if not _replace_child(parent, ge, callnode):
                raise _Unsupported("genexp replacement position")
        new_body.append(stmt)
    if counter[0]:
        func.body = new_body
    return counter[0]


def compile_function(func, encoding, mask_rng=None, module_binds=frozenset(),
                     extra_leading=(), cell_caps=(), frame_names=(),
                     module_globals_capture=None):
    """Compile one FunctionDef -> (slots, code, params, defaults, n_posonly,
    sig_extra, nested). extra_leading: capture names prepended as leading
    positional params (closure-conversion copies — write-once fragment).
    frame_names: additional frame-local names (`__class__` for the zero-arg
    super rewrite) that compile to slot loads like ordinary locals but are
    initialised by the emitted prologue, never by payload stores."""
    # genexp hoisting mutates the AST before any analysis: the prescan,
    # closure fragment analysis, and statement compile all see the
    # desugared shape. Synthetic defs inject as ordinary nested defs, so
    # every downstream mechanism (capture analysis, factory emission)
    # applies unchanged.
    try:
        _hoist_genexps(func)
    except _Unsupported:
        pass  # hoist failure leaves the genexp for conservative refusal
    comp = _Compiler(encoding, mask_rng)
    comp.module_binds = frozenset(module_binds)
    comp._module_globals_capture = module_globals_capture
    comp._func_tree = func
    params = list(extra_leading) + [a.arg for a in list(func.args.posonlyargs) + list(func.args.args)]
    # extended parameter forms: emitted dispatchers are real Python
    # functions, so *args/**kwargs/kwonly are correct BY CONSTRUCTION —
    # the runtime binds them exactly as CPython would. They enter the
    # binding list after the positional params.
    # Line audit LA-192: virtualized signatures dropped every annotation —
    # __annotations__ came back empty, breaking typing frameworks, runtime
    # annotation consumers, and decorator introspection on exactly the
    # public API surface virtualization is meant to preserve. Annotations
    # ride sig_extra as a 4th element: {param: text} plus the return text,
    # unparsed at compile time so the emitted def line re-evaluates them in
    # the same module namespace exactly as the original did.
    _ann = {}
    for _a in (list(func.args.posonlyargs) + list(func.args.args)
               + list(func.args.kwonlyargs)):
        if _a.annotation is not None:
            _ann[_a.arg] = ast.unparse(_a.annotation)
    if func.args.vararg is not None and func.args.vararg.annotation is not None:
        _ann[func.args.vararg.arg] = ast.unparse(func.args.vararg.annotation)
    if func.args.kwarg is not None and func.args.kwarg.annotation is not None:
        _ann[func.args.kwarg.arg] = ast.unparse(func.args.kwarg.annotation)
    _ret_ann = ast.unparse(func.returns) if func.returns is not None else None
    sig_extra = (
        func.args.vararg.arg if func.args.vararg else None,
        [(a.arg, (ast.unparse(d) if d is not None else None))
         for a, d in zip(func.args.kwonlyargs, func.args.kw_defaults)],
        func.args.kwarg.arg if func.args.kwarg else None,
        (_ann, _ret_ann),
    )
    bind_extra = (([sig_extra[0]] if sig_extra[0] else [])
                  + [n for n, _ in sig_extra[1]]
                  + ([sig_extra[2]] if sig_extra[2] else []))
    # function-local names: params + every Store/Del target + for-targets.
    # Anything else that loads is a global/builtin candidate.
    _locals = set(params)
    for _n in ast.walk(func):
        if isinstance(_n, ast.Name) and isinstance(_n.ctx, (ast.Store, ast.Del)):
            _locals.add(_n.id)
        # binding forms that carry no Name(Store) node in the AST:
        # import aliases bind the top package or the as-name; exception
        # handlers bind the `as` target.
        if isinstance(_n, ast.Import):
            for _a in _n.names:
                _locals.add(_a.asname or _a.name.split(".")[0])
        if isinstance(_n, ast.ImportFrom):
            for _a in _n.names:
                if _a.name != "*":
                    _locals.add(_a.asname or _a.name)
        if isinstance(_n, ast.ExceptHandler) and _n.name:
            _locals.add(_n.name)
        if isinstance(_n, ast.FunctionDef) and _n is not func:
            _locals.add(_n.name)
        if isinstance(_n, ast.ClassDef):
            # class statements bind their name in the enclosing scope —
            # the construction STOREs into this slot exactly as a def does.
            _locals.add(_n.name)
        if isinstance(_n, ast.For):
            _parts = _for_range_parts(_n)
            if _parts is not None:
                _locals.add(_parts[0])
            elif isinstance(_n.target, ast.Name):
                _locals.add(_n.target.id)
    # mutable: desugaring passes (with-statements, multi-target assign)
    # register compile-time temp names into this set during compilation.
    # freshly constructed per compile — no shared state to defend.
    # global-declared names bind the MODULE namespace, not slots — the
    # emitted dispatcher is a module-level function in the same namespace,
    # so writes through globals() are observably exact. They are excluded
    # from the slot space entirely: loads resolve through the natural
    # non-local path (LOAD_GLOBAL), stores route through STORE_GLOBAL.
    comp._global_names = set()
    for _gn in ast.walk(func):
        if isinstance(_gn, ast.Global):
            comp._global_names.update(_gn.names)
    # nonlocal cell routing: a name is cell-shared in this frame iff a
    # DIRECT nested def declares it nonlocal — the declaration resolves
    # to this frame's binding (transitive cases resolve at intermediate
    # frames in the recursion). The frame's own nonlocal declarations
    # (when it is itself nested) mark its capture params as cells — those
    # arrive as shared cell objects and must NOT be recreated here.
    comp._cell_names = set()
    comp._own_nonlocal = set()
    for _st in ast.walk(func):
        if isinstance(_st, ast.Nonlocal):
            comp._own_nonlocal.update(_st.names)
    # the scan must mirror _nested_fragment's discovery EXACTLY: frame-
    # scoped nodes pruned of nested interiors, with direct methods of
    # class bodies included — methods capture enclosing-function locals
    # exactly as sibling nested defs do, and a scan that misses them
    # diverges the cell routing from the fragment compile (measured:
    # evaluation-order pin compile errors, 2026-12-04).
    _scan_direct = []
    for _fn in _frame_scoped_nodes(func):
        if isinstance(_fn, ast.FunctionDef) and _fn is not func:
            _scan_direct.append(_fn)
        elif isinstance(_fn, ast.ClassDef):
            for _st2 in _fn.body:
                if isinstance(_st2, ast.FunctionDef):
                    _scan_direct.append(_st2)
    for _st in _scan_direct:
        for _inner in ast.walk(_st):
            if isinstance(_inner, ast.Nonlocal):
                comp._cell_names.update(_inner.names)
        # universal capture cells (2026-12-04): every captured name routes
        # through the shared cell, not a copy — exact under rebinding,
        # loop stores, post-def stores, and construction-order variance
        # because it IS the semantics CPython implements. Copy captures
        # were an optimization exact only under the dominance rules; the
        # cell machinery makes them unnecessary everywhere.
        # only names actually BOUND in this frame may cell-route here:
        # a captured name that resolves to module globals or an outer
        # scope must not create a shadowing [missing] cell in this frame —
        # pass-through captures arrive as cell objects through cell_caps
        # propagation and need no local creation.
        comp._cell_names.update(n for n in _capture_needs(_st) if n in _locals)
    # lambda captures cell-route identically: the capture load passes the
    # cell object at closure construction, so loop rebinding, post-lambda
    # stores, and construction ordering are all exact by sharing. Frame-
    # scoped discovery mirrors the compile loop — lambdas nested inside
    # nested defs belong to the inner frame's scan, not this one.
    for _ln in ast.walk(func):
        if not isinstance(_ln, ast.Lambda):
            continue
        if any(_ln is not _nd2 and _in_tree(_nd2, _ln)
               for _nd2 in _scan_direct):
            continue
        for _n2 in _lambda_captures_free(_ln):
            if _n2 in _locals:
                comp._cell_names.add(_n2)
    # cell names that are capture params arrive as cells — exclude from
    # creation set; locals get a fresh cell at frame entry.
    comp._cell_create = comp._cell_names - set(extra_leading)
    comp._cell_names |= comp._own_nonlocal & set(extra_leading)
    # cell-shared captures arrive as cell objects regardless of whether
    # this frame itself declares them nonlocal — read-only captures of a
    # cell-shared name must indirect exactly like writes.
    comp._cell_names |= set(cell_caps)
    comp.local_names = set((_locals | set(bind_extra)
                            | set(frame_names)) - comp._global_names)
    for p in params + bind_extra:
        comp.slot(p)
    for _fn2 in frame_names:
        # prologue-initialised frame names (`__class__` from the zero-arg
        # super rewrite): allocate the slot eagerly so the emitted init
        # line can address it even when no payload load compiled first.
        comp.slot(_fn2)
    # closure conversion: analyze nested defs, compile each inner unit
    # recursively with captures as leading positional params.
    comp._nested_map = {}
    comp._lambda_map = {}
    nested_units = []
    lambda_units = []
    if True:  # recursive fragments: each frame analyzed against itself
        for _nd, _caps in _nested_fragment(func, capture_params=extra_leading):
            _ix = len(nested_units)
            comp._nested_map[_nd.name] = (_ix, _caps)
            nested_units.append((_nd, _caps))
        _nested_ids = {id(_nd) for _nd, _ in nested_units}
        for _ln in ast.walk(func):
            if isinstance(_ln, ast.Lambda):
                # lambdas inside nested units compile with those units
                if any(_ln is not _nd and _in_tree(_nd, _ln) for _nd, _c in nested_units):
                    continue
                _caps = _lambda_captures(_ln, func)
                _ix = len(nested_units) + len(lambda_units)
                comp._lambda_map[id(_ln)] = (_ix, _caps)
                lambda_units.append((_ln, _caps))
    # parameter names that are cell-shared must initialize their cell
    # with the ARGUMENT value, not the missing sentinel: the dispatcher
    # binds params into slots before the prologue runs, so the sequence
    # load-param-then-create-then-store moves the value into the cell.
    # (Nonlocal writes targeting a parameter diverged without this —
    # reads saw the raw sentinel object, measured 2026-12-04.)
    _param_names = set()
    for _a in (func.args.posonlyargs + func.args.args + func.args.kwonlyargs):
        _param_names.add(_a.arg)
    if func.args.vararg:
        _param_names.add(func.args.vararg.arg)
    if func.args.kwarg:
        _param_names.add(func.args.kwarg.arg)
    for _cn in sorted(comp._cell_create):
        if _cn in comp._global_names:
            raise _Unsupported("nonlocal-global name collision")
        if _cn in _param_names:
            comp.emit("LOAD", comp.slot(_cn))
            comp.emit("MAKE_CELL", comp.slot(_cn))
            comp.emit("STORE_CELL", comp.slot(_cn))
        else:
            comp.emit("MAKE_CELL", comp.slot(_cn))
    for stmt in func.body:
        if (isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant)
                and isinstance(stmt.value.value, str) and stmt is func.body[0]):
            continue  # docstring: preserved on wrapper, not compiled
        if isinstance(stmt, ast.Nonlocal):
            continue  # routing established at compile time — runtime no-op
        comp.compile_stmt(stmt)
    comp.emit("CONST", None)
    comp.emit("RETURN")
    defaults = [ast.unparse(d) for d in func.args.defaults]
    n_posonly = len(func.args.posonlyargs)
    # extended binding/rendering contract: params passed to emitters is
    # the positional list for signature rendering; bind_extra rides in
    # sig_extra and emitters append those bindings after positional.
    nested_out = []
    for _nd, _caps in nested_units:
        nested_out.append((_nd.name, _caps) + tuple(compile_function(
            _nd, encoding, mask_rng, module_binds, extra_leading=_caps,
            cell_caps=tuple(c for c in _caps if c in comp._cell_names),
            module_globals_capture=module_globals_capture)))
    for _ln, _caps in lambda_units:
        _syn = ast.FunctionDef(
            name="_lam", args=_ln.args,
            body=[ast.Return(value=_ln.body)],
            decorator_list=[])
        nested_out.append(("_lam", _caps) + tuple(compile_function(
            _syn, encoding, mask_rng, module_binds, extra_leading=_caps,
            cell_caps=tuple(c for c in _caps if c in comp._cell_names),
            module_globals_capture=module_globals_capture)))
    return comp.slots, comp.code, params, defaults, n_posonly, sig_extra, nested_out


# ---------------------------------------------------------------------------
# Emitters
# ---------------------------------------------------------------------------

# Consumers proven to iterate their argument exactly once to exhaustion.
# any/all short-circuit; dict consumes pairs but partial-consumption is
# impossible for it too — dict is excluded anyway because pair-shape
# errors interact with conversion order in ways not worth analysing.
_STRICT_CONSUMERS = frozenset((
    'bytes', 'bytearray', 'list', 'tuple', 'set', 'frozenset',
    'sum', 'min', 'max', 'sorted',
))


def _encoding(seed, family):
    """Per-build opcode-number permutation. Deterministic (sha256 seed)."""
    import hashlib
    key = hashlib.sha256(("%s:%s" % (seed, family)).encode()).digest()
    nums = list(range(len(OPS)))
    rng = random.Random(int.from_bytes(key[:8], "little"))
    rng.shuffle(nums)
    return {op: nums[i] for i, op in enumerate(OPS)}


def _code_table(code):
    """Render code as a Python literal tuple ((opnum, arg), ...)."""
    parts = []
    for num, arg in code:
        parts.append("(%d, %r)" % (num, arg))
    return "(%s,)" % ", ".join(parts)


def _slot_name_table(slots):
    """Slot-indexed variable-name tuple for accurate unbound-local errors."""
    out = ["<slot>"] * len(slots)
    for name, index in slots.items():
        out[index] = str(name)
    return tuple(out)


def _signature(params, defaults, n_posonly, sig_extra=None):
    """Rebuild the exact def-line signature (names + defaults + /)."""
    out = list(params)
    if defaults:
        first_default = len(params) - len(defaults)
        for i, d in enumerate(defaults):
            out[first_default + i] += "=" + d
    # "/" is a marker, not a parameter. Insert it only after defaults have
    # been attached by parameter index; the previous split-then-count method
    # treated the marker as a parameter and produced `/=10` for pos-only
    # defaults, so those functions silently stayed unvirtualized.
    if n_posonly:
        out.insert(n_posonly, "/")
    if sig_extra is not None:
        if len(sig_extra) == 4:
            vararg, kwonly, kwarg, ann = sig_extra
            ann_map, _ret = ann
        else:
            vararg, kwonly, kwarg = sig_extra
            ann_map, _ret = {}, None
        if ann_map:
            out = [_annotate_param(p, ann_map) for p in out]
        if vararg:
            out.append("*" + _annotate_param(vararg, ann_map))
        elif kwonly:
            out.append("*")
        for name, dflt in kwonly:
            out.append(_annotate_param(name, ann_map) + ("=" + dflt if dflt is not None else ""))
        if kwarg:
            out.append("**" + _annotate_param(kwarg, ann_map))
    return ", ".join(out)


def _ret_suffix(sig_extra):
    """`-> annotation` def-line suffix from sig_extra, or empty."""
    if sig_extra is not None and len(sig_extra) == 4:
        _ann, ret = sig_extra[3]
        if ret:
            return "->%s" % ret
    return ""


def _annotate_param(spelling, ann_map):
    """Attach `: annotation` to a parameter spelling, before any default."""
    if not ann_map:
        return spelling
    if "=" in spelling:
        name, rest = spelling.split("=", 1)
        bare = name.strip()
        if bare in ann_map:
            return "%s: %s=%s" % (bare, ann_map[bare], rest)
        return spelling
    bare = spelling.strip().lstrip("*/")
    if bare in ann_map:
        prefix = spelling[:len(spelling) - len(spelling.lstrip("*/"))]
        return "%s%s: %s" % (prefix, bare, ann_map[bare])
    return spelling


def _match_unpack_text(source):
    """Match CPython 3.14's unpack error wording.

    3.14 added the count -- "too many values to unpack (expected 2, got
    3)" -- so a snippet generated on 3.14 with the 3.13 text made the VM
    and native runs disagree on the message (only the message).  The
    snippet is generated per build and runs on the same interpreter, so
    emit that interpreter's wording.
    """
    if sys.version_info >= (3, 14):
        source = source.replace(
            "raise ValueError('too many values to unpack (expected %d)' % _m)",
            "raise ValueError('too many values to unpack (expected %d, got %d)' % (_m, _l))",
        )
        source = source.replace(
            "raise ValueError('too many values to unpack (expected %d)' % _n)",
            "raise ValueError('too many values to unpack (expected %d, got %d)' % (_n, _l))",
        )
    return source


def _emit_nested_block(nested_out, encoding, seed, family):
    """Emit inner dispatchers + capture factories as nested defs inside the
    outer dispatcher. Correct by construction: real Python closures bind the
    write-once capture copies; the factory rebuilds them per payload def-
    statement execution. Returns (block_text, factory_names)."""
    if not nested_out:
        return "", []
    defs = []
    facs = []
    import re as _re
    for ix, unit in enumerate(nested_out):
        name, caps, slots, code, params, defaults, n_posonly, sig_extra, _deep = unit
        impl = "_vmd_%d" % ix
        emitter = emit_vm_b if family == "b" else emit_vm_a
        # generator detection from the compiled opcodes themselves — the
        # truthful signal. Hoisted genexp synthetic defs compile to YIELD-
        # containing units; without this the emitter produced non-generator
        # dispatchers hitting bad-opcode at runtime.
        unit_ops = {e[0] for e in code if isinstance(e, tuple)}
        unit_has_yield = (encoding.get("YIELD") in unit_ops
                          or encoding.get("YIELD_FROM") in unit_ops)
        inner_src = emitter(impl, params, defaults, n_posonly, slots, code,
                            encoding, "%s:n%d" % (seed, ix), None, sig_extra,
                            has_yield=unit_has_yield)
        if _deep:
            # recursive nesting: the unit's own nested defs splice into its
            # dispatcher source through the same two anchors the top level
            # uses (_vmfacs placeholder + _stack init). Indentation composes
            # because the recursive block comes back body-indented and the
            # whole assembly is uniformly re-indented on embedding.
            _sblk, _sfacs = _emit_nested_block(_deep, encoding,
                                               "%s:n%d" % (seed, ix), family)
            _initline = "    _vmfacs = (%s%s)" % (
                ",".join(_sfacs), "," if len(_sfacs) == 1 else "")
            inner_src = _re.sub(r"    _vmfacs\s*=\s*\(\)", _initline,
                                inner_src, count=1)
            inner_src = _re.sub(r"(?m)^    _stack\s*=\s*\[\]",
                                lambda _m: _sblk + "\n    _stack = []",
                                inner_src, count=1)
        defs.append(inner_src)
        fac = "_vmf_%d" % ix
        facs.append(fac)
        defs.append(
            "def %s(*__caps):\n"
            "    def _f(*a, **k):\n"
            "        return %s(*__caps, *a, **k)\n"
            "    return _f" % (fac, impl))
    text = "\n".join(defs)
    return "\n".join("    " + ln if ln.strip() else ln for ln in text.split("\n")), facs


def emit_vm_a(func_name, params, defaults, n_posonly, slots, code,
              encoding, seed, doc=None, sig_extra=None, has_yield=False,
              prologue_names=()):
    """VM-A: switch/table dispatcher (if/elif opcode chain).

    Elif-branch order shuffled per seed (handler-layout diversification).
    """
    rng = random.Random(int.from_bytes(
        __import__("hashlib").sha256(
            ("%s:vm-a-order" % seed).encode()).digest()[:8], "little"))
    nslots = len(slots)
    bind_params = list(params)
    if sig_extra is not None:
        if sig_extra[0]:
            bind_params.append(sig_extra[0])
        bind_params.extend(n for n, _ in sig_extra[1])
        if sig_extra[2]:
            bind_params.append(sig_extra[2])
    inits = "\n".join(
        ["    _slots[%d] = %s" % (slots[p], p) for p in bind_params if p in slots]
        # prologue-initialised frame names (the zero-arg super `__class__`
        # cell): a free reference here is what makes the compiler create
        # the closure cell in class bodies — exact by construction.
        + ["    _slots[%d] = %s" % (slots[pn], pn)
           for pn in prologue_names if pn in slots])
    branches = [
        ("ADD", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a+_b)"),
        ("SUB", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a-_b)"),
        ("MUL", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a*_b)"),
        ("DIV", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a/_b)"),
        ("MOD", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a%_b)"),
        ("POW", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a**_b)"),
        ("BAND", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a&_b)"),
        ("BOR", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a|_b)"),
        ("BXOR", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a^_b)"),
        ("LSH", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a<<_b)"),
        ("RSH", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a>>_b)"),
        ("FDIV", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a//_b)"),
        ("INV", "_stack.append(~_stack.pop())"),
        ("POS", "_stack.append(+_stack.pop())"),
        ("IN", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a in _b)"),
        ("NOTIN", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a not in _b)"),
        ("BUILD_DICT", "_m=_code[_pc][1];_kvs=[_stack.pop() for _ in range(2*_m)][::-1];_stack.append(dict(zip(_kvs[0::2],_kvs[1::2])))"),
        ("BUILD_SET", "_m=_code[_pc][1];_es=[_stack.pop() for _ in range(_m)][::-1];_stack.append(set(_es))"),
        ("IADD", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.iadd(_a,_b))"),
        ("ISUB", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.isub(_a,_b))"),
        ("IMUL", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.imul(_a,_b))"),
        ("IDIV", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.itruediv(_a,_b))"),
        ("IMOD", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.imod(_a,_b))"),
        ("IPOW", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.ipow(_a,_b))"),
        ("IBAND", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.iand(_a,_b))"),
        ("IBOR", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.ior(_a,_b))"),
        ("IBXOR", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.ixor(_a,_b))"),
        ("ILSH", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.ilshift(_a,_b))"),
        ("IRSH", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.irshift(_a,_b))"),
        ("IFDIV", "_b=_stack.pop();_a=_stack.pop();_stack.append(_nx_vmop.ifloordiv(_a,_b))"),
        ("NEG", "_stack.append(-_stack.pop())"),
        ("NOT", "_stack.append(not _stack.pop())"),
        ("EQ", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a==_b)"),
        ("NE", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a!=_b)"),
        ("LT", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a<_b)"),
        ("LE", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a<=_b)"),
        ("GT", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a>_b)"),
        ("GE", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a>=_b)"),
        ("IS", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a is _b)"),
        ("ISNOT", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a is not _b)"),
        ("AND", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a and _b)"),
        ("OR", "_b=_stack.pop();_a=_stack.pop();_stack.append(_a or _b)"),
    ]
    rng.shuffle(branches)
    shuffled = ["        elif _op == %d: %s; _pc+=1" % (encoding[op], stmt)
                for op, stmt in branches]
    body = "\n".join([
        "        if _op == %d: _t=_code[_pc][1];_stack.append(_t[0]^_t[1] if type(_t) is tuple and len(_t)==2 and type(_t[0]) is int and type(_t[1]) is int else _t);_pc+=1  # CONST" % encoding["CONST"],
        "        elif _op == %d:" % encoding["LOAD"],
        "            _v=_slots[_code[_pc][1]]",
        "            if _v is _missing: raise UnboundLocalError(_unbound(_slotnames[_code[_pc][1]]))",
        "            _stack.append(_v); _pc+=1",
        "        elif _op == %d: _slots[_code[_pc][1]]=_stack.pop(); _pc+=1  # STORE" % encoding["STORE"],
        "        elif _op == %d:\n"
        "            _di=_code[_pc][1]\n"
        "            if _slots[_di] is _missing: raise UnboundLocalError(_unbound(_slotnames[_di]))\n"
        "            _slots[_di]=_missing\n"
        "            _pc+=1\n" % encoding["DEL"],
        "        elif _op == %d:\n"
        "            _dk=_stack.pop();_do=_stack.pop()\n"
        "            del _do[_dk]\n"
        "            _pc+=1\n" % encoding["DEL_SUBSCR"],
        "        elif _op == %d: _slots[_code[_pc][1]]=[]; _pc+=1  # MAKE_CELL" % encoding["MAKE_CELL"],
        "        elif _op == %d:\n"
        "            _c=_slots[_code[_pc][1]]\n"
        "            if not _c: raise UnboundLocalError(_unbound(_slotnames[_code[_pc][1]]))\n"
        "            _stack.append(_c[0]); _pc+=1\n" % encoding["LOAD_CELL"],
        "        elif _op == %d: _slots[_code[_pc][1]][:]=[_stack.pop()]; _pc+=1  # STORE_CELL" % encoding["STORE_CELL"],
        "        elif _op == %d:\n"
        "            if not _slots[_code[_pc][1]]: raise UnboundLocalError(_unbound(_slotnames[_code[_pc][1]]))\n"
        "            _slots[_code[_pc][1]][:]=[]; _pc+=1\n" % encoding["DEL_CELL"],
    ] + shuffled + [
        "        elif _op == %d: _pc=_code[_pc][1]  # JMP" % encoding["JMP"],
        "        elif _op == %d: _c=_stack.pop();_pc=_code[_pc][1] if not _c else _pc+1  # JMP_FALSE" % encoding["JMP_FALSE"],
        "        elif _op == %d: pass  # POP" % encoding["POP"],
        "        elif _op == %d: _ret=_stack.pop();_pc=_n  # RETURN" % encoding["RETURN"],
        "        elif _op == %d: _ix=_code[_pc][1];_stack.append(_vmfacs[_ix](*_stack.pop()));_pc+=1  # MAKE_CLOSURE" % encoding["MAKE_CLOSURE"],
    ] + ([
        # present only when the payload yields: the native yield makes the
        # emitted def a real generator — suspension/send/close correct by
        # construction. The sent value is pushed back onto the VM stack.
        "        elif _op == %d: _stack.append((yield _stack.pop())); _pc+=1  # YIELD" % encoding["YIELD"],
        "        elif _op == %d: _stack.append((yield from _stack.pop())); _pc+=1  # YIELD_FROM" % encoding["YIELD_FROM"],
    ] if has_yield else []) + [
        "        elif _op == %d: _s=_stack.pop();_e=_stack.pop();_t=_stack.pop();_stack.append(iter(range(_t,_e,_s)));_pc+=1  # RANGE" % encoding["RANGE"],
        "        elif _op == %d:" % encoding["ITER_NEXT"],
        "            _it=_stack[-1]",
        "            try: _v=next(_it);_stack.append(_v);_pc+=1",
        "            except StopIteration: _stack.pop();_pc=_code[_pc][1]",
        "        elif _op == %d: _m=_code[_pc][1];_vs=[_stack.pop() for _ in range(_m)];_vs.reverse();_stack.append(tuple(_vs));_pc+=1  # BUILD_TUPLE" % encoding["BUILD_TUPLE"],
        "        elif _op == %d:" % encoding["UNPACK"],
        "            _m=_code[_pc][1];_t=tuple(_stack.pop());_l=len(_t)",
        "            if _l>_m: raise ValueError('too many values to unpack (expected %d)' % _m)",
        "            if _l<_m: raise ValueError('not enough values to unpack (expected %d, got %d)' % (_m, _l))",
        "            _stack.extend(_t);_pc+=1",
        "        elif _op == %d: _m=_code[_pc][1];_vs=[_stack.pop() for _ in range(_m)];_vs.reverse();_stack.append(list(_vs));_pc+=1  # BUILD_LIST" % encoding["BUILD_LIST"],
        "        elif _op == %d:\n"
        "            _nm=_code[_pc][1][1]\n"
        "            _g=globals()\n"
        "            if _nm in _g: _stack.append(_g[_nm])\n"
        "            else:\n"
        "                try: _stack.append(getattr(__import__('builtins'),_nm))\n"
        "                except AttributeError: raise NameError('name %%r is not defined' %% _nm)\n"
        "            _pc+=1" % encoding["LOAD_GLOBAL"],
        "        elif _op == %d:\n"
        "            _nm=_code[_pc][1][1]\n"
        "            _v=_stack.pop()\n"
        "            globals()[_nm]=_v\n"
        "            _pc+=1" % encoding["STORE_GLOBAL"],
        "        elif _op == %d:\n"
        "            _nm=_code[_pc][1][1]\n"
        "            _g=globals()\n"
        "            if _nm in _g: del _g[_nm]\n"
        "            else: raise NameError('name %%r is not defined' %% _nm)\n"
        "            _pc+=1" % encoding["DEL_GLOBAL"],
        "        elif _op == %d: _o=_stack.pop();_stack.append(getattr(_o,_code[_pc][1][1]));_pc+=1  # LOAD_ATTR" % encoding["LOAD_ATTR"],
        "        elif _op == %d: _o=_stack.pop();_v=_stack.pop();setattr(_o,_code[_pc][1][1],_v);_pc+=1  # STORE_ATTR" % encoding["STORE_ATTR"],
        "        elif _op == %d: _i=_stack.pop();_o=_stack.pop();_stack.append(_o[_i]);_pc+=1  # LOAD_SUBSCR" % encoding["LOAD_SUBSCR"],
        "        elif _op == %d: _i=_stack.pop();_o=_stack.pop();_v=_stack.pop();_o[_i]=_v;_pc+=1  # STORE_SUBSCR" % encoding["STORE_SUBSCR"],
        "        elif _op == %d:\n"
        "            _m=_code[_pc][1]\n"
        "            _as=[_stack.pop() for _ in range(_m)];_as.reverse()\n"
        "            _f=_stack.pop()\n"
        "            _stack.append(_f(*_as));_pc+=1  # CALL" % encoding["CALL"],
        "        elif _op == %d:\n"
        "            _m,_fl=_code[_pc][1]\n"
        "            _ps=[_stack.pop() for _ in range(_m)];_ps.reverse()\n"
        "            _r=[]\n"
        "            for _pi in range(_m):\n"
        "                if _fl[_pi]: _r.extend(_ps[_pi])\n"
        "                else: _r.append(_ps[_pi])\n"
        "            _stack.append(list(_r));_pc+=1  # BUILD_LIST_EX" % encoding["BUILD_LIST_EX"],
        "        elif _op == %d:\n"
        "            _m,_fl=_code[_pc][1]\n"
        "            _ps=[_stack.pop() for _ in range(_m)];_ps.reverse()\n"
        "            _r=[]\n"
        "            for _pi in range(_m):\n"
        "                if _fl[_pi]: _r.extend(_ps[_pi])\n"
        "                else: _r.append(_ps[_pi])\n"
        "            _stack.append(tuple(_r));_pc+=1  # BUILD_TUPLE_EX" % encoding["BUILD_TUPLE_EX"],
        "        elif _op == %d:\n"
        "            _m,_fl=_code[_pc][1]\n"
        "            _ps=[_stack.pop() for _ in range(_m)];_ps.reverse()\n"
        "            _r={}\n"
        "            for _pi in range(_m):\n"
        "                if _fl[_pi]:\n"
        "                    _mm=_ps[_pi]\n"
        "                    if not hasattr(_mm,'keys'): raise TypeError(\"\'\"+type(_mm).__name__+\"\' object is not a mapping\")\n"
        "                    for _dk in _mm.keys():\n"
        "                        _r[_dk]=_mm[_dk]\n"
        "                else:\n"
        "                    _rk,_rvv=_ps[_pi]\n"
        "                    _r[_rk]=_rvv\n"
        "            _stack.append(_r);_pc+=1  # BUILD_DICT_EX" % encoding["BUILD_DICT_EX"],
        "        elif _op == %d:\n"
        "            _m,_fl=_code[_pc][1]\n"
        "            _ps=[_stack.pop() for _ in range(_m)];_ps.reverse()\n"
        "            _r=[]\n"
        "            for _pi in range(_m):\n"
        "                if _fl[_pi]: _r.extend(_ps[_pi])\n"
        "                else: _r.append(_ps[_pi])\n"
        "            _stack.append(set(_r));_pc+=1  # BUILD_SET_EX" % encoding["BUILD_SET_EX"],
        "        elif _op == %d:\n"
        "            _np,_sf,_kn=_code[_pc][1]\n"
        "            _kws=_kwmerge(_kn,_np,_stack)\n"
        "            _pc2=_np\n"
        "            _pcs=[_stack.pop() for _ in range(_pc2)];_pcs.reverse()\n"
        "            _f=_stack.pop()\n"
        "            _as=[]\n"
        "            for _pi in range(_pc2):\n"
        "                if _sf[_pi]: _as.extend(_pcs[_pi])\n"
        "                else: _as.append(_pcs[_pi])\n"
        "            _stack.append(_f(*_as,**_kws));_pc+=1  # CALL_EX" % encoding["CALL_EX"],
        "        elif _op == %d: _hs.append((_code[_pc][1],len(_stack)));_pc+=1  # PUSH_H" % encoding["PUSH_H"],
        "        elif _op == %d: _stack.append(iter(_stack.pop()));_pc+=1  # ITER" % encoding["ITER"],
        "        elif _op == %d: _st=_stack.pop();_up=_stack.pop();_lo=_stack.pop();_stack.append(slice(_lo,_up,_st));_pc+=1  # BUILD_SLICE" % encoding["BUILD_SLICE"],
        "        elif _op == %d: _sp=_stack.pop();_v=_stack.pop();_cv=_code[_pc][1];_v=(str(_v) if _cv==115 else (repr(_v) if _cv==114 else (ascii(_v) if _cv==97 else _v)));_stack.append(format(_v,_sp));_pc+=1  # FORMAT" % encoding["FORMAT"],
        "        elif _op == %d: _hs.pop();_pc+=1  # POP_H" % encoding["POP_H"],
        "        elif _op == %d: _t=_stack.pop();_stack.append(isinstance(_stack[-1],_t));_pc+=1  # MATCH_EXC" % encoding["MATCH_EXC"],
        "        elif _op == %d: raise _stack.pop()  # RERAISE" % encoding["RERAISE"],
        "        elif _op == %d: raise _stack.pop()  # RAISE" % encoding["RAISE"],
        "        else: raise RuntimeError('bad opcode')",
    ])
    # POP must drop: fix the placeholder above into a real pop.
    body = body.replace(
        "elif _op == %d: pass  # POP" % encoding["POP"],
        "elif _op == %d: _stack.pop();_pc+=1  # POP" % encoding["POP"])
    # exception interception: the whole dispatch chain runs inside a
    # try; any Python exception (zero-div, nested CALL propagation,
    # explicit RAISE) redirects to the innermost VM handler region with
    # the exception object pushed on the operand stack. Uniform +4 shift
    # of the chain preserves its internal relative indentation exactly.
    _shifted = "\n".join(
        ("    " + _ln) if _ln.strip() else _ln for _ln in body.split("\n"))
    body = (
        "        try:\n" + _shifted + "\n"
        "        except BaseException:\n"  # BaseException: GeneratorExit/SystemExit/KeyboardInterrupt must route into VM finally handlers — real Python runs finally for them
        "            _exc=_nx_sys.exc_info()[1]\n"  # pre-imported: __import__ fails during interpreter teardown when generators finalize
        "            if _hs:\n"
        "                _pc,_d=_hs.pop()\n"
        "                _stack[:]=_stack[:_d]\n"
        "                _stack.append(_exc)\n"
        "            else:\n"
        "                raise"
    )
    doc_line = '    """%s"""\n' % doc.replace('"""', '"') if doc else ""
    _vm_src = (
        "def %s(%s)%s:\n%s"
        "    import sys as _nx_sys\n"
        "    import operator as _nx_vmop\n"
        "    def _unbound(_name):\n"
        "        if _nx_sys.version_info >= (3, 11):\n"
        "            return f\"cannot access local variable {_name!r} where it is not associated with a value\"\n"
        "        return f\"local variable {_name!r} referenced before assignment\"\n"
        "    def _kwfn(_f):\n"
        "        _qn=getattr(_f,'__qualname__',None) or getattr(_f,'__name__',None)\n"
        "        if _qn is None:\n"
        "            return type(_f).__name__\n"
        "        _mod=getattr(_f,'__module__',None)\n"
        "        if _mod and _mod!='builtins':\n"
        "            return _mod+'.'+_qn\n"
        "        return _qn\n"
        "    def _kwmerge(_kn,_np,_st2):\n"
        "        _cnt=len(_kn)\n"
        "        _f=_st2[-(1+_np+_cnt)]\n"
        "        _kws={}\n"
        "        _vals=[_st2.pop() for _x in range(_cnt)]\n"
        "        _vals.reverse()\n"
        "        for _nm,_kv in zip(_kn,_vals):\n"
        "            if _nm is None:\n"
        "                if not hasattr(_kv,'keys'):\n"
        "                    raise TypeError('%%s() argument after ** must be a mapping, not %%s'%%(_kwfn(_f),type(_kv).__name__))\n"
        "                for _dk in _kv.keys():\n"
        "                    if not isinstance(_dk,str):\n"
        "                        raise TypeError('keywords must be strings')\n"
        "                    if _dk in _kws:\n"
        "                        raise TypeError(\"%%s() got multiple values for keyword argument '%%s'\"%%(_kwfn(_f),_dk))\n"
        "                    _kws[_dk]=_kv[_dk]\n"
        "            else:\n"
        "                if _nm in _kws:\n"
        "                    raise TypeError(\"%%s() got multiple values for keyword argument '%%s'\"%%(_kwfn(_f),_nm))\n"
        "                _kws[_nm]=_kv\n"
        "        return _kws\n"
        "    _missing=object()\n"
        "    _slotnames=%r\n"
        "    _slots=[_missing]*%d\n%s\n"
        "    _stack=[]\n    _hs=[]\n    _exc=None\n    _vmfacs=()\n    _code=%s\n    _n=len(_code)\n    _pc=0\n    _ret=None\n"
        "    while _pc<_n:\n        _op=_code[_pc][0]\n%s\n    return _ret\n"
    ) % (func_name, _signature(params, defaults, n_posonly, sig_extra),
         _ret_suffix(sig_extra), doc_line,
         _slot_name_table(slots), nslots, inits, _code_table(code), body)
    return _match_unpack_text(_vm_src)


def _gen_loop_b(encoding):
    """VM-B dispatch-loop body for generator payloads: yield ops execute
    inline in the dispatcher frame (never in a closure — a yield inside a
    closure would make the closure, not the dispatcher, the generator),
    everything else stays threaded through the handler table."""
    return (
        "        try:\n"
        "            if _op == %d: _st[1].append((yield _st[1].pop())); _st[3]+=1\n"
        "            elif _op == %d: _st[1].append((yield from _st[1].pop())); _st[3]+=1\n"
        "            else:\n"
        "                _h=_handlers.get(_op)\n"
        "                if _h is None: raise RuntimeError('bad opcode')\n"
        "                _st[3]=_h(_st)\n"
    ) % (encoding["YIELD"], encoding["YIELD_FROM"])


def emit_vm_b(func_name, params, defaults, n_posonly, slots, code,
              encoding, seed, doc=None, sig_extra=None, has_yield=False,
              prologue_names=()):
    """VM-B: threaded/indirect dispatcher (handler table + shared workers).

    Handlers are closures invoked as handlers[op](st); definition and
    table order shuffled per seed. All six comparisons (+IS/ISNOT) route
    through ONE parametrized worker (vs VM-A inline branches): genuinely
    different handler layout, identical semantics.
    """
    import hashlib as _hl
    rng = random.Random(int.from_bytes(
        _hl.sha256(("%s:vm-b-order" % seed).encode()).digest()[:8], "little"))
    nslots = len(slots)
    bind_params = list(params)
    if sig_extra is not None:
        if sig_extra[0]:
            bind_params.append(sig_extra[0])
        bind_params.extend(n for n, _ in sig_extra[1])
        if sig_extra[2]:
            bind_params.append(sig_extra[2])
    inits = "\n".join(
        ["    _slots[%d] = %s" % (slots[p], p) for p in bind_params if p in slots]
        # prologue-initialised frame names (the zero-arg super `__class__`
        # cell): a free reference here is what makes the compiler create
        # the closure cell in class bodies — exact by construction.
        + ["    _slots[%d] = %s" % (slots[pn], pn)
           for pn in prologue_names if pn in slots])
    defs = [
        "    def _h_const(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _t=_c[_p][1]\n"
        "        _k.append(_t[0]^_t[1] if type(_t) is tuple and len(_t)==2 and type(_t[0]) is int and type(_t[1]) is int else _t)\n        return _p+1",
        "    def _h_load(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _v=_s[_c[_p][1]]\n"
        "        if _v is _missing: raise UnboundLocalError(_unbound(_slotnames[_c[_p][1]]))\n"
        "        _k.append(_v)\n        return _p+1",
        "    def _h_store(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _s[_c[_p][1]]=_k.pop()\n        return _p+1",
        "    def _h_del(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        if _s[_c[_p][1]] is _missing: raise UnboundLocalError(_unbound(_slotnames[_c[_p][1]]))\n"
        "        _s[_c[_p][1]]=_missing\n        return _p+1",
        "    def _h_delsubscr(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _dk=_k.pop();_do=_k.pop()\n"
        "        del _do[_dk]\n        return _p+1",
        "    def _h_makeclosure(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(_vmfacs[_c[_p][1]](*_k.pop()))\n        return _p+1",
        "    def _h_neg(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(-_k.pop())\n        return _p+1",
        "    def _h_not(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(not _k.pop())\n        return _p+1",
        "    def _h_arith(st, _w):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _b=_k.pop();_a=_k.pop()\n"
        "        if _w=='add': _k.append(_a+_b)\n"
        "        elif _w=='sub': _k.append(_a-_b)\n"
        "        elif _w=='mul': _k.append(_a*_b)\n"
        "        elif _w=='div': _k.append(_a/_b)\n"
        "        elif _w=='mod': _k.append(_a%_b)\n"
        "        elif _w=='pow': _k.append(_a**_b)\n"
        "        elif _w=='band': _k.append(_a&_b)\n"
        "        elif _w=='bor': _k.append(_a|_b)\n"
        "        elif _w=='bxor': _k.append(_a^_b)\n"
        "        elif _w=='lsh': _k.append(_a<<_b)\n"
        "        elif _w=='rsh': _k.append(_a>>_b)\n"
        "        else: _k.append(_a//_b)\n"
        "        return _p+1",
        "    def _h_inplace(st, _w):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _b=_k.pop();_a=_k.pop()\n"
        "        if _w=='add': _k.append(_nx_vmop.iadd(_a,_b))\n"
        "        elif _w=='sub': _k.append(_nx_vmop.isub(_a,_b))\n"
        "        elif _w=='mul': _k.append(_nx_vmop.imul(_a,_b))\n"
        "        elif _w=='div': _k.append(_nx_vmop.itruediv(_a,_b))\n"
        "        elif _w=='mod': _k.append(_nx_vmop.imod(_a,_b))\n"
        "        elif _w=='pow': _k.append(_nx_vmop.ipow(_a,_b))\n"
        "        elif _w=='band': _k.append(_nx_vmop.iand(_a,_b))\n"
        "        elif _w=='bor': _k.append(_nx_vmop.ior(_a,_b))\n"
        "        elif _w=='bxor': _k.append(_nx_vmop.ixor(_a,_b))\n"
        "        elif _w=='lsh': _k.append(_nx_vmop.ilshift(_a,_b))\n"
        "        elif _w=='rsh': _k.append(_nx_vmop.irshift(_a,_b))\n"
        "        else: _k.append(_nx_vmop.ifloordiv(_a,_b))\n"
        "        return _p+1",
        "    def _h_cmp(st, _w):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        # LAZY dispatch, never a result dict: a dict literal evaluates
        # every comparison eagerly, so mixed-type operands raise on
        # operators the program never invoked (int<set while doing
        # `in`). Exactness demands only the selected comparison runs.
        "        _b=_k.pop();_a=_k.pop()\n"
        "        if _w=='eq': _k.append(_a==_b)\n"
        "        elif _w=='ne': _k.append(_a!=_b)\n"
        "        elif _w=='lt': _k.append(_a<_b)\n"
        "        elif _w=='le': _k.append(_a<=_b)\n"
        "        elif _w=='gt': _k.append(_a>_b)\n"
        "        elif _w=='ge': _k.append(_a>=_b)\n"
        "        elif _w=='is': _k.append(_a is _b)\n"
        "        elif _w=='isnot': _k.append(_a is not _b)\n"
        "        elif _w=='in': _k.append(_a in _b)\n"
        "        else: _k.append(_a not in _b)\n"
        "        return _p+1",
        "    def _h_bool(st, _w):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _b=_k.pop();_a=_k.pop()\n"
        "        _k.append((_a and _b) if _w=='and' else (_a or _b))\n"
        "        return _p+1",
        "    def _h_jmp(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n        return _c[_p][1]",
        "    def _h_jfalse(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _v=_k.pop()\n        return _c[_p][1] if not _v else _p+1",
        "    def _h_pop(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.pop()\n        return _p+1",
        "    def _h_ret(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _r[0]=_k.pop()\n        return len(_c)",
        "    def _h_range(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _step=_k.pop();_end=_k.pop();_start=_k.pop()\n"
        "        _k.append(iter(range(_start,_end,_step)))\n        return _p+1",
        "    def _h_next(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _it=_k[-1]\n"
        "        try:\n            _k.append(next(_it))\n            return _p+1\n"
        "        except StopIteration:\n            _k.pop()\n            return _c[_p][1]",
        "    def _h_buildtuple(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _n=_c[_p][1]\n"
        "        _vs=[_k.pop() for _ in range(_n)];_vs.reverse()\n"
        "        _k.append(tuple(_vs))\n        return _p+1",
        "    def _h_unpack(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _n=_c[_p][1];_t=tuple(_k.pop());_l=len(_t)\n"
        "        if _l>_n: raise ValueError('too many values to unpack (expected %d)' % _n)\n"
        "        if _l<_n: raise ValueError('not enough values to unpack (expected %d, got %d)' % (_n, _l))\n"
        "        _k.extend(_t)\n        return _p+1",
        "    def _h_buildlist(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _n=_c[_p][1]\n"
        "        _vs=[_k.pop() for _ in range(_n)];_vs.reverse()\n"
        "        _k.append(list(_vs))\n        return _p+1",
        "    def _h_loadglobal(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _nm=_c[_p][1][1]\n"
        "        _g=globals()\n"
        "        if _nm in _g: _k.append(_g[_nm])\n"
        "        else:\n"
        "            try: _k.append(getattr(__import__('builtins'),_nm))\n"
        "            except AttributeError: raise NameError('name %r is not defined' % _nm)\n"
        "        return _p+1",
        "    def _h_storeglobal(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        globals()[_c[_p][1][1]]=_k.pop()\n        return _p+1",
        "    def _h_makecell(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _s[_c[_p][1]]=[]\n        return _p+1",
        "    def _h_loadcell(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _cc=_s[_c[_p][1]]\n"
        "        if not _cc: raise UnboundLocalError(_unbound(_slotnames[_c[_p][1]]))\n"
        "        _k.append(_cc[0])\n        return _p+1",
        "    def _h_storecell(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _s[_c[_p][1]][:]=[_k.pop()]\n        return _p+1",
        "    def _h_delcell(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        if not _s[_c[_p][1]]: raise UnboundLocalError(_unbound(_slotnames[_c[_p][1]]))\n"
        "        _s[_c[_p][1]][:]=[]\n        return _p+1",
        "    def _h_delglobal(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _nm=_c[_p][1][1]\n"
        "        _g=globals()\n"
        "        if _nm in _g: del _g[_nm]\n"
        "        else: raise NameError('name %r is not defined' % _nm)\n"
        "        return _p+1",
        "    def _h_loadattr(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _o=_k.pop()\n"
        "        _k.append(getattr(_o,_c[_p][1][1]))\n        return _p+1",
        "    def _h_call(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _m=_c[_p][1]\n"
        "        _as=[_k.pop() for _ in range(_m)];_as.reverse()\n"
        "        _f=_k.pop()\n"
        "        _k.append(_f(*_as))\n        return _p+1",
        "    def _h_buildex(st, _ctor):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _m,_fl=_c[_p][1]\n"
        "        _ps=[_k.pop() for _ in range(_m)];_ps.reverse()\n"
        "        _r=[]\n"
        "        for _pi in range(_m):\n"
        "            if _fl[_pi]: _r.extend(_ps[_pi])\n"
        "            else: _r.append(_ps[_pi])\n"
        "        _k.append(_ctor(_r))\n        return _p+1",
        "    def _h_builddictex(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _m,_fl=_c[_p][1]\n"
        "        _ps=[_k.pop() for _ in range(_m)];_ps.reverse()\n"
        "        _rr={}\n"
        "        for _pi in range(_m):\n"
        "            if _fl[_pi]:\n"
        "                _mm=_ps[_pi]\n"
        "                if not hasattr(_mm,'keys'): raise TypeError(\"'\"+type(_mm).__name__+\"' object is not a mapping\")\n"
        "                for _dk in _mm.keys():\n"
        "                    _rr[_dk]=_mm[_dk]\n"
        "            else:\n"
        "                _rk,_rvv=_ps[_pi]\n"
        "                _rr[_rk]=_rvv\n"
        "        _k.append(_rr)\n        return _p+1",
        "    def _h_callex(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _np,_sf,_kn=_c[_p][1]\n"
        "        _kws=_kwmerge(_kn,_np,_k)\n"
        "        _pcs=[_k.pop() for _ in range(_np)];_pcs.reverse()\n"
        "        _f=_k.pop()\n"
        "        _as=[]\n"
        "        for _pi in range(_np):\n"
        "            if _sf[_pi]: _as.extend(_pcs[_pi])\n"
        "            else: _as.append(_pcs[_pi])\n"
        "        _k.append(_f(*_as,**_kws))\n        return _p+1",
        "    def _h_loadsubs(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _i=_k.pop();_o=_k.pop()\n"
        "        _k.append(_o[_i])\n        return _p+1",
        "    def _h_storesubs(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _i=_k.pop();_o=_k.pop();_v=_k.pop()\n"
        "        _o[_i]=_v\n        return _p+1",
        "    def _h_inv(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(~_k.pop())\n        return _p+1",
        "    def _h_pos(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(+_k.pop())\n        return _p+1",
        "    def _h_builddict(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _n=_c[_p][1]\n"
        "        _kvs=[_k.pop() for _ in range(2*_n)];_kvs.reverse()\n"
        "        _k.append(dict(zip(_kvs[0::2],_kvs[1::2])))\n        return _p+1",
        "    def _h_buildset(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _n=_c[_p][1]\n"
        "        _es=[_k.pop() for _ in range(_n)];_es.reverse()\n"
        "        _k.append(set(_es))\n        return _p+1",
        "    def _h_pushh(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _hs.append((_c[_p][1],len(_k)))\n        return _p+1",
        "    def _h_poph(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _hs.pop()\n        return _p+1",
        "    def _h_match(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _t=_k.pop()\n"
        "        _k.append(isinstance(_k[-1],_t))\n        return _p+1",
        "    def _h_reraise(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        raise _k.pop()",
        "    def _h_raiseop(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        raise _k.pop()",
        "    def _h_iter(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _k.append(iter(_k.pop()))\n        return _p+1",
        "    def _h_storeattr(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _o=_k.pop();_v=_k.pop()\n"
        "        setattr(_o,_c[_p][1][1],_v)\n        return _p+1",
        "    def _h_slice(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _st=_k.pop();_up=_k.pop();_lo=_k.pop()\n"
        "        _k.append(slice(_lo,_up,_st))\n        return _p+1",
        "    def _h_format(st):\n        _s,_k,_c,_p,_r,_hs,_missing=st\n"
        "        _sp=_k.pop();_v=_k.pop();_cv=_c[_p][1]\n"
        "        _v=(str(_v) if _cv==115 else (repr(_v) if _cv==114 else (ascii(_v) if _cv==97 else _v)))\n"
        "        _k.append(format(_v,_sp))\n        return _p+1",
    ]
    rng.shuffle(defs)
    cmp_ops = ["EQ", "NE", "LT", "LE", "GT", "GE", "IS", "ISNOT", "IN", "NOTIN"]
    cmp_which = {"EQ": "eq", "NE": "ne", "LT": "lt", "LE": "le",
                 "GT": "gt", "GE": "ge", "IS": "is", "ISNOT": "isnot",
                 "IN": "in", "NOTIN": "notin"}
    table = [
        ("CONST", "_h_const"), ("LOAD", "_h_load"), ("STORE", "_h_store"),
        ("NEG", "_h_neg"), ("NOT", "_h_not"),
        ("JMP", "_h_jmp"), ("JMP_FALSE", "_h_jfalse"), ("POP", "_h_pop"),
        ("RETURN", "_h_ret"), ("RANGE", "_h_range"), ("ITER_NEXT", "_h_next"),
        ("BUILD_TUPLE", "_h_buildtuple"), ("UNPACK", "_h_unpack"),
        ("BUILD_LIST", "_h_buildlist"),
        ("LOAD_GLOBAL", "_h_loadglobal"), ("STORE_GLOBAL", "_h_storeglobal"),
        ("MAKE_CELL", "_h_makecell"), ("LOAD_CELL", "_h_loadcell"),
        ("STORE_CELL", "_h_storecell"), ("DEL_CELL", "_h_delcell"),
        ("DEL_GLOBAL", "_h_delglobal"), ("LOAD_ATTR", "_h_loadattr"),
        ("CALL", "_h_call"), ("CALL_EX", "_h_callex"), ("DEL", "_h_del"),
        ("DEL_SUBSCR", "_h_delsubscr"), ("LOAD_SUBSCR", "_h_loadsubs"),
        ("STORE_SUBSCR", "_h_storesubs"),
        ("INV", "_h_inv"), ("POS", "_h_pos"),
        ("BUILD_DICT", "_h_builddict"), ("BUILD_SET", "_h_buildset"),
        ("PUSH_H", "_h_pushh"), ("POP_H", "_h_poph"),
        ("MATCH_EXC", "_h_match"), ("RERAISE", "_h_reraise"),
        ("RAISE", "_h_raiseop"), ("ITER", "_h_iter"), ("BUILD_SLICE", "_h_slice"),
        ("STORE_ATTR", "_h_storeattr"), ("MAKE_CLOSURE", "_h_makeclosure"),
        ("FORMAT", "_h_format"),
        ("BUILD_DICT_EX", "_h_builddictex"),
    ]
    for op in ("ADD", "SUB", "MUL", "DIV", "MOD", "POW",
                 "BAND", "BOR", "BXOR", "LSH", "RSH", "FDIV"):
        table.append((op, None))  # per-op closures below
    for op in ("IADD", "ISUB", "IMUL", "IDIV", "IMOD", "IPOW",
               "IBAND", "IBOR", "IBXOR", "ILSH", "IRSH", "IFDIV"):
        table.append((op, None))
    for op in cmp_ops:
        table.append((op, None))
    for op in ("BUILD_LIST_EX", "BUILD_TUPLE_EX", "BUILD_SET_EX"):
        table.append((op, None))
    table.append(("AND", None))
    table.append(("OR", None))
    rng.shuffle(table)
    tlines = []
    for op, fn in table:
        if fn is not None:
            tlines.append("        %d: %s," % (encoding[op], fn))
        elif op in ("ADD", "SUB", "MUL", "DIV", "MOD", "POW",
                    "BAND", "BOR", "BXOR", "LSH", "RSH", "FDIV"):
            w = {"ADD": "add", "SUB": "sub", "MUL": "mul", "DIV": "div",
                 "MOD": "mod", "POW": "pow", "BAND": "band", "BOR": "bor",
                 "BXOR": "bxor", "LSH": "lsh", "RSH": "rsh", "FDIV": "fdiv"}[op]
            tlines.append("        %d: (lambda st,_w=%r: _h_arith(st,_w)),"
                          % (encoding[op], w))
        elif op in ("IADD", "ISUB", "IMUL", "IDIV", "IMOD", "IPOW",
                    "IBAND", "IBOR", "IBXOR", "ILSH", "IRSH", "IFDIV"):
            w = {"IADD": "add", "ISUB": "sub", "IMUL": "mul",
                 "IDIV": "div", "IMOD": "mod", "IPOW": "pow",
                 "IBAND": "band", "IBOR": "bor", "IBXOR": "bxor",
                 "ILSH": "lsh", "IRSH": "rsh", "IFDIV": "fdiv"}[op]
            tlines.append("        %d: (lambda st,_w=%r: _h_inplace(st,_w)),"
                          % (encoding[op], w))
        elif op in cmp_which:
            tlines.append("        %d: (lambda st,_w=%r: _h_cmp(st,_w)),"
                          % (encoding[op], cmp_which[op]))
        elif op in ("BUILD_LIST_EX", "BUILD_TUPLE_EX", "BUILD_SET_EX"):
            ctor = {"BUILD_LIST_EX": list, "BUILD_TUPLE_EX": tuple,
                    "BUILD_SET_EX": set}[op]
            tlines.append("        %d: (lambda st,_c=%s: _h_buildex(st,_c)),"
                          % (encoding[op], ctor.__name__))
        else:
            w = "and" if op == "AND" else "or"
            tlines.append("        %d: (lambda st,_w=%r: _h_bool(st,_w)),"
                          % (encoding[op], w))
    doc_line = '    """%s"""\n' % doc.replace('"""', '"') if doc else ""
    _vm_src = ((
        "def %s(%s)%s:\n%s"
        "    import sys as _nx_sys\n"
        "    import operator as _nx_vmop\n"
        "    def _unbound(_name):\n"
        "        if _nx_sys.version_info >= (3, 11):\n"
        "            return f\"cannot access local variable {_name!r} where it is not associated with a value\"\n"
        "        return f\"local variable {_name!r} referenced before assignment\"\n"
        "    def _kwfn(_f):\n"
        "        _qn=getattr(_f,'__qualname__',None) or getattr(_f,'__name__',None)\n"
        "        if _qn is None:\n"
        "            return type(_f).__name__\n"
        "        _mod=getattr(_f,'__module__',None)\n"
        "        if _mod and _mod!='builtins':\n"
        "            return _mod+'.'+_qn\n"
        "        return _qn\n"
        "    def _kwmerge(_kn,_np,_st2):\n"
        "        _cnt=len(_kn)\n"
        "        _f=_st2[-(1+_np+_cnt)]\n"
        "        _kws={}\n"
        "        _vals=[_st2.pop() for _x in range(_cnt)]\n"
        "        _vals.reverse()\n"
        "        for _nm,_kv in zip(_kn,_vals):\n"
        "            if _nm is None:\n"
        "                if not hasattr(_kv,'keys'):\n"
        "                    raise TypeError('%%s() argument after ** must be a mapping, not %%s'%%(_kwfn(_f),type(_kv).__name__))\n"
        "                for _dk in _kv.keys():\n"
        "                    if not isinstance(_dk,str):\n"
        "                        raise TypeError('keywords must be strings')\n"
        "                    if _dk in _kws:\n"
        "                        raise TypeError(\"%%s() got multiple values for keyword argument '%%s'\"%%(_kwfn(_f),_dk))\n"
        "                    _kws[_dk]=_kv[_dk]\n"
        "            else:\n"
        "                if _nm in _kws:\n"
        "                    raise TypeError(\"%%s() got multiple values for keyword argument '%%s'\"%%(_kwfn(_f),_nm))\n"
        "                _kws[_nm]=_kv\n"
        "        return _kws\n"
        "    _missing=object()\n"
        "    _slotnames=%r\n"
        "    _slots=[_missing]*%d\n%s\n"
        "    _stack=[]\n    _hs=[]\n    _exc=None\n    _code=%s\n    _ret=[None]\n"
        "%s\n"
        "    _handlers={\n%s\n    }\n"
        "    _vmfacs=()\n    _st=[_slots,_stack,_code,0,_ret,_hs,_missing]\n"
        "    _n=len(_code)\n"
        "    while _st[3]<_n:\n"
        "        _op=_code[_st[3]][0]\n"
    ) + (_gen_loop_b(encoding) if has_yield else (
        "        _h=_handlers.get(_op)\n"
        "        if _h is None: raise RuntimeError('bad opcode')\n"
        "        try:\n"
        "            _st[3]=_h(_st)\n"
    )) + (
        "        except BaseException:\n"  # BaseException: GeneratorExit/SystemExit/KeyboardInterrupt must route into VM finally handlers — real Python runs finally for them
        "            _exc=_nx_sys.exc_info()[1]\n"  # pre-imported: __import__ fails during interpreter teardown when generators finalize
        "            if _hs:\n"
        "                _pc,_d=_hs.pop()\n"
        "                _st[3]=_pc\n"
        "                _st[1][:]=_st[1][:_d]\n"
        "                _st[1].append(_exc)\n"
        "            else:\n"
        "                raise\n"
        "    return _ret[0]\n"
    )) % (func_name, _signature(params, defaults, n_posonly, sig_extra),
         _ret_suffix(sig_extra), doc_line,
         _slot_name_table(slots), nslots, inits, _code_table(code),
         "\n".join(defs), "\n".join(tlines))
    return _match_unpack_text(_vm_src)


# ---------------------------------------------------------------------------
# Emitted-dispatcher hygiene (namespace exactness)
#
# The emitted dispatcher is a real Python function whose PARAMETERS are the
# payload's own parameter names — signature fidelity is the correctness
# contract.  Those parameters share one Python local namespace with the
# interpreter's runtime-support code, so a payload parameter named after a
# builtin (`type`, `len`, `hash` — attrs uses exactly these) shadows the
# builtin for the WHOLE dispatcher frame, support code included: the
# constant-unmasking `type(_t) is tuple` then calls the payload value and
# the artifact crashes or — worse, when the shadowing value is callable —
# silently computes wrong semantics (measured on attrs' Attribute.__init__
# 2026-12-07: TypeError 'NoneType' object is not callable at import).
#
# Two exactness rules follow:
#
#   1. NO bare builtin reference may survive in emitted support code.
#      Every one is rewritten to an attribute access on the builtins
#      module, imported inside the dispatcher under a collision-checked
#      alias.  Semantics are unchanged: a bare builtin reference resolves
#      through the same builtins-module attribute at runtime, so even
#      monkeypatching observes identical behaviour.
#   2. Payload parameter names that collide with emitter-internal locals
#      (`_slots`, `_pc`, ...) refuse virtualization — never miscompile.
#      These are pathological names; correctness is pass-through-exact.
# ---------------------------------------------------------------------------

_BUILTIN_NAMES = frozenset(dir(__import__("builtins")))


def _frame_params(func):
    """Every parameter name of one function frame (all forms)."""
    out = set()
    args = func.args
    for a in (list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)):
        out.add(a.arg)
    if args.vararg:
        out.add(args.vararg.arg)
    if args.kwarg:
        out.add(args.kwarg.arg)
    return out


def _frame_bindings(func):
    """Non-parameter bindings of one function frame, nested def/lambda/
    class interiors pruned (those are separate frames).  The nested
    def/class statement binds its NAME in this frame.  Comprehension
    targets bind in their own scope but are counted anyway:
    over-conservative refusal is exact, under-conservative is not.
    """
    bound = set()

    def walk(n, at_boundary):
        # at_boundary: n itself starts a nested frame — record the binding
        # it creates in THIS frame (def/class statements bind their name),
        # but never descend into the nested interior.
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(n.name)
            return
        if isinstance(n, ast.Lambda):
            return
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            bound.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for _a in n.names:
                bound.add((_a.asname or _a.name).split(".")[0])
        elif isinstance(n, ast.ExceptHandler) and n.name:
            bound.add(n.name)
        for child in ast.iter_child_nodes(n):
            walk(child, True)

    for stmt in func.body:
        walk(stmt, False)
    return bound


def _emitted_frame_collisions(tree):
    """Payload-exposed parameter names colliding with non-parameter
    bindings in the SAME frame, for every frame in the emitted tree.

    Scope-exactness: a collision inside one frame corrupts because Python
    function scope is frame-wide — the support binding overwrites (or is
    overwritten before) the parameter copy.  Names in sibling/nested
    frames never interact, so per-frame analysis is the precise rule;
    the only over-counting left is comprehension targets (conservative).
    """
    collisions = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            collisions |= (_frame_params(node) & _frame_bindings(node))
    return collisions


class _BuiltinCarrierRewrite(ast.NodeTransformer):
    """Rewrite bare builtin loads in emitted support code to carrier
    attribute accesses.

    Exactness boundary — what may and may not be rewritten:

    * REWRITTEN: every builtin-named Load inside function BODIES of the
      emitted tree.  Those bodies are pure runtime-support code; the only
      payload identifiers in them are the prologue init lines, protected
      by id below.  Scoping cannot distinguish the two — a payload
      parameter named `type` shadows support `type(...)` in exactly the
      same namespace — so the distinction is positional, not scope-based.
    * NEVER VISITED: argument defaults, annotations, decorator
      expressions and returns.  Those are payload-derived source
      fragments re-evaluated at def time in the ENCLOSING scope (module
      or class body) — they must resolve exactly as the original did,
      and the carrier alias does not even exist out there.
    * PROTECTED: the init-line Name nodes `_slots[i] = <param>` — the
      single position where support code legitimately reads a payload
      parameter binding.
    * NATIVE-GLOBALS EXCEPTION: exact zero-argument `globals()` calls in
      support code become reads of the module-scope namespace capture.
      They are not payload expressions (payload bodies are instruction
      tables), and the indirect carrier form resolves the wrong frame in
      the Cython blob.
    """

    def __init__(self, alias, protected, globals_namespace=None):
        self.alias = alias
        self.protected = protected
        self.globals_namespace = globals_namespace

    def visit_Call(self, node):
        # `globals()` is frame magic, not an ordinary builtin call, in the
        # native compilation model that ships the artifact: Cython compiles
        # the direct spelling against the module namespace, but calling the
        # same builtin through a carrier object resolves it like a normal
        # function and can observe the importing frame's globals instead
        # (measured: importlib._bootstrap).  VM global handlers therefore
        # read a module-scope capture of the payload namespace.  Only the
        # exact zero-argument call is module-namespace resolution; a bare
        # `globals` object remains builtin-carrier hygiene below.
        is_globals_call = (isinstance(node.func, ast.Name)
                           and node.func.id == "globals"
                           and not node.args and not node.keywords)
        node = self.generic_visit(node)
        if is_globals_call and self.globals_namespace:
            return ast.copy_location(
                ast.Name(id=self.globals_namespace, ctx=ast.Load()), node)
        return node

    def visit_Name(self, node):
        if (isinstance(node.ctx, ast.Load)
                and node.id in _BUILTIN_NAMES
                and node.id != self.alias
                and id(node) not in self.protected):
            return ast.copy_location(
                ast.Attribute(
                    value=ast.Name(id=self.alias, ctx=ast.Load()),
                    attr=node.id, ctx=ast.Load()),
                node)
        return node

    def _visit_body_only(self, node):
        # descend into the body alone: defaults/annotations/decorators are
        # enclosing-scope payload fragments (see class docstring).
        node.body = [self.visit(s) for s in node.body]
        return node

    visit_FunctionDef = _visit_body_only
    visit_AsyncFunctionDef = _visit_body_only
    visit_ClassDef = _visit_body_only

    def visit_Lambda(self, node):
        node.body = self.visit(node.body)
        return node


def _init_line_protection(tree):
    """id()s of the Name nodes in prologue init lines `_slots[i] = x`.

    The init lines copy payload parameters into VM slots; the copy must
    read the parameter even when its spelling is a builtin's.
    """
    protected = set()
    for node in ast.walk(tree):
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.value, ast.Name)):
            t = node.targets[0]
            if (isinstance(t, ast.Subscript)
                    and isinstance(t.value, ast.Name)
                    and t.value.id == "_slots"):
                protected.add(id(node.value))
    return protected


def _shadowproof_emitted(tree, globals_namespace=None):
    """Hygiene-protect one emitted dispatcher tree; raise _Unsupported on
    a parameter/support-name collision (pass-through is the exact outcome).

    Mutates *tree* in place: inserts the builtins-carrier import, rewrites
    ordinary free builtin references to the carrier attribute form, and
    routes the VM's internal zero-argument ``globals()`` namespace reads to
    the module-captured namespace named by ``globals_namespace``.
    """
    collision = _emitted_frame_collisions(tree)
    if collision:
        raise _Unsupported(
            "payload parameter collides with dispatcher internals: %s"
            % sorted(collision)[0])
    # Collision-free carrier alias: avoid every parameter, every binding
    # and every pre-existing identifier use in the tree.
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            used.add(node.id)
        elif isinstance(node, ast.arg):
            used.add(node.arg)
        elif isinstance(node, ast.Attribute):
            used.add(node.attr)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            used.add(node.name)
    alias = None
    for candidate in ("_nxv_bi",) + tuple("_nxv_bi_%d" % i for i in range(64)):
        if candidate not in used:
            alias = candidate
            break
    if alias is None:  # 65 colliding spellings — pathological; exact refusal
        raise _Unsupported("no collision-free builtins carrier alias")
    tree = _BuiltinCarrierRewrite(
        alias, _init_line_protection(tree),
        globals_namespace=globals_namespace).visit(tree)
    # Insert the carrier import as the first non-docstring statement of the
    # dispatcher body: before any support code can run, after the docstring
    # that must stay the leading statement for doc semantics.
    func = tree if isinstance(tree, ast.FunctionDef) else tree.body[0]
    insert_at = 0
    if (func.body and isinstance(func.body[0], ast.Expr)
            and isinstance(func.body[0].value, ast.Constant)
            and isinstance(func.body[0].value.value, str)):
        insert_at = 1
    func.body.insert(insert_at, ast.Import(
        names=[ast.alias(name="builtins", asname=alias)]))
    return tree


# ---------------------------------------------------------------------------
# Zero-argument super() exactness
#
# Zero-arg super() is compiler magic: CPython adds an implicit `__class__`
# closure cell to any method whose body mentions `super` or `__class__`,
# and type.__new__ fills it with the class being created.  The VM executes
# the body as data-driven bytecode — no compiler pass ever sees the method
# body — so a virtualized `super()` loaded the bare builtin and crashed at
# runtime with "super(): __class__ cell not found" (measured on
# bulk/iterutils 2026-12-07).
#
# The exact fix rewrites `super()` -> `super(__class__, <firstposparam>)`
# before compilation — CPython's own de-sugaring — and initialises the
# `__class__` VM slot from a REAL free reference in the emitted dispatcher
# prologue.  Because the dispatcher is defined in the same class body the
# original method was, the compiler creates the cell and type.__new__
# fills it: identical object under rebinding, metaclasses and inheritance,
# read lazily at call time exactly like the original.
# ---------------------------------------------------------------------------


def _zeroarg_super_scan(func):
    """(own_sites, nested_sites) zero-arg super() Call nodes in func.

    own: directly in func's frame (nested def/lambda/class interiors
    pruned).  nested: inside a nested boundary — the closure-conversion
    units cannot carry the cell, so those refuse conservatively.
    """
    own = []
    nested = []

    def is_zas(node):
        return (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "super"
                and not node.args and not node.keywords)

    def walk(n, in_nested):
        if n is not func and isinstance(
                n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda,
                    ast.ClassDef)):
            in_nested = True
        if is_zas(n):
            (nested if in_nested else own).append(n)
        for child in ast.iter_child_nodes(n):
            walk(child, in_nested)

    for stmt in func.body:
        walk(stmt, False)
    return own, nested


def _class_cell_applicable(func, own_sites):
    """True when zero-arg super in func's own frame can compile exactly.

    The first positional parameter is CPython's implicit-instance channel;
    a function without one raises RuntimeError deterministically in the
    original and passes through instead.  `__class__` already bound in the
    payload (parameter, assignment, import, global/nonlocal declaration)
    conflates with the cell reference — pathological, refused exactly.
    """
    posparams = list(func.args.posonlyargs) + list(func.args.args)
    if not posparams:
        return False
    for node in ast.walk(func):
        if isinstance(node, ast.Name) and node.id == "__class__" and isinstance(
                node.ctx, (ast.Store, ast.Del)):
            return False
        if isinstance(node, ast.arg) and node.arg == "__class__":
            return False
        if isinstance(node, (ast.Global, ast.Nonlocal)) and "__class__" in node.names:
            return False
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            for _a in node.names:
                if (_a.asname or _a.name.split(".")[0]) == "__class__":
                    return False
    return True


def _rewrite_zeroarg_super(func, own_sites):
    """Rewrite each own-frame zero-arg super() to the explicit two-arg
    form.  Exact under the standard compilation as well: `__class__` in
    the method body is precisely what triggers the cell in CPython, and
    the first positional parameter is read live at the same point."""
    first = (list(func.args.posonlyargs) + list(func.args.args))[0].arg
    for call in own_sites:
        call.args = [
            ast.copy_location(ast.Name(id="__class__", ctx=ast.Load()), call),
            ast.copy_location(ast.Name(id=first, ctx=ast.Load()), call),
        ]
    return func


# ---------------------------------------------------------------------------
# Transformer (selective, opt-in, default OFF)
# ---------------------------------------------------------------------------

class VMDispatchTransformer(ast.NodeTransformer):
    """Rewrite eligible module-level functions into VM-A/VM-B dispatchers.

    family: "a" (switch) or "b" (threaded). seed: per-build diversification
    (opcode encoding + handler layout). probability: fraction of eligible
    functions to transform (seeded; default 1.0 = all eligible).
    Ineligible functions pass through untouched. Never raises: compile
    failures leave the original node in place.
    """

    def __init__(self, seed=None, family="a", probability=1.0):
        import hashlib as _hl
        self.rng = random.Random(int.from_bytes(
            _hl.sha256(("%s:vm-%s-pick" % (seed, family)).encode()
                       ).digest()[:8], "little"))
        self.seed = seed
        self.family = family if family in ("a", "b") else "a"
        self.probability = probability
        self.stats = {"virtualized": 0, "skipped": 0}
        # Global names embedded as string operands in emitted instruction
        # tables (LOAD_GLOBAL resolution is correct-by-construction at
        # runtime — but downstream renaming passes cannot see these
        # strings, so the pipeline must reserve exactly these names or
        # cross-function references break). Tracked per-transformer so
        # apply_ast_mutation can exempt them from renaming.
        self.referenced_globals = set()
        self.referenced_attrs = set()
        # string constants embedded as DATA (CONST operands) in emitted
        # tables — disjoint-use tracking for the rename-consistent table
        # rewrite: a string that is BOTH a referenced global name and a
        # data constant cannot be rewritten positionlessly, so the
        # pipeline keeps such overlaps reserved (correct-safe).
        self.referenced_const_strings = set()
        # Compiler-runtime support definitions (the inlined semantic-lowering
        # shim) are not payload IP.  They are public, fixed interpreter
        # plumbing; virtualizing each tiny wrapper emitted a full dispatcher
        # per wrapper and made small maximal builds superlinear.  The pipeline
        # marks exactly those generated definitions here.  Payload functions
        # are never added to this set, so the protection pass remains
        # unconditional where it protects customer logic.
        self.support_functions = set()
        # Module-namespace capture used by the emitted VM global handlers.
        # Chosen per module in visit_Module so it cannot collide with any
        # payload identifier; no capture is emitted unless virtualization
        # actually engages.
        self._module_globals_capture = None

    @staticmethod
    def _module_insert_index(body):
        idx = 0
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            idx = 1
        while (idx < len(body) and isinstance(body[idx], ast.ImportFrom)
               and body[idx].module == "__future__"):
            idx += 1
        return idx

    def visit_Module(self, node):
        # Compute every name bound anywhere in the module BEFORE visiting:
        # the strict-consumer genexp conversion is sound only when the
        # consumer name provably resolves to the real builtin, so any
        # binding of it in the module text (even inside one unrelated
        # function) disables the conversion module-wide. Conservative —
        # never unsound; real payloads do not rebind builtins.
        binds = set()
        used = set()
        for _n in ast.walk(node):
            if isinstance(_n, ast.Name):
                used.add(_n.id)
                if isinstance(_n.ctx, (ast.Store, ast.Del)):
                    binds.add(_n.id)
            elif isinstance(_n, ast.arg):
                used.add(_n.arg)
            elif isinstance(_n, ast.Attribute):
                used.add(_n.attr)
            elif isinstance(_n, (ast.Import, ast.ImportFrom)):
                for _a in _n.names:
                    binds.add((_a.asname or _a.name).split('.')[0])
                    used.add((_a.asname or _a.name).split('.')[0])
            elif isinstance(_n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                binds.add(_n.name)
                used.add(_n.name)
            elif isinstance(_n, (ast.Global, ast.Nonlocal)):
                used.update(_n.names)
        self._module_binds = frozenset(binds)
        capture = None
        for candidate in (("_nx_vm_module_globals",)
                          + tuple("_nx_vm_module_globals_%d" % i
                                  for i in range(128))):
            if candidate not in used:
                capture = candidate
                break
        self._module_globals_capture = capture
        if capture:
            # The capture name is referenced by the VM scaffolding/runtime
            # machinery itself, not by any payload operand -- so the
            # _record_refs scan never sees it, and without explicit
            # protection the downstream renamer rewrote the plaintext
            # ``_nx_vm_module_globals = globals()`` binding to a mangled
            # name while the encrypted scaffolding kept referencing the
            # original: artefact startup died with
            # ``NameError: name '_nx_vm_module_globals' is not defined``
            # (the --vm-dispatch matrix lane failure).  Protect it exactly
            # like the payload globals the scaffolding references.
            self.referenced_globals.add(capture)
        before = self.stats["virtualized"]
        self.generic_visit(node)
        if self.stats["virtualized"] > before and capture:
            # Capture the LIVE module dictionary once, before any payload
            # statement executes.  The object identity is the exact
            # namespace later populated by the module; reads through it see
            # bindings created after this line.  This is required for the
            # native blob: Cython implements a direct module-scope
            # globals() correctly, while an indirect builtins.globals()
            # call inside a compiled function can observe the importing
            # frame (measured as importlib._bootstrap).  Insertion after
            # the docstring/future prefix preserves both module contracts;
            # executing one pure binding before user code has no payload
            # control-flow effect.
            assign = ast.Assign(
                targets=[ast.Name(id=capture, ctx=ast.Store())],
                value=ast.Call(
                    func=ast.Name(id="globals", ctx=ast.Load()),
                    args=[], keywords=[]))
            insert_at = self._module_insert_index(node.body)
            loc_source = (node.body[insert_at] if insert_at < len(node.body)
                          else (node.body[0] if node.body else None))
            if loc_source is not None:
                assign = ast.copy_location(assign, loc_source)
            ast.fix_missing_locations(assign)
            node.body.insert(insert_at, assign)
        return node

    def visit_ClassDef(self, node):
        # Track direct class-body context: zero-arg super() exactness needs
        # it (module-level functions using super() pass through; methods
        # rewrite to the explicit form — see _zeroarg_super_scan).
        prev = getattr(self, "_in_class", False)
        self._in_class = True
        try:
            self.generic_visit(node)
        finally:
            self._in_class = prev
        return node

    def visit_FunctionDef(self, node):
        # Module-level only: nested defs are skipped by eligibility
        # (closure cells unsupported), and generic_visit still descends
        # so nested eligible defs... do NOT transform nested defs either:
        # only rewrite when parent is the module. Track via flag.
        in_func = getattr(self, "_in_func", False)
        if in_func:
            return node
        self._in_func = True
        try:
            self.generic_visit(node)
        finally:
            self._in_func = False
        if node.name in getattr(self, "support_functions", ()):
            self.stats["skipped"] += 1
            return node
        if not _eligible(node):
            self.stats["skipped"] += 1
            return node
        if self.rng.random() > self.probability:
            self.stats["skipped"] += 1
            return node
        # Zero-arg super() exactness: the VM executes the body as data, so
        # the compiler magic that fills the `__class__` cell never fires.
        # Methods with an applicable shape rewrite to the explicit two-arg
        # form BEFORE compile — the rewrite itself is semantics-exact even
        # unvirtualized (CPython de-sugars zero-arg super to precisely
        # this), so the mutation is safe whatever compile decides.
        # Everything else (module-level functions, no-positional-param
        # shapes, nested super sites, `__class__` binding conflation)
        # passes through unmodified: the original behaviour — including
        # the deterministic RuntimeError — is preserved by construction.
        needs_class_cell = False
        own_zas, nested_zas = _zeroarg_super_scan(node)
        if own_zas or nested_zas:
            in_class = getattr(self, "_in_class", False)
            if (not in_class) or nested_zas or (
                    not _class_cell_applicable(node, own_zas)):
                self.stats["skipped"] += 1
                return node
            _rewrite_zeroarg_super(node, own_zas)
            needs_class_cell = True
        try:
            rewritten = self._rewrite(
                node, prologue_names=("__class__",) if needs_class_cell else ())
            if node.decorator_list:
                # decorator application happens at runtime against the
                # real emitted function — correct by construction.
                rewritten.decorator_list = list(node.decorator_list)
            return rewritten
        except _Unsupported:
            self.stats["skipped"] += 1
            return node
        except Exception:
            self.stats["skipped"] += 1
            return node

    def visit_AsyncFunctionDef(self, node):
        # Never virtualize async functions (the VM cannot suspend).
        # Nested defs are left untouched too (conservative; load
        # resolution would guard them anyway).
        prev = getattr(self, "_in_func", False)
        self._in_func = True
        try:
            self.generic_visit(node)
        finally:
            self._in_func = prev
        return node

    def _rewrite(self, node, prologue_names=()):
        import hashlib as _hl
        enc_seed = "%s:%s:%s" % (self.seed, self.family, node.name)
        encoding = _encoding(enc_seed, self.family)
        mask_rng = random.Random(int.from_bytes(
            _hl.sha256(("%s:constmask" % enc_seed).encode()).digest()[:8],
            "little"))
        capture = getattr(self, "_module_globals_capture", None)
        if not capture:
            raise _Unsupported("no collision-free module-globals capture")
        slots, code, params, defaults, n_posonly, sig_extra, nested_out = compile_function(
            node, encoding, mask_rng,
            module_binds=getattr(self, '_module_binds', frozenset()),
            frame_names=tuple(prologue_names),
            module_globals_capture=capture)
        _global_ops = {encoding[_opn] for _opn in (
            "LOAD_GLOBAL", "STORE_GLOBAL", "DEL_GLOBAL")}
        _attr_ops = {encoding[_opn] for _opn in ("LOAD_ATTR", "STORE_ATTR")}
        _co = encoding.get("CONST")

        def _record_refs(unit_code):
            for _ins in unit_code:
                _kind, _refname = _ref_operand_parts(_ins[1])
                if _ins[0] in _global_ops:
                    if _kind != _REF_TAG_GLOBAL:
                        raise _Unsupported("untagged global-reference operand")
                    self.referenced_globals.add(_refname)
                elif _ins[0] in _attr_ops:
                    if _kind != _REF_TAG_ATTR:
                        raise _Unsupported("untagged attribute-reference operand")
                    # method/attribute names are invisible to rename_internal
                    # for the same reason — the internal-renamer proof rewrites
                    # plaintext attribute uses but cannot see table strings.
                    self.referenced_attrs.add(_refname)
                elif _ins[0] == _co and isinstance(_ins[1], str):
                    self.referenced_const_strings.add(_ins[1])

        def _record_nested(units):
            for _unit in units or ():
                # (name, captures, slots, code, params, defaults, n_posonly,
                #  sig_extra, deeper_nested) — indices 3 and 8 respectively.
                _record_refs(_unit[3])
                _record_nested(_unit[8])

        _record_refs(code)
        _record_nested(nested_out)
        doc = ast.get_docstring(node)
        # yield detection must not descend into nested function boundaries:
        # a yield inside a nested def (or a hoisted genexp synthetic def)
        # belongs to THAT function — treating it as the outer's yield would
        # miscompile the outer into a generator object.
        def _own_yields(n, root):
            stack = list(ast.iter_child_nodes(n))
            while stack:
                c = stack.pop()
                if c is not root and isinstance(
                        c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                    continue  # nested boundary — yields inside are not ours
                if isinstance(c, (ast.Yield, ast.YieldFrom)):
                    return True
                stack.extend(ast.iter_child_nodes(c))
            return False
        has_yield = _own_yields(node, node)
        if self.family == "b":
            # VM-B supports generators directly: yield ops execute inline
            # in the dispatcher frame, everything else stays threaded.
            src = emit_vm_b(node.name, params, defaults, n_posonly,
                            slots, code, encoding, enc_seed, doc, sig_extra,
                            has_yield=has_yield, prologue_names=prologue_names)
        else:
            src = emit_vm_a(node.name, params, defaults, n_posonly,
                            slots, code, encoding, enc_seed, doc, sig_extra,
                            has_yield=has_yield, prologue_names=prologue_names)
        if nested_out:
            # uniform closure-factory injection for both families: real nested
            # defs inside the dispatcher, bound per payload def-statement.
            _blk, _facs = _emit_nested_block(nested_out, encoding, enc_seed, self.family)
            import re as _re
            _initline = "    _vmfacs = (%s%s)" % (",".join(_facs), "," if len(_facs) == 1 else "")
            src = _re.sub(r"    _vmfacs\s*=\s*\(\)", _initline, src, count=1)
            # VM-A emits '_stack=[]' and VM-B '_stack = []' after text
            # normalization — match either; lambda replacement avoids all
            # backslash interpretation of the nested block text.
            src = _re.sub(r"(?m)^    _stack\s*=\s*\[\]",
                          lambda _m: _blk + "\n    _stack = []", src, count=1)

        new_tree = ast.parse(src)
        # Namespace hygiene (exactness): the dispatcher frame shares one
        # Python local namespace between payload parameters and runtime
        # support code.  Builtin shadowing by payload parameters silently
        # corrupts or crashes the interpreter loop (measured on attrs
        # 2026-12-07) — rewrite ordinary free builtin references to a
        # carrier attribute access; collide-with-internals parameter names
        # raise _Unsupported here, which the caller treats as pass-through.
        # Internal module-global resolution uses the module-scope capture:
        # unlike an indirect builtins.globals() call, that object is the
        # payload module namespace in both CPython and the Cython blob.
        new_tree = _shadowproof_emitted(
            new_tree, globals_namespace=capture)
        ast.fix_missing_locations(new_tree)
        self.stats["virtualized"] += 1
        return new_tree.body[0]


def virtualize_source(source, seed=None, family="a", probability=1.0):
    """Virtualize eligible functions; returns (code, stats)."""
    tree = ast.parse(source)
    tr = VMDispatchTransformer(seed=seed, family=family,
                               probability=probability)
    tree = tr.visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), dict(tr.stats)
