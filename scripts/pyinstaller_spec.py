"""pyinstaller_spec.py — best-effort PyInstaller .spec generation.

collect_hidden_imports(source): AST import scan (Import + ImportFrom,
top-level package only), stdlib-filtered via sys.stdlib_module_names when
available else a small hardcoded set.

generate_spec(...): renders a valid one-file .spec text.
"""

from __future__ import annotations

import ast as _ast
import sys as _sys

# Fallback stdlib set used only when sys.stdlib_module_names is unavailable
# (Python < 3.10). Kept intentionally small.
_FALLBACK_STDLIB = frozenset(
    {
        "os", "sys", "re", "json", "ast", "io", "math", "time", "base64",
        "hashlib", "zlib", "struct", "argparse", "subprocess", "tempfile",
        "shutil", "platform", "threading", "multiprocessing", "collections",
        "itertools", "functools", "typing", "pathlib", "logging", "unittest",
        "http", "urllib", "email", "xml", "csv", "sqlite3", "inspect",
        "importlib", "pkgutil", "traceback", "warnings", "contextlib",
        "dataclasses", "enum", "abc", "copy", "pickle", "marshal", "ctypes",
        "socket", "ssl", "select", "signal", "atexit", "gc", "dis",
        "tokenize", "codecs", "string", "random", "secrets", "uuid",
        "datetime", "calendar", "locale", "gettext", "bz2", "lzma",
        "zipfile", "tarfile", "gzip", "builtins",
    }
)


def _stdlib_names() -> frozenset:
    names = getattr(_sys, "stdlib_module_names", None)
    if names:
        return frozenset(names)
    return _FALLBACK_STDLIB


class HiddenImportScanError(ValueError):
    """Hidden-import scan cannot honestly certify completeness.

    Attributes carry the partial evidence so a caller that explicitly
    chooses best-effort degradation can use it; silently returning it as a
    complete answer is not allowed (LA-783).
    """

    def __init__(self, message, partial_imports=None, unresolved_dynamic=None):
        super().__init__(message)
        self.partial_imports = list(partial_imports or [])
        self.unresolved_dynamic = list(unresolved_dynamic or [])


def collect_hidden_imports(source: str) -> list[str]:
    """Scan *source* for imports; return sorted third-party top-level names.

    Covers static imports plus literal ``__import__("pkg")`` and
    ``importlib.import_module("pkg")`` calls.  Malformed source and
    non-literal/runtime-selected dynamic imports raise
    HiddenImportScanError: the scan cannot certify completeness, so absence
    of imports must never be fabricated.  Runtime plugin systems using other
    indirection remain outside static evidence and are an honest boundary.
    """
    try:
        tree = _ast.parse(source)
    except SyntaxError as exc:
        raise HiddenImportScanError(
            "cannot scan malformed Python source for hidden imports: %s"
            % exc) from exc
    stdlib = _stdlib_names()
    found: set[str] = set()
    unresolved_dynamic: list[str] = []

    def add_module(module_name):
        top = (module_name or "").split(".")[0].strip()
        if top:
            found.add(top)

    for node in _ast.walk(tree):
        if isinstance(node, _ast.Import):
            for alias in node.names:
                add_module(alias.name)
        elif isinstance(node, _ast.ImportFrom):
            if node.level:  # relative import — local package, skip
                continue
            if node.module:
                add_module(node.module)
        elif isinstance(node, _ast.Call) and node.args:
            dynamic = False
            if isinstance(node.func, _ast.Name) and node.func.id == "__import__":
                dynamic = True
            elif isinstance(node.func, _ast.Attribute) and node.func.attr == "import_module":
                dynamic = True
            if dynamic:
                first = node.args[0]
                if isinstance(first, _ast.Constant) and isinstance(first.value, str):
                    add_module(first.value)
                else:
                    unresolved_dynamic.append(
                        "line %s: non-literal dynamic import"
                        % getattr(node, "lineno", "?"))
    result = sorted(n for n in found if n and n not in stdlib)
    if unresolved_dynamic:
        raise HiddenImportScanError(
            "hidden-import scan incomplete: runtime-selected dynamic import(s): %s"
            % "; ".join(unresolved_dynamic),
            partial_imports=result,
            unresolved_dynamic=unresolved_dynamic,
        )
    return result


def generate_spec(
    name: str,
    entry: str,
    hiddenimports: list[str] | None = None,
    datas: list[tuple[str, str]] | None = None,
    onefile: bool = True,
) -> str:
    """Render a valid PyInstaller .spec text (best-effort)."""
    his = list(hiddenimports or [])
    ds = list(datas or [])
    hi_repr = "[" + ", ".join(repr(h) for h in his) + "]"
    datas_repr = "[" + ", ".join(f"({s!r}, {d!r})" for s, d in ds) + "]"
    exe_kwargs = "console=True"
    lines = [
        "# -*- mode: python ; coding: utf-8 -*-",
        f"# Auto-generated PyInstaller spec for {name} (best-effort).",
        "",
        "block_cipher = None",
        "",
        "a = Analysis(",
        f"    [{entry!r}],",
        "    pathex=[],",
        "    binaries=[],",
        f"    datas={datas_repr},",
        f"    hiddenimports={hi_repr},",
        "    hookspath=[],",
        "    runtime_hooks=[],",
        "    excludes=[],",
        "    cipher=block_cipher,",
        "    noarchive=False,",
        ")",
        "",
        "pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)",
        "",
    ]
    if onefile:
        lines += [
            f"exe = EXE(pyz, a.scripts, a.binaries, a.zipfiles, a.datas, name={name!r}, {exe_kwargs})",
            "",
        ]
    else:
        lines += [
            f"exe = EXE(pyz, a.scripts, name={name!r}, {exe_kwargs})",
            f"coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, name={name!r})",
            "",
        ]
    return "\n".join(lines)
