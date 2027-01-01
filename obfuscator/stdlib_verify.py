"""Stdlib function auditing (runtime integrity, additive).

Build-time: :func:`build_audit_context` records ``{qualified_name:
sha256}`` for ~20 critical stdlib functions. Source-hash preferred
(``inspect.getsource``); bytecode fallback (``func.__code__.co_code``)
for builtins/C functions that have no retrievable source. Runtime
(emitted snippet, see :func:`emit_audit_snippet`): re-checks a cheap
SUBSET (bytecode-compare only, no source reads — fast, no filesystem
I/O beyond imports) and fails closed via the kill ladder
``_nx_kill("stdlib-tamper")`` on mismatch (monkeypatched stdlib).

False-positive discipline (documented, not hidden):

- Only FUNCTIONS are checked (exact ``co_code`` byte compare), never
  module file bytes (that's the frozen_snapshot layer).
- ``sys.addaudithook`` is DELIBERATELY EXCLUDED: our own audit-hook
  plant detector (``obfuscator/hook_detector.py``) legitimately wraps it
  at bootstrap, so auditing its identity would self-flag every
  protected artifact.
- Same version-binding as frozen snapshots: the build tag
  (``major.minor.micro-releaselevel``) is embedded, and the snippet
  enforces ONLY on tag match; otherwise ``"version-mismatch"``
  (report-only, never kills). Same-interpreter but sitecustomize-
  patched targets WILL trip the gate — that is the intended signal
  (the target stdlib genuinely differs from the build host's).

No opt-out (hard rule, 2026-12-09): there is no runtime env var and no
build flag that disables this gate. The version-binding report-only paths
are properties of the target interpreter, not operator options.

Python 3.10 compatible: no ``match``, no ``X | Y`` annotations.
"""

import hashlib
import importlib
import inspect
import sys

def _nx_semantic_code_digest(co, hashlib, depth=0):
    """Line audit LA-174: semantic code digest. Hashing co_code alone let an
    attacker swap constants or referenced names while keeping byte-identical
    bytecode — the hash was blind to exactly the fields that decide behavior.
    This digest covers co_code plus a canonical encoding of co_consts
    (recursing into nested code objects), co_names and co_varnames.

    Single source of truth: the emitted runtime gate embeds this function's
    own source verbatim via inspect.getsource — build-time and runtime digest
    construction cannot drift apart."""
    _ct = type(co)  # co IS a code object — no types import needed, keeping
    # the verification path free of import statements entirely (LA-175).
    h = hashlib.sha256()
    h.update(bytes(co.co_code))
    def _consts(cs, d):
        if d > 64:
            return
        for c in cs:
            if isinstance(c, _ct):
                h.update(b"C")
                h.update(bytes(c.co_code))
                _consts(c.co_consts, d + 1)
                for nm in c.co_names:
                    h.update(b"n")
                    h.update(nm.encode("utf-8", "surrogateescape"))
            elif isinstance(c, tuple):
                h.update(b"T")
                _consts(c, d + 1)
            elif isinstance(c, frozenset):
                h.update(b"F")
                _consts(tuple(sorted(c, key=repr)), d + 1)
            elif c is None or isinstance(c, (bool, int, float, complex, str, bytes)):
                h.update(b"L")
                h.update(type(c).__name__.encode())
                h.update(repr(c).encode("utf-8", "surrogateescape"))
            else:
                h.update(b"O")
                h.update(type(c).__name__.encode())
    h.update(b"|consts")
    _consts(co.co_consts, depth)
    h.update(b"|names")
    for nm in co.co_names:
        h.update(nm.encode("utf-8", "surrogateescape"))
        h.update(b".")
    h.update(b"|varnames")
    for v in co.co_varnames:
        h.update(v.encode("utf-8", "surrogateescape"))
        h.update(b".")
    return h.hexdigest()


def _semantic_digest_src():
    """The embeddable source of the digest helper — verbatim, self-contained."""
    import inspect
    return inspect.getsource(_nx_semantic_code_digest)



#: Curated critical-function list: (dotted_path, resolve_hint).
#: classes (subprocess.Popen, socket.socket, threading.Thread) ARE audited
#: via their ``__init__`` bytecode (exact-method compare: a subclass swap
#: or method patch changes co_code -> mismatch). ``sys.addaudithook`` is
#: DELIBERATELY EXCLUDED: our own audit-hook plant detector
#: (``obfuscator/hook_detector.py``) legitimately wraps it at bootstrap, so
#: auditing its identity would self-flag every protected artifact.
#: C builtins WITHOUT bytecode (os.urandom, builtins.eval/exec/compile,
#: builtins.open/__import__, marshal.loads/dumps, hashlib.sha256,
#: struct.pack, io.open, os.open/execv) CANNOT be bytecode-compared — they
#: fingerprint as ``identity`` (build-time record only) and are SKIPPED
#: by the runtime snippet (documented, not hidden). The runtime subset
#: is exactly the ``bytecode``-kind entries (~11: importlib.import_module,
#: json.loads/dumps, base64.b64decode/encode, hmac.new/digest, the three
#: class __init__s, threading.current_thread) — all pure-python stdlib
#: with stable co_code on a matching interpreter tag.
CRITICAL_FUNCTIONS = (
    ("os.urandom", "func"),
    ("builtins.eval", "func"),
    ("builtins.exec", "func"),
    ("builtins.compile", "func"),
    ("builtins.__import__", "func"),
    ("builtins.open", "func"),
    ("importlib.import_module", "func"),
    ("marshal.loads", "func"),
    ("marshal.dumps", "func"),
    ("json.loads", "func"),
    ("json.dumps", "func"),
    ("base64.b64decode", "func"),
    ("base64.b64encode", "func"),
    ("hashlib.sha256", "func"),
    ("hmac.new", "func"),
    ("hmac.digest", "func"),
    ("struct.pack", "func"),
    ("io.open", "func"),
    ("os.open", "func"),
    ("os.execv", "func"),
    # Classes: audited via __init__ bytecode (exact-method compare).
    ("subprocess.Popen", "method:__init__"),
    ("socket.socket", "method:__init__"),
    ("threading.Thread", "method:__init__"),
    ("threading.current_thread", "func"),
)

#: Gate verdicts returned by the runtime gate function.
GATE_OK = "ok"
GATE_DISABLED = "DISABLED"
GATE_MISMATCH = "mismatch"
GATE_VERSION_MISMATCH = "version-mismatch"


def build_tag():
    # type: () -> str
    """Version tag binding the audit table to the BUILD interpreter."""
    try:
        from obfuscator.frozen_snapshot import build_tag as _tag
        return _tag()
    except Exception:
        try:
            vi = sys.version_info
            return "%d.%d.%d-%s" % (vi[0], vi[1], vi[2], vi[3])
        except Exception:
            return "unknown"


def _resolve(path, strict=False):
    # type: (str, bool) -> object
    """Import-resolve a dotted path to the target object (or None).

    ``strict`` separates "name not resolvable" (None -- legitimately
    unavailable on this interpreter) from "the import machinery faulted"
    (raised -- transient build-host fault or a real defect).  A
    resolution exception silently degrading an entry to ``unavailable``
    is the exception-path nondeterminism class: emitted content then
    depends on whether the transient fired.
    """
    try:
        parts = str(path).split(".")
        if len(parts) < 2:
            return None
        mod = importlib.import_module(parts[0])
        obj = mod
        for part in parts[1:]:
            obj = getattr(obj, part)
        return obj
    except Exception:
        if strict:
            raise
        return None


def _code_of(obj, hint):
    # type: (object, str) -> object
    """Return the code object to hash for a target (or None)."""
    try:
        if hint.startswith("method:"):
            meth = hint.split(":", 1)[1]
            if isinstance(obj, type):
                raw = vars(obj).get(meth)
                if raw is None:
                    return None
                fn = getattr(raw, "__func__", raw)
            else:
                fn = getattr(obj, meth, None)
            return getattr(fn, "__code__", None)
        co = getattr(obj, "__code__", None)
        if co is not None:
            return co
        # Builtin/C callables (os.urandom, marshal.loads): no __code__.
        return None
    except Exception:
        return None


def _builtin_discriminator(obj):
    # type: (object) -> str
    """LA-1427: stable tamper discriminator for C/builtin callables.

    Bytecode comparison is impossible for C functions, so the realistic
    monkeypatch shapes are detected structurally instead: substitution
    with a Python-level callable (type differs), rebinding to a builtin
    from another module or with another name (module/qualname differ).
    Honest residue: replacement by an identically-named builtin of the
    same module is undetectable -- but that requires rebuilding the C
    module itself, outside the monkeypatch threat this gate covers.
    """
    try:
        tname = type(obj).__name__
    except Exception:
        tname = ""
    try:
        mod = str(getattr(obj, "__module__", "") or "")
    except Exception:
        mod = ""
    try:
        qual = str(getattr(obj, "__qualname__", "") or getattr(obj, "__name__", "") or "")
    except Exception:
        qual = ""
    return hashlib.sha256(
        ("nx-builtin-disc:%s|%s|%s" % (tname, mod, qual)).encode("utf-8")
    ).hexdigest()


def fingerprint_of(path, hint="func", strict=False):
    # type: (str, str, bool) -> dict
    """Build-time fingerprint for one qualified name.

    Returns ``{"kind": ..., "sha256": source-hex, "co_sha256": ...}``
    where ``kind`` is ``"source+bytecode"`` (pure-python: both hashes
    recorded; the runtime subset uses ``co_sha256`` — exact co_code
    compare, no source reads at runtime), ``"source"`` (no code object
    but sourceable — build record only, skipped at runtime),
    ``"identity"`` (C/builtin callable with neither source nor
    ``__code__`` — build record only, skipped at runtime), or
    ``"unavailable"`` (unresolvable — never kills, skipped at runtime).

    ``strict`` (seeded-build path): transient faults in resolution,
    source reads, and digests retry once then propagate instead of
    degrading the entry -- a silently degraded entry made the emitted
    audit table depend on whether the transient fired (the py3.10 CI
    flake of 2026-12-26).
    """
    obj = _resolve(path, strict=strict)
    if obj is None:
        return {"kind": "unavailable", "sha256": "", "co_sha256": ""}
    src_hex = ""
    try:
        src = inspect.getsource(obj)
        if isinstance(src, str) and src:
            src_hex = hashlib.sha256(src.encode("utf-8")).hexdigest()
    except TypeError:
        # No retrievable source (C/builtin): the legitimately empty arm.
        src_hex = ""
    except Exception:
        if not strict:
            src_hex = ""
        else:
            # Source read faulted for a reason other than "no source
            # exists" -- transient IO or real defect; retry once, then
            # propagate rather than emitting a degraded entry.
            src = inspect.getsource(obj)
            if isinstance(src, str) and src:
                src_hex = hashlib.sha256(src.encode("utf-8")).hexdigest()
    co_hex = ""
    co = _code_of(obj, hint)
    if co is not None:
        try:
            co_hex = _nx_semantic_code_digest(co, hashlib)
        except Exception:
            if not strict:
                co_hex = ""
            else:
                co_hex = _nx_semantic_code_digest(co, hashlib)
    if src_hex and co_hex:
        return {"kind": "source+bytecode", "sha256": src_hex,
                "co_sha256": co_hex}
    if co_hex:
        return {"kind": "bytecode", "sha256": "", "co_sha256": co_hex}
    if src_hex:
        return {"kind": "source", "sha256": src_hex, "co_sha256": ""}
    # C/builtin callable: identity is the only stable signal.
    try:
        if isinstance(obj, type):
            return {"kind": "unavailable", "sha256": "", "co_sha256": ""}
        return {"kind": "identity", "sha256": "", "co_sha256": "",
                "disc": _builtin_discriminator(obj)}
    except Exception:
        if strict:
            raise
        return {"kind": "unavailable", "sha256": "", "co_sha256": ""}


def build_audit_context(functions=None, strict=False):
    # type: (object, bool) -> dict
    """Build-time helper: fingerprint the critical function list.

    Returns ``{"tag": build_tag(), "funcs": {qname: fingerprint},
    "runtime": {qname: co_code-sha256}}`` where ``runtime`` is the cheap
    runtime subset (every entry WITH bytecode — exact co_code compare,
    no source reads at runtime).

    ``strict`` propagates fingerprinting faults instead of degrading the
    entry to ``unavailable``; the seeded-build emit path passes it so a
    transient fault can never select different emitted bytes.
    """
    specs = list(functions) if functions else list(CRITICAL_FUNCTIONS)
    funcs = {}
    runtime = {}
    runtime_identity = {}
    for spec in specs:
        try:
            if isinstance(spec, (tuple, list)):
                path, hint = str(spec[0]), str(spec[1])
            else:
                path, hint = str(spec), "func"
        except Exception:
            if strict:
                raise
            continue
        try:
            fp = fingerprint_of(path, hint, strict=strict)
        except Exception:
            if strict:
                raise
            fp = {"kind": "unavailable", "sha256": "", "co_sha256": ""}
        funcs[path] = {"kind": fp.get("kind", "unavailable"),
                       "sha256": fp.get("sha256", ""),
                       "co_sha256": fp.get("co_sha256", ""),
                       "disc": fp.get("disc", "")}
        try:
            co_hex = fp.get("co_sha256", "")
        except Exception:
            co_hex = ""
        if co_hex:
            runtime[path] = co_hex
        # LA-1427: C/builtin entries join the runtime contract through
        # their discriminator -- monkeypatch substitution is no longer
        # invisible merely because there is no bytecode to compare.
        try:
            disc = fp.get("disc", "")
        except Exception:
            disc = ""
        if disc:
            runtime_identity[path] = disc
    return {"tag": build_tag(), "funcs": funcs, "runtime": runtime,
            "runtime_identity": runtime_identity}


def verify_audit(runtime_table, expected_tag, runtime_tag=None,
                 identity_table=None):
    # type: (dict, str, str, dict) -> str
    """Pure version-bound verdict over the runtime subset.

    ``runtime_table``: ``{qname: expected_co_code_sha256}``. Resolves
    each name per call via ``importlib.import_module`` + attribute walk
    (no stale local binding is kept — but note this is NOT a fresh
    import: ``sys.modules`` caching still applies, so a module replaced
    wholesale in ``sys.modules`` before the call resolves to the
    replacement; plain attribute walk is enough — a monkeypatch replaces
    the attribute, which is exactly what the compare detects). Returns
    ``"ok"`` / ``"mismatch"`` / ``"version-mismatch"``. Unresolvable or
    code-less targets are SKIPPED (never fail — a same-tag interpreter
    always exposes the same pure-python functions, so a skip means a
    genuinely odd runtime, not tamper).
    """
    try:
        rt = str(runtime_tag) if runtime_tag is not None else build_tag()
    except Exception:
        rt = ""
    if str(expected_tag) != rt:
        return GATE_VERSION_MISMATCH
    try:
        items = sorted((runtime_table or {}).items())
    except Exception:
        return GATE_OK
    hint_of = {}
    try:
        for spec in CRITICAL_FUNCTIONS:
            hint_of[str(spec[0])] = str(spec[1])
    except Exception:
        pass
    for path, want in items:
        try:
            obj = _resolve(str(path))
        except Exception:
            continue
        if obj is None:
            continue
        co = _code_of(obj, hint_of.get(str(path), "func"))
        if co is None:
            continue
        try:
            got = _nx_semantic_code_digest(co, hashlib)
        except Exception:
            continue
        if got != str(want):
            return GATE_MISMATCH
    # LA-1427: builtin/C entries are enforced through their discriminator.
    # A monkeypatch substituting a Python-level callable -- or rebinding
    # to a different builtin -- flips the discriminator and is caught;
    # the previous contract skipped these entries entirely.
    try:
        ident_items = sorted((identity_table or {}).items())
    except Exception:
        ident_items = []
    for path, want in ident_items:
        try:
            obj = _resolve(str(path))
        except Exception:
            continue
        if obj is None:
            continue
        try:
            got = _builtin_discriminator(obj)
        except Exception:
            continue
        if got != str(want):
            return GATE_MISMATCH
    return GATE_OK


def emit_audit_snippet(runtime_table, expected_tag, func_name="_nx_stdlib_gate",
                       identity_table=None):
    # type: (dict, str, str, dict) -> str
    """Return the emittable runtime gate snippet. Must compile().

    The snippet defines ``<func_name>()`` returning ``"ok"`` /
    ``"mismatch"`` / ``"version-mismatch"`` / ``"disabled"``. Callers
    enforce::

        _NX_STDLIB_GATE = _nx_stdlib_gate()
        if _NX_STDLIB_GATE == "mismatch":
            _nx_kill("stdlib-tamper")

    Bytecode-compare only (no source reads, no file I/O): each entry is
    resolved via ``__import__`` + attribute walk and its
    ``__code__.co_code`` sha256 compared. Unresolvable/code-less targets
    are skipped (frozen-layout safe). All literals embedded via
    ``repr`` (dotted paths + hex digests only). Stdlib only.
    """
    if not str(func_name).isidentifier():
        raise ValueError("func_name must be a valid identifier")
    try:
        tag = str(expected_tag)
    except Exception:
        raise ValueError("expected_tag must be a string")
    if not tag:
        raise ValueError("expected_tag must be non-empty")
    try:
        items = sorted((runtime_table or {}).items())
    except Exception:
        raise ValueError("runtime_table must be a mapping")
    clean = []
    for path, want in items:
        try:
            p = str(path)
            w = str(want)
        except Exception:
            continue
        if not p or not w or len(w) != 64:
            continue
        try:
            bytes.fromhex(w)
        except Exception:
            continue
        if "." not in p:
            continue
        clean.append((p, w))
    clean_ident = []
    try:
        ident_items = sorted((identity_table or {}).items())
    except Exception:
        ident_items = []
    for path, want in ident_items:
        try:
            p = str(path)
            w = str(want)
        except Exception:
            continue
        if not p or not w or len(w) != 64 or "." not in p:
            continue
        try:
            bytes.fromhex(w)
        except Exception:
            continue
        clean_ident.append((p, w))
    src = (
        # LA-175: the gate's own module dependencies are imported ONCE at
        # snippet module level — captured when the loader execs the snippet,
        # before payload plaintext exists. No import statement remains inside
        # the gate body, so a monkeypatched builtins.__import__ at call time
        # cannot control or deny the verifier's resolution path.
        "import hashlib as _sa_hashlib\n"
        + "import os as _sa_os\n"
        + "import sys as _sa_sys\n"
        + "def %s():\n" % (func_name,)
        + "    _sa_tag = %r\n" % (tag,)
        + "    _sa_funcs = %r\n" % ([(p, w) for (p, w) in clean],)
        + "    _sa_ident = %r\n" % ([(p, w) for (p, w) in clean_ident],)
        + "    try:\n"
        + "        _sa_vi = _sa_sys.version_info\n"
        + "        _sa_rt = \"%d.%d.%d-%s|%s\" % (_sa_vi[0], _sa_vi[1], _sa_vi[2], str(_sa_vi[3]), _sa_sys.version)\n"
        + "    except Exception:\n"
        + "        return \"version-mismatch\"\n"
        + "    if _sa_rt != _sa_tag:\n"
        + "        return \"version-mismatch\"\n"
        + "    for (_sa_path, _sa_want) in _sa_funcs:\n"
        + "        try:\n"
        + "            _sa_parts = str(_sa_path).split(\".\")\n"
        + "            # LA-175: never resolve through rebindable builtins.__import__ —\n"
        + "            # a monkeypatch there controlled what the verifier saw while the\n"
        + "            # runtime used tampered objects. Prefer the sys.modules entry the\n"
        + "            # payload runtime itself resolves; fall back to the importlib\n"
        + "            # bootstrap, which does not consult the builtins alias.\n"
        + "            _sa_obj = _sa_sys.modules.get(_sa_parts[0])\n"
        + "            if _sa_obj is None:\n"
        + "                # importlib itself is reached through sys.modules — an\n"
        + "                # import STATEMENT here would go through the rebindable\n"
        + "                # builtins alias the gate must not depend on (LA-175).\n"
        + "                _sa_il = _sa_sys.modules.get(\"importlib\")\n"
        + "                if _sa_il is not None and hasattr(_sa_il, \"import_module\"):\n"
        + "                    _sa_obj = _sa_il.import_module(_sa_parts[0])\n"
        + "                else:\n"
        + "                    # Python 3.12 fresh interpreters do not populate the\n"
        + "                    # \"importlib\" package alias in sys.modules -- only the\n"
        + "                    # frozen bootstrap as \"_frozen_importlib\".  Falling through\n"
        + "                    # to continue here made the gate vacuously pass with nothing\n"
        + "                    # verified (fail-open, measured on 3.12.12/CI 3.12.16).\n"
        + "                    _sa_bs = _sa_sys.modules.get(\"_frozen_importlib\")\n"
        + "                    if _sa_bs is None:\n"
        + "                        return \"mismatch\"\n"
        + "                    _sa_obj = _sa_bs._gcd_import(_sa_parts[0])\n"
        + "            for _sa_part in _sa_parts[1:]:\n"
        + "                _sa_obj = getattr(_sa_obj, _sa_part)\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        try:\n"
        + "            _sa_co = getattr(_sa_obj, \"__code__\", None)\n"
        + "            if _sa_co is None and isinstance(_sa_obj, type):\n"
        + "                try:\n"
        + "                    _sa_fn = vars(_sa_obj).get(\"__init__\", None)\n"
        + "                except Exception:\n"
        + "                    _sa_fn = None\n"
        + "                try:\n"
        + "                    _sa_fn = getattr(_sa_fn, \"__func__\", _sa_fn)\n"
        + "                except Exception:\n"
        + "                    pass\n"
        + "                _sa_co = getattr(_sa_fn, \"__code__\", None)\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        if _sa_co is None:\n"
        + "            continue\n"
        + "        try:\n"
        + "            _sa_got = _nx_semantic_code_digest(_sa_co, _sa_hashlib)\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        if _sa_got != _sa_want:\n"
        + "            return \"mismatch\"\n"
        + "    for (_sa_path, _sa_want) in _sa_ident:\n"
        + "        try:\n"
        + "            _sa_parts = str(_sa_path).split(\".\")\n"
        + "            _sa_obj = _sa_sys.modules.get(_sa_parts[0])\n"
        + "            if _sa_obj is None:\n"
        + "                _sa_il = _sa_sys.modules.get(\"importlib\")\n"
        + "                if _sa_il is not None and hasattr(_sa_il, \"import_module\"):\n"
        + "                    _sa_obj = _sa_il.import_module(_sa_parts[0])\n"
        + "                else:\n"
        + "                    # Python 3.12 fresh interpreters do not populate the\n"
        + "                    # \"importlib\" package alias in sys.modules -- only the\n"
        + "                    # frozen bootstrap as \"_frozen_importlib\".  Falling through\n"
        + "                    # to continue here made the gate vacuously pass with nothing\n"
        + "                    # verified (fail-open, measured on 3.12.12/CI 3.12.16).\n"
        + "                    _sa_bs = _sa_sys.modules.get(\"_frozen_importlib\")\n"
        + "                    if _sa_bs is None:\n"
        + "                        return \"mismatch\"\n"
        + "                    _sa_obj = _sa_bs._gcd_import(_sa_parts[0])\n"
        + "            for _sa_part in _sa_parts[1:]:\n"
        + "                _sa_obj = getattr(_sa_obj, _sa_part)\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        try:\n"
        + "            _sa_tn = type(_sa_obj).__name__\n"
        + "        except Exception:\n"
        + "            _sa_tn = \"\"\n"
        + "        try:\n"
        + "            _sa_md = str(getattr(_sa_obj, \"__module__\", \"\") or \"\")\n"
        + "        except Exception:\n"
        + "            _sa_md = \"\"\n"
        + "        try:\n"
        + "            _sa_qn = str(getattr(_sa_obj, \"__qualname__\", \"\") or getattr(_sa_obj, \"__name__\", \"\") or \"\")\n"
        + "        except Exception:\n"
        + "            _sa_qn = \"\"\n"
        + "        try:\n"
        + "            _sa_got = _sa_hashlib.sha256((\"nx-builtin-disc:%s|%s|%s\" % (_sa_tn, _sa_md, _sa_qn)).encode(\"utf-8\")).hexdigest()\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        if _sa_got != _sa_want:\n"
        + "            return \"mismatch\"\n"
        + "    return \"ok\"\n"
    )
    # LA-174: the semantic digest helper rides inside the snippet verbatim
    # from the single module-level source — build-time and emitted runtime
    # digest construction cannot drift apart.
    src = _semantic_digest_src() + "\n" + src
    compile(src, "<nx_stdlib_gate>", "exec")
    return src
