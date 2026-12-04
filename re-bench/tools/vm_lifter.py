"""Attacker's VM lifter: disassemble + symbolically lift a vm_dispatch payload.

The artifact ships its own dispatch table in plaintext, so the per-build
shuffled opcode numbers are self-describing. This lifter:
  1. fingerprints each `elif _op == N:` handler body -> canonical op name
  2. decodes the _code table (XOR-unmasking constant pairs)
  3. emits an annotated disassembly listing
  4. symbolically executes the stream to reconstruct expression-level
     pseudo-source (the "gutted skeleton" the attacker actually gets)
"""
import ast
import re
import sys


def _fingerprint(src):
    """Map a handler body's source text to a canonical op name."""
    s = re.sub(r"\s+", " ", src)
    if "_ret = _stack.pop()" in s and "_pc = _n" in s:
        return "RETURN"
    if "_a + _b" in s and "_stack.append" in s:
        return "IADD" if "iadd" in s else "ADD"
    if "_a - _b" in s: return "SUB"
    if "_a * _b" in s: return "MUL"
    if "_a == _b" in s: return "EQ"
    if "_a != _b" in s: return "NE"
    if "_a < _b" in s: return "LT"
    if "imul" in s: return "IMUL"
    if "ipow" in s: return "IPOW"
    if "iand" in s: return "IBAND"
    if "ilshift" in s: return "ILSH"
    if "_a ^ _b" in s: return "BXOR"
    if "_a is _b" in s: return "IS"
    if "not in" in s: return "NOTIN"
    if "_a in _b" in s: return "IN"
    if "not _stack.pop()" in s: return "NOT"
    if "_t[0] ^ _t[1]" in s and "_code[_pc][1]" in s: return "CONST"
    if "_slots[_code[_pc][1]] = _stack.pop()" in s: return "STORE"
    if "_v = _slots[_code[_pc][1]]" in s or "_slots[_code[_pc][1]]" in s and "_stack.append(_v" in s: return "LOAD"
    if "globals()" in s and "_nm" in s: return "LOAD_GLOBAL"
    if re.search(r"_pc = _code\[_pc\]\[1\]\s*$", s) or s.strip().startswith("_pc = _code[_pc][1]"):
        return "JMP"
    if "if not _stack.pop()" in s or "JMP_FALSE" in s or ("_pc = _code[_pc][1]" in s and "pop" in s):
        return "JMP_FALSE"
    if "_it = _stack[-1]" in s: return "ITER_NEXT"
    if "_o[_i]" in s: return "LOAD_SUBSCR"
    if "_o[_i] =" in s or "_do[_dk]" in s: return "STORE_SUBSCR"
    if "_as.reverse()" in s or re.search(r"_m = _code\[_pc\]\[1\].*range\(_m\)", s): return "CALL"
    if "_s = _stack.pop()" in s and "_e = _stack.pop()" in s: return "RANGE/SLICE"
    if "iter(" in s: return "ITER"
    if "del _slots" in s or "_di = _code" in s: return "DEL"
    return "?"


def disassemble(source):
    """Extract dispatch table + _code stream; emit annotated listing."""
    tree = ast.parse(source)
    handlers, table, slots = {}, None, []
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
            t = node.test
            if (isinstance(t.left, ast.Name) and t.left.id == "_op"
                    and isinstance(t.comparators[0], ast.Constant)):
                handlers[t.comparators[0].value] = node.body
        if isinstance(node, ast.Assign) and node.targets:
            tgt = node.targets[0]
            if getattr(tgt, "id", "") == "_code":
                table = ast.literal_eval(node.value)
            if getattr(tgt, "id", "") == "_slotnames":
                slots = list(ast.literal_eval(node.value))
    if table is None:
        return None
    opmap = {n: _fingerprint(" ".join(
        (ast.get_source_segment(source, st) or "") for st in body))
        for n, body in handlers.items()}

    out = []
    for pc, (opnum, arg) in enumerate(table):
        op = opmap.get(opnum, "?op%d" % opnum)
        a = arg
        if op == "CONST" and isinstance(arg, tuple) and len(arg) == 2:
            a = arg[0] ^ arg[1] if all(isinstance(x, int) for x in arg) else arg
        if op in ("LOAD", "STORE", "DEL") and isinstance(arg, int) and arg < len(slots):
            a = "%r" % slots[arg]
        out.append((pc, op, a))
    return out, slots


def lift_linear(listing, slots):
    """Symbolically execute the decoded stream -> pseudo-source lines."""
    stack = []
    lines = []
    marks = {}   # pc -> label for jump structure
    for pc, op, arg in listing:
        if op == "JMP" or "JMP" in op:
            marks[arg] = "L%d" % arg
    for pc, op, arg in listing:
        if pc in marks:
            lines.append("%s:" % marks[pc])
        if op == "CONST":
            stack.append(repr(arg))
        elif op == "LOAD":
            stack.append(arg)
        elif op == "LOAD_GLOBAL":
            stack.append(arg)
        elif op == "STORE":
            lines.append("%s = %s" % (arg, stack.pop()))
        elif op == "DEL":
            lines.append("del %s" % arg)
        elif op in ("ADD", "SUB", "MUL", "DIV", "MOD", "POW", "EQ", "NE",
                    "LT", "LE", "GT", "GE", "BXOR", "IS", "IN", "NOTIN",
                    "IADD", "ISUB", "IMUL"):
            sym = {"ADD": "+", "SUB": "-", "MUL": "*", "DIV": "/", "MOD": "%",
                   "POW": "**", "EQ": "==", "NE": "!=", "LT": "<", "LE": "<=",
                   "GT": ">", "GE": ">=", "BXOR": "^", "IS": "is", "IN": "in",
                   "NOTIN": "not in", "IADD": "+", "ISUB": "-", "IMUL": "*"}[op]
            b, a = stack.pop(), stack.pop()
            stack.append("(%s %s %s)" % (a, sym, b))
        elif op == "LOAD_SUBSCR":
            i, o = stack.pop(), stack.pop()
            stack.append("%s[%s]" % (o, i))
        elif op == "RANGE/SLICE":
            n = len(stack)
            args = [stack.pop() for _ in range(min(3, n))][::-1]
            stack.append("range(%s)" % ", ".join(args))
        elif op == "ITER":
            stack.append("iter(%s)" % stack.pop())
        elif op == "ITER_NEXT":
            pass  # for-loop header; handled structurally
        elif op == "CALL":
            args = [stack.pop() for _ in range(arg)][::-1]
            stack.append("%s(%s)" % (stack.pop(), ", ".join(args)))
        elif op == "JMP":
            lines.append("goto %s" % marks.get(arg, "L%d" % arg))
        elif op == "JMP_FALSE":
            lines.append("if not %s: goto %s" % (stack.pop(), marks.get(arg, "L%d" % arg)))
        elif op == "RETURN":
            lines.append("return %s" % (stack.pop() if stack else ""))
        else:
            lines.append("<%s %r>" % (op, arg))
    return lines


if __name__ == "__main__":
    src_path = sys.argv[1]
    src = open(src_path).read()
    res = disassemble(src)
    if res is None:
        print("no vm table found")
        sys.exit(1)
    listing, slots = res
    print("=== DISASSEMBLY (slots=%r) ===" % slots)
    for pc, op, a in listing:
        print("%3d: %-12s %r" % (pc, op, a))
    print("\n=== LIFTED PSEUDO-SOURCE ===")
    for ln in lift_linear(listing, slots):
        print(ln)
