#!/usr/bin/env python3
"""Live inventory extractor for the current worktree.

Outputs machine-readable evidence only: parser flags, unified sub-options,
NIXON/NX environment-variable names, and textual reference counts. It does not
execute the build and does not record secret values.
"""
import ast
import json
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "re-bench" / "ABSOLUTE_MAXIMUM_RAW_RESULTS" / "live_inventory.json"
CODE_EXTS = {".py", ".rs", ".c", ".cpp", ".h", ".hpp", ".toml", ".yml", ".yaml", ".json", ".sh", ".ps1", ".dockerfile"}
SKIP_DIRS = {".git", ".mypy_cache", ".pytest_cache", ".ruff_cache", "__pycache__", "build", "dist", "dist-staging", ".mimosa", "re-bench"}
ENV_RE = re.compile(r"\b(?:NIXON|NX)_[A-Z0-9_]+\b")


def ast_literal(node):
    try:
        return ast.literal_eval(node)
    except Exception:
        return None


def source_segment(src, node):
    try:
        return ast.get_source_segment(src, node) or ""
    except Exception:
        return ""


def parse_argparse(path):
    src = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(src)
    rows = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not isinstance(func, ast.Attribute) or func.attr != "add_argument":
            continue
        owner = source_segment(src, func.value)
        flags = []
        for arg in node.args:
            v = ast_literal(arg)
            if isinstance(v, str):
                flags.append(v)
        kw = {}
        for k in node.keywords:
            if k.arg:
                kw[k.arg] = ast_literal(k.value)
                if kw[k.arg] is None:
                    kw[k.arg] = source_segment(src, k.value)
        rows.append({
            "line": node.lineno,
            "owner_expr": owner,
            "flags": flags,
            "dest": kw.get("dest"),
            "action": kw.get("action"),
            "default": kw.get("default"),
            "choices": kw.get("choices"),
            "nargs": kw.get("nargs"),
            "required": kw.get("required"),
            "type": kw.get("type"),
            "help": kw.get("help"),
        })
    return rows


def parse_dict_assignment(path, name):
    src = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == name:
                    return ast_literal(node.value)
    return None


def _redact_reference_line(line):
    """LA-1189: reference lines copied verbatim into live_inventory.json
    carried whatever assignment values sat on them -- fallback keys, licence
    material, local credentials.  Values after assignment operators on
    credential-morpheme lines are masked; structure stays visible."""
    import re as _re
    upper = line.upper()
    if not any(mp in upper for mp in ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS", "SHARD")):
        return line
    def _mask(m):
        return m.group(1) + "<redacted-value>"
    quotes = chr(34) + chr(39)
    return _re.sub(r"(\s*[=:]\s*[" + quotes + r"]?)[^\s" + quotes + r",)]{8,}",
                   _mask, line, count=1)


def scan_env():
    entries = {}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.endswith(".egg-info")]
        for fn in filenames:
            path = Path(dirpath) / fn
            rel = path.relative_to(ROOT).as_posix()
            ext = path.suffix.lower()
            if ext not in CODE_EXTS and fn not in {"Dockerfile", "Makefile"}:
                continue
            # LA-1188: generated fixtures (hundred-megabyte Python artifacts)
            # were read whole, twice, making inventory generation infeasible.
            # They carry no hand-written env consumption; cap file size and
            # skip the fixture tree.
            if "tests/fixtures" in rel or rel.startswith("tests/fixtures"):
                continue
            try:
                if path.stat().st_size > 8 * 1024 * 1024:
                    continue
            except Exception:
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for ln, line in enumerate(text.splitlines(), 1):
                names = ENV_RE.findall(line)
                if not names:
                    continue
                stripped = _redact_reference_line(line.strip())
                for name in names:
                    ent = entries.setdefault(name, {"name": name, "references": [], "files": set(), "code_refs": 0, "doc_refs": 0})
                    kind = "code" if ext in {".py", ".rs", ".c", ".cpp", ".h", ".hpp", ".sh", ".ps1"} or fn in {"Dockerfile", "Makefile"} else "doc/config"
                    if kind == "code":
                        ent["code_refs"] += 1
                    else:
                        ent["doc_refs"] += 1
                    ent["files"].add(rel)
                    if len(ent["references"]) < 40:
                        ent["references"].append({"file": rel, "line": ln, "kind": kind, "text": stripped[:260]})
    for ent in entries.values():
        ent["files"] = sorted(ent["files"])
        ent["reference_count"] = len(ent["references"])
    return dict(sorted(entries.items()))


def reference_counts(needles):
    counts = {n: 0 for n in needles}
    files = {n: set() for n in needles}
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            path = Path(dirpath) / fn
            if path.suffix.lower() not in CODE_EXTS:
                continue
            rel = path.relative_to(ROOT).as_posix()
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            for n in needles:
                c = text.count(n)
                if c:
                    counts[n] += c
                    files[n].add(rel)
    return {n: {"count": counts[n], "files": sorted(files[n])[:30]} for n in sorted(counts)}


def main():
    pipeline = ROOT / "obfuscator" / "core" / "pipeline.py"
    native = ROOT / "scripts" / "build.py"
    inventory = {
        "root": str(ROOT),
        "generated_by": "re-bench/tools/inventory_live.py",
        "cli": {
            "obfuscator.core.pipeline": parse_argparse(pipeline),
            "scripts.build": parse_argparse(native),
        },
        "unified_specs": {
            "web3": parse_dict_assignment(pipeline, "_WEB3_SPEC_FIELDS"),
            "licence": parse_dict_assignment(pipeline, "_LICENCE_SPEC_FIELDS"),
            "access": parse_dict_assignment(pipeline, "_ACCESS_SPEC_FIELDS"),
            "loader_transforms": parse_dict_assignment(pipeline, "_LOADER_TX_FIELDS"),
            "access_defaults": parse_dict_assignment(pipeline, "_ACCESS_DEFAULTS"),
        },
        "environment": scan_env(),
    }
    # Textual usage counts for env names (including docs/config). This is not proof of execution;
    # it is a reachability triage input.
    inventory["environment_reference_counts"] = reference_counts(list(inventory["environment"]))
    # LA-1190: the env matcher recognizes uppercase literal NIXON_/NX_ names
    # only.  Lowercase, mixed-case, dynamically concatenated, non-ASCII or
    # platform-specific variables are ABSENT from this inventory even when
    # production code reads them -- consumers must not treat absence here
    # as evidence a variable is unused.
    inventory["environment_coverage_limitations"] = (
        "uppercase literal NIXON_/NX_ names only; lowercase, mixed-case, "
        "dynamically concatenated, non-ASCII, and platform-specific "
        "environment variables are invisible to this inventory")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(inventory, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps({
        "out": str(OUT),
        "pipeline_flags": len(inventory["cli"]["obfuscator.core.pipeline"]),
        "native_flags": len(inventory["cli"]["scripts.build"]),
        "env_names": len(inventory["environment"]),
    }, indent=2))

if __name__ == "__main__":
    main()
