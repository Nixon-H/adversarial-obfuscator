import hashlib
import itertools
import re
import random

# SSA names must be unique within a function.  They used to be minted from
# 32 bits of randomness; at the scale the speculative/replay passes
# instrument a full payload the birthday bound turns collisions from
# impossible into routine -- the 2026-12-14 --build-id ubuntu matrix lane
# died in llc with "multiple definition of local value" after 395948 draws
# produced two duplicate names in one module (and only because both
# happened to land in the same function; most colliding builds assemble
# "fine" and ship weaker evidence of the defect).  A process-wide monotone
# counter is collision-free by construction, is order-deterministic (a
# strict reproducibility improvement over random naming), and costs the
# obfuscation nothing because SSA names do not survive llc into the
# machine code an attacker reads.
_name_counter = itertools.count()


def _get_new_var(base: str = "_obf") -> str:
    return f"%{base}_{next(_name_counter):012x}"


def _get_new_label(base: str = "L") -> str:
    return f"{base}_{next(_name_counter):012x}"


_MODULE_PREAMBLE_PREFIXES = (
    "; ModuleID",
    "source_filename",
    "target datalayout",
    "target triple",
)


def _insert_header_decls(llvm_ir: str, decls: str) -> str:
    """Insert module-level declarations after the module preamble.

    LLVM's parser requires ``; ModuleID`` / ``source_filename`` /
    ``target datalayout`` / ``target triple`` to be the first entities in a
    module.  Prepending a ``declare`` to the whole text therefore produces
    "expected top-level entity" and the pass output cannot be assembled.
    Insert after the last preamble line instead.
    """
    decls = decls.strip("\n")
    if not decls:
        return llvm_ir
    lines = llvm_ir.split("\n")
    insert_idx = 0
    for i, line in enumerate(lines):
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.startswith(_MODULE_PREAMBLE_PREFIXES):
            insert_idx = i + 1
            continue
        break
    lines.insert(insert_idx, decls)
    return "\n".join(lines)


def _split_functions(llvm_ir: str) -> tuple[list[str], list[tuple[str, str, list[str]]]]:
    lines = llvm_ir.split("\n")
    header_lines = []
    functions = []
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith("define ") and stripped.endswith("{"):
            func_header = line
            body_lines = []
            brace_depth = 1
            i += 1
            while i < len(lines) and brace_depth > 0:
                body_lines.append(lines[i])
                # The scan must be string- and comment-aware: LLVM IR
                # embeds string constants (c"...", with \\XX hex escapes)
                # and semicolon-to-end-of-line comments, and braces inside
                # either are not structure.  The raw count truncated the
                # body at constants like c"}\\00" — the trailing blocks
                # fell out of the function's block list while branch
                # references to them survived, orphaning the targets in
                # every downstream pass (the bb63/bb64 corrupt-module
                # failure in the watermark lane).  Same hazard class as
                # port_entangle's LA-036 scan; LLVM strings cannot span
                # lines, so the string state resets per line here.
                in_str = False
                j = 0
                ln = lines[i]
                while j < len(ln):
                    ch = ln[j]
                    if in_str:
                        if ch == '\\':
                            j += 2
                            continue
                        if ch == '"':
                            in_str = False
                        j += 1
                        continue
                    if ch == ';':
                        break
                    if ch == '"':
                        in_str = True
                    elif ch == '{':
                        brace_depth += 1
                    elif ch == '}':
                        brace_depth -= 1
                    j += 1
                i += 1
            if body_lines and body_lines[-1].strip() == "}":
                body_lines = body_lines[:-1]
            name_match = re.search(r'@(\S+)', func_header)
            func_name = name_match.group(1) if name_match else "unknown"
            functions.append((func_header, func_name, body_lines))
        else:
            header_lines.append(line)
            i += 1
    return header_lines, functions


def _get_blocks(body_lines: list[str]) -> list[dict]:
    blocks = []
    current_block = None
    current_lines = []

    for line in body_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith(";"):
            if current_block is not None:
                current_lines.append(line)
            continue

        label_match = re.match(r'^([a-zA-Z_$][a-zA-Z0-9_.$]*)\s*:', stripped)
        if label_match:
            label = label_match.group(1)
            if current_block is not None and current_block["name"] == label \
                    and not blocks:
                # the implicit entry block continues into its explicit
                # label — same block, no split
                pass
            else:
                if current_block is not None:
                    current_block["lines"] = current_lines
                    blocks.append(current_block)
                current_block = {"name": label, "lines": []}
                current_lines = []
            after_label = line[line.index(":") + 1:].strip()
            if after_label:
                indent = "  " if not line.startswith(" ") else line[:len(line) - len(line.lstrip())]
                current_lines.append(f"{indent}{after_label}")
        else:
            # Line audit LA-057: instructions before the first explicit
            # label belong to the implicit entry block — dropping them
            # silently deleted real code (the entry block of a function
            # need not carry a label in LLVM).
            if current_block is None:
                current_block = {"name": "entry", "lines": []}
                current_lines = []
            current_lines.append(line)

    if current_block is not None:
        current_block["lines"] = current_lines
        blocks.append(current_block)

    return blocks


def _join_blocks(blocks: list[dict]) -> list[str]:
    lines = []
    for block in blocks:
        lines.append(f"{block['name']}:")
        for l in block.get("lines", []):
            lines.append(l)
    return lines


def _block_predecessors(blocks: list[dict]) -> dict:
    """Map each block to the blocks that branch to it."""
    preds: dict = {}
    for block in blocks:
        lines = block.get("lines", [])
        # A switch's targets are on its case lines, not on the switch
        # line itself.
        is_switch = any(l.strip().startswith("switch ") for l in lines)
        for line in lines:
            s = line.strip()
            if not (s.startswith("br ") or s.startswith("switch ")
                    or (is_switch and "label %" in s)):
                continue
            for target in re.findall(r'label\s+%([A-Za-z0-9_.$]+)', s):
                preds.setdefault(target, []).append(block["name"])
    return preds


_PHI_RE = re.compile(r'^(\s*)(%[\w.]+)\s*=\s*phi\s+(\S+)\s+(.*)$')
_SSA_DEF_RE = re.compile(r'^\s*(%[A-Za-z0-9_.$]+)\s*=\s*(.*)$')
_SSA_USE_RE = re.compile(r'%[A-Za-z0-9_.$]+')
_NUMERIC_SSA_DEF_RE = re.compile(r'^\s*%(\d+)\s*=', re.MULTILINE)
_NUMERIC_SSA_REF_RE = re.compile(r'%(\d+)(?![\w.$])')


def _rewrite_numeric_ssa_line(line: str, mapping: dict[str, str]) -> str:
    """Rewrite numeric SSA refs outside strings and comments."""
    out = []
    plain = []

    def flush_plain():
        if plain:
            text = "".join(plain)
            out.append(_NUMERIC_SSA_REF_RE.sub(
                lambda m: mapping.get(m.group(1), m.group(0)), text))
            plain[:] = []

    in_string = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < len(line):
                i += 1
                out.append(line[i])
            elif ch == '"':
                in_string = False
        elif ch == ';':
            flush_plain()
            out.append(line[i:])
            return "".join(out)
        elif ch == '"':
            flush_plain()
            out.append(ch)
            in_string = True
        else:
            plain.append(ch)
        i += 1
    flush_plain()
    return "".join(out)


def _fresh_ssa_name(existing: set[str]) -> str:
    while True:
        candidate = _get_new_var("ssa")
        if candidate not in existing:
            existing.add(candidate)
            return candidate


def _rename_numeric_ssa_results(llvm_ir: str) -> str:
    """Rename numeric SSA instruction results to ordinary named values.

    LLVM requires numeric results to be consecutive in textual order.
    Control-flow passes may legitimately reorder blocks after the lowering
    has already assigned those numbers, making the first instruction in a
    flattened function `%3` while llc demands `%0`.  Numeric names carry no
    obfuscation value (they do not survive into machine code), so rewrite
    them to collision-free names after pass composition.  This is simpler
    and less brittle than trying to keep a global numeric order through
    every text-transforming pass.
    """
    header_lines, functions = _split_functions(llvm_ir)
    parts = ["\n".join(header_lines)] if header_lines else []
    for func_header, _func_name, body_lines in functions:
        function_text = func_header + "\n" + "\n".join(body_lines)
        existing = set(_SSA_USE_RE.findall(function_text))
        for line in body_lines:
            label_match = re.match(r'^\s*([^\s:()]+)\s*:', line)
            if label_match:
                existing.add("%" + label_match.group(1))
        mapping: dict[str, str] = {}
        for line in body_lines:
            match = _NUMERIC_SSA_DEF_RE.match(line)
            if match:
                number = match.group(1)
                if number not in mapping:
                    mapping[number] = _fresh_ssa_name(existing)
        if mapping:
            body_lines = [
                _rewrite_numeric_ssa_line(line, mapping) for line in body_lines
            ]
        parts.append(func_header + "\n" + "\n".join(body_lines) + "\n}")
    return "\n".join(parts)


def _has_cross_block_ssa_uses(blocks: list[dict]) -> bool:
    """Whether flattening would add a dispatcher edge to a value use.

    Values defined outside their use block currently rely on the original CFG
    for dominance.  A dispatcher can enter the use block without passing the
    definition block, violating SSA.  Entry allocas are exempt because FLA
    lifts them into its dominating preamble; every other cross-block use is
    left unflattened rather than emitting invalid IR.
    """
    definitions: dict[str, str] = {}
    uses: dict[str, set[str]] = {}
    for block in blocks:
        block_name = block["name"]
        for line in block.get("lines", []):
            stripped = line.strip()
            if not stripped or stripped.startswith(";"):
                continue
            match = _SSA_DEF_RE.match(line)
            if match:
                result, rhs = match.groups()
                if not re.match(r'^alloca\b', rhs.strip()):
                    definitions[result] = block_name
                for name in set(_SSA_USE_RE.findall(rhs)):
                    uses.setdefault(name, set()).add(block_name)
            else:
                for name in set(_SSA_USE_RE.findall(line)):
                    uses.setdefault(name, set()).add(block_name)
    return any(
        definitions[name] not in use_blocks
        for name, use_blocks in uses.items()
        if name in definitions
    )


def _repair_phis(blocks: list[dict]) -> None:
    """Give every phi one entry per predecessor of its block.

    A control-flow pass that adds a branch gives the target block a
    new predecessor.  LLVM requires a phi to have exactly one entry
    per predecessor, so the new entry is added with the same value as
    the existing ones -- the value is the same on every path, which is
    what the pass means.
    """
    preds = _block_predecessors(blocks)
    for block in blocks:
        incoming_preds = preds.get(block["name"], [])
        if not incoming_preds:
            continue
        new_lines = []
        for line in block.get("lines", []):
            m = _PHI_RE.match(line)
            if not m:
                new_lines.append(line)
                continue
            indent, result, vtype, rest = m.groups()
            entries = re.findall(r'\[\s*([^,\]]+?)\s*,\s*%([A-Za-z0-9_.$]+)\s*\]', rest)
            if not entries:
                new_lines.append(line)
                continue
            # LLVM requires exactly one phi entry per predecessor EDGE,
            # counted with multiplicity: a predecessor that reaches the
            # block through two edges (``br i1 %c, label %t, label %t``)
            # needs two entries, and a predecessor with one edge needs
            # exactly one -- duplicates are rejected verbatim ("PHINode
            # should have one entry for each predecessor").  The previous
            # set-based logic broke both directions: it never added the
            # second entry a multi-edge predecessor requires, and it kept
            # duplicate entries left behind when a pass collapsed a
            # double edge into one -- the exact corruption the watermark
            # lane hit when bcf rewired the splice topology.
            first_value = entries[0][0]
            zero = _zero_for_type(vtype, first_value)
            pool = {}
            for value, label in entries:
                pool.setdefault(label, []).append(value)
            out_entries = []
            for pred in incoming_preds:
                if pool.get(pred):
                    out_entries.append((pool[pred].pop(0), pred))
                else:
                    # The new entries need a value that DOMINATES the block:
                    # a constant does, a value from the original predecessor
                    # does not ("Instruction does not dominate all uses").
                    # The new predecessors are dead paths, so the value does
                    # not matter.
                    out_entries.append((zero, pred))
            if out_entries == [(v, p) for v, p in entries]:
                new_lines.append(line)
                continue
            joined = ", ".join(f"[ {v}, %{p} ]" for v, p in out_entries)
            new_lines.append(f"{indent}{result} = phi {vtype} {joined}")
        block["lines"] = new_lines


def _zero_for_type(vtype: str, fallback: str) -> str:
    """A LEGAL constant of the given type, for a phi's new entry.

    Returning the original operand verbatim (the old fallback) put a string
    literal into a phi:
      %18 = phi i32 [ "none", %bb5 ], ...
    which llc rejects with "expected value token".  A phi entry must be a
    value of the phi's type, so an unrecognised type still gets a constant
    of that type rather than whatever the first entry happened to be.
    """
    if vtype == "i1":
        return "false"
    if vtype in ("i8", "i16", "i32", "i64", "i128"):
        return "0"
    if vtype == "ptr":
        return "null"
    if vtype in ("float", "double"):
        return "0.0"
    if vtype == "half":
        return "0xH0000"
    # A vector type, e.g. <4 x i32>: zeroinitializer is valid for every
    # first-class type and needs no per-element spelling.
    return "zeroinitializer"


def apply_bcf(llvm_ir: str, probability: float = 0.3) -> str:
    header, functions = _split_functions(llvm_ir)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        changed = False
        new_blocks = []

        for block in blocks:
            new_blocks.append(block)
            if random.random() > probability:
                continue

            lines = block["lines"]
            term_idx = -1
            for i in range(len(lines) - 1, -1, -1):
                s = lines[i].strip()
                if s.startswith("ret ") or s.startswith("br label") or s.startswith("switch "):
                    term_idx = i
                    break

            if term_idx < 0:
                continue

            term = lines[term_idx].strip()

            if term.startswith("br label"):
                target_match = re.search(r'label\s+%(\S+)', term)
                if not target_match:
                    continue
                origin = target_match.group(1)

                dead = _get_new_label("dead")
                junk = _get_new_label("junk")
                cond = _get_new_var("cond")
                const1 = _get_new_var("c1")
                const2 = _get_new_var("c2")

                insert = [
                    f"  {const1} = add i32 7, 3",
                    f"  {const2} = sub i32 {const1}, 10",
                    f"  {cond} = icmp eq i32 {const2}, 0",
                    f"  br i1 {cond}, label %{origin}, label %{dead}",
                ]
                lines[term_idx:term_idx + 1] = insert

                dv = _get_new_var("dv")
                new_blocks.append({"name": dead, "lines": [
                    f"  {dv} = add i32 1, 1",
                    f"  br label %{origin}",
                ]})
                jv = _get_new_var("jv")
                new_blocks.append({"name": junk, "lines": [
                    f"  {jv} = sub i32 0, 1",
                    f"  br label %{origin}",
                ]})
                changed = True

        if changed:
            _repair_phis(new_blocks)
            body = _join_blocks(new_blocks)
            result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")
        else:
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)
    return "\n".join(parts)


def apply_fla(llvm_ir: str) -> str:
    header, functions = _split_functions(llvm_ir)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        if len(blocks) < 2:
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")
            continue

        # Flattening a function that has PHIs breaks SSA: the phi
        # nodes describe the original predecessors, and the dispatcher
        # changes them.  Rebuilding them is an SSA-construction
        # problem, so such a function is left alone -- the pass must
        # not produce a module that does not verify.
        if (any(_PHI_RE.match(l.strip()) for b in blocks
                for l in b.get("lines", []))
                or _has_cross_block_ssa_uses(blocks)):
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")
            continue

        state = _get_new_var("state")
        dispatcher = _get_new_label("dispatcher")
        entry_label = _get_new_label("entry_fla")

        block_map = {b["name"]: i for i, b in enumerate(blocks)}

        entry_lines = [
            f"  {state} = alloca i32, align 4",
            f"  store i32 0, ptr {state}, align 4",
            f"  br label %{dispatcher}",
        ]

        sw = _get_new_var("sw")
        dispatcher_lines = [
            f"  {sw} = load i32, ptr {state}, align 4",
            f"  switch i32 {sw}, label %{blocks[0]['name']} [",
        ]
        for i, b in enumerate(blocks):
            dispatcher_lines.append(f"    i32 {i}, label %{b['name']}")
        dispatcher_lines.append("  ]")

        for i, block in enumerate(blocks):
            new_lines = []
            term_found = False
            for line in block["lines"]:
                s = line.strip()
                if s.startswith("br label"):
                    target_match = re.search(r'label\s+%(\S+)', s)
                    if target_match:
                        t = target_match.group(1)
                        if t in block_map:
                            new_lines.append(f"  store i32 {block_map[t]}, ptr {state}, align 4")
                            new_lines.append(f"  br label %{dispatcher}")
                            term_found = True
                            continue
                    new_lines.append(line)
                elif re.match(r'br\s+.*,\s*label\s+%(\S+),\s*label\s+%(\S+)', s):
                    cond_match = re.match(r'(br\s+.+),\s*label\s+%(\S+),\s*label\s+%(\S+)', s)
                    if cond_match:
                        cond_part = cond_match.group(1)
                        true_t = cond_match.group(2)
                        false_t = cond_match.group(3)
                        if true_t in block_map and false_t in block_map:
                            csel = _get_new_var("csel")
                            new_lines.append(f"  store i32 {block_map[false_t]}, ptr {state}, align 4")
                            new_lines.append(f"  {csel} = select {cond_part[3:].strip()}, i32 {block_map[true_t]}, i32 {block_map[false_t]}")
                            new_lines.append(f"  store i32 {csel}, ptr {state}, align 4")
                            new_lines.append(f"  br label %{dispatcher}")
                            term_found = True
                            continue
                    new_lines.append(line)
                elif s.startswith("ret ") or s.startswith("switch ") or s.startswith("unreachable"):
                    new_lines.append(line)
                    term_found = True
                else:
                    new_lines.append(line)

            if not term_found and i + 1 < len(blocks):
                new_lines.append(f"  store i32 {i + 1}, ptr {state}, align 4")
                new_lines.append(f"  br label %{dispatcher}")

            block["lines"] = new_lines

        # Move all alloca instructions to the preamble so their SSA results
        # dominate all uses (after flattening, original blocks may not dominate each other).
        # Bare-numbered allocas are renamed (e.g. %17 → %alloca_17) and sorted to keep
        # LLVM's auto-numbering sequential.
        lifted_allocas = []
        for block in blocks:
            kept = []
            for line in block["lines"]:
                stripped = line.strip()
                if re.match(r'^%\d+\s*=\s*alloca\b', stripped):
                    lifted_allocas.append(line)
                elif re.match(r'^%\S+\s*=\s*alloca\b', stripped):
                    lifted_allocas.append(line)
                else:
                    kept.append(line)
            block["lines"] = kept
        # Sort lifted allocas by their numeric value (named allocas go last)
        def _alloca_sort_key(l):
            m = re.match(r'\s*%(\d+)', l)
            if m:
                return (0, int(m.group(1)))
            return (1, l)
        lifted_allocas.sort(key=_alloca_sort_key)
        # Rename bare-number allocas to avoid auto-numbering gaps when placed in preamble
        renumbered = []
        for line in lifted_allocas:
            m = re.match(r'\s*%(\d+)\s*=', line)
            if m:
                old_num = m.group(1)
                new_name = f'%alloca_{old_num}'
                renumbered.append(re.sub(r'^(\s*)%\d+\s*=', rf'\1{new_name} = ', line))
                # Plain str.replace('%17', ...) also rewrote %170, %1700,
                # etc. into %alloca_170, corrupting unrelated value names.
                old_ref = re.compile(rf'%({re.escape(old_num)})(?![\w.])')
                for other_block in blocks:
                    other_block["lines"] = [
                        old_ref.sub(new_name, l) for l in other_block["lines"]
                    ]
            else:
                renumbered.append(line)
        lifted_allocas = renumbered
        entry_lines = lifted_allocas + entry_lines

        flat_preamble = {"name": entry_label, "lines": entry_lines}
        flat_dispatcher = {"name": dispatcher, "lines": dispatcher_lines}
        all_blocks = [flat_preamble, flat_dispatcher] + blocks

        # Flattening routes every branch through the dispatcher, so
        # each block gains a predecessor: the phis need the matching
        # entries.
        _repair_phis(all_blocks)
        body = _join_blocks(all_blocks)
        result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)
    return "\n".join(parts)


def _sub_instr(line: str) -> str | list[str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith(";"):
        return None

    eq = stripped.find(" = ")
    if eq < 0:
        return None
    result = stripped[:eq].strip()
    rhs = stripped[eq + 3:].strip()

    add_m = re.match(r'add\s+(i\d+)\s+(%\S+)\s*,\s*(%\S+)', rhs)
    if add_m:
        t, a, b = add_m.groups()
        t1, t2, t3 = _get_new_var("t1"), _get_new_var("t2"), _get_new_var("t3")
        return [
            f"  {t1} = xor {t} {a}, {b}",
            f"  {t2} = and {t} {a}, {b}",
            f"  {t3} = shl {t} {t2}, 1",
            f"  {result} = add {t} {t1}, {t3}",
        ]

    sub_m = re.match(r'sub\s+(i\d+)\s+(%\S+)\s*,\s*(%\S+)', rhs)
    if sub_m:
        t, a, b = sub_m.groups()
        t1, t2 = _get_new_var("t1"), _get_new_var("t2")
        # a - b == a + (~b + 1). The previous form added one to a and then
        # subtracted one from the total, which computes a - b - 1.
        return [
            f"  {t1} = xor {t} {b}, -1",
            f"  {t2} = add {t} {t1}, 1",
            f"  {result} = add {t} {a}, {t2}",
        ]

    mul_m = re.match(r'mul\s+(i\d+)\s+(%\S+)\s*,\s*(%\S+)', rhs)
    if mul_m:
        t, a, b = mul_m.groups()
        t1, t2, t3 = _get_new_var("t1"), _get_new_var("t2"), _get_new_var("t3")
        return [
            f"  {t1} = add {t} {a}, {a}",
            f"  {t2} = sub {t} {t1}, {a}",
            f"  {t3} = mul {t} {t2}, {b}",
            f"  {result} = mul {t} {t3}, 1",
        ]

    xor_m = re.match(r'xor\s+(i\d+)\s+(%\S+)\s*,\s*(%\S+)', rhs)
    if xor_m:
        t, a, b = xor_m.groups()
        t1, t2, t3 = _get_new_var("t1"), _get_new_var("t2"), _get_new_var("t3")
        return [
            f"  {t1} = or {t} {a}, {b}",
            f"  {t2} = and {t} {a}, {b}",
            f"  {t3} = and {t} {t1}, {t2}",
            f"  {result} = xor {t} {t3}, {t1}",
        ]

    return None


def apply_sub(llvm_ir: str, probability: float = 0.5) -> str:
    header, functions = _split_functions(llvm_ir)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        changed = False
        new_body = []
        for line in body_lines:
            if random.random() <= probability:
                sub_result = _sub_instr(line)
                if sub_result is not None:
                    if isinstance(sub_result, list):
                        new_body.extend(sub_result)
                    else:
                        new_body.append(sub_result)
                    changed = True
                    continue
            new_body.append(line)

        if changed:
            result_bodies.append(f"{func_header}\n" + "\n".join(new_body) + "\n}")
        else:
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)
    return "\n".join(parts)


def apply_replay_poison(llvm_ir: str, num_dead_cases: int = 4) -> str:
    header, functions = _split_functions(llvm_ir)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        new_blocks = []

        for block in blocks:
            lines = block["lines"]
            term_idx = -1
            for i in range(len(lines) - 1, -1, -1):
                s = lines[i].strip()
                if s.startswith("switch "):
                    term_idx = i
                    break

            if term_idx < 0:
                new_blocks.append(block)
                continue

            term = lines[term_idx].strip()
            if not term.startswith("switch "):
                new_blocks.append(block)
                continue

            # Line audit LA-054: the emitter in llvmgen/lower.py writes
            # switch cases on separate lines with the closing bracket on
            # its own line, but the match below ran against the first line
            # alone — the closing bracket never appeared, the regex never
            # matched, and replay poisoning was silently a no-op in normal
            # use.  Reconstruct the full switch text across lines first.
            sw_text = term
            j = term_idx + 1
            while "]" not in sw_text and j < len(lines):
                sw_text += "\n" + lines[j].strip()
                j += 1

            sw_match = re.match(r'switch\s+i32\s+%\S+,\s*label\s+%\S+\s*\[(.*?)\]', sw_text, re.DOTALL)
            if not sw_match:
                new_blocks.append(block)
                continue

            # The dead blocks need a valid exit edge.  Branching back to
            # the switch's own block was structurally invalid whenever
            # that block was the function entry (LLVM forbids entry-block
            # predecessors) — a latent defect that surfaced only once the
            # LA-054 match fix made this pass live.  Branching to the
            # switch's DEFAULT target is both always valid and exactly
            # what an unmatched input would have done before poisoning,
            # so the transformation stays semantically transparent for
            # edge inputs while the dead cases keep their anti-analysis
            # noise.  (A switch whose default is the entry block is
            # degenerate; unreachable is the only valid exit there.)
            default_m = re.match(
                r'switch\s+i32\s+\S+,\s*label\s+%(\S+?)\s*\[', sw_text)
            default_target = default_m.group(1) if default_m else None
            entry_name = blocks[0]["name"] if blocks else None
            if default_target and default_target != entry_name:
                dead_exit = f"  br label %{default_target}"
            else:
                dead_exit = "  unreachable"

            # hash() is salted per process, so duplicate/dead switch cases
            # changed between builds. Derive the base from a stable digest and
            # skip any value already present in this switch.
            used_cases = {int(v) for v in re.findall(
                r'i32\s+(-?\d+)', sw_match.group(1))}
            base = 1000 + (int.from_bytes(
                hashlib.blake2b(func_name.encode(), digest_size=4).digest(), "big"
            ) % 100000)
            next_case = base
            while next_case in used_cases:
                next_case += 1

            # The original block must precede its dead blocks textually:
            # when it is the function entry, emitting a dead block first
            # would make THAT the entry — and the switch's case edges into
            # it violate LLVM's entry-must-not-have-predecessors rule.
            new_blocks.append(block)
            for _ in range(num_dead_cases):
                dead_label = _get_new_label("rddead")
                _get_new_var('re')
                _get_new_var('rc')

                case_value = next_case
                next_case += 1
                insert_line = f"    i32 {case_value}, label %{dead_label}"
                lines.insert(-1, insert_line)

                eb = _get_new_var("eb")
                po = _get_new_var("po")
                new_blocks.append({"name": dead_label, "lines": [
                    f"  {eb} = call i64 @__rdrand_stub()",
                    f"  {po} = alloca i64, align 8",
                    f"  store i64 {eb}, ptr {po}, align 8",
                    dead_exit,
                ]})

        _repair_phis(new_blocks)

        body = _join_blocks(new_blocks)
        result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)

    stub = """
define internal i64 @__rdrand_stub() {
entry:
  %val = call i64 @llvm.readcyclecounter()
  %entropy = xor i64 %val, 123456789
  ret i64 %entropy
}
"""
    result = "\n".join(parts)
    if "declare i64 @llvm.readcyclecounter" not in result:
        result = _insert_header_decls(result, "declare i64 @llvm.readcyclecounter()")
    if "define internal i64 @__rdrand_stub" not in result:
        result += stub
    return result


def apply_speculative_traps(ir_text: str, config: dict | None = None) -> str:
    header, functions = _split_functions(ir_text)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        changed = False
        new_blocks = []

        for block in blocks:
            lines = block["lines"]

            cond_br_idx = -1
            cond_var = None
            true_label = None
            false_label = None

            for i in range(len(lines) - 1, -1, -1):
                s = lines[i].strip()
                m = re.match(r'br\s+i1\s+(%\S+),\s*label\s+%(\S+),\s*label\s+%(\S+)', s)
                if m:
                    cond_br_idx = i
                    cond_var = m.group(1)
                    true_label = m.group(2)
                    false_label = m.group(3)
                    break

            if cond_br_idx < 0:
                new_blocks.append(block)
                continue

            changed = True

            spec_trap = _get_new_label("spec_trap")
            real_check = _get_new_label("real_check")
            ext_var = _get_new_var("cmp_ext")
            hint_var = _get_new_var("trap_hint")
            trap_var = _get_new_var("spec_cond")

            keep_lines = lines[:cond_br_idx]
            keep_lines.append(f"  {ext_var} = zext i1 {cond_var} to i64")
            keep_lines.append(f"  {hint_var} = call i64 @llvm.expect.i64(i64 {ext_var}, i64 1)")
            keep_lines.append(f"  {trap_var} = icmp ne i64 {hint_var}, 0")
            # Line audit LA-055: llvm.expect RETURNS its first argument,
            # so {trap_var} here is exactly the original condition — and
            # the pre-fix branch sent the TRUE (legitimate, expected) edge
            # through the poison noise while the unexpected edge bypassed
            # it, backwards from the feature's purpose.  The legitimate
            # edge must go straight to the real dispatch; the unexpected
            # edge carries the speculative noise.
            keep_lines.append(f"  br i1 {trap_var}, label %{real_check}, label %{spec_trap}")
            block["lines"] = keep_lines
            new_blocks.append(block)

            poison_addr = _get_new_var("poison_addr")
            poison_val = _get_new_var("poison_val")
            chaos1 = _get_new_var("chaos1")
            chaos2 = _get_new_var("chaos2")

            trap_lines = [
                f"  {poison_addr} = getelementptr i8, ptr @__spec_poison_buf, i64 0",
                f"  {poison_val} = load volatile i64, ptr {poison_addr}",
                f"  store volatile i64 {poison_val}, ptr @__spec_state",
                f"  {chaos1} = xor i64 {poison_val}, 2654435769",
                f"  {chaos2} = mul i64 {chaos1}, 3405691582",
                f"  store volatile i64 {chaos2}, ptr @__spec_scratch",
                f"  br label %{real_check}",
            ]
            new_blocks.append({"name": spec_trap, "lines": trap_lines})

            real_lines = [
                f"  br i1 {cond_var}, label %{true_label}, label %{false_label}",
            ]
            new_blocks.append({"name": real_check, "lines": real_lines})

        if changed:
            _repair_phis(new_blocks)
            body = _join_blocks(new_blocks)
            result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")
        else:
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)
    result = "\n".join(parts)

    globals_to_add = ""
    if "@__spec_poison_buf = global" not in result:
        globals_to_add += "@__spec_poison_buf = global [4096 x i8] zeroinitializer\n"
    if "@__spec_state = global" not in result:
        globals_to_add += "@__spec_state = global i64 0\n"
    if "@__spec_scratch = global" not in result:
        globals_to_add += "@__spec_scratch = global i64 0\n"

    if globals_to_add:
        lines = result.split("\n")
        insert_idx = 0
        for i, line in enumerate(lines):
            if line.strip().startswith("define "):
                insert_idx = i
                break
        lines.insert(insert_idx, globals_to_add.rstrip())
        result = "\n".join(lines)

    if "declare i64 @llvm.expect.i64" not in result:
        result = _insert_header_decls(result, "declare i64 @llvm.expect.i64(i64, i64)")

    return result


def apply_transient_execution(ir_text: str, config: dict) -> str:
    header, functions = _split_functions(ir_text)
    result_header = "\n".join(header)

    has_declare = any("__transient_block_entry" in line for line in header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        if len(blocks) < 2:
            result_bodies.append(f"{func_header}\n" + "\n".join(body_lines) + "\n}")
            continue

        new_blocks = []
        prev_name = None
        prev_idx = -1
        entry_name = blocks[0]["name"]

        for i, block in enumerate(blocks):
            lines = block["lines"]
            term_idx = -1
            for j in range(len(lines) - 1, -1, -1):
                s = lines[j].strip()
                if s.startswith("ret ") or s.startswith("br ") or s.startswith("switch ") or s.startswith("unreachable"):
                    term_idx = j
                    break

            # LLVM forbids `blockaddress` on a function's entry block, so the
            # first block can never be the "previous" block of a marker.
            if term_idx >= 0 and prev_name is not None and prev_name != entry_name:
                # `blockaddress` yields a `ptr`; `ptrtoint` needs that type
                # spelled out or LLVM rejects the constant expression.
                prev_addr = f"ptrtoint (ptr blockaddress(@{func_name.split('(')[0]}, %{prev_name}) to i64)"
                curr_addr = f"ptrtoint (ptr blockaddress(@{func_name.split('(')[0]}, %{block['name']}) to i64)"
                size_expr = f"sub (i64 {curr_addr}, i64 {prev_addr})"
                call_line = f"  call void @__transient_block_entry(i64 {prev_idx}, i64 {prev_addr}, i64 {size_expr})"
                lines.insert(term_idx, call_line)

            block["lines"] = lines
            new_blocks.append(block)
            prev_name = block["name"]
            prev_idx = i

        _repair_phis(new_blocks)

        body = _join_blocks(new_blocks)
        result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")

    result = result_header
    if result_header.strip():
        result += "\n"
    result += "\n".join(result_bodies)

    if not has_declare and "__transient_block_entry" in result:
        declare = "declare void @__transient_block_entry(i64, i64, i64)"
        result = _insert_header_decls(result, declare)

    return result


def apply_crypto_checkpointing(ir_text: str, config: dict | None = None) -> str:
    if config is None:
        config = {}
    seed = config.get("seed", 0xDEADBEEF)
    header, functions = _split_functions(ir_text)
    result_header = "\n".join(header)

    result_bodies = []
    for func_header, func_name, body_lines in functions:
        blocks = _get_blocks(body_lines)
        new_blocks = []
        block_id_counter = 0
        has_entry = False
        rename_map = {}  # original block name -> creal body label

        for i, block in enumerate(blocks):
            block_name = block["name"]
            lines = block["lines"]

            term_idx = -1
            for j in range(len(lines) - 1, -1, -1):
                s = lines[j].strip()
                if s.startswith("ret ") or s.startswith("br ") or s.startswith("switch ") or s.startswith("unreachable"):
                    term_idx = j
                    break

            if i == 0:
                has_entry = True
                seed_var = _get_new_var("cseed")
                init_lines = [
                    f"  {seed_var} = call i64 @__cfg_chain_init(i64 {seed})",
                ]
                lines = init_lines + lines
                if term_idx >= 0:
                    term_idx += len(init_lines)

            if term_idx >= 0:
                adv_var = _get_new_var("cadv")
                adv_line = f"  {adv_var} = call i64 @__cfg_advance_chain()"
                lines.insert(term_idx, adv_line)

            if i > 0:
                tok_var = _get_new_var("ctok")
                vld_var = _get_new_var("cvld")
                fail_label = _get_new_label("cfail")
                real_body_label = _get_new_label("creal")

                # Line audit LA-056: the wrapper interposes on every edge
                # into this block, so the body's phi nodes can no longer
                # see their original predecessors — control arrives from
                # the wrapper alone and every incoming label is wrong.
                # The merge point has moved to the wrapper: the phis
                # belong THERE (ahead of the verification calls, keeping
                # the phi-first block structure LLVM requires).
                phi_lines = []
                body_rest = []
                in_phi_prefix = True
                for body_line in lines:
                    if in_phi_prefix and _PHI_RE.match(body_line.strip()):
                        phi_lines.append(body_line)
                    else:
                        in_phi_prefix = False
                        body_rest.append(body_line)
                lines[:] = body_rest

                verify_lines = phi_lines + [
                    f"  {tok_var} = call i64 @__cfg_get_current_token()",
                    f"  {vld_var} = call i1 @__cfg_verify_block(i64 {block_id_counter}, i64 {tok_var})",
                    f"  br i1 {vld_var}, label %{real_body_label}, label %{fail_label}",
                ]
                block_id_counter += 1

                fail_block = {
                    "name": fail_label,
                    "lines": [
                        "  call void @__cfg_abort()",
                        "  unreachable",
                    ],
                }
                new_blocks.append(fail_block)

                wrapper_block = {
                    "name": block_name,
                    "lines": verify_lines,
                }
                new_blocks.append(wrapper_block)

                rename_map[block_name] = real_body_label
                block["name"] = real_body_label

            new_blocks.append(block)

        if rename_map:
            # Phi incoming labels must name the IMMEDIATE predecessor —
            # after wrapping, control reaches a successor from the
            # predecessor's creal body, never from the wrapper that now
            # carries the original name.
            def _rewrite_phi_line(line):
                if not _PHI_RE.match(line.strip()):
                    return line
                # rewrite each [ value, %label ] pair's label
                def _pair(m):
                    val, lbl = m.group(1), m.group(2)
                    return "[ %s, %%%s ]" % (val, rename_map.get(lbl, lbl))
                return re.sub(
                    r"\[\s*([^,\]]+),\s*%([\w.$]+)\s*\]", _pair, line)
            for nb in new_blocks:
                nb["lines"] = [_rewrite_phi_line(l) for l in nb["lines"]]

        if has_entry and block_id_counter > 0:
            fail_block = {
                "name": _get_new_label("cfail"),
                "lines": [
                    "  call void @__cfg_abort()",
                    "  unreachable",
                ],
            }
            new_blocks.append(fail_block)

        _repair_phis(new_blocks)

        body = _join_blocks(new_blocks)
        result_bodies.append(f"{func_header}\n" + "\n".join(body) + "\n}")

    parts = [result_header] if result_header.strip() else []
    parts.extend(result_bodies)
    result = "\n".join(parts)

    decls = """
declare i64 @__cfg_chain_init(i64)
declare i64 @__cfg_advance_chain()
declare i64 @__cfg_get_current_token()
declare i1 @__cfg_verify_block(i64, i64)
declare void @__cfg_abort()
"""
    if "declare i64 @__cfg_chain_init" not in result:
        result = _insert_header_decls(result, decls)

    return result


def apply_all(llvm_ir: str, passes: list[str]) -> str:
    result = llvm_ir
    for p in passes:
        p = p.lower().strip()
        if p in ("bcf", "bogus"):
            result = apply_bcf(result)
        elif p in ("fla", "flatten"):
            result = apply_fla(result)
        elif p in ("sub", "substitute"):
            result = apply_sub(result)
        elif p in ("replay", "replay_poison"):
            result = apply_replay_poison(result)
        elif p in ("transient",):
            result = apply_transient_execution(result, {})
        elif p in ("crypto_cfg", "crypto_checkpoint"):
            result = apply_crypto_checkpointing(result)
        elif p in ("speculative", "spec_traps"):
            result = apply_speculative_traps(result)
        else:
            # LA-1476: unknown pass names were silently ignored -- a
            # misspelled or renamed protection pass disappeared while the
            # operator believed it ran. The config schema validates at the
            # input boundary, but apply_all is also a direct API surface;
            # failing closed here is the defense-in-depth root fix.
            raise ValueError(
                "unknown OLLVM pass %r -- refusing to silently skip a "
                "protection the caller asked for (known: bcf/bogus, "
                "fla/flatten, sub/substitute, replay/replay_poison, "
                "transient, crypto_cfg/crypto_checkpoint, "
                "speculative/spec_traps)" % (p,))
    return _rename_numeric_ssa_results(result)
