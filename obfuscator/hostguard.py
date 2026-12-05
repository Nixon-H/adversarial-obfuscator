"""Bind-once host dict + HMAC builtin check + isolated exec (Phase-4).

:func:`emit_hostguard_snippet` returns a self-contained Python source string
implementing ``bind_host`` / ``check_host`` / ``verify_builtin`` /
``isolated_exec``. The snippet must compile().
"""


def emit_hostguard_snippet() -> str:
    src = '''import sys as _sys
import hashlib as _hashlib
import builtins as _builtins

# The loader calls _NX_HOSTGUARD(code, ns) when it is set, and runs a
# plain exec() when it is not.  Publishing a CALLABLE (rather than a
# flag) keeps the loader's template free of hostguard-specific names.
def _nx_hostguard_exec(code_obj, ns):
    """Bind once, then VERIFY the host on every subsequent exec.

    Line audit LA-128: the original path bound immediately before exec
    and never compared — whatever namespace existed at that moment became
    the accepted baseline, and a later rebind silently overwrote it.
    First-use binding is trust-on-first-use by necessity (the snippet
    cannot see the namespace before it is handed over), but every exec
    after the first now verifies the baseline entries: tampering during
    the first payload's execution is detected at the second exec, and
    rebinding fails closed inside bind_host itself.
    """
    bind_host(ns)
    check_host(ns)
    for _bn in ("exec", "eval", "compile"):
        if not verify_builtin(_bn):
            raise RuntimeError("builtin %s patched" % _bn)
    exec(code_obj, ns)
    return ns

_NX_HOSTGUARD = _nx_hostguard_exec

_NX_HOST = None

try:
    _NX_BUILTINS_MOD = _builtins
    _NX_BUILTINS_DICT = dict(vars(_builtins))
except Exception:
    try:
        _NX_BUILTINS_DICT = dict(_builtins.__dict__)
    except Exception:
        _NX_BUILTINS_DICT = {}


# 2026-12 assurance round, external-review hardening: the digest covered
# key NAMES only, so reassigning a value in place left it byte-identical.
# Value identity is now mixed in: rebinding a name to a different object
# trips check_host within the same process. Cost-raising inside the
# documented in-process limitation, not a trust boundary.
def _nx_digest_ns(ns):
    try:
        _keys = sorted(ns.keys())
    except Exception:
        _keys = sorted((str(_k) for _k in ns.keys()))
    _h = _hashlib.sha256()
    for _k in _keys:
        _h.update(str(_k).encode("utf-8", errors="ignore"))
        try:
            _h.update(str(id(ns.get(_k))).encode("ascii"))
        except Exception:
            _h.update(b"?")
        _h.update(b"\\x00")
    return _h.hexdigest()


def bind_host(ns):
    """Bind the host namespace ONCE: store id(ns) + baseline entries.

    Line audit LA-128: the original contract let any later caller rebind
    and overwrite the baseline, so payload code running inside the first
    exec could reset detection by calling bind_host again. Binding is
    now one-shot: a second bind of the same object is a no-op returning
    the existing baseline, and a rebinding attempt against a different
    object — or after the baseline exists — fails closed.

    The baseline records the entries present AT BIND TIME. Later key
    ADDITIONS are legitimate (exec'ing a module populates the namespace
    with its definitions); what must not change is what was already
    there. That distinction is exactly what makes check_host usable in
    the primary loader path.
    """
    global _NX_HOST
    if _NX_HOST is not None:
        if ns is _NX_HOST.get("ns"):
            return _NX_HOST
        raise RuntimeError("host already bound")
    # Strong-reference identity: an id() integer can be REUSED by a new
    # object after the original is garbage-collected, so identity must be
    # the object itself, not its transient address.
    _NX_HOST = {"ns": ns, "digest": _nx_digest_ns(ns),
                "keys": set(ns.keys())}
    return _NX_HOST


def check_host(ns):
    """Verify SAME object identity AND baseline-entry integrity.

    Every key present at bind time must still exist with the same value
    identity. Keys added after binding (payload module definitions) do
    not trip the check — they were never part of the trusted baseline.
    """
    if _NX_HOST is None:
        raise RuntimeError("host not bound")
    if ns is not _NX_HOST.get("ns"):
        raise RuntimeError("host identity mismatch")
    for _k in _NX_HOST.get("keys", set()):
        if _k not in ns:
            raise RuntimeError("host namespace tampered")
    _baseline = {_k: ns[_k] for _k in _NX_HOST.get("keys", set()) if _k in ns}
    if _nx_digest_ns(_baseline) != _NX_HOST.get("digest"):
        raise RuntimeError("host namespace tampered")
    return True


def verify_builtin(name, ref=None):
    """Compare builtins.__dict__[name] against ref or import-time snapshot.

    Returns True/False (never raises on missing names).
    """
    try:
        _cur = _builtins.__dict__.get(name) if hasattr(_builtins, "__dict__") else vars(_builtins).get(name)
    except Exception:
        return False
    if ref is not None:
        try:
            return _cur is ref
        except Exception:
            return False
    try:
        _orig = _NX_BUILTINS_DICT.get(name, None)
    except Exception:
        return False
    if name not in _NX_BUILTINS_DICT:
        return False
    try:
        return _cur is _orig
    except Exception:
        return False


def isolated_exec(code_obj, ns, expected_hash=None):
    """Verify host, verify builtins, verify hash, then exec.

    - check_host(ns) must pass
    - builtins exec/eval/compile must be unpatched (verify_builtin)
    - if expected_hash is not None: sha256 of the compiled bytecode
      (marshal of code_obj when possible, else repr) must match.
    Returns the namespace after exec.
    """
    check_host(ns)
    for _bn in ("exec", "eval", "compile"):
        if not verify_builtin(_bn):
            raise RuntimeError("builtin %s patched" % _bn)
    if expected_hash is not None:
        try:
            import marshal as _marshal
            _raw = _marshal.dumps(code_obj)
        except Exception:
            try:
                _raw = repr(code_obj).encode("utf-8", errors="ignore")
            except Exception:
                _raw = b""
        _got = _hashlib.sha256(_raw).hexdigest()
        if _got != expected_hash:
            raise RuntimeError("code hash mismatch")
    exec(code_obj, ns)
    return ns


def host_hash(code_obj):
    """Helper: compute the expected_hash value isolated_exec expects."""
    try:
        import marshal as _marshal
        _raw = _marshal.dumps(code_obj)
    except Exception:
        _raw = repr(code_obj).encode("utf-8", errors="ignore")
    return _hashlib.sha256(_raw).hexdigest()
'''
    compile(src, "<nx_hostguard>", "exec")
    return src
