"""ROP compilation pipeline — design-time simulation.

Classes:
    GadgetFinder     — Synthetic gadget database modelling what the binary will contain.
    RopCompiler      — Translates IR functions / Python snippets into ROP chains.
    PayloadDisperser — Byte-level dispersion: routes chain control-flow
                       entries through a real jmp-thunk indirection table
                       (remap_through_indirection_table), scatters blobs,
                       encrypts at rest.
    IndirectedChain  — Result of the indirection remap: rewritten chain +
                       materialised thunk table + position-keyed slot map.
    ChainExecutor    — Structural chain simulator used to prove semantic
                       preservation across dispersion transforms.
"""

import ast
import hashlib
import json
import logging
import os
import random

logger = logging.getLogger(__name__)

# Gadget placeholder emitted for unhandled AST nodes: int3 (0xCC) trap.
# A faulting placeholder is fail-loud by design — executing a chain that
# reaches an uncompiled construct raises SIGTRAP instead of silently
# running the wrong semantics.
TRAP_PLACEHOLDER = 0xCC


# ──────────────────────────────────────────────
# Data objects
# ──────────────────────────────────────────────

class Gadget:
    """A single ROP gadget — an address that points to a useful instruction
    sequence ending in a return (0xC3)."""

    __slots__ = ("address", "size", "instructions", "category")

    CATEGORIES = frozenset({
        "pop", "mov", "add", "sub", "mul", "xor", "and", "or", "load",
        "store", "call", "syscall", "jmp", "cmp", "nop", "other",
    })

    def __init__(self, address: int, size: int,
                 instructions: list[str], category: str = "other"):
        self.address = address
        self.size = size
        self.instructions = instructions
        self.category = category if category in self.CATEGORIES else "other"

    @property
    def signature(self) -> str:
        return "; ".join(self.instructions)

    def __repr__(self) -> str:
        return (f"Gadget(0x{self.address:x}, {self.size}B, "
                f"[{self.signature}])")


class RopChain:
    """A compiled ROP chain — a sequence of gadget addresses and inline
    immediate values that will be placed on the stack to emulate a function.

    Entry kinds: every entry is either a control-flow word (``"addr"`` —
    consumed by a ``ret`` as a jump target) or an inline immediate
    (``"imm"`` — consumed raw by a ``pop`` gadget).  The distinction is
    semantically load-bearing: control-flow words may be routed through an
    indirection table, immediates may not (nothing dereferences them at
    runtime).  ``kinds`` is parallel to ``entries`` when known; it is empty
    for chains whose structure was not tracked (e.g. ``from_bytes``).
    """

    __slots__ = ("entries", "source_func", "gadget_map", "kinds")

    KIND_ADDR = "addr"
    KIND_IMM = "imm"

    def __init__(self, entries: list[int] | None = None,
                 source_func: str = "", kinds: list[str] | None = None):
        self.entries = entries or []
        self.source_func = source_func
        self.gadget_map: dict[int, Gadget] = {}
        self.kinds: list[str] = list(kinds) if kinds is not None else []

    @property
    def size_bytes(self) -> int:
        return len(self.entries) * 8

    @property
    def gadget_count(self) -> int:
        return len(self.entries)

    def kinds_valid(self) -> bool:
        """True when ``kinds`` covers every entry with a known kind."""
        return (len(self.kinds) == len(self.entries)
                and all(k in (self.KIND_ADDR, self.KIND_IMM) for k in self.kinds))

    def append_addr(self, addr: int):
        self.entries.append(addr & 0xFFFFFFFFFFFFFFFF)
        self.kinds.append(self.KIND_ADDR)

    def append_imm(self, value: int):
        self.entries.append(value & 0xFFFFFFFFFFFFFFFF)
        self.kinds.append(self.KIND_IMM)

    def to_bytes(self) -> bytes:
        return b"".join(v.to_bytes(8, "little") for v in self.entries)

    @classmethod
    def from_bytes(cls, data: bytes, source_func: str = "") -> "RopChain":
        if len(data) % 8 != 0:
            raise ValueError("ROP chain data must be 8-byte aligned")
        entries = [
            int.from_bytes(data[i:i + 8], "little")
            for i in range(0, len(data), 8)
        ]
        return cls(entries, source_func)

    def __repr__(self) -> str:
        return (f"RopChain({len(self.entries)} entries, "
                f"{self.size_bytes}B, func={self.source_func})")


# ──────────────────────────────────────────────
# Synthetic gadget database
# ──────────────────────────────────────────────

_SYNTHETIC_GADGETS: list[Gadget] = [
    # --- pop;ret ---
    Gadget(0x401000, 2, ["pop rax", "ret"], "pop"),
    Gadget(0x401002, 2, ["pop rbx", "ret"], "pop"),
    Gadget(0x401004, 2, ["pop rcx", "ret"], "pop"),
    Gadget(0x401006, 2, ["pop rdx", "ret"], "pop"),
    Gadget(0x401008, 2, ["pop rdi", "ret"], "pop"),
    Gadget(0x40100A, 2, ["pop rsi", "ret"], "pop"),
    Gadget(0x40100C, 2, ["pop r8", "ret"], "pop"),
    Gadget(0x40100E, 2, ["pop r9", "ret"], "pop"),
    Gadget(0x401010, 2, ["pop rbp", "ret"], "pop"),
    # --- mov reg,reg;ret ---
    Gadget(0x401020, 3, ["mov rdi, rax", "ret"], "mov"),
    Gadget(0x401023, 3, ["mov rax, rdi", "ret"], "mov"),
    Gadget(0x401026, 3, ["mov rsi, rax", "ret"], "mov"),
    Gadget(0x401029, 3, ["mov rax, rsi", "ret"], "mov"),
    Gadget(0x40102C, 3, ["mov rdx, rax", "ret"], "mov"),
    Gadget(0x40102F, 3, ["mov rax, rdx", "ret"], "mov"),
    Gadget(0x401032, 3, ["mov rax, rbx", "ret"], "mov"),
    Gadget(0x401035, 3, ["mov rbx, rax", "ret"], "mov"),
    # --- mov [reg],reg;ret  (store) ---
    Gadget(0x401040, 3, ["mov [rdi], rax", "ret"], "store"),
    Gadget(0x401043, 3, ["mov [rdi], rbx", "ret"], "store"),
    Gadget(0x401046, 3, ["mov [rsi], rax", "ret"], "store"),
    # --- mov reg,[reg];ret  (load) ---
    Gadget(0x401050, 3, ["mov rax, [rdi]", "ret"], "load"),
    Gadget(0x401053, 3, ["mov rax, [rsi]", "ret"], "load"),
    Gadget(0x401056, 3, ["mov rbx, [rdi]", "ret"], "load"),
    # --- alu reg,reg;ret ---
    Gadget(0x401060, 3, ["add rax, rdi", "ret"], "add"),
    Gadget(0x401063, 3, ["add rax, rsi", "ret"], "add"),
    Gadget(0x401066, 3, ["add rax, rbx", "ret"], "add"),
    Gadget(0x401069, 3, ["add rax, rcx", "ret"], "add"),
    Gadget(0x40106C, 3, ["sub rax, rdi", "ret"], "sub"),
    Gadget(0x40106F, 3, ["sub rax, rsi", "ret"], "sub"),
    Gadget(0x401072, 3, ["sub rax, rbx", "ret"], "sub"),
    Gadget(0x401075, 3, ["xor rax, rdi", "ret"], "xor"),
    Gadget(0x401078, 3, ["xor rax, rsi", "ret"], "xor"),
    Gadget(0x40107B, 3, ["xor rax, rbx", "ret"], "xor"),
    Gadget(0x40107E, 3, ["xor rax, rax", "ret"], "xor"),
    Gadget(0x401081, 3, ["and rax, rdi", "ret"], "and"),
    Gadget(0x401084, 3, ["or rax, rdi", "ret"], "or"),
    # imul is the two-operand x86-64 multiply; the substring-based
    # pattern search matches "mul rax, rdi" inside "imul rax, rdi".
    # Without these, multiplication found no gadget and the compiler
    # silently folded the result to zero.
    Gadget(0x401100, 4, ["imul rax, rdi", "ret"], "mul"),
    Gadget(0x401104, 4, ["imul rax, rsi", "ret"], "mul"),
    Gadget(0x401108, 4, ["imul rax, rbx", "ret"], "mul"),
    Gadget(0x401087, 3, ["shl rax, cl", "ret"], "other"),
    Gadget(0x40108A, 3, ["shr rax, cl", "ret"], "other"),
    # --- cmp;ret ---
    Gadget(0x401090, 3, ["cmp rax, rdi", "ret"], "cmp"),
    Gadget(0x401093, 3, ["cmp rax, rsi", "ret"], "cmp"),
    Gadget(0x401096, 3, ["test rax, rax", "ret"], "cmp"),
    # --- jmp / call (indirect) ---
    Gadget(0x4010A0, 2, ["jmp rax", "ret"], "jmp"),
    Gadget(0x4010A2, 2, ["call rax", "ret"], "call"),
    Gadget(0x4010A4, 2, ["jmp rdi", "ret"], "jmp"),
    # --- syscall ---
    Gadget(0x4010B0, 2, ["syscall", "ret"], "syscall"),
    # --- xchg;ret (stack pivot helpers) ---
    Gadget(0x4010C0, 3, ["xchg rax, rsp", "ret"], "other"),
    Gadget(0x4010C3, 3, ["xchg rdi, rsp", "ret"], "other"),
    # --- nop-ret ---
    Gadget(0x4010D0, 2, ["nop", "ret"], "nop"),
    Gadget(0x4010D2, 2, ["nop", "nop", "ret"], "nop"),
    # --- leave;ret (stack frame restore) ---
    Gadget(0x4010E0, 2, ["leave", "ret"], "other"),
    # --- ret itself (end-of-chain sink) ---
    Gadget(0x4010F0, 1, ["ret"], "other"),
]

_SYNTHETIC_BY_ADDR: dict[int, Gadget] = {}
_SYNTHETIC_BY_CATEGORY: dict[str, list[Gadget]] = {}

for _g in _SYNTHETIC_GADGETS:
    _SYNTHETIC_BY_ADDR[_g.address] = _g
    _SYNTHETIC_BY_CATEGORY.setdefault(_g.category, []).append(_g)


# ──────────────────────────────────────────────
# 1. GadgetFinder
# ──────────────────────────────────────────────

class GadgetFinder:
    """Scans a binary for ROP gadgets and builds a searchable database.

    When no real binary is available, falls back to a synthetic gadget
    database that simulates what the final native binary will contain.
    """

    def __init__(self, binary_path: str | None = None):
        self.binary_path = binary_path
        self._gadgets: dict[int, Gadget] = {}
        self._by_category: dict[str, list[Gadget]] = {}
        # LA-825: provenance -- True means invented addresses not bound
        # to bytes in any real artifact.
        self.synthetic: bool | None = None

    def find_gadgets(self) -> dict[str, list[Gadget]]:
        """Run gadget discovery and return a dict indexed by category."""
        if self.binary_path and os.path.exists(self.binary_path):
            self._scan_binary(self.binary_path)
        else:
            self._load_synthetic()

        self._by_category.clear()
        for addr, g in self._gadgets.items():
            self._by_category.setdefault(g.category, []).append(g)
        return dict(self._by_category)

    def _load_synthetic(self):
        # LA-825: synthetic gadgets are at INVENTED addresses -- nothing
        # proves those bytes exist in any artifact.  Provenance is tagged
        # so consumers cannot mistake them for binary-derived gadgets.
        self._gadgets = dict(_SYNTHETIC_BY_ADDR)
        self.synthetic = True

    def _scan_binary(self, path: str):
        with open(path, "rb") as f:
            data = f.read()

        seg = self._find_text_segment(data)
        if seg is None or seg[0] is None:
            self._load_synthetic()
            return
        p_offset, p_vaddr, p_filesz = seg
        self.synthetic = False

        # LA-824: scan ONLY the executable segment's bytes, never the
        # whole file -- data sections are not executable and gadgets
        # "found" in them can never execute.
        text = data[p_offset:p_offset + p_filesz]
        self._gadgets = {}

        try:
            import capstone
            md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
        except ImportError:
            # Honest degradation: no decoder, no real-binary scan.  The
            # pre-fix silently fell back to a hand-written decoder that
            # mis-decoded registers/ModRM/displacements.
            logger.warning(
                "GadgetFinder: capstone unavailable -- refusing to scan "
                "with the unsound hand-written decoder")
            self._load_synthetic()
            return

        for offset in range(len(text)):
            if text[offset] not in (0xC3, 0xC2):
                continue
            # backward-scan a bounded window ending at the ret byte;
            # capstone gives exact instruction boundaries and mnemonics
            start = max(0, offset - 20)
            window = text[start:offset + 3]
            instrs = []
            total = 0
            valid = True
            for insn in md.disasm(window, p_vaddr + start):
                if insn.address + insn.size > p_vaddr + offset + 3:
                    valid = False
                    break
                total += insn.size
                desc = insn.mnemonic
                if insn.mnemonic not in ("ret",):
                    desc = insn.mnemonic + " " + insn.op_str
                instrs.append(desc.strip())
            if not valid or not instrs or total == 0:
                continue
            # only accept windows that end exactly at the ret byte
            if not instrs[-1].startswith("ret"):
                continue
            # gadget virtual address: segment base + file-offset delta,
            # never file offsets passed off as addresses (LA-824)
            addr = p_vaddr + start
            gsize = offset - start + (3 if text[offset] == 0xC2 else 1)
            cat = self._classify(instrs)
            self._gadgets[addr] = Gadget(addr, gsize, list(instrs), cat)

    def _find_text_segment(self, data: bytes) -> tuple:
        if len(data) < 64:
            return (None, None, None)
        e_phoff = int.from_bytes(data[32:40], "little")
        e_phentsize = int.from_bytes(data[54:56], "little")
        e_phnum = int.from_bytes(data[56:58], "little")
        if e_phoff and e_phentsize and e_phnum:
            for i in range(e_phnum):
                ph = e_phoff + i * e_phentsize
                if ph + e_phentsize > len(data):
                    continue
                p_type = int.from_bytes(data[ph:ph + 4], "little")
                if p_type != 1:
                    continue
                p_flags = int.from_bytes(data[ph + 4:ph + 8], "little")
                if p_flags & 1 == 0:
                    continue
                if e_phentsize >= 56:
                    # LA-824: correct address-space separation -- the scan
                    # needs the segment's FILE offset to slice bytes and its
                    # VIRTUAL address to compute gadget addresses.  The
                    # pre-fix returned vaddr+memsz only, and the scanner
                    # treated them as file positions.
                    p_offset = int.from_bytes(data[ph + 8:ph + 16], "little")
                    p_vaddr = int.from_bytes(data[ph + 16:ph + 24], "little")
                    p_filesz = int.from_bytes(data[ph + 32:ph + 40], "little")
                    return (p_offset, p_vaddr, p_filesz)
        return None, None

    @staticmethod
    def _decode_one(code: bytes, pos: int) -> tuple[int, str]:
        if pos >= len(code):
            return 0, ""
        b = code[pos]
        if b == 0xC3:
            return 1, "ret"
        if b == 0xC2:
            if pos + 2 < len(code):
                imm = int.from_bytes(code[pos + 1:pos + 3], "little")
                return 3, f"ret {imm:#x}"
            return 0, ""
        if b == 0x90:
            return 1, "nop"
        if (b & 0xF8) == 0x50:
            return 1, f"push r{b & 7}"
        if (b & 0xF8) == 0x58:
            return 1, f"pop r{b & 7}"
        if b == 0x48 and pos + 1 < len(code):
            b1 = code[pos + 1]
            if (b1 & 0xFC) == 0x50:
                return 2, f"push r{b1 & 7}"
            if (b1 & 0xFC) == 0x58:
                return 2, f"pop r{b1 & 7}"
            if b1 in (0x89, 0x8B) and pos + 2 < len(code):
                modrm = code[pos + 2]
                r1 = (modrm >> 3) & 7
                if (modrm >> 6) == 0b11:
                    return 3, f"mov r{r1}, r{modrm & 7}"
                return 3, f"mov {'r' if b1 == 0x8B else ''}[r{modrm & 7}], r{r1}"
            if b1 in (0x01, 0x03):
                if pos + 2 < len(code):
                    modrm = code[pos + 2]
                    r1 = (modrm >> 3) & 7
                    if (modrm >> 6) == 0b11:
                        return 3, f"add r{r1}, r{modrm & 7}"
                return 2, "add"
            if b1 in (0x29, 0x2B):
                if pos + 2 < len(code):
                    modrm = code[pos + 2]
                    r1 = (modrm >> 3) & 7
                    if (modrm >> 6) == 0b11:
                        return 3, f"sub r{r1}, r{modrm & 7}"
                return 2, "sub"
            if b1 == 0x31 and pos + 2 < len(code):
                modrm = code[pos + 2]
                r1 = (modrm >> 3) & 7
                if (modrm >> 6) == 0b11:
                    return 3, f"xor r{r1}, r{modrm & 7}"
                return 3, "xor"
        if b == 0xEB and pos + 1 < len(code):
            rel = code[pos + 1]
            return 2, f"jmp {rel if rel < 128 else rel - 256:+d}"
        if b == 0xE9 and pos + 4 < len(code):
            rel = int.from_bytes(code[pos + 1:pos + 5], "little", signed=True)
            return 5, f"jmp {rel:+d}"
        if b == 0xE8 and pos + 4 < len(code):
            rel = int.from_bytes(code[pos + 1:pos + 5], "little", signed=True)
            return 5, f"call {rel:+d}"
        if b == 0x0F and pos + 1 < len(code):
            if code[pos + 1] == 0x05:
                return 2, "syscall"
            if code[pos + 1] in range(0x80, 0x90) and pos + 2 < len(code):
                jcc = ["jo", "jno", "jb", "jnb", "jz", "jnz",
                       "jbe", "ja", "js", "jns", "jp", "jnp",
                       "jl", "jge", "jle", "jg"]
                rel = code[pos + 2]
                cc = jcc[code[pos + 1] & 0xF]
                return 3, f"{cc} {rel if rel < 128 else rel - 256:+d}"
            return 2, f"two_byte {code[pos + 1]:#04x}"
        if 0x70 <= b <= 0x7F and pos + 1 < len(code):
            jcc = ["jo", "jno", "jb", "jnb", "jz", "jnz",
                   "jbe", "ja", "js", "jns", "jp", "jnp",
                   "jl", "jge", "jle", "jg"]
            rel = code[pos + 1]
            return 2, f"{jcc[b & 0xF]} {rel if rel < 128 else rel - 256:+d}"
        return 1, f"db {b:#04x}"

    @staticmethod
    def _classify(instrs: list[str]) -> str:
        merged = "; ".join(instrs)
        if "syscall" in merged:
            return "syscall"
        if "ret" in merged and any(i.startswith("pop") for i in instrs):
            return "pop"
        if "ret" not in merged:
            return "other"
        for cat, keywords in [
            ("add", ["add"]),
            ("sub", ["sub"]),
            ("xor", ["xor"]),
            ("and", ["and"]),
            ("or", ["or"]),
            ("cmp", ["cmp", "test"]),
            ("load", ["mov rax, [r", "mov rbx, [r"]),
            ("store", ["mov [r"]),
            ("jmp", ["jmp"]),
            ("call", ["call"]),
            ("mov", ["mov r"]),
            ("nop", ["nop"]),
        ]:
            if any(k in merged for k in keywords):
                return cat
        return "other"

    def by_category(self, category: str) -> list[Gadget]:
        return list(self._by_category.get(category, []))

    def find(self, pattern: str) -> Gadget | None:
        merged_lower = pattern.lower().replace(" ", "")
        for g in self._gadgets.values():
            if merged_lower in g.signature.lower().replace(" ", ""):
                return g
        return None

    def find_pop(self, reg: str) -> Gadget | None:
        return self.find(f"pop {reg}; ret")

    def find_mov(self, dst: str, src: str) -> Gadget | None:
        return self.find(f"mov {dst}, {src}; ret")

    def find_alu(self, op: str, dst: str = "rax", src: str = "rdi") -> Gadget | None:
        return self.find(f"{op} {dst}, {src}; ret")

    def store_gadgets_json(self, path: str):
        data = {}
        for addr, g in self._gadgets.items():
            data[hex(addr)] = {
                "address": addr,
                "size": g.size,
                "instructions": g.instructions,
                "category": g.category,
            }
        with open(path, "w") as f:
            json.dump(data, f, indent=2)

    @property
    def all_gadgets(self) -> list[Gadget]:
        return list(self._gadgets.values())

    @property
    def count(self) -> int:
        return len(self._gadgets)


# ──────────────────────────────────────────────
# 2. RopCompiler
# ──────────────────────────────────────────────

REG_ORDER = ["rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rbx"]
REG_MAP = {r: i for i, r in enumerate(REG_ORDER)}


class RopCompiler:
    """Compiles a Python AST function definition into a ROP gadget chain.

    The compiler walks the AST body, translates each statement/expression
    into a sequence of gadget invocations linked via return addresses.
    """

    def __init__(self, gadgets_db: dict[str, list[Gadget]] | None = None,
                 finder: GadgetFinder | None = None):
        if finder is None:
            finder = GadgetFinder()
            finder.find_gadgets()
        self.finder = finder
        self._gadgets_by_cat = gadgets_db or finder.by_category("pop")
        self._chain = RopChain()
        self._var_map: dict[str, int] = {}
        # Compile-time memory model for the narrow case that IS honest:
        # a constant store earlier in the same straight-line chain.  Loads
        # of any other address are runtime-dependent dataflow and cannot be
        # folded into immediate-bearing chain words.
        self._mem_map: dict[int, int] = {}
        self._label_counter = 0
        # Unhandled AST node types seen by _fallback_compile. Each entry
        # records the node class name; fallback_count counts emissions.
        self.warnings: list[str] = []
        self.fallback_count = 0
        self.strict = False

    # ── public API ────────────────────────────────────────────

    def compile(self, func_def: ast.FunctionDef) -> RopChain:
        self._chain = RopChain(source_func=func_def.name)
        self._var_map = {}
        self._mem_map = {}
        self._label_counter = 0
        self.warnings = []
        self.fallback_count = 0

        for node in func_def.body:
            self._compile_stmt(node)

        return self._chain

    def compile_ir_function(self, ir_func: dict) -> list[int]:
        self._chain = RopChain(source_func=ir_func.get("name", ""))
        self._var_map = {}
        self._mem_map = {}
        self._label_counter = 0
        self.warnings = []
        self.fallback_count = 0

        blocks = ir_func.get("blocks", [])
        if not blocks:
            return self._chain.entries

        for block in blocks:
            for instr in block.get("instructions", []):
                self._compile_ir_instr(instr)
            term = block.get("terminator")
            if term:
                self._compile_ir_instr(term)

        return self._chain.entries

    # ── AST statement dispatch ────────────────────────────────

    def _compile_stmt(self, node: ast.AST):
        if isinstance(node, ast.Assign):
            self._compile_assign(node)
        elif isinstance(node, ast.Return):
            self._compile_return(node)
        elif isinstance(node, ast.Expr):
            self._compile_expr(node.value)
        elif isinstance(node, ast.If):
            self._compile_if(node)
        elif isinstance(node, ast.For):
            self._compile_for(node)
        elif isinstance(node, ast.While):
            self._compile_while(node)
        elif isinstance(node, ast.FunctionDef):
            pass
        elif isinstance(node, ast.AugAssign):
            self._compile_augassign(node)
        elif isinstance(node, ast.Call):
            self._compile_call_expr(node)
        elif isinstance(node, ast.Pass):
            pass
        else:
            self._fallback_compile(node)

    def _fallback_compile(self, node: ast.AST):
        """Fail-loud fallback for unhandled AST nodes.

        Records the node type in self.warnings, bumps self.fallback_count,
        logs loudly, and emits an int3 trap placeholder so the output chain
        is never silently wrong. In strict mode raises instead of emitting.
        """
        node_type = type(node).__name__
        self.warnings.append(node_type)
        self.fallback_count += 1
        logger.warning(
            "RopCompiler: unhandled AST node %s in %r — emitting trap placeholder",
            node_type, getattr(self._chain, "source_func", ""),
        )
        if self.strict:
            raise NotImplementedError(
                f"RopCompiler strict mode: unhandled AST node {node_type}"
            )
        self._chain.append_imm(TRAP_PLACEHOLDER)

    # ── Assign ────────────────────────────────────────────────

    def _compile_assign(self, node: ast.Assign):
        rhs = self._resolve_expr(node.value)
        for tgt in node.targets:
            if isinstance(tgt, ast.Name):
                self._var_map[tgt.id] = rhs
                self._emit_pop_rax(rhs)

    # ── AugAssign (x += y) ────────────────────────────────────

    def _compile_augassign(self, node: ast.AugAssign):
        lhs_val = self._var_map.get(node.target.id, 0)
        rhs_val = self._resolve_expr(node.value)
        op_name = type(node.op).__name__
        gadget_op = self._AST_BINOP_TO_GADGET.get(op_name)
        if gadget_op is not None:
            result = self._emit_binop(lhs_val, rhs_val, gadget_op)
        else:
            # Unsupported augmented operator (Div/Mod/Pow/shifts/...):
            # the previous fall-through folded it as ADDITION. Fail
            # loud instead of silently miscompiling.
            self._fail_uncompilable("unsupported-augassign:%s" % op_name)
            result = 0
        self._var_map[node.target.id] = result

    # ── Return ────────────────────────────────────────────────

    def _compile_return(self, node: ast.Return):
        if node.value is not None:
            val = self._resolve_expr(node.value)
            self._emit_pop_rax(val)
        self._chain.append_addr(0x4010F0)

    # ── Expression ────────────────────────────────────────────

    def _compile_expr(self, node: ast.AST):
        if isinstance(node, ast.Call):
            self._compile_call_expr(node)
        else:
            self._fallback_compile(node)

    def _compile_call_expr(self, node: ast.Call):
        func_name = self._get_call_name(node)
        args = [self._resolve_expr(a) for a in node.args]

        arg_regs = ["rdi", "rsi", "rdx", "rcx", "r8", "r9"]
        for i, val in enumerate(args[:6]):
            self._emit_pop_imm(arg_regs[i], val)

        if func_name and func_name.startswith("0x"):
            target = int(func_name, 16)
        elif func_name in self._var_map:
            target = self._var_map[func_name]
        else:
            # LA-827: an unknown callee has no honest compilation.  The
            # pre-fix jumped to the `call rax` gadget with NOTHING loaded
            # into rax -- the call target was whatever stale value the
            # last pop happened to leave there.
            self._fail_uncompilable("unknown-call-target:%s" % (func_name or "?"))
            return

        # LA-827: correct call-gadget construction -- load the callee
        # target into rax FIRST, then invoke the `call rax` gadget.
        # Appending the gadget address alone left rax holding whatever
        # the argument pops happened to leave behind.
        call_gadget = self.finder.find("call rax; ret") or self.finder.find("call rax")
        if call_gadget is None:
            self._fail_uncompilable("no-call-gadget-available")
            return
        self._emit_pop_imm("rax", target)
        self._chain.append_addr(call_gadget.address)

    def _get_call_name(self, node: ast.Call) -> str:
        if isinstance(node.func, ast.Name):
            return node.func.id
        if isinstance(node.func, ast.Attribute):
            return node.func.attr
        return ""

    # ── If / For / While ─────────────────────────────────────
    #
    # A linear ROP chain has no control-flow primitive: conditional or
    # repeated execution cannot be expressed without a conditional-jump
    # gadget model this compiler does not implement. The previous
    # versions emitted BOTH branches of an if unconditionally and loop
    # bodies exactly once — chains that were treated as successfully
    # compiled while encoding semantics unrelated to the source. Correct
    # compilation being impossible, these constructs fail loudly.

    def _compile_if(self, node: ast.If):
        self._fail_uncompilable(
            "uncompilable-control-flow:%s" % type(node).__name__)

    def _compile_for(self, node: ast.For):
        self._fail_uncompilable(
            "uncompilable-control-flow:%s" % type(node).__name__)

    def _compile_while(self, node: ast.While):
        self._fail_uncompilable(
            "uncompilable-control-flow:%s" % type(node).__name__)

    # ── IR instruction compilation ────────────────────────────

    def _compile_ir_instr(self, instr: dict):
        opcode = instr.get("opcode", "")
        if opcode == "add":
            self._compile_ir_binary("add", instr)
        elif opcode == "sub":
            self._compile_ir_binary("sub", instr)
        elif opcode == "mul":
            self._compile_ir_binary("mul", instr)
        elif opcode == "xor":
            self._compile_ir_binary("xor", instr)
        elif opcode == "and":
            self._compile_ir_binary("and", instr)
        elif opcode == "or":
            self._compile_ir_binary("or", instr)
        elif opcode == "call":
            self._compile_ir_call(instr)
        elif opcode == "ret":
            self._compile_ir_ret(instr)
        elif opcode == "load":
            self._compile_ir_load(instr)
        elif opcode == "store":
            self._compile_ir_store(instr)
        elif opcode == "icmp":
            self._compile_ir_icmp(instr)
        elif opcode in ("br", "jmp"):
            # IR control flow was silently dropped, linearizing every
            # path — the same failure mode as AST-level if/for/while.
            self._fail_uncompilable("uncompilable-ir-control-flow:%s" % opcode)
        elif opcode in ("zext", "sext", "trunc", "ptrtoint", "inttoptr"):
            self._compile_ir_conv(instr)
        elif opcode in ("nop", "unreachable"):
            pass
        else:
            # Unknown IR opcodes previously zero-folded their result,
            # fabricating values for every downstream user.
            self._fail_uncompilable("unsupported-ir-opcode:%s" % opcode)
            result = instr.get("result")
            if result:
                self._var_map[result] = 0

    def _var_val(self, operand) -> int:
        if isinstance(operand, int):
            return operand
        if isinstance(operand, str):
            op = operand.strip()
            if op.startswith("%") or op.startswith("@"):
                if op in self._var_map:
                    return self._var_map[op]
                # LA-826: an unknown SSA value is not zero -- compiling it
                # as zero fabricated chain semantics.
                self._fail_uncompilable("unknown-ssa-value:%s" % op)
                return 0
            try:
                return int(op, 0)
            except ValueError:
                # LA-826: hash(op) minted a salted nondeterministic fake
                # constant; unparseable operands fail closed instead.
                self._fail_uncompilable("unparseable-operand:%s" % op)
                return 0
        if hasattr(operand, "name"):
            if operand.name in self._var_map:
                return self._var_map[operand.name]
            self._fail_uncompilable("unknown-operand-name:%s" % operand.name)
            return 0
        self._fail_uncompilable("unsupported-operand:%r" % type(operand).__name__)
        return 0

    def _emit_pop_rax(self, value: int):
        pop = self.finder.find_pop("rax") or self.finder.find("pop rax; ret")
        if pop:
            self._chain.append_addr(pop.address)
            self._chain.append_imm(value)

    def _emit_pop_imm(self, reg: str, value: int):
        pop = self.finder.find_pop(reg) or self.finder.find(f"pop r{reg}; ret")
        if pop:
            self._chain.append_addr(pop.address)
            self._chain.append_imm(value)

    # Compile-time fold for the operations the gadget database can
    # express. Anything outside this table has no correct compilation
    # and must fail loudly rather than fold to a fabricated value.
    _FOLDABLE_BINOPS = {
        "add": lambda a, b: a + b,
        "sub": lambda a, b: a - b,
        "mul": lambda a, b: a * b,
        "xor": lambda a, b: a ^ b,
        "and": lambda a, b: a & b,
        "or": lambda a, b: a | b,
    }

    def _fail_uncompilable(self, detail: str):
        """Record an uncompilable construct and poison the chain.

        Same contract as _fallback_compile for constructs that surface
        mid-expression rather than as whole AST nodes: a warning is
        recorded, strict mode raises, and the emitted int3 trap means
        the chain can never execute silently-wrong semantics.
        """
        self.warnings.append(detail)
        self.fallback_count += 1
        logger.warning(
            "RopCompiler: %s in %r — emitting trap placeholder",
            detail, getattr(self._chain, "source_func", ""),
        )
        if self.strict:
            raise NotImplementedError(
                f"RopCompiler strict mode: {detail}"
            )
        self._chain.append_imm(TRAP_PLACEHOLDER)

    def _emit_binop(self, lhs: int, rhs: int, op: str) -> int:
        alu_g = self.finder.find_alu(op, "rax", "rdi")
        fold = self._FOLDABLE_BINOPS.get(op)
        if alu_g is not None and fold is not None:
            self._emit_pop_imm("rax", lhs)
            self._emit_pop_imm("rdi", rhs)
            self._chain.append_addr(alu_g.address)
            return fold(lhs, rhs) & 0xFFFFFFFFFFFFFFFF
        # No gadget for this operation: correct compilation is
        # impossible. The previous fallback emitted an xor-zeroing
        # gadget and folded the result to 0 — every multiplication
        # compiled to a chain that produces zero. Fail loud instead.
        self._fail_uncompilable("missing-alu-gadget:%s" % op)
        return 0

    def _compile_ir_binary(self, op: str, instr: dict):
        result = instr.get("result")
        operands = instr.get("operands", [])
        lhs = self._var_val(operands[0]) if len(operands) > 0 else 0
        rhs = self._var_val(operands[1]) if len(operands) > 1 else 0
        out = self._emit_binop(lhs, rhs, op)
        if result:
            self._var_map[result] = out

    def _compile_ir_call(self, instr: dict):
        args = instr.get("args", [])
        arg_regs = ["rdi", "rsi", "rdx", "rcx", "r8", "r9"]
        for i, a in enumerate(args[:6]):
            self._emit_pop_imm(arg_regs[i], self._var_val(a))
        self._chain.append_addr(0x4010A2)
        result = instr.get("result")
        if result:
            self._var_map[result] = 0

    def _compile_ir_ret(self, instr: dict):
        if not instr.get("void", False):
            val = self._var_val(instr.get("value", "0"))
            self._emit_pop_rax(val)
        self._chain.append_addr(0x4010F0)

    def _compile_ir_load(self, instr: dict):
        warnings_before = len(self.warnings)
        ptr = self._var_val(instr.get("ptr", "0")) & 0xFFFFFFFFFFFFFFFF
        ptr_known = len(self.warnings) == warnings_before
        load_g = self.finder.find("mov rax, [rdi]; ret") or self.finder.find("mov rax, [rdi]")
        if load_g:
            self._emit_pop_imm("rdi", ptr)
            self._chain.append_addr(load_g.address)
        else:
            self._fail_uncompilable("missing-load-gadget")
        result = instr.get("result")
        if result:
            # A load result is runtime memory, not an immediate.  The only
            # value this straight-line compiler can honestly propagate is
            # one written by an earlier constant store in the same chain;
            # anything else used downstream would be fabricated dataflow.
            if ptr_known and ptr in self._mem_map:
                self._var_map[result] = self._mem_map[ptr]
            else:
                self._fail_uncompilable(
                    "runtime-memory-load:%s" % (result or "?"))
                self._var_map[result] = 0

    def _compile_ir_store(self, instr: dict):
        value_warnings = len(self.warnings)
        val = self._var_val(instr.get("value", "0")) & 0xFFFFFFFFFFFFFFFF
        value_known = len(self.warnings) == value_warnings
        ptr_warnings = len(self.warnings)
        ptr = self._var_val(instr.get("ptr", "0")) & 0xFFFFFFFFFFFFFFFF
        ptr_known = len(self.warnings) == ptr_warnings
        store_g = self.finder.find("mov [rdi], rax; ret") or self.finder.find("mov [rdi], rax")
        if store_g:
            self._emit_pop_imm("rdi", ptr)
            self._emit_pop_imm("rax", val)
            self._chain.append_addr(store_g.address)
        else:
            self._fail_uncompilable("missing-store-gadget")
        if ptr_known and store_g:
            if value_known:
                self._mem_map[ptr] = val
            else:
                # The chain is already trap-poisoned by the bad value; do
                # not let a stale earlier store make downstream folding look
                # cleaner than the construct actually is.
                self._mem_map.pop(ptr, None)

    def _compile_ir_icmp(self, instr: dict):
        operands = instr.get("operands", [])
        lhs = self._var_val(operands[0]) if len(operands) > 0 else 0
        rhs = self._var_val(operands[1]) if len(operands) > 1 else 0
        self._emit_pop_imm("rax", lhs)
        cmp_g = self.finder.find("cmp rax, rdi; ret") or self.finder.find("cmp rax, rdi")
        if cmp_g:
            self._emit_pop_imm("rdi", rhs)
            self._chain.append_addr(cmp_g.address)
        result = instr.get("result")
        if result:
            self._var_map[result] = 1 if lhs == rhs else 0

    def _compile_ir_conv(self, instr: dict):
        val = self._var_val(instr.get("value", "0"))
        self._emit_pop_rax(val)
        result = instr.get("result")
        if result:
            self._var_map[result] = val

    # ── expression helpers ────────────────────────────────────

    # Python AST operator class name -> gadget operation. Operators not
    # in this table have no correct compilation in this chain model.
    _AST_BINOP_TO_GADGET = {
        "Add": "add", "Sub": "sub", "Mult": "mul",
        "BitXor": "xor", "BitAnd": "and", "BitOr": "or",
    }

    def _resolve_expr(self, node: ast.AST) -> int:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, int):
                return node.value
            # LA-826: non-integer constants (strings, floats, bytes) have no
            # honest compilation to an immediate; hashing them minted a
            # salted fake value.
            self._fail_uncompilable("non-int-constant:%r" % type(node.value).__name__)
            return 0
        if isinstance(node, ast.Name):
            if node.id in self._var_map:
                return self._var_map[node.id]
            # LA-826: an unknown variable is not zero.
            self._fail_uncompilable("unknown-variable:%s" % node.id)
            return 0
        if isinstance(node, ast.BinOp):
            lhs = self._resolve_expr(node.left)
            rhs = self._resolve_expr(node.right)
            op_name = type(node.op).__name__
            gadget_op = self._AST_BINOP_TO_GADGET.get(op_name)
            if gadget_op is not None:
                return self._emit_binop(lhs, rhs, gadget_op)
            # Div/Mod/Pow/FloorDiv/shifts/matmul have no correct chain
            # compilation here. The previous fallback returned lhs+rhs,
            # silently compiling division or modulo as ADDITION.
            self._fail_uncompilable("unsupported-binop:%s" % op_name)
            return 0
        if isinstance(node, ast.UnaryOp):
            val = self._resolve_expr(node.operand)
            op_name = type(node.op).__name__
            if "USub" in op_name:
                return (-val) & 0xFFFFFFFFFFFFFFFF
            if "UAdd" in op_name:
                return val  # unary plus is the identity — exact
            # Not/Invert previously passed the operand through
            # unchanged, silently dropping the operation.
            self._fail_uncompilable("unsupported-unaryop:%s" % op_name)
            return 0
        if isinstance(node, ast.Call):
            # Even when the callee target is known, this design-time chain
            # compiler does not model the callee's result register.  Folding
            # the call expression to zero fabricates the value consumed by
            # the surrounding arithmetic or return.
            self._fail_uncompilable(
                "unsupported-expression-call:%s" % self._get_call_name(node))
            return 0
        # Every remaining expression form (containers, comparisons,
        # comprehensions, attribute/subscript access, ...) lacks a chain
        # compilation here.  Silent zero was the LA-826 fabrication path.
        self._fail_uncompilable(
            "unsupported-expression:%s" % type(node).__name__)
        return 0

    @property
    def chain(self) -> RopChain:
        return self._chain


# ──────────────────────────────────────────────
# 3. Indirection table support objects
# ──────────────────────────────────────────────

_MASK64 = 0xFFFFFFFFFFFFFFFF

# x86-64 unconditional relative jump: E9 cd — jmp rel32, where the target
# is rip+5+rel32 (rip at the end of the 5-byte instruction).  This is the
# only encoding the indirection table uses; decoding it is exact.
JMP_REL32_OPCODE = 0xE9
JMP_REL32_LEN = 5

# Indirection table slot size: a 5-byte jmp rel32 thunk padded with int3
# so that landing anywhere past the jump faults instead of running slack.
INDIRECTION_SLOT_SIZE = 8

# Register operands that overwrite the stack pointer and therefore break
# the linear chain-cursor execution model.  "r4" is rsp's numeric alias in
# gadgets decoded from real binaries (_decode_one names registers r0-r7).
_STACK_OPERANDS = ("rsp", "r4")


class ChainExecutionError(RuntimeError):
    """Raised when a ROP chain cannot be executed or simulated honestly.

    Carries the chain position and offending entry value when known so
    tests can compare failure behaviour across transformations.
    """

    def __init__(self, message: str, position: int | None = None,
                 value: int | None = None):
        super().__init__(message)
        self.position = position
        self.value = value


def _split_instr(instr: str) -> tuple[str, list[str]]:
    """Split "mov [rdi], rax" into ("mov", ["[rdi]", "rax"])."""
    parts = instr.replace(",", " , ").split()
    op = parts[0] if parts else ""
    operands = [p for p in parts[1:] if p != ","]
    return op, operands


def _touches_stack(instr: str) -> bool:
    """True for instructions that break the linear chain-cursor model:
    a net rsp change the cursor cannot account for, or a transfer of
    control away from the chain.

    Ordinary chain consumption (``pop rX`` into a non-stack register,
    ``ret`` advancing the cursor) does not count — that IS the model.
    ``call`` is net-zero under the callee-returns contract, so it stays
    inside the model.  Everything else touching rsp (destination writes,
    push, leave/enter) or jumping away breaks it.
    """
    op, operands = _split_instr(instr.lower())
    if op in ("leave", "enter", "push", "pushf", "pushfq",
              "pusha", "pushad"):
        return True
    if op.startswith("j"):
        # jmp and all conditional jumps (jz/jnz/jbe/...) take control
        # away from the chain cursor.
        return True
    if op == "ret":
        # ret imm16 drops extra stack words beyond the cursor's tracking.
        return bool(operands)
    if op == "xchg":
        return any(o in _STACK_OPERANDS for o in operands)
    if op == "pop":
        # pop rsp pivots; pop rX is ordinary chain consumption.
        return operands[0] in _STACK_OPERANDS if operands else False
    if operands and operands[0] in _STACK_OPERANDS:
        # Any other destination write to rsp (mov rsp, add rsp, imul rsp…).
        return True
    return False


def _chain_effect(instrs: list[str]) -> tuple[int, bool]:
    """Chain-cursor effect of a gadget: (data words consumed, breaks flow).

    A gadget consumes one extra chain word per ``pop`` it executes before
    its final ``ret``; everything else about the chain layout it leaves
    alone.  Instructions that overwrite rsp or jump away make the linear
    execution model inapplicable — the caller must fail closed.
    """
    pops = 0
    breaks = False
    for instr in instrs:
        op, _ = _split_instr(instr.lower())
        if op == "pop":
            pops += 1
        if _touches_stack(instr):
            breaks = True
    return pops, breaks


class IndirectedChain:
    """Result of routing a chain through the indirection table.

    Attributes:
        chain       — the rewritten RopChain: every control-flow entry is
                      the address of a table slot, immediates are unchanged.
        table_bytes — executable thunk table blob; each slot is a real
                      x86-64 ``jmp rel32`` encoding forwarding to the
                      original gadget, padded with int3.
        table_base  — address the table is placed at in the binary.
        slot_size   — bytes per slot.
        slot_map    — position-keyed map: chain index -> slot address.
                      (Position-keyed, NOT value-keyed: repeated gadget
                      addresses each get their own slot, so the mapping is
                      a faithful reversal of the transformation.)
        kinds       — entry kinds used for the transformation.

    Honest security scope: indirection is dispersion, not secrecy.  An
    attacker who recovers both the chain and the table can reconstruct the
    original chain — the protection is that neither byte-level gadget
    signatures nor the chain's execution order appear anywhere in the
    artifact bytes, so static signature/pattern matching fails.
    """

    __slots__ = ("chain", "table_bytes", "table_base", "slot_size",
                 "slot_map", "kinds")

    def __init__(self, chain: RopChain, table_bytes: bytes, table_base: int,
                 slot_size: int, slot_map: dict[int, int], kinds: list[str]):
        self.chain = chain
        self.table_bytes = table_bytes
        self.table_base = table_base
        self.slot_size = slot_size
        self.slot_map = slot_map
        self.kinds = kinds

    @staticmethod
    def decode_thunk(table_bytes: bytes, table_base: int,
                     slot_addr: int) -> int:
        """Resolve a thunk slot address to its jump target.  Raises
        ValueError when the slot is out of range or not a jmp rel32."""
        off = slot_addr - table_base
        if off < 0 or off + JMP_REL32_LEN > len(table_bytes):
            raise ValueError(
                f"slot {slot_addr:#x} outside indirection table")
        if table_bytes[off] != JMP_REL32_OPCODE:
            raise ValueError(
                f"slot {slot_addr:#x} is not a jmp rel32 thunk")
        rel32 = int.from_bytes(table_bytes[off + 1:off + 5], "little",
                               signed=True)
        return (slot_addr + JMP_REL32_LEN + rel32) & _MASK64

    def resolve_entries(self) -> list[int]:
        """Reconstruct the pre-indirection entries by following thunks at
        every remapped control-flow position.  Must reproduce the input
        chain exactly for a correct transformation."""
        out = list(self.chain.entries)
        for pos in self.slot_map:
            out[pos] = self.decode_thunk(self.table_bytes, self.table_base,
                                         self.chain.entries[pos])
        return out

    def __repr__(self) -> str:
        return (f"IndirectedChain({len(self.chain.entries)} entries, "
                f"{len(self.slot_map)} indirected, "
                f"table {len(self.table_bytes)}B @ {self.table_base:#x})")


class ChainExecutor:
    """Structural simulator executing a ROP chain against the gadget
    database — the design-time stand-in for the runtime pivot.

    The executor models the chain cursor exactly the way ``ret``-driven
    execution consumes it: each control-flow word selects a gadget, every
    ``pop`` inside the gadget consumes the next chain word raw, and the
    cursor advances.  When an :class:`IndirectedChain` is supplied,
    control-flow words are first resolved through the real thunk bytes —
    exercising the same decode path the silicon would.

    It exists to prove semantic preservation: a transformation is correct
    iff original and transformed chains produce identical machine states.
    Anything outside the linear chain model (stack pivots, jmp, int3,
    unknown gadgets) raises ChainExecutionError — fail loud, never guess.
    """

    def __init__(self, finder: GadgetFinder):
        self.finder = finder
        if not self.finder.all_gadgets:
            self.finder.find_gadgets()
        self._by_addr = {g.address: g for g in self.finder.all_gadgets}

    def execute(self, chain: RopChain | list[int],
                indirection: IndirectedChain | None = None,
                max_steps: int = 10000) -> dict:
        entries = chain.entries if isinstance(chain, RopChain) else list(chain)
        regs: dict[str, int] = {}
        mem: dict[int, int] = {}
        flags = {"zf": 0, "sf": 0}
        events: list[tuple] = []

        def rget(r: str) -> int:
            return regs.get(r, 0)

        pc = 0
        steps = 0
        while pc < len(entries):
            steps += 1
            if steps > max_steps:
                raise ChainExecutionError(
                    f"step budget {max_steps} exhausted — refusing to "
                    f"simulate a possible loop", position=pc)
            raw = entries[pc]
            if indirection is not None:
                try:
                    target = IndirectedChain.decode_thunk(
                        indirection.table_bytes, indirection.table_base, raw)
                except ValueError as e:
                    raise ChainExecutionError(
                        f"position {pc}: control-flow entry {raw:#x} does not "
                        f"resolve through the indirection table: {e}",
                        position=pc, value=raw) from e
            else:
                target = raw
            gadget = self._by_addr.get(target)
            if gadget is None:
                raise ChainExecutionError(
                    f"position {pc}: no gadget at {target:#x} — chain would "
                    f"fault here (this is the intended fail-loud behaviour "
                    f"for trap-poisoned chains)", position=pc, value=target)

            consumed = 0
            for instr in gadget.instructions:
                op, operands = _split_instr(instr.lower())
                if op == "ret":
                    break  # control returns to the chain cursor
                if op == "nop":
                    continue
                if op == "pop":
                    consumed += 1
                    idx = pc + consumed
                    if idx >= len(entries):
                        raise ChainExecutionError(
                            f"position {pc}: pop consumes past end of chain",
                            position=pc)
                    # Data words are consumed RAW — never indirected.
                    regs[operands[0]] = entries[idx] & _MASK64
                    continue
                if op == "mov":
                    dst, src = operands
                    if dst.startswith("[") and dst.endswith("]"):
                        mem[rget(dst[1:-1])] = rget(src)
                    elif src.startswith("[") and src.endswith("]"):
                        regs[dst] = mem.get(rget(src[1:-1]), 0)
                    else:
                        regs[dst] = rget(src)
                    continue
                if op in ("add", "sub", "xor", "and", "or", "imul"):
                    a, b = rget(operands[0]), rget(operands[1])
                    if op == "add":
                        v = a + b
                    elif op == "sub":
                        v = a - b
                    elif op == "xor":
                        v = a ^ b
                    elif op == "and":
                        v = a & b
                    elif op == "or":
                        v = a | b
                    else:
                        v = a * b  # imul: low 64 bits after masking
                    regs[operands[0]] = v & _MASK64
                    continue
                if op in ("shl", "shr"):
                    amount = regs.get("rcx", 0) & 0x3F  # cl, x86 masks to 6 bits
                    a = rget(operands[0])
                    regs[operands[0]] = ((a << amount) if op == "shl"
                                         else (a >> amount)) & _MASK64
                    continue
                if op == "cmp":
                    a, b = rget(operands[0]), rget(operands[1])
                    diff = (a - b) & _MASK64
                    flags["zf"] = int(diff == 0)
                    flags["sf"] = (diff >> 63) & 1
                    continue
                if op == "test":
                    a, b = rget(operands[0]), rget(operands[1])
                    v = (a & b) & _MASK64
                    flags["zf"] = int(v == 0)
                    flags["sf"] = (v >> 63) & 1
                    continue
                if op == "syscall":
                    events.append(("syscall", rget("rax")))
                    continue
                if op == "call":
                    # Design-time contract: the callee returns, so linear
                    # chain execution resumes at the gadget's own ret.
                    # The invocation is recorded, not simulated.
                    events.append(("call", rget(operands[0])))
                    continue
                if op == "xchg":
                    if any(o in _STACK_OPERANDS for o in operands):
                        raise ChainExecutionError(
                            f"position {pc}: {instr!r} pivots the stack — "
                            f"outside the linear chain model",
                            position=pc)
                    a, b = operands
                    regs[a], regs[b] = rget(b), rget(a)
                    continue
                # int3/db/leave/jmp/jcc/ret-imm/anything unmodelled:
                raise ChainExecutionError(
                    f"position {pc}: cannot honestly execute {instr!r} "
                    f"(gadget {target:#x})", position=pc, value=target)
            pc += consumed + 1

        # LA-828: reaching the end of the entries array is NOT a function
        # return boundary.  On silicon the final ret transfers control to
        # whatever follows the chain on the stack -- the simulation stops
        # only because the cursor exhausts the array.  Termination is
        # machine-readably declared unmodeled so no consumer can read
        # simulation completion as evidence of correct real execution.
        return {
            "registers": dict(regs),
            "memory": dict(mem),
            "flags": dict(flags),
            "events": list(events),
            "steps": steps,
            "termination": "chain_exhausted_unmodeled",
            "termination_note": (
                "simulation ends because the cursor exhausted the chain; "
                "on silicon the final ret continues into whatever follows "
                "on the stack -- real execution semantics beyond chain end "
                "are unmodeled"
            ),
        }


# ──────────────────────────────────────────────
# 4. PayloadDisperser
# ──────────────────────────────────────────────

class PayloadDisperser:
    """Disperses a compiled ROP chain's byte signature without touching
    its semantics.

    Mechanisms, in order of strength:

      remap_through_indirection_table — the default strengthening path.
        Every control-flow entry is replaced with the address of a
        jmp-thunk table slot; the chain's gadget-address signature
        disappears at rest and in memory, while execution is preserved
        exactly (ret -> thunk -> gadget).  Immediates stay inline —
        semantic necessity, since pops consume raw stack words.

      scatter_to_blobs — splits the serialized chain into blobs for
        placement at different offsets (data placement only; blobs are
        reassembled before execution).

      encrypt_chain — XOR-at-rest ENCODING composed with the above;
        reversible encoding for signature evasion, not confidentiality
        (LA-829: a key embedded beside the ciphertext yields zero secrecy).

      disperse — the legacy re-spacing API.  It cannot re-space a chain
        without corrupting it (entries are position-sensitive) and now
        only passes through chains that already satisfy their gap
        constraint, failing closed otherwise.
    """

    def __init__(self, finder: GadgetFinder | None = None):
        self.finder = finder or GadgetFinder()
        if not self.finder.all_gadgets:
            self.finder.find_gadgets()

    def disperse(self, chain: RopChain, gap_min: int = 16) -> RopChain:
        """Return the chain if it already satisfies the dispersion spacing.

        Re-spacing a compiled chain is NOT implementable in this
        execution model, and the previous implementation pretended
        otherwise: it replaced every entry — including the embedded
        immediate values — with unrelated gadget-database addresses,
        so the "dispersed" chain was semantically unrelated to the
        input (irreversibly so: the original entries were lost). A ROP
        chain is a position-sensitive sequence of interleaved gadget
        addresses and immediates consumed in stack order; no
        substitution, reordering, or re-spacing of its entries preserves
        what it executes. Correct dispersion of the chain BYTES is a
        placement concern, already covered honestly by scatter_to_blobs
        (data placement) and remap_through_indirection_table (explicit
        table encoding with the reversal map returned to the caller).

        Chains shorter than two entries need no dispersion. Longer
        chains that already satisfy the spacing constraint are returned
        unchanged; anything else raises — fail closed rather than emit
        a chain that executes unrelated gadgets.
        """
        if len(chain.entries) < 2:
            return chain

        if all(abs(chain.entries[i] - chain.entries[i - 1]) >= gap_min
               for i in range(1, len(chain.entries))):
            result = RopChain(source_func=chain.source_func)
            result.entries = list(chain.entries)
            result.kinds = list(chain.kinds)
            result.gadget_map = dict(chain.gadget_map)
            return result

        raise NotImplementedError(
            "disperse cannot re-space a ROP chain without corrupting it: "
            "entries are position-sensitive interleaved addresses and "
            "immediates. Use scatter_to_blobs (byte placement) or "
            "remap_through_indirection_table (explicit table encoding) "
            "instead.")

    def infer_entry_kinds(self, chain: RopChain) -> list[str]:
        """Determine control-flow vs immediate entries by simulating the
        chain cursor against the gadget database.

        Chains built by RopCompiler carry kinds already; this is the
        fallback for chains constructed without tracking (RopChain([...]),
        from_bytes).  Inference is exact because the chain model is
        linear: each control-flow word selects a gadget, each ``pop``
        inside it consumes the next word as data.  It fails closed —
        raises ValueError — when a control-flow word is not a known
        gadget, when the chain is truncated mid-pop, or when a gadget
        leaves the linear model (stack pivot, jmp, ret imm16).  Guessing
        kinds here would silently corrupt the remap the same way the old
        implementation corrupted every chain it touched.
        """
        entries = chain.entries
        kinds: list[str | None] = [None] * len(entries)
        by_addr = {g.address: g for g in self.finder.all_gadgets}
        i = 0
        while i < len(entries):
            if kinds[i] is not None:
                raise ValueError(
                    f"malformed chain: entry {i} is reachable as both "
                    f"control-flow and data")
            gadget = by_addr.get(entries[i])
            if gadget is None:
                raise ValueError(
                    f"cannot infer chain structure: entry {i} "
                    f"({entries[i]:#x}) is consumed as a control-flow word "
                    f"but is not a gadget address in the database")
            pops, breaks = _chain_effect(gadget.instructions)
            if breaks:
                raise ValueError(
                    f"cannot infer chain structure: gadget at {entries[i]:#x} "
                    f"({gadget.signature!r}) leaves the linear chain model "
                    f"(stack pivot, jump, or ret imm16)")
            kinds[i] = RopChain.KIND_ADDR
            for k in range(1, pops + 1):
                pos = i + k
                if pos >= len(entries):
                    raise ValueError(
                        f"truncated chain: gadget at {entries[i]:#x} pops "
                        f"beyond the last entry")
                if kinds[pos] is not None:
                    raise ValueError(
                        f"malformed chain: entry {pos} is reachable as "
                        f"both data and control-flow")
                kinds[pos] = RopChain.KIND_IMM
            i += pops + 1
        # Every position was classified: the cursor visits index 0, and
        # each gadget's pop-consumed words are marked before advancing.
        return [k for k in kinds if k is not None]

    def _entry_kinds(self, chain: RopChain) -> list[str]:
        """Kinds for a chain: compiler-tracked when valid, else inferred.
        A kinds array whose length drifted from entries is treated as
        absent — partial tracking is worse than honest inference."""
        if chain.kinds_valid():
            return list(chain.kinds)
        return self.infer_entry_kinds(chain)

    def remap_through_indirection_table(
        self, chain: RopChain, table_base: int = 0x200000,
        seed: int | None = None, slot_size: int = INDIRECTION_SLOT_SIZE,
    ) -> IndirectedChain:
        """Route every control-flow entry through a jump-thunk indirection
        table — real dispersion, not re-spacing.

        Mechanism (the classic jmp-thunk / displacement table): the chain
        is left positionally intact.  Each control-flow word — a gadget
        address consumed by ``ret`` — is replaced with the address of a
        table slot holding a real x86-64 ``jmp rel32`` encoding that
        forwards to the original gadget.  Execution then runs
        ``ret -> thunk -> gadget -> ret -> next word`` — semantically
        identical with one extra unconditional jump per gadget.

        Why this is the honest version of what the old code pretended:
          - ONLY control-flow entries are remapped.  The previous
            implementation indirected immediates too, which is semantic
            corruption — a ``pop`` consumes the next stack word raw and
            nothing at runtime dereferences it.
          - The slot map is POSITION-keyed.  The old value-keyed dict
            collapsed repeated gadget addresses (``pop rax; ret`` appears
            in nearly every compiled chain), making reversal impossible.
          - The table is actually materialised as bytes — real ``E9``
            encodings whose rel32 fields are computed from the placement
            addresses, decodable by the silicon and by decode_thunk().
          - Slot assignment is shuffled (seeded RNG) so the chain's slot
            sequence does not mirror execution order — a sorted run of
            table pointers would itself be a recognisable signature.

        The transformation's fail-closed checks: every gadget must be
        within signed-rel32 range (±2 GiB) of its slot or there is no
        encoding; slot_size must fit a jmp; no control-flow entry may
        already lie inside the table region (ambiguous resolution);
        chain structure must be determinable.

        Returns an IndirectedChain; resolve_entries() reconstructs the
        input exactly, and ChainExecutor verifies the machine states.
        """
        if slot_size < JMP_REL32_LEN:
            raise ValueError(
                f"slot_size {slot_size} cannot hold a {JMP_REL32_LEN}-byte "
                f"jmp rel32 thunk")
        if not 0 <= table_base <= _MASK64:
            raise ValueError(f"table_base {table_base:#x} out of range")
        entries = chain.entries
        kinds = self._entry_kinds(chain)

        cf_positions = [i for i, k in enumerate(kinds)
                        if k == RopChain.KIND_ADDR]
        table_size = len(cf_positions) * slot_size
        table_end = table_base + table_size
        if table_end - 1 > _MASK64:
            raise ValueError(
                f"indirection table at {table_base:#x} with {table_size} "
                f"bytes overruns the 64-bit address space")
        for pos in cf_positions:
            if table_base <= entries[pos] < table_end:
                raise ValueError(
                    f"control-flow entry {pos} ({entries[pos]:#x}) already "
                    f"inside the indirection table region — refusing to "
                    f"build ambiguous resolution")

        # Shuffled slot assignment: chain order does not predict slot
        # order, so the emitted chain carries no sequential signature.
        # LA-831: ``seed=None`` previously dipped into system entropy, so
        # the same input chain produced a different artefact on every
        # invocation.  Absent an explicit diversification seed, derive the
        # shuffle seed from the exact transformation inputs with SHA-256:
        # identical inputs reproduce identical placement, while distinct
        # chains/tables still receive distinct shuffles.  Callers that want
        # deliberate diversification can still pass an explicit seed.
        slot_ids = list(range(len(cf_positions)))
        if seed is None:
            material = json.dumps({
                "entries": entries,
                "kinds": kinds,
                "cf_positions": cf_positions,
                "table_base": table_base,
                "slot_size": slot_size,
            }, separators=(",", ":")).encode("utf-8")
            seed = int.from_bytes(hashlib.sha256(material).digest()[:8], "big")
        random.Random(seed).shuffle(slot_ids)

        table = bytearray(table_size)
        slot_map: dict[int, int] = {}
        out_entries = list(entries)
        for pos, sid in zip(cf_positions, slot_ids):
            slot_addr = table_base + sid * slot_size
            rel32 = entries[pos] - (slot_addr + JMP_REL32_LEN)
            if not -(1 << 31) <= rel32 < (1 << 31):
                raise ValueError(
                    f"no encoding: gadget {entries[pos]:#x} is out of "
                    f"jmp rel32 range of table slot {slot_addr:#x} "
                    f"(distance {rel32}) — pick a closer table_base")
            off = sid * slot_size
            table[off] = JMP_REL32_OPCODE
            table[off + 1:off + 5] = rel32.to_bytes(4, "little", signed=True)
            for pad in range(off + JMP_REL32_LEN, off + slot_size):
                table[pad] = TRAP_PLACEHOLDER
            out_entries[pos] = slot_addr
            slot_map[pos] = slot_addr

        out = RopChain(out_entries, source_func=chain.source_func,
                       kinds=list(kinds))
        out.gadget_map = dict(chain.gadget_map)
        return IndirectedChain(out, bytes(table), table_base, slot_size,
                               slot_map, list(kinds))

    def scatter_to_blobs(
        self, chain: RopChain, chunk_size: int = 4
    ) -> list[tuple[int, bytes]]:
        """Split the chain into multiple blobs that get placed at
        different offsets in the binary.  Returns [(base_offset, blob), ...]."""
        blobs = []
        for i in range(0, len(chain.entries), chunk_size):
            chunk = chain.entries[i:i + chunk_size]
            blob = b"".join(v.to_bytes(8, "little") for v in chunk)
            base_addr = 0x300000 + (i // chunk_size) * 0x1000
            blobs.append((base_addr, blob))
        return blobs

    def encrypt_chain(self, chain: RopChain, key: bytes | None = None) -> tuple[bytes, bytes]:
        """XOR-encode the chain at rest, returning (ciphertext, key).

        LA-829: this is repeating-key XOR -- reversible ENCODING, not
        confidentiality.  The runtime loader needs the key to decrypt,
        so any deployment embedding both ciphertext and key in one
        artifact discloses everything needed for recovery; the encoding
        then serves signature evasion only.  Callers receive both halves
        precisely so the secrecy question is theirs to answer: a key
        provisioned OUTSIDE the artifact (license-derived, environment
        -bound) provides real at-rest obfuscation; a key embedded beside
        the ciphertext provides none.  Nonce reuse across chains
        encrypted under one repeating key additionally leaks XOR-of-
        plaintexts.  The semantic is encoding-at-rest, never encryption
        in the cryptographic sense.
        """
        if key is None:
            key = os.urandom(32)
        raw = chain.to_bytes()
        encrypted = bytes(raw[j] ^ key[j % len(key)] for j in range(len(raw)))
        return encrypted, key

    @staticmethod
    def decrypt_chain(encrypted: bytes, key: bytes) -> list[int]:
        raw = bytes(encrypted[j] ^ key[j % len(key)] for j in range(len(encrypted)))
        return [
            int.from_bytes(raw[i:i + 8], "little")
            for i in range(0, len(raw), 8)
        ]

    def generate_runtime_source(self, chain: RopChain, key: bytes) -> str:
        """Generate C source that uses native/rop_exec.h to execute the chain at runtime."""
        encrypted, _ = self.encrypt_chain(chain, key)
        return f'''/* Auto-generated ROP chain runtime - uses native/rop_exec.h */
#include <stdint.h>
#include <stddef.h>
#include "rop_exec.h"

static const uint8_t _rop_enc_chain[] = {{ {', '.join(f"0x{b:02x}" for b in encrypted)} }};
static const uint8_t _rop_key[32] = {{ {', '.join(f"0x{b:02x}" for b in key)} }};

uint64_t rop_run_chain(void) {{
    uint64_t _rop_scratch[{len(chain.entries)}];
    return rop_load_and_exec(
        _rop_enc_chain, sizeof(_rop_enc_chain),
        _rop_key,
        _rop_scratch, {len(chain.entries)}
    );
}}
'''

    def save_runtime_source(self, chain: RopChain, key: bytes, output_path: str):
        source = self.generate_runtime_source(chain, key)
        with open(output_path, "w") as f:
            f.write(source)
        return output_path

    @staticmethod
    def _xor_bytes(data: bytes, key: bytes) -> bytes:
        return bytes(data[j] ^ key[j % len(key)] for j in range(len(data)))

    def generate_indirected_runtime_source(
            self, indirection: IndirectedChain, key: bytes) -> str:
        """Generate C source for an indirection-table-dispersed chain.

        Runtime contract (design-time simulation — rop_exec.h provides the
        pivot primitive): the loader decrypts the thunk table into
        executable memory at the recorded table base, decrypts the chain
        into scratch, and pivots.  Every control-flow word in the chain is
        a slot pointer; each slot is a ``jmp rel32`` thunk forwarding to
        the real gadget.  Gadget addresses never appear in the chain
        bytes — neither at rest nor in memory at run time — so contiguous
        byte-signature matching on the chain fails.  Execution needs no
        kind metadata: the chain is self-consistent because pop gadgets
        consume raw immediates exactly where the compiler left them.
        """
        ind = indirection
        enc_chain = self._xor_bytes(ind.chain.to_bytes(), key)
        enc_table = self._xor_bytes(ind.table_bytes, key)
        n = len(ind.chain.entries)
        return f'''/* Auto-generated ROP chain runtime - indirection-table dispersed */
/* Runtime contract (design-time simulation):
 *  1. Decrypt _rop_enc_table into EXECUTABLE memory mapped at
 *     _ROP_TABLE_BASE: each {ind.slot_size}-byte slot is a jmp rel32 thunk
 *     that forwards to the real gadget address.
 *  2. Decrypt _rop_enc_chain into _rop_scratch.
 *  3. Pivot rsp to _rop_scratch and retire into the first entry.
 *     Control-flow entries hold table slot pointers, so execution runs
 *     ret -> thunk -> gadget.  Gadget addresses never appear in the
 *     chain bytes, at rest or in memory.  Immediates stay inline and are
 *     consumed raw by pop gadgets — exactly as compiled.
 *
 * LA-829 CONFIDENTIALITY NOTICE: _rop_key is embedded in this same
 * artifact beside both ciphertexts.  Repeating-key XOR with the key
 * co-located is reversible ENCODING -- zero confidentiality.  Real
 * at-rest secrecy requires provisioning the key OUTSIDE the artifact
 * and removing it from this emission.
 *
 * LA-830 DEPLOYABILITY NOTICE: _ROP_TABLE_BASE is a FIXED address.
 * This contract assumes decrypt-into-executable-memory at exactly that
 * address, which is not portable: the region may be occupied or
 * unmapped, ASLR randomises real layouts, and W^X forbids writable-
 * executable transitions on hardened systems.  This source is a
 * design-time simulation contract; compiling it is NOT evidence of a
 * working runtime loader on any target.
 */
#include <stdint.h>
#include <stddef.h>
#include "rop_exec.h"

#define _ROP_TABLE_BASE ((uint64_t){ind.table_base:#x}ULL)
#define _ROP_SLOT_SIZE  ((size_t){ind.slot_size})
#define _ROP_CHAIN_LEN  ((size_t){n})

static const uint8_t _rop_enc_chain[] = {{ {', '.join(f"0x{b:02x}" for b in enc_chain)} }};
static const uint8_t _rop_enc_table[] = {{ {', '.join(f"0x{b:02x}" for b in enc_table)} }};
static const uint8_t _rop_key[32] = {{ {', '.join(f"0x{b:02x}" for b in key)} }};

uint64_t rop_run_chain(void) {{
    uint64_t _rop_scratch[{n}];
    return rop_load_and_exec_indirect(
        _rop_enc_chain, sizeof(_rop_enc_chain),
        _rop_enc_table, sizeof(_rop_enc_table), _ROP_TABLE_BASE,
        _ROP_SLOT_SIZE,
        _rop_key,
        _rop_scratch, _ROP_CHAIN_LEN
    );
}}
'''

    def save_indirected_runtime_source(
            self, indirection: IndirectedChain, key: bytes,
            output_path: str):
        source = self.generate_indirected_runtime_source(indirection, key)
        with open(output_path, "w") as f:
            f.write(source)
        return output_path
