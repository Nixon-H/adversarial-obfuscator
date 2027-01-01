"""Frozen stdlib file snapshots (runtime integrity, additive).

Build-time: :func:`build_snapshot_context` records
``{module_name: sha256 of the module's origin FILE BYTES}`` for a curated
stdlib list on the BUILD host. Runtime (emitted snippet, see
:func:`emit_snapshot_snippet`): re-hash the same file paths on the TARGET,
compare, and fail closed via the kill ladder
``_nx_kill("integrity-snapshot")`` on mismatch (swapped/planted stdlib).

Version binding (CRITICAL — stdlib bytes differ across CPython
releases/distro patches, so an unbound hash compare would brick every
cross-version artifact):

- The build tag embeds ``major.minor.micro-releaselevel`` plus the full
  ``sys.version`` build string (LA-164): exact-byte comparison is sound
  only for the byte-identical interpreter build, so enforcement activates
  exactly there and disables itself (report-only) everywhere else. The
  residual class — same interpreter build with distribution-patched stdlib
  .py files — is indistinguishable from attack by construction: operators
  shipping into patched-fleet environments rebuild snapshots per target
  distribution or use the documented opt-out. Runtime resolution binds
  module origins on the TARGET via ``importlib.util.find_spec`` (LA-165),
  so the comparison covers the stdlib the target actually loads, and a
  gate that verified zero files returns the visible ``"vacuous"`` verdict
  instead of a silent ``"ok"``.
- The runtime snippet enforces ONLY when
  ``_nx_snapshot_tag() == _NX_SNAPSHOT_TAG``; on ANY tag mismatch it
  returns ``"version-mismatch"`` (report-only, never kills) and callers
  must emit the ``_NX_SNAPSHOT_GATE = "DISABLED"`` literal path instead
  of the enforcing gate. Same version-binding convention as
  ``obfuscator/stdlib_verify.py``.

Missing files are SKIPPED, never failed (frozen/zipimport artifacts and
builtin modules lack ``.py`` paths; ``find_spec().origin`` may be
``"frozen"``, ``"built-in"``, or ``None`` — those entries hash NOTHING
at build time and verify NOTHING at runtime; this is documented, not
hidden). Only entries with a real on-disk file participate.

No opt-out (hard rule, 2026-12-09): there is no runtime env var and no
build flag that disables this gate. The only non-enforcing paths are the
version-binding ones documented above (tag mismatch / vacuous file set),
which are report-only properties of the target, not operator options.

Python 3.10 compatible: no ``match``, no ``X | Y`` annotations.
"""

import hashlib
import importlib.util
import os
import sys

#: Curated stdlib module list. File-backed on every supported CPython
#: (pure-python stdlib .py files); builtin/frozen entries are skipped at
#: build AND runtime (documented above). ``os``/``sys``/``io``/``marshal``
#: are included for intent but skip themselves on most builds — the
#: surviving file-backed set (hashlib, hmac, json, base64, struct,
#: socket, subprocess, threading, traceback, importlib, ...) is the
#: actual enforcement surface; ``build_snapshot_context`` reports which.
CRITICAL_MODULES = (
    "os",
    "io",
    "hashlib",
    "hmac",
    "json",
    "base64",
    "struct",
    "socket",
    "subprocess",
    "threading",
    "traceback",
    "importlib",
    "importlib.util",
    "marshal",
    "sys",
)

#: Gate verdicts returned by the runtime gate function.
GATE_OK = "ok"
GATE_VACUOUS = "vacuous"
GATE_DISABLED = "DISABLED"
GATE_MISMATCH = "mismatch"
GATE_VERSION_MISMATCH = "version-mismatch"


def build_tag():
    # type: () -> str
    """Version tag binding the snapshot to the BUILD interpreter.

    ``"major.minor.micro-releaselevel"`` (e.g. ``"3.11.9-final"``).
    Micro + releaselevel are included deliberately: distro stdlib
    backports change file bytes without a minor bump.
    """
    try:
        # Line audit LA-164: the major.minor.micro-releaselevel binding was
        # too loose for exact-byte comparison — differently BUILT CPython
        # installations share that tag while their stdlib bytes legitimately
        # differ, and enforcing across them killed valid deployments. Exact-
        # byte comparison is sound only for the byte-identical interpreter
        # build, so the binding is the full sys.version string (which embeds
        # build date and compiler). Residual ambiguity — same interpreter,
        # distribution-patched .py files — is indistinguishable from attack
        # by construction; the module docstring scopes enforcement honestly.
        vi = sys.version_info
        return "%d.%d.%d-%s|%s" % (vi[0], vi[1], vi[2], vi[3], sys.version)
    except Exception:
        return "unknown"


def _origin_of(name, strict=False):
    # type: (str, bool) -> str
    """Return the module's origin file path, or "" when not file-backed.

    ``strict`` separates "module has no file backing" ("" -- legitimate
    skip) from "the resolution machinery itself failed" (raised -- a
    transient build-host fault or a real defect).  Build-time emitters
    pass strict=True: an exception landing in the same bucket as a
    missing module made emitted artifact content depend on whether the
    transient fired (the seeded-build nondeterminism family).
    """
    try:
        spec = importlib.util.find_spec(name)
    except Exception:
        if strict:
            raise
        return ""
    if spec is None:
        return ""
    try:
        origin = spec.origin
    except Exception:
        if strict:
            raise
        return ""
    if not origin or not isinstance(origin, str):
        return ""
    low = origin.lower()
    if low in ("built-in", "frozen"):
        return ""
    try:
        if not os.path.isfile(origin):
            return ""
    except Exception:
        if strict:
            raise
        return ""
    return origin


def hash_file_bytes(path):
    # type: (str) -> str
    """sha256 hex of a file's bytes. Raises on unreadable input."""
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def build_snapshot_context(modules=None):
    # type: (object) -> dict
    """Build-time helper: hash origin files for the critical module list.

    Returns ``{"tag": build_tag(), "files": {name: {"path": origin,
    "sha256": hex}}, "skipped": [names without file backing]}``.
    ``files`` may be a subset of the curated list (builtin/frozen/missing
    entries land in ``skipped`` — documented, never an error). Pure
    build-time: reads BUILD-host files only.
    """
    names = list(modules) if modules else list(CRITICAL_MODULES)
    files = {}
    skipped = []
    for name in names:
        # strict=True: a resolution EXCEPTION propagates -- only a module
        # that legitimately has no file backing may land in ``skipped``.
        # A transient find_spec/isfile fault silently moving a module to
        # ``skipped`` is exactly the exception-path nondeterminism class.
        origin = _origin_of(str(name), strict=True)
        if not origin:
            skipped.append(str(name))
            continue
        try:
            digest = hash_file_bytes(origin)
        except Exception:
            # ``origin`` passed os.path.isfile inside _origin_of, so an
            # unreadable file here is transient build-host IO pressure
            # (EMFILE/EINTR on a loaded runner), not a module without
            # file backing.  Retry once, then let it raise -- the caller
            # fails the build closed rather than emitting a snapshot that
            # differs on whether the transient fired (the py3.10 CI flake
            # of 2026-12-26, run 51867897361).
            digest = hash_file_bytes(origin)
        files[str(name)] = {"path": origin, "sha256": digest}
    return {"tag": build_tag(), "files": files, "skipped": skipped}


def _check_snapshot_impl(files, expected_tag=None, runtime_tag=None):
    # type: (object, object, object) -> str
    try:
        rt = str(runtime_tag) if runtime_tag is not None else build_tag()
    except Exception:
        rt = ""
    if expected_tag is not None and str(expected_tag) != rt:
        return GATE_VERSION_MISMATCH
    try:
        items = list((files or {}).items())
    except Exception:
        return GATE_OK
    checked = 0
    for name, entry in items:
        try:
            if str(name) == "__tag__":
                continue
            path = entry.get("path", "") if isinstance(entry, dict) else ""
            want = entry.get("sha256", "") if isinstance(entry, dict) else ""
        except Exception:
            continue
        if not path or not want:
            continue
        # Line audit LA-165: the check used the build host's absolute
        # paths verbatim — on a target whose Python prefix differs every
        # lookup missed and the verdict was a silent vacuous "ok". The
        # module's origin is resolved on the TARGET via find_spec, so the
        # comparison binds whatever stdlib the target actually loads.
        resolved = ""
        try:
            import importlib.util as _iu
            spec = _iu.find_spec(str(name))
            if spec is not None and spec.origin:
                resolved = str(spec.origin)
        except Exception:
            resolved = ""
        target_path = resolved or path
        try:
            if not os.path.isfile(target_path):
                # No file backing on the target (frozen/builtin/zipimport):
                # skip, don't fail — but the checked counter keeps the
                # enforcement coverage visible in the verdict.
                continue
        except Exception:
            continue
        try:
            with open(target_path, "rb") as fh:
                got = hashlib.sha256(fh.read()).hexdigest()
        except Exception:
            continue
        checked += 1
        if got != str(want):
            return GATE_MISMATCH
    if items and checked == 0:
        # Enforcement was configured but verified NOTHING — exactly the
        # silent failure LA-165 documented. Report-only: frozen/embedded
        # deployments legitimately resolve nothing, so this state is
        # exposed for operator visibility rather than killed on.
        return GATE_VACUOUS
    return GATE_OK


def verify_snapshot(files, expected_tag, runtime_tag=None):
    # type: (dict, str, str) -> str
    """Version-bound verdict: ``"ok"`` / ``"mismatch"`` / ``"version-mismatch"``."""
    return _check_snapshot_impl(files, expected_tag, runtime_tag)


def emit_snapshot_snippet(files, expected_tag, func_name="_nx_snapshot_gate"):
    # type: (dict, str, str) -> str
    """Return the emittable runtime gate snippet. Must compile().

    The snippet defines ``<func_name>()`` returning ``"ok"`` /
    ``"mismatch"`` / ``"version-mismatch"`` / ``"disabled"``. Callers
    enforce::

        _NX_SNAPSHOT_GATE = _nx_snapshot_gate()
        if _NX_SNAPSHOT_GATE == "mismatch":
            _nx_kill("integrity-snapshot")

    ``"version-mismatch"`` and ``"disabled"`` are report-only (never
    kill) by pipeline construction. Missing/unreadable files are
    skipped (frozen/zipimport-safe). All literals embedded via ``repr``
    (hex digests contain only ``[0-9a-f]``; paths may contain quotes —
    ``repr`` handles them). Stdlib only.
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
        items = sorted((files or {}).items())
    except Exception:
        raise ValueError("files must be a mapping")
    clean = []
    for name, entry in items:
        try:
            n = str(name)
            if n == "__tag__" or not n:
                continue
            if not isinstance(entry, dict):
                continue
            path = str(entry.get("path", "") or "")
            want = str(entry.get("sha256", "") or "")
        except Exception:
            continue
        if not path or not want or len(want) != 64:
            continue
        try:
            bytes.fromhex(want)
        except Exception:
            continue
        clean.append((n, path, want))
    src = (
        "def %s():\n" % (func_name,)
        + "    import hashlib as _ss_hashlib\n"
        + "    import os as _ss_os\n"
        + "    import sys as _ss_sys\n"
        + "    _ss_tag = %r\n" % (tag,)
        + "    _ss_files = %r\n" % ([(n, p, w) for (n, p, w) in clean],)
        + "    try:\n"
        + "        _ss_vi = _ss_sys.version_info\n"
        + "        _ss_rt = \"%d.%d.%d-%s|%s\" % (_ss_vi[0], _ss_vi[1], _ss_vi[2], str(_ss_vi[3]), _ss_sys.version)\n"
        + "    except Exception:\n"
        + "        return \"version-mismatch\"\n"
        + "    if _ss_rt != _ss_tag:\n"
        + "        return \"version-mismatch\"\n"
        + "    # LA-165: resolve each module origin on the TARGET — the build-host\n"
        + "    # literal paths miss whenever the target prefix differs, which used\n"
        + "    # to skip every file and report a silent vacuous ok.\n"
        + "    try:\n"
        + "        import importlib.util as _ss_iu\n"
        + "    except Exception:\n"
        + "        _ss_iu = None\n"
        + "    _ss_checked = 0\n"
        + "    for (_ss_name, _ss_path, _ss_want) in _ss_files:\n"
        + "        _ss_resolved = \"\"\n"
        + "        if _ss_iu is not None:\n"
        + "            try:\n"
        + "                _ss_spec = _ss_iu.find_spec(_ss_name)\n"
        + "                if _ss_spec is not None and _ss_spec.origin:\n"
        + "                    _ss_resolved = str(_ss_spec.origin)\n"
        + "            except Exception:\n"
        + "                _ss_resolved = \"\"\n"
        + "        _ss_tp = _ss_resolved or _ss_path\n"
        + "        try:\n"
        + "            _ss_isfile = _ss_os.path.isfile(_ss_tp)\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        if not _ss_isfile:\n"
        + "            continue\n"
        + "        try:\n"
        + "            with open(_ss_tp, \"rb\") as _ss_fh:\n"
        + "                _ss_got = _ss_hashlib.sha256(_ss_fh.read()).hexdigest()\n"
        + "        except Exception:\n"
        + "            continue\n"
        + "        _ss_checked += 1\n"
        + "        if _ss_got != _ss_want:\n"
        + "            return \"mismatch\"\n"
        + "    if _ss_files and _ss_checked == 0:\n"
        + "        return \"vacuous\"\n"
        + "    return \"ok\"\n"
    )
    compile(src, "<nx_snapshot_gate>", "exec")
    return src
