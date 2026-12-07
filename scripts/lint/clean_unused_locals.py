"""Remove unused local variables, safely.

Two shapes are handled:

* ``except X as e:`` where *e* is never read -- the binding is dropped.
* an assignment whose value is never read -- the statement is removed,
  EXCEPT when the right-hand side is a call, which may have side
  effects; in that case the call is kept as a bare expression statement
  so the behaviour (including any RNG consumption) is unchanged.
"""
import argparse
import ast
import os
import re
import subprocess
try:
    from scripts.lint._atomic_write import atomic_write_python as _atomic_write
except ImportError:
    import sys as _sys
    import os as _os
    _sys.path.insert(0, _os.path.dirname(_os.path.abspath(__file__)))
    from _atomic_write import atomic_write_python as _atomic_write


def collect(paths):
    out = subprocess.run(
        ["ruff", "check", "--no-cache", "--select", "F841",
         "--output-format=concise"] + paths,
        capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    found = {}
    for line in out.splitlines():
        if " F841 " not in line:
            continue
        path, lineno, _col, rest = line.split(":", 3)
        m = re.search(r"Local variable `([^`]+)` is assigned to but never used", rest)
        if m:
            found.setdefault(path, set()).add((int(lineno), m.group(1)))
    return found


def is_call(node):
    return isinstance(node, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom))


def has_side_effect(node):
    """True when the expression tree contains any possibly-side-effecting
    construct ANYWHERE, not just at the root.

    LA-668: the pre-fix preserved only root-level Call/Await/Yield, so
    'x = foo() + 1' or 'xs = [bar()]' -- calls nested inside arithmetic
    or containers -- were deleted with the assignment, silently removing
    real side effects.  Any nested call may effect the world; the only
    safe edit keeps the expression.
    """
    for child in ast.walk(node):
        if isinstance(child, (ast.Call, ast.Await, ast.Yield, ast.YieldFrom)):
            return True
        # f-string interpolation and comprehensions can embed calls --
        # ast.walk already reaches them, but attribute/subscript writes
        # are statement-level and handled separately.
    return False


def sole_statement(node, parent_map):
    """True when *node* is the only statement in its parent block."""
    parent = parent_map.get(id(node))
    if parent is None:
        return False
    body = getattr(parent, "body", None)
    if not isinstance(body, list):
        return False
    return len(body) == 1 and body[0] is node


def build_parent_map(tree):
    out = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            out[id(child)] = node
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    found = collect(args.paths)
    changed = []
    for path in sorted(found):
        if not os.path.exists(path):
            continue
        src = open(path, encoding="utf-8").read()
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        targets = found[path]
        edits = []
        parent_map = build_parent_map(tree)
        for node in ast.walk(tree):
            # except-handler binding
            if isinstance(node, ast.ExceptHandler) and node.name:
                if (node.lineno, node.name) in targets:
                    edits.append((node.lineno, node.end_lineno, "except", node))
                    continue
            # plain assignment
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                names = []
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name):
                            names.append(t.id)
                elif isinstance(node.target, ast.Name):
                    names.append(node.target.id)
                if not names:
                    continue
                if not any((node.lineno, n) in targets for n in names):
                    continue
                flagged = [n for n in names if (node.lineno, n) in targets]
                if len(names) > 1 and len(flagged) != len(names):
                    # Multi-target assignment (`x = y = 5`) where only SOME
                    # targets are unused.  Dropping the statement unbinds the
                    # targets that ARE used downstream -- ruff's own fix for
                    # this case rewrites to the used targets only.  Rewriting
                    # multi-target assignments is out of scope for a line-based
                    # edit, so skip rather than break the file.
                    continue
                if has_side_effect(node.value):
                    # LA-668: any nested side effect preserves the
                    # expression -- only the binding is dropped
                    text = ast.unparse(node.value)
                    edits.append((node.lineno, node.end_lineno, "call", text))
                elif sole_statement(node, parent_map):
                    # the only statement in its block: keep the block valid
                    edits.append((node.lineno, node.end_lineno, "pass", None))
                else:
                    edits.append((node.lineno, node.end_lineno, "drop", None))
        if not edits:
            continue
        lines = src.split("\n")
        # handler edits need a regex on the except line
        for start, end, kind, payload in sorted(edits, reverse=True):
            if kind == "except":
                for i in range(start - 1, end):
                    if " as " in lines[i] and "except" in lines[i]:
                        lines[i] = re.sub(r"\s+as\s+\w+\s*:", ":", lines[i], count=1)
                        break
            elif kind == "call":
                indent = " " * (len(lines[start - 1]) - len(lines[start - 1].lstrip()))
                lines[start - 1:end] = [indent + payload]
            elif kind == "pass":
                indent = " " * (len(lines[start - 1]) - len(lines[start - 1].lstrip()))
                lines[start - 1:end] = [indent + "pass"]
            else:
                del lines[start - 1:end]
        new_src = "\n".join(lines)
        if new_src != src:
            changed.append(path)
            if args.apply:
                if not _atomic_write(path, new_src):
                    print('SKIP (rewrite would not parse):', path)
    print("files changed: %d" % (len(changed),))
    if not args.apply:
        for p in changed:
            print("  would change:", p)


if __name__ == "__main__":
    main()
