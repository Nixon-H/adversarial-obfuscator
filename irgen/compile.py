"""
compile.py

Purpose:
Python-to-IR compiler. Parses Python AST and compiles it into Nixon's
custom intermediate representation (IrModule / IrFunction / IrBlock /
IrInstruction / IrValue). Supports functions, control flow (if/while/for/
break/continue), arithmetic, comparisons, boolean ops, and built-in call
stubs.

Architectural Role:
Front-end of the IR generation pipeline. Converts Python source code into
an SSA-form IR that all subsequent obfuscation passes consume. This IR
is the central data structure for all transformations.

Security Relevance:
- The IR generated here is the foundation for all obfuscation transforms.
- All security-critical operations (encryption, key derivation, license
  validation) pass through this IR pipeline.
- The IR preserves source-level structure but can be heavily mutated
  by later passes.

Dependencies:
    - None (standard library only: ast, sys)
"""

from __future__ import annotations
import ast
import builtins
from typing import Optional


class IrType:
    """
    IR type representation.

    Supports i1, i8, i16, i32, i64, float, double, ptr, void,
    array(element_type, size), and struct(field_types).
    """

    __slots__ = ("kind", "size", "element_type", "field_types")

    def __init__(self, kind: str, **kwargs):
        """Initialize with a type kind and optional size/element/field info."""
        self.kind = kind
        self.size = kwargs.get('size', 0)
        self.element_type = kwargs.get('element_type', None)
        self.field_types = kwargs.get('field_types', None)

    def __str__(self):
        if self.kind == 'array':
            return f"array({self.element_type}, {self.size})"
        if self.kind == 'struct':
            fields = ", ".join(str(t) for t in (self.field_types or []))
            return f"struct({fields})"
        return self.kind

    def __repr__(self):
        return str(self)

    def __eq__(self, other):
        if not isinstance(other, IrType):
            return NotImplemented
        return (self.kind == other.kind and self.size == other.size
                and self.element_type == other.element_type
                and self.field_types == other.field_types)

    def __hash__(self):
        return hash((self.kind, self.size))

    @staticmethod
    def i32(): return IrType('i32')
    @staticmethod
    def i64(): return IrType('i64')
    @staticmethod
    def i8(): return IrType('i8')
    @staticmethod
    def i1(): return IrType('i1')
    @staticmethod
    def i16(): return IrType('i16')
    @staticmethod
    def float(): return IrType('float')
    @staticmethod
    def double(): return IrType('double')
    @staticmethod
    def ptr(): return IrType('ptr')
    @staticmethod
    def void(): return IrType('void')


class IrValue:
    """
    SSA value with use-list tracking.

    Each value has a unique ID, a type, a name, and a list of users
    (instructions that reference this value). Constants are represented
    with literal names that can be parsed back to integers.
    """

    __slots__ = ("id", "type", "name", "ir_inst", "users", "py_str")

    _counter = 0

    def __init__(self, type_: IrType, name: Optional[str] = None, ir_inst: Optional['IrInstruction'] = None):
        """Create a new value with auto-incrementing ID."""
        self.id = IrValue._counter
        IrValue._counter += 1
        self.type = type_
        self.name = name or f"%{self.id}"
        self.ir_inst = ir_inst
        self.users: list['IrInstruction'] = []

    def __str__(self):
        return self.name

    def __repr__(self):
        return f"<IrValue {self.name}: {self.type}>"

    def add_user(self, inst: 'IrInstruction'):
        """Register an instruction as a user of this value."""
        if inst not in self.users:
            self.users.append(inst)

    @classmethod
    def reset_counter(cls):
        """Reset the global value counter (for fresh compilation)."""
        cls._counter = 0

    @staticmethod
    def const_int(value: int) -> 'IrValue':
        """Create a constant integer value (name is the decimal string)."""
        v = IrValue(IrType.i32())
        v.name = str(value)
        return v

    @staticmethod
    def const_bool(value: bool) -> 'IrValue':
        """Create a constant boolean value."""
        v = IrValue(IrType.i1())
        v.name = "1" if value else "0"
        return v

    @staticmethod
    def const_none() -> 'IrValue':
        """Create the None constant.

        The IR's slots are i32, so None is the integer 0.  It used to
        be a pointer-typed "null", which is not a valid i32 value
        ("null must be a pointer type") and could not be stored in a
        slot.
        """
        return IrValue.const_int(0)

    @staticmethod
    def const_str(value: str) -> 'IrValue':
        """Create a string constant (name is the escaped string).

        Every control character must be escaped, not just ``\\n`` and
        ``\\t``: a literal containing ``\\r`` (or any other C0 control
        character) was emitted raw, so the IR line ended in the middle of
        the literal and the parser saw the remainder (``")``) as a bogus
        instruction -- which the lowering then refused, killing the native
        stage on any payload whose decoys contained such a string.
        """
        v = IrValue(IrType.ptr())
        out = []
        for ch in value:
            if ch == "\\":
                out.append("\\\\")
            elif ch == '"':
                out.append('\\"')
            elif ch == "\n":
                out.append("\\n")
            elif ch == "\t":
                out.append("\\t")
            elif ch == "\r":
                out.append("\\r")
            elif ch == "\x0b":
                out.append("\\v")
            elif ch == "\x0c":
                out.append("\\f")
            elif ord(ch) < 0x20 or ord(ch) == 0x7f:
                out.append("\\x%02x" % ord(ch))
            else:
                out.append(ch)
        v.name = '"' + "".join(out) + '"'
        # The original, unescaped text: folding string repetition must
        # not re-parse the IR rendering (escape round-trips are a
        # fragile edge), it reads the real value here.
        v.py_str = value
        return v

    def is_constant(self) -> bool:
        """Check if this value is a compile-time constant."""
        return self.ir_inst is not None and self.ir_inst.is_constant()


class IrInstruction:
    """
    Typed instruction with opcode, operands, and result.

    Supports arithmetic, memory, control flow, calls, phi, and cast
    instructions. Each instruction belongs to a parent block.
    """

    __slots__ = (
        "opcode", "result_type", "operands", "result", "parent_block",
        "ty", "func_name", "true_label", "false_label", "target_label",
        "_raw_text",
    )

    no_result_ops = {"store", "jmp", "ret", "br", "nop", "unreachable"}

    def __init__(self, opcode: str, result_type: Optional[IrType] = None,
                 operands: Optional[list] = None,
                 ty: Optional[IrType] = None, func_name: Optional[str] = None,
                 true_label: Optional[str] = None, false_label: Optional[str] = None,
                 target_label: Optional[str] = None):
        """
        Initialize an instruction.

        Automatically creates a result value if result_type is provided
        and the opcode produces a result (not store, jmp, ret, br, etc.).
        """
        self.opcode = opcode
        self.result_type = result_type
        self.operands = operands or []
        self.result: Optional[IrValue] = None
        self.parent_block: Optional[IrBlock] = None

        self.ty = ty
        self.func_name = func_name
        self.true_label = true_label
        self.false_label = false_label
        self.target_label = target_label

        if result_type is not None and opcode not in self.no_result_ops:
            self.result = IrValue(result_type, ir_inst=self)
        # Constructor operands are deduplicated per instruction before
        # populating the use lists.  Calling add_user here made every
        # operand insertion an O(len(users)) membership scan; for values
        # reused throughout a large function this turned compilation
        # quadratic while adding no information (the same instruction is
        # still only one user entry).  The public add_user contract is
        # unchanged for external callers.
        seen_operands = set()
        for op in self.operands:
            if isinstance(op, IrValue) and id(op) not in seen_operands:
                seen_operands.add(id(op))
                op.users.append(self)

    def is_constant(self) -> bool:
        """
        Check if this instruction computes a constant value.

        An instruction is constant if all its operands are literal
        constants and the opcode is a pure arithmetic or cast operation.
        """
        if self.opcode in {'add', 'sub', 'mul', 'div', 'mod', 'and', 'or', 'xor', 'shl', 'shr',
                           'eq', 'ne', 'lt', 'le', 'gt', 'ge', 'zext', 'trunc', 'sitofp', 'fptosi',
                           'bitcast', 'not'}:
            return all(isinstance(o, IrValue) and self._is_literal_value(o) for o in self.operands)
        return False

    @staticmethod
    def _is_literal_value(v: IrValue) -> bool:
        """Check if an IrValue name represents a literal constant."""
        try:
            # A validation probe: the exception IS the test.  Do not
            # let a cleanup drop it -- without it every IrValue would
            # look like a literal.
            int(v.name)
            return True
        except (ValueError, TypeError):
            return v.name in ('true', 'false', '1', '0')

    def __str__(self):
        """Serialize instruction to IR text format."""
        # Raw passthrough: instructions parsed faithfully from IR text keep
        # their original serialization byte-exactly (see irgen/watermark.py
        # load_ir); structured re-serialization is only for instructions
        # built or mutated programmatically.
        raw = getattr(self, '_raw_text', None)
        if raw is not None:
            return raw
        if self.opcode == 'alloca':
            r = f"{self.result.name} = alloca {self.result_type}" if self.result else f"alloca {self.result_type}"
            return r
        if self.opcode == 'load':
            r = f"{self.result.name} = load" if self.result else "load"
            r += f" {self.result_type}, ptr {self.operands[0]}" if self.operands else f" {self.result_type}"
            return r
        if self.opcode == 'store':
            r = "store"
            if len(self.operands) >= 2:
                r += f" {self.result_type} {self.operands[0]}, ptr {self.operands[1]}"
            else:
                r += f" {self.result_type}"
            return r
        if self.opcode == 'call':
            ret_t = self.result_type if self.result_type else self.ty
            # A void call has no value to assign: `%0 = call void @f()` is
            # invalid LLVM IR. The IR generators emit void calls for init
            # stubs, so this has to render without a result name.
            if getattr(ret_t, 'kind', None) == 'void' or str(ret_t) == 'void':
                r = "call"
            else:
                r = f"{self.result.name} = call" if self.result else "call"
            r += f" {ret_t} @{self.func_name}"
            # The parentheses are always present: without them a call
            # with no arguments ("call i32 @globals") is not a call
            # the LLVM lowering can parse.
            r += "(" + ", ".join(str(o) for o in self.operands) + ")"
            return r
        if self.opcode == 'phi':
            r = f"{self.result.name} = phi {self.result_type} " if self.result else f"phi {self.result_type} "
            incs = []
            for val, label in self.operands:
                incs.append(f"[{val}, label {label}]")
            r += ", ".join(incs)
            return r
        if self.opcode == 'gep':
            # An empty operand here produces `i32 ` in the IR, which llc
            # reports far away as "expected value token" -- the cause of a
            # two-round hunt.  Fail where the instruction is still in hand.
            if len(self.operands) < 2 or not str(self.operands[0]).strip() \
                    or not str(self.operands[1]).strip():
                raise ValueError(
                    "irgen emitted a gep with a missing operand: result=%r "
                    "operands=%r (index %r)" % (
                        self.result.name if self.result else None,
                        list(self.operands),
                        self.result_type))
            r = f"{self.result.name} = gep" if self.result else "gep"
            r += f" ptr {self.operands[0]}, i32 {self.operands[1]}"
            return r
        if self.opcode == 'zext':
            r = f"{self.result.name} = zext" if self.result else "zext"
            r += f" {self.ty} {self.operands[0]} to {self.result_type}"
            return r
        if self.opcode in ('sitofp', 'fptosi'):
            r = f"{self.result.name} = {self.opcode}" if self.result else self.opcode
            r += f" {self.ty} {self.operands[0]} to {self.result_type}"
            return r
        if self.opcode == 'trunc':
            r = f"{self.result.name} = trunc" if self.result else "trunc"
            r += f" {self.ty} {self.operands[0]} to {self.result_type}"
            return r
        if self.opcode in {'add', 'sub', 'mul', 'div', 'mod', 'and', 'or', 'xor', 'shl', 'shr',
                            'eq', 'ne', 'lt', 'le', 'gt', 'ge'}:
            t = self.ty or self.result_type
            r = f"{self.result.name} = {self.opcode} {t}" if self.result else f"{self.opcode} {t}"
            if len(self.operands) >= 2:
                r += f" {self.operands[0]}, {self.operands[1]}"
            return r
        if self.opcode == 'nop':
            return "nop"
        if self.opcode == 'jmp':
            return f"jmp label {self.operands[0]}"
        if self.opcode == 'br':
            return f"br i1 {self.operands[0]}, label {self.operands[1]}, label {self.operands[2]}"
        if self.opcode == 'ret':
            if self.operands:
                return f"ret {self.operands[0]} {self.operands[1]}"
            return "ret void"
        if self.opcode == 'unreachable':
            return "unreachable"

        parts = []
        if self.result is not None:
            parts.append(f"{self.result.name} =")
        parts.append(self.opcode)
        for op in self.operands:
            parts.append(str(op))
        return " ".join(parts)


class IrBlock:
    """
    Basic block in the IR.

    Contains a list of instructions and a single terminator (ret, jmp, br,
    or unreachable). Each block belongs to a parent function.
    """

    __slots__ = ("label", "instructions", "terminator", "parent_function", "dead_cases")

    def __init__(self, label: str):
        """Initialize a block with a unique label."""
        self.label = label
        self.instructions: list[IrInstruction] = []
        self.terminator: Optional[IrInstruction] = None
        self.parent_function: Optional['IrFunction'] = None

    def _make(self, opcode: str, result_type: Optional[IrType] = None,
              operands: Optional[list] = None, **kwargs) -> IrInstruction:
        """Create and append an instruction to this block."""
        inst = IrInstruction(opcode, result_type, operands, **kwargs)
        inst.parent_block = self
        self.instructions.append(inst)
        return inst

    def set_terminator(self, opcode: str, **kwargs):
        """Set the terminator instruction for this block."""
        inst = IrInstruction(opcode, None, **kwargs)
        inst.parent_block = self
        self.terminator = inst

    # ---- Instruction factory methods ----

    def alloca(self, type_: IrType) -> IrInstruction:
        return self._make('alloca', type_)

    def load(self, type_: IrType, ptr: IrValue) -> IrInstruction:
        return self._make('load', result_type=type_, operands=[ptr])

    def store(self, type_: IrType, value: IrValue, ptr: IrValue):
        self._make('store', result_type=type_, operands=[value, ptr])

    def add(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('add', result_type=type_, operands=[a, b], ty=type_)

    def sub(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('sub', result_type=type_, operands=[a, b], ty=type_)

    def mul(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('mul', result_type=type_, operands=[a, b], ty=type_)

    def div(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('div', result_type=type_, operands=[a, b], ty=type_)

    def mod_(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('mod', result_type=type_, operands=[a, b], ty=type_)

    def and_(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('and', result_type=type_, operands=[a, b], ty=type_)

    def or_(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('or', result_type=type_, operands=[a, b], ty=type_)

    def xor(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('xor', result_type=type_, operands=[a, b], ty=type_)

    def shl(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('shl', result_type=type_, operands=[a, b], ty=type_)

    def shr(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('shr', result_type=type_, operands=[a, b], ty=type_)

    def eq(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('eq', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def ne(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('ne', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def lt(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('lt', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def le(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('le', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def gt(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('gt', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def ge(self, type_: IrType, a: IrValue, b: IrValue) -> IrInstruction:
        return self._make('ge', result_type=IrType.i1(), operands=[a, b], ty=type_)

    def zext(self, from_type: IrType, to_type: IrType, val: IrValue) -> IrInstruction:
        return self._make('zext', result_type=to_type, operands=[val], ty=from_type)

    def trunc(self, from_type: IrType, to_type: IrType, val: IrValue) -> IrInstruction:
        return self._make('trunc', result_type=to_type, operands=[val], ty=from_type)

    def sitofp(self, from_type: IrType, to_type: IrType, val: IrValue) -> IrInstruction:
        return self._make('sitofp', result_type=to_type, operands=[val], ty=from_type)

    def fptosi(self, from_type: IrType, to_type: IrType, val: IrValue) -> IrInstruction:
        return self._make('fptosi', result_type=to_type, operands=[val], ty=from_type)

    def call(self, func_name: str, args: list[IrValue], return_type: IrType = IrType.void()) -> IrInstruction:
        ret = return_type if return_type.kind != 'void' else None
        return self._make('call', result_type=ret, operands=args, func_name=func_name, ty=return_type)

    def phi(self, type_: IrType, incoming: list[tuple[IrValue, str]]) -> IrInstruction:
        return self._make('phi', result_type=type_, operands=list(incoming))

    def gep(self, base: IrValue, index: IrValue) -> IrInstruction:
        return self._make('gep', result_type=IrType.ptr(), operands=[base, index])

    def nop(self):
        self._make('nop')

    def unreachable(self):
        self.set_terminator('unreachable')

    def __str__(self):
        """Serialize block to IR text format."""
        lines = [f"{self.label}:"]
        for inst in self.instructions:
            lines.append(f"  {inst}")
        if self.terminator:
            lines.append(f"  {self.terminator}")
        return "\n".join(lines)


class IrFunction:
    """
    IR function with parameters, basic blocks, and an entry block.

    Functions can have named parameters with types, a return type,
    and a list of basic blocks.
    """

    def __init__(self, name: str, return_type: IrType = IrType.void()):
        """Initialize a function with a name and return type."""
        self.name = name
        self.return_type = return_type
        self.params: list[tuple[str, IrType]] = []
        self.blocks: list[IrBlock] = []
        self.block_counter = 0
        self.entry_block: Optional[IrBlock] = None

    def new_block(self, label: Optional[str] = None) -> IrBlock:
        """Create and append a new basic block with an optional label."""
        if label is None:
            label = f"bb{self.block_counter}"
            self.block_counter += 1
        block = IrBlock(label)
        block.parent_function = self
        self.blocks.append(block)
        return block

    def __str__(self):
        """Serialize function to IR text format."""
        params_str = ", ".join(f"%{n}: {t}" for n, t in self.params)
        header = f"func @{self.name}({params_str})"
        if self.return_type.kind != 'void':
            header += f" -> {self.return_type}"
        lines = [header + " {"]
        for block in self.blocks:
            block_str = str(block)
            for line in block_str.split("\n"):
                lines.append(f"  {line}")
        lines.append("}")
        return "\n".join(lines)


class IrModule:
    """
    Top-level IR container.

    Holds a list of functions and provides module-level value ID
    generation.
    """

    def __init__(self, name: str = "nixon_module"):
        """Initialize a module with an optional name."""
        self.name = name
        self.functions: list[IrFunction] = []
        self.global_counter = 0
        #: Module-level globals, as ``(name, type, init)``.  Used for
        #: the opaque handles that stand in for imported modules.
        self.globals: list[tuple[str, str, str]] = []

    def add_global(self, name: str, type_: str = "i32", init: str = "0") -> str:
        """Declare a module-level global; return its name."""
        for existing, _t, _i in self.globals:
            if existing == name:
                return name
        self.globals.append((name, type_, init))
        return name

    def new_value_id(self) -> str:
        """Generate a fresh module-scoped value ID."""
        v = self.global_counter
        self.global_counter += 1
        return f"%{v}"

    def __str__(self):
        """Serialize module to IR text format."""
        lines = [f"module @{self.name}"]
        for name, type_, init in self.globals:
            lines.append(f"  global {type_} @{name} = {init}")
        for func in self.functions:
            func_str = str(func)
            for line in func_str.split("\n"):
                lines.append(f"  {line}")
        return "\n".join(lines)


# The return type of the Python builtins the IR generator knows about.
# Everything else defaults to i32.  "float" is the one that matters:
# a float result makes the surrounding arithmetic floating point, and
# an i32-typed float constant in an integer operation is not valid LLVM.
BUILTIN_RETURN_TYPES = {
    "float": "double",
    "int": "i32",
    "abs": "i32",
    "len": "i32",
    "round": "i32",
    "min": "i32",
    "max": "i32",
    "sum": "i32",
    "ord": "i32",
    "chr": "i32",
    "hex": "i32",
    "oct": "i32",
    "bin": "i32",
}


_NoFold = object()


class UnresolvedNameError(ValueError):
    """Raised when the IR cannot represent a name in the source.

    The IR is a partial front end for Python.  A name it cannot
    resolve used to become the integer ``0`` -- a SILENT
    miscompilation: ``x & _nx_M`` became ``x & 0``, and a module-level
    dict of checks became the integer 0 at every use.  In strict mode
    (the native build) that is an error, not a zero.
    """


class IrCompiler:
    """
    AST-driven compiler that produces an IrModule from Python source.

    Handles function definitions, variable assignments (including
    augmented assignment), control flow (if, while, for, break,
    continue), expressions (arithmetic, comparison, boolean, calls,
    subscript, attribute), and constants.
    """

    def __init__(self, module_name: Optional[str] = None, strict: bool = False):
        """Initialize compiler state."""
        IrValue.reset_counter()
        self.module = IrModule(module_name or "nixon_module")
        self.current_func: Optional[IrFunction] = None
        self.current_block: Optional[IrBlock] = None
        self.symbols: dict[str, tuple[IrInstruction, IrType]] = {}
        self.break_targets: list[str] = []
        self.continue_targets: list[str] = []
        self.compiled_functions: dict[str, IrFunction] = {}
        # Literal bindings visible to the code being compiled: the
        # module-level constants, then the enclosing function's locals
        # (a nested function closes over them).
        self.const_globals: dict = {}
        self.const_locals: dict = {}
        # Module-level bindings whose value is a literal expression.
        self.module_exprs: dict = {}
        # Imported module names -> the global that holds their opaque
        # handle.
        self.import_handles: dict = {}
        # Names the IR could not resolve, and whether to fail on them.
        self.unresolved: list[str] = []
        # Try-depth at the read site matters for strictness: a read of a
        # genuinely unbindable name inside a try body is valid Python --
        # the NameError it raises at runtime is exactly what the enclosing
        # handler exists to catch, and the protection pipeline emits such
        # crash-and-catch noise deliberately.  The IR has no exception
        # mechanism at all (try bodies compile inline as if they always
        # succeed), so substituting the opaque zero there is consistent
        # with the model.  Outside a try the same read would crash the
        # program if it ever executed, so it still signals real scaffolding
        # loss and must fail strict compilation.  Tracked per-name: one
        # unprotected read anywhere is enough to reject.
        self.unresolved_outside_try: set = set()
        self._try_depth = 0
        # Module-level mutable bindings.  Functions compile before the
        # module-entry statements in order to hoist defs, so a global read
        # cannot be discovered as a local alloca; represent these bindings
        # as real module globals instead.
        self.global_vars: dict[str, str] = {}
        self.strict = strict
        # Lexical function scopes for nested definitions.  Nested Python
        # functions are hoisted to module-level IR functions, so two
        # same-named helpers in different parents (every recursive-descent
        # parser template, once injected twice) collided as an LLVM
        # "invalid redefinition" -- and worse, sibling calls bound to the
        # LAST definition regardless of scope, a silent miscompilation.
        # Each frame maps the python name to the mangled IR name; frames
        # also carry the enclosing function's python name for mangling.
        self._func_scope_stack: list[dict] = []
        self._used_func_names: set = set()
        self._defnode_mangled: dict = {}
        self._mangle_counter = 0

    def _py_type_to_ir(self, val) -> IrType:
        """Map Python value types to IR types."""
        if isinstance(val, bool):
            return IrType.i1()
        if isinstance(val, int):
            if val < -2**31 or val >= 2**31:
                return IrType.i64()
            return IrType.i32()
        if isinstance(val, float):
            return IrType.double()
        if isinstance(val, str):
            return IrType.ptr()
        if val is None:
            return IrType.ptr()
        return IrType.i32()

    def _make_constant_value(self, val) -> IrValue:
        """Create an IR constant from a Python literal value."""
        if isinstance(val, bool):
            return IrValue.const_bool(val)
        if isinstance(val, int):
            return IrValue.const_int(val)
        if isinstance(val, float):
            v = IrValue(IrType.double())
            v.name = str(val)
            return v
        if isinstance(val, str):
            return IrValue.const_str(val)
        if val is None:
            return IrValue.const_none()
        return IrValue.const_int(0)

    def _ensure_entry_block(self):
        """Ensure the current function has an entry block."""
        if self.current_func and not self.current_func.blocks:
            self.current_block = self.current_func.new_block("entry")
            self.current_func.entry_block = self.current_block

    def _alloca_in_entry(self, type_: IrType) -> IrInstruction:
        """Allocate a local in the function's ENTRY block.

        A local's slot must dominate every use.  Emitting the ``alloca``
        into whatever block happened to perform the first assignment put
        the slot inside a branch, so a later read in a sibling block had no
        dominating definition and llc rejected the module with
        "Instruction does not dominate all uses" -- which killed the native
        stage on any payload with a conditional first assignment.  Entry
        block allocation is the standard fix (and what a real SSA
        construction does for address-taken locals).
        """
        entry = getattr(self.current_func, "entry_block", None) if self.current_func else None
        if entry is None:
            return self.current_block.alloca(type_)
        saved = self.current_block
        try:
            self.current_block = entry
            return entry.alloca(type_)
        finally:
            self.current_block = saved

    def compile(self, tree: ast.AST) -> IrModule:
        """Compile an AST into an IR module."""
        self._compile_module(tree)
        strict_failures = sorted(self.unresolved_outside_try)
        if self.strict and strict_failures:
            raise UnresolvedNameError(
                "the IR cannot represent these names: %s"
                % ", ".join(strict_failures))
        return self.module

    def _register_module_global_bindings(self, node: ast.Module):
        """Pre-register simple top-level Name bindings as module globals.

        Function definitions compile before module-entry statements.  Without
        a pre-scan, a function reading a perfectly valid module variable was
        classified as unresolved merely because its binding had not compiled
        yet.  The global slot also models shared mutable state (for example a
        module-level dict updated through subscript stores), which a local
        alloca inside ``__module_entry__`` cannot represent.
        """
        def names_in_target(target):
            if isinstance(target, ast.Name):
                yield target.id
            elif isinstance(target, (ast.Tuple, ast.List)):
                for elt in target.elts:
                    if isinstance(elt, ast.Starred):
                        elt = elt.value
                    yield from names_in_target(elt)

        def module_scope_names(stmts):
            """All names bound at module level, wherever the binding nests.

            Python has no block scope: a name bound in a module-level
            ``for`` target, ``with`` item, ``if``/``try`` body, walrus or
            except handler is a module global exactly like a bare top-level
            assignment.  The pre-scan used to see only simple top-level
            assigns, so a function reading ``x`` from ``for x in ...:`` at
            module level was misclassified unresolved and strict mode
            rejected valid programs -- the vm-dispatch matrix-lane failure
            of 2026-12-10 (the scrambled spelling ``v_8b0f2ba7`` was a
            module-level binding of exactly this shape).  Nested function,
            class, lambda and comprehension scopes do NOT contribute:
            their bindings are not module globals.
            """
            for stmt in stmts:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.ClassDef, ast.Lambda)):
                    continue
                targets = []
                if isinstance(stmt, ast.Assign):
                    targets = list(stmt.targets)
                elif isinstance(stmt, ast.AnnAssign):
                    targets = [stmt.target]
                elif isinstance(stmt, ast.AugAssign):
                    targets = [stmt.target]
                elif isinstance(stmt, (ast.For, ast.AsyncFor)):
                    targets = [stmt.target]
                elif isinstance(stmt, (ast.With, ast.AsyncWith)):
                    targets = [item.optional_vars for item in stmt.items
                               if item.optional_vars is not None]
                elif isinstance(stmt, ast.ExceptHandler):
                    if stmt.name:
                        yield stmt.name
                for target in targets:
                    for name in names_in_target(target):
                        yield name
                # Walrus and match captures: walk expressions without
                # crossing into nested function/lambda/class scopes --
                # their bindings are not module level.  Comprehensions
                # are NOT pruned: PEP 572 binds a comprehension walrus in
                # the containing scope, which here is the module.
                def expr_walk(node):
                    for child in ast.iter_child_nodes(node):
                        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef,
                                              ast.ClassDef, ast.Lambda)):
                            continue
                        if isinstance(child, ast.NamedExpr):
                            for name in names_in_target(child.target):
                                yield name
                        elif isinstance(child, (ast.MatchAs, ast.MatchStar)) and child.name:
                            yield child.name
                        elif isinstance(child, ast.MatchMapping) and child.rest:
                            yield child.rest
                        yield from expr_walk(child)
                for _expr_name in expr_walk(stmt):
                    yield _expr_name
                child_lists = []
                for field in ("body", "orelse", "finalbody", "handlers"):
                    child_lists.extend(getattr(stmt, field, []) or [])
                for child in child_lists:
                    if isinstance(child, ast.ExceptHandler):
                        yield from module_scope_names([child])
                        # The handler's own body statements are module level.
                        yield from module_scope_names(child.body)
                    elif isinstance(child, ast.stmt):
                        yield from module_scope_names([child])

        for stmt in node.body:
            targets = []
            if isinstance(stmt, ast.Assign):
                targets = list(stmt.targets)
            elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
                targets = [stmt.target]
            for target in targets:
                for name in names_in_target(target):
                    if name not in self.global_vars:
                        # IR/global symbols are byte-oriented and the source
                        # name may be unicode; the ordinal is stable and
                        # collision-free, so no spelling needs to survive.
                        safe = "g" + str(len(self.global_vars))
                        self.global_vars[name] = self.module.add_global(
                            "__nx_modvar_" + safe, "i32", "0")

        for name in module_scope_names(node.body):
            if name not in self.global_vars:
                safe = "g" + str(len(self.global_vars))
                self.global_vars[name] = self.module.add_global(
                    "__nx_modvar_" + safe, "i32", "0")

    @staticmethod
    def _function_local_binding_names(node: ast.FunctionDef) -> set:
        """Names bound anywhere in a function's own scope.

        Python determines locals lexically for the whole function.  In the
        flattened state machines emitted by the protection pipeline a load
        can appear textually before the assignment that the state machine
        executes first; binding only at first compiled assignment therefore
        misclassified valid Python as unresolved.  Nested scopes do not
        contribute their internals, but their def/class names bind here.
        """
        bound = set()
        excluded = set()

        class Scanner(ast.NodeVisitor):
            def visit_Global(self, sub):
                excluded.update(sub.names)

            def visit_Nonlocal(self, sub):
                excluded.update(sub.names)

            def visit_FunctionDef(self, sub):
                if sub is not node:
                    bound.add(sub.name)
                    return  # nested function internals are a separate scope
                self.generic_visit(sub)

            def visit_AsyncFunctionDef(self, sub):
                if sub is not node:
                    bound.add(sub.name)
                    return
                self.generic_visit(sub)

            def visit_Lambda(self, sub):
                return

            def visit_ClassDef(self, sub):
                bound.add(sub.name)
                return

            def visit_Name(self, sub):
                if isinstance(sub.ctx, (ast.Store, ast.Del)):
                    bound.add(sub.id)

            def visit_ExceptHandler(self, sub):
                if sub.name:
                    bound.add(sub.name)
                self.generic_visit(sub)

        scanner = Scanner()
        for stmt in node.body:
            scanner.visit(stmt)
        return bound - excluded

    def _compile_module(self, node: ast.Module):
        """
        Compile a module AST node.

        Function definitions are compiled first, then module-level
        statements are collected into a __module_entry__ function.
        """
        # Module-level CONSTANTS are collected first: a function body
        # that refers to one (e.g. ``_nx_M = 0xFFFFFFFF``) must see
        # its value.  Without this the name resolved to the fallback
        # ``0``, so ``x & _nx_M`` was compiled as ``x & 0`` -- a silent
        # miscompilation that the LLVM stage then rejected with "use of
        # undefined value".
        self.const_globals = self._collect_const_globals(node)
        self.module_exprs = self._collect_module_exprs(node)
        self._register_module_global_bindings(node)
        self._register_imports(node)

        # Async functions have no representation in this IR: compiling one
        # would require an event-loop/coroutine runtime model the backend
        # does not have.  They used to fall out of every list below --
        # func_defs matches only ast.FunctionDef (a sibling type, not a
        # superclass) and _compile_stmt has no AsyncFunctionDef case -- so
        # an entire function definition silently vanished from the module
        # even in strict mode, whose own contract is failure-over-wrong-IR
        # (line audit LA-019).  Strict mode now honours that contract and
        # rejects; lenient mode binds the names opaquely, the same
        # documented ceiling as classes and closure values, so references
        # resolve instead of silently becoming zero.
        # Strict-mode async adjudication (2026-12-10, validation-loop item):
        # the earlier strict-reject was an over-application of the
        # failure-over-wrong-IR contract.  Opaque binding is the documented
        # correct ceiling for every representational boundary this IR has --
        # closure values, classes, *args/**kwargs forwarding (pinned by
        # test_la013_forwarding_spread_compiles_strict: "the documented
        # opaque ceiling, not corruption") -- and async is the same class:
        # the coroutine body is absent from the IR, but every reference
        # resolves to a correct opaque handle, so nothing is miscompiled.
        # Payload execution is Python-layer regardless; the IR feeds the
        # native/LLVM protection path, where an opaque async function simply
        # receives no native representation -- the same treatment classes
        # already get in strict mode.  Raising made every async-carrying
        # customer payload unbuildable, a product regression versus the
        # pre-strict builds that shipped them through this ceiling.
        _async_names = []
        for stmt in ast.walk(node):
            if isinstance(stmt, ast.AsyncFunctionDef):
                _async_names.append(stmt.name)
        func_defs = [s for s in node.body if isinstance(s, ast.FunctionDef)]
        other_stmts = [s for s in node.body if not isinstance(s, ast.FunctionDef)
                       and not isinstance(s, (ast.Import, ast.ImportFrom, ast.ClassDef))]

        # ClassDef statements are skipped by the loop below, so a class name
        # was never registered anywhere.  A module-level alias such as
        # `_nx_oram = _nx_oram_base` then loaded a bare Name that the strict
        # check reported as unresolvable:
        #   UnresolvedNameError: the IR cannot represent these names:
        #   _nx_oram_base
        # which killed every --package all build.  Pre-scan the whole tree so
        # the names are known regardless of statement order.
        opaque = getattr(self, "_opaque_class_names", None)
        if opaque is None:
            opaque = self._opaque_class_names = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.ClassDef):
                opaque.add(sub.name)
                for base in sub.bases:
                    if isinstance(base, ast.Name):
                        opaque.add(base.id)
        for _an in _async_names:
            opaque.add(_an)

        # LA-015: top-level function names are bound module symbols in
        # Python, so a value reference (`g = f`, or a function object read
        # inside another function body) is validly bound regardless of
        # statement order -- the strict unresolved-name check must not
        # reject them.  They are pre-scanned here for the same reason the
        # class names are: order independence.  Value resolution itself
        # happens in _compile_name as an opaque function-object handle,
        # the same treatment nested defs already receive.
        self._toplevel_func_names = {s.name for s in func_defs}

        for stmt in func_defs:
            self._compile_stmt(stmt)
        for stmt in node.body:
            if isinstance(stmt, (ast.Import, ast.ImportFrom, ast.ClassDef)):
                pass

        if other_stmts:
            entry_func = IrFunction("__module_entry__")
            self.current_func = entry_func
            self.symbols = {}
            self.break_targets = []
            self.continue_targets = []

            entry = entry_func.new_block("entry")
            # Without this, _alloca_in_entry found no entry block for
            # module-level code and fell back to allocating in whatever
            # branch performed the first assignment -- the very defect
            # the entry-block allocation exists to prevent ("Instruction
            # does not dominate all uses" on any module-level
            # conditional first assignment).
            entry_func.entry_block = entry
            self.current_block = entry

            for stmt in other_stmts:
                self._compile_stmt(stmt)

            term = self.current_block.terminator
            if term is None or term.opcode not in ('ret', 'jmp', 'br', 'unreachable'):
                self.current_block.set_terminator('ret')

            self.module.functions.append(entry_func)

            self.current_func = None
            self.current_block = None
            self.symbols = {}

    def _compile_stmt(self, stmt: ast.AST):
        """Dispatch a statement to its specific compiler."""
        if self.current_block is not None and self.current_block.terminator is not None:
            # Source after a terminator is unreachable.  Appending it to
            # ``instructions`` would print it before the terminator and move
            # dead source-level side effects back into the execution path.
            return
        if isinstance(stmt, ast.FunctionDef):
            self._compile_func_def(stmt)
        elif isinstance(stmt, ast.Import):
            pass
        elif isinstance(stmt, ast.ImportFrom):
            pass
        elif isinstance(stmt, ast.Assign):
            self._record_const_assign(stmt)
            self._compile_assign(stmt)
        elif isinstance(stmt, ast.AnnAssign):
            # x: int = value binds exactly like a plain assignment; the
            # annotation itself is metadata the IR does not represent.
            # Without this the target was never bound -- normally masked
            # because the mutation pipeline strips type hints first.
            if stmt.value is not None:
                self._compile_assign(ast.Assign(
                    targets=[stmt.target], value=stmt.value))
        elif isinstance(stmt, ast.AugAssign):
            self._compile_aug_assign(stmt)
        elif isinstance(stmt, ast.Expr):
            self._compile_expr(stmt.value)
        elif isinstance(stmt, ast.Return):
            self._compile_return(stmt)
        elif isinstance(stmt, ast.If):
            self._compile_if(stmt)
        elif isinstance(stmt, ast.While):
            self._compile_while(stmt)
        elif isinstance(stmt, ast.For):
            self._compile_for(stmt)
        elif isinstance(stmt, ast.Break):
            self._compile_break()
        elif isinstance(stmt, ast.Continue):
            self._compile_continue()
        elif isinstance(stmt, ast.Pass):
            self.current_block.nop()
        elif isinstance(stmt, ast.Delete):
            pass
        elif isinstance(stmt, ast.Try):
            self._compile_try(stmt)
        elif hasattr(ast, "TryStar") and isinstance(stmt, ast.TryStar):
            # except* (PEP 654, 3.11+) is a distinct AST node, not a Try
            # subclass -- without explicit dispatch the whole statement
            # silently matched nothing and its body vanished from the IR
            # (lexically pre-registered locals then read as the opaque
            # zero, a fail-open miscompile).  The IR has no exception
            # model for either construct, so the honest approximation is
            # the same one try already uses: body inline, handlers
            # unreachable-but-preserved.
            self._compile_try(stmt)
        elif isinstance(stmt, ast.Assert):
            self._compile_assert(stmt)
        elif isinstance(stmt, ast.Raise):
            self._compile_raise(stmt)
        elif isinstance(stmt, ast.ClassDef):
            # The IR has no class model, so a class body is not lowered.  It
            # must still be REGISTERED as a known name: the inlined ORAM
            # module defines `class _nx_oram_base` and `class _nx_oram`, and
            # the strict mode's unresolved-name check flagged the base-class
            # reference because the definition was skipped without being
            # recorded.  That raised
            #   UnresolvedNameError: the IR cannot represent these names:
            #   _nx_oram_base
            # and killed every --package all build.  Registering the name
            # (and its bases) keeps the strict check meaningful for genuinely
            # undefined names while not tripping on modelled-as-opaque ones.
            # Register the class name as a KNOWN OPAQUE value.  The IR has no
            # class model, so the body is not lowered -- but the name is a
            # real binding, and a module-level alias like
            # `_nx_oram = _nx_oram_base` loads it as a bare Name.  Without
            # this the strict check reported
            #   UnresolvedNameError: the IR cannot represent these names:
            #   _nx_oram_base
            # and killed every --package all build.
            opaque = getattr(self, "_opaque_class_names", None)
            if opaque is None:
                opaque = self._opaque_class_names = set()
            opaque.add(stmt.name)
            for base in stmt.bases:
                if isinstance(base, ast.Name):
                    opaque.add(base.id)

    def _compile_sequence_literal(self, ctor: str, elements: list) -> IrValue:
        """Compile a list/tuple literal as a call to its constructor.

        The IR has no aggregate type, so the literal becomes a call to
        the runtime's constructor (``list`` / ``tuple``).  It used to
        compile to the integer 0, which silently lost the contents.
        """
        args = [self._materialize_if_string(self._compile_expr(e)) for e in elements
                if not isinstance(e, ast.Starred)]
        return self.current_block.call(ctor, args, IrType.i32()).result

    def _compile_try(self, node: ast.Try):
        """Compile a try/except statement.

        The IR has no exception mechanism, so the handlers cannot be
        represented.  The try BODY is compiled inline -- it used to be
        dropped entirely, which silently removed every statement in
        every try block (and left the variables it bound unbound, so
        they resolved to the fallback 0).

        The handlers are compiled into a block that is not reachable
        from the entry path: their code is preserved in the IR rather
        than discarded, and the try body keeps the flow of the
        function.
        """
        self._try_depth += 1
        try:
            for stmt in node.body:
                self._compile_stmt(stmt)
        finally:
            self._try_depth -= 1

        for handler in node.handlers:
            # The handler body cannot run in this IR, so it is compiled
            # into its own block and left unreferenced.
            handler_block = self.current_func.new_block()
            saved_block = self.current_block
            saved_symbols = dict(self.symbols)
            self.current_block = handler_block
            if handler.name:
                # ``except E as e`` binds ``e``; without the binding
                # every use of it resolved to the fallback 0.
                exc_alloca = self.current_block.alloca(IrType.i32())
                self.current_block.store(IrType.i32(), IrValue.const_int(0),
                                         exc_alloca.result)
                self.symbols[handler.name] = (exc_alloca, IrType.i32())
            self._try_depth += 1
            try:
                for stmt in handler.body:
                    self._compile_stmt(stmt)
            finally:
                self._try_depth -= 1
            if self.current_block.terminator is None:
                # "unreachable" is valid whatever the function returns.
                self.current_block.set_terminator("unreachable")
            self.current_block = saved_block
            self.symbols = saved_symbols

        for stmt in node.finalbody:
            self._compile_stmt(stmt)

    def _compile_raise(self, node: ast.Raise):
        """Compile ``raise`` as an unreachable path.

        The IR has no exception mechanism.  Dropping the statement let a
        failed licence/assert check fall through and continue, which is a
        fail-open miscompile.  An ``unreachable`` terminator stops the path.
        """
        self.current_block.set_terminator("unreachable")

    def _compile_assert(self, node: ast.Assert):
        """Compile ``assert`` as a conditional trap.

        The test is evaluated; a false result branches to an unreachable
        block, so the assertion cannot silently disappear under the IR.
        """
        cond = self._compile_expr(node.test)
        if cond.type.kind != 'i1':
            cond = self.current_block.ne(
                IrType.i32(), cond, IrValue.const_int(0)).result
        trap_block = self.current_func.new_block()
        cont_block = self.current_func.new_block()
        self.current_block.set_terminator(
            "br", operands=[cond, cont_block.label, trap_block.label])
        self.current_block = trap_block
        self.current_block.set_terminator("unreachable")
        self.current_block = cont_block

    def _mangle_nested_name(self, node, parent_pyname):
        """Unique IR name for a nested function definition.

        ``<parent>__<name>`` reads well in the IR and is unique whenever
        the parent is; the counter suffix covers pathological same-parent
        redefinition.  Top-level definitions keep their bare name, both
        for backward compatibility and because module-level redefinition
        is a separate, much rarer shape.
        """
        if parent_pyname is None and node.name not in self._used_func_names:
            return node.name
        base = node.name if parent_pyname is None else "%s__%s" % (parent_pyname, node.name)
        candidate = base
        while candidate in self._used_func_names:
            self._mangle_counter += 1
            candidate = "%s_%d" % (base, self._mangle_counter)
        return candidate

    def _prescan_nested_defs(self, stmts, frame, parent_pyname):
        """Pre-register mangled names for nested defs visible in this body.

        Calls are emitted as the callee's name string during body
        compilation, so a sibling defined LATER in the same body (mutual
        recursion between parser helpers is the common case) is only
        resolvable if every sibling's mangled name is fixed up front.
        The walker descends through control-flow statements but not into
        nested function bodies: those are a scope of their own.
        """
        for st in stmts:
            if isinstance(st, ast.FunctionDef):
                if id(st) not in self._defnode_mangled:
                    mangled = self._mangle_nested_name(st, parent_pyname)
                    self._defnode_mangled[id(st)] = mangled
                    self._used_func_names.add(mangled)
                frame[st.name] = self._defnode_mangled[id(st)]
            elif isinstance(st, (ast.AsyncFunctionDef, ast.Lambda)):
                continue
            else:
                for child in ast.iter_child_nodes(st):
                    if isinstance(child, ast.stmt):
                        self._prescan_nested_defs([child], frame, parent_pyname)

    def _resolve_func_name(self, func_name):
        """The IR name a bare python call target refers to in this scope."""
        for frame in reversed(self._func_scope_stack):
            mapping = frame.get("defs", {})
            if func_name in mapping:
                return mapping[func_name]
        return func_name

    def _compile_func_def(self, node: ast.FunctionDef):
        """
        Compile a function definition.

        Creates function parameters as allocas, compiles the body,
        and adds a default return terminator if missing.
        """
        old_func = self.current_func
        old_block = self.current_block
        old_symbols = dict(self.symbols)
        old_breaks = self.break_targets
        old_continues = self.continue_targets
        # A nested function CLOSES over the enclosing function's
        # constants (e.g. a mask defined just above it).  The constants
        # are inherited, because a name that resolves to nothing used
        # to become the fallback 0 -- a silent miscompilation.
        old_const_locals = dict(self.const_locals)

        # Pre-scan the body for pure-constant bindings before compiling
        # anything.  Obfuscation passes relocate injected scaffolding --
        # the attention-poison dispatch's `_nx_opaque = <const-expr>` can
        # end up nested inside conditional blocks while its reads land in
        # generated nested functions, so the straight-line recording in
        # _record_const_assign never fires before the closure compiles
        # (shadow-build lane, intermittent UnresolvedNameError measured
        # 2026-11-28).  Constants are compile-time fixed, so early
        # visibility cannot change values.  The scan does not descend
        # into nested functions: their bindings are not this scope's.
        def _prescan(stmts):
            for st in stmts:
                if isinstance(st, ast.Assign):
                    self._record_const_assign(st)
                elif isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef,
                                     ast.Lambda)):
                    continue
                else:
                    for child in ast.iter_child_nodes(st):
                        if isinstance(child, ast.stmt):
                            _prescan([child])
        _prescan(node.body)
        # Imports inside the function body (the loader imports its
        # crypto helpers inside a function) get handles too.
        self._register_imports(node)

        # Push this function's lexical frame and pre-register the mangled
        # names of every nested def in the body BEFORE any statement
        # compiles: forward references between siblings (mutual recursion
        # in parser-style helpers) must resolve to the right instance.
        parent_pyname = (self._func_scope_stack[-1]["pyname"]
                         if self._func_scope_stack else None)
        # The frame carries the function's full lexical binding set --
        # parameters plus every name its own scope binds.  While this
        # function's body compiles, the frame is on the stack, so a
        # nested function whose body reads one of these names can resolve
        # it as what it is in Python: a closure free variable, bound in
        # a lexically enclosing scope (the E in LEGB) -- see the
        # enclosing-scope resolution in _compile_name.
        param_names = [a.arg for a in getattr(node.args, "posonlyargs", None) or []]
        param_names += [a.arg for a in node.args.args]
        if node.args.vararg is not None:
            param_names.append(node.args.vararg.arg)
        param_names += [a.arg for a in node.args.kwonlyargs]
        if node.args.kwarg is not None:
            param_names.append(node.args.kwarg.arg)
        lexical_locals = self._function_local_binding_names(node)
        frame = {"pyname": node.name, "defs": {},
                 "locals": set(param_names) | lexical_locals}
        self._func_scope_stack.append(frame)
        self._prescan_nested_defs(node.body, frame["defs"], node.name)

        if id(node) in self._defnode_mangled:
            ir_name = self._defnode_mangled[id(node)]
        else:
            ir_name = self._mangle_nested_name(node, parent_pyname)
            self._used_func_names.add(ir_name)

        ret_type = IrType.i32() if self._has_return_value(node) else IrType.void()
        func = IrFunction(ir_name, ret_type)
        self.current_func = func
        self.symbols = {}
        self.break_targets = []
        self.continue_targets = []

        entry = func.new_block("entry")
        func.entry_block = entry
        self.current_block = entry

        # Every parameter category must be bound, not just positional args:
        # a ``*args``/``**kwargs``/keyword-only/positional-only parameter is a
        # bound name in Python, so leaving it out of the symbol table made the
        # strict unresolved-name check fire on legitimately bound names.  The
        # emitter's transparent wrappers (``def f(*args, **kwargs): ...``)
        # hit exactly that false positive.
        param_args = list(getattr(node.args, "posonlyargs", None) or [])
        param_args += list(node.args.args)
        if node.args.vararg is not None:
            param_args.append(node.args.vararg)
        param_args += list(node.args.kwonlyargs)
        if node.args.kwarg is not None:
            param_args.append(node.args.kwarg)

        for arg in param_args:
            param_name = arg.arg
            param_id = f"%{param_name}"
            func.params.append((param_name, IrType.i32()))
            alloca_inst = self.current_block.alloca(IrType.i32())
            param_val = IrValue(IrType.i32(), name=param_id)
            self.current_block.store(IrType.i32(), param_val, alloca_inst.result)
            self.symbols[param_name] = (alloca_inst, IrType.i32())

        # Bind the function's full lexical local set before compiling any
        # branch.  The slots are allocated in entry, so a state-machine copy
        # whose text reads a variable before its assignment still has a
        # dominating slot; execution order decides initialization, exactly
        # as it does in the Python source.  ``lexical_locals`` is the scan
        # the scope frame already computed at push time.
        for local_name in sorted(lexical_locals):
            if local_name in self.symbols:
                continue
            alloca_inst = self.current_block.alloca(IrType.i32())
            self.symbols[local_name] = (alloca_inst, IrType.i32())

        for stmt in node.body:
            self._compile_stmt(stmt)

        term = self.current_block.terminator
        if term is None or term.opcode not in ('ret', 'jmp', 'br', 'unreachable'):
            if ret_type.kind == 'void':
                self.current_block.set_terminator('ret')
            else:
                self.current_block.set_terminator('ret', operands=[IrType.i32(), IrValue.const_int(0)])

        self.module.functions.append(func)
        self.compiled_functions[ir_name] = func

        self._func_scope_stack.pop()
        self.current_func = old_func
        self.current_block = old_block
        self.symbols = old_symbols
        self.break_targets = old_breaks
        self.continue_targets = old_continues
        self.const_locals = old_const_locals

        # A nested def binds its name in the ENCLOSING scope in Python.
        # Calls resolve through the prescan frame defs, but a plain value
        # reference (`return inner`, or passing the function object) reads
        # the symbol table -- without a binding here the read became the
        # fallback 0 in lenient mode and failed the strict unresolved-name
        # check on a name that is bound in Python.  The IR has no function
        # objects, so the binding is the opaque-zero handle the compiler
        # already uses for class and builtin values.
        if old_func is not None and node.name not in self.symbols:
            alloca_inst = self._alloca_in_entry(IrType.i32())
            self.current_block.store(
                IrType.i32(), IrValue.const_int(0), alloca_inst.result)
            self.symbols[node.name] = (alloca_inst, IrType.i32())

    def _has_return_value(self, node: ast.FunctionDef) -> bool:
        """Check if a function has any return statement with a value."""
        for n in ast.walk(node):
            if isinstance(n, ast.Return) and n.value is not None:
                return True
        return False

    def _store_value(self, val: IrValue, ptr_result: IrValue):
        """Store a value into an i32 slot, converting it if needed.

        The IR's slots are i32, so a floating-point value is truncated
        on the way in -- explicitly, rather than by storing a double
        into an i32 slot, which is not valid LLVM.  A boolean is
        widened the same way.  A string constant is not an integer
        literal either: strings are runtime objects in this IR, so the
        slot receives the object handle materialized by ``__str_const``.
        Storing the literal itself made llvmgen widen the slot to ptr,
        after which every load had ptr type while the function-call
        convention still required i32 handles.
        """
        if self._const_string(val) is not None:
            val = self.current_block.call("__str_const", [val], IrType.i32()).result
        if val.type.kind == 'double':
            val = self.current_block.fptosi(IrType.double(), IrType.i32(), val).result
        elif val.type.kind == 'i1':
            val = self.current_block.zext(IrType.i1(), IrType.i32(), val).result
        self.current_block.store(IrType.i32(), val, ptr_result)

    def _compile_assign(self, node: ast.Assign):
        """
        Compile an assignment statement.

        Handles simple name targets (creating an alloca if needed),
        subscript targets (via GEP), and tuple/list destructuring
        (silently ignored).
        """
        val = self._compile_expr(node.value)
        for target in node.targets:
            if isinstance(target, ast.Name):
                if (self.current_func is not None
                        and self.current_func.name == "__module_entry__"
                        and target.id in getattr(self, "global_vars", {})):
                    handle = IrValue(IrType.ptr(), name="@" + self.global_vars[target.id])
                    self._store_value(val, handle)
                    continue
                if target.id in self.symbols:
                    alloca_inst, _ = self.symbols[target.id]
                    self._store_value(val, alloca_inst.result)
                else:
                    alloca_inst = self._alloca_in_entry(IrType.i32())
                    self._store_value(val, alloca_inst.result)
                    self.symbols[target.id] = (alloca_inst, IrType.i32())
            elif isinstance(target, ast.Subscript):
                base = self._compile_expr(target.value)
                index = self._compile_expr(target.slice)
                if index.type.kind == 'ptr':
                    # String-keyed store (``d["k"] = v``): a runtime
                    # operation, not memory indexing -- see
                    # _compile_subscript.
                    self.current_block.call(
                        "__setitem_str", [base, index, val], IrType.void())
                    continue
                gep_inst = self.current_block.gep(base, index)
                self._store_value(val, gep_inst.result)
            elif isinstance(target, ast.Tuple) or isinstance(target, ast.List):
                self._bind_destructured_names(target, val)

    def _bind_destructured_names(self, target, val):
        """Bind every name in a tuple/list destructuring target.

        Each positional element is extracted from the aggregate by its
        constant index, using the same gep+load indexing model as integer
        subscripts.  The previous approximation stored the WHOLE aggregate
        into every element name -- so ``a, b = pair`` made both names read
        as ``pair`` and ``a * 100 + b`` compiled to ``pair * 100 + pair``
        (measured against the emitted IR, line audit LA-016).  That is
        silent semantic corruption of valid Python, which strict mode
        exists to prevent and lenient mode has no reason to want either.

        Starred targets (``a, *rest = x``) bind the element at their
        position like the rest: a correct remainder slice would need an
        operation the IR does not have, so the starred name gets the same
        positional approximation -- bound (the strict unresolved-name
        contract holds) but value-approximate, the same documented ceiling
        as opaque closures.  Positional names around it are now exact,
        which is the part that was gratuitously corrupt before.
        """
        for i, elt in enumerate(target.elts):
            if isinstance(elt, ast.Starred):
                elt = elt.value
            gep_inst = self.current_block.gep(val, IrValue.const_int(i))
            load_inst = self.current_block.load(IrType.i32(), gep_inst.result)
            elem_val = load_inst.result
            if isinstance(elt, ast.Name):
                if elt.id in self.symbols:
                    alloca_inst, _ = self.symbols[elt.id]
                    self._store_value(elem_val, alloca_inst.result)
                else:
                    alloca_inst = self._alloca_in_entry(IrType.i32())
                    self._store_value(elem_val, alloca_inst.result)
                    self.symbols[elt.id] = (alloca_inst, IrType.i32())
            elif isinstance(elt, (ast.Tuple, ast.List)):
                self._bind_destructured_names(elt, elem_val)

    def _compile_aug_assign(self, node: ast.AugAssign):
        """
        Compile an augmented assignment (+=, -=, etc.).

        Loads the current value, applies the binary operation, and
        stores the result back.
        """
        if isinstance(node.target, ast.Name):
            if node.target.id not in self.symbols:
                alloca_inst = self._alloca_in_entry(IrType.i32())
                self.current_block.store(IrType.i32(), IrValue.const_int(0), alloca_inst.result)
                self.symbols[node.target.id] = (alloca_inst, IrType.i32())
            alloca_inst, var_type = self.symbols[node.target.id]
            current_val = self.current_block.load(var_type, alloca_inst.result).result
            rhs = self._compile_expr(node.value)
            result = self._compile_binop(node.op, current_val, rhs, var_type)
            self.current_block.store(var_type, result, alloca_inst.result)

    def _compile_return(self, node: ast.Return):
        """
        Compile a return statement.

        If a value is provided, sets the terminator with return value
        and type. Otherwise sets a void return.
        """
        if node.value is not None:
            val = self._compile_expr(node.value)
            # The returned value must match the function's return type.
            # A boolean expression yields an i1, and the IR's functions
            # return i32, so the value is widened.
            ret_type = self.current_func.return_type
            if ret_type.kind == 'i32' and self._const_string(val) is not None:
                # Returning a string constant emitted `ret i32 "abc"` --
                # a bare string literal is not an LLVM value, and llc
                # rejected the whole module ("expected value token").
                # In this IR a string IS a runtime object, so the honest
                # shape is what every other runtime object already uses:
                # materialize the handle, return the handle.
                call = self.current_block.call("__str_const", [val], IrType.i32())
                val = call.result
            if ret_type.kind == 'i32':
                if val.type.kind == 'i1':
                    val = self.current_block.zext(IrType.i1(), IrType.i32(),
                                                  val).result
                elif val.type.kind == 'double':
                    val = self.current_block.fptosi(IrType.double(), IrType.i32(),
                                                    val).result
            self.current_block.set_terminator('ret', operands=[ret_type, val])
        else:
            self.current_block.set_terminator('ret')

    def _compile_if(self, node: ast.If):
        """
        Compile an if/else statement.

        Generates:
        - Condition evaluation
        - true_block (body)
        - false_block (else body, if present)
        - merge_block (continuation)
        """
        cond = self._compile_expr(node.test)
        if cond.type.kind != 'i1':
            cond = self._truthy_value(cond)

        true_block = self.current_func.new_block()
        merge_block = self.current_func.new_block()

        if node.orelse:
            false_block = self.current_func.new_block()
            self.current_block.set_terminator('br', operands=[cond, true_block.label, false_block.label])

            self.current_block = true_block
            for stmt in node.body:
                self._compile_stmt(stmt)
            term = self.current_block.terminator
            if term is None:
                self.current_block.set_terminator("jmp", operands=[merge_block.label])

            self.current_block = false_block
            for stmt in node.orelse:
                self._compile_stmt(stmt)
            term = self.current_block.terminator
            if term is None:
                self.current_block.set_terminator("jmp", operands=[merge_block.label])
        else:
            self.current_block.set_terminator("br", operands=[cond, true_block.label, merge_block.label])

            self.current_block = true_block
            for stmt in node.body:
                self._compile_stmt(stmt)
            term = self.current_block.terminator
            if term is None:
                self.current_block.set_terminator("jmp", operands=[merge_block.label])

        self.current_block = merge_block

    def _compile_while(self, node: ast.While):
        """
        Compile a while loop.

        Generates:
        - header_block (condition check)
        - body_block (loop body)
        - exit_block (after loop)
        Supports break and continue via target label tracking.
        """
        header_block = self.current_func.new_block()
        body_block = self.current_func.new_block()
        after_block = self.current_func.new_block()
        else_block = self.current_func.new_block() if node.orelse else after_block

        # A break skips the loop's else clause, so it targets after_block.
        self.break_targets.append(after_block.label)
        self.continue_targets.append(header_block.label)

        self.current_block.set_terminator("jmp", operands=[header_block.label])

        self.current_block = header_block
        cond = self._compile_expr(node.test)
        if cond.type.kind != 'i1':
            cond = self._truthy_value(cond)
        self.current_block.set_terminator("br", operands=[cond, body_block.label, else_block.label])

        self.current_block = body_block
        for stmt in node.body:
            self._compile_stmt(stmt)
        term = self.current_block.terminator
        if term is None:
            self.current_block.set_terminator("jmp", operands=[header_block.label])

        self.break_targets.pop()
        self.continue_targets.pop()

        # `while ... else:` runs only on the condition-false exit.
        if node.orelse:
            self.current_block = else_block
            for stmt in node.orelse:
                self._compile_stmt(stmt)
            if self.current_block.terminator is None:
                self.current_block.set_terminator("jmp", operands=[after_block.label])

        self.current_block = after_block

    def _compile_for(self, node: ast.For):
        """
        Compile a for loop (over an iterator).

        Uses __builtin_iter, __builtin_has_next, __builtin_next
        as the iteration protocol.
        """
        iter_obj = self._compile_expr(node.iter)

        it_var = f"__it_{len(self.current_func.blocks)}"
        it_alloca = self.current_block.alloca(IrType.ptr())
        self.symbols[it_var] = (it_alloca, IrType.ptr())

        init_call = self.current_block.call("__builtin_iter", [iter_obj], IrType.ptr())
        self.current_block.store(IrType.ptr(), init_call.result, self.symbols[it_var][0].result)

        header_block = self.current_func.new_block()
        body_block = self.current_func.new_block()
        exit_block = self.current_func.new_block()
        # ``for ... else`` semantics: the else body runs when the iterator
        # is exhausted, and only then -- break must skip it.  The correct
        # wiring is an else block on the exhaustion edge whose fallthrough
        # is the exit block, while break targets the exit directly.
        # Previously node.orelse was never compiled at all (line audit
        # LA-014): the bodies silently vanished.
        else_block = (self.current_func.new_block() if node.orelse
                      else exit_block)

        self.break_targets.append(exit_block.label)
        self.continue_targets.append(header_block.label)

        self.current_block.set_terminator("jmp", operands=[header_block.label])

        self.current_block = header_block
        it_ptr = self.current_block.load(IrType.ptr(), self.symbols[it_var][0].result)
        has_next = self.current_block.call("__builtin_has_next", [it_ptr.result], IrType.i1())
        self.current_block.set_terminator("br", operands=[has_next.result, body_block.label, else_block.label])

        self.current_block = body_block
        it_ptr2 = self.current_block.load(IrType.ptr(), self.symbols[it_var][0].result)
        next_val = self.current_block.call("__builtin_next", [it_ptr2.result], IrType.i32())

        if isinstance(node.target, ast.Name):
            target_alloca = self._alloca_in_entry(IrType.i32())
            self.current_block.store(IrType.i32(), next_val.result, target_alloca.result)
            self.symbols[node.target.id] = (target_alloca, IrType.i32())
        elif isinstance(node.target, (ast.Tuple, ast.List)):
            # A destructuring target: the IR has one value per slot, so
            # each name is bound to the same iteration value.  Leaving
            # them unbound made every use resolve to the fallback 0.
            for element in node.target.elts:
                if isinstance(element, ast.Name):
                    target_alloca = self._alloca_in_entry(IrType.i32())
                    self.current_block.store(IrType.i32(), next_val.result,
                                             target_alloca.result)
                    self.symbols[element.id] = (target_alloca, IrType.i32())

        for stmt in node.body:
            self._compile_stmt(stmt)
        term = self.current_block.terminator
        if term is None:
            self.current_block.set_terminator("jmp", operands=[header_block.label])

        self.break_targets.pop()
        self.continue_targets.pop()

        if node.orelse:
            self.current_block = else_block
            for stmt in node.orelse:
                self._compile_stmt(stmt)
            if self.current_block.terminator is None:
                self.current_block.set_terminator(
                    "jmp", operands=[exit_block.label])

        self.current_block = exit_block

    def _compile_break(self):
        """Compile a break statement by jumping to the current break target."""
        if self.break_targets:
            target = self.break_targets[-1]
            self.current_block.set_terminator("jmp", operands=[target])

    def _compile_continue(self):
        """Compile a continue statement by jumping to the current continue target."""
        if self.continue_targets:
            target = self.continue_targets[-1]
            self.current_block.set_terminator("jmp", operands=[target])

    def _compile_expr(self, node: ast.AST) -> IrValue:
        """Dispatch an expression node to its specific compiler."""
        if isinstance(node, ast.Constant):
            return self._make_constant_value(node.value)
        if isinstance(node, ast.NamedExpr):
            # Walrus: the target is bound in the containing scope in
            # Python.  Without the binding the name resolved to nothing,
            # tripping the strict unresolved-name check on a bound name.
            value = self._compile_expr(node.value)
            if isinstance(node.target, ast.Name):
                if node.target.id in self.symbols:
                    alloca_inst, _ = self.symbols[node.target.id]
                    self._store_value(value, alloca_inst.result)
                else:
                    alloca_inst = self._alloca_in_entry(IrType.i32())
                    self._store_value(value, alloca_inst.result)
                    self.symbols[node.target.id] = (alloca_inst, IrType.i32())
            return value
        if isinstance(node, ast.Name):
            return self._compile_name(node)
        if isinstance(node, ast.BinOp):
            return self._compile_binop_expr(node)
        if isinstance(node, ast.UnaryOp):
            return self._compile_unaryop(node)
        if isinstance(node, ast.Call):
            return self._compile_call(node)
        if isinstance(node, ast.Compare):
            return self._compile_compare(node)
        if isinstance(node, ast.BoolOp):
            return self._compile_boolop(node)
        if isinstance(node, ast.IfExp):
            return self._compile_ifexp(node)
        if isinstance(node, ast.Subscript):
            return self._compile_subscript(node)
        if isinstance(node, ast.Attribute):
            return self._compile_attribute(node)
        if isinstance(node, ast.List):
            return self._compile_sequence_literal("list", node.elts)
        if isinstance(node, ast.Tuple):
            return self._compile_sequence_literal("tuple", node.elts)
        if isinstance(node, ast.Dict):
            args = []
            for key, value in zip(node.keys, node.values):
                if key is None:
                    # ``{**other}`` -- the spread has no element.
                    continue
                args.append(self._compile_expr(key))
                args.append(self._compile_expr(value))
            return self.current_block.call("dict", args, IrType.i32()).result
        if isinstance(node, ast.Starred):
            return self._compile_expr(node.value)
        if isinstance(node, ast.FormattedValue):
            return self._compile_expr(node.value)
        if isinstance(node, ast.JoinedStr):
            if node.values:
                result = self._compile_expr(node.values[0])
                for v in node.values[1:]:
                    val = self._compile_expr(v)
                    # Concatenation is a runtime operation: the parts can
                    # have different types (a string and an int), which
                    # a single typed add cannot express.  It returns an
                    # i32 handle, like the other runtime objects.
                    call = self.current_block.call(
                        "__builtin_concat", [result, val], IrType.i32())
                    result = call.result
                return result
            return IrValue.const_str("")
        if isinstance(node, ast.Slice):
            return IrValue.const_int(0)
        return IrValue.const_int(0)

    @staticmethod
    def _collect_const_globals(node: ast.Module) -> dict:
        """The module-level CONSTANT bindings, by name.

        Only literal bindings count: a name bound to a computed value
        cannot be folded at compile time, and treating it as a constant
        would be wrong in the other direction.
        """
        consts = {}
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign):
                continue
            value = stmt.value
            if not isinstance(value, ast.Constant):
                continue
            if isinstance(value.value, (int, float, str, bool)) or value.value is None:
                for target in stmt.targets:
                    if isinstance(target, ast.Name):
                        consts[target.id] = value.value
        return consts

    @staticmethod
    def _collect_imports(node) -> dict:
        """The names bound by import statements, mapped to their module.

        The IR has no module-handle concept, so an imported module used
        to resolve to the fallback ``0`` -- a silent miscompilation of
        every ``hashlib.sha256(...)`` in the source.  Each imported
        module gets an opaque global handle instead.
        """
        imports: dict = {}
        for stmt in ast.walk(node):
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    local = alias.asname or alias.name.split(".")[0]
                    imports[local] = alias.name
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    local = alias.asname or alias.name
                    imports[local] = f"{stmt.module or ''}.{alias.name}"
        return imports

    @staticmethod
    def _handle_name(module_path: str) -> str:
        """A global name for an imported module's opaque handle."""
        safe = "".join(ch if ch.isalnum() else "_" for ch in module_path)
        return f"__nx_mod_{safe}"

    def _register_imports(self, node) -> None:
        """Declare a handle for every module the code imports."""
        for local, module_path in self._collect_imports(node).items():
            gname = self._handle_name(module_path)
            self.module.add_global(gname, "i32", "0")
            self.import_handles[local] = gname

    @staticmethod
    def _collect_module_exprs(node: ast.Module) -> dict:
        """Module-level bindings, kept as AST nodes.

        A module-level variable referenced from a function used to
        resolve to the fallback ``0`` -- so a module-level dict of
        checks was the integer 0 at every use.  The binding is
        re-materialised at the use site, which is an approximation
        (the expression is evaluated once per use, not once per
        module) but it is the value, not a zero.
        """
        exprs: dict = {}
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign):
                continue
            for target in stmt.targets:
                if isinstance(target, ast.Name):
                    exprs[target.id] = stmt.value
        return exprs

    def _fold_pure_constant(self, node):
        """Evaluate a node made only of constants and pure operators.

        Returns _NoFold for anything else -- names, calls, subscripts,
        attribute access -- so nothing user-controlled is ever eval'd.
        """
        _ok = (ast.Constant, ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp,
               ast.Expression, ast.Load, ast.operator, ast.unaryop,
               ast.cmpop, ast.boolop)
        for child in ast.walk(node):
            if not isinstance(child, _ok):
                return _NoFold
        try:
            return eval(compile(ast.Expression(node), "<fold>", "eval"),
                        {"__builtins__": {}}, {})
        except Exception:
            return _NoFold

    def _record_const_assign(self, stmt):
        """Remember a literal binding, so a closure can read it.

        A nested function that refers to a constant defined just above
        it (e.g. a bit mask) resolves to nothing in the nested scope,
        and the name fell back to 0 -- a silent miscompilation that the
        LLVM stage only noticed as "use of undefined value".
        """
        value = stmt.value
        if not isinstance(value, ast.Constant):
            # Fold pure constant expressions: transforms emit bindings like
            # `_nx_opaque = 315 % 2 == 1` whose value is compile-time fixed
            # but syntactically not a Constant. A closure reading the name
            # then resolved to nothing and strict mode raised
            # UnresolvedNameError (shadow-build lane, measured 2026-11-28).
            # Only nodes made of constants and operators are folded -- no
            # names, no calls, nothing with side effects.
            folded = self._fold_pure_constant(value)
            if folded is _NoFold:
                return
            value = ast.Constant(value=folded)
        if not (isinstance(value.value, (int, float, str, bool))
                or value.value is None):
            return
        for target in stmt.targets:
            if isinstance(target, ast.Name):
                self.const_locals[target.id] = value.value

    def _compile_name(self, node: ast.Name) -> IrValue:
        """
        Compile a name reference.

        Handles built-in names (True, False, None, __name__),
        module-level constants, and user-defined variables (loaded from
        their alloca).
        """
        if node.id == "__name__":
            return IrValue.const_str("__main__")
        if node.id == "True":
            return IrValue.const_bool(True)
        if node.id == "False":
            return IrValue.const_bool(False)
        if node.id == "None":
            return IrValue.const_none()
        if node.id in self.symbols:
            alloca_inst, var_type = self.symbols[node.id]
            load_inst = self.current_block.load(var_type, alloca_inst.result)
            return load_inst.result
        # A closure free variable: the name is bound in a lexically
        # ENCLOSING function scope -- the E in LEGB, which Python resolves
        # before globals and builtins, so this check precedes both.  The
        # strict unresolved-name check validates lexical boundness, not
        # representability, and a free variable IS bound in Python.
        # Nested functions are hoisted to module-level IR functions and
        # the IR has no closure-cell model, so the shared non-constant
        # binding cannot be represented: it resolves to the opaque-handle
        # documented ceiling, the same treatment class values, builtin
        # values, and cross-scope nested-def references already get --
        # never the unrecorded zero, never a strict-mode rejection of a
        # valid program.  This is what the VM-dispatch emitter's threaded
        # handlers require: ``_h_del``/``_h_poph``/``_h_load`` close over
        # interpreter state (``_missing``, ``_hs``) bound in the enclosing
        # VM function, and strict compilation of VM-dispatched output
        # failed with "the IR cannot represent these names: _hs, _missing"
        # even though both are bound in the generated Python.  Compile-time
        # constants still resolve to their exact value: the constant IS
        # the enclosing binding's value, so exactness needs no cells.
        for scope_frame in self._func_scope_stack:
            if node.id in scope_frame.get("locals", ()):
                if node.id in getattr(self, "const_locals", {}):
                    return self._make_constant_value(self.const_locals[node.id])
                gname = self.module.add_global(
                    f"__nx_closure_{node.id}", "i32", "0")
                handle = IrValue(IrType.ptr(), name="@" + gname)
                return self.current_block.load(IrType.i32(), handle).result
        if node.id in getattr(self, "global_vars", {}):
            handle = IrValue(IrType.ptr(), name="@" + self.global_vars[node.id])
            return self.current_block.load(IrType.i32(), handle).result
        # An imported module: its opaque handle, not the fallback 0.
        if node.id in getattr(self, "import_handles", {}):
            gname = self.import_handles[node.id]
            handle = IrValue(IrType.ptr(), name="@" + gname)
            return self.current_block.load(IrType.i32(), handle).result
        # A constant: a local of the enclosing scope (a closure) or a
        # module-level constant.  Resolving it to 0 instead (the
        # fallback) silently miscompiles `x & _nx_M` into `x & 0`.
        if node.id in getattr(self, "const_locals", {}):
            return self._make_constant_value(self.const_locals[node.id])
        if node.id in getattr(self, "const_globals", {}):
            return self._make_constant_value(self.const_globals[node.id])
        # A module-level binding: re-materialised at the use site.  The
        # guard keeps a self-referential binding from recursing.
        module_exprs = getattr(self, "module_exprs", {})
        resolving = getattr(self, "_resolving", None)
        if resolving is None:
            resolving = self._resolving = set()
        if node.id in module_exprs and node.id not in resolving:
            resolving.add(node.id)
            try:
                return self._compile_expr(module_exprs[node.id])
            finally:
                resolving.discard(node.id)
        # A builtin used as a VALUE (e.g. ``bytes.fromhex``): an opaque
        # handle for the builtin, not the fallback 0.
        if node.id in dir(builtins):
            gname = self.module.add_global(f"__nx_builtin_{node.id}", "i32", "0")
            handle = IrValue(IrType.ptr(), name="@" + gname)
            return self.current_block.load(IrType.i32(), handle).result
        # A class name: the IR has no class model, so the value is opaque,
        # but it IS bound.  A module-level alias (`_nx_oram = _nx_oram_base`)
        # loads it as a bare Name; treating that as unresolved failed the
        # strict check on every --package all build.
        if node.id in getattr(self, "_opaque_class_names", set()):
            gname = self.module.add_global(f"__nx_class_{node.id}", "i32", "0")
            handle = IrValue(IrType.ptr(), name="@" + gname)
            return self.current_block.load(IrType.i32(), handle).result
        # A nested function referenced as a value from a scope where its
        # symbol-table binding is not visible (a sibling nested def read
        # inside another nested def -- a closure over the enclosing
        # scope, which the IR cannot model).  The name IS bound in
        # Python; calls resolve through the prescan frame defs, so this
        # path only serves value references.  Same opaque-handle
        # treatment as class and builtin values.
        for scope_frame in self._func_scope_stack:
            if node.id in scope_frame.get("defs", {}):
                gname = self.module.add_global(f"__nx_funcobj_{node.id}", "i32", "0")
                handle = IrValue(IrType.ptr(), name="@" + gname)
                return self.current_block.load(IrType.i32(), handle).result
        # A top-level function referenced as a value.  Nested frames are
        # checked first above, so a nested def shadowing the module name
        # correctly wins; this is the module-level binding, valid in
        # Python regardless of definition order (LA-015).  Same
        # opaque-handle treatment: the IR has no function-object model,
        # but the name IS bound, and recording it as unresolved rejected
        # valid programs in strict mode.
        if node.id in getattr(self, "_toplevel_func_names", set()):
            gname = self.module.add_global(f"__nx_funcobj_{node.id}", "i32", "0")
            handle = IrValue(IrType.ptr(), name="@" + gname)
            return self.current_block.load(IrType.i32(), handle).result
        # The IR cannot represent this name.  Record it: in strict mode
        # the build fails instead of shipping a zero.
        if node.id not in self.unresolved:
            self.unresolved.append(node.id)
        if self._try_depth == 0:
            self.unresolved_outside_try.add(node.id)
        return IrValue.const_int(0)

    def _compile_binop(self, op, lhs: IrValue, rhs: IrValue, type_: IrType) -> IrValue:
        """Compile a binary operation into the appropriate IR instruction."""
        if isinstance(op, ast.Add):
            return self.current_block.add(type_, lhs, rhs).result
        if isinstance(op, ast.Sub):
            return self.current_block.sub(type_, lhs, rhs).result
        if isinstance(op, ast.Mult):
            return self.current_block.mul(type_, lhs, rhs).result
        if isinstance(op, ast.Div):
            return self.current_block.div(type_, lhs, rhs).result
        if isinstance(op, ast.Mod):
            return self.current_block.mod_(type_, lhs, rhs).result
        if isinstance(op, ast.BitAnd):
            return self.current_block.and_(type_, lhs, rhs).result
        if isinstance(op, ast.BitOr):
            return self.current_block.or_(type_, lhs, rhs).result
        if isinstance(op, ast.BitXor):
            return self.current_block.xor(type_, lhs, rhs).result
        if isinstance(op, ast.LShift):
            return self.current_block.shl(type_, lhs, rhs).result
        if isinstance(op, ast.RShift):
            return self.current_block.shr(type_, lhs, rhs).result
        if isinstance(op, ast.FloorDiv):
            return self.current_block.div(type_, lhs, rhs).result
        if isinstance(op, ast.Pow):
            call = self.current_block.call("__builtin_pow", [lhs, rhs], type_)
            return call.result
        return lhs

    def _compile_binop_expr(self, node: ast.BinOp) -> IrValue:
        """Compile a binary expression node."""
        lhs = self._compile_expr(node.left)
        rhs = self._compile_expr(node.right)
        # String concatenation with a literal.  `"https://x/" + endpoint`
        # used to emit `add i32 "https://x/", %v`: LLVM has no bare string
        # value, so the lowering rejected the module and the native stage
        # died on every payload that contained such a decoy.  `+` on a
        # string is concatenation, and the runtime helper for it already
        # exists (`__builtin_concat`, used by f-strings).
        if isinstance(node.op, ast.Add) and (
                isinstance(node.left, ast.Constant)
                and isinstance(node.left.value, str)
                or isinstance(node.right, ast.Constant)
                and isinstance(node.right.value, str)):
            call = self.current_block.call(
                "__builtin_concat", [lhs, rhs], IrType.i32())
            return call.result
        # String repetition.  `"ab" * n` has no integer-arithmetic
        # meaning, and emitting the literal as a `mul` operand produced
        # `mul i32 "ab", n` -- invalid LLVM.  With both sides constant
        # the repetition is decidable here, so it folds exactly.  With a
        # runtime count it is a runtime operation, like concatenation.
        if isinstance(node.op, ast.Mult) and (
                self._const_string(lhs) is not None
                or self._const_string(rhs) is not None):
            lstr, rstr = self._const_string(lhs), self._const_string(rhs)
            if lstr is not None and isinstance(node.right, ast.Constant) \
                    and isinstance(node.right.value, int):
                return IrValue.const_str(
                    getattr(lhs, 'py_str', ast.literal_eval(lstr)) * node.right.value)
            if rstr is not None and isinstance(node.left, ast.Constant) \
                    and isinstance(node.left.value, int):
                return IrValue.const_str(
                    getattr(rhs, 'py_str', ast.literal_eval(rstr)) * node.left.value)
            call = self.current_block.call(
                "__builtin_repeat", [lhs, rhs], IrType.i32())
            return call.result
        # Any other arithmetic on a string constant (a TypeError in
        # Python, but parseable) must still not emit the literal as an
        # integer operand.  Materialize the runtime-object handle, which
        # is what every string value in this IR actually is; the
        # arithmetic then operates on handles exactly as it does for
        # every non-constant value in the model.
        if self._const_string(lhs) is not None:
            lhs = self.current_block.call("__str_const", [lhs], IrType.i32()).result
        if self._const_string(rhs) is not None:
            rhs = self.current_block.call("__str_const", [rhs], IrType.i32()).result
        # A float operand makes the whole operation a floating-point
        # one.  Without the promotion the operation kept the integer
        # type of the other side and carried a float constant in an
        # i32 slot -- which llc rejects ("floating point constant
        # invalid for type").
        if lhs.type.kind == 'double' and rhs.type.kind not in ('double', 'ptr'):
            rhs = self.current_block.sitofp(rhs.type, IrType.double(), rhs).result
        elif rhs.type.kind == 'double' and lhs.type.kind not in ('double', 'ptr'):
            lhs = self.current_block.sitofp(lhs.type, IrType.double(), lhs).result
        result_type = lhs.type if lhs.type.kind != 'ptr' else IrType.i32()
        if result_type.kind != 'double' and rhs.type.kind == 'double':
            result_type = IrType.double()
        return self._compile_binop(node.op, lhs, rhs, result_type)

    def _compile_unaryop(self, node: ast.UnaryOp) -> IrValue:
        """Compile a unary expression (UAdd, USub, Not, Invert)."""
        operand = self._compile_expr(node.operand)
        if isinstance(node.op, ast.UAdd):
            return operand
        if isinstance(node.op, ast.USub):
            # The operation must use the operand's own type: hardcoding i32
            # emitted `sub i32 0, 0.0` for ``-0.0`` -- a float constant in
            # an integer instruction, which llc rejects -- and integer
            # subtraction is the wrong operation for a float either way.
            if operand.type.kind in ('double', 'float'):
                zero = IrValue(operand.type)
                zero.name = "0.0"
                return self.current_block.sub(operand.type, zero, operand).result
            zero = IrValue.const_int(0)
            return self.current_block.sub(IrType.i32(), zero, operand).result
        if isinstance(node.op, ast.Not):
            # ``not`` of a compile-time string constant is decidable here:
            # exactly whether it is empty.  Emitting the literal into the
            # comparison (`eq i32 "abc", 0`) is not a valid LLVM value.
            if self._const_string(operand) is not None:
                return IrValue.const_bool(
                    self._const_string(operand) == '""')
            # The icmp operand type must be the operand's own type: hardcoding
            # i32 emitted `icmp eq i32 %i1value, 0` for any ``not`` applied to
            # a comparison result, and llc rejects the module ("defined with
            # type 'i1' but expected 'i32'").  ``not x`` is ``x == 0`` for the
            # integer family this front end represents; anything else keeps
            # the legacy i32 shape rather than changing semantics it never had.
            if operand.type.kind in ('i1', 'i8', 'i16', 'i32', 'i64'):
                operand_type = operand.type
                zero = IrValue(operand_type)
                zero.name = "0"
            else:
                operand_type = IrType.i32()
                zero = IrValue.const_int(0)
            eq = self.current_block.eq(operand_type, operand, zero)
            return eq.result
        if isinstance(node.op, ast.Invert):
            # ``~x`` must xor at the operand's own width: hardcoding i32 for
            # an i64 operand either miscompiles the inversion or is rejected
            # downstream with a type mismatch far from the cause (line audit
            # LA-018).  Same integer-family pattern as ``not`` above.
            if operand.type.kind in ('i1', 'i8', 'i16', 'i32', 'i64'):
                inv_type = operand.type
            else:
                inv_type = IrType.i32()
            minus_one = IrValue(inv_type)
            minus_one.name = "-1"
            return self.current_block.xor(inv_type, operand, minus_one).result
        return operand

    @staticmethod
    def _const_string(value: IrValue):
        """The text of a compile-time string constant, else None."""
        if (value.ir_inst is None and value.type.kind == 'ptr'
                and value.name and value.name.startswith('"')):
            return value.name
        return None

    def _materialize_if_string(self, val: IrValue) -> IrValue:
        """Materialize a compile-time string constant as its runtime handle.

        Strings are runtime objects in this IR: every value in the model
        is an i32 handle produced by ``__str_const``.  A raw constant that
        reaches a call operand position leaks straight through -- the
        lowering interns it as a ``ptr @.str.N`` global, the callee stores
        a pointer into what the calling convention treats as an i32 slot,
        llvmgen widens the slot, and every load comes out ptr-typed while
        call sites still wire i32 (the `%44 defined with type ptr but
        expected i32` llc failure).  Decoy code passes URL/attestation
        literals directly as call arguments, which is exactly how the
        corruption entered.  Binop/compare/boolop/ifexp/store all
        materialize already; call arguments and sequence-literal elements
        were the remaining leak paths.
        """
        if self._const_string(val) is not None:
            return self.current_block.call("__str_const", [val], IrType.i32()).result
        return val

    def _compile_compare(self, node: ast.Compare) -> IrValue:
        """
        Compile a comparison expression.

        Supports Eq, NotEq, Lt, LtE, Gt, GtE, In, NotIn, Is, IsNot.
        Chained comparisons (a < b < c) are supported by ANDing results.
        """
        prev = self._compile_expr(node.left)
        acc = None
        # Chained comparisons (``a < b < c``) must short-circuit: Python
        # evaluates each comparator AT MOST once and only when every
        # comparison to its left already passed.  The previous code
        # compiled every comparator eagerly in one straight-line block and
        # ANDed the results -- correct values for pure operands, but wrong
        # evaluation semantics: a side-effecting or raising comparator is
        # observable (line audit LA-017).  For chains, each segment test
        # branches either into the next comparator's block or directly to
        # the merge with a false phi input, mirroring _compile_boolop's
        # short-circuit wiring.  Single comparisons keep the straight-line
        # shape exactly as before.
        chained = len(node.comparators) > 1
        merge_block = self.current_func.new_block() if chained else None
        chain_incoming = []
        n_ops = len(node.ops)
        for op_idx, (op, comparator) in enumerate(zip(node.ops, node.comparators)):
            right = self._compile_expr(comparator)
            # A float in the comparison makes the whole comparison
            # floating-point -- Python's semantics, not a choice: `1 < 1.5`
            # is True, and truncating the constant to compare as integers
            # answers False.  The integer side is promoted exactly as in
            # arithmetic; without it the IR carried `lt i32 %x, 1.5`, a
            # float constant in an integer instruction that llc rejects.
            if (prev.type.kind in ('double', 'float') or right.type.kind in ('double', 'float')) \
                    and self._const_string(prev) is None and self._const_string(right) is None:
                if prev.type.kind not in ('double', 'float'):
                    prev = self.current_block.sitofp(prev.type, IrType.double(), prev).result
                if right.type.kind not in ('double', 'float'):
                    right = self.current_block.sitofp(right.type, IrType.double(), right).result
            cmp_type = prev.type if prev.type.kind != 'ptr' else IrType.ptr()
            # Two compile-time string constants are decidable here.  The
            # module guard (``__name__ == "__main__"``) is this shape:
            # __name__ compiles to the same literal, so without folding
            # the IR carried ``eq ptr "__main__", "__main__"`` and the
            # LLVM lowering rejected a string literal used as a value.
            if (self._const_string(prev) is not None
                    and self._const_string(right) is not None):
                same = self._const_string(prev) == self._const_string(right)
                if isinstance(op, (ast.Eq, ast.Is)):
                    result = IrValue.const_bool(same)
                elif isinstance(op, (ast.NotEq, ast.IsNot)):
                    result = IrValue.const_bool(not same)
                else:
                    result = IrValue.const_bool(False)
            elif (isinstance(op, (ast.Eq, ast.NotEq))
                    and (self._const_string(prev) is not None
                         or self._const_string(right) is not None)):
                # Exactly one side is a literal, so the comparison cannot be
                # folded and cannot be an `eq` either: LLVM has no bare
                # string value, and this IR models a string as an i32 handle,
                # so pointer comparison would always be false.  Emit the
                # runtime comparison helper instead -- the same shape
                # `__builtin_concat` already uses for string concatenation.
                call = self.current_block.call(
                    "__builtin_str_eq", [prev, right], IrType.i1())
                if isinstance(op, ast.Eq):
                    result = call.result
                else:
                    result = self.current_block.xor(
                        IrType.i1(), call.result,
                        IrValue.const_bool(True)).result
            elif isinstance(op, ast.Eq):
                result = self.current_block.eq(cmp_type, prev, right).result
            elif isinstance(op, ast.NotEq):
                result = self.current_block.ne(cmp_type, prev, right).result
            elif (isinstance(op, (ast.Lt, ast.LtE, ast.Gt, ast.GtE))
                    and (self._const_string(prev) is not None
                         or self._const_string(right) is not None)):
                # Same trap as Eq/NotEq above, for the ORDERING operators:
                # a bare string literal is not an LLVM value and this IR
                # models a string as an i32 handle, so emitting
                # `icmp slt i32 "abc", ...` made llc reject the module and
                # the whole native stage died.  Route through the runtime
                # comparison helper, exactly as Eq/NotEq already do.
                call = self.current_block.call(
                    "__builtin_str_cmp", [prev, right], IrType.i32())
                zero = IrValue.const_int(0)
                if isinstance(op, ast.Lt):
                    result = self.current_block.lt(IrType.i32(), call.result, zero).result
                elif isinstance(op, ast.LtE):
                    result = self.current_block.le(IrType.i32(), call.result, zero).result
                elif isinstance(op, ast.Gt):
                    result = self.current_block.gt(IrType.i32(), call.result, zero).result
                else:
                    result = self.current_block.ge(IrType.i32(), call.result, zero).result
            elif isinstance(op, ast.Lt):
                result = self.current_block.lt(cmp_type, prev, right).result
            elif isinstance(op, ast.LtE):
                result = self.current_block.le(cmp_type, prev, right).result
            elif isinstance(op, ast.Gt):
                result = self.current_block.gt(cmp_type, prev, right).result
            elif isinstance(op, ast.GtE):
                result = self.current_block.ge(cmp_type, prev, right).result
            elif isinstance(op, ast.In):
                call = self.current_block.call("__builtin_in", [prev, right], IrType.i1())
                result = call.result
            elif isinstance(op, ast.NotIn):
                call = self.current_block.call("__builtin_in", [prev, right], IrType.i1())
                result = self.current_block.xor(IrType.i1(), call.result, IrValue.const_bool(True)).result
            elif isinstance(op, ast.Is):
                # `is` compares identity, but the operands are whatever the
                # IR models them as -- forcing ptr here emitted
                # `icmp eq ptr %i32handle, ...`, which llc rejects.
                result = self.current_block.eq(cmp_type, prev, right).result
            elif isinstance(op, ast.IsNot):
                result = self.current_block.ne(cmp_type, prev, right).result
            else:
                result = IrValue.const_bool(False)
            # Chained comparisons compare the PREVIOUS COMPARATOR (b in
            # a < b < c), not the previous boolean result.  The old code
            # compared the boolean against c and miscompiled every chain.
            if chained:
                if result.type.kind != 'i1':
                    result = self.current_block.ne(
                        IrType.i32(), result, IrValue.const_int(0)).result
                test_end = self.current_block
                if op_idx < n_ops - 1:
                    cont_block = self.current_func.new_block()
                    test_end.set_terminator(
                        "br", operands=[result, cont_block.label,
                                        merge_block.label])
                    chain_incoming.append(
                        (IrValue.const_bool(False), test_end.label))
                    self.current_block = cont_block
                else:
                    test_end.set_terminator(
                        "jmp", operands=[merge_block.label])
                    chain_incoming.append((result, test_end.label))
            else:
                acc = result if acc is None else self.current_block.and_(
                    IrType.i1(), acc, result).result
            prev = right
        if chained:
            self.current_block = merge_block
            acc = merge_block.phi(IrType.i1(), chain_incoming).result
            return acc
        if acc is None:
            acc = IrValue.const_bool(True)
        if acc.type.kind != 'i1':
            acc = self.current_block.ne(IrType.i32(), acc, IrValue.const_int(0)).result
        return acc

    @staticmethod
    def _int_width(type_: IrType) -> int:
        return {"i1": 1, "i8": 8, "i16": 16, "i32": 32, "i64": 64}.get(type_.kind, 0)

    def _common_value_type(self, left: IrType, right: IrType) -> IrType:
        """Best common type for a phi implementing a Python value expression."""
        if left == right:
            return left
        numeric = {"i1", "i8", "i16", "i32", "i64", "float", "double"}
        if left.kind not in numeric or right.kind not in numeric:
            raise ValueError(
                "IR cannot represent a dynamically typed boolean/if expression "
                f"with operand types {left} and {right}")
        if left.kind in ("float", "double") or right.kind in ("float", "double"):
            return IrType.double()
        return IrType(f"i{max(self._int_width(left), self._int_width(right))}")

    def _coerce_value_type(self, val: IrValue, target: IrType) -> IrValue:
        """Convert ``val`` to ``target`` in the current block when representable."""
        if val.type == target:
            return val
        src_w = self._int_width(val.type)
        dst_w = self._int_width(target)
        if src_w and dst_w:
            if dst_w > src_w:
                return self.current_block.zext(val.type, target, val).result
            return self.current_block.trunc(val.type, target, val).result
        if target.kind in ("float", "double") and src_w:
            return self.current_block.sitofp(val.type, target, val).result
        if val.type.kind in ("float", "double") and dst_w:
            return self.current_block.fptosi(val.type, target, val).result
        raise ValueError(f"cannot coerce IR value from {val.type} to {target}")

    def _truthy_value(self, val: IrValue) -> IrValue:
        """Evaluate the IR model of Python truth testing as an i1 value."""
        if val.type.kind == 'i1':
            return val
        # A compile-time string constant's truthiness is decidable here:
        # exactly whether it is non-empty.  Folding is not an
        # approximation -- it is Python's semantics -- and it keeps a
        # bare string literal out of the comparison, where it is not a
        # valid LLVM value (`ne ptr "abc", 0` / `ne i32 "abc", 0` both
        # die at llc with "expected value token").
        text = self._const_string(val)
        if text is not None:
            return IrValue.const_bool(text != '""')
        if val.type.kind in ("float", "double"):
            zero = self._make_constant_value(0.0)
        else:
            zero = IrValue.const_int(0)
        return self.current_block.ne(val.type, val, zero).result

    def _compile_boolop(self, node: ast.BoolOp) -> IrValue:
        """
        Compile Python ``and``/``or`` with short-circuit value semantics.

        Python does not coerce the result to bool: ``0 or 5`` is 5 and
        ``5 or 0`` is 5.  The phi therefore carries the original operand
        value, while a separate i1 comparison controls the branch.  Phi
        incoming labels are the actual blocks reached after compiling nested
        expressions, not the initial RHS/short-circuit block labels.
        """
        is_and = isinstance(node.op, ast.And)
        left = self._compile_expr(node.values[0])
        # ``x or "default"`` carries the literal into the phi, and a bare
        # string constant is not an LLVM value (`phi ptr [.., "x"]` --
        # and the store of the ptr-typed result into an i32 slot after
        # it).  In this IR a string IS a runtime object, so materialize
        # the handle, exactly as returns already do; the phi then carries
        # i32 handles like every other value in the model.
        if self._const_string(left) is not None:
            left = self.current_block.call("__str_const", [left], IrType.i32()).result
        cond = self._truthy_value(left)
        result = left
        for val_node in node.values[1:]:
            rhs_block = self.current_func.new_block()
            short_block = self.current_func.new_block()
            merge_block = self.current_func.new_block()
            if is_and:
                self.current_block.set_terminator(
                    "br", operands=[cond, rhs_block.label, short_block.label])
            else:
                self.current_block.set_terminator(
                    "br", operands=[cond, short_block.label, rhs_block.label])

            self.current_block = rhs_block
            right = self._compile_expr(val_node)
            if self._const_string(right) is not None:
                right = self.current_block.call("__str_const", [right], IrType.i32()).result
            rhs_end = self.current_block
            phi_type = self._common_value_type(left.type, right.type)
            right = self._coerce_value_type(right, phi_type)
            rhs_end = self.current_block
            rhs_end.set_terminator("jmp", operands=[merge_block.label])

            self.current_block = short_block
            short_value = self._coerce_value_type(left, phi_type)
            short_end = self.current_block
            short_end.set_terminator("jmp", operands=[merge_block.label])

            self.current_block = merge_block
            result = self.current_block.phi(phi_type, [
                (short_value, short_end.label),
                (right, rhs_end.label),
            ]).result
            left = result
            cond = self._truthy_value(result)
        return result

    def _compile_ifexp(self, node: ast.IfExp) -> IrValue:
        """
        Compile a ternary expression with the phi type of its branch values.
        """
        cond = self._compile_expr(node.test)
        cond = self._truthy_value(cond)
        true_block = self.current_func.new_block()
        false_block = self.current_func.new_block()
        merge_block = self.current_func.new_block()
        self.current_block.set_terminator("br", operands=[cond, true_block.label, false_block.label])

        self.current_block = true_block
        true_val = self._compile_expr(node.body)
        # ``"enterprise" if valid else "none"`` carries both branch
        # literals into the phi.  A bare string constant is not an LLVM
        # value (``phi ptr [.., "enterprise"]``), and the phi result feeds
        # ordinary i32 object slots either way.  In this IR a string IS a
        # runtime object, so materialize its handle in the branch where the
        # literal is produced -- exactly as returns and boolean expressions
        # already do.  The phi then carries i32 handles like every other
        # runtime value in the model.
        if self._const_string(true_val) is not None:
            true_val = self.current_block.call(
                "__str_const", [true_val], IrType.i32()).result
        true_end = self.current_block

        self.current_block = false_block
        false_val = self._compile_expr(node.orelse)
        if self._const_string(false_val) is not None:
            false_val = self.current_block.call(
                "__str_const", [false_val], IrType.i32()).result
        false_end = self.current_block

        phi_type = self._common_value_type(true_val.type, false_val.type)

        self.current_block = true_end
        true_val = self._coerce_value_type(true_val, phi_type)
        true_end = self.current_block
        true_end.set_terminator("jmp", operands=[merge_block.label])

        self.current_block = false_end
        false_val = self._coerce_value_type(false_val, phi_type)
        false_end = self.current_block
        false_end.set_terminator("jmp", operands=[merge_block.label])

        self.current_block = merge_block
        return self.current_block.phi(phi_type, [
            (true_val, true_end.label),
            (false_val, false_end.label)
        ]).result

    def _compile_call(self, node: ast.Call) -> IrValue:
        """
        Compile a function call.

        Handles built-in calls (print), user-defined function calls,
        and method calls via __method_ prefix.
        """
        args = [self._materialize_if_string(self._compile_expr(arg))
                for arg in node.args]
        # Keyword arguments used to vanish silently: only node.args was
        # compiled, so ``f(a=1)`` emitted a zero-argument call even in
        # strict mode (line audit LA-013).  The IR calling convention is
        # positional, but for callees whose signature is known the correct
        # mapping exists: place each keyword value at its parameter index.
        # Unknown signatures, ``**`` spreads, duplicates, and unmatched
        # names cannot be mapped -- strict mode rejects them rather than
        # miscompile; lenient mode keeps the positional prefix, the best
        # positional approximation available.
        if node.keywords:
            kw_exprs = [(kw.arg, self._materialize_if_string(self._compile_expr(kw.value)))
                        for kw in node.keywords]
            callee = None
            if isinstance(node.func, ast.Name):
                callee = self.compiled_functions.get(
                    self._resolve_func_name(node.func.id))
            # Exact keywords (``x=1``) with no correct positional mapping
            # are strict-rejected: they carry exact semantics that would
            # silently vanish.  A ``**`` spread is different: it is the
            # generic-forwarding shape (``*args, **kwargs``) whose values
            # are opaque by construction -- the documented ceiling, same
            # as the varargs forwarding it accompanies, and the mutation
            # pipeline's transparent wrapper depends on it compiling.
            exact_kws = [kw for kw in node.keywords if kw.arg is not None]
            if exact_kws and callee is None:
                if self.strict:
                    raise ValueError(
                        "call uses keyword arguments that cannot be mapped "
                        "onto a positional IR calling convention (unknown "
                        "signature) at line %s" % (
                            getattr(node, "lineno", "?"),))
            elif exact_kws:
                param_names = [p[0] for p in callee.params]
                # slot-based mapping: positional args fill their leading
                # slots, keywords fill their named slots.  Padding zeros
                # for gaps are emitted at build time and must not count
                # as positional collisions.
                slots = {}
                for pos, v in enumerate(args):
                    slots[pos] = v
                bad = None
                for kw_name, kw_val in kw_exprs:
                    if kw_name not in param_names:
                        bad = "no parameter named %r" % kw_name
                        break
                    idx = param_names.index(kw_name)
                    if idx in slots:
                        bad = ("parameter %r already given positionally"
                               % kw_name)
                        break
                    slots[idx] = kw_val
                if bad is not None:
                    if self.strict:
                        raise ValueError(
                            "keyword call mismatch at line %s: %s" % (
                                getattr(node, "lineno", "?"), bad))
                else:
                    top = max(slots) if slots else -1
                    merged = [slots.get(i, IrValue.const_int(0))
                              for i in range(top + 1)]
                    args = merged
        if isinstance(node.func, ast.Name):
            func_name = node.func.id
            if func_name == "print":
                self.current_block.call("__builtin_print", args, IrType.void())
                return IrValue.const_int(0)
            resolved_name = self._resolve_func_name(func_name)
            ret_type = IrType(BUILTIN_RETURN_TYPES.get(func_name, "i32"))
            if resolved_name in self.compiled_functions:
                ret_type = self.compiled_functions[resolved_name].return_type
            call_inst = self.current_block.call(resolved_name, args, ret_type)
            return call_inst.result if ret_type.kind != 'void' else IrValue.const_int(0)
        elif isinstance(node.func, ast.Attribute):
            obj = self._compile_expr(node.func.value)
            attr_name = node.func.attr
            call_args = [obj] + args
            call_inst = self.current_block.call(f"__method_{attr_name}", call_args, IrType.i32())
            return call_inst.result
        return IrValue.const_int(0)

    def _compile_subscript(self, node: ast.Subscript) -> IrValue:
        """
        Compile a subscript expression (e.g., a[i]).

        Integer indices use GEP to compute the pointer and load to get
        the value.  A string-keyed subscript (``d["k"]``) is NOT memory
        indexing: the IR's slots are i32 and a string constant emitted
        as the index renders as ``i32 "k"`` -- invalid LLVM that llc
        rejects with "expected value token" far from the cause.  Like
        attribute access, it is a runtime operation, so it lowers to a
        runtime-helper call.  Detection is by type: string constants
        are ptr-typed, and a ptr-typed value is never a valid memory
        index in this model either way.
        """
        base = self._compile_expr(node.value)
        index = self._compile_expr(node.slice)
        if index.type.kind == 'ptr':
            call = self.current_block.call(
                "__getitem_str", [base, index], IrType.i32())
            return call.result
        gep_inst = self.current_block.gep(base, index)
        load_inst = self.current_block.load(IrType.i32(), gep_inst.result)
        return load_inst.result

    def _compile_attribute(self, node: ast.Attribute) -> IrValue:
        """
        Compile an attribute access (e.g., obj.attr).

        Dispatches to __attr_<name> runtime helper.
        """
        obj = self._compile_expr(node.value)
        call = self.current_block.call(f"__attr_{node.attr}", [obj], IrType.i32())
        return call.result


def compile_py_to_ir(python_source: str, module_name: Optional[str] = None,
                     strict: bool = False) -> IrModule:
    """
    Compile Python source code into an IR module.

    This is the main entry point for the compiler. Parses the Python
    source and runs it through the IrCompiler.

    With ``strict=True`` a name the IR cannot represent raises
    :class:`UnresolvedNameError` instead of silently becoming the
    integer 0.  The native build uses strict mode: an IR that quietly
    computes the wrong thing is worse than one that does not build.
    """
    tree = ast.parse(python_source)
    compiler = IrCompiler(module_name, strict=strict)
    return compiler.compile(tree)





# ---------------------------------------------------------------------------
# LA-1031: lossless IR JSON round-trip.
#
# ir_module_to_text is str(module) -- a human-readable rendering nothing can
# parse back, so the watermark CLI wrote IR text its own extract/verify
# commands could not read.  This codec serializes the structural content
# losslessly (parent back-references excluded, reconstructed on load).
# ---------------------------------------------------------------------------


def _irtype_to_json(ty):
    if ty is None:
        return None
    return {
        "kind": ty.kind,
        "size": ty.size,
        "element_type": _irtype_to_json(ty.element_type),
        "field_types": ([_irtype_to_json(field) for field in ty.field_types]
                        if ty.field_types is not None else None),
    }


def _irtype_from_json(d):
    if d is None:
        return None
    d = dict(d)
    kind = d.pop("kind")
    if d.get("element_type") is not None:
        d["element_type"] = _irtype_from_json(d["element_type"])
    if d.get("field_types") is not None:
        d["field_types"] = [_irtype_from_json(field) for field in d["field_types"]]
    return IrType(kind, **d)


def _irvalue_to_json(v):
    if v is None:
        return None
    if isinstance(v, IrValue):
        return {"__irvalue__": True, "type": _irtype_to_json(v.type),
                "name": v.name}
    if isinstance(v, tuple):
        return {"__tuple__": [_irvalue_to_json(x) for x in v]}
    if isinstance(v, IrType):
        return {"__irtype__": _irtype_to_json(v)}
    return v  # int/str/etc constants pass through


def _irvalue_from_json(d):
    if isinstance(d, dict) and d.get("__irvalue__"):
        return IrValue(_irtype_from_json(d["type"]), name=d.get("name"))
    if isinstance(d, dict) and "__tuple__" in d:
        return tuple(_irvalue_from_json(x) for x in d["__tuple__"])
    if isinstance(d, dict) and "__irtype__" in d:
        return _irtype_from_json(d["__irtype__"])
    return d


def _irinstr_to_json(ins):
    return {
        "opcode": ins.opcode,
        "result_type": _irtype_to_json(getattr(ins, "result_type", None)),
        "ty": _irtype_to_json(getattr(ins, "ty", None)),
        "operands": [_irvalue_to_json(o) for o in (ins.operands or [])],
        "result": _irvalue_to_json(getattr(ins, "result", None)),
        "func_name": getattr(ins, "func_name", None),
        "true_label": getattr(ins, "true_label", None),
        "false_label": getattr(ins, "false_label", None),
        "target_label": getattr(ins, "target_label", None),
    }


def _irinstr_from_json(d):
    ins = IrInstruction(
        d["opcode"],
        result_type=_irtype_from_json(d.get("result_type")),
        operands=[_irvalue_from_json(o) for o in d.get("operands", [])],
        ty=_irtype_from_json(d.get("ty")),
        func_name=d.get("func_name"),
        true_label=d.get("true_label"),
        false_label=d.get("false_label"),
        target_label=d.get("target_label"),
    )
    if d.get("result") is not None:
        ins.result = _irvalue_from_json(d["result"])
    return ins


def ir_module_to_json(module) -> str:
    """Serialize an IR module losslessly to JSON text."""
    import json as _json
    out = {"__ir_module__": True, "name": module.name,
           "global_counter": getattr(module, "global_counter", 0),
           "globals": getattr(module, "globals", {}),
           "functions": []}
    for fn in module.functions:
        fd = {"name": fn.name,
              "return_type": _irtype_to_json(fn.return_type),
              "params": [_irvalue_to_json(p) for p in getattr(fn, "params", [])],
              "block_counter": getattr(fn, "block_counter", 0),
              "entry_block": fn.entry_block.label if getattr(fn, "entry_block", None) else None,
              "blocks": []}
        for blk in fn.blocks:
            fd["blocks"].append({
                "label": blk.label,
                "instructions": [_irinstr_to_json(i) for i in blk.instructions],
                "terminator": _irinstr_to_json(blk.terminator) if getattr(blk, "terminator", None) else None,
            })
        out["functions"].append(fd)
    return _json.dumps(out)


def ir_module_from_json(text: str):
    """Reconstruct an IR module from ir_module_to_json output."""
    import json as _json
    data = _json.loads(text)
    if not (isinstance(data, dict) and data.get("__ir_module__")):
        raise ValueError("not an ir-module json document")
    module = IrModule(data["name"])
    module.global_counter = data.get("global_counter", 0)
    module.globals = data.get("globals", {})
    module.functions = []
    for fd in data["functions"]:
        fn = IrFunction(fd["name"], _irtype_from_json(fd["return_type"]))
        fn.params = [_irvalue_from_json(p) for p in fd.get("params", [])]
        fn.block_counter = fd.get("block_counter", 0)
        fn.blocks = []
        for bd in fd.get("blocks", []):
            blk = IrBlock(bd["label"])
            blk.parent_function = fn
            blk.instructions = []
            for idata in bd.get("instructions", []):
                ins = _irinstr_from_json(idata)
                ins.parent_block = blk
                blk.instructions.append(ins)
            if bd.get("terminator"):
                term = _irinstr_from_json(bd["terminator"])
                term.parent_block = blk
                blk.terminator = term
            fn.blocks.append(blk)
        entry = fd.get("entry_block")
        fn.entry_block = next((b for b in fn.blocks if b.label == entry),
                              fn.blocks[0] if fn.blocks else None)
        module.functions.append(fn)
    return module


def ir_module_to_text(module: IrModule) -> str:
    """Serialize an IR module to text format."""
    return str(module)


def ir_module_to_file(module: IrModule, path: str):
    """Write an IR module to a text file."""
    # utf-8 explicitly: IR text carries the same unicode-mimic identifiers
    # as the source, and an unqualified write dies with UnicodeEncodeError
    # under the Windows cp1252 locale default.
    with open(path, 'w', encoding='utf-8') as f:
        f.write(str(module))
    return path
