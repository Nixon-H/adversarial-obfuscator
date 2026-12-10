import re

NIXON_TYPE_MAP = {
    "i1": "i1",
    "i8": "i8",
    "i16": "i16",
    "i32": "i32",
    "i64": "i64",
    "ptr": "ptr",
    "void": "void",
    "double": "double",
    "float": "float",
}

BINARY_OPS = {
    "add", "sub", "mul", "div", "mod", "udiv", "sdiv", "urem", "srem",
    "and", "or", "xor", "shl", "lshr", "ashr",
    # The project's own IR uses "shr" for a logical right shift; the
    # LLVM spelling is "lshr".  Without this the instruction was
    # dropped (as a comment) and its result stayed undefined.
    "shr",
}

ICMP_PREDICATES = {
    "eq": "eq", "ne": "ne",
    "ugt": "ugt", "uge": "uge", "ult": "ult", "ule": "ule",
    "sgt": "sgt", "sge": "sge", "slt": "slt", "sle": "sle",
}

# The project's IR compares with "eq"/"ne"/"lt"/"le"/"gt"/"ge".  The
# VM implements them as SIGNED comparisons (see irgen/bitslice.py),
# so they lower to the signed icmp predicates.
COMPARISONS = {
    "eq": "eq",
    "ne": "ne",
    "lt": "slt",
    "le": "sle",
    "gt": "sgt",
    "ge": "sge",
}

CONVERSION_OPS = {"zext", "sext", "trunc", "ptrtoint", "inttoptr", "bitcast",
                  "fptoui", "uitofp", "sitofp", "fptosi", "fpext", "fptrunc"}

NIXON_TYPE_PATTERN = r'(?:i[1-9]\d*|ptr|void|double|float)'


def _parse_type(s: str) -> str:
    s = s.strip().rstrip(",").strip()
    if s.startswith("["):
        m = re.match(r'\[(\d+)\s+x\s+(' + NIXON_TYPE_PATTERN + r')\]', s)
        if m:
            return f"[{m.group(1)} x {_parse_type(m.group(2))}]"
    if s.startswith("struct("):
        inner = s[7:].rstrip(")").strip()
        parts = []
        depth = 0
        curr = ""
        for ch in inner:
            if ch == "(":
                depth += 1
                curr += ch
            elif ch == ")":
                depth -= 1
                curr += ch
            elif ch == "," and depth == 0:
                parts.append(curr.strip())
                curr = ""
            else:
                curr += ch
        if curr.strip():
            parts.append(curr.strip())
        parsed = ", ".join(_parse_type(p) for p in parts)
        return f"{{{parsed}}}"
    if s.endswith("*"):
        return "ptr"
    if s in NIXON_TYPE_MAP:
        return NIXON_TYPE_MAP[s]
    return s


def _split_tokens(line: str) -> list:
    """Split a line into whitespace-separated tokens.

    A double-quoted string is ONE token, spaces and commas included:
    the project's IR stores string constants inline
    (``store i32 "IMPORTANT: read the guide", ptr %0``) and a plain
    split() tore them apart.
    """
    tokens = []
    current = []
    in_string = False
    escaped = False
    for ch in line:
        if in_string:
            current.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
            current.append(ch)
            continue
        if ch.isspace():
            if current:
                tokens.append("".join(current))
                current = []
            continue
        current.append(ch)
    if current:
        tokens.append("".join(current))
    return tokens


_FLOAT_LITERAL = re.compile(r"^-?\d+\.\d*(e[-+]?\d+)?$|^-?\d*\.\d+(e[-+]?\d+)?$", re.IGNORECASE)

# LLVM's floating-point opcodes are the integer ones with an "f"
# prefix: "mul double" is an error, "fmul double" is not.
FLOAT_OPS = {
    "add": "fadd",
    "sub": "fsub",
    "mul": "fmul",
    "div": "fdiv",
    "sdiv": "fdiv",
    "udiv": "fdiv",
    "srem": "frem",
    "urem": "frem",
    "mod": "frem",
}


def _reject_string_operand(operand: str) -> str:
    """A string literal is not a value in the LLVM lowering — reject loudly.

    ``irgen`` emits ``%926 = eq ptr "__main__", %925`` for the very
    common ``__name__ == "__main__"``, and LLVM has no bare string
    value, so this reached ``llc`` and died with ``expected value
    token`` — a message that names neither the string nor the reason.

    The tempting fix is to intern the literal as ``@.str.N`` and compare
    pointers.  That is silently WRONG here: nothing in the runtime
    interns strings, and this IR models a string as an i32 handle (not
    a pointer), so pointer comparison is always false.

    The check lives at EMIT time, not parse time, because the parser is
    shared with the ROP compiler (`scripts/stages/stage08_rop.py`),
    which parses the same IR; rejecting in the parser changed a
    recoverable stage failure into a hard one.  The real fix belongs in
    ``irgen``: emit a string-comparison runtime call, as string
    concatenation already does.
    """
    s = operand.strip()
    if len(s) >= 2 and s.startswith('"') and s.endswith('"'):
        raise ValueError(
            "string literal %s used as a value: LLVM has no bare string "
            "value and this IR models strings as i32 handles, so this "
            "needs a runtime comparison helper, not icmp" % s
        )
    return operand


def _value_ref(s: str) -> str:
    s = s.strip()
    if s.startswith('"') and s.endswith('"'):
        return s
    known = {"true", "false", "null", "zeroinitializer", "undef", "poison"}
    if s in known:
        return s
    return s


def _split_args_outside_strings(s: str) -> list:
    """Split a call's argument list on commas that are not inside a string.

    A regex literal like ``"\\d{1,3}\\.\\d{1,3}"`` contains commas; a plain
    ``split(",")`` split it into fragments that were then re-typed as
    separate arguments, and llc rejected the module.
    """
    out = []
    cur = []
    in_str = False
    esc = False
    depth = 0
    for ch in s:
        if in_str:
            cur.append(ch)
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
            cur.append(ch)
        elif ch in "([{<":
            depth += 1
            cur.append(ch)
        elif ch in ")]}>":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif ch == "," and depth == 0:
            out.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    if cur:
        out.append("".join(cur))
    return out


class NixonIRParser:
    def __init__(self, text: str):
        self.text = text
        self.lines = []
        self.pos = 0
        self.string_literals: dict[str, str] = {}
        self._string_counter = 0

    def _remove_comments(self, line: str) -> str:
        """Strip comments while preserving semicolons inside quoted strings."""
        in_string = False
        escaped = False
        for idx, ch in enumerate(line):
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == ";":
                line = line[:idx]
                break
        return line.strip()

    def _next_line(self) -> str | None:
        while self.pos < len(self.lines):
            line = self.lines[self.pos]
            self.pos += 1
            stripped = self._remove_comments(line)
            if stripped:
                return stripped
        return None

    def _peek_line(self) -> str | None:
        saved = self.pos
        result = self._next_line()
        self.pos = saved
        return result

    def parse(self) -> dict:
        self.lines = self.text.split("\n")
        self.pos = 0
        module = {"name": "nixon_module", "globals": [], "functions": [], "declares": []}

        first = self._next_line()
        if first is None:
            return module
        m = re.match(r'module\s*@?(\S+)', first)
        if not m:
            raise SyntaxError(f"Expected 'module <name>' but got: {first}")
        module["name"] = m.group(1)

        # Module body ends at end of input (no module-level braces in this IR format)
        while self.pos < len(self.lines):
            line = self._next_line()
            if line is None:
                break
            if line == "" or line == "}":
                continue
            if line.startswith("global"):
                self._parse_global(line, module)
            elif line.startswith("declare"):
                self._parse_declare(line, module)
            elif line.startswith("func"):
                self._parse_function(line, module)
            elif line.startswith("@") or line.startswith("  @"):
                # continuation lines within a function — skip, handled by _parse_function
                continue
            else:
                raise SyntaxError(f"Unexpected top-level statement: {line}")

        return module

    def _parse_global(self, line: str, module: dict):
        m = re.match(r'global\s+(\S+)\s+(@\S+)\s*=\s*(.*)', line)
        if not m:
            raise SyntaxError(f"Invalid global: {line}")
        gtype = _parse_type(m.group(1))
        gname = m.group(2)
        gval = m.group(3).strip().rstrip(";")
        module["globals"].append({"name": gname, "type": gtype, "init": gval})

    def _parse_declare(self, line: str, module: dict):
        m = re.match(r'declare\s+(\S+)\s+(@\S+)\s*(?:\((.*)\))?', line)
        if not m:
            raise SyntaxError(f"Invalid declare: {line}")
        ret_type = _parse_type(m.group(1))
        name = m.group(2)
        params_str = m.group(3).strip() if m.group(3) else ""
        params = []
        if params_str:
            for p in params_str.split(","):
                p = p.strip()
                if p:
                    pt = _parse_type(p.split()[-1] if " " in p else p)
                    params.append(pt)
        module["declares"].append({"name": name, "return_type": ret_type, "params": params})

    def _parse_function(self, line: str, module: dict):
        m = re.match(r'func\s+(@\S+)\s*\((.*)\)(?:\s*->\s*(\S+))?\s*\{', line)
        if not m:
            raise SyntaxError(f"Invalid function: {line}")
        name = m.group(1)
        params_str = m.group(2).strip()
        ret_type = _parse_type(m.group(3)) if m.group(3) else "void"
        params = []
        if params_str:
            for p in params_str.split(","):
                p = p.strip()
                if p:
                    # IR format: %name: type
                    pm = re.match(r'(%\S+)\s*:\s*(\S+)', p)
                    if pm:
                        params.append({"type": _parse_type(pm.group(2)), "name": pm.group(1)})
                    else:
                        parts = p.split()
                        if len(parts) == 2:
                            params.append({"type": _parse_type(parts[0]), "name": parts[1]})
                        elif len(parts) == 1:
                            params.append({"type": _parse_type(parts[0]), "name": ""})
                        else:
                            raise SyntaxError(f"Invalid param: {p}")

        func = {"name": name, "return_type": ret_type, "params": params, "blocks": []}
        var_types: dict[str, str] = {}
        for p in params:
            pname = p.get("name", "")
            if pname:
                var_types[pname] = p["type"]
        while True:
            line = self._next_line()
            if line is None:
                raise SyntaxError(f"Unterminated function {name}")
            if line == "}":
                module["functions"].append(func)
                return
            block = self._parse_block(line, var_types)
            if block:
                func["blocks"].append(block)

    def _parse_block(self, first_line: str, var_types: dict | None = None) -> dict | None:
        m = re.match(r'^([a-zA-Z_$][a-zA-Z0-9_.$]*):\s*(.*)', first_line)
        if not m:
            return None
        label = m.group(1)
        rest = m.group(2).strip()
        if var_types is None:
            var_types = {}
        block = {"label": label, "instructions": []}
        if rest:
            instr = self._parse_instruction(rest, var_types)
            if instr:
                block["instructions"].append(instr)
        while True:
            peek = self._peek_line()
            if peek is None or peek == "}":
                break
            if re.match(r'^[a-zA-Z_$][a-zA-Z0-9_.$]*:', peek):
                break
            line = self._next_line()
            if line is None:
                break
            stripped = self._remove_comments(line)
            if not stripped:
                continue
            instr = self._parse_instruction(stripped, var_types)
            if instr:
                block["instructions"].append(instr)
        return block

    def _resolve_call_arg(self, arg: str, var_types: dict) -> str:
        arg = arg.strip()
        if arg.startswith("%") or arg.startswith("@"):
            t = var_types.get(arg)
            if t:
                return f"{t} {arg}"
            return f"i32 {arg}"
        if arg.startswith('"') and arg.endswith('"'):
            s = arg[1:-1]
            if s not in self.string_literals:
                name = f"@.str.{self._string_counter}"
                self._string_counter += 1
                self.string_literals[s] = name
            return f"ptr {self.string_literals[s]}"
        if arg in ("true", "false"):
            return f"i1 {arg}"
        if arg in ("null", "zeroinitializer", "undef", "poison"):
            return f"ptr {arg}"
        if re.match(r'^-?\d+$', arg):
            return f"i32 {arg}"
        if re.match(r'^-?\d+\.\d*$', arg) or re.match(r'^-?\d*\.\d+$', arg):
            return f"double {arg}"
        return f"i32 {arg}"

    def _parse_instruction(self, line: str, var_types: dict | None = None) -> dict | None:
        if var_types is None:
            var_types = {}
        if not line:
            return None
        result = None
        eq_idx = line.find(" = ")
        if eq_idx >= 0:
            possible = line[:eq_idx].strip()
            if possible.startswith("%") or possible.startswith("@"):
                result = possible
                line = line[eq_idx + 3:].strip()
        parts = _split_tokens(line)
        if not parts:
            return None
        opcode = parts[0]

        if opcode == "ret":
            if len(parts) == 1 or parts[1] == "void":
                return {"result": result, "opcode": "ret", "void": True}
            vtype = _parse_type(parts[1])
            val = parts[2] if len(parts) > 2 else ""
            return {"result": result, "opcode": "ret", "void": False, "type": vtype, "value": val}

        if opcode == "br":
            # LA-053: accept both the bare `br %target` spelling and the
            # ordinary LLVM `br label %target` spelling — the 3-token form
            # used to fall through every case and the branch was silently
            # dropped, corrupting control flow.
            if len(parts) == 2:
                return {"result": result, "opcode": "br", "uncond": parts[1].lstrip("%")}
            if len(parts) == 3 and parts[1] == "label":
                return {"result": result, "opcode": "br", "uncond": parts[2].lstrip("%")}
            if len(parts) >= 5:
                condtype = parts[1]
                condval = parts[2].rstrip(",")
                true_label = parts[4].lstrip("%").rstrip(",")
                false_label = parts[6].lstrip("%").rstrip(",") if len(parts) > 6 else None
                return {"result": result, "opcode": "br",
                        "cond_type": condtype, "cond": condval,
                        "true_label": true_label, "false_label": false_label}

        if opcode in BINARY_OPS:
            vtype = _parse_type(parts[1])
            lhs = parts[2].rstrip(",")
            rhs = parts[3].rstrip(",") if len(parts) > 3 else ""
            if result:
                var_types[result] = vtype
            return {"result": result, "opcode": opcode, "type": vtype,
                    "operands": [lhs, rhs]}

        if opcode in COMPARISONS:
            vtype = _parse_type(parts[1])
            lhs = parts[2].rstrip(",")
            rhs = parts[3].rstrip(",") if len(parts) > 3 else ""
            if result:
                var_types[result] = "i1"
            return {"result": result, "opcode": "icmp",
                    "predicate": COMPARISONS[opcode],
                    "type": vtype, "operands": [lhs, rhs]}

        if opcode == "mod":
            vtype = _parse_type(parts[1])
            lhs = parts[2].rstrip(",")
            rhs = parts[3].rstrip(",") if len(parts) > 3 else ""
            if result:
                var_types[result] = vtype
            # Keep the IR's own opcode: "mod" is Python's floored remainder,
            # not LLVM's truncating srem.  _emit_instruction adjusts it.
            return {"result": result, "opcode": "mod", "type": vtype,
                    "operands": [lhs, rhs]}

        if opcode == "icmp":
            pred = parts[1]
            if pred not in ICMP_PREDICATES:
                raise SyntaxError(f"Unknown icmp pred: {pred}")
            vtype = _parse_type(parts[2])
            lhs = parts[3].rstrip(",")
            rhs = parts[4] if len(parts) > 4 else ""
            if result:
                var_types[result] = "i1"
            return {"result": result, "opcode": "icmp", "predicate": ICMP_PREDICATES[pred],
                    "type": vtype, "operands": [lhs, rhs]}

        if opcode == "alloca":
            vtype = _parse_type(parts[1])
            align = None
            for i, p in enumerate(parts):
                if p == "align" and i + 1 < len(parts):
                    align = int(parts[i + 1])
            if result:
                var_types[result] = "ptr"
            return {"result": result, "opcode": "alloca", "type": vtype, "align": align}

        if opcode == "load":
            vtype = _parse_type(parts[1])
            ptr_val = parts[3].rstrip(",") if len(parts) > 3 else ""
            align = None
            for i, p in enumerate(parts):
                if p == "align" and i + 1 < len(parts):
                    align = int(parts[i + 1])
            if result:
                var_types[result] = vtype
            return {"result": result, "opcode": "load", "type": vtype,
                    "ptr": ptr_val, "align": align}

        if opcode == "store":
            vtype = _parse_type(parts[1])
            val = parts[2].rstrip(",")
            ptr_val = parts[4] if len(parts) > 4 else ""
            align = None
            for i, p in enumerate(parts):
                if p == "align" and i + 1 < len(parts):
                    align = int(parts[i + 1])
            if val.startswith('"') and val.endswith('"'):
                # A string constant is stored as the pointer to its
                # global bytes, not as an integer.
                val = self._resolve_call_arg(val, var_types or {}).split(" ", 1)[-1]
                vtype = "ptr"
            return {"result": result, "opcode": "store", "type": vtype,
                    "value": val, "ptr": ptr_val, "align": align}

        if opcode == "call":
            # The argument list is optional: a call with no arguments
            # may be written without parentheses.  The callee must not
            # swallow the parentheses -- "call i32 @f(\"x\")" is a call
            # to f with one string argument.
            m = re.match(r'call\s+(\S+)\s+(@[^\s(]+)\s*(?:\((.*)\))?', line)
            if m:
                ret_type = _parse_type(m.group(1))
                callee = m.group(2)
                args_str = (m.group(3) or "").strip()
                args = []
                if args_str:
                    # Split on commas OUTSIDE string literals.  A plain
                    # `split(",")` tore a regex literal apart:
                    #   "\d{1,3}\.\d{1,3}"  ->  "\d{1"  +  "3}\.\d{1"  + ...
                    # and the pieces were then re-typed as separate
                    # arguments, producing
                    #   call i32 @__method_findall(i32 %6, i32 "\d{1, i32 3}...")
                    # which llc rejected with "expected value token".
                    for a in _split_args_outside_strings(args_str):
                        a = a.strip()
                        if a:
                            args.append(self._resolve_call_arg(a, var_types))
                if result and ret_type != "void":
                    var_types[result] = ret_type
                return {"result": result, "opcode": "call", "return_type": ret_type,
                        "callee": callee, "args": args}
            return {"result": result, "opcode": "call", "raw": line}

        if opcode == "phi":
            vtype = _parse_type(parts[1])
            incoming = []
            # The label may be written as "label bb5" (the IR form) or
            # "%bb5" (the LLVM form), with or without the "%".
            for m in re.finditer(
                    r'\[\s*(\S+)\s*,\s*(?:label\s+)?%?(\S+)\s*\]', line):
                incoming.append({"value": m.group(1),
                                 "label": m.group(2).lstrip("%")})
            if result:
                var_types[result] = vtype
            return {"result": result, "opcode": "phi", "type": vtype, "incoming": incoming}

        if opcode == "select":
            if len(parts) >= 7 and parts[1] == "i1":
                # Standard LLVM spelling: select i1 %c, i32 %a, i32 %b
                cond = parts[2].rstrip(",")
                vtype = _parse_type(parts[3])
                tval = parts[4].rstrip(",")
                fval = parts[6].rstrip(",")
            else:
                # Legacy project spelling: select %c i32 %a %b
                cond = parts[1]
                vtype = _parse_type(parts[2])
                tval = parts[3].rstrip(",")
                fval = parts[4].rstrip(",") if len(parts) > 4 else ""
            if result:
                var_types[result] = vtype
            return {"result": result, "opcode": "select", "type": vtype,
                    "cond": cond, "true_val": tval, "false_val": fval}

        if opcode in CONVERSION_OPS:
            src_type = _parse_type(parts[1])
            val = parts[2].rstrip(",")
            idx = 3
            while idx < len(parts) and parts[idx] == "to":
                idx += 1
            dst_type = _parse_type(parts[idx]) if idx < len(parts) else "i32"
            if result:
                var_types[result] = dst_type
            return {"result": result, "opcode": opcode, "src_type": src_type,
                    "value": val, "dst_type": dst_type}

        if opcode == "gep":
            # The project's own IR: "gep ptr <base>, i32 <index>".  The
            # LLVM form is "getelementptr i32, ptr <base>, i32 <index>".
            # The element type is i32: the IR's memory model indexes
            # i32 slots.
            ptr_val = parts[2].rstrip(",")
            indices = []
            i = 3
            while i < len(parts):
                if parts[i] in ("i32", "i64", "i8", "i16", "i1") and i + 1 < len(parts):
                    indices.append(f"{parts[i]} {parts[i + 1].rstrip(',')}")
                    i += 2
                else:
                    indices.append(parts[i].rstrip(","))
                    i += 1
            for _idx in indices:
                if not _idx.strip() or _idx.strip() in ("i32", "i64", "i8", "i16", "i1"):
                    raise ValueError(
                        "malformed gep: empty or typeless index in %r -- the IR "
                        "emitted an incomplete operand, which llc reports as "
                        "'expected value token' far from the cause" % (line,))
            if result:
                var_types[result] = "ptr"
            return {"result": result, "opcode": "getelementptr",
                    "type": "i32", "ptr": ptr_val, "indices": indices,
                    # The IR passes pointers as i32; LLVM needs a real
                    # pointer, so the base is converted at the GEP.
                    # var_types is keyed by the operand as written ("%3"),
                    # so stripping the sigil here never matched and every
                    # GEP base was typed i32.
                    "ptr_type": var_types.get(ptr_val, "i32")}

        if opcode == "getelementptr":
            vtype = _parse_type(parts[1])
            ptr_val = parts[3].rstrip(",")
            remaining = parts[4:]
            indices = []
            i = 0
            while i < len(remaining):
                if remaining[i] in ("i32", "i64", "i8", "i16", "i1") and i + 1 < len(remaining):
                    indices.append(f"{remaining[i]} {remaining[i + 1].rstrip(',')}")
                    i += 2
                else:
                    indices.append(remaining[i].rstrip(","))
                    i += 1
            for _idx in indices:
                if not _idx.strip() or _idx.strip() in ("i32", "i64", "i8", "i16", "i1"):
                    raise ValueError(
                        "malformed getelementptr: empty or typeless index in %r"
                        % (line,))
            if result:
                var_types[result] = "ptr"
            return {"result": result, "opcode": "getelementptr", "type": vtype,
                    "ptr": ptr_val, "indices": indices}

        if opcode == "jmp":
            target = parts[-1].lstrip("%")
            return {"result": result, "opcode": "br", "uncond": target}

        if opcode == "switch":
            vtype = _parse_type(parts[1])
            val = parts[2].rstrip(",")
            default_label = parts[4].lstrip("%")
            cases = []
            for m in re.finditer(r'(\S+)\s*,\s*label\s+%(\S+)', line):
                cases.append({"value": m.group(1), "label": m.group(2)})
            return {"result": result, "opcode": "switch", "type": vtype,
                    "value": val, "default": default_label, "cases": cases}

        if opcode == "unreachable":
            return {"result": result, "opcode": "unreachable"}

        return {"result": result, "opcode": opcode, "raw": line}


def _llvm_id(name: str) -> str:
    """Quote an LLVM identifier if it contains non-identifier characters."""
    if not name:
        return name
    prefix = ""
    rest = name
    if name[0] in ("@", "%"):
        prefix = name[0]
        rest = name[1:]
    # Bare identifier: [-a-zA-Z$._][-a-zA-Z$._0-9]*
    if re.match(r'^[a-zA-Z$._][a-zA-Z$._0-9]*$', rest):
        return name
    return f'{prefix}"{rest}"'


def _emit_instruction(instr: dict) -> str:
    opcode = instr["opcode"]
    result_prefix = "  "
    if instr.get("result"):
        result_prefix = f"  {instr['result']} = "

    if opcode == "nop":
        # nop is a spec-level IR opcode (irgen/SPEC.md): no result, no
        # operands, no effect -- pure padding injected by the mutation
        # layers.  Nothing can reference it, so correct lowering is to
        # emit nothing at all.  It was previously unlowered, which made
        # every nop-carrying module a hard lowering error (the CI
        # watermark lane: 12950 unexpressable instructions).
        return ""

    if opcode == "ret":
        if instr.get("void"):
            return "  ret void"
        return f"  ret {instr['type']} {_value_ref(instr['value'])}"

    if opcode == "br":
        if "uncond" in instr:
            return f"  br label %{instr['uncond']}"
        cond = _value_ref(instr["cond"])
        ct = instr.get("cond_type", "i1")
        return f"  br {ct} {cond}, label %{instr['true_label']}, label %{instr['false_label']}"

    if opcode == "unreachable":
        return "  unreachable"

    if opcode in BINARY_OPS:
        # Operands of an arithmetic instruction do NOT carry their own
        # type: `fadd double 1.5, %x` is the valid form, and wrapping the
        # constant (`fadd double double 1.5`) is the "expected value
        # token" failure.  Verified against llc both ways.
        lhs = _reject_string_operand(_value_ref(instr["operands"][0]))
        rhs = _reject_string_operand(_value_ref(instr["operands"][1]))
        t = instr["type"]
        # Python >> is arithmetic on signed ints; lshr is logical and
        # differs for every negative value.
        # Python // floors toward -inf and % follows the divisor's sign; LLVM's
        # sdiv/srem truncate toward zero and srem follows the dividend's sign.
        # The VM implements the Python semantics, so emit the adjustment
        # sequences below: a bare sdiv/srem would make native and VM disagree
        # for every mixed-sign operand.
        if opcode == "div" and t in ("i32", "i64"):
            res = instr.get("result")
            if not res:
                return f"  sdiv {t} {lhs}, {rhs}"
            # LLVM numeric ids must be pure digits; `%4_q` is a parse
            # error.  Prefix numeric results with a legal name.
            base = res.lstrip("%")
            if base.isdigit():
                base = "_nx_div_" + base
            q, r = f"%{base}_q", f"%{base}_r"
            rz, rn, bn = f"%{base}_rz", f"%{base}_rn", f"%{base}_bn"
            diff, fix, q1 = f"%{base}_diff", f"%{base}_fix", f"%{base}_q1"
            return "\n".join([
                f"  {q} = sdiv {t} {lhs}, {rhs}",
                f"  {r} = srem {t} {lhs}, {rhs}",
                f"  {rz} = icmp ne {t} {r}, 0",
                f"  {rn} = icmp slt {t} {r}, 0",
                f"  {bn} = icmp slt {t} {rhs}, 0",
                f"  {diff} = icmp ne i1 {rn}, {bn}",
                f"  {fix} = and i1 {rz}, {diff}",
                f"  {q1} = sub {t} {q}, 1",
                f"{result_prefix}select i1 {fix}, {t} {q1}, {t} {q}",
            ])
        if opcode == "mod" and t in ("i32", "i64"):
            res = instr.get("result")
            if not res:
                return f"  srem {t} {lhs}, {rhs}"
            base = res.lstrip("%")
            if base.isdigit():
                base = "_nx_mod_" + base
            r = f"%{base}_r"
            nz, rn, bn = f"%{base}_nz", f"%{base}_rn", f"%{base}_bn"
            diff, fix, adj = f"%{base}_diff", f"%{base}_fix", f"%{base}_adj"
            return "\n".join([
                f"  {r} = srem {t} {lhs}, {rhs}",
                f"  {nz} = icmp ne {t} {r}, 0",
                f"  {rn} = icmp slt {t} {r}, 0",
                f"  {bn} = icmp slt {t} {rhs}, 0",
                f"  {diff} = icmp ne i1 {rn}, {bn}",
                f"  {fix} = and i1 {nz}, {diff}",
                f"  {adj} = add {t} {r}, {rhs}",
                f"{result_prefix}select i1 {fix}, {t} {adj}, {t} {r}",
            ])
        op = {"shr": "ashr"}.get(opcode, opcode)
        # Floating-point arithmetic uses LLVM's f-prefixed opcodes
        # ("fmul double"), not the integer ones.
        if t in ("double", "float"):
            op = FLOAT_OPS.get(op, op)
        return f"{result_prefix}{op} {t} {lhs}, {rhs}"

    if opcode == "icmp":
        lhs = _reject_string_operand(_value_ref(instr["operands"][0]))
        rhs = _reject_string_operand(_value_ref(instr["operands"][1]))
        t = instr["type"]
        if t in ("double", "float"):
            # icmp is integer-only: `icmp slt double` is not valid LLVM.
            # The floating-point comparison instruction is fcmp, with
            # ordered predicates.
            fcmp_pred = {"eq": "oeq", "ne": "one", "slt": "olt",
                         "sle": "ole", "sgt": "ogt", "sge": "oge",
                         "ult": "olt", "ule": "ole", "ugt": "ogt",
                         "uge": "oge"}.get(instr["predicate"], instr["predicate"])
            return f"{result_prefix}fcmp {fcmp_pred} {t} {lhs}, {rhs}"
        return f"{result_prefix}icmp {instr['predicate']} {t} {lhs}, {rhs}"

    if opcode == "alloca":
        align = f", align {instr['align']}" if instr.get("align") else ""
        return f"{result_prefix}alloca {instr['type']}{align}"

    if opcode == "load":
        ptr = _value_ref(instr["ptr"])
        align = f", align {instr['align']}" if instr.get("align") else ""
        return f"{result_prefix}load {instr['type']}, ptr {ptr}{align}"

    if opcode == "store":
        val = _value_ref(instr["value"])
        ptr = _value_ref(instr["ptr"])
        align = f", align {instr['align']}" if instr.get("align") else ""
        return f"  store {instr['type']} {val}, ptr {ptr}{align}"

    if opcode == "call":
        args = ", ".join(instr.get("args", []))
        callee = instr["callee"]
        ret_type = instr.get("return_type", "void")
        return f"{result_prefix}call {ret_type} {_llvm_id(callee)}({args})"

    if opcode == "phi":
        # Line audit LA-050: the previous treatment substituted a
        # type-correct zero/null placeholder for string-literal phi
        # entries — the control-flow-dependent string value became
        # integer zero while the native build appeared fine.  That is
        # exactly the silent-corruption class `_reject_string_operand`
        # exists to refuse everywhere else in this lowering: the IR
        # models strings as opaque handles, nothing interns them, and
        # no honest constant stands in for one.  Reject loudly, same as
        # every other string operand; correct support belongs in irgen
        # emitting string runtime calls, per the documented design.
        ptype = instr["type"]
        entries = []
        for inc in instr.get("incoming", []):
            val = _reject_string_operand(_value_ref(inc["value"]))
            entries.append(f"[{val}, %{inc['label']}]")
        return f"{result_prefix}phi {ptype} {', '.join(entries)}"

    if opcode == "select":
        cond = _value_ref(instr["cond"])
        tval = _value_ref(instr["true_val"])
        fval = _value_ref(instr["false_val"])
        t = instr["type"]
        return f"{result_prefix}select i1 {cond}, {t} {tval}, {t} {fval}"

    if opcode in CONVERSION_OPS:
        val = _value_ref(instr["value"])
        return f"{result_prefix}{opcode} {instr['src_type']} {val} to {instr['dst_type']}"

    if opcode in ("getelementptr", "gep"):
        base = instr["ptr"]
        # LA-051: indices must be comma-separated — " ".join emitted
        # `i32 0 i32 1` for multi-index GEPs, which is invalid LLVM
        indices = ", ".join(instr.get("indices", []))
        # The indices are part of the ADDRESS, not decoration: dropping
        # them computes a different pointer.
        tail = (", " + indices) if indices else ""
        base_type = instr.get("ptr_type", "i32")
        if base_type != "ptr":
            # The IR carries pointers as i32; LLVM wants a real pointer,
            # so the base is converted where it is used as one.  The
            # conversion needs its own register (an inttoptr of a
            # non-constant is not a constant expression).  Its name
            # must not START with a digit: LLVM reads "%79_x" as the
            # number 79 followed by junk.
            conv = f"%_gepbase_{(instr.get('result') or 't').lstrip('%')}"
            return (f"  {conv} = inttoptr {base_type} {_value_ref(base)} to ptr\n"
                    f"{result_prefix}getelementptr {instr['type']}, ptr {conv}{tail}")
        return f"{result_prefix}getelementptr {instr['type']}, ptr {_value_ref(base)}{tail}"

    if opcode == "switch":
        val = _value_ref(instr["value"])
        result = [f"  switch {instr['type']} {val}, label %{instr['default']} ["]
        for c in instr.get("cases", []):
            result.append(f"    {c['value']}, label %{c['label']}")
        result.append("  ]")
        return "\n".join(result)

    if "raw" in instr:
        # An instruction the lowering does not know.  It used to be
        # emitted as a COMMENT, which left its result undefined while
        # later instructions still used it -- "use of undefined value"
        # from llc, with the real cause three files away.  Fail loudly
        # instead: the caller prints the offending instruction.
        raise ValueError("unlowered instruction: %r" % (instr.get("raw"),))

    raise ValueError("unrecognized opcode: %r" % (opcode,))


_UNNAMED_VALUE = re.compile(r"^%(\d+)$")


def _renumber_function(func: dict) -> None:
    """Renumber a function's unnamed values consecutively.

    LLVM requires unnamed instruction results to be numbered 0, 1, 2,
    ... in order of appearance within a function.  The project's IR
    carries its own numbering, with gaps (%52, %54, %58, ...), which
    llc rejects with "instruction expected to be numbered '%N' or
    greater".  Named values (%_x) and named blocks are untouched: they
    do not consume a number.
    """
    mapping: dict[str, str] = {}
    # Unnamed numeric parameters consume the first LLVM value numbers.
    counter = sum(1 for p in func.get("params", [])
                  if isinstance(p.get("name"), str) and _UNNAMED_VALUE.match(p["name"]))
    for block in func.get("blocks", []):
        for instr in block.get("instructions", []):
            result = instr.get("result")
            if isinstance(result, str) and _UNNAMED_VALUE.match(result):
                if result not in mapping:
                    mapping[result] = f"%{counter}"
                    counter += 1
    if not mapping:
        return

    def rewrite(value):
        if isinstance(value, str):
            if _UNNAMED_VALUE.match(value):
                return mapping.get(value, value)
            # An index string such as "i32 %58".
            return re.sub(r"%\d+", lambda m: mapping.get(m.group(0), m.group(0)), value)
        if isinstance(value, list):
            return [rewrite(v) for v in value]
        if isinstance(value, dict):
            return {k: rewrite(v) for k, v in value.items()}
        return value

    for block in func.get("blocks", []):
        for instr in block.get("instructions", []):
            for key in list(instr):
                instr[key] = rewrite(instr[key])


def _unescape_ir_string(s: str) -> str:
    """Decode the escapes irgen applies when it writes a string literal.

    irgen's ``const_str`` writes ``\\"``, ``\\\\``, ``\\n``, ``\\t``, ``\\r``,
    ``\\v``, ``\\f`` and ``\\xNN``.  The lowering needs the real characters
    so it can emit a byte-accurate LLVM constant (declared length must
    equal the bytes llc sees, or llc rejects the module).
    """
    out = []
    i = 0
    n = len(s)
    simple = {"n": "\n", "t": "\t", "r": "\r", "v": "\x0b", "f": "\x0c",
              "\\": "\\", '"': '"', "0": "\0"}
    while i < n:
        ch = s[i]
        if ch != "\\" or i + 1 >= n:
            out.append(ch)
            i += 1
            continue
        nxt = s[i + 1]
        if nxt == "x" and i + 3 < n + 1:
            try:
                out.append(chr(int(s[i + 2:i + 4], 16)))
                i += 4
                continue
            except ValueError:
                pass
        out.append(simple.get(nxt, nxt))
        i += 2
    return "".join(out)


def _promote_string_slots(module: dict) -> None:
    """Type-consistency promotion for pointer-carrying slots.

    Line audit LA-052: the parse side correctly stores a string constant
    as a pointer to its interned global bytes, but nothing updated the
    receiving slot — `store ptr` (8 bytes on x86_64) landed in an
    `alloca i32` (4 bytes), a pointer-width write into a narrower slot
    corrupting adjacent stack, while loads still read back i32.  LLVM
    opaque pointers make mixed stores type-legal, so the ONLY correct
    invariant is size/semantic consistency: any slot that receives a
    pointer-typed store is pointer-typed — its alloca widens and its
    loads read pointers.
    """
    for func in module.get("functions", []):
        blocks = func.get("blocks", [])
        ptr_slots: set[str] = set()
        for block in blocks:
            for instr in block.get("instructions", []):
                if (instr.get("opcode") == "store"
                        and instr.get("type") == "ptr"):
                    slot = str(instr.get("ptr", "")).strip()
                    if slot.startswith("%"):
                        ptr_slots.add(slot)
        if not ptr_slots:
            continue
        for block in blocks:
            for instr in block.get("instructions", []):
                if (instr.get("opcode") == "alloca"
                        and str(instr.get("result", "")).strip() in ptr_slots
                        and instr.get("type") != "ptr"):
                    instr["type"] = "ptr"
                elif (instr.get("opcode") == "load"
                        and str(instr.get("ptr", "")).strip() in ptr_slots
                        and instr.get("type") != "ptr"):
                    instr["type"] = "ptr"


def _mangle_ident_token(token: str) -> str:
    """Map one identifier token (no @/% prefix) to an LLVM-legal spelling.

    Pure-ASCII tokens pass through unchanged: they are already legal in
    unquoted LLVM IR (the irgen emitter derives them from Python
    identifiers, %N value ids, or @.str.N literals).  Non-ASCII characters
    -- reachable when the unicode identifier encoder feeds the native
    pipeline -- are encoded as ``_xHH`` per UTF-8 byte.  Two-digit fixed
    width keeps the encoding boundary-unambiguous, and multi-byte
    characters always produce at least two consecutive ``_xHH`` blocks, a
    shape no generated ASCII identifier can carry (hex-derived names never
    contain the non-hex letter ``x`` in that position), so the mapping
    cannot collide with any pass-through spelling.
    """
    if all(ord(c) < 128 for c in token):
        return token
    out = []
    for c in token:
        if ord(c) < 128:
            out.append(c)
        else:
            for b in c.encode("utf-8"):
                out.append("_x%02x" % b)
    return "".join(out)


def _sanitize_ir_idents(ir_text: str) -> str:
    """Rewrite every @/% identifier in the custom IR text to LLVM-legal form.

    llc rejects non-ASCII bytes in unquoted identifiers, and the unicode
    identifier encoder can feed exactly those into the native pipeline
    (measured 2026-12-09: ``@__nx_funcobj__nixon_<unicode>_unrolled``
    failed assembly with "expected '=' in global variable").  Definitions
    and references must rewrite identically or the module breaks, so the
    transformation happens once here -- before parsing -- where every
    downstream consumer sees the same spelling.

    String literals are protected by quote/escape tracking; comment text
    (``;`` to end-of-line outside strings) passes through untouched
    because quote characters inside comments must not corrupt the string
    state machine.  The IR is line-oriented: strings never span lines,
    matching the parser's own line-based string model.
    """
    out_lines = []
    for line in ir_text.split("\n"):
        out = []
        i = 0
        in_str = False
        esc = False
        n = len(line)
        while i < n:
            ch = line[i]
            if in_str:
                out.append(ch)
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                i += 1
                continue
            if ch == '"':
                in_str = True
                out.append(ch)
                i += 1
                continue
            if ch == ";":
                # Comment to end of line: pass the remainder verbatim.
                out.append(line[i:])
                i = n
                continue
            if ch in "@%":
                j = i + 1
                while j < n and line[j] not in " \t\r(),=+*[]{}<>":
                    j += 1
                token = line[i + 1:j]
                out.append(ch + _mangle_ident_token(token))
                i = j
                continue
            out.append(ch)
            i += 1
        out_lines.append("".join(out))
    return "\n".join(out_lines)


def lower_ir_to_llvm(ir_text: str, module_name: str = "nixon_module") -> str:
    ir_text = _sanitize_ir_idents(ir_text)
    parser = NixonIRParser(ir_text)
    module = parser.parse()
    _promote_string_slots(module)

    target_triple = "x86_64-pc-linux-gnu"
    data_layout = "e-m:e-p270:32:32-p271:32:32-p272:64:64-i64:64-i128:128-f80:128-n8:16:32:64-S128"

    lines = []
    lines.append(f"; ModuleID = '{module_name}'")
    lines.append(f"target triple = \"{target_triple}\"")
    lines.append(f"target datalayout = \"{data_layout}\"")
    lines.append("")

    for s, name in parser.string_literals.items():
        # `s` arrives from the IR text with its escapes already applied
        # (irgen writes \" \\ \n \t \r \xNN).  Re-escaping it here turned a
        # single backslash into a double one, so the declared array length
        # no longer matched the bytes llc actually saw:
        #   [3 x i8] c"\\\"\00"  -> llc: constant expression type mismatch
        # Decode the IR escapes to real characters first, then emit a
        # correct LLVM C string whose length is derived from those bytes.
        value = _unescape_ir_string(s)
        out = []
        for ch in value:
            if ch == "\\":
                out.append("\\5C")
            elif ch == '"':
                out.append("\\22")
            elif ch == "\n":
                out.append("\\0A")
            elif ch == "\t":
                out.append("\\09")
            elif ch == "\r":
                out.append("\\0D")
            elif ord(ch) < 0x20 or ord(ch) == 0x7f:
                out.append("\\%02X" % ord(ch))
            else:
                out.append(ch)
        escaped = "".join(out)
        raw = value.encode("utf-8")
        length = len(raw) + 1
        lines.append(f'{name} = private unnamed_addr constant [{length} x i8] c"{escaped}\\00"')
    if parser.string_literals:
        lines.append("")

    for g in module.get("globals", []):
        init = g.get("init", "zeroinitializer")
        lines.append(f"@{g['name'].lstrip('@')} = global {g['type']} {init}")
    if module.get("globals"):
        lines.append("")

    defined_funcs = {f["name"] for f in module.get("functions", [])}
    declared_funcs = {d["name"] for d in module.get("declares", [])}
    lowered_errors: list = []
    called_funcs: dict[str, str] = {}
    call_params: dict[str, list] = {}
    for func in module.get("functions", []):
        for block in func.get("blocks", []):
            for instr in block.get("instructions", []):
                if instr["opcode"] == "call" and "callee" in instr:
                    callee = instr["callee"]
                    if callee not in called_funcs:
                        called_funcs[callee] = instr.get("return_type", "void")
                        # The declaration must match the call.  A call
                        # with more arguments than the declaration is
                        # not the signature the runtime provides.
                        call_params[callee] = [
                            a.split()[0] for a in instr.get("args", []) if a.split()
                        ]

    for callee, ret_type in called_funcs.items():
        if callee not in defined_funcs and callee not in declared_funcs:
            module.setdefault("declares", []).append(
                {"name": callee, "return_type": ret_type,
                 "params": call_params.get(callee, [])}
            )

    for d in module.get("declares", []):
        params = ", ".join(d.get("params", []))
        lines.append(f"declare {d['return_type']} {_llvm_id(d['name'])}({params})")
    if module.get("declares"):
        lines.append("")

    for func in module.get("functions", []):
        _renumber_function(func)
        params = []
        for p in func.get("params", []):
            ptype = p["type"]
            pname = p.get("name", "")
            if pname:
                params.append(f"{ptype} {pname}")
            else:
                params.append(ptype)
        params_str = ", ".join(params)
        lines.append(f"define {func['return_type']} {_llvm_id(func['name'])}({params_str}) {{")
        for block in func.get("blocks", []):
            lines.append(f"{block['label']}:")
            for instr in block.get("instructions", []):
                try:
                    lines.append(_emit_instruction(instr))
                except Exception as e:
                    # A failed instruction used to be emitted as a
                    # COMMENT while its result stayed in use, so the
                    # module went on to reference a value that was
                    # never defined. That is the defect this module
                    # exists to avoid: an unsupported instruction must
                    # be a hard error, not a silent gap. Collect every
                    # failure so one run shows them all.
                    lowered_errors.append(f"{func['name']}: {e}")
        lines.append("}")
        lines.append("")

    if lowered_errors:
        raise ValueError(
            "IR contains %d instruction(s) this lowering cannot express; "
            "emitting them would produce code referencing undefined "
            "values:\n  %s" % (len(lowered_errors), "\n  ".join(lowered_errors))
        )
    return "\n".join(lines)
