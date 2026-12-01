"""Validate file:line and file.py::symbol citations in audit documents.

Citation drift is inherent: a line-number citation in an audit document
goes stale the first time the target file is edited above the cited line
(measured drift in this repository: only ~1/3 of sampled line citations
still pointed at their intended content).  This tool exists so that
documents marked *current* can be revalidated instead of silently
rotting; documents that are explicitly historical snapshots are out of
scope by design.

Conventions this enforces:

* ``path/to/file.py::symbol_name``  -- preferred, stable across edits
  that do not rename the symbol.  Verified by regex-free token search.
* ``path/to/file.py:LINE``          -- legacy form.  Verified only for
  existence (line within file bounds); content correctness cannot be
  recovered mechanically, which is exactly why the symbol form exists.

Usage:  python3 scripts/verify/citation_check.py <doc.md> [...]
Exit status is non-zero if any citation is broken, so documents wired
into CI fail loudly rather than drift.
"""
import os
import re
import sys

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# path.py::symbol or path/to/file.ext:123 -- repo-relative, common code exts
SYMBOL_RE = re.compile(r"([\w./-]+\.(?:py|rs|c|cpp|h|sh))::([A-Za-z_][A-Za-z0-9_]*)")
LINE_RE = re.compile(r"([\w./-]+\.(?:py|rs|c|cpp|h|sh)):(\d+)")


def find_citations(text):
    """Extract citations; symbol form checked first so its span is not
    double-counted by the line form."""
    symbols = [(m.group(1), m.group(2), m.span()) for m in SYMBOL_RE.finditer(text)]
    lines = []
    for m in LINE_RE.finditer(text):
        if any(s[2][0] <= m.start() < s[2][1] for s in symbols):
            continue  # part of a symbol citation, not a line citation
        lines.append((m.group(1), int(m.group(2))))
    return symbols, lines


def validate(doc_path):
    """Return (broken, total) lists describing citations in one document."""
    with open(doc_path, encoding="utf-8", errors="replace") as f:
        text = f.read()
    symbols, lines = find_citations(text)
    broken = []
    total = len(symbols) + len(lines)

    for rel, sym, _span in symbols:
        target = os.path.join(REPO_ROOT, rel)
        if not os.path.isfile(target):
            broken.append(f"{rel}::{sym} -- file missing")
            continue
        with open(target, encoding="utf-8", errors="replace") as f:
            body = f.read()
        # token-level presence: def/class/assignment/attribute use, or a
        # C/C++-style function definition (`type sym(args) {`) -- the first
        # two forms cannot see those, which flagged correct citations to
        # e.g. native/enforcement.c::nx_apply_protections as broken.
        if not re.search(r"(?:def|class|fn|struct)\s+" + re.escape(sym) + r"\b", body) \
                and not re.search(r"\b" + re.escape(sym) + r"\s*=", body) \
                and not re.search(r"\b" + re.escape(sym) + r"\s*\([^)]*\)\s*\{", body):
            broken.append(f"{rel}::{sym} -- symbol not found")

    for rel, lineno in lines:
        target = os.path.join(REPO_ROOT, rel)
        if not os.path.isfile(target):
            broken.append(f"{rel}:{lineno} -- file missing")
            continue
        with open(target, encoding="utf-8", errors="replace") as f:
            n = sum(1 for _ in f)
        if lineno < 1 or lineno > n:
            broken.append(f"{rel}:{lineno} -- line out of range (file has {n})")

    return broken, total


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    any_broken = False
    for doc in argv[1:]:
        broken, total = validate(doc)
        status = "OK" if not broken else "BROKEN"
        print(f"{status}: {doc} ({total} citations, {len(broken)} broken)")
        for b in broken:
            print(f"  {b}")
        any_broken = any_broken or bool(broken)
    return 1 if any_broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
