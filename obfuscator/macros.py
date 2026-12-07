"""User macros + trial parsing (Phase-4 policy/product).

Build-time macros (expanded by :func:`apply_macros` without executing):
  - ``IS_OBFUSCATED`` -> ``True``
  - ``GET_HWID()`` -> string literal of ``hwid``

Runtime macros (left for runtime; implemented by :func:`emit_runtime_helpers`):
  - ``SELF_DELETE()``, ``SECURE_DELETE(...)``, ``CRASH()``,
    ``DETECT_FILE_TYPE(path)``
"""

import ast
import os as _os
import re
import sys as _sys

MACROS = {
    "IS_OBFUSCATED",
    "GET_HWID",
    "SELF_DELETE",
    "SECURE_DELETE",
    "SELF_CORRUPT",
    "SELF_CORRUPT_DETACHED",
    "CRASH",
    "DETECT_FILE_TYPE",
    "__all__",
}

_MACRO_NAMES = MACROS - {"__all__"}


def collect_macros(source: str) -> set[str]:
    """AST scan returning which macros appear as Names/Calls/comparisons.

    Never executes anything.
    """
    found: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and node.id in _MACRO_NAMES:
            found.add(node.id)
        # NOTE: dotted forms (module.GET_HWID) are deliberately NOT
        # collected: apply_macros only expands bare GET_HWID() (its regex
        # excludes dotted prefixes), so collecting them would promise an
        # expansion that never happens. Both sides match on bare forms.
    return found


def _replace_is_obfuscated_tokens(source: str) -> str:
    """Replace bare ``IS_OBFUSCATED`` Name reads with True.

    Line audit LA-127: the former token-level rewrite replaced every NAME
    token with that text, including attribute accesses
    (``obj.IS_OBFUSCATED``), function definitions, and user assignments —
    corrupting valid payload source. AST positions restrict the splice to
    bare Load-context Name nodes, exactly like the GET_HWID expansion
    below: attribute text lives in Attribute nodes, definitions are not
    Name nodes, and user-owned store targets carry Store context.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    spans = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Name)
                and node.id == "IS_OBFUSCATED"
                and isinstance(node.ctx, ast.Load)
                and node.end_lineno is not None
                and node.end_col_offset is not None):
            spans.append((node.lineno, node.col_offset,
                          node.end_lineno, node.end_col_offset))
    if not spans:
        return source
    data = source.encode("utf-8")
    lines = data.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def _pos(line_no, col):
        return starts[line_no - 1] + col

    for start_line, start_col, end_line, end_col in sorted(spans, reverse=True):
        data = (data[:_pos(start_line, start_col)] + b"True"
                + data[_pos(end_line, end_col):])
    return data.decode("utf-8")


_GET_HWID_RE = re.compile(r"(?<![A-Za-z0-9_.])GET_HWID\s*\(\s*\)")


def _replace_get_hwid_calls(source: str, hwid: str) -> str:
    """Replace real ``GET_HWID()`` Call nodes, never text inside strings.

    The former regex rewrite could not distinguish a macro call from the same
    characters inside a string literal or comment, so it corrupted payload
    data while expanding macros.  AST positions are byte offsets, so perform
    the splice on the UTF-8 byte stream and decode afterwards.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return source
    spans = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "GET_HWID"
                and not node.args and not node.keywords
                and node.end_lineno is not None
                and node.end_col_offset is not None):
            spans.append((node.lineno, node.col_offset,
                          node.end_lineno, node.end_col_offset))
    if not spans:
        return source
    data = source.encode("utf-8")
    lines = data.splitlines(keepends=True)
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line))

    def _pos(line_no, col):
        return starts[line_no - 1] + col

    replacement = repr(hwid).encode("utf-8")
    for start_line, start_col, end_line, end_col in sorted(spans, reverse=True):
        data = (data[:_pos(start_line, start_col)] + replacement
                + data[_pos(end_line, end_col):])
    return data.decode("utf-8")


def apply_macros(source: str, *, hwid: str = "", trial: str = "") -> str:
    """String-level transform for build-time macros.

    - bare ``IS_OBFUSCATED`` Name -> ``True``
    - ``GET_HWID()`` call -> string literal of ``hwid``
    - other macros (SELF_DELETE, SECURE_DELETE, SELF_CORRUPT,
      SELF_CORRUPT_DETACHED, CRASH, DETECT_FILE_TYPE) are runtime-only
      and left untouched.

    ``trial`` is accepted for API symmetry but does not rewrite source
    (trial enforcement is a runtime concern).
    """
    _ = trial  # reserved; runtime-enforced, no source rewrite.
    try:
        ast.parse(source)
    except SyntaxError:
        return source
    out = _replace_is_obfuscated_tokens(source)
    out = _replace_get_hwid_calls(out, hwid)
    return out


_UNIT_SECONDS = {
    "s": 1,
    "sec": 1,
    "secs": 1,
    "second": 1,
    "seconds": 1,
    "m": 60,
    "min": 60,
    "mins": 60,
    "minute": 60,
    "minutes": 60,
    "h": 3600,
    "hr": 3600,
    "hrs": 3600,
    "hour": 3600,
    "hours": 3600,
    "d": 86400,
    "day": 86400,
    "days": 86400,
    "w": 7 * 86400,
    "week": 7 * 86400,
    "weeks": 7 * 86400,
    "mo": 30 * 86400,
    "month": 30 * 86400,
    "months": 30 * 86400,
}

_TRIAL_RE = re.compile(r"(\d+)\s*([A-Za-z]+)")


def parse_trial(spec: str | None) -> int | None:
    """Parse '1s/1m/1h/1d/1w/1mo' combos into total seconds.

    Examples: '90s', '1w2d', '1mo1hr'. Returns None for ''/None.
    Raises ValueError on garbage.

    Note: 'm' = minute (not month); month is 'mo'.
    """
    if spec is None:
        return None
    if not isinstance(spec, str):
        raise ValueError(f"bad trial spec: {spec!r}")
    s = spec.strip().lower().replace(" ", "")
    if s == "":
        return None
    matches = _TRIAL_RE.findall(s)
    if not matches:
        raise ValueError(f"bad trial spec: {spec!r}")
    # Ensure the whole string is consumed by number+unit pairs.
    consumed = "".join(n + u for n, u in matches)
    if consumed != s:
        raise ValueError(f"bad trial spec: {spec!r}")
    total = 0
    for num, unit in matches:
        if unit not in _UNIT_SECONDS:
            raise ValueError(f"bad trial unit {unit!r} in {spec!r}")
        total += int(num) * _UNIT_SECONDS[unit]
    if total <= 0:
        raise ValueError(f"bad trial spec: {spec!r}")
    return total


def SELF_DELETE():
    """Best-effort unlink of sys.argv[0]. Returns True on success."""
    try:
        _p = _sys.argv[0] if _sys.argv else None
        if not _p:
            return False
        _os.unlink(_p)
        return True
    except Exception:
        return False


def SECURE_DELETE(path, passes=3):
    """Overwrite file with random/zero bytes then unlink. Returns True on success."""
    import secrets as _secrets
    try:
        _passes = int(passes) if passes is not None else 3
    except Exception:
        _passes = 3
    if _passes < 1:
        _passes = 1
    try:
        _size = _os.path.getsize(path)
    except Exception:
        return False
    try:
        with open(path, "r+b") as _f:
            for _i in range(_passes):
                _f.seek(0)
                _chunk = 65536
                _left = _size
                while _left > 0:
                    _n = _chunk if _left > _chunk else _left
                    if _i == _passes - 1:
                        _f.write(b"\x00" * _n)
                    else:
                        _f.write(_secrets.token_bytes(_n))
                    _left -= _n
                _f.flush()
                try:
                    _os.fsync(_f.fileno())
                except Exception:
                    pass
        _os.unlink(path)
        return True
    except Exception:
        try:
            _os.unlink(path)
            return True
        except Exception:
            return False


def SELF_CORRUPT(path=None, passes=1):
    """On-tamper self-corruption (V10 adopt, opt-in).

    Overwrites the artifact with SAME-LENGTH garbage (so size-based
    tripwires don't notice) then unlinks it. Runs synchronously when
    called; use :func:`SELF_CORRUPT_DETACHED` for the V10 detached-child
    pattern (wait-for-parent-exit, then corrupt) — required when the
    artifact is still running, since an open/mapped file cannot always
    be overwritten in place on all platforms.
    Defaults to sys.argv[0]; returns True on success.
    """
    import secrets as _sc
    try:
        _p = path or (_sys.argv[0] if _sys.argv else None)
        if not _p:
            return False
        _size = _os.path.getsize(_p)
    except Exception:
        return False
    try:
        with open(_p, "r+b") as _f:
            _f.seek(0)
            _left = _size
            while _left > 0:
                _n = 65536 if _left > 65536 else _left
                _f.write(_sc.token_bytes(_n))
                _left -= _n
            _f.flush()
            try:
                _os.fsync(_f.fileno())
            except Exception:
                pass
        _os.unlink(_p)
        return True
    except Exception:
        return False


def _self_corrupt_detached_child_code():
    # type: () -> str
    """Inline child script for :func:`SELF_CORRUPT_DETACHED`.

    Single source of truth: used at runtime AND embedded into the
    emitted ``emit_runtime_helpers`` stub.  Aliased stdlib names
    (``_c_os`` etc.) so the renamer never touches them.
    """
    return (
        "import os as _c_os,sys as _c_sys,time as _c_time,"
        "secrets as _c_secrets\n"
        "p=_c_sys.argv[1]\n"
        "ppid=int(_c_sys.argv[2])\n"
        "wait=_c_sys.argv[3]==\"1\"\n"
        "tmo=float(_c_sys.argv[4])\n"
        "t0=_c_time.time()\n"
        "if wait:\n"
        "    while _c_time.time()-t0<tmo:\n"
        "        try:\n"
        "            _c_os.kill(ppid,0)\n"
        "        except Exception:\n"
        "            break\n"
        "        _c_time.sleep(0.05)\n"
        "try:\n"
        "    n=_c_os.path.getsize(p)\n"
        "    f=open(p,\"r+b\")\n"
        "    left=n\n"
        "    while left>0:\n"
        "        k=65536 if left>65536 else left\n"
        "        f.write(_c_secrets.token_bytes(k))\n"
        "        left-=k\n"
        "    f.flush()\n"
        "    f.close()\n"
        "except Exception:\n"
        "    pass\n"
        "try:\n"
        "    _c_os.unlink(p)\n"
        "except Exception:\n"
        "    pass\n"
    )


def SELF_CORRUPT_DETACHED(path=None, wait_parent=True, timeout_s=30):
    """V10 detached-child self-corruption.

    Spawns a short-lived child (``sys.executable -c <inline>``) that waits
    for the parent PID to exit, then overwrites the artifact with
    same-length garbage and unlinks it.  Returns True if the child was
    spawned (corruption itself happens asynchronously after we exit —
    that is the point: the file is no longer mapped when overwritten).

    ``wait_parent=False`` corrupts immediately from the child (no wait).
    Never raises; best-effort on exotic platforms.
    """
    import subprocess as _sp
    import sys as _ss
    try:
        _p = path or (_sys.argv[0] if _ss.argv else None)
        if not _p:
            return False
        # A target that does not exist can never be corrupted: spawning a
        # child for it reported corruption success on a lie (LA-1359). The
        # pre-check keeps True meaning "corruption was initiated against a
        # target that exists".
        if not _os.path.exists(_p):
            return False
        _parent = str(_os.getpid())
        _code = _self_corrupt_detached_child_code()
        _sp.Popen([_ss.executable, "-c", _code, _p, _parent,
                   "1" if wait_parent else "0", str(float(timeout_s))],
                  stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
                  stdin=_sp.DEVNULL, start_new_session=True)
        return True
    except Exception:
        return False


def CRASH():
    """Terminate immediately.

    NOTE: intentionally NOT routed through the kill ladder (_nx_kill):
    CRASH is the explicit user-invoked macro (like an assert-fail), not
    a tamper-detection gate. No key wipe (the artifact is not
    compromised — the user asked to stop), exit code 1 (caller-visible
    failure, not silent 137 kill). Documented variance, covered by the
    ladder allowlist in tests/test_kill_ladder.py.
    """
    _os._exit(1)


def DETECT_FILE_TYPE(path):
    """Magic-byte classifier: binary_executable/python_script/shell_script/text_file/unknown."""
    try:
        with open(path, "rb") as _f:
            _head = _f.read(4096)
    except Exception:
        return "unknown"
    if _head[:4] == b"\x7fELF" or _head[:2] == b"MZ":
        return "binary_executable"
    # Mach-O / fat binary magics
    if _head[:4] in (b"\xfe\xed\xfa\xce", b"\xfe\xed\xfa\xcf", b"\xce\xfa\xed\xfe", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe"):
        return "binary_executable"
    _text = None
    try:
        _text = _head.decode("utf-8", errors="strict")
    except Exception:
        _text = None
    if _text is not None:
        _lines = _text.splitlines()
        _first = _lines[0] if _lines else ""
        if _first.startswith("#!"):
            _low = _first.lower()
            if "python" in _low:
                return "python_script"
            if "sh" in _low or "bash" in _low or "zsh" in _low:
                return "shell_script"
        # Extension-agnostic content sniffing
        _stripped = _text.lstrip()
        if _stripped.startswith("import ") or _stripped.startswith("from ") or "def " in _text or "print(" in _text:
            # Only claim python if it looks like code, else generic text
            try:
                compile(_text, "<detect>", "exec")
                return "python_script"
            except Exception:
                pass
        # printable ASCII/UTF-8 without NULs -> text
        if b"\x00" not in _head:
            return "text_file"
        return "unknown"
    if b"\x00" in _head:
        return "unknown"
    return "text_file"


def _stub_self_corrupt_detached():
    # type: () -> str
    """Runtime-stub copy of the detached-child spawner.

    Mirrors :func:`SELF_CORRUPT_DETACHED` but references only the stub's
    ``_os``/``_sys`` aliases, so it is emittable into artifacts.  The
    inline child script comes from :func:`_self_corrupt_detached_child_code`
    (single source of truth) via ``%r`` repr-embedding — no quoting
    hazards, and the renamer never sees inside the string.
    """
    return (
        "def SELF_CORRUPT_DETACHED(path=None, wait_parent=True, timeout_s=30):\n"
        "    import subprocess as _sp\n"
        "    import sys as _ss\n"
        "    try:\n"
        "        _p = path or (_sys.argv[0] if _ss.argv else None)\n"
        "        if not _p:\n"
        "            return False\n"
        "        if not _os.path.exists(_p):\n"
        "            return False\n"
        "        _parent = str(_os.getpid())\n"
        "        _sp.Popen([_ss.executable, \"-c\", _SELF_CORRUPT_DETACHED_CHILD,\n"
        "                   _p, _parent,\n"
        "                   \"1\" if wait_parent else \"0\", str(float(timeout_s))],\n"
        "                  stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,\n"
        "                  stdin=_sp.DEVNULL, start_new_session=True)\n"
        "        return True\n"
        "    except Exception:\n"
        "        return False\n"
    )


# NOTE: emit_runtime_helpers is defined IMMEDIATELY below, AFTER all macro
# functions, because it embeds their live source via inspect (single source
# of truth — new macros can never silently go missing from artifacts).


def emit_runtime_helpers() -> str:
    """Return Python source with runtime macro implementations. Must compile()."""
    return _emit_runtime_helpers_from_live()


# NOTE: _emit_runtime_helpers_from_live is defined AFTER all macro
# functions because it embeds their live source via inspect (single source
# of truth — new macros can never silently go missing from artifacts).


def _emit_runtime_helpers_from_live() -> str:
    import inspect as _inspect
    import textwrap as _textwrap
    import sys as _sys_mod
    _mod = _sys_mod.modules.get(__name__)
    child = _self_corrupt_detached_child_code()
    compile(child, "<nx_detached_child>", "exec")
    _parts = ["import os as _os", "import sys as _sys", ""]
    _parts.append("_SELF_CORRUPT_DETACHED_CHILD = %r"
                  % (child,))
    _parts.append("")
    for _fn_name in ("SELF_DELETE", "SECURE_DELETE", "SELF_CORRUPT",
                     "DETECT_FILE_TYPE", "CRASH"):
        _fn = getattr(_mod, _fn_name)
        _parts.append(_textwrap.dedent(_inspect.getsource(_fn)).rstrip())
        _parts.append("")
    _parts.append(_stub_self_corrupt_detached().rstrip())
    _parts.append("")
    stub = "\n".join(_parts)
    compile(stub, "<nx_macro_helpers>", "exec")
    return stub
