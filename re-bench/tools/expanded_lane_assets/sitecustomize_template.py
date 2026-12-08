"""sitecustomize_template.py -- import-machinery interposition template for the
python-import-hooks lane.

Install method (attacker-controlled launch environment only):
    mkdir -p hookenv && cp sitecustomize_template.py hookenv/sitecustomize.py
    PYTHONPATH=$PWD/hookenv timeout 120 python3 artifact.py

sitecustomize is imported automatically by `site` at interpreter startup, so
this code runs before artifact.py's loader logic inside the same interpreter.
It installs:
  * a meta-path finder recording every import name (import_log.txt),
  * a PEP 578 sys.addaudithook listener capturing 'compile'/'exec' events,
  * a marshal.loads wrapper recording marshalled code-object sizes,
  * an exec/compile wrapper recording source sizes (never contents -- keep the
    log small; write hashes only if you need content evidence).

Extend the hooks to dump captured code objects if the lane objective requires
it. All writes go to the current directory only.
"""
import hashlib
import importlib.abc
import marshal
import os
import sys

_LOG = os.path.join(os.getcwd(), "import_hooks.log")


def _note(text):
    try:
        with open(_LOG, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
    except Exception:
        pass


class _RecordingFinder(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        _note("import: %s path=%s" % (fullname, path))
        return None  # never claim; observation only


sys.meta_path.insert(0, _RecordingFinder())

try:
    _audit_seen = {"n": 0}

    def _audit_hook(event, args):
        _audit_seen["n"] += 1
        if event in ("compile", "exec", "marshal.loads", "import") or "code" in event:
            sizes = []
            for a in args:
                sizes.append(len(a) if isinstance(a, (bytes, bytearray, str)) else type(a).__name__)
            _note("audit: %s args=%s" % (event, sizes))

    sys.addaudithook(_audit_hook)
except Exception as exc:  # interpreter may not support audit hooks
    _note("audit-hook-unavailable: %r" % exc)

_orig_marshal_loads = marshal.loads


def _marshal_loads(data, *a, **kw):
    _note("marshal.loads: %d bytes sha256=%s" % (len(data), hashlib.sha256(data).hexdigest()[:16]))
    return _orig_marshal_loads(data, *a, **kw)


marshal.loads = _marshal_loads

import builtins as _b

_orig_exec = _b.exec
_orig_compile = _b.compile


def _exec(code, *a, **kw):
    size = len(code) if isinstance(code, (bytes, bytearray, str)) else "codeobject"
    _note("builtins.exec: %s" % (size,))
    return _orig_exec(code, *a, **kw)


def _compile(src, *a, **kw):
    size = len(src) if isinstance(src, (bytes, bytearray, str)) else "ast"
    _note("builtins.compile: %s" % (size,))
    return _orig_compile(src, *a, **kw)


_b.exec = _exec
_b.compile = _compile
_note("sitecustomize interposition installed")
