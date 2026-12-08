"""VM-dispatcher recovery attack (Experiment v2.0, T_VM_table).

Develop on B_i: parse B_i's VM functions, recovering the emission-number
-> canonical-op map M_i (per-build opcode permutation) plus code tables.
Apply on B_j: decode B_j's tables with frozen M_i; S = position-wise
op-match rate against B_j's true ops (evaluator-extracted with the same
parser). No execution involved: failures are decoding mismatches
(misalignment / wrong handler mapping), never crashes.

Pre-registered predictions (docs/research/protocol-v2.md): self ~= 1.00
(extraction soundness, gate S >= 0.80); cross-seed ~= 0.00 (permuted
state space); cross-family ~= chance. Builds without VM tables yield
S undefined and are EXCLUDED (denominator rule), not scored as wins.

Canonical op space mirrors obfuscator/vm_dispatch.py::OPS. The parser
matches emitted template shapes (branch bodies / handler-table values);
if emission templates change, self-decode drops below the gate and the
run stops instead of producing numbers -- the gate is load-bearing.
"""
import ast

# Canonical op space: mirrors obfuscator/vm_dispatch.py::OPS exactly.
# LA-950: the pre-fix attack OPS tuple was a stale SUBSET of the emitter
# vocabulary -- ops outside it could never be classified at all.
try:
    from obfuscator.vm_dispatch import OPS as _EMITTER_OPS
    OPS = tuple(_EMITTER_OPS)
except Exception:
    OPS = ("CONST", "LOAD", "STORE", "ADD", "SUB", "MUL", "DIV", "MOD",
           "POW", "NEG", "NOT", "EQ", "NE", "LT", "LE", "GT", "GE",
           "BAND", "BOR", "BXOR", "LSH", "RSH", "FDIV", "INV", "POS",
           "IN", "NOTIN", "BUILD_DICT", "BUILD_SET",
           "PUSH_H", "POP_H", "MATCH_EXC", "RERAISE", "RAISE", "ITER",
           "BUILD_SLICE", "STORE_ATTR", "CALL_EX", "BUILD_LIST_EX",
           "BUILD_TUPLE_EX", "BUILD_SET_EX", "BUILD_DICT_EX",
           "IS", "ISNOT", "AND", "OR", "JMP", "JMP_FALSE", "POP", "RETURN",
           "DEL", "DEL_SUBSCR", "RANGE", "ITER_NEXT", "BUILD_TUPLE",
           "UNPACK", "BUILD_LIST", "IADD", "ISUB", "IMUL", "IDIV", "IMOD",
           "IPOW", "IBAND", "IBOR", "IBXOR", "ILSH", "IRSH", "IFDIV",
           "LOAD_GLOBAL", "STORE_GLOBAL", "DEL_GLOBAL", "LOAD_ATTR",
           "CALL", "LOAD_SUBSCR", "STORE_SUBSCR", "YIELD", "YIELD_FROM",
           "MAKE_CLOSURE", "FORMAT", "MAKE_CELL", "LOAD_CELL", "STORE_CELL",
           "DEL_CELL")

_BINOP = {ast.Add: "ADD", ast.Sub: "SUB", ast.Mult: "MUL",
          ast.Div: "DIV", ast.Mod: "MOD", ast.Pow: "POW",
          ast.BitAnd: "BAND", ast.BitOr: "BOR", ast.BitXor: "BXOR",
          ast.LShift: "LSH", ast.RShift: "RSH", ast.FloorDiv: "FDIV"}
_CMPOP = {ast.Eq: "EQ", ast.NotEq: "NE", ast.Lt: "LT", ast.LtE: "LE",
          ast.Gt: "GT", ast.GtE: "GE", ast.Is: "IS", ast.IsNot: "ISNOT",
          ast.In: "IN", ast.NotIn: "NOTIN"}
_BOOLOP = {ast.And: "AND", ast.Or: "OR"}

# VM-A in-place ops are emitted as operator-module calls
# (_stack.append(_nx_vmop.iadd(_a,_b))): the operator names are fixed
# by Python's operator module, so this mapping is exact.
_NX_VMOP = {"iadd": "IADD", "isub": "ISUB", "imul": "IMUL",
            "itruediv": "IDIV", "imod": "IMOD", "ipow": "IPOW",
            "iand": "IBAND", "ior": "IBOR", "ixor": "IBXOR",
            "ilshift": "ILSH", "irshift": "IRSH", "ifloordiv": "IFDIV"}


def _bi_name(func):
    """Resolve a call func node to its builtin spelling, or None.

    The b9533807 namespace-hygiene rewrite routes every free builtin
    reference in dispatcher support positions through the collision-free
    builtins carrier: `import builtins as _nxv_bi` (or `_nxv_bi_<n>` when
    the plain alias collides), so `getattr(...)` emits as
    `_nxv_bi.getattr(...)`.  Pre-hygiene artifacts use bare names.  A
    human analyst reads both as the same builtin -- the carrier alias is
    import-bound in the dispatcher prologue, so the attribute spelling is
    exactly as decodable as the bare one.
    """
    if isinstance(func, ast.Name):
        return func.id
    if (isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and (func.value.id == "_nxv_bi"
                 or func.value.id.startswith("_nxv_bi_"))):
        return func.attr
    return None


def _globals_staged_names(stmts):
    """Names assigned from a `globals()` call anywhere in these statements."""
    names = set()
    for sub in stmts:
        for node in ast.walk(sub):
            if (isinstance(node, ast.Assign)
                    and isinstance(node.value, ast.Call)
                    and _bi_name(node.value.func) == "globals"):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        names.add(t.id)
    return names


def _own_scope_nodes(func):
    """Yield every node in func's OWN frame scope.

    Nested def/lambda boundaries are pruned: the 7d848bd5 nested-unit
    architecture compiles payload nested defs into real nested VM
    dispatchers (`_vmd_N`) inside the outer unit, each with its own
    `_code` table and branch chain.  Walking through them would merge
    two units' emission numbers into one nonsense map -- they are
    extracted as their own functions instead (see extract()).
    """
    stack = list(ast.iter_child_nodes(func))
    while stack:
        cur = stack.pop()
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            continue
        yield cur
        stack.extend(ast.iter_child_nodes(cur))


def _is_pop(node):
    return (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr == "pop")


def _is_append(node):
    return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call)
            and isinstance(node.value.func, ast.Attribute)
            and isinstance(node.value.func.value, ast.Name)
            and node.value.func.value.id == "_stack"
            and node.value.func.attr == "append")


def _is_slots_subscript_store(stmt):
    return (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
            and isinstance(stmt.targets[0], ast.Subscript)
            and isinstance(stmt.targets[0].value, ast.Name)
            and stmt.targets[0].value.id == "_slots")


def _statement_level_role(stmts):
    """LA-950: statement-level roles, scanned TERMINAL-first.

    The pre-fix loops scanned body order and returned the first
    recognized shape anywhere -- junk/staging statements containing
    store/jump/append shapes could preempt the real body and
    misclassify the branch (e.g. `_slots[x]=[]` MAKE_CELL matched the
    bare store-to-slots shape and was misclassified STORE).  Emission
    puts the semantic effect LAST (before bookkeeping), so the scan
    runs in reverse and specific shapes are matched before the generic
    store shape.
    """
    for sub in reversed(stmts):
        # slice-assigns on slots must precede plain slots-stores:
        # STORE_CELL `_slots[...][:] = [_stack.pop()]` /
        # DEL_CELL `_slots[...][:] = []`
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Subscript)
                and isinstance(sub.targets[0].slice, ast.Slice)
                and isinstance(sub.targets[0].value, ast.Subscript)
                and isinstance(sub.targets[0].value.value, ast.Name)
                and sub.targets[0].value.value.id == "_slots"):
            if (isinstance(sub.value, ast.List) and not sub.value.elts):
                return "DEL_CELL"
            return "STORE_CELL"
    for sub in reversed(stmts):
        if _is_slots_subscript_store(sub):
            # MAKE_CELL: `_slots[...] = []` (empty-list cell creation)
            if (isinstance(sub.value, ast.List) and not sub.value.elts
                    and isinstance(sub.targets[0].slice, ast.Subscript)):
                return "MAKE_CELL"
            # DEL: `_slots[_di] = _missing`
            if (isinstance(sub.value, ast.Name)
                    and sub.value.id == "_missing"):
                return "DEL"
    for sub in reversed(stmts):
        # DEL_SUBSCR / DEL_GLOBAL: delete statements.  The emitted
        # DEL_GLOBAL body nests `del _g[_nm]` inside its `if _nm in _g`
        # guard, so deletes are found by walking, not by top-level scan.
        # The container is a temp staged from globals() (`_g=globals()`),
        # or the globals() call inline -- both spellings mean DEL_GLOBAL.
        for dnode in ast.walk(sub):
            if isinstance(dnode, ast.Delete):
                for tgt in dnode.targets:
                    if isinstance(tgt, ast.Subscript):
                        container = tgt.value
                        if (isinstance(container, ast.Call)
                                and _bi_name(container.func) == "globals"):
                            return "DEL_GLOBAL"
                        if (isinstance(container, ast.Name)
                                and container.id
                                in _globals_staged_names(stmts)):
                            return "DEL_GLOBAL"
                        return "DEL_SUBSCR"
    for sub in reversed(stmts):
        # RAISE / RERAISE: emission bodies are textually identical
        # (`raise _stack.pop()`); they are genuinely indistinguishable
        # by shape.  Both classify as RAISE on every extraction, so
        # self-decode stays consistent -- the ambiguity is declared in
        # VM_A_SHAPE_AMBIGUITIES machine-readably.
        if isinstance(sub, ast.Raise):
            return "RAISE"
    for sub in reversed(stmts):
        if isinstance(sub, ast.Assign) and len(sub.targets) == 1:
            tgt = sub.targets[0]
            # STORE_GLOBAL: `globals()[_nm] = _v` (bare or carrier form)
            if (isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Call)
                    and _bi_name(tgt.value.func) == "globals"):
                return "STORE_GLOBAL"
            # STORE_SUBSCR: `_o[_i] = _v` (plain-name container store,
            # never a slots/frame structure)
            if (isinstance(tgt, ast.Subscript)
                    and isinstance(tgt.value, ast.Name)
                    and tgt.value.id not in ("_slots",)
                    and not tgt.value.id.startswith("_code")):
                return "STORE_SUBSCR"
            # STORE_ATTR: setattr staging is a bare Call expression in
            # emission -- handled below; nothing here.
    for sub in reversed(stmts):
        # PUSH_H: append on the HANDLER stack `_hs`, not `_stack`
        if (isinstance(sub, ast.Expr) and isinstance(sub.value, ast.Call)
                and isinstance(sub.value.func, ast.Attribute)
                and isinstance(sub.value.func.value, ast.Name)
                and sub.value.func.value.id == "_hs"
                and sub.value.func.attr == "append"):
            return "PUSH_H"
        # POP_H: pop on the handler stack
        if (isinstance(sub, ast.Expr) and isinstance(sub.value, ast.Call)
                and isinstance(sub.value.func, ast.Attribute)
                and isinstance(sub.value.func.value, ast.Name)
                and sub.value.func.value.id == "_hs"
                and sub.value.func.attr == "pop"):
            return "POP_H"
    for sub in reversed(stmts):
        # STORE_ATTR: `setattr(_o, _code[_pc][1][1], _v)` bare call --
        # the operand is tag-typed (7d848bd5) but the role signal is the
        # setattr invocation, not the subscript depth.
        if (isinstance(sub, ast.Expr) and isinstance(sub.value, ast.Call)
                and _bi_name(sub.value.func) == "setattr"):
            return "STORE_ATTR"
    for sub in reversed(stmts):
        # LOAD_GLOBAL: body references `globals()` for the read path
        if (isinstance(sub, ast.Expr) or isinstance(sub, ast.Assign)):
            for node in ast.walk(sub):
                if (isinstance(node, ast.Call)
                        and _bi_name(node.func) == "globals"):
                    return "LOAD_GLOBAL"
    for sub in stmts:
        # BUILD_*_EX family: tuple-unpack staging `_m,_fl=_code[_pc][1]`
        # is unique to the extended builders + CALL_EX; the terminal
        # constructor/invocation distinguishes them.  The constructor is
        # resolved on the terminal append itself: post-hygiene emission
        # calls it through the builtins carrier (`_nxv_bi.list(_r)`), so
        # dump-text matching on `list(`/`tuple(`/`set(` sees nothing.
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Tuple)
                and isinstance(sub.value, ast.Subscript)):
            tail = ast.dump(ast.Module(body=stmts, type_ignores=[]))
            if "_kws" in tail or "format" in tail:
                continue  # CALL_EX / FORMAT carry their own analysis
            ctor = None
            for s2 in reversed(stmts):
                if _is_append(s2) and s2.value.args:
                    a = s2.value.args[0]
                    if isinstance(a, ast.Call):
                        ctor = _bi_name(a.func)
                        break
                    break
            if ctor == "set":
                return "BUILD_SET_EX"
            if ctor == "tuple":
                return "BUILD_TUPLE_EX"
            if ctor == "list":
                return "BUILD_LIST_EX"
            return "BUILD_DICT_EX"
    return None


# LA-950 machine-readable shape ambiguities: emission bodies that are
# textually identical across distinct opcodes cannot be distinguished
# by any artifact-only attacker.  They classify jointly; self-decode
# stays consistent because the same matcher runs on both sides.
VM_A_SHAPE_AMBIGUITIES = {
    "RAISE_RERAISE": "identical body `raise _stack.pop()`; classified jointly as RAISE",
}


def _match_a(stmts):
    """Match VM-A branch bodies by semantic roles, not exact shape.

    Composed legacy passes (junk insertion, MBA) add statements inside
    VM branches, so matching must find roles (store / jump / append-arg
    shape / distinctive calls) anywhere in the body instead of assuming
    the isolated-emission statement count.

    LA-950: statement-level roles (slice-assigns, deletes, raises,
    handler-stack ops, globals, extended builders) are matched FIRST
    with terminal-first priority; the generic shape loops below run
    after, so specific shapes can no longer be preempted by the bare
    store-to-slots shape.
    """
    if not stmts:
        return None
    role = _statement_level_role(stmts)
    if role is not None:
        return role
    for sub in stmts:
        # STORE: _slots[...] = _stack.pop()
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Subscript)
                and isinstance(sub.targets[0].value, ast.Name)
                and sub.targets[0].value.id == "_slots"):
            return "STORE"
        # JMP_FALSE before JMP: _pc = (... if ... else ...)
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Name)
                and sub.targets[0].id == "_pc"
                and isinstance(sub.value, ast.IfExp)):
            return "JMP_FALSE"
        # JMP: _pc = _code[_pc][1]
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Name)
                and sub.targets[0].id == "_pc"
                and isinstance(sub.value, ast.Subscript)):
            return "JMP"
        # RETURN: _ret = _stack.pop()
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Name)
                and sub.targets[0].id == "_ret"):
            return "RETURN"
    for sub in stmts:
        if _is_append(sub):
            args = sub.value.args
            if not args:
                continue
            arg = args[0]
            # Hardening A4: masked CONST arg is (t[0] ^ t[1]), possibly
            # wrapped in the type-checking IfExp the unmask template
            # emits. Exact shape: VM bodies are emitted after all
            # expression passes, so no MBA wrapping is possible here.
            # The unmask xor indexes the staged temp TWICE by constant --
            # both operands are Subscripts.  A payload BXOR appends
            # `_a ^ _b` (Name operands): classifying every BitXor as CONST
            # silently shadowed BXOR, so only the subscript-of-temp shape
            # counts as the unmask.
            xor_arg = arg
            if isinstance(arg, ast.IfExp):
                xor_arg = arg.body
            if (isinstance(xor_arg, ast.BinOp)
                    and isinstance(xor_arg.op, ast.BitXor)
                    and isinstance(xor_arg.left, ast.Subscript)
                    and isinstance(xor_arg.right, ast.Subscript)):
                return "CONST"
            if isinstance(arg, ast.Subscript):
                # LOAD indexes _slots[...] (value is the Name); CONST
                # indexes _code[_pc][1] (value is a Subscript).
                if (isinstance(arg.value, ast.Name)
                        and arg.value.id == "_slots"):
                    return "LOAD"
                if isinstance(arg.value, ast.Subscript):
                    return "CONST"
                # LOAD_CELL: append(_c[0]) where _c was staged from
                # _slots[...] -- the constant-indexed cell readout
                if (isinstance(arg.value, ast.Name)
                        and isinstance(arg.slice, ast.Constant)):
                    for prev in stmts:
                        if (isinstance(prev, ast.Assign)
                                and len(prev.targets) == 1
                                and isinstance(prev.targets[0], ast.Name)
                                and prev.targets[0].id == arg.value.id
                                and isinstance(prev.value, ast.Subscript)
                                and isinstance(prev.value.value, ast.Name)
                                and prev.value.value.id == "_slots"):
                            return "LOAD_CELL"
                # LOAD_SUBSCR: append(_o[_i]) -- subscript of a plain
                # staged container variable (never slots/code indexing)
                if (isinstance(arg.value, ast.Name)
                        and arg.value.id not in ("_slots", "_code")
                        and isinstance(arg.slice, ast.Name)):
                    return "LOAD_SUBSCR"
                return "CONST"
            if isinstance(arg, ast.Name):
                # Staged LOAD: `_v = _slots[...]` earlier in the body,
                # then `_stack.append(_v)` (the unbound-local check
                # sits between them). The staging assignment shape is
                # unique to LOAD: no other branch loads a slot into a
                # temporary and appends that temporary.
                for prev in stmts:
                    if (isinstance(prev, ast.Assign)
                            and len(prev.targets) == 1
                            and isinstance(prev.targets[0], ast.Name)
                            and prev.targets[0].id == arg.id
                            and isinstance(prev.value, ast.Subscript)
                            and isinstance(prev.value.value, ast.Name)
                            and prev.value.value.id == "_slots"):
                        return "LOAD"
            if isinstance(arg, ast.Call):
                # In-place ops route through the operator module:
                # _stack.append(_nx_vmop.iadd(_a,_b)).
                if (isinstance(arg.func, ast.Attribute)
                        and isinstance(arg.func.value, ast.Name)
                        and arg.func.value.id == "_nx_vmop"
                        and arg.func.attr in _NX_VMOP):
                    return _NX_VMOP[arg.func.attr]
                # Builtin-constructor/call roles: post-b9533807 emission
                # spells every builtin through the `_nxv_bi` carrier
                # attribute; pre-hygiene artifacts use bare names.  Both
                # resolve through _bi_name to one spelling.
                _bi = _bi_name(arg.func)
                if _bi is not None:
                    # BUILD_TUPLE/BUILD_LIST/RANGE are distinguished by
                    # the OUTER constructor call in the append, never by
                    # the presence of a nested range(): the build bodies
                    # contain `range(_m)` inside their comprehension, so
                    # first-call-in-walk-order classification is fragile.
                    if _bi == "tuple":
                        return "BUILD_TUPLE"
                    if _bi == "list":
                        return "BUILD_LIST"
                    if (_bi == "iter" and arg.args
                            and isinstance(arg.args[0], ast.Call)
                            and _bi_name(arg.args[0].func) == "range"):
                        return "RANGE"
                    # LA-950: full-vocabulary distinctive-call roles
                    if _bi == "iter":
                        return "ITER"
                    if _bi == "slice":
                        return "BUILD_SLICE"
                    if _bi == "set":
                        return "BUILD_SET"
                    if _bi == "dict":
                        return "BUILD_DICT"
                    if _bi == "getattr":
                        return "LOAD_ATTR"
                    if _bi == "format":
                        return "FORMAT"
                    if _bi == "isinstance":
                        return "MATCH_EXC"
                # MAKE_CLOSURE: `_vmfacs[_ix](*_stack.pop())` -- the func
                # is a factory-table subscript, never a popped callable
                if (isinstance(arg.func, ast.Subscript)
                        and isinstance(arg.func.value, ast.Name)
                        and arg.func.value.id == "_vmfacs"):
                    return "MAKE_CLOSURE"
                # CALL / CALL_EX: starred invocation of the popped callable
                if arg.keywords:
                    return "CALL_EX"
                if any(isinstance(a, ast.Starred) for a in arg.args):
                    return "CALL"
            if isinstance(arg, ast.Yield):
                return "YIELD"
            if isinstance(arg, ast.YieldFrom):
                return "YIELD_FROM"
            if isinstance(arg, ast.UnaryOp):
                if isinstance(arg.op, ast.Not):
                    return "NOT"
                if isinstance(arg.op, ast.USub):
                    return "NEG"
                if isinstance(arg.op, ast.UAdd):
                    return "POS"
                if isinstance(arg.op, ast.Invert):
                    return "INV"
            # Comparisons are Compare nodes, not BinOps: classifying
            # them through the binop table silently dropped every
            # EQ/NE/LT/... branch to the pop fallback.
            if (isinstance(arg, ast.Compare) and len(arg.ops) == 1
                    and type(arg.ops[0]) in _CMPOP):
                return _CMPOP[type(arg.ops[0])]
            if isinstance(arg, ast.BinOp) and type(arg.op) in _BINOP:
                return _BINOP[type(arg.op)]
            if isinstance(arg, ast.BoolOp) and type(arg.op) in _BOOLOP:
                return _BOOLOP[type(arg.op)]
    for sub in stmts:
        # Hardening A4 fallback: masked CONST stages `_t = _code[_pc][1]`
        # (Name target, double-subscript value) before the unmasking
        # append.  This scan is a FALLBACK only: it runs after the
        # append analysis because the staging shape alone is not
        # distinctive -- tag-typed reference operands (7d848bd5) stage
        # `_nm = _code[_pc][1][1]` in LOAD/STORE/DEL_GLOBAL bodies,
        # MAKE_CLOSURE stages `_ix = _code[_pc][1]`, FORMAT stages
        # `_cv = _code[_pc][1]`.  What makes the shape a CONST is the
        # xor-unmask use of the staged temp (`_t[0] ^ _t[1]`); without
        # it the staging means something else entirely.
        if (isinstance(sub, ast.Assign) and len(sub.targets) == 1
                and isinstance(sub.targets[0], ast.Name)
                and sub.targets[0].id not in ("_pc", "_m")
                and isinstance(sub.value, ast.Subscript)
                and isinstance(sub.value.value, ast.Subscript)):
            _tname = sub.targets[0].id
            for node in ast.walk(ast.Module(body=stmts, type_ignores=[])):
                if (isinstance(node, ast.BinOp)
                        and isinstance(node.op, ast.BitXor)
                        and isinstance(node.left, ast.Subscript)
                        and isinstance(node.right, ast.Subscript)
                        and isinstance(node.left.value, ast.Name)
                        and node.left.value.id == _tname
                        and isinstance(node.right.value, ast.Name)
                        and node.right.value.id == _tname):
                    return "CONST"
    blob_stmts = list(stmts)
    for sub in blob_stmts:
        for node in ast.walk(sub):
            if isinstance(node, ast.Try):
                return "ITER_NEXT"
    blob = ast.dump(ast.Module(body=blob_stmts, type_ignores=[]))
    if "too many values to unpack" in blob:
        return "UNPACK"
    # POP is exact: after `_pc += 1` bookkeeping is stripped, the branch
    # is exactly `_stack.pop()` expression statements. Anything else
    # (arithmetic bodies also contain bare pop CALLS inside their pop
    # staging assigns) is NOT a pop: classifying by the mere presence of
    # a pop call misclassified every unrecognized branch as POP, so the
    # gate kept passing on garbage maps. Unmatched shapes return None
    # and fail the gate loudly instead.
    saw_pop = False
    for sub in blob_stmts:
        if (isinstance(sub, ast.Expr) and _is_pop(sub.value)
                and isinstance(sub.value.func.value, ast.Name)
                and sub.value.func.value.id == "_stack"
                and not sub.value.args):
            saw_pop = True
        else:
            return None
    return "POP" if saw_pop else None


# VM-B handler-table values -> canonical op.
# LA-950: the pre-fix tables covered a fraction of the emission
# vocabulary -- every other handler fell to unmatched while extraction
# still reported success.  Tables now mirror the emitter's complete
# handler inventory (obfuscator/vm_dispatch.py::emit_vm_b).
_B_DIRECT = {
    "_h_const": "CONST", "_h_load": "LOAD", "_h_store": "STORE",
    "_h_neg": "NEG", "_h_not": "NOT", "_h_jmp": "JMP",
    "_h_jfalse": "JMP_FALSE", "_h_pop": "POP", "_h_ret": "RETURN",
    "_h_range": "RANGE", "_h_next": "ITER_NEXT",
    "_h_buildtuple": "BUILD_TUPLE", "_h_unpack": "UNPACK",
    "_h_buildlist": "BUILD_LIST",
    "_h_call": "CALL", "_h_callex": "CALL_EX",
    "_h_del": "DEL", "_h_delsubscr": "DEL_SUBSCR",
    "_h_delglobal": "DEL_GLOBAL", "_h_delcell": "DEL_CELL",
    "_h_loadsubs": "LOAD_SUBSCR", "_h_storesubs": "STORE_SUBSCR",
    "_h_inv": "INV", "_h_pos": "POS",
    "_h_builddict": "BUILD_DICT", "_h_buildset": "BUILD_SET",
    "_h_pushh": "PUSH_H", "_h_poph": "POP_H",
    "_h_match": "MATCH_EXC", "_h_reraise": "RERAISE",
    "_h_raiseop": "RAISE", "_h_iter": "ITER", "_h_slice": "BUILD_SLICE",
    "_h_storeattr": "STORE_ATTR", "_h_loadattr": "LOAD_ATTR",
    "_h_makeclosure": "MAKE_CLOSURE", "_h_format": "FORMAT",
    "_h_builddictex": "BUILD_DICT_EX",
    "_h_loadglobal": "LOAD_GLOBAL", "_h_storeglobal": "STORE_GLOBAL",
    "_h_makecell": "MAKE_CELL", "_h_loadcell": "LOAD_CELL",
    "_h_storecell": "STORE_CELL",
}
_B_WORKER = {
    "_h_arith": {"add": "ADD", "sub": "SUB", "mul": "MUL", "div": "DIV",
                 "mod": "MOD", "pow": "POW", "band": "BAND", "bor": "BOR",
                 "bxor": "BXOR", "lsh": "LSH", "rsh": "RSH", "fdiv": "FDIV"},
    # VM-B routes in-place ops through a separate parametrized worker
    # using the SAME selector words as _h_arith; the worker identity,
    # not the word, carries the in-place semantics.
    "_h_inplace": {"add": "IADD", "sub": "ISUB", "mul": "IMUL",
                   "div": "IDIV", "mod": "IMOD", "pow": "IPOW",
                   "band": "IBAND", "bor": "IBOR", "bxor": "IBXOR",
                   "lsh": "ILSH", "rsh": "IRSH", "fdiv": "IFDIV"},
    "_h_cmp": {"eq": "EQ", "ne": "NE", "lt": "LT", "le": "LE",
               "gt": "GT", "ge": "GE", "is": "IS", "isnot": "ISNOT",
               "in": "IN", "notin": "NOTIN"},
    "_h_bool": {"and": "AND", "or": "OR"},
}

# Extended-builder lambdas carry the constructor as a NAME default
# (`_c=list`/`tuple`/`set`), not a string word.
_B_BUILDEX_CTOR = {"list": "BUILD_LIST_EX", "tuple": "BUILD_TUPLE_EX",
                   "set": "BUILD_SET_EX"}

_VM_A_MARKS = ("while _pc", "elif _op")
_VM_B_MARKS = ("_handlers",)


def _op_test_number(test):
    """If test is `_op == <int>` return the int, else None."""
    if (isinstance(test, ast.Compare) and len(test.ops) == 1
            and isinstance(test.ops[0], ast.Eq)
            and isinstance(test.left, ast.Name) and test.left.id == "_op"
            and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and isinstance(test.comparators[0].value, int)):
        return test.comparators[0].value
    return None


def _code_table_of(func_node):
    """Dispatcher-bound emission-number sequence, or None.

    LA-952: the pre-fix accepted the first tuple assignment to ``_code`` or
    ``_c`` in scope, so a decoy table could shadow the stream the dispatcher
    actually executes.  Candidate tables are now validated against observed
    dispatcher use (indexed by ``_pc`` or the VM-B program-counter slot).
    Ambiguous, duplicate, or unreferenced tables fail closed as unparseable
    rather than being misdecoded.
    """
    own = list(_own_scope_nodes(func_node))

    def _tuple_nums(assign):
        nums = []
        for elt in assign.value.elts:
            if (isinstance(elt, ast.Tuple) and len(elt.elts) == 2
                    and isinstance(elt.elts[0], ast.Constant)
                    and isinstance(elt.elts[0].value, int)):
                nums.append(elt.elts[0].value)
            else:
                return None
        return nums or None

    candidates = []
    for sub in own:
        if not (isinstance(sub, ast.Assign)
                and isinstance(sub.value, ast.Tuple)):
            continue
        for target in sub.targets:
            if isinstance(target, ast.Name) and target.id in ("_code", "_c"):
                nums = _tuple_nums(sub)
                if nums:
                    candidates.append({"name": target.id, "nums": nums,
                                       "lineno": getattr(sub, "lineno", 0)})
    if not candidates:
        return None
    names = [c["name"] for c in candidates]
    if len(set(names)) != len(names):
        return None  # rebinding/duplicate tables: ambiguity is invalid evidence

    def _dispatcher_index(node):
        if isinstance(node, ast.Name) and node.id == "_pc":
            return True
        return (isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name) and node.value.id == "_st"
                and isinstance(node.slice, ast.Constant)
                and node.slice.value == 3)

    scores = {c["name"]: 0 for c in candidates}
    for node in own:
        if (isinstance(node, ast.Subscript)
                and isinstance(node.value, ast.Name)
                and node.value.id in scores
                and _dispatcher_index(node.slice)):
            scores[node.value.id] += 1
    best_score = max(scores.values())
    if best_score <= 0:
        return None
    best = [c for c in candidates if scores[c["name"]] == best_score]
    if len(best) != 1:
        return None
    return best[0]["nums"]

def _parse_a(func_node, source):
    """VM-A function -> (emit_numbers, num2op, unmatched)."""
    branches = []  # (number, body_stmt_list)
    for sub in _own_scope_nodes(func_node):
        if not isinstance(sub, ast.If):
            continue
        num = _op_test_number(sub.test)
        if num is None:
            continue
        branches.append((num, list(sub.body)))
    table = _code_table_of(func_node)
    if table is None or not branches:
        return None
    num2op, unmatched = {}, 0
    for num, body in branches:
        # Strip trailing `_pc += 1` bookkeeping before matching. The
        # emission is an augmented assignment (`_pc += 1` parses to
        # AugAssign, not Expr(BinOp)); the previous check never matched
        # anything, leaving bookkeeping noise in every branch body.
        while body:
            last = body[-1]
            if (isinstance(last, ast.AugAssign)
                    and isinstance(last.target, ast.Name)
                    and last.target.id == "_pc"
                    and isinstance(last.op, ast.Add)
                    and isinstance(last.value, ast.Constant)
                    and last.value.value == 1):
                body = body[:-1]
            else:
                break
        op = _match_a(body)
        if op is None:
            unmatched += 1
        elif num in num2op and num2op[num] != op:
            return None  # conflicting map: unparseable, fail loud
        else:
            num2op[num] = op
    return table, num2op, unmatched


def _lambda_target(elt):
    """Map a _handlers dict value to a canonical op, or None."""
    if isinstance(elt, ast.Name):
        return _B_DIRECT.get(elt.id)
    if (isinstance(elt, ast.Lambda) and elt.args.defaults
            and isinstance(elt.body, ast.Call)
            and isinstance(elt.body.func, ast.Name)):
        # extended builders: `_h_buildex(st, _c)` with the constructor
        # as a default (_c=list/tuple/set) -- bare or carrier spellings
        if elt.body.func.id == "_h_buildex":
            w = elt.args.defaults[0]
            if isinstance(w, ast.Name):
                return _B_BUILDEX_CTOR.get(w.id)
            return _B_BUILDEX_CTOR.get(_bi_name(w) or "")
        worker = _B_WORKER.get(elt.body.func.id)
        w = elt.args.defaults[0]
        if worker is not None and isinstance(w, ast.Constant):
            return worker.get(w.value)
    return None


def _parse_b(func_node, source):
    """VM-B function -> (emit_numbers, num2op, unmatched).

    Generator units handle YIELD/YIELD_FROM inline in the dispatcher
    loop (`if _op == N: _st[1].append((yield ...))`), never through the
    `_handlers` table -- VM-B executes yields in the dispatcher frame
    itself because handler calls cannot suspend.  Those branches are as
    readable to an analyst as the handler entries, so they are part of
    the extracted map.
    """
    del source
    table = _code_table_of(func_node)
    num2op, unmatched, found = {}, 0, False
    for sub in _own_scope_nodes(func_node):
        if (isinstance(sub, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == "_handlers"
                        for t in sub.targets)
                and isinstance(sub.value, ast.Dict)):
            found = True
            for k, v in zip(sub.value.keys, sub.value.values):
                if not (isinstance(k, ast.Constant)
                        and isinstance(k.value, int)):
                    return None
                op = _lambda_target(v)
                if op is None:
                    unmatched += 1
                elif k.value in num2op and num2op[k.value] != op:
                    return None
                else:
                    num2op[k.value] = op
    for sub in _own_scope_nodes(func_node):
        if not isinstance(sub, ast.If):
            continue
        num = _op_test_number(sub.test)
        if num is None:
            continue
        op = None
        for node in ast.walk(ast.Module(body=list(sub.body), type_ignores=[])):
            if isinstance(node, ast.YieldFrom):
                op = "YIELD_FROM"
                break
            if isinstance(node, ast.Yield):
                op = "YIELD"
                break
        if op is None:
            continue
        found = True
        if num in num2op and num2op[num] != op:
            return None
        num2op[num] = op
    if table is None or not found or not num2op:
        return None
    return table, num2op, unmatched


def detect_family(func_seg):
    """Detect VM family from executable AST structure, not raw substrings.

    LA-952: lexical marker checks were spoofed by comments/strings and
    silently preferred VM-A whenever both marker families occurred.  The
    result is now structural and ``both`` is explicit ambiguous evidence.
    """
    try:
        tree = ast.parse(func_seg)
    except (SyntaxError, ValueError):
        return None
    has_a_loop = has_a_branch = False
    has_b_binding = has_b_dispatch = False
    for node in ast.walk(tree):
        if isinstance(node, ast.While):
            if any(isinstance(n, ast.Name) and n.id == "_pc"
                   for n in ast.walk(node.test)):
                has_a_loop = True
        elif isinstance(node, ast.If):
            if any(isinstance(n, ast.Name) and n.id == "_op"
                   for n in ast.walk(node.test)):
                has_a_branch = True
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id == "_handlers" for t in targets):
                has_b_binding = True
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "_handlers"):
            has_b_dispatch = True
        elif (isinstance(node, ast.Subscript)
              and isinstance(node.value, ast.Name)
              and node.value.id == "_handlers"):
            has_b_dispatch = True
    has_a = has_a_loop and has_a_branch
    has_b = has_b_binding and has_b_dispatch
    if has_a and has_b:
        return "both"
    if has_a:
        return "a"
    if has_b:
        return "b"
    return None


def _vm_units(tree, source):
    """All VM dispatcher units in the artifact, as (qualname, node, family).

    Scans recursively: the 7d848bd5 nested-unit architecture emits payload
    nested defs as real nested dispatchers (`_vmd_N`) INSIDE the outer
    unit, and class methods virtualize inside their class body.  A human
    analyst reading the artifact sees every one of them -- extraction
    that stops at module level silently drops those instruction streams
    from the measurement.  Qualnames are the artifact-observable dotted
    path (`outer._vmd_0`): nested impl names repeat across different
    outer functions, so the bare name is not a unique key.
    """
    units = []

    def _scan(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qual = ("%s.%s" % (prefix, child.name)) if prefix else child.name
                try:
                    seg = ast.get_source_segment(source, child) or ""
                except Exception:
                    seg = ""
                fam = detect_family(seg)
                if fam is not None:
                    units.append((qual, child, fam))
                _scan(child, qual)
            elif isinstance(child, ast.ClassDef):
                qual = ("%s.%s" % (prefix, child.name)) if prefix else child.name
                _scan(child, qual)
            else:
                _scan(child, prefix)

    _scan(tree, "")
    return units


def extract(source):
    """Parse all VM functions.

    Maps are PER FUNCTION: the pipeline derives the opcode permutation
    from (vm_seed, family, function name), so each virtualized function
    has its own encoding. There is no build-level map; merging maps
    across functions is a category error (caught during development as
    phantom `cross-func-map-conflict`s).  Nested units (`_vmd_N`) share
    their outermost function's encoding but carry their own `_code`
    tables, so each is extracted as its own entry keyed by qualified
    artifact path, with branch scanning pruned to the unit's own scope.

    Returns {"ok": True, "functions": {name: {"numbers", "true_ops",
    "map", "family"}}} or {"ok": False, "reason": ...}.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return {"ok": False, "reason": "unparseable: %s" % e}
    funcs = {}
    for qual, node, fam in _vm_units(tree, source):
        if fam == "both":
            return {"ok": False,
                    "reason": "ambiguous-vm-family-markers: %s" % qual}
        parsed = (_parse_a(node, source) if fam == "a"
                  else _parse_b(node, source) if fam == "b" else None)
        if parsed is None:
            return {"ok": False,
                    "reason": "unparseable-vm-func: %s" % qual}
        table, num2op, unmatched = parsed
        true_ops = []
        for num in table:
            if num not in num2op:
                return {"ok": False,
                        "reason": "table-op-missing-from-map: %s" % qual}
            true_ops.append(num2op[num])
        funcs[qual] = {"numbers": list(table), "true_ops": true_ops,
                       "map": dict(num2op), "family": fam,
                       "unmatched": unmatched}
    if not funcs:
        return {"ok": False, "reason": "no-vm-functions"}
    # LA-951: unmatched branch bodies were recorded per function but
    # never affected extraction success or downstream scoring -- unused
    # unparsed opcodes could be absent from the map while self-decoding
    # still reported success, making the sanity gate vacuous exactly
    # when extraction was weakest.  Extraction now surfaces the
    # aggregate unmatched count and a machine-readable partial_map
    # flag; consumers must treat partial maps as degraded evidence.
    unmatched_total = sum(f.get("unmatched", 0) for f in funcs.values())
    return {"ok": True, "functions": funcs,
            "unmatched_total": unmatched_total,
            "partial_map": unmatched_total > 0}


def align(ext_i, ext_j):
    """Align B_j functions to B_i functions by artifact-observable shape.

    LA-948: the previous alignment compared TRUE-OP sequences -- the
    very ground truth the modeled attacker is trying to recover, which
    no artifact-only attacker possesses.  Alignment now uses only what
    is extractable from the artifact itself: the instruction-stream
    length (the count of table entries a function carries).  This is a
    genuinely weaker, honest capability: same-length collisions are
    ambiguous and ambiguous/unmatched functions are reported in the
    returned miss list so callers MUST penalize them rather than omit
    them.  Returns (pairs, missed) where pairs is {j_name: i_name} and
    missed is the list of unalignable j functions.
    """
    # Verified on committed calc builds: virtualized names (_nx_*) are
    # stable across seeds of a family and present in the artifact text,
    # so exact name matching is the honest artifact-only capability.
    # Length shape is weaker and ambiguous (observed 3 distinct lengths
    # over 4 functions); names govern.  Anything unmatched is missed
    # and MUST be penalized by the caller.
    pairs, missed = {}, []
    for jname in ext_j["functions"]:
        if jname in ext_i["functions"]:
            pairs[jname] = jname
        else:
            missed.append(jname)
    return pairs, missed


def decode_score(target_source, ext_i):
    """S(B_j | P_i): mean position-wise op-match rate over aligned pairs.

    Decodes each aligned B_j function with the frozen per-function map
    from B_i and compares against B_j's true ops. Returns
    (S, n_aligned, n_total, n_positions) or (None, 0, n, 0) when
    nothing aligns / no VM tables (caller excludes under the
    denominator rule).
    """
    ext_j = extract(target_source)
    if not ext_j["ok"]:
        return None, 0, 0, 0
    n_total = len(ext_j["functions"])
    pairs, missed = align(ext_i, ext_j)
    hits, total = 0, 0
    # LA-948: unalignable functions are penalized, not omitted -- every
    # position of every missed function counts as a miss.
    for jname in missed:
        total += len(ext_j["functions"][jname]["numbers"])
    for jname, iname in pairs.items():
        fj = ext_j["functions"][jname]
        mi = ext_i["functions"][iname]["map"]
        # LA-949: zip truncates to the shorter sequence, hiding truncated
        # or misaligned tables.  Positions are counted to the LONGER
        # length; entries missing on either side are misses.
        nums, tops = fj["numbers"], fj["true_ops"]
        for pos in range(max(len(nums), len(tops))):
            total += 1
            num = nums[pos] if pos < len(nums) else None
            true_op = tops[pos] if pos < len(tops) else None
            if num is not None and true_op is not None and mi.get(num) == true_op:
                hits += 1
    if total == 0:
        return None, 0, n_total, 0
    return hits / total, len(pairs), n_total, total


def self_score(source):
    """S(B_j | P_j): decode with the build's own maps. Gate: >= 0.80.

    LA-951: the status is "partial-map" when any branch body failed
    role matching -- a perfect positional decode over an incomplete
    opcode map is degraded evidence, not a clean sanity pass.
    """
    ext = extract(source)
    if not ext["ok"]:
        return None, 0, 0, ext["reason"]
    s, n_al, n_tot, npos = decode_score(source, ext)
    if s is None:
        return None, 0, n_tot, "no-aligned-pairs"
    status = "partial-map" if ext.get("partial_map") else "ok"
    return s, npos, n_tot, status
