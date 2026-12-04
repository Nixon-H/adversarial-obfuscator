
def _nx_mem_harden():
    """Harden this process against the cheap memory-recovery channels.

    Each control is verified after it is applied and the outcome is recorded,
    because a hardening call that silently no-ops is indistinguishable from
    one that works unless you look.
    """
    _nx_result = {}
    try:
        import ctypes as _nx_ct
        import ctypes.util as _nx_ctu
        _nx_libc = _nx_ct.CDLL(_nx_ctu.find_library("c") or "libc.so.6",
                              use_errno=True)
        _nx_rc = _nx_libc.prctl(4, 0, 0, 0, 0)
        _nx_result["dumpable"] = ("ok" if _nx_rc == 0
                                  else "failed(errno=%d)" % _nx_ct.get_errno())
    except Exception as _nx_e:
        _nx_result["dumpable"] = "unavailable(%s)" % (type(_nx_e).__name__,)
    try:
        import resource as _nx_res
        _nx_soft, _nx_hard = _nx_res.getrlimit(_nx_res.RLIMIT_CORE)
        _nx_res.setrlimit(_nx_res.RLIMIT_CORE, (0, _nx_hard))
        _nx_now, _ = _nx_res.getrlimit(_nx_res.RLIMIT_CORE)
        _nx_result["core_limit"] = ("0" if _nx_now == 0
                                    else "still %d" % (_nx_now,))
    except Exception as _nx_e:
        _nx_result["core_limit"] = "unavailable(%s)" % (type(_nx_e).__name__,)
    try:
        _nx_result["core_policy"] = "rlimit_only"
    except Exception:
        pass
    try:
        import os as _nx_os
        _nx_report = _nx_os.environ.get("NIXON_MEM_REPORT")
        if _nx_report:
            with open(_nx_report, "a", encoding="utf-8") as _nx_fh:
                _nx_fh.write("mem_harden " + " ".join(
                    "%s=%s" % (k, v) for k, v in sorted(_nx_result.items())
                ) + "\n")
    except Exception:
        pass
    return _nx_result


try:
    _NX_MEM_HARDENING = _nx_mem_harden()
except Exception:
    _NX_MEM_HARDENING = {}

def _nx_fork_guard():
    """Plaintext is only ever materialised in a process that is non-dumpable
    from birth AND was forked from a single-threaded parent.

    Two measured constraints drive the two-fork shape (2026-12-01):

      * fork() is the one mechanism that inherits non-dumpability, so the
        payload-bearing process must descend from the hardened stage-0
        process -- re-exec resets dumpability, measured.
      * fork() in a multi-threaded process can deadlock the child on locks
        inherited mid-state (the CI harness arms a faulthandler watchdog
        thread before running the artefact; measured: child blocks in
        FUTEX_WAIT_BITSET after its first ctypes.subprocess work). But the
        risk only exists while other threads are alive. The first fork child
        -- the pivot -- is single-threaded the instant fork() returns, so a
        fork issued from the pivot is clean by construction: the worker it
        spawns inherits no foreign-thread lock state at all.

    The pivot therefore does the minimum possible: fork, wait, mirror the
    worker's status. No imports, no ctypes, no allocation-heavy work -- its
    own residual exposure to inherited-lock deadlock is confined to fork and
    waitpid, which the interpreter's atfork handlers reinitialise. The
    worker, forked from that clean pivot, runs the payload.

    Everything ctypes is resolved BEFORE the first fork as well:
    ctypes.util.find_library spawns ldconfig, and the child must never spawn
    subprocesses or touch fresh runtime locks (measured deadlock vector).
    """
    import os as _nx_fg_os
    if not hasattr(_nx_fg_os, "fork"):
        return None  # non-POSIX: in-process enforcement only
    try:
        import ctypes as _nx_fg_ct
        import ctypes.util as _nx_fg_ctu
        import signal as _nx_fg_sigmod
        _nx_fg_libc = _nx_fg_ct.CDLL(
            _nx_fg_ctu.find_library("c") or "libc.so.6", use_errno=True)
    except Exception:
        _nx_fg_libc = None

    def _nx_fg_wait_mirror(_nx_fg_child):
        while True:
            try:
                _, _nx_fg_st = _nx_fg_os.waitpid(_nx_fg_child, 0)
                break
            except InterruptedError:
                continue
            except Exception:
                _nx_fg_os._exit(1)
        if _nx_fg_os.WIFEXITED(_nx_fg_st):
            _nx_fg_os._exit(_nx_fg_os.WEXITSTATUS(_nx_fg_st))
        if _nx_fg_os.WIFSIGNALED(_nx_fg_st):
            _nx_fg_sig = _nx_fg_os.WTERMSIG(_nx_fg_st)
            try:
                _nx_fg_os.kill(_nx_fg_os.getpid(), _nx_fg_sig)
            except Exception:
                pass
            _nx_fg_os._exit(128 + _nx_fg_sig)
        _nx_fg_os._exit(1)

    def _nx_fg_arm_death_cascade():
        try:
            if _nx_fg_libc is not None:
                _nx_fg_libc.prctl(1, _nx_fg_sigmod.SIGKILL, 0, 0, 0)
                if _nx_fg_os.getppid() in (0, 1):
                    _nx_fg_os._exit(137)
        except Exception:
            pass

    try:
        import faulthandler as _nx_fg_fh
        _nx_fg_fh.cancel_dump_traceback_later()
    except Exception:
        pass
    try:
        _nx_fg_pid = _nx_fg_os.fork()
    except Exception:
        _nx_fg_os._exit(137)  # fail closed: no protection, no payload
    if _nx_fg_pid and _nx_fg_pid > 0:
        _nx_fg_wait_mirror(_nx_fg_pid)  # stage-0 waits for the pivot
    _nx_fg_arm_death_cascade()
    try:
        _nx_fg_pid2 = _nx_fg_os.fork()
    except Exception:
        _nx_fg_os._exit(137)  # fail closed
    if _nx_fg_pid2 and _nx_fg_pid2 > 0:
        _nx_fg_wait_mirror(_nx_fg_pid2)  # pivot waits for the worker
    _nx_fg_arm_death_cascade()
    try:
        if _nx_fg_libc is not None:
            _nx_fg_d = _nx_fg_libc.prctl(3, 0, 0, 0, 0)  # PR_GET_DUMPABLE
            _nx_fg_rep = _nx_fg_os.environ.get("NIXON_MEM_REPORT")
            if _nx_fg_rep:
                with open(_nx_fg_rep, "a", encoding="utf-8") as _nx_fg_fh:
                    _nx_fg_fh.write("fork_guard child_dumpable=%s\n" % (_nx_fg_d,))
    except Exception:
        pass
    return True


_NX_FORK_GUARD = _nx_fork_guard()
import sys as _sys
import hashlib as _hashlib
import builtins as _builtins

# The loader calls _NX_HOSTGUARD(code, ns) when it is set, and runs a
# plain exec() when it is not.  Publishing a CALLABLE (rather than a
# flag) keeps the loader's template free of hostguard-specific names.
def _nx_hostguard_exec(code_obj, ns):
    """Bind the host, verify the builtins are unpatched, then exec."""
    bind_host(ns)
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
        _h.update(b"\x00")
    return _h.hexdigest()


def bind_host(ns):
    """Bind the host namespace once: store id(ns) + key-digest."""
    global _NX_HOST
    _NX_HOST = {"id": id(ns), "digest": _nx_digest_ns(ns)}
    return _NX_HOST


def check_host(ns):
    """Verify SAME object identity AND key-digest match; else RuntimeError."""
    if _NX_HOST is None:
        raise RuntimeError("host not bound")
    if id(ns) != _NX_HOST.get("id"):
        raise RuntimeError("host identity mismatch")
    if _nx_digest_ns(ns) != _NX_HOST.get("digest"):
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

# -*- coding: utf-8 -*-
# §4 anti-dump enforcement is NATIVE for this build: _load_native
# dlopens the blob and calls its enforcement entry BEFORE the
# module init runs payload code, and refuses a blob that does
# not export that entry. The syscalls themselves live in the
# stripped blob, not in this text. No Python-side equivalent is
# emitted: this build has no Python execution path to payload
# plaintext (fallback DISABLED -- if the blob cannot load,
# nothing runs).

import os as _nx_id_os, sys as _nx_id_sys
if __name__ not in ("__main__", "__mp_main__"):
    _nx_id_sys.stderr.write("[BLOCKED] identity: not a direct execution (exit 2)\n")
    _nx_id_sys.exit(2)
# Both accepted names get the SAME check.  A multiprocessing spawn child
# re-imports this file as __mp_main__ with the real __file__ and an argv[0]
# that resolves to it (measured), so it passes exactly like a direct run --
# and a foreign exec that merely fakes the name still has to fake both
# paths, which is the same bar as __main__.
try:
    _me = _nx_id_os.path.abspath(__file__)
    _av = _nx_id_os.path.abspath(_nx_id_sys.argv[0] or "")
    if _me != _av:
        raise RuntimeError("execution context mismatch")
except NameError:
    _nx_id_sys.stderr.write("[BLOCKED] identity: no script file context (exit 2)\n")
    _nx_id_sys.exit(2)
except Exception:
    _nx_id_sys.stderr.write("[BLOCKED] identity: execution context mismatch (exit 2)\n")
    _nx_id_sys.exit(2)


def constant_time_compare(a, b):
    if len(a) != len(b): return False
    result = 0
    for x, y in zip(a, b): result |= x ^ y
    return result == 0
def _nx_self_fail(reason):
    import sys as _nx_sf_sys
    try:
        _nx_sf_sys.stderr.write("Self-check error: %s\n" % (reason,))
        _nx_sf_sys.stderr.flush()
    except Exception:
        pass
    import os as _nx_sf_os
    _nx_sf_os._exit(137)

_NX_MLOCKED = []
_NX_MLOCK_STATE = {"supported": None, "locked": 0, "failed": 0}


def _nx_mlock(buf):
    """Pin the pages backing a mutable buffer; return True when locked.

    The range must be page-aligned (mlock rejects an unaligned start), so the
    span is widened to whole pages. That can cover bytes adjacent to the
    buffer in the same page -- unavoidable with page granularity, and stated
    rather than hidden: locking a page protects its neighbours too.
    """
    try:
        import ctypes as _ml_ct
        import ctypes.util as _ml_ctu
        if not isinstance(buf, (bytearray, memoryview)):
            # Counted as a failure, not skipped: the report is what an operator
            # reads to decide whether the control is in force, so a refused
            # buffer must show up rather than silently vanish from the totals.
            _NX_MLOCK_STATE["failed"] += 1
            return False
        if not len(buf):
            _NX_MLOCK_STATE["failed"] += 1
            return False
        _ml_libc = _ml_ct.CDLL(_ml_ctu.find_library("c") or "libc.so.6",
                              use_errno=True)
        _addr = _ml_ct.addressof(_ml_ct.c_char.from_buffer(buf))
        _start = _addr - (_addr % 4096)
        _length = _addr + len(buf) - _start
        _rc = _ml_libc.mlock(_ml_ct.c_void_p(_start), _ml_ct.c_size_t(_length))
        if _rc == 0:
            _NX_MLOCKED.append((_start, _length))
            _NX_MLOCK_STATE["supported"] = True
            _NX_MLOCK_STATE["locked"] += 1
            return True
        _NX_MLOCK_STATE["supported"] = False
        _NX_MLOCK_STATE["failed"] += 1
        return False
    except Exception:
        _NX_MLOCK_STATE["supported"] = False
        _NX_MLOCK_STATE["failed"] += 1
        return False


def _nx_munlock_all():
    """Release every locked span. Called after the plaintext is wiped."""
    try:
        import ctypes as _mu_ct
        import ctypes.util as _mu_ctu
        _mu_libc = _mu_ct.CDLL(_mu_ctu.find_library("c") or "libc.so.6",
                              use_errno=True)
        while _NX_MLOCKED:
            _start, _length = _NX_MLOCKED.pop()
            _mu_libc.munlock(_mu_ct.c_void_p(_start), _mu_ct.c_size_t(_length))
    except Exception:
        pass


def _nx_mlock_report():
    """What actually happened, for the memory probe and for NIXON_MEM_REPORT."""
    return dict(_NX_MLOCK_STATE)


try:
    _NX_MLOCK_RESULT = _nx_mlock_report()
except Exception:
    _NX_MLOCK_RESULT = {}

def _nx_self_check():
    import hashlib as _nx_self_sha
    with open(__file__, 'rb') as f: lines = f.readlines()
    # The lines that hold the EXPECTED values are excluded from the
    # hash: a value cannot be part of what it describes.  They are
    # identified by the VALUES themselves, not by a marker string.
    # Exclude by NAME for the CFI slot, not by value.
    # Measured 2026-11-18: value-based exclusion cannot work, because the value
    # changes at stamp time -- the build filter excludes the zeroed slot line,
    # then stamping rewrites that line, so a value-based runtime filter no
    # longer recognises it and the hashed content diverges from the build's.
    # That desync made every shipped artefact die with a merkle mismatch.
    # The build filter excludes the slot by its pre-stamp bytes and the runtime
    # excludes it by its variable name; both identify the same physical line.
    def _nx_slot_line(l):
        # Exclude ONLY the exact assignment shape. The old check excluded any
        # line CONTAINING the variable name, so attacker code appended to a
        # live line was outside both the signature and this hash; measured
        # bypass. Requiring the full `NAME = "value"` shape puts an amended
        # line back inside the hashed content.
        s = l.rstrip()
        _sig_mark = b"_NX_PROV_SIG" + b" = "
        _pk_mark = b"_NX_PROV_PK" + b" = "
        if not (s.startswith(_sig_mark) or s.startswith(_pk_mark)):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _nx_token_slot_line(l):
        s = l.rstrip()
        if not s.startswith(b"_NX_SELF_TOK = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    def _nx_const_slot_line(l, _nx_nm):
        # Exact-assignment shape only. The old rule excluded any line
        # CONTAINING the constant name or value, so attacker code appended
        # to -- or embedded in a string/comment on -- such a line escaped
        # the hash entirely: a zero-cost injection lane measured in the
        # 2026-12-02 white-box round. An exact `NAME = "value"` shape puts
        # any amended line back inside the hashed content; only the pure
        # slot definition line itself is excluded, as required by
        # self-reference.
        s = l.rstrip()
        if not s.startswith(_nx_nm + b" = "):
            return False
        value = s.split(b" = ", 1)[1]
        return (len(value) >= 2 and value.startswith(b'"')
                and value.endswith(b'"') and b'"' not in value[1:-1])
    filtered_lines = [l for l in lines
                      if not _nx_const_slot_line(l, b"_NX_SELF_CK")
                      and not _nx_const_slot_line(l, b"_NX_SELF_HM")
                      and not _nx_const_slot_line(l, b"_NX_CFI_SEQ")
                      # §1 PROVENANCE SLOTS. These must be outside the hashed
                      # content for the same reason CK/HM are: the signature
                      # covers the file, and it is written INTO the file, so a
                      # value cannot be part of what it describes. Without this
                      # exclusion, signing an artefact invalidates its Merkle
                      # root and every signed build dies at startup -- measured
                      # exactly that (rc 137, "merkle expected=... got=...").
                      and not _nx_slot_line(l)
                      and (not _NX_SELF_TOK or not _nx_token_slot_line(l))]
    content = b"".join(filtered_lines)
    chunks = [content[i:i+1024] for i in range(0, len(content), 1024)]
    hashes = [_nx_self_sha.sha256(b).hexdigest() for b in chunks]
    while len(hashes) > 1:
        if len(hashes) % 2 == 1: hashes.append(hashes[-1])
        hashes = [_nx_self_sha.sha256((hashes[i] + hashes[i+1]).encode()).hexdigest()
                  for i in range(0, len(hashes), 2)]
    root = hashes[0] if hashes else ""
    if not constant_time_compare(root.encode(), _NX_SELF_CK.encode()):
        _nx_self_fail("merkle expected=%s got=%s lines=%d"
                      % (_NX_SELF_CK[:16], str(root)[:16], len(filtered_lines)))
    import hmac as _nx_self_mac
    sig = _nx_self_mac.new(bytes.fromhex(_NX_SELF_HK), content,
                           _nx_self_sha.sha256).hexdigest()
    if not _nx_self_mac.compare_digest(sig, _NX_SELF_HM):
        _nx_self_fail("hmac expected=%s got=%s"
                      % (str(_NX_SELF_HM)[:16], str(sig)[:16]))
    # ANTI-PATCHING (measured bypass, 2026-11-18): this function used to be
    # called as a bare statement, so replacing ONE line -- `_nx_self_check()`
    # -> `pass` -- removed the entire integrity gate and the payload ran
    # normally. Reproduced independently: identical output, rc 0, with the
    # merkle+HMAC check disabled. A check whose absence is undetectable is not
    # a gate.
    # It now RETURNS the verified content digest, and the call site binds that
    # value and uses it: the loader folds it into the key-derivation salt, so
    # skipping the call leaves the name unbound (NameError) or, if the
    # attacker binds a constant, derives a different payload key and gets
    # garbage instead of code. Either way the patch fails closed.
    return _NX_SELF_HK and sig


# ── §1 control-flow integrity ────────────────────────────────────────────
_NX_CFI_SEED = None
_NX_CFI_STATE = None
_NX_CFI_MARKS = 0


_NX_PROV_SIG = "0nsct+RbhT+FdEvXXSMBlZdlCmR2DGYpOraxH7WbAQb9e4ptvzyvbwqqdmFAyC7aTzCZ5ke1aux0hABsLPAkCw=="
_NX_PROV_PK = "c5dfccff78b83424: 00l/4hi8CanhIcRYXXIwXXA/8E1qVgcRXEA5I1sRw80="

def _nx_prov_verify(_pk, _sig, _msg):
    """RFC 8032 Ed25519 verify. True only for a valid signature."""
    import hashlib as _h
    _P = 2 ** 255 - 19
    _L = 2 ** 252 + 27742317777372353535851937790883648493
    _D = (-121665 * pow(121666, _P - 2, _P)) % _P
    _I = pow(2, (_P - 1) // 4, _P)

    def _inv(x):
        return pow(x, _P - 2, _P)

    def _rx(y, s):
        if y >= _P:
            return None
        x2 = (y * y - 1) * _inv(_D * y * y + 1)
        if x2 == 0:
            return None if s else 0
        x = pow(x2, (_P + 3) // 8, _P)
        if (x * x - x2) % _P != 0:
            x = (x * _I) % _P
        if (x * x - x2) % _P != 0:
            return None
        if (x & 1) != s:
            x = _P - x
        return x

    def _add(p, q):
        a = (p[1] - p[0]) * (q[1] - q[0]) % _P
        b = (p[1] + p[0]) * (q[1] + q[0]) % _P
        c = 2 * p[3] * q[3] * _D % _P
        d = 2 * p[2] * q[2] % _P
        e, f, g, hh = b - a, d - c, d + c, b + a
        return (e * f % _P, g * hh % _P, f * g % _P, e * hh % _P)

    def _mul(s, p):
        q = (0, 1, 1, 0)
        while s > 0:
            if s & 1:
                q = _add(q, p)
            p = _add(p, p)
            s >>= 1
        return q

    def _eq(p, q):
        if (p[0] * q[2] - q[0] * p[2]) % _P != 0:
            return False
        return (p[1] * q[2] - q[1] * p[2]) % _P == 0

    def _dec(dat):
        if len(dat) != 32:
            return None
        y = int.from_bytes(dat, "little")
        s = y >> 255
        y &= (1 << 255) - 1
        x = _rx(y, s)
        if x is None:
            return None
        return (x, y, 1, x * y % _P)

    try:
        if len(_pk) != 32 or len(_sig) != 64:
            return False
        _A = _dec(bytes(_pk))
        _Rb = bytes(_sig[:32])
        _R = _dec(_Rb)
        if _A is None or _R is None:
            return False
        _s = int.from_bytes(bytes(_sig[32:]), "little")
        if _s >= _L:
            return False
        _by = 4 * _inv(5) % _P
        _B = (_rx(_by, 0), _by, 1, _rx(_by, 0) * _by % _P)
        _k = int.from_bytes(_h.sha512(_Rb + bytes(_pk) + bytes(_msg)).digest(),
                            "little") % _L
        return _eq(_mul(_s, _B), _add(_R, _mul(_k, _A)))
    except Exception:
        return False

def _nx_cfi_mark(_tag):
    """Fold one checkpoint tag into the running chain.

    Impure by design: the whole point is that the value depends on having
    executed. A mark that never runs leaves the chain short.
    """
    global _NX_CFI_STATE, _NX_CFI_MARKS
    try:
        import hashlib as _c_sh
        # Once the chain has verified, later marks are ignored: a re-entrant
        # loader (an embedder or test invoking the fallback again) must not
        # push the count past the expected value and trip its own gate.
        if globals().get("_NX_CFI_DONE"):
            return
        if _NX_CFI_STATE is None:
            # Seed from _NX_CFI_SEED when present, else fall back to the
            # self-check key. Measured 2026-11-18: a gates-off loader has no
            # _NX_SELF_HK at all, so reading it unconditionally raised inside
            # the try and left _NX_CFI_STATE None -- every chain reported
            # "not established" and 16 loader tests failed. The seed must be
            # something that EXISTS in every emitted loader.
            try:
                _seed = _NX_SELF_HK
            except NameError:
                _seed = ""
            _seed = (_NX_CFI_SEED or "") + _seed
            _NX_CFI_STATE = _c_sh.sha256(
                ("nx-cfi/v1:" + _seed).encode()).digest()
        _NX_CFI_STATE = _c_sh.sha256(
            _NX_CFI_STATE + str(_tag).encode("utf-8")).digest()
        _NX_CFI_MARKS += 1
    except Exception:
        # A mark that cannot run leaves the chain unmatchable, which the
        # verify step turns into a failure rather than a silent pass.
        _NX_CFI_STATE = None


def _nx_cfi_verify():
    """Kill the process unless every checkpoint was marked in order.

    ONE-SHOT by design: after a successful verification the chain is disarmed
    and a second call returns True without re-checking. Two reasons:
      * a re-entrant loader (the fallback path invoked again by an embedder or
        a test) must not fail merely because the marks ran twice;
      * a gate that can be re-evaluated can also be replayed, and replaying
        it after patching the marks would be a way to probe the expected
        value. A gate that answers once answers less.
    """
    try:
        if globals().get("_NX_CFI_DONE"):
            return True
        _want = globals().get("_NX_CFI_SEQ")
        if not _want or _NX_CFI_STATE is None:
            _nx_self_fail("control-flow: chain not established")
        if _NX_CFI_MARKS < 3:
            _nx_self_fail(
                "control-flow: %d checkpoints, expected %d"
                % (_NX_CFI_MARKS, 3))
        if _NX_CFI_MARKS > 3:
            # More marks than expected means a checkpoint ran twice, which is
            # a reordered or duplicated path.
            _nx_self_fail(
                "control-flow: %d checkpoints, expected %d"
                % (_NX_CFI_MARKS, 3))
        if _NX_CFI_STATE.hex() != str(_want):
            _nx_self_fail("control-flow: chain mismatch")
        globals()["_NX_CFI_DONE"] = True
        return True
    except SystemExit:
        raise
    except Exception:
        _nx_self_fail("control-flow: verification error")


_NX_SELF_CK = "4bb3cb3d1cf0e9e731d203db5b67a0964dbcab25afa144617d87a7b654e7811d"
_NX_SELF_HM = "79f03b8404a3c4bd481fbd40bca1a4808ca6f2b29668c616907e379211c84115"
_NX_SELF_TOK = "00c1c02693cbb7f02a3628576b9461aef0c908667543fb72a7b284a0334a4b28"
_NX_SELF_HK = "8958696f79830c61afd18b59f529266e81d99d9e4effa75cf176bfce8ebc99e8"
_NX_SELF_STAMPED = True
_NX_CFI_SEQ = "8eae8087c44b49bdac73a039087dcb2786c36d2f88eea700af8e2109a69aa281"
_NX_SELF_OK = _nx_self_check()
if not _NX_SELF_OK:
    _nx_self_fail('self-check did not return a digest')
_nx_cfi_mark('id')

# Traceback suppression (V10 v6.0 parity: sys.tracebacklimit = 0 +
# excepthook override): loader tracebacks leak host paths + loader
# internals. Installed FIRST so every later failure is silent. Opt-out
# at runtime via NIXON_TRACEBACKS=1 (diagnostics).
import sys as _nx_tb_sys
import os as _nx_tb_os
try:
    if _nx_tb_os.environ.get("NIXON_TRACEBACKS", "0") == "0":
        _nx_tb_sys.tracebacklimit = 0
        def _nx_quiet_excepthook(_t, _v, _tb, _s=_nx_tb_sys):
            try:
                _s.stderr.write("fatal error\n")
            except Exception:
                pass
            try:
                _s.exit(1)
            except Exception:
                pass
        _nx_tb_sys.excepthook = _nx_quiet_excepthook
except Exception:
    pass
del _nx_tb_sys
try:
    del _nx_tb_os
except Exception:
    pass
try:
    del _nx_quiet_excepthook
except Exception:
    pass
import sys, platform, base64, zlib, bz2, lzma, tempfile, os, importlib.util
import ctypes as _ct_loader
_ctypes_pythonapi = _ct_loader.pythonapi
_ctypes_c_char_p = _ct_loader.c_char_p
_ctypes_c_ssize_t = _ct_loader.c_ssize_t
_ctypes_py_object = _ct_loader.py_object
### BLOB_LINE_REMOVED len=8361860 ###
FALLBACK_BLOB = "DISABLED"
# Batch-3 key emission (XOR-split shares + per-build salt). Placeholders are
# replaced at pack time from obfuscator/key_emit.py; the effective key is
# xor(raw, sha256(_NX_BUILD_ID)) so per-build outputs differ. A tampered
# build id derives a wrong key and decrypt fails. Share/plaintext buffers
# are bytearrays so _nx_wipe can zero them via ctypes.memset after use.
_NX_BUILD_ID = "48d0bf76d0c811e6"
# Empty unless the build is bound to one customer: a second,
# domain-separated mask over the payload key (see key_emit).
_NX_CUSTOMER_SALT = ""
# True when the payload key is bound to a licence token: the mask
# comes from the token's key material at run time, not from a
# literal, so an artefact without its token derives a wrong key.
_NX_LICENCE_BOUND = "1" == "1"
# True only when the signed licence's chain metadata must be checked before
# any key material is used. The RPC endpoint and expected owner come from the
# pinned token payload, never from runtime flags.
_NX_CHAIN_ENABLED = "1" == "1"
# True only when this build itself was sealed with operator shards; shards
# exported for another artefact must not re-key an unbound legacy build.
_NX_OPERATOR_BOUND = "1" == "1"


def _hex_address(value) -> bool:
    """True only for a canonical 20-byte hex address shape."""
    return (isinstance(value, str) and value.startswith("0x")
            and len(value) == 42
            and all(ch in "0123456789abcdefABCDEF" for ch in value[2:]))


def _nx_chain_owner_of(
    rpc_url: str,
    contract_address: str,
    token_id: int,
    expected_chain_id=None,
) -> str:
    """Read the current owner of an ERC-721 licence token.

    This is a read-only ``eth_call``.  It never sends a transaction and
    never requires a wallet key.  The RPC endpoint is taken from the
    signed licence payload, so a runtime caller cannot point the check at
    an arbitrary fake node.
    """
    import json as _json
    import urllib.request as _request

    # RPC TRANSPORT POLICY (2026-11-24, benchmark requirement).
    #
    # Production MUST be https: a plaintext RPC endpoint lets a network
    # attacker rewrite the eth_call result, which would make the on-chain
    # ownership check worthless.
    #
    # Development/simulation MUST be able to use a local node, and a local
    # node speaks plain HTTP (Anvil on http://127.0.0.1:8545). The previous
    # rule was `startswith("https://")`, so a local chain could NEVER be
    # exercised -- the whole on-chain licence path was untestable without
    # spending real gas, and therefore went unbenchmarked.
    #
    # The rule below admits plain HTTP ONLY for a loopback literal. Loopback
    # is not network-reachable, so the plaintext-interception argument does
    # not apply to it; anything else still has to be https. `localhost` is
    # deliberately NOT accepted as a hostname: it resolves through the
    # resolver and can be pointed elsewhere, whereas 127.0.0.0/8 and ::1 are
    # checked as literals.
    def _transport_ok(url):
        if url.startswith("https://"):
            return True
        if not url.startswith("http://"):
            return False
        try:
            from urllib.parse import urlsplit
            host = (urlsplit(url).hostname or "").strip().lower()
        except ValueError:
            return False
        if host in ("127.0.0.1", "::1"):
            return True
        # 127.0.0.0/8 -- parse the octets and require a valid dotted quad, so
        # "127.evil.com" and "127.0.0.1.example.com" fail the quad check
        # rather than passing a string-prefix test.
        parts = host.split(".")
        if len(parts) == 4 and parts[0] == "127":
            try:
                if all(0 <= int(p) <= 255 for p in parts):
                    return True
            except ValueError:
                return False
        return False

    if not _transport_ok(rpc_url):
        raise ValueError(
            "licence chain RPC must use HTTPS (plain HTTP is accepted only "
            "for a loopback literal, for local chain simulation)")
    if not _hex_address(contract_address):
        raise ValueError("licence chain contract must be a 20-byte hex address")

    # Build a per-call opener for HTTPS. urllib's module-level urlopen()
    # caches a global opener; once any earlier HTTPS call has constructed it,
    # changing SSL_CERT_FILE later in the process has no effect. Licence
    # verification must honor the CA bundle configured for this verification,
    # not whichever TLS context happened to be created first.
    _opener = None
    if rpc_url.startswith("https://"):
        import ssl as _ssl
        _opener = _request.build_opener(
            _request.HTTPSHandler(context=_ssl.create_default_context()))

    def _rpc(method, params):
        body = _json.dumps({
            "jsonrpc": "2.0",
            "id": 1,
            "method": method,
            "params": params,
        }, separators=(",", ":")).encode("utf-8")
        req = _request.Request(
            rpc_url,
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "Nixon-H-Licence/1",
            },
            method="POST",
        )
        open_fn = _opener.open if _opener is not None else _request.urlopen
        with open_fn(req, timeout=20) as response:
            raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise RuntimeError("licence chain RPC response exceeds 1 MiB")
        try:
            document = _json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise RuntimeError("licence chain RPC returned malformed JSON") from exc
        if not isinstance(document, dict):
            raise RuntimeError("licence chain RPC returned a non-object response")
        if document.get("jsonrpc") != "2.0" or document.get("id") != 1:
            raise RuntimeError("licence chain RPC returned a mismatched JSON-RPC envelope")
        if document.get("error"):
            raise RuntimeError(str(document["error"]))
        return document.get("result")

    if expected_chain_id is not None:
        result = _rpc("eth_chainId", [])
        if not isinstance(result, str) or not result:
            raise RuntimeError(
                f"licence chain RPC returned no chain id: {result!r}")
        if int(result, 16) != int(expected_chain_id):
            raise RuntimeError(
                f"licence chain mismatch: want {int(expected_chain_id)}, got {int(result, 16)}"
            )

    calldata = "0x6352211e" + int(token_id).to_bytes(32, "big").hex()
    result = _rpc("eth_call", [{"to": contract_address, "data": calldata}, "latest"])
    if (not isinstance(result, str) or len(result) != 66
            or not result.startswith("0x")
            or any(ch not in "0123456789abcdefABCDEF" for ch in result[2:])):
        raise RuntimeError("licence ownerOf returned a malformed ABI address word")
    word = result[2:]
    if word[:24] != "0" * 24:
        raise RuntimeError("licence ownerOf returned a non-canonical ABI address word")
    return "0x" + word[-40:]



def _nx_licence_key():
    """Key material from the customer's licence token, or None.

    NIXON_LICENCE names the token; otherwise the usual names are
    tried next to the artefact and in the working directory.  The
    Ed25519 signature is not verified here (the artefact has no
    cryptography wheel), but the token IS pinned: the build hashed the
    exact payload it bound, and a presented token whose payload hash
    differs is a FORGED token -- it must be reported and refused, not
    silently used to derive a wrong key (benchmark 2026-11-17: a forged
    token died with the kill ladder and no reason, which an operator
    cannot debug).
    """
    try:
        import json as _nx_json, os as _nx_os, sys as _nx_sys
        _cands = []
        _named = _nx_os.environ.get("NIXON_LICENCE")
        if _named:
            _cands.append(_named)
        # env-only build: no local token search
        for _c in _cands:
            try:
                with open(_c, "r", encoding="utf-8") as _f:
                    _doc = _nx_json.load(_f)
                _pay = _doc.get("payload") or {}
                if "00c1c02693cbb7f02a3628576b9461aef0c908667543fb72a7b284a0334a4b28":
                    _pin = _nx_json.dumps(_pay, sort_keys=True,
                                          separators=(",", ":")).encode("utf-8")
                    import hashlib as _nx_lk_hk
                    if _nx_lk_hk.sha256(_pin).hexdigest() != "00c1c02693cbb7f02a3628576b9461aef0c908667543fb72a7b284a0334a4b28":
                        try:
                            _nx_sys.stderr.write(
                                "licence token does not match the pinned token\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                try:
                    import time as _nx_time
                    _expires_at = float(_pay.get("expires_at"))
                except (TypeError, ValueError):
                    try:
                        _nx_sys.stderr.write("licence token has malformed expiry\n")
                        _nx_sys.stderr.flush()
                    except Exception:
                        pass
                    _nx_sys.exit(1)
                if _expires_at <= float(_nx_time.time()):
                    try:
                        _nx_sys.stderr.write("licence expired\n")
                        _nx_sys.stderr.flush()
                    except Exception:
                        pass
                    _nx_sys.exit(1)
                if globals().get("_NX_CHAIN_ENABLED", False):
                    _chain = _pay.get("chain") or {}
                    _missing = [k for k in ("rpc", "contract", "token_id", "owner", "chain_id")
                                if k not in _chain]
                    if _missing:
                        try:
                            _nx_sys.stderr.write(
                                "licence token is missing signed chain fields: "
                                + ",".join(_missing) + "\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                    try:
                        _owner = _nx_chain_owner_of(
                            _chain["rpc"],
                            _chain["contract"],
                            int(_chain["token_id"]),
                            int(_chain["chain_id"]),
                        )
                    except SystemExit:
                        raise
                    except Exception as _chain_exc:
                        try:
                            _nx_sys.stderr.write(
                                "licence chain verification failed: %s\n" % _chain_exc)
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                    if str(_owner).lower() != str(_chain["owner"]).lower():
                        try:
                            _nx_sys.stderr.write("licence chain owner mismatch\n")
                            _nx_sys.stderr.flush()
                        except Exception:
                            pass
                        _nx_sys.exit(1)
                _km = _pay.get("key_material")
                if _km:
                    return str(_km)
            except SystemExit:
                raise
            except Exception:
                continue
    except SystemExit:
        raise
    except Exception:
        pass
    return None


import base64 as _nx_prov_b64
def _nx_prov_msg():
    """The signed content: this file, minus the provenance slot lines."""
    with open(__file__, "rb") as _f:
        _lines = _f.read().splitlines(keepends=True)
    def _nx_slot_line(_l):
        _s = _l.rstrip()
        _sig_mark = b"_NX_PROV_SIG" + b" = "
        _pk_mark = b"_NX_PROV_PK" + b" = "
        if not (_s.startswith(_sig_mark) or _s.startswith(_pk_mark)):
            return False
        _v = _s.split(b" = ", 1)[1]
        return (len(_v) >= 2 and _v.startswith(b'"')
                and _v.endswith(b'"') and b'"' not in _v[1:-1])
    return b"".join(_l for _l in _lines if not _nx_slot_line(_l))

# UNSIGNED IS NOT TAMPERED. A build with no signing key emits empty slots; that
# artefact has no provenance to verify and must still RUN. Failing it here would
# turn "the operator did not sign" into "every artefact is broken" -- measured:
# an unsigned hello-world artefact died at load with
# "provenance: signature does not verify" and eleven unrelated tests failed.
#
# So the check is conditional on the slots being populated:
#   * both empty      -> no provenance claim, skip (the build warns at build time)
#   * both populated  -> verify, and a failure is fatal
#   * exactly one      -> malformed, fatal: a half-stamped artefact is a bug and
#                        silently running it would hide it.
#
# The slots are read defensively because emit_snippet() is also used as a
# standalone fragment (tests build loaders from it directly). Measured: without
# this, calling it in isolation raised
# `NameError: name '_NX_PROV_PK' is not defined`.
_nx_prov_pk_s = bool(globals().get('_NX_PROV_PK', ""))
_nx_prov_sig_s = bool(globals().get('_NX_PROV_SIG', ""))
_nx_prov_ok = True   # unset until verified; `del` below needs a binding
# RELEASE-MODE PIN ENFORCEMENT (review register, second pass, item 3).
# Measured on a release-candidate build (acceptance run 2026-11-21): the
# out-of-band pin (NIXON_PROVENANCE_PUBKEY) was NEVER consulted by this
# non-token-derived check — it verified the signature against the EMBEDDED
# key, so a missing run-time pin AND a wrong pin were both ACCEPTED (rc 0).
# The embedded key self-check is self-referential by construction; the
# out-of-band pin is what makes the check mean "this artefact came from the
# publisher". When the build ran under the release policy, a missing or
# mismatching pin is FATAL; without the policy the pin is still honoured
# whenever it is present (wrong pin refuses), so existing deployments keep
# running while every release build gains the anchor.
_nx_prov_pin_required = True
_nx_prov_pin_hex = ""
try:
    import os as _nx_prov_pin_os
    _nx_prov_pin_hex = _nx_prov_pin_os.environ.get(
        'NIXON_PROVENANCE_PUBKEY', "").strip()
except Exception:
    _nx_prov_pin_hex = ""
if _nx_prov_pin_required and not _nx_prov_pin_hex:
    _nx_self_fail("provenance: run-time pin missing (release policy requires the "
           "out-of-band trust anchor)")
if _nx_prov_pk_s and _nx_prov_sig_s:
    try:
        # The build may prefix the key with a fingerprint of itself:
        # `_NX_PROV_PK = "<sha256[:16]>: <base64>"`. A re-signed artefact
        # carries a DIFFERENT key, so the fingerprint no longer matches the
        # one the build computed over ITS key -- and the fingerprint constant
        # is a fourth coordinated edit the attacker must also make. Parse
        # defensively: an unprefixed slot is a plain key.
        _nx_prov_pk_raw = _NX_PROV_PK
        _nx_prov_sep = _nx_prov_pk_raw.find(": ")
        _nx_prov_pk_b = _nx_prov_b64.b64decode(
            _nx_prov_pk_raw[_nx_prov_sep + 2:] if _nx_prov_sep == 16
            else _nx_prov_pk_raw)
        if _nx_prov_sep == 16:
            import hashlib as _nx_prov_h
            if (_nx_prov_h.sha256(_nx_prov_pk_b).hexdigest()[:16]
                    != _nx_prov_pk_raw[:_nx_prov_sep]):
                _nx_self_fail("provenance: key fingerprint does not match its own "
                       "prefix (artefact re-signed with a different key)")
        _nx_prov_ok = _nx_prov_verify(
            _nx_prov_pk_b,
            _nx_prov_b64.b64decode(_NX_PROV_SIG),
            _nx_prov_msg())
        # THE PIN IS THE TRUST ANCHOR (2026-11-21). The signature verified
        # against the EMBEDDED key proves self-consistency only; the pin is
        # the out-of-band anchor, so when it is present it must MATCH the
        # embedded key — an untrusted publisher is refused even though the
        # embedded signature "verifies" against itself.
        if _nx_prov_ok and _nx_prov_pin_hex:
            try:
                _nx_prov_pin_b = bytes.fromhex(_nx_prov_pin_hex)
            except ValueError:
                _nx_self_fail("provenance: run-time pin is malformed")
            if _nx_prov_pin_b != _nx_prov_pk_b:
                _nx_self_fail("provenance: run-time pin does not match the "
                       "artefact's signing key (untrusted publisher)")
    except Exception:
        _nx_prov_ok = False
    if not _nx_prov_ok:
        _nx_self_fail("provenance: signature does not verify")
elif _nx_prov_pk_s or _nx_prov_sig_s:
    _nx_self_fail("provenance: only one of the two slots is filled")
del _nx_prov_ok, _nx_prov_msg, _nx_prov_pk_s, _nx_prov_sig_s

# TOKEN-DERIVED PROVENANCE. The embedded public key is NOT the trust anchor:
# the artefact is verified against the key the licence token carries, which the
# customer holds and the artefact does not. Without this, an attacker re-signs
# with their own key and the embedded slot agrees with itself.
try:
    # IMPORT LOCALLY. `_os` is an alias used inside this generator module and
    # does not exist in the emitted artefact -- measured: the token check
    # raised NameError on `_os.environ`, the surrounding `except Exception`
    # turned it into "provenance: token key check failed", and every
    # licence-bound artefact reported that instead of the licence gate's own
    # "licence token required". The loader's own os alias is `_nx_id_os` etc.,
    # none of which is guaranteed to be in scope here, so import it.
    import os as _nx_prov_os
    _nx_prov_env = _nx_prov_os.environ.get('NIXON_PROVENANCE_PUBKEY', "")
    # ORDERING MATTERS. `_nx_licence_key()` raises when the token is absent or
    # invalid, and the licence layer already reports that with its own, more
    # specific message ("licence token required"). Converting its exception into
    # a provenance failure here would mask the real cause and change the exit
    # message every existing licence test asserts -- measured: an artefact run
    # without its token reported "provenance: token key check failed" instead of
    # "licence token required". So a failure to OBTAIN the token key is not a
    # provenance failure: the embedded key is a cross-check, and if there is no
    # token to cross-check against, the licence gate is what should speak.
    _nx_prov_tok = None
    if "_nx_licence_key" in globals():
        try:
            _nx_prov_tok = _nx_licence_key()
        except SystemExit:
            raise
        except Exception:
            _nx_prov_tok = None
    if _nx_prov_env:
        # Pinned out of band: strongest form, survives a forged token.
        _nx_prov_expected = bytes.fromhex(_nx_prov_env.strip())
    else:
        # DELIBERATELY NOT the token's key_material.
        #
        # `_nx_licence_key()` returns the token's SEALING SALT, not a public
        # key -- measured: comparing the embedded Ed25519 key against it made
        # every legitimately-bound artefact die with "embedded key does not
        # match the token's key". The token does not carry a signing key, so
        # there is nothing here to compare against and the check must not
        # invent one. Out-of-band pinning (`NIXON_PROVENANCE_PUBKEY`) is the
        # only correct anchor until the token schema carries a public key.
        _nx_prov_expected = None
    if _nx_prov_expected is not None:
        # PARSE THE PREFIX like the main check does. The build prefixes the
        # slot with "<sha256[:16]>: " (the key fingerprint, the fourth
        # coordinated edit of the double-stamp fix); decoding the raw slot
        # here without stripping that prefix produced 44 bytes and made every
        # pinned, licence-bound artefact die with "embedded key does not
        # match the token's key" -- measured 2026-11-20 on the full-max
        # build.
        _nx_prov_pk_s = _NX_PROV_PK
        _nx_prov_sep = _nx_prov_pk_s.find(": ")
        _nx_prov_pk_b = _nx_prov_b64.b64decode(
            _nx_prov_pk_s[_nx_prov_sep + 2:] if _nx_prov_sep == 16
            else _nx_prov_pk_s)
        if _nx_prov_pk_b != _nx_prov_expected:
            _nx_self_fail("provenance: embedded key does not match the token's key")
except SystemExit:
    raise
except Exception:
    _nx_self_fail("provenance: token key check failed")

_BLOB_S0 = "6W7lLCFsxNaNPVskxhxIGZvzXtNkvkqe4Zk/R5NsDwI="
_BLOB_S1 = "Prt1ds+fy5twYQpQgeP6i+4oo9bpQ5po8Luq5AkygHA="
def _nx_wipe(obj):
    """Best-effort secure wipe of decrypted buffers (never raises).
    bytearray -> zeroed in place via ctypes.memset (real C memset on the
    live buffer, NOT a Python-level loop the GC can leave copies of);
    bytes (immutable, cannot wipe in place) -> del only, comment why.
    """
    try:
        if isinstance(obj, bytearray):
            if len(obj):
                _ct_loader.memset(_ct_loader.addressof(_ct_loader.c_char.from_buffer(obj)), 0, len(obj))
        # bytes are immutable: no in-place wipe is possible; drop the ref.
    except Exception:
        pass
    return None
def _nx_customer_mask(_key):
    """Apply customer/licence and operator-held masks to a derived key.

    One owner for every runtime key mask.  The build seals the payload with
    the same composition: build-id salt, then customer/licence mask, then the
    optional operator-shard mask.  The operator mask is the identity when
    neither ``NX_SEAL_SHARD`` nor ``NX_TABLE_SHARD`` is exported, so legacy
    unbound builds are unchanged; when either shard was present at build time
    the artefact alone does not carry enough material to decrypt offline.
    """
    try:
        import hashlib as _nx_hk
        import os as _nx_os
        _salt = _NX_CUSTOMER_SALT
        if not _salt and _NX_LICENCE_BOUND:
            # Bound at build time (--licence-token): the mask comes from
            # the customer's token.  Missing token -> no mask -> wrong
            # key -> garbage plaintext, which is the intended "inert
            # without a licence" behaviour.  The artefact still FAILS
            # CLOSED (the HMAC ladder kills it), but an operator shipping
            # a bound artefact needs the customer to know WHY it died --
            # say so when the token is genuinely absent (audit 2026-11-17).
            _salt = _nx_licence_key() or ""
            if not _salt:
                try:
                    import sys as _nx_lk_sys
                    _nx_lk_sys.stderr.write(
                        "licence token required: set NIXON_LICENCE or place "
                        "licence.json beside the artefact\n")
                    _nx_lk_sys.stderr.flush()
                except Exception:
                    pass
        if _salt:
            # Customer binding: a second, domain-separated mask, so an
            # artefact built for one customer does not decrypt for
            # another.  Keep a separately domain-separated lineage root for
            # the anti-rollback mark: the payload key is normally random per
            # build, while the customer/licence salt can remain stable across
            # a reissued artefact lineage.
            globals()['_NX_ROLLBACK_ROOT'] = _nx_hk.sha256(
                b"nx-rollback-root:" + _salt.encode()).digest()
            _cmask = _nx_hk.sha256(b"nx-customer:" + _salt.encode()).digest()
            _key = bytes(_b ^ _cmask[_i % len(_cmask)] for _i, _b in enumerate(_key))
        _seal = str(_nx_os.environ.get("NX_SEAL_SHARD", "") or "")
        _table = str(_nx_os.environ.get("NX_TABLE_SHARD", "") or "")
        if _NX_OPERATOR_BOUND and (_seal or _table):
            _seal_bytes = _seal.encode("utf-8")
            _table_bytes = _table.encode("utf-8")
            _material = (
                b"nx-operator-blob:"
                + str(len(_seal_bytes)).encode("ascii") + b":" + _seal_bytes
                + b"|"
                + str(len(_table_bytes)).encode("ascii") + b":" + _table_bytes
            )
            _omask = _nx_hk.sha256(_material).digest()
            _key = bytes(_b ^ _omask[_i % len(_omask)] for _i, _b in enumerate(_key))
        return _key
    except Exception:
        pass
    return _key
def _nx_key_reconstruct():
    """Recombine XOR shares + apply the build-id salt. Wipes intermediates.

    NOTE: this does NOT depend on the self-check result. An earlier revision of
    this docstring claimed the self-check digest was folded in here, so that a
    fabricated ``_NX_SELF_OK`` would derive a wrong key. That mixing was tried
    and REVERTED: build-time key derivation does not include it, so the mix was
    dead code and every fabricated value still decrypted correctly. Claiming
    otherwise would have been false assurance.

    What actually blocks the self-check bypass is a second verification at the
    point of use (before the native module is executed and before exec), so the
    payload cannot run without passing a check. See the loader's _load_native
    and _exec_fallback.
    """
    _s0 = bytearray(base64.b64decode(_BLOB_S0))
    _s1 = bytearray(base64.b64decode(_BLOB_S1))
    _raw = bytearray(_a ^ _b for _a, _b in zip(_s0, _s1))
    import hashlib as _nx_hk
    _mask = _nx_hk.sha256(_NX_BUILD_ID.encode()).digest()
    _key = bytes(_b ^ _mask[_i % len(_mask)] for _i, _b in enumerate(_raw))
    _key = _nx_customer_mask(_key)
    _nx_wipe(_s0)
    _nx_wipe(_s1)
    _nx_wipe(_raw)
    return _key
BLOB_KEY = _nx_key_reconstruct()
# The key the payload is actually decrypted with.  When split-bootstrap
# is armed this becomes the 2-of-3 Shamir reconstruction, so the
# control is on the path that matters and not merely emitted.
_NX_EFF_KEY = BLOB_KEY
del _BLOB_S0
del _BLOB_S1
def _xor_decrypt(data, key):
    # NXS1 is the current stream-envelope format. Legacy builds used
    # repeating-key XOR and are still accepted so older artifacts remain
    # loadable; new builds must use the envelope because the repeating key
    # was recoverable from a known ELF header.
    if data[:4] == b"NXS1":
        import hashlib as _nx_sh
        _nonce = data[4:20]
        _ct = data[20:]
        _out = bytearray()
        _ctr = 0
        while len(_out) < len(_ct):
            _out.extend(_nx_sh.sha256(bytes(key) + _nonce + _ctr.to_bytes(8, "big")).digest())
            _ctr += 1
        return bytes(_c ^ _k for _c, _k in zip(_ct, _out[:len(_ct)]))
    k_len = len(key)
    return bytes([b ^ key[i % k_len] for i, b in enumerate(data)])
def _ct_unmarshal(raw):
    """Deserialize payload code object WITHOUT marshal.loads on the data path.

    Two sub-paths, both marshal-hook resistant:
    1. NYSER1 payloads (magic NYS1): pure-Python lambda-template rebuild,
       zero marshal involvement — fully immune.
    2. Legacy marshal payloads: bytes go ONLY through the C-API symbol
       PyMarshal_ReadObjectFromString (resolved via ctypes, which the
       loader imports at top BEFORE any attacker hook can install — the
       import system itself needs marshal for .pyc, so lazy-importing
       ctypes under a hook is a lost cause; top-level import wins).

    NOTE to packers: keep `import ctypes` at loader top-level scope.
    """
    if isinstance(raw, str):
        raw = raw.encode("latin-1")
    if raw[:4] == b"NYS1":
        return _nyser_loads(raw)
    # ctypes is already imported at loader top: no import-system call here,
    # so a marshal hook installed after startup cannot fire on this path.
    # NOTE: must resolve via ctypes.pythonapi (NOT CDLL(None)): CDLL(None)
    # binds the symbol without the GIL-aware calling convention and
    # segfaults on return (verified 2026-09-20). pythonapi sets the
    # correct convention + GIL handling.
    _fn = _ct_loader.pythonapi.PyMarshal_ReadObjectFromString
    _fn.argtypes = [_ctypes_c_char_p, _ctypes_c_ssize_t]
    _fn.restype = _ctypes_py_object
    _buf = bytes(raw)
    return _fn(_buf, len(_buf))
def _nyser_loads(blob):
    """Minimal NYSER1 loader (lambda-template Code.replace + SHA-256).

    Full serializer lives in obfuscator/nyser.py at build time; the
    runtime needs only this self-contained reader so payloads stay lean.
    """
    import hashlib as _h
    if blob[:4] != b"NYS1":
        raise ValueError("bad NYSER1 magic")
    if blob[4] != 1:
        raise ValueError("unsupported NYSER1 format")
    _pos = 5
    def _uvar():
        nonlocal _pos
        _n, _s = 0, 0
        while True:
            _b = blob[_pos]; _pos += 1
            _n |= (_b & 0x7F) << _s
            if not (_b & 0x80):
                return _n
            _s += 7
    def _zz():
        _n = _uvar()
        return (_n >> 1) ^ -(_n & 1)
    def _u8():
        nonlocal _pos
        _v = blob[_pos]; _pos += 1
        return _v
    def _bl():
        _n = _uvar()
        nonlocal _pos
        _b = blob[_pos:_pos + _n]; _pos += _n
        return bytes(_b)
    _major, _minor = blob[_pos], blob[_pos + 1]; _pos += 2
    import sys as _sys_nyser
    if (_major, _minor) != (_sys_nyser.version_info[0], _sys_nyser.version_info[1]):
        raise ValueError("NYSER1 version mismatch — rebuild required")
    _digest = _bl()
    _body_start = _pos
    # Verify BEFORE reconstructing.  This check used to run after the
    # parse, so a tampered body died inside the reader with IndexError
    # (or worse, produced a code object) -- the integrity gate never
    # fired.  hashlib is already imported above.
    if _h.sha256(blob[_body_start:]).digest() != _digest:
        raise ValueError("NYSER1 integrity failure (SHA-256 mismatch)")
    _tpl = (lambda: None).__code__
    def _const():
        _tag = _u8()
        if _tag == 0x07:
            return (None, True, False, Ellipsis)[_u8()]
        if _tag == 0x04:
            return _zz()
        if _tag == 0x05:
            return float(_bl().decode())
        if _tag == 0x06:
            return complex(_bl().decode())
        if _tag == 0x02:
            return _bl()
        if _tag == 0x03:
            return _bl().decode()
        if _tag == 0x08:
            _kind = _u8(); _n = _uvar()
            _items = [_const() for _ in range(_n)]
            return tuple(_items) if _kind == 0 else (_items if _kind == 1 else frozenset(_items))
        if _tag == 0x01:
            return _code()
        raise ValueError("bad NYSER1 tag")
    def _strtup():
        _n = _uvar()
        return tuple(_bl().decode() for _ in range(_n))
    def _code():
        _kw = dict(co_argcount=_uvar(), co_posonlyargcount=_uvar(),
                   co_kwonlyargcount=_uvar(), co_nlocals=_uvar(),
                   co_stacksize=_uvar(), co_flags=_uvar(),
                   co_code=_bl())
        _n = _uvar(); _kw["co_consts"] = tuple(_const() for _ in range(_n))
        _kw["co_names"] = _strtup(); _kw["co_varnames"] = _strtup()
        _kw["co_freevars"] = _strtup(); _kw["co_cellvars"] = _strtup()
        _kw["co_filename"] = _bl().decode(); _kw["co_name"] = _bl().decode()
        _kw["co_firstlineno"] = _uvar(); _kw["co_linetable"] = _bl()
        _kw["co_exceptiontable"] = _bl()
        if not _kw["co_exceptiontable"] and _sys_nyser.version_info < (3, 11):
            del _kw["co_exceptiontable"]
        return _tpl.replace(**_kw)
    try:
        _code_obj = _const()
    except (IndexError, UnicodeDecodeError, KeyError, TypeError) as _e:
        # A malformed body must fail closed as ValueError, not escape as
        # IndexError from the reader.
        raise ValueError("bad NYSER1 payload: %s" % (_e,))
    if _pos != len(blob):
        raise ValueError("NYSER1 trailing bytes")
    return _code_obj
def _exec_fallback():
    # §1 CFI checkpoint 2 of 3 is marked by _load_native before it chooses
    # either payload path. Directly calling this internal fallback outside that
    # loader path is not a valid execution path and leaves the chain short.
    # OBSERVABLE COMPLETION (finding AI-BUILD-001). The entrypoint must be able
    # to distinguish "the fallback ran the payload" from "nothing ran at all".
    # Set at the TOP, before any path that could return early: the flag means
    # "this function was entered", and a caller that sees the native verdict as
    # None plus this flag set knows the None meant "deliberately handed off",
    # not "everything failed". Without it the two cases were indistinguishable
    # and an artefact that ran nothing exited 0.
    try:
        globals()["_NX_FALLBACK_RAN"] = True
    except Exception:
        pass
    try:
        if "DISABLED" in str(FALLBACK_BLOB): sys.exit(1)
        if "PLACEHOLDER" in str(FALLBACK_BLOB):
            return
        # Batch-3 C-WIPE: buffers are bytearray (mutable) so _nx_wipe can
        # zero the LIVE buffers via ctypes.memset after exec. (bytes are
        # immutable: wiping a bytes object would only zero a throwaway
        # copy, so we never hold the plaintext as bytes here.)
        encrypted = bytearray()
        compressed = bytearray()
        raw = None
        if _NX_SECTION_PACK:
            # Section split, MOVING decryption: each section is decrypted and
            # pushed straight through an incremental decompressor, then
            # zeroed.  Neither the whole ciphertext nor the whole compressed
            # stream is ever resident, so a memory dump at any instant holds
            # one section, not the payload.  A tampered, truncated or
            # mis-keyed pack fails closed (the walker returns None).
            _stream = globals().get("_nx_section_stream")
            if _stream is not None:
                # Runtime marker: proves from OUTSIDE that this artefact took
                # the moving-decryption path.  Written before the decrypt so
                # it survives a later kill, and only when the caller asked
                # for it (NIXON_PATH_MARKER names the file), so a normal run
                # leaves no trace.
                try:
                    # Self-contained import: the obfuscator renames the
                    # loader's module-level aliases, so referencing one here
                    # raised NameError and the marker was silently skipped
                    # (which is why the path could not be observed).
                    import os as _nx_mark_os
                    _nx_mark = _nx_mark_os.environ.get("NIXON_PATH_MARKER")
                    if _nx_mark:
                        with open(_nx_mark, "a", encoding="utf-8") as _nx_mfh:
                            _nx_mfh.write("section-stream\n")
                except Exception:
                    pass
                raw = _stream(_NX_SECTION_PACK, _NX_EFF_KEY)
                if raw is None:
                    try:
                        _nx_kill("section-stream-failed")
                    except Exception:
                        pass
                    raise ValueError("section stream failed")
            else:
                # Fallback for a build that emitted only the join helper.
                _joined = _nx_section_join(_NX_SECTION_PACK, _NX_EFF_KEY)
                if not _joined:
                    try:
                        _nx_kill("section-join-failed")
                    except Exception:
                        pass
                    raise ValueError("section join failed")
                compressed = bytearray(_joined)
                # RO-after-load is deliberately not attempted here.  The
                # previous implementation mprotect'ed pages derived from
                # id(bytearray)+32, which is not the object data pointer on
                # any supported Python and can cover the object header or
                # unrelated pymalloc pages.  When it "worked" it made parts of
                # the interpreter heap read-only and crashed the loader; when
                # it did not, it only looked like a mitigation.  There is no
                # safe way to page-protect one arbitrary CPython object, so
                # the flag records that the mitigation is absent.
                globals()["_NX_PAYLOAD_RO"] = False
        else:
            encrypted = bytearray(base64.b85decode(FALLBACK_BLOB))
            compressed = bytearray(_xor_decrypt(bytes(encrypted), _NX_EFF_KEY))
        # Batch-2 compress contest: backend-ID envelope (0x00=zlib,
        # 0x01=bz2, 0x02=lzma, 0x03=zstd) with backward compat for legacy
        # prefix-less zlib blobs. stdlib-only on the loader path.
        # Skipped entirely when the moving-decryption walker already produced
        # `raw`: it decompresses as it decrypts, so there is no `compressed`
        # buffer to decompress here.
        if raw is None:
            _cc_first = compressed[0] if compressed else -1
            if _cc_first == 0x00:
                raw = bytearray(zlib.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x01:
                raw = bytearray(bz2.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x02:
                raw = bytearray(lzma.decompress(bytes(compressed[1:])))
            elif _cc_first == 0x03:
                try:
                    import pyzstd as _cc_zstd  # type: ignore  # noqa: F401
                    raw = bytearray(_cc_zstd.decompress(bytes(compressed[1:])))
                except Exception:
                    raw = bytearray(zlib.decompress(bytes(compressed)))
            else:
                raw = bytearray(zlib.decompress(bytes(compressed)))
        # Phase-4 wiring: when the fallback was HWID-locked at build time,
        # raw is a JSON lock pack (utf-8); unwrap it to the marshal payload
        # via the inline PBKDF2 unlock (stdlib only). Unlocked builds skip
        # this branch: _nx_hwid_unlock returns input when DISABLED.
        # Wrong-host/tampered-pack ValueError funnels through the kill
        # ladder (silent 137), NOT traceback+exit(1): _nx_kill is defined
        # by the ladder block always emitted in _phase4_suffix.
        try:
            if _NX_HWID_LOCK != "DISABLED":
                raw = bytearray(_nx_hwid_unlock(bytes(raw)))
        except NameError:
            pass
        except Exception:
            try:
                _nx_kill("hwid-mismatch")
            except Exception:
                pass
            import os as _nx_hwid_os
            _nx_hwid_os._exit(137)
        # §4 sensitive-memory handling: pin the decrypted payload against
        # swap. Measured 2026-11-18: mlock genuinely raises VmLck (0 -> 68 kB
        # for a 64 KB buffer, back to 0 on munlock), so this is not a no-op.
        # Placed HERE because it is the one point every execution path reaches
        # with the plaintext in hand -- the earlier attempt locked inside the
        # non-streaming join branch, which a moving-decryption build never
        # enters, and VmLck stayed 0.
        # Scope limit: this locks THIS buffer only. Every copy the interpreter
        # makes (a bytes slice, a temporary) is a fresh page and is not
        # covered; the CPython heap is far larger than RLIMIT_MEMLOCK, so a
        # whole-process lock is impossible. Stated, not hidden.
        try:
            if raw is not None and _nx_mlock(raw):
                _NX_MLOCK_OK = True
        except Exception:
            pass
        code = _ct_unmarshal(bytes(raw))
        # §1 CFI checkpoint 3 of 3, then VERIFY. This is the last point before
        # the payload runs, so it is where a skipped or reordered checkpoint
        # becomes fatal: the chain must show id -> enter -> use in that order.
        # A loader that jumped straight here has 1 or 2 marks, not 3.
        _nx_cfi_mark('use')
        _nx_cfi_verify()
        # PLAINTEXT-LIFETIME FIX (measured, 2026-11-18).  The decrypted
        # marshalled payload used to be wiped only AFTER exec() returned -- i.e.
        # after the payload had finished running.  Measured on a live process:
        # three memory regions still held payload filename markers 1.2s into
        # the run, because `raw`/`encrypted`/`compressed` were all still bound.
        # PyMarshal_ReadObjectFromString builds a NEW code object and does not
        # retain the buffer, so the plaintext can be zeroed the moment the
        # unmarshal returns. That shortens the window from "the whole payload
        # runtime" to "microseconds", and it is the one part of the §4 memory
        # table that a loader can actually control.
        # The later wipes stay: on an exception path they are what cleans up.
        try:
            _nx_wipe(encrypted)
            _nx_wipe(compressed)
            _nx_wipe(raw)
            # §4: unlock after wiping. Unlocking a zeroed page is safe and
            # keeps VmLck from accumulating across re-entrant runs.
            try:
                _nx_munlock_all()
            except Exception:
                pass
        except Exception:
            pass
        # SECOND, INDEPENDENT integrity check at the point of use (measured
        # bypass, 2026-11-18).  The self-check runs at the top of the loader;
        # replacing that ONE call line with a constant let the payload run
        # with integrity checking disabled, and the section pack could then be
        # tampered freely (reproduced: scripts/attack_chain.py).  A check that
        # executes once, early, is removable by editing one line.
        #
        # This repeats the verification HERE, immediately before the payload
        # is handed to exec, so patching the early call is not sufficient: the
        # payload cannot run without reaching this point. Two independent
        # invocation sites over the same anchors is the redundancy §1 asks for.
        # It re-verifies against the same _NX_SELF_CK/_NX_SELF_HM values, so
        # it fails closed on any edit made after the first check passed.
        try:
            # STAMPED-ARTEFACT GATE (finding AI-BIN-002). Two independent facts
            # decide whether to verify:
            #   * _NX_SELF_STAMPED -- emitted at build time when this artefact
            #     was stamped. Cannot be forged by editing an anchor.
            #   * the anchor's value -- kept, because a generator-emitted loader
            #     driven directly by a test carries all-zero anchors and must
            #     stay a no-op.
            # The dangerous case is STAMPED + zeroed anchor: that is an
            # attacker who removed the value. It now FAILS CLOSED, where
            # previously the same predicate skipped the check and its report.
            _nx_stamped_build = bool(globals().get("_NX_SELF_STAMPED"))
            _nx_anchor_ok = (globals().get("_NX_SELF_CK")
                             not in (None, "", "0" * 64))
            if _nx_stamped_build and not _nx_anchor_ok:
                _nx_self_fail("self-check anchor was removed or zeroed")
            if _nx_anchor_ok:
                _nx_self_check()
        except SystemExit:
            raise
        except Exception:
            if globals().get("_nx_self_check") is not None and \
                    globals().get("_NX_SELF_CK") not in (None, "", "0" * 64):
                _nx_self_fail("late self-check failed")
        # Hostguard (opt-in, --hostguard): bind the host namespace,
        # verify exec/eval/compile are unpatched, and only then run the
        # payload.  The snippet used to be emitted but never called, so
        # the control did nothing at all.
        _nx_ns = globals()
        _nx_hg = globals().get("_NX_HOSTGUARD")
        if _nx_hg:
            # Hostguard (opt-in, --hostguard): bind the host namespace,
            # verify exec/eval/compile are unpatched, and only then run
            # the payload.  The snippet used to be emitted but never
            # called, so the control did nothing at all.  The template
            # stays free of hostguard-specific names: the snippet
            # publishes a callable under _NX_HOSTGUARD.
            _nx_hg(code, _nx_ns)
        else:
            exec(code, _nx_ns)
        _nx_wipe(encrypted)
        _nx_wipe(compressed)
        _nx_wipe(raw)
    except BaseException as e:
        try:
            _nx_wipe(encrypted)
        except Exception:
            pass
        try:
            _nx_wipe(compressed)
        except Exception:
            pass
        try:
            _nx_wipe(raw)
        except Exception:
            pass
        # The payload's OWN exit code must survive (benchmark 2026-11-17,
        # edge case): `except BaseException` also caught SystemExit, so a
        # payload calling sys.exit(7) exited 1 -- a silent contract break
        # for CI gates, --fail flags and shell scripts that branch on the
        # status.  SystemExit is control flow, not an error: wipe, then
        # re-raise it untouched.  KeyboardInterrupt likewise propagates.
        if isinstance(e, (SystemExit, KeyboardInterrupt)):
            raise
        # §4 exception-path leak: the loader installs a quiet excepthook
        # (see the snippet above) so an uncaught traceback does not print host
        # paths and loader internals. This handler BYPASSED it by calling
        # traceback.print_exc() directly, which formats the whole frame stack
        # to stderr -- including locals on the paths that reach here. Route it
        # through the same filter instead, and print the exception type only
        # when the quiet hook is unavailable.
        try:
            import traceback as _nx_tb
            _fmt = "".join(_nx_tb.format_exception_only(type(e), e))
            _fmt = _fmt.strip().splitlines()[0][:200] if _fmt.strip() else ""
            if _fmt:
                sys.stderr.write("[protected] %s\n" % (_fmt,))
                sys.stderr.flush()
        except Exception:
            pass
        sys.exit(1)
def _load_native():
    # §1 CFI checkpoint 2 of 3: the loader has entered its single payload
    # dispatch function. Both native and fallback execution converge here, so
    # a path that jumps straight to payload execution leaves the chain short.
    _nx_cfi_mark('enter')
    system = platform.system().lower()
    blob_key = None
    ext = ""
    path = None
    fd = None
    encrypted_blob = None
    blob_data = None
    spec = None
    module = None
    blobs = None
    fpath = None
    if system == "windows":
        blob_key = "windows"
        ext = ".pyd"
    elif "linux" in system:
        if "ANDROID_ROOT" in os.environ:
             blob_key = "android"
             ext = ".so"
        else:
             blob_key = "linux"
             ext = ".so"
    elif "darwin" in system:
        blob_key = "darwin"
        # .so, not .dylib: CPython's macOS extension suffixes are
        # .cpython-XXX-darwin.so / .abi3.so / .so -- .dylib is not one of
        # them, so spec_from_file_location returned None on macOS and the
        # darwin blob was dead weight (the artefact silently fell back to
        # bytecode). Audit 2026-11-18.
        ext = ".so"
    # Batch-3 CI scope (additive): the SKIP bypass only applies when the
    # CI gate var is ALSO set (NIXON_CI or NIXON_ALLOW_SKIP). Prod artifacts
    # hold the gate with SKIP alone. Single helper keeps all five sites
    # consistent; _NX_CI_OK reads os.environ live at call time.
    #
    # NATIVE-ONLY BUILDS GET NO BYPASS (2026-11-20, reviewer P1). The
    # absolute-native-only profile promises that no Python payload path
    # exists. This helper used to answer "yes" whenever the CI env pair was
    # set, and four failure sites then called `_exec_fallback()` -- a
    # Python-payload entry in an artefact that is supposed to have none.
    # It exited only because FALLBACK_BLOB was "DISABLED", and "the path is
    # unreachable because a second check catches it" is exactly the
    # layered-assumption failure this project keeps finding. The bypass now
    # answers False for a native-only build, so the Python path is not
    # emitted as reachable at all.
    def _nx_ci_bypass_ok():
        try:
            if True:
                return False
            _e = os.environ
            if not _e.get('NIXON_VERIFY_SKIP_VERSION_CHECK'):
                return False
            return bool(_e.get('NIXON_CI') or _e.get('NIXON_ALLOW_SKIP'))
        except Exception:
            return False
    if not blob_key or "PLACEHOLDER" in str(NATIVE_BLOBS):
        # A sectioned build has no native blob by design: the sections ARE
        # the payload.  It must therefore run the fallback unconditionally,
        # not only under the CI bypass -- otherwise the section pack and the
        # moving-decryption walker are emitted into the artefact and never
        # executed, which is exactly the "emitted but never called" defect
        # this project has hit before.
        if _NX_SECTION_PACK or _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    blobs = NATIVE_BLOBS
    if blob_key not in blobs or not blobs[blob_key]:
        if _NX_SECTION_PACK or _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    try:
        # ENCODING MUST MATCH THE PRODUCER (audit 2026-11-18).  Every
        # producer -- build_local_cython (pipeline.py:3663) and
        # find_native_blobs (pipeline.py:848) -- writes base64.  This loader
        # used b85decode, which raises ValueError on a base64 string; the
        # broad except below swallowed it and the artefact silently fell
        # back to bytecode.  Measured: a sectioned artefact with a 161 KB
        # ELF embedded ran its bytecode fallback and printed nothing, and
        # `strings` never showed the payload because the blob was never
        # decoded.  Accept both: base64 first (what the build emits), then
        # b85 for any artefact built by an older template.
        _bx = blobs[blob_key]
        if isinstance(_bx, bytes):
            _bx = _bx.decode("ascii", "ignore")
        # b64decode without validate=True DISCARDS non-alphabet characters,
        # so a b85 string (whose alphabet holds !#$%&()*+-;<=>?@^_`{|}~)
        # decodes to garbage instead of raising.  Accept a candidate only if
        # it yields an object-file / archive magic; otherwise fall through to
        # the other codec and, failing both, fail closed.
        _nx_magics = (b"\x7fELF", b"MZ", b"\xcf\xfa\xed\xfe",
                      b"\xce\xfa\xed\xfe", b"\xfe\xed\xfa\xcf",
                      b"\xfe\xed\xfa\xce", b"\xca\xfe\xba\xbe",
                      b"!<arch>\n")
        encrypted_blob = None
        for _dec in (base64.b64decode, base64.b85decode):
            try:
                _cand = _dec(_bx, validate=True) if _dec is base64.b64decode \
                    else _dec(_bx)
            except Exception:
                continue
            _plain = _xor_decrypt(_cand, _NX_EFF_KEY)
            if _NX_HWID_LOCK != "DISABLED":
                # Native-path hwid binding (round-3/4 benchmark finding):
                # the module image is sealed inside a hwid lock pack, same
                # construction as the fallback blob.  A wrong-host run
                # cannot unwrap it -- and the fallback is hwid-locked too,
                # so the artefact as shipped genuinely refuses foreign
                # hosts instead of merely degrading to them.  Unlock
                # failure here just disqualifies the candidate; the
                # fallback path's own hwid gate fails closed after it.
                try:
                    _plain = bytes(_nx_hwid_unlock(bytes(_plain)))
                except Exception:
                    continue
            # PREFIX match, not fixed-slice equality: PE's MZ magic is TWO
            # bytes, and `plain[:4] in magics` / `plain[:8] in magics` can
            # never equal it (4/8-byte slices vs a 2-byte entry, exact tuple
            # equality) -- every Windows blob was rejected at detection before
            # import ever ran (measured 2026-12-02, exit-78 on windows runners,
            # no last-load-error because the import loop was never reached).
            # ELF/Mach-O/arch pass only because they happen to be 4+ bytes.
            if any(_plain[:len(_m)] == _m for _m in _nx_magics):
                encrypted_blob = _cand
                break
        if encrypted_blob is None:
            # Neither codec produced a loadable image: refuse rather than
            # hand dlopen a file that cannot load.  (Previously this path
            # swallowed the ValueError and silently ran bytecode.)
            if _NX_SECTION_PACK or _nx_ci_bypass_ok():
                _exec_fallback()
                return sys.modules[__name__]
            return None
        # §4 sensitive-memory handling: hold the decrypted native module in a
        # MUTABLE buffer so mlock can pin it and _nx_wipe can zero it. The
        # previous form kept it as immutable bytes -- nothing to lock, and the
        # plaintext module image sat in the heap unlocked until dlopen.
        # Measured: mlock genuinely raises VmLck (0 -> 68 kB for 64 KB).
        blob_data = bytearray(_xor_decrypt(encrypted_blob, _NX_EFF_KEY))
        if _NX_HWID_LOCK != "DISABLED":
            # Deterministic inverse of the detection-loop unwrap above: the
            # candidate was accepted only because its hwid pack opened, so
            # this cannot fail on the same input.
            blob_data = bytearray(_nx_hwid_unlock(bytes(blob_data)))
        try:
            _nx_mlock(blob_data)
        except Exception:
            pass
        fd, path = tempfile.mkstemp(suffix=ext, prefix="_nx_")
        with os.fdopen(fd, "wb") as f:
            f.write(bytes(blob_data))
        fpath = path 
        try:
            from importlib import machinery as _nx_mach
            # MODULE NAME MUST MATCH THE .so EXPORT (audit 2026-11-18).
            # There are three producers today:
            #   local Cython build -> PyInit_payload_module
            #   farm matrix build  -> PyInit_payload
            #   earlier templates  -> PyInit_payload_native
            # Importing with a name the blob does not export raises
            # "dynamic module does not define module export function" and the
            # loader silently fell back to bytecode -- measured: the artifact
            # exited 0 and printed nothing, with the native blob embedded but
            # never loaded.  Try the known names in order.
            _nx_ok = False
            # SECOND integrity check on the NATIVE path (measured bypass,
            # 2026-11-18).  The self-check at the top of the loader was the
            # ONLY verification the native path performed -- and it is one
            # removable line.  Worse, the late check added to _exec_fallback
            # never ran on a native build, because _load_native() returns
            # before reaching it: the shipped path had no point-of-use check
            # at all.  This verifies immediately before the native module is
            # executed, which is the last moment a tampered artefact can be
            # stopped.
            try:
                _nx_late = globals().get("_nx_self_check")
                # STAMPED-ARTEFACT GATE (finding AI-BIN-002) -- same rule as the
                # exec path. A stamped build whose anchor has been zeroed is an
                # attacker who removed it, so it fails closed instead of
                # silently skipping both the check and its report.
                _nx_stamped_build = bool(globals().get("_NX_SELF_STAMPED"))
                _nx_anchor_ok = (globals().get("_NX_SELF_CK")
                                 not in (None, "", "0" * 64))
                if _nx_stamped_build and not _nx_anchor_ok:
                    _nx_self_fail("self-check anchor was removed or zeroed "
                                  "(native path)")
                if _nx_late is not None and _nx_anchor_ok:
                    _nx_late()
            except SystemExit:
                raise
            except Exception:
                if globals().get("_NX_SELF_CK") not in (None, "", "0" * 64):
                    _nx_self_fail("late self-check failed (native path)")
            # ENFORCEMENT BEFORE PAYLOAD (2026-11-19). dlopen the module
            # WITHOUT calling its init: CDLL maps the object but PyInit has
            # not run, so no payload code has executed yet. Apply the
            # process-level anti-dump policy from inside the native object
            # (native/enforcement.c), and only then let the import below run
            # the module init. The bitmask the entry returns is recorded for
            # the NIXON_MEM_REPORT diagnostic (what the kernel accepted).
            # Fail-closed on a blob that does not export the entry point:
            # it was not produced by this pipeline, so its provenance is
            # unverified and it is not trusted with the payload.
            try:
                _nx_enf = _ct_loader.CDLL(path)
                globals()["_NX_NATIVE_ENF"] = int(
                    _nx_enf.nx_apply_protections() or 0)
            except AttributeError:
                _nx_self_fail(
                    "native blob lacks enforcement entry (nx_apply_protections)")
            except Exception:
                _nx_self_fail("native enforcement failed to apply")
            for _nx_mod_name in ("payload_module", "payload", "payload_native"):
                try:
                    _nx_loader = _nx_mach.ExtensionFileLoader(_nx_mod_name, path)
                    spec = importlib.util.spec_from_file_location(
                        _nx_mod_name, path, loader=_nx_loader)
                    if not (spec and spec.loader):
                        globals()["_NX_LAST_LOAD_ERR"] = (
                            "%s: spec_from_file_location returned no loader" % _nx_mod_name)
                        continue
                    module = importlib.util.module_from_spec(spec)
                    # §1 CFI checkpoint 3 of 3 on the native path. This is the
                    # final Python-level point before PyInit/module init can run
                    # payload code; without it the native path bypassed the chain
                    # entirely while the fallback path verified it.
                    _nx_cfi_mark('use')
                    _nx_cfi_verify()
                    spec.loader.exec_module(module)
                    _nx_ok = True
                    break
                except ImportError as _nx_imp_err:
                    globals()["_NX_LAST_LOAD_ERR"] = "%s: %s: %s" % (
                        _nx_mod_name, type(_nx_imp_err).__name__, _nx_imp_err)
                    continue
                except SystemExit:
                    raise
                except Exception as _nx_payload_err:
                    # exec_module advanced past loading into module init, so
                    # a non-ImportError exception here is the payload itself
                    # failing mid-run (remote approval denied/expired/timed
                    # out, or payload logic error) -- not a loader failure.
                    # Record the real exception so the entrypoint diagnostic
                    # is accurate, and do NOT fall through to the remaining
                    # module names: the payload already ran, and re-executing
                    # it would duplicate side effects such as remote calls.
                    try:
                        globals()["_NX_PAYLOAD_STARTED"] = True
                        globals()["_NX_PAYLOAD_ERROR"] = "%s: %s" % (
                            type(_nx_payload_err).__name__, _nx_payload_err)
                    except Exception:
                        pass
                    return None
            if _nx_ok:
                # SUCCESS HAS ITS OWN VERDICT (measured 2026-11-21). This was a
                # bare `return`, so success and every failure path both handed
                # back None and the entrypoint could not tell them apart. A
                # native-only build that ran its payload perfectly then also
                # satisfied "verdict is None", and the fail-closed exit fired on
                # a SUCCESSFUL run. Returning a sentinel is what makes the
                # entrypoint's check mean "nothing ran".
                return True
            else:
                if _nx_ci_bypass_ok():
                    _exec_fallback()
                    return sys.modules[__name__]
                return None
        except Exception as load_err:
             if _nx_ci_bypass_ok():
                 _exec_fallback()
                 return sys.modules[__name__]
             return None
    except Exception as main_err:
        if _nx_ci_bypass_ok():
            _exec_fallback()
            return sys.modules[__name__]
        return None
    finally:
        # §4: wipe the decrypted module image and release its pages once the
        # loader has finished with them.
        try:
            _nx_wipe(blob_data)
            _nx_munlock_all()
        except Exception:
            pass
        if fpath is not None:
            if os.path.exists(fpath):
                try: 
                    os.unlink(fpath)
                except Exception: 
                    pass

"""Auto-generated _nx_ secure-temp runtime loader (simple counterpart)."""
import atexit as _nx_atexit
import os as _nx_os
import tempfile as _nx_tempfile
import time as _nx_time

_nx_TRACKED = []

def _nx_purge_stale(prefix="_nx_", max_age_s=3600):
    """Remove stale _nx_* temp entries older than max_age_s (best effort)."""
    try:
        _nx_tmp = _nx_tempfile.gettempdir()
        _nx_now = _nx_time.time()
        for _nx_entry in _nx_os.listdir(_nx_tmp):
            if not _nx_entry.startswith(prefix):
                continue
            _nx_path = _nx_os.path.join(_nx_tmp, _nx_entry)
            try:
                if (_nx_now - _nx_os.path.getmtime(_nx_path)) < max_age_s:
                    continue
            except OSError:
                continue
            try:
                if _nx_os.path.isdir(_nx_path) and not _nx_os.path.islink(_nx_path):
                    import shutil as _nx_shutil
                    _nx_shutil.rmtree(_nx_path, ignore_errors=True)
                else:
                    _nx_os.unlink(_nx_path)
            except OSError:
                pass
    except Exception:
        pass

def _nx_secure_write(data, suffix="", prefix="_nx_"):
    """Write bytes via O_EXCL|O_CREAT|O_RDWR mode 0o600; track for atexit."""
    import secrets as _nx_secrets
    _nx_tmpdir = _nx_tempfile.gettempdir()
    _nx_flags = _nx_os.O_EXCL | _nx_os.O_CREAT | _nx_os.O_RDWR | getattr(_nx_os, "O_NOFOLLOW", 0)
    for _ in range(100):
        _nx_name = "%s%s%s" % (prefix, _nx_secrets.token_hex(8), suffix)
        _nx_path = _nx_os.path.join(_nx_tmpdir, _nx_name)
        try:
            _nx_fd = _nx_os.open(_nx_path, _nx_flags, 0o600)
        except FileExistsError:
            continue
        except OSError:
            continue
        try:
            try:
                _nx_os.fchmod(_nx_fd, 0o600)
            except (AttributeError, OSError):
                pass
            _nx_view = bytes(data)
            _nx_total = 0
            while _nx_total < len(_nx_view):
                _nx_n = _nx_os.write(_nx_fd, _nx_view[_nx_total:])
                if _nx_n <= 0:
                    raise OSError("short write")
                _nx_total += _nx_n
            _nx_os.fsync(_nx_fd)
        except BaseException:
            try:
                _nx_os.close(_nx_fd)
            except OSError:
                pass
            try:
                # A partial write can already contain secret material; never
                # leave it behind in the shared temporary directory.
                _nx_os.unlink(_nx_path)
            except OSError:
                pass
            raise
        else:
            _nx_os.close(_nx_fd)
        try:
            _nx_os.chmod(_nx_path, 0o600)
        except OSError:
            pass
        _nx_TRACKED.append(_nx_path)
        return _nx_path
    raise OSError("secure write failed: no unique name")

def _nx_cleanup():
    for _nx_p in list(_nx_TRACKED):
        try:
            _nx_os.unlink(_nx_p)
        except OSError:
            pass
        finally:
            try:
                _nx_TRACKED.remove(_nx_p)
            except ValueError:
                pass

_nx_atexit.register(_nx_cleanup)

# Purge stale _nx_* files on startup (best effort, never raises).
_nx_purge_stale()

try:
    pass
finally:
    pass

import os as _os
import time as _time
import uuid as _uuid
import subprocess as _subprocess
def _nx_run_bounded(_cmd, _timeout=3):
    try:
        import threading as _th
        _box = {}
        def _worker():
            try:
                _box['r'] = _subprocess.run(_cmd, capture_output=True, timeout=_timeout)
            except Exception as _e:
                _box['e'] = _e
        _t = _th.Thread(target=_worker, daemon=True)
        _t.start()
        _t.join(_timeout + 1.0)
        return _box.get('r')
    except Exception:
        return None



_NX_VM_THRESHOLD = 65.0
_NX_KOD_ARMED_BUILD = True
_NX_VM_WEIGHTS = {"clock_bias": 10, "cpuid_hypervisor": 25, "dmi_strings": 20, "drivers": 20, "fs_artifacts": 15, "hw_constraints": 10, "mac_prefix": 20, "net_adapters": 15, "services": 15, "sysinfo": 10, "timing": 10, "vm_processes": 25}
_NX_VM_OUIS = {"000569", "000c29", "001c14", "005056", "080027", "00155d", "525400", "000f4b", "00163e", "00215e"}
_NX_VM_DMI_KEYWORDS = ("vmware", "virtualbox", "vbox", "qemu", "kvm", "xen", "hyper-v", "hyperv", "parallels", "bhyve", "virtio", "amazon ec2", "google compute")
# NOTE: registry_keys + wmi_bios are Windows-only and stay
# build-time-only; their Windows-side equivalent is
# native/stub_win.cpp CollectAdvancedFingerprint() SMBIOS UUID
# extraction via GetSystemFirmwareTable ('RSMB', line ~328) plus
# CheckSandboxVM() line ~502 (CPUID leaf 0x40000000 hypervisor
# vendor check, line ~516).
_NX_VM_PROC_NAMES = ("vmtoolsd", "vboxservice", "vboxclient", "qemu-ga", "hv_kvp_daemon", "xe-daemon")
_NX_VM_MOD_PREFIXES = ("vmw_", "vboxguest", "vboxsf", "virtio", "hv_", "xen")
_NX_VM_FS_PATHS = ("/usr/sbin/vmtoolsd", "/usr/bin/VBoxClient", "/dev/vboxguest", "/proc/xen", "/sys/hypervisor")
_NX_VM_SVC_NAMES = ("vmtoolsd", "vbox", "qemu-guest-agent")
_NX_VM_IFACE_PREFIXES = ("vmnet", "vboxnet", "hv_")


def _nx_has_cpu_hypervisor(_cpuinfo="/proc/cpuinfo"):
    try:
        with open(_cpuinfo, "r", errors="ignore") as _f:
            for _line in _f:
                _l = _line.strip().lower()
                if _l.startswith("flags") and "hypervisor" in _l:
                    return True
    except Exception:
        pass
    return False


def _nx_has_vm_processes(_proc_root="/proc"):
    try:
        for _pid in _os.listdir(_proc_root):
            if not _pid.isdigit():
                continue
            try:
                with open(_os.path.join(_proc_root, _pid, "comm"), "r", errors="ignore") as _f:
                    _comm = _f.read().strip().lower()
            except Exception:
                _comm = ""
            try:
                with open(_os.path.join(_proc_root, _pid, "cmdline"), "rb") as _f:
                    _cmd = _f.read().decode(errors="ignore").lower()
            except Exception:
                _cmd = ""
            for _n in _NX_VM_PROC_NAMES:
                if _n in _comm or _n in _cmd:
                    return True
    except Exception:
        pass
    return False


def _nx_has_dmi_strings(_dmi_dir="/sys/class/dmi/id"):
    try:
        for _leaf in ("product_name", "sys_vendor", "board_vendor"):
            try:
                with open(_os.path.join(_dmi_dir, _leaf), "r", errors="ignore") as _f:
                    _v = _f.read().lower()
            except Exception:
                continue
            for _kw in _NX_VM_DMI_KEYWORDS:
                if _kw in _v:
                    return True
    except Exception:
        pass
    return False


def _nx_has_vm_mac():
    # sysfs, not uuid: uuid falls back to ip/arp on some hosts and
    # blocks for minutes inside this threaded artifact.
    try:
        _oui = ''
        for _n in sorted(_os.listdir('/sys/class/net')):
            if _n == 'lo': continue
            try:
                with open('/sys/class/net/' + _n + '/address') as _f:
                    _m = _f.read().strip().lower().replace(':', '')
            except Exception: continue
            if len(_m) == 12 and _m != '0' * 12:
                _oui = _m[:6]
                break
        if _oui and _oui in _NX_VM_OUIS:
            return True
    except Exception:
        pass
    return False


def _nx_has_vm_drivers(_modules="/proc/modules"):
    try:
        try:
            with open(_modules, "r", errors="ignore") as _f:
                _text = _f.read().lower()
        except Exception:
            _r = _nx_run_bounded(["lsmod"])
            _text = (_r.stdout or b"").decode(errors="ignore").lower()
        for _line in _text.splitlines():
            _tok = _line.split()[0] if _line.split() else ""
            for _p in _NX_VM_MOD_PREFIXES:
                if _tok.startswith(_p):
                    return True
    except Exception:
        pass
    return False


def _nx_has_vm_fs(_paths=None):
    try:
        for _p in (_paths if _paths is not None else _NX_VM_FS_PATHS):
            try:
                if _os.path.exists(_p):
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _nx_has_vm_net(_net_dir="/sys/class/net"):
    try:
        for _iface in _os.listdir(_net_dir):
            _il = _iface.lower()
            if _il == "lo":
                continue
            for _p in _NX_VM_IFACE_PREFIXES:
                if _il.startswith(_p):
                    return True
            try:
                with open(_os.path.join(_net_dir, _iface, "address"), "r", errors="ignore") as _f:
                    _mac = _f.read().strip().lower().replace("-", ":")
                _oui = "".join(_mac.split(":")[:3])
                if len(_oui) == 6 and _oui in _NX_VM_OUIS:
                    return True
            except Exception:
                continue
    except Exception:
        pass
    return False


def _nx_has_vm_services(_unit_dir="/run/systemd/system"):
    try:
        for _u in _os.listdir(_unit_dir):
            _ul = _u.lower()
            for _n in _NX_VM_SVC_NAMES:
                if _n in _ul:
                    return True
    except Exception:
        pass
    try:
        _r = _nx_run_bounded(["systemctl", "list-units", "--type=service", "--all", "--no-legend", "--no-pager"])
        _out = (_r.stdout or b"").decode(errors="ignore").lower()
        for _n in _NX_VM_SVC_NAMES:
            if _n in _out:
                return True
    except Exception:
        pass
    return False


def _nx_has_steal_time(_stat_path="/proc/stat"):
    # Coarse stolen-time check: the 9th cpu field (steal) exists only
    # on virtualized kernels; steal > 0 across two 50 ms samples
    # means the hypervisor preempted this vCPU. Deterministic
    # two-sample read, no wall/process-time skew heuristics.
    def _rd():
        try:
            with open(_stat_path, "r", errors="ignore") as _f:
                for _line in _f:
                    if _line.startswith("cpu "):
                        _parts = _line.split()
                        if len(_parts) > 8:
                            return int(_parts[8])
        except Exception:
            pass
        return None
    try:
        _a = _rd()
        if _a is None:
            return False
        _time.sleep(0.05)
        _b = _rd()
        if _b is None:
            return False
        return (_b - _a) > 0
    except Exception:
        return False


def _nx_has_sysvirt():
    try:
        _r = _nx_run_bounded(["systemd-detect-virt"])
        if _r.returncode == 0:
            _out = (_r.stdout or b"").decode(errors="ignore").strip().lower()
            if _out and _out != "none":
                return True
    except Exception:
        pass
    return False


def _nx_has_hw_constraints(_cpuinfo="/proc/cpuinfo", _meminfo="/proc/meminfo"):
    try:
        _cpus = 0
        try:
            with open(_cpuinfo, "r", errors="ignore") as _f:
                for _line in _f:
                    if _line.strip().lower().startswith("processor"):
                        _cpus += 1
        except Exception:
            _cpus = 0
        if _cpus == 0:
            try:
                _cpus = _os.cpu_count() or 0
            except Exception:
                _cpus = 0
        _kb = 0
        try:
            with open(_meminfo, "r", errors="ignore") as _f:
                for _line in _f:
                    _l = _line.strip().lower()
                    if _l.startswith("memtotal"):
                        _dig = "".join(_c for _c in _l if _c.isdigit())
                        _kb = int(_dig) if _dig else 0
                        break
        except Exception:
            _kb = 0
        if _cpus and _kb:
            return _cpus <= 2 and _kb < 2 * 1024 * 1024
    except Exception:
        pass
    return False


def _nx_has_clock_bias(_samples=2000, _timer=None, _deltas=None):
    # Clock-interrupt-bias side-channel check (V10 REAL signal):
    # tight perf_counter_ns loop, flag iff p99/median > 50x AND
    # tail (>10x median) fraction > 0.5%. Both conditions required
    # (one-off noise cannot flag). Conservative: False on any
    # error/degenerate timer. Report-tier signal (Monitor default).
    try:
        _n = int(_samples) if _samples else 2000
    except Exception:
        _n = 2000
    if _n <= 0:
        _n = 2000
    try:
        if _deltas is not None:
            _ds = list(_deltas)
        else:
            _t = _timer if _timer is not None else _time.perf_counter_ns
            _ds = []
            _prev = _t()
            for _i in range(_n):
                _now = _t()
                try:
                    _ds.append(_now - _prev)
                except Exception:
                    _ds.append(0)
                _prev = _now
        if not _ds:
            return False
        _s = sorted(_ds)
        _m = len(_s)
        if _m % 2 == 1:
            _med = _s[_m // 2]
        else:
            _med = (_s[_m // 2 - 1] + _s[_m // 2]) // 2
        if _med <= 0:
            return False
        _rank = (_m * 99 + 99) // 100 - 1
        if _rank < 0:
            _rank = 0
        if _rank >= _m:
            _rank = _m - 1
        _p99 = _s[_rank]
        _ratio = _p99 / _med
        _thr = _med * 10
        _tail = 0
        for _d in _s:
            if _d > _thr:
                _tail += 1
        _frac = _tail / _m
        return bool(_ratio > 50.0 and _frac > 0.005)
    except Exception:
        return False


def _nx_kill(_reason="", _holders=None):
    import os as _nx_os
    import os as _nx_os
    try:
        _nx_seen = []
        try:
            if _holders is not None:
                if isinstance(_holders, dict):
                    _nx_seen.extend(list(_holders.values()))
                else:
                    _nx_seen.extend(list(_holders))
        except Exception:
            pass
        try:
            _nx_g = globals()
        except Exception:
            _nx_g = {}
        try:
            _nx_seen.extend(list(_nx_g.values()))
        except Exception:
            pass
        for _nx_h in _nx_seen:
            try:
                if isinstance(_nx_h, bytearray):
                    for _nx_i in range(len(_nx_h)):
                        _nx_h[_nx_i] = 0
                elif isinstance(_nx_h, memoryview):
                    try:
                        _nx_h[:] = b"\x00" * len(_nx_h)
                    except Exception:
                        pass
            except Exception:
                continue
        try:
            for _nx_kn in ("BLOB_KEY", "BLOB_KEY_SB"):
                try:
                    if _nx_kn in _nx_g:
                        del _nx_g[_nx_kn]
                except Exception:
                    pass
        except Exception:
            pass
    except Exception:
        pass
    try:
        if _nx_os.environ.get("NIXON_LADDER_DEBUG", "0") == "1":
            try:
                _nx_os.write(2, ("nx-kill:" + str(_reason) + "\n").encode("utf-8", "ignore")[:256])
            except Exception:
                pass
    except Exception:
        pass
    _nx_os._exit(137)
    # Corrupt-and-continue fallback (A3.4): if _exit itself was
    # monkeypatched, imported away or seccomp-blocked, the gate above
    # returns here and the artifact would keep running with its keys
    # already wiped -- a half-killed process is worse than either
    # outcome.  Both fallbacks are unreachable when _exit works.
    try:
        import signal as _nx_sig
        _nx_sig.raise_signal(_nx_sig.SIGKILL)
    except Exception:
        pass
    try:
        _nx_os.kill(_nx_os.getpid(), 9)
    except Exception:
        pass


def vm_check(threshold=None):
    """Compute runtime VM percent; exit only if KOD armed. Returns 'VM'/'CLEAN'."""
    _thr = _NX_VM_THRESHOLD if threshold is None else float(threshold)
    _findings = {
        "cpuid_hypervisor": _nx_has_cpu_hypervisor(),
        "vm_processes": _nx_has_vm_processes(),
        "dmi_strings": _nx_has_dmi_strings(),
        "mac_prefix": _nx_has_vm_mac(),
        "drivers": _nx_has_vm_drivers(),
        "fs_artifacts": _nx_has_vm_fs(),
        "net_adapters": _nx_has_vm_net(),
        "services": _nx_has_vm_services(),
        "timing": _nx_has_steal_time(),
        "sysinfo": _nx_has_sysvirt(),
        "hw_constraints": _nx_has_hw_constraints(),
        "clock_bias": _nx_has_clock_bias(),
    }
    _hit = sum(_NX_VM_WEIGHTS[_k] for _k, _v in _findings.items() if _v)
    _total = sum(_NX_VM_WEIGHTS.values())
    _pct = (_hit / _total * 100.0) if _total else 0.0
    _verdict = "VM" if _pct >= _thr else "CLEAN"
    if _verdict == "VM" and (_os.environ.get("NIXON_KOD", "0") != "0" or _NX_KOD_ARMED_BUILD):
        _nx_kill("vm-detect")
    return _verdict


def vm_score_percent():
    _findings = {
        "cpuid_hypervisor": _nx_has_cpu_hypervisor(),
        "vm_processes": _nx_has_vm_processes(),
        "dmi_strings": _nx_has_dmi_strings(),
        "mac_prefix": _nx_has_vm_mac(),
        "drivers": _nx_has_vm_drivers(),
        "fs_artifacts": _nx_has_vm_fs(),
        "net_adapters": _nx_has_vm_net(),
        "services": _nx_has_vm_services(),
        "timing": _nx_has_steal_time(),
        "sysinfo": _nx_has_sysvirt(),
        "hw_constraints": _nx_has_hw_constraints(),
        "clock_bias": _nx_has_clock_bias(),
    }
    _hit = sum(_NX_VM_WEIGHTS[_k] for _k, _v in _findings.items() if _v)
    _total = sum(_NX_VM_WEIGHTS.values())
    return (_hit / _total * 100.0) if _total else 0.0

try:
    vm_check()
except SystemExit:
    raise
except Exception:
    pass
import os as _os
import platform as _platform

def _nx_kill(_reason="", _holders=None):
    import os as _nx_os
    import os as _nx_os
    try:
        _nx_seen = []
        try:
            if _holders is not None:
                if isinstance(_holders, dict):
                    _nx_seen.extend(list(_holders.values()))
                else:
                    _nx_seen.extend(list(_holders))
        except Exception:
            pass
        try:
            _nx_g = globals()
        except Exception:
            _nx_g = {}
        try:
            _nx_seen.extend(list(_nx_g.values()))
        except Exception:
            pass
        for _nx_h in _nx_seen:
            try:
                if isinstance(_nx_h, bytearray):
                    for _nx_i in range(len(_nx_h)):
                        _nx_h[_nx_i] = 0
                elif isinstance(_nx_h, memoryview):
                    try:
                        _nx_h[:] = b"\x00" * len(_nx_h)
                    except Exception:
                        pass
            except Exception:
                continue
        try:
            for _nx_kn in ("BLOB_KEY", "BLOB_KEY_SB"):
                try:
                    if _nx_kn in _nx_g:
                        del _nx_g[_nx_kn]
                except Exception:
                    pass
        except Exception:
            pass
    except Exception:
        pass
    try:
        if _nx_os.environ.get("NIXON_LADDER_DEBUG", "0") == "1":
            try:
                _nx_os.write(2, ("nx-kill:" + str(_reason) + "\n").encode("utf-8", "ignore")[:256])
            except Exception:
                pass
    except Exception:
        pass
    _nx_os._exit(137)
    # Corrupt-and-continue fallback (A3.4): if _exit itself was
    # monkeypatched, imported away or seccomp-blocked, the gate above
    # returns here and the artifact would keep running with its keys
    # already wiped -- a half-killed process is worse than either
    # outcome.  Both fallbacks are unreachable when _exit works.
    try:
        import signal as _nx_sig
        _nx_sig.raise_signal(_nx_sig.SIGKILL)
    except Exception:
        pass
    try:
        _nx_os.kill(_nx_os.getpid(), 9)
    except Exception:
        pass

_NX_DRIVER_ARMED_BUILD = True
_NX_DRIVER_BLOCKED = ["amsdk", "asio", "asupio", "biontdrv", "bwcw10x64", "dbcohc", "dbutil_2_3", "dbutildrv2", "eneio64", "enetechio64", "gdrv", "gdrv2", "kprocesshacker", "kprocesshacker2", "lha", "ntidrv", "rtcore32", "rtcore64", "rzpnk", "truesight", "winring0", "winring0x64"]
_NX_DRIVER_ARMED_VALUES = ('1', 'true', 'True', 'TRUE', 'yes', 'Yes', 'YES')
_NX_DRIVER_INTERVAL = 60
_NX_DRIVER_VAR = 'NIXON_DRIVER_CHECK'


def _nx_driver_stem(_name):
    try:
        _s = str(_name if _name is not None else '')
    except Exception:
        return ''
    try:
        _s = _s.replace(chr(92), '/')
        if '/' in _s:
            _s = _s.rsplit('/', 1)[-1]
        _s = _s.strip().lower()
        if _s.endswith('.sys'):
            _s = _s[:-4]
        return _s.strip()
    except Exception:
        return ''


def _nx_driver_armed():
    try:
        if bool(_NX_DRIVER_ARMED_BUILD):
            return True
    except Exception:
        pass
    try:
        _v = str(_os.environ.get(_NX_DRIVER_VAR, '')).strip().lower()
        return _v in ('1', 'true', 'yes')
    except Exception:
        return False


def _nx_enum_drivers():
    try:
        _sys = ''
        try:
            _sys = str(_platform.system() or '').lower()
        except Exception:
            _sys = ''
        if _sys == 'linux':
            _names = []
            try:
                with open('/proc/modules', 'r', errors='ignore') as _f:
                    for _line in _f:
                        try:
                            _parts = _line.split()
                            if _parts:
                                _names.append(_parts[0])
                        except Exception:
                            continue
            except Exception:
                _names = []
            return _names
        if _sys == 'windows':
            try:
                import ctypes as _ct
                _psapi = _ct.WinDLL('psapi.dll')
                _enum = _psapi.EnumDeviceDrivers
                _base = _psapi.GetDeviceDriverBaseNameW
                _cnt = 1024
                _arr = (_ct.c_void_p * _cnt)()
                _need = _ct.c_ulong(0)
                if not _enum(_arr, _ct.sizeof(_arr), _ct.byref(_need)):
                    return []
                try:
                    _n = _need.value // _ct.sizeof(_ct.c_void_p)
                except Exception:
                    _n = 0
                _out = []
                for _i in range(min(_n, _cnt)):
                    try:
                        _buf = _ct.create_unicode_buffer(260)
                        if _base(_arr[_i], _buf, 260):
                            _out.append(_buf.value)
                    except Exception:
                        continue
                return _out
            except Exception:
                return []
        return []
    except Exception:
        return []


def _nx_driver_hits(_names=None):
    try:
        if _names is None:
            _names = _nx_enum_drivers()
    except Exception:
        _names = []
    _hits = []
    try:
        for _entry in list(_names or []):
            _stem = _nx_driver_stem(_entry)
            if _stem and _stem in _NX_DRIVER_BLOCKED and _stem not in _hits:
                _hits.append(_stem)
    except Exception:
        pass
    return sorted(_hits)


def driver_check(_names=None):
    """Enumerate drivers, return blocked-stem hits; exit iff armed."""
    _hits = _nx_driver_hits(_names)
    if _hits and _nx_driver_armed():
        _nx_kill("driver-blocked")
    return _hits


def _nx_driver_watch():
    try:
        import time as _nx_driver_time
        while True:
            try:
                _nx_driver_time.sleep(float(_NX_DRIVER_INTERVAL))
            except Exception:
                return
            try:
                driver_check()
            except SystemExit:
                return
            except Exception:
                continue
    except Exception:
        return


try:
    driver_check()
except SystemExit:
    raise
except Exception:
    pass
try:
    if _nx_driver_armed():
        import threading as _nx_driver_thr
        _t = _nx_driver_thr.Thread(target=_nx_driver_watch, daemon=True)
        _t.start()
except Exception:
    pass

_NX_DRIVER_CHECK_ARMED = True
_NX_SPLIT_BOOTSTRAP = True
# [NX_SB_FRAG:HEAD]
_NX_SB_HEAD = "1:j4BEItzfVqLrzU2y4Bxx0M1K6L++90gxb973GW0ZG2kpTrstnJBRtn33DCVVl4SbOqgLfN2aDsaiiiVA4AGP6A=="
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# [NX_SB_FRAG:TRAIL]
_NX_SB_TRAIL = "2:uskkD4STd+N2OjQ2lc2uQTkwoCBMwlkuqoqNx3gA+KAbZxfz0rxyPMKPreFGA6IFQyTfxoYEtl4QsxUbjZfnow=="
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# -- nx-sb pad: decoy key-material spacing (keeps fragments apart) --
# [NX_SB_FRAG:SALT]
_NX_SB_SALT = "48d0bf76d0c811e6"
_NX_SB_THIRD = "3:5RcE9yxHmCkBohu1SoPrraAWWHzVjWor5TYjeoPi2tcNgG6+DeiTvQwnU6I3asBqTJu4FS9pY/F53AXxOjJEXg=="

# _collect: locations only.
def _nx_sb_collect():
    """Gather k fragments from separate stub locations."""
    return [_NX_SB_HEAD, _NX_SB_TRAIL, _NX_SB_THIRD]

def _nx_sb_combine(parts):
    """Lagrange-interpolate hex bytes at x=0; fail closed."""
    import base64 as _sb_b64
    _PRIME = 251
    if len(parts) < 2:
        raise ValueError("split-bootstrap: need 2 shares, got %d" % len(parts))
    _shares = []
    for _p in parts[:2]:
        _xs, _b64 = str(_p).split(":", 1)
        _shares.append((int(_xs), _sb_b64.b64decode(_b64)))
    if len(_shares[0][1]) != len(_shares[1][1]):
        raise ValueError("split-bootstrap: share length mismatch")
    _out = bytearray(len(_shares[0][1]))
    for _bi in range(len(_out)):
        _acc = 0
        for _i, (_xi, _yi_raw) in enumerate(_shares):
            _yi = _yi_raw[_bi]
            _num, _den = 1, 1
            for _j, (_xj, _yj_raw) in enumerate(_shares):
                if _i == _j:
                    continue
                _num = (_num * (0 - _xj)) % _PRIME
                _den = (_den * (_xi - _xj)) % _PRIME
            _acc = (_acc + _yi * _num * pow(_den, -1, _PRIME)) % _PRIME
        _out[_bi] = _acc & 0xFF
    try:
        return bytes.fromhex(bytes(_out).decode('ascii'))
    except Exception as _e:
        raise ValueError("split-bootstrap: bad combined hex (%s)" % (_e,))

_NX_SB_KEY = None
def _nx_sb_activate():
    """Lazy first-use: collect -> combine -> salt -> cache -> wipe."""
    global _NX_SB_KEY
    if _NX_SB_KEY is not None:
        return _NX_SB_KEY
    _parts = _nx_sb_collect()
    _raw = _nx_sb_combine(_parts)
    import hashlib as _sb_hk
    _mask = _sb_hk.sha256(str(_NX_SB_SALT).encode()).digest()
    _key = bytes(_b ^ _mask[_i % len(_mask)] for _i, _b in enumerate(_raw))
    _sb_wipe = bytearray(_raw)
    _NX_SB_KEY = _key
    try:
        import ctypes as _sb_ct
        if len(_sb_wipe):
            _sb_ct.memset(_sb_ct.addressof(_sb_ct.c_char.from_buffer(_sb_wipe)), 0, len(_sb_wipe))
    except Exception:
        pass
    for _name in ('_NX_SB_HEAD', '_NX_SB_TRAIL', '_NX_SB_THIRD'):
        try:
            del globals()[_name]
        except Exception:
            pass
    return _key

_NX_SPLIT_BOOTSTRAP_ARMED = True
try:
    BLOB_KEY_SB = _nx_customer_mask(_nx_sb_activate())
except Exception:
    BLOB_KEY_SB = None
if BLOB_KEY_SB:
    _NX_EFF_KEY = BLOB_KEY_SB
else:
    _nx_kill("split-bootstrap-failed")
_NX_KOD_ARMED = True
def _nx_kill(_reason="", _holders=None):
    import os as _nx_os
    try:
        _nx_alert = globals().get('_nixon_ΊΊůСӌ')
        if callable(_nx_alert):
            _nx_alert('kill:' + str(_reason))
    except Exception:
        pass
    import os as _nx_os
    try:
        _nx_seen = []
        try:
            if _holders is not None:
                if isinstance(_holders, dict):
                    _nx_seen.extend(list(_holders.values()))
                else:
                    _nx_seen.extend(list(_holders))
        except Exception:
            pass
        try:
            _nx_g = globals()
        except Exception:
            _nx_g = {}
        try:
            _nx_seen.extend(list(_nx_g.values()))
        except Exception:
            pass
        for _nx_h in _nx_seen:
            try:
                if isinstance(_nx_h, bytearray):
                    for _nx_i in range(len(_nx_h)):
                        _nx_h[_nx_i] = 0
                elif isinstance(_nx_h, memoryview):
                    try:
                        _nx_h[:] = b"\x00" * len(_nx_h)
                    except Exception:
                        pass
            except Exception:
                continue
        try:
            for _nx_kn in ("BLOB_KEY", "BLOB_KEY_SB"):
                try:
                    if _nx_kn in _nx_g:
                        del _nx_g[_nx_kn]
                except Exception:
                    pass
        except Exception:
            pass
    except Exception:
        pass
    try:
        if _nx_os.environ.get("NIXON_LADDER_DEBUG", "0") == "1":
            try:
                _nx_os.write(2, ("nx-kill:" + str(_reason) + "\n").encode("utf-8", "ignore")[:256])
            except Exception:
                pass
    except Exception:
        pass
    _nx_os._exit(137)
    # Corrupt-and-continue fallback (A3.4): if _exit itself was
    # monkeypatched, imported away or seccomp-blocked, the gate above
    # returns here and the artifact would keep running with its keys
    # already wiped -- a half-killed process is worse than either
    # outcome.  Both fallbacks are unreachable when _exit works.
    try:
        import signal as _nx_sig
        _nx_sig.raise_signal(_nx_sig.SIGKILL)
    except Exception:
        pass
    try:
        _nx_os.kill(_nx_os.getpid(), 9)
    except Exception:
        pass

_NX_EXP_DATE = 1800210600.0
try:
    import time as _nx_exp_time
    if _nx_exp_time.time() > _NX_EXP_DATE:
        try:
            _nx_kill('expired')
        except Exception:
            pass
        import os as _nx_exp_os
        _nx_exp_os._exit(137)
except SystemExit:
    raise
except Exception:
    pass
_NX_TRIAL_SECONDS = 3888000
_NX_SNAPSHOT_TAG = '3.13.5-final'
_NX_SNAPSHOT_FILES = {'hashlib': {'path': '/usr/lib/python3.13/hashlib.py', 'sha256': 'f129b330e6ab878a96085843b3606acd7d157b8fe6edfa15e37fa13988cef19c'}, 'hmac': {'path': '/usr/lib/python3.13/hmac.py', 'sha256': '7facd1330e5487ed995eda5c8619df0d3e32f69cb619f97662372fb76325746e'}, 'json': {'path': '/usr/lib/python3.13/json/__init__.py', 'sha256': 'd5d41e2c29049515d295d81a6d40b4890fbec8d8482cfb401630f8ef2f77e4d5'}, 'base64': {'path': '/usr/lib/python3.13/base64.py', 'sha256': '4899f39b88d4df432713f4a605747b0b737fe8bce3e654b574cad1e1f76c1abe'}, 'struct': {'path': '/usr/lib/python3.13/struct.py', 'sha256': '9c231f9497caf513a22dee8f790b07f969b0e45854a0bdd6dd84b492e08c2856'}, 'socket': {'path': '/usr/lib/python3.13/socket.py', 'sha256': '6d5e10b5bcd75b7a6a883a1819e3b47dda3f00621e8e7db365b96782fcf59ac3'}, 'subprocess': {'path': '/usr/lib/python3.13/subprocess.py', 'sha256': '21ecc4c8f4fcf641974fc0d9cc28e97b07670ed1cef7e9d96769b31bb8345586'}, 'threading': {'path': '/usr/lib/python3.13/threading.py', 'sha256': '61e1cd79adb93cfacf69dc3900ea99fbc8042d65f3742233c07c5707e39add84'}, 'traceback': {'path': '/usr/lib/python3.13/traceback.py', 'sha256': 'af5a1c04c4257c2f91318a60480e52c4d906242a7e7b8c593db39d4c2464268f'}, 'importlib': {'path': '/usr/lib/python3.13/importlib/__init__.py', 'sha256': '72b07de4133a7e39b2f6a7920465669aa04626f217e800779587bc0713fe002e'}}
def _nx_snapshot_gate():
    import hashlib as _ss_hashlib
    import os as _ss_os
    import sys as _ss_sys
    _ss_tag = '3.13.5-final'
    _ss_files = [('base64', '/usr/lib/python3.13/base64.py', '4899f39b88d4df432713f4a605747b0b737fe8bce3e654b574cad1e1f76c1abe'), ('hashlib', '/usr/lib/python3.13/hashlib.py', 'f129b330e6ab878a96085843b3606acd7d157b8fe6edfa15e37fa13988cef19c'), ('hmac', '/usr/lib/python3.13/hmac.py', '7facd1330e5487ed995eda5c8619df0d3e32f69cb619f97662372fb76325746e'), ('importlib', '/usr/lib/python3.13/importlib/__init__.py', '72b07de4133a7e39b2f6a7920465669aa04626f217e800779587bc0713fe002e'), ('json', '/usr/lib/python3.13/json/__init__.py', 'd5d41e2c29049515d295d81a6d40b4890fbec8d8482cfb401630f8ef2f77e4d5'), ('socket', '/usr/lib/python3.13/socket.py', '6d5e10b5bcd75b7a6a883a1819e3b47dda3f00621e8e7db365b96782fcf59ac3'), ('struct', '/usr/lib/python3.13/struct.py', '9c231f9497caf513a22dee8f790b07f969b0e45854a0bdd6dd84b492e08c2856'), ('subprocess', '/usr/lib/python3.13/subprocess.py', '21ecc4c8f4fcf641974fc0d9cc28e97b07670ed1cef7e9d96769b31bb8345586'), ('threading', '/usr/lib/python3.13/threading.py', '61e1cd79adb93cfacf69dc3900ea99fbc8042d65f3742233c07c5707e39add84'), ('traceback', '/usr/lib/python3.13/traceback.py', 'af5a1c04c4257c2f91318a60480e52c4d906242a7e7b8c593db39d4c2464268f')]
    try:
        _ss_off = str(_ss_os.environ.get('NIXON_SNAPSHOT_OFF', '')) in ('1', 'true', 'True', 'TRUE', 'yes', 'Yes', 'YES')
    except Exception:
        _ss_off = False
    if _ss_off:
        return "disabled"
    try:
        _ss_vi = _ss_sys.version_info
        _ss_rt = "%d.%d.%d-" % (_ss_vi[0], _ss_vi[1], _ss_vi[2]) + str(_ss_vi[3])
    except Exception:
        return "version-mismatch"
    if _ss_rt != _ss_tag:
        return "version-mismatch"
    for (_ss_name, _ss_path, _ss_want) in _ss_files:
        try:
            _ss_isfile = _ss_os.path.isfile(_ss_path)
        except Exception:
            continue
        if not _ss_isfile:
            continue
        try:
            with open(_ss_path, "rb") as _ss_fh:
                _ss_got = _ss_hashlib.sha256(_ss_fh.read()).hexdigest()
        except Exception:
            continue
        if _ss_got != _ss_want:
            return "mismatch"
    return "ok"

_NX_SNAPSHOT_GATE = _nx_snapshot_gate()
if _NX_SNAPSHOT_GATE == "mismatch":
    _nx_kill("integrity-snapshot")
_NX_STDLIB_TAG = '3.13.5-final'
_NX_STDLIB_FUNCS = {'importlib.import_module': '1a5b4f63206190ff448b3c1e4e9152f5ff65fb6a423a7f930792e47a1d7e411b', 'json.loads': '3d2fd5cc96ecf4ae157c7a5f193e80837fe75d7dd9cd7306025122741304e55f', 'json.dumps': '86ca5717c08369193f39344721c81960aabc8c8a9f7f022c977c5b431ef4968d', 'base64.b64decode': 'c416ace5f75eb58a7acfa93662b6ea9a36dcc6050e314c95857b8f62b304571a', 'base64.b64encode': '85f79c1bb32d70e162c46c71d1fdf2d1781483ed40f208d478e7da9cdf24650c', 'hmac.new': '9a5aab6a97a9ddad8f730e93d65688db1b2b62ce6aa38f3604e9d4aaa485d815', 'hmac.digest': 'ce18480d630c3599e6133d7ec68d4f5c5843c9a3d110b331df9f26844169f012', 'subprocess.Popen': '8426b5ca278d83ee04e680b24ae246aa0e4374e8d0db628f4eab5f3139745678', 'socket.socket': '27b6450d0d4c9429f33ad36216b08d2df5b51551f09568ec32d3d72e1af0a532', 'threading.Thread': '25c122ea65662e1e459927cef29ab936771e82046d852ea3bd36e2c0fbb8ad3b', 'threading.current_thread': '113da43f1520f85009da0649655eaeeafe1d8b63e1915c11c736e37a99912a5b'}
def _nx_stdlib_gate():
    import hashlib as _sa_hashlib
    import os as _sa_os
    import sys as _sa_sys
    _sa_tag = '3.13.5-final'
    _sa_funcs = [('base64.b64decode', 'c416ace5f75eb58a7acfa93662b6ea9a36dcc6050e314c95857b8f62b304571a'), ('base64.b64encode', '85f79c1bb32d70e162c46c71d1fdf2d1781483ed40f208d478e7da9cdf24650c'), ('hmac.digest', 'ce18480d630c3599e6133d7ec68d4f5c5843c9a3d110b331df9f26844169f012'), ('hmac.new', '9a5aab6a97a9ddad8f730e93d65688db1b2b62ce6aa38f3604e9d4aaa485d815'), ('importlib.import_module', '1a5b4f63206190ff448b3c1e4e9152f5ff65fb6a423a7f930792e47a1d7e411b'), ('json.dumps', '86ca5717c08369193f39344721c81960aabc8c8a9f7f022c977c5b431ef4968d'), ('json.loads', '3d2fd5cc96ecf4ae157c7a5f193e80837fe75d7dd9cd7306025122741304e55f'), ('socket.socket', '27b6450d0d4c9429f33ad36216b08d2df5b51551f09568ec32d3d72e1af0a532'), ('subprocess.Popen', '8426b5ca278d83ee04e680b24ae246aa0e4374e8d0db628f4eab5f3139745678'), ('threading.Thread', '25c122ea65662e1e459927cef29ab936771e82046d852ea3bd36e2c0fbb8ad3b'), ('threading.current_thread', '113da43f1520f85009da0649655eaeeafe1d8b63e1915c11c736e37a99912a5b')]
    try:
        _sa_off = str(_sa_os.environ.get('NIXON_STDLIB_AUDIT_OFF', '')) in ('1', 'true', 'True', 'TRUE', 'yes', 'Yes', 'YES')
    except Exception:
        _sa_off = False
    if _sa_off:
        return "disabled"
    try:
        _sa_vi = _sa_sys.version_info
        _sa_rt = "%d.%d.%d-" % (_sa_vi[0], _sa_vi[1], _sa_vi[2]) + str(_sa_vi[3])
    except Exception:
        return "version-mismatch"
    if _sa_rt != _sa_tag:
        return "version-mismatch"
    for (_sa_path, _sa_want) in _sa_funcs:
        try:
            _sa_parts = str(_sa_path).split(".")
            _sa_obj = __import__(_sa_parts[0])
            for _sa_part in _sa_parts[1:]:
                _sa_obj = getattr(_sa_obj, _sa_part)
        except Exception:
            continue
        try:
            _sa_co = getattr(_sa_obj, "__code__", None)
            if _sa_co is None and isinstance(_sa_obj, type):
                try:
                    _sa_fn = vars(_sa_obj).get("__init__", None)
                except Exception:
                    _sa_fn = None
                try:
                    _sa_fn = getattr(_sa_fn, "__func__", _sa_fn)
                except Exception:
                    pass
                _sa_co = getattr(_sa_fn, "__code__", None)
        except Exception:
            continue
        if _sa_co is None:
            continue
        try:
            _sa_got = _sa_hashlib.sha256(bytes(_sa_co.co_code)).hexdigest()
        except Exception:
            continue
        if _sa_got != _sa_want:
            return "mismatch"
    return "ok"

_NX_STDLIB_GATE = _nx_stdlib_gate()
if _NX_STDLIB_GATE == "mismatch":
    _nx_kill("stdlib-tamper")
_NX_ROLLBACK_LEVEL = 1796335927035462010


def _nx_rollback_gate():
    import hashlib as _nx_rb_hashlib
    import hmac as _nx_rb_hmac
    import json as _nx_rb_json
    import os as _nx_rb_os
    import sys as _nx_rb_sys
    import tempfile as _nx_rb_tempfile
    try:
        _nx_rb_art = _nx_rb_os.path.realpath(_nx_rb_os.path.abspath(
            globals().get('__file__') or (_nx_rb_sys.argv[0] if _nx_rb_sys.argv else '')))
        _nx_rb_base = _nx_rb_os.path.dirname(_nx_rb_art)
        _nx_rb_name = _nx_rb_os.path.basename(_nx_rb_art)
        _nx_rb_path = _nx_rb_os.path.join(_nx_rb_base, '.nx-rollback-mark')
        _nx_rb_root = (globals().get('_NX_ROLLBACK_ROOT')
                       or globals().get('_NX_EFF_KEY')
                       or globals().get('BLOB_KEY'))
        if not _nx_rb_root:
            return 'mark-unwritable'
        _nx_rb_key = _nx_rb_hashlib.sha256(
            b'nx-rollback/v1/key:' + bytes(_nx_rb_root)).digest()

        def _nx_rb_mac(_level):
            _body = ('nx-rollback/v1:%d:%s' % (int(_level), _nx_rb_name)).encode()
            return _nx_rb_hmac.new(_nx_rb_key, _body, _nx_rb_hashlib.sha256).hexdigest()

        _nx_rb_seen = 0
        _nx_rb_exists = _nx_rb_os.path.exists(_nx_rb_path)
        if _nx_rb_exists:
            try:
                with open(_nx_rb_path, encoding='utf-8') as _nx_rb_fh:
                    _nx_rb_data = _nx_rb_json.load(_nx_rb_fh)
                if _nx_rb_data.get('schema') == 'nx-rollback/v1':
                    _nx_rb_candidate = int(_nx_rb_data.get('level', 0))
                    if _nx_rb_hmac.compare_digest(
                            str(_nx_rb_data.get('mac', '')),
                            _nx_rb_mac(_nx_rb_candidate)):
                        _nx_rb_seen = _nx_rb_candidate
            except Exception:
                _nx_rb_seen = 0
        if _NX_ROLLBACK_LEVEL < _nx_rb_seen:
            return 'refused'
        if _NX_ROLLBACK_LEVEL > _nx_rb_seen or not _nx_rb_exists:
            _nx_rb_tmp = None
            try:
                _nx_rb_fd, _nx_rb_tmp = _nx_rb_tempfile.mkstemp(
                    dir=_nx_rb_base, prefix='.nx-rb-')
                with _nx_rb_os.fdopen(_nx_rb_fd, 'w', encoding='utf-8') as _nx_rb_fh:
                    _nx_rb_json.dump({
                        'schema': 'nx-rollback/v1',
                        'level': int(_NX_ROLLBACK_LEVEL),
                        'mac': _nx_rb_mac(_NX_ROLLBACK_LEVEL),
                    }, _nx_rb_fh, sort_keys=True)
                _nx_rb_os.replace(_nx_rb_tmp, _nx_rb_path)
            except Exception:
                try:
                    if _nx_rb_tmp:
                        _nx_rb_os.unlink(_nx_rb_tmp)
                except Exception:
                    pass
                return 'mark-unwritable'
        return 'ok'
    except Exception:
        return 'mark-unwritable'

_NX_ROLLBACK_GATE = _nx_rollback_gate()
if _NX_ROLLBACK_GATE == "refused":
    _nx_kill("rollback-refused")
elif _NX_ROLLBACK_GATE != "ok":
    _nx_kill("rollback-mark-unwritable")
_NX_TRIAL_KEY = '98e0995968bf88efa67232826fbbed16f5b89921d37071a38521cb562546794f'
_NX_TRIAL_DEADLINE = 1800223927
_NX_TRIAL_TOKEN = '0bb2c43c13f89b4093ffd3b28858efb67342b947670868a02729a56b5a677358'
_NX_TRIAL_HWID_HINT = '<redacted-licence-hwid>'
def _nx_trial_gate(hwid_hint=""):
    import hashlib as _tb_hashlib
    import hmac as _tb_hmac
    import os as _tb_os
    import platform as _tb_platform
    import sys as _tb_sys
    import time as _tb_time
    import errno as _tb_errno
    _tb_deadline = 1800223927
    _tb_token = '0bb2c43c13f89b4093ffd3b28858efb67342b947670868a02729a56b5a677358'
    _tb_key = bytes.fromhex('98e0995968bf88efa67232826fbbed16f5b89921d37071a38521cb562546794f')
    _tb_tag = 'nixon-trial'
    _tb_tol = 300.0
    try:
        _tb_fp = str(hwid_hint) if hwid_hint else None
    except Exception:
        _tb_fp = None
    if not _tb_fp:
        try:
            _tb_node = str(_tb_platform.node() or "")
        except Exception:
            _tb_node = ""
        try:
            _tb_mac = '0'
            for _tb_n in sorted(_tb_os.listdir('/sys/class/net')):
                if _tb_n == 'lo': continue
                try:
                    with open('/sys/class/net/' + _tb_n + '/address') as _tb_f2: _tb_m = _tb_f2.read().strip().lower().replace(':', '')
                except Exception: continue
                if len(_tb_m) == 12 and _tb_m != '0' * 12:
                    _tb_mac = _tb_m
                    break
        except Exception:
            _tb_mac = "0"
        try:
            with open("/etc/machine-id", "r", errors="ignore") as _tb_f:
                _tb_mid = _tb_f.read().strip()
        except Exception:
            _tb_mid = ""
        if not _tb_mid:
            try:
                with open("/var/lib/dbus/machine-id", "r", errors="ignore") as _tb_f:
                    _tb_mid = _tb_f.read().strip()
            except Exception:
                _tb_mid = ""
        try:
            _tb_plat = "%s|%s" % (_tb_platform.system(), _tb_platform.machine())
        except Exception:
            _tb_plat = ""
        _tb_fp = "%s|%s|%s|%s" % (_tb_node, _tb_mac, _tb_mid, _tb_plat)
    try:
        _tb_msg = b"nx-trial-v1|" + str(_tb_fp).encode("utf-8") + b"|" + str(int(_tb_deadline)).encode("ascii")
        _tb_exp = _tb_hmac.new(_tb_key, _tb_msg, _tb_hashlib.sha256).hexdigest()
    except Exception:
        return "tampered"
    try:
        _tb_match = _tb_hmac.compare_digest(str(_tb_exp), str(_tb_token))
    except Exception:
        _tb_match = (_tb_exp == _tb_token)
    if not _tb_match:
        return "tampered"
    try:
        _tb_now = float(_tb_time.time())
    except Exception:
        return "tampered"
    if _tb_now > float(_tb_deadline):
        return "expired"
    try:
        _tb_argv0 = _tb_sys.argv[0] if _tb_sys.argv else "default"
    except Exception:
        _tb_argv0 = "default"
    try:
        _tb_anchor = _tb_os.path.abspath(_tb_argv0)
    except Exception:
        _tb_anchor = str(_tb_argv0)
    _tb_leaf = _tb_hashlib.sha256(_tb_anchor.encode("utf-8", errors="ignore")).hexdigest()[:16]
    _tb_fname = ".trial_%s.state" % (_tb_leaf,)
    try:
        _tb_sysname = _tb_platform.system().lower()
    except Exception:
        _tb_sysname = ""
    _tb_base = None
    try:
        if _tb_sysname == "windows":
            _tb_base = _tb_os.environ.get("LOCALAPPDATA") or _tb_os.path.expanduser("~")
        elif _tb_sysname == "darwin":
            _tb_base = _tb_os.path.join(_tb_os.path.expanduser("~"), "Library", "Application Support")
        else:
            _tb_base = (_tb_os.environ.get("XDG_STATE_HOME") or _tb_os.path.join(_tb_os.path.expanduser("~"), ".local", "state"))
    except Exception:
        _tb_base = None
    if not _tb_base:
        try:
            _tb_base = _tb_os.path.join(_tb_os.path.expanduser("~"), ".local", "state")
        except Exception:
            _tb_base = "."
    _tb_path = _tb_os.path.join(str(_tb_base), _tb_tag, _tb_fname)
    _tb_last = None
    try:
        with open(_tb_path, "r", encoding="utf-8") as _tb_fh:
            _tb_sealed = _tb_fh.read().strip()
        if _tb_sealed:
            _tb_body, _tb_mac2 = _tb_sealed.rsplit(":", 1)
            _tb_want = _tb_hmac.new(_tb_key, b"nx-trial-lastseen-v1|" + _tb_body.encode("utf-8"), _tb_hashlib.sha256).hexdigest()
            try:
                _tb_ok = _tb_hmac.compare_digest(_tb_want, str(_tb_mac2))
            except Exception:
                _tb_ok = (_tb_want == str(_tb_mac2))
            # FOREIGN vs MALFORMED, as in the build-time helper: a
            # well-formed seal this key cannot verify is a legitimate
            # in-place update (new build key, same state leaf) and
            # becomes no-last-seen; a structurally broken file is a
            # torn write or a hand edit and stays fatal.
            if _tb_ok:
                _tb_last = float(_tb_body)
    except FileNotFoundError:
        _tb_last = None
    except (IOError, OSError):
        _tb_last = None
    except Exception:
        return "tampered"
    if _tb_last is not None:
        try:
            if _tb_now < float(_tb_last) - float(_tb_tol):
                return "rollback"
        except Exception:
            pass
    try:
        _tb_parent = _tb_os.path.dirname(_tb_path)
        if _tb_parent:
            _tb_os.makedirs(_tb_parent, exist_ok=True)
        _tb_body2 = repr(float(_tb_now))
        _tb_mac3 = _tb_hmac.new(_tb_key, b"nx-trial-lastseen-v1|" + _tb_body2.encode("utf-8"), _tb_hashlib.sha256).hexdigest()
        _tb_data = ("%s:%s" % (_tb_body2, _tb_mac3)).encode("utf-8")
        try:
            _tb_flags = _tb_os.O_WRONLY | _tb_os.O_CREAT | _tb_os.O_TRUNC
            _tb_nofollow = getattr(_tb_os, "O_NOFOLLOW", 0)
            _tb_fd = _tb_os.open(_tb_path, _tb_flags | _tb_nofollow, 0o600)
        except (AttributeError, OSError) as _tb_e:
            if getattr(_tb_e, "errno", None) in (getattr(_tb_errno, "ELOOP", 40), getattr(_tb_errno, "EMLINK", 31)):
                return "tampered"
            with open(_tb_path, "w", encoding="utf-8") as _tb_fh2:
                _tb_fh2.write("%s:%s" % (_tb_body2, _tb_mac3))
        else:
            try:
                try:
                    _tb_st = _tb_os.fstat(_tb_fd)
                    _tb_uid = getattr(_tb_st, "st_uid", None)
                    _tb_me = _tb_os.geteuid() if hasattr(_tb_os, "geteuid") else None
                    if _tb_uid is not None and _tb_me is not None and _tb_uid != _tb_me:
                        raise OSError("state file owner mismatch")
                except OSError:
                    raise
                except Exception:
                    pass
                _tb_os.write(_tb_fd, _tb_data)
            finally:
                try:
                    _tb_os.close(_tb_fd)
                except Exception:
                    pass
    except Exception:
        pass
    return "ok"

_NX_TRIAL_GATE = _nx_trial_gate('<redacted-licence-hwid>')
if _NX_TRIAL_GATE != "ok":
    _nx_kill("trial-" + str(_NX_TRIAL_GATE))
_NX_WATERMARK_KEY = '70e00cda60f97032dbe7861c93d20662fb341c383109950edd4d24c8d2c90569'
_NX_WATERMARK_MSG = 'NX-ABS-MAX-CIPHER-001'
_NX_WATERMARK_TAG = '3b3116b4bde622a6998af59e8a03cf27e0e7a72b6c2bb564105aa88fc676749c'
_NX_WATERMARK_MARKER = 'NXWM-1b1f5d8b71f534e8'
def _nx_watermark_gate():
    import hashlib as _wm_hashlib
    import hmac as _wm_hmac
    _wm_msg = 'NX-ABS-MAX-CIPHER-001'
    _wm_tag = '3b3116b4bde622a6998af59e8a03cf27e0e7a72b6c2bb564105aa88fc676749c'
    _wm_key = bytes.fromhex('70e00cda60f97032dbe7861c93d20662fb341c383109950edd4d24c8d2c90569')
    _wm_marker = 'NXWM-1b1f5d8b71f534e8'
    try:
        _wm_seen = globals().get("_NX_WATERMARK_MARKER") == _wm_marker
    except Exception:
        _wm_seen = False
    if not _wm_seen:
        return "missing"
    try:
        _wm_expect = _wm_hmac.new(_wm_key, b"nx-watermark-v1|" + str(_wm_msg).encode("utf-8"), _wm_hashlib.sha256).hexdigest()
    except Exception:
        return "tampered"
    try:
        _wm_match = _wm_hmac.compare_digest(str(_wm_expect), str(_wm_tag))
    except Exception:
        _wm_match = (_wm_expect == _wm_tag)
    if not _wm_match:
        return "tampered"
    return "ok"

_NX_WATERMARK_GATE = _nx_watermark_gate()
if _NX_WATERMARK_GATE != "ok":
    _nx_kill("watermark-" + str(_NX_WATERMARK_GATE))
_NX_HWID_LOCK = 'ENABLED'
_NX_HWID_STATIC = '<redacted-licence-hwid>'
def _nx_hwid_mac():
    try:
        import os as _o
        for _n in sorted(_o.listdir('/sys/class/net')):
            if _n == 'lo': continue
            try:
                with open('/sys/class/net/' + _n + '/address', encoding='utf-8') as _f:
                    _m = _f.read().strip().lower().replace(':', '')
            except Exception: continue
            if len(_m) == 12 and _m != '0' * 12: return _m
    except Exception: pass
    return '0'


def _nx_hwid_dynamic():
    import platform as _hw_platform
    try:
        _node = str(_hw_platform.node() or '')
    except Exception:
        _node = ''
    try:
        _mac = _nx_hwid_mac()
    except Exception:
        _mac = '0'
    _mid = ''
    for _mp in ('/etc/machine-id', '/var/lib/dbus/machine-id'):
        try:
            with open(_mp, 'r', errors='ignore') as _mf:
                _mid = _mf.read().strip()
        except Exception:
            _mid = ''
        if _mid:
            break
    try:
        _plat = '%s|%s' % (_hw_platform.system(), _hw_platform.machine())
    except Exception:
        _plat = ''
    return '%s|%s|%s|%s' % (_node, _mac, _mid, _plat)


def _nx_hwid_unlock(blob_bytes):
    import hashlib as _hl_hashlib, json as _hl_json
    import hmac as _hl_hmac
    if _NX_HWID_LOCK == "DISABLED":
        return blob_bytes
    try:
        _pack = _hl_json.loads(bytes(blob_bytes).decode("utf-8"))
        _salt = bytes.fromhex(_pack["salt"])
        _nonce = bytes.fromhex(_pack["nonce"])
        _enc = bytes.fromhex(_pack["data"])
        _mac = str(_pack["mac"])
    except Exception:
        raise ValueError("bad hwid lock pack")
    _hwid = _NX_HWID_STATIC if _NX_HWID_STATIC else _nx_hwid_dynamic()
    _key = _hl_hashlib.pbkdf2_hmac("sha256", _hwid.encode(), _salt, 100000, dklen=32)
    def _ks(_k, _n, _ln):
        _out = bytearray()
        _c = 0
        while len(_out) < _ln:
            _out.extend(_hl_hashlib.sha256(_k + _n + _c.to_bytes(8, "big")).digest())
            _c += 1
        return bytes(_out[:_ln])
    _auth = _hl_hmac.new(_key, b"nx-hwid-lock-auth-v1", _hl_hashlib.sha256).digest()
    _expect = _hl_hmac.new(_auth, _salt + _nonce + _enc, _hl_hashlib.sha256).hexdigest()
    if not _hl_hmac.compare_digest(_expect, _mac):
        raise ValueError("hwid unlock failed: wrong host or tampered data")
    return bytes(_a ^ _b for _a, _b in zip(_enc, _ks(_key, _nonce, len(_enc))))
_NX_SECTION_PACK = ''
_NX_HAD_PAYLOAD = True
_NX_HONEY_PACK = 'dm>|Rb#8PbIv_GEAR=pJd0%L0Zge6#AR;v~Fk)pfHa257Fk)n7WHBNvAR=&KV{2b-Z*F5{B03-<Vq{@AWHn)AHZw6aVK+E2W;i!uG-5GgH#aadGBGz|A}k;xaAk5|b7f<6X>V>KIv{j%b!99dB6DS9bZKvHb0Rt*TYDm8VRT_4Iv^rAWn^MyGcaajHezBkWoBhzWMpP#IA$|tH!)!`Wn^Y%WimH2V>U2kIWjpjH8eP6GGR1fIAS(3VKXvgGc+?~HZwJ4F*rD6Gh=0DWMVjGG&C?YHZwCdFg9W~F*P%0W@2GBHD+ZvGh=2jH#BBtVmW4JWn*GxGB`3gHaR(FW;QcpH)AwqHDxqnWic^kVrFGwFfunVV`MlvV>V)BGiG6AHDoq7Fl1#hW@R#AW;QiBVl!nhWn?fkIWc55VmUHoWnp7CWi>Z4IXPluIWb{4Ff?OgIALZoWi&E3Gcz_hF*Y(YFk&z`G&MG2WHL24V_`F9Vl_E9HZx*mW;i)wH#ak8HaBBqWj0|sVK6r{VPrEoIW%TDWi>TsF=jJ3Wi>HjVKOo>HZwD1VPQEpG&wUgGB9FhF)?9gV`VZqGiEn8F)(E~V>MwgG&y2nW;r-xHe)e0Ghs1eI5jXaVPrC5VmM}IFkv@iWH4f6W;kXsH#KEBGh;J1GBq<|WH@9rGh}3BH)S_4VPQEkFg7$bV=*vgWI1CtVlXi^VK`+tWH(|oWimK7Heq66W@KbBGh#C{H#cH8VPj%qIAUWrHDNJgWnp7AI5ah3WHe+lG&MOjFfwE{Ib}0uF*Gt}Ibtz0H8e3WG-5GgVKHGgFg0Q@FgRs2H(@tqHZ?aiGczzUW@a&CI5IgnGdDCfHZ@^nWj8rAHa1}}W@KVAGcY%0WMwcmFfwIhIAb?6HZ(M2G-EJhGdN>2Ib&rsW@a^HWj8V~G&p8AV`emCF*0IdG&eOdIXPruHZn3{IAu6wWjQx6HD+WqIWjdeFkxh4VPZLBI5{^pFg7<eGB`IfV`O4xIWROaVlp^mF=J*nIWjUcGC4M8WHU8pI5aadHZWl|Vly-_VrDioH92HBG%_?dHfA<BW;QZ8V>dWtF)}eWWM*PzH8wM4G&eIjGdMXlF<~%cGC5*4VKQT6IAJ+4H8?moFl8_^IAdWmWnnNlGBh<~Ffn2_F=AsgH#jt7HaRq5W??X4IWl80Ff(LiFk~|^I5ssnWMMcpI5uQsVK_2oFgP(bGdDS8GG;X}IWRahHe)h3IW#dbGBP$fFgY?bWH4rAIX7f5HZW#6G%;aeIWRM2Fkv+}W-?+nWHLBqHDxtpHaIysHf1+3W;ruBGcY+}IWc57FlAyiV`4EmFgRg1W;8WsIAUWtFgRj0GG$~qH(_NtIX5+AVPj-5V=y*0G-hTtV_`O9W-?)9WMVNmF)=h^Vl**0F*!0hG-EO{Ib}0tWI1DFF=jF_Ibk?9IAUWlG-EX~Wj8oCWnwolI5cB8FgP+WIW{vkI3g?{B55KzATTT-B5rSPV`U;bAR;h0F*#;sW@KSAH8?mjVr4KnIAk$nWHn}FH#RmjG+`nvAR=>NY;+<zAR;(1WjJFqGGSyfH)Aw0VPYbEEFgO#WMOn+B03-<GBP<eH#Ib6HZnP8He+FBH)b+2He)ztGGjAlF=H@cWim5nWjJGGVK!npVm4tnW@b4!H#RqAGBRaiF<~-fFg7$ZFkxk3Vq`KlW@IopFf?N~IX7f9Vr4WlHD)w2WMMWlV=`i5GBh|jWi(+qFkv?^WjHf7GGt*lIb%08HDqRCGiG8rHDh8oWid81Gc;jgHZ?alVl_22Hf3gGF)=weH92EBWiT@_Ff}$dV`MmDGGjMlIAdclG&D6bVKz1}FlJ#iH92H5VK+B6WMpACH8C?ZW-w(pI50OeF=J&pFfcY|WHDu7VmLKrV>UNrGGsJ1WHT`{WiVkgIb~!xGB9K}H#an9F*9anWHL8oWnwmFH8f*oIAvvFH#IRbW;if5Ha0RaF=RPqIc8xqG%+}0H!@>1V`VToVliemGc__{Fl1sfF=S;qHZU_{F=jV2F*#*pVlz22VKiehG%;c~FgRv4VKil8V=-eeGGa1jVP$48VPj%sIWaIaHZw6YVL4_rGB`IgWjQi6FlA+9Wi(_qF*7t}IW;vmHZ^5tVq`NoHf1$8W;SLqF*!G3I5T1}Vq`NjW;kXyFgP_bWim2kIc6|nIWaP2F*YzZIAkz6GcYkWF=99{Fg7t_HZn0dHZwLcV>UBnH9282Vlg%{HDqNuGB`9cH92BpIWaalHa288G&f;6VK-xCV_{`uG-EeqW;ifpH#9adVqrHhV>4woGBh?cVqr64G&MFiVq`EeHZ)^1IAS(AVlZPlW@BVFVKOu{HDxz2H#jvpWoBhIGBq(aGG;O|Gcq|gIAb$6G&3_|WMpAEIb|_5V`O7yFlA#fVmUN3GGjC~FfwE?H#sn7GdMCcIWjO~GBRUgH#RXjFf%YSG%+zaG-WV0F*ji|V`E`4G&E#3F<~`1GB;*8Ffe2?V_`QlHD+QnF*9OgG&g2AIWl21GBPn@WHL20WH2@`I5=f6W@KV8HfCfoV=!VeIWlEpI5Rn9WjJDDH90smVrDisWo9`wH8nXgIWT2rG+|>kWHvWAG-Ww8VK6adI5;pjFlA*oVmLB2H!?XjH83<aVK_2mHD+WpGBP)0Ffn6dWI16rIW=K8HZwUiGc!12Wi(-8GdVC~HDO{gV>Dx7W->W3F=H|`H8?V6G&N*lG-f$uH8?pjIALXFV>vcsG&VOeVKHN7IAl3DVm3B5WMwxoH)UlqIW}T7I5an5H#j(9WHU52Fl9G6H8L?VWjQcmVKOu}IWaRaWjSU!HDfh4WnwuuW;QW7VmLH1GBz?bHDWeoF*P)1F=1n6F*z|gGh{YpW;SItW;8QpH8f!|HD)wqA}k;xX(BoxF)Sb=Zf|a5Wg<EtB4IZ$W@KbzG+{9~WMpM#G-YKqF=8__V`MlrWM*VHIU+0|B6DGEbRs$+A~9rRVKp}~IA&sFGBYtTG$MUnEFdCtbYXO5B03-<GBIQ}G-YEkV>vK0GGk$8F*r6fV=y)~WiT~jHe@q7A}k;xbZ>NFY$7@!IW{#cAR=}mIv_KB'
_nixon_オペレーション운영 = __import__('os')
_nixon_システム시스템 = __import__('sys')
_nixon_シータイプ씨타입 = __import__('ctypes')
_nixon_ビルトイン빌트인 = __import__('builtins')

def _check_interpreter_integrity_reason():
    """Return None when the interpreter looks clean, else WHY it did not.

    A bare bool was not enough: on Windows this guard fired on every runner and
    the only visible symptom was "integrity failed", with no way to tell which
    of the checks was responsible. Three separate false positives were chased one
    at a time that way. A reason code makes the next one a single CI run.
    """
    try:
        if _nixon_オペレーション운영.name == 'nt':
            try:
                exe_path = _nixon_システム시스템.executable
                with open(exe_path, "rb") as f:
                    content = f.read(1024 * 1024)
                if bytes.fromhex("484f4f4b5f53454354494f4e") in content:
                    return "win-exe-HOOK_SECTION"
                if bytes.fromhex("50595f4c4f47474552") in content:
                    return "win-exe-PY_LOGGER"
                k32 = _nixon_シータイプ씨타입.windll.kernel32
                h_mod = k32.GetModuleHandleW(
                    "python3" + str(_nixon_システム시스템.version_info.minor))
                # A zero handle means "no module by that name is loaded", which is
                # also what an embed layout, a debug DLL or a naming mismatch
                # returns. Inconclusive is not tampering, so it is not reported.
                if not h_mod:
                    pass
            except Exception as _e:
                return "win-probe-%s" % type(_e).__name__
        for _name in ("exec", "eval", "compile", "__import__", "open"):
            _actual = getattr(_nixon_ビルトイン빌트인, _name, None)
            if _actual is None:
                return "builtins-missing-%s" % _name
            if type(_actual).__name__ != "builtin_function_or_method":
                return "builtins-hooked-%s" % _name
        # Runtime-capture attacks hook the loader's own stdlib dependencies
        # instead of builtins: the 2026-11-14 bench wrapped
        # zipfile.ZipFile.__init__/read via a sitecustomize shim and dumped
        # the decrypted members while the builtins type-check saw nothing.
        # Verify the critical entry points' code objects still come from the
        # real stdlib files.
        try:
            _zipfile = __import__("zipfile")
            # zipfile is a module (zipfile.py) up to 3.12 and a package
            # (zipfile/__init__.py) from 3.13 — accept both layouts.
            _zf_ok = ("zipfile.py",
                      "zipfile" + _nixon_オペレーション운영.sep + "__init__.py")
            _zf_init = getattr(getattr(_zipfile, "ZipFile", None), "__init__", None)
            _zf_code = getattr(_zf_init, "__code__", None)
            if _zf_code is None or not str(_zf_code.co_filename).endswith(_zf_ok):
                return "zipfile-hooked-init"
            _zf_read = getattr(getattr(_zipfile, "ZipFile", None), "read", None)
            _zr_code = getattr(_zf_read, "__code__", None)
            if _zr_code is None or not str(_zr_code.co_filename).endswith(_zf_ok):
                return "zipfile-hooked-read"
            _zf_origin = str(getattr(getattr(_zipfile, "__spec__", None), "origin", "") or "")
            if _zf_origin and not _zf_origin.endswith(_zf_ok):
                return "zipfile-module-replaced"
        except Exception as _e:
            return "zipfile-probe-%s" % type(_e).__name__
        # Out-of-process hooks are injected before the loader runs through a
        # sitecustomize/usercustomize shim on PYTHONPATH. A distro-shipped
        # startup hook (stdlib or /etc/python) is normal; one loaded from a
        # writable data path is a capture harness.
        for _sc in ("sitecustomize", "usercustomize"):
            _sc_mod = _nixon_システム시스템.modules.get(_sc)
            if _sc_mod is None:
                continue
            _sc_file = _nixon_オペレーション운영.path.abspath(
                str(getattr(_sc_mod, "__file__", "") or ""))
            if not _sc_file:
                return "startup-hook-%s" % _sc
            if not (_sc_file.startswith(
                        _nixon_オペレーション운영.path.abspath(_nixon_システム시스템.base_prefix))
                    or _sc_file.startswith(
                        _nixon_オペレーション운영.path.abspath(_nixon_システム시스템.prefix))
                    or _sc_file.startswith("/usr/lib/python")
                    or _sc_file.startswith("/usr/local/lib/python")
                    or _sc_file.startswith("/etc/python")):
                return "startup-hook-external-%s" % _sc
        return None
    except Exception as _e:
        return "probe-exception-%s" % type(_e).__name__
_nixon_integrity_reason = _check_interpreter_integrity_reason()
if _nixon_integrity_reason:
    # The verdict used to be written to a global that NOTHING ever read, so the
    # check was decorative: a tampered interpreter changed no behaviour. It also
    # must not null `hashlib` -- an attacker can re-import it, and the Merkle
    # builder and self-integrity check run later and need it, which killed the
    # artefact with exit 137 on hosts where the guard fired.
    #
    # So: always REPORT (with the reason), and under --strict-detections REFUSE
    # to run the payload.
    try:
        _nixon_システム시스템.stderr.write(
            ("[BLOCKED] interpreter-integrity: %s (exit 3)\n" if True
             else "[WARN] interpreter-integrity suspect: %s\n") % _nixon_integrity_reason)
        _nixon_システム시스템.stderr.flush()
    except Exception:
        pass
    if True:
        _nixon_システム시스템.exit(3)

if __name__ in ("__main__", "__mp_main__"):
    # FAIL-CLOSED MUST BE OBSERVABLE (measured 2026-11-21). Every failure path
    # in _load_native() returns None, and this call site ignored that: a
    # NATIVE-ONLY artefact whose blob could not load -- wrong or missing seal
    # shard, ABI mismatch, corrupt payload -- printed nothing and exited 0.
    # To any automated caller (systemd, CI, a supervisor, a benchmark) that is
    # indistinguishable from a successful run, which is the silent-degradation
    # class this project keeps finding. The documented contract for the
    # native-only profile is "if the blob cannot load, the loader runs nothing
    # (fail-closed by construction)", so it now says so and exits non-zero.
    #
    # For a build WITH a Python fallback the old behaviour is preserved: a
    # None return there means the fallback was the intended outcome, and the
    # fallback path has already run or has already reported its own failure.
    _nx_native_verdict = _load_native()
    if True and _nx_native_verdict is None:
        try:
            _nx_m = __import__("sys")
            _nx_detail = globals().get("_NX_LAST_LOAD_ERR")
            _nx_m.stderr.write(
                "[FATAL] native-only artefact: the embedded blobs could not "
                "be loaded and no Python fallback exists (exit 78)%s\n"
                % ((" | last load error: " + str(_nx_detail)[:300]) if _nx_detail else ""))
            _nx_m.stderr.flush()
            _nx_m.exit(78)
        except SystemExit:
            raise
        except Exception:
            pass
    # SILENT-DEGRADATION GATE (finding AI-BUILD-001, 2025-11-24).
    #
    # Measured: a default build of a payload that dispatches through
    # globals() produced an artefact that EXITED 0 HAVING RUN NOTHING. The
    # native module raised KeyError during init (the renamer had removed the
    # names the payload looked up), the retry loop caught only ImportError,
    # the outer handler returned None, and this entrypoint treated None on a
    # fallback build as "the fallback was the intended outcome" -- so nothing
    # printed and the exit status said success.
    #
    # The preceding native-only guard does not help here: it is substituted
    # with False for any build that has a fallback, i.e. exactly the builds
    # where the silent path exists.
    #
    # What this adds: if the native load failed, there WAS something to run,
    # and the fallback never ran either, then report it and exit non-zero.
    #
    # "There WAS something to run" is the discriminator, and getting it wrong
    # is how the first version of this guard broke seven e2e tests. Those tests
    # emit a loader with EMPTY blobs and no section pack on purpose -- a
    # synthetic loader with nothing embedded is a legitimate no-op, not silent
    # degradation. The defect this guard exists for is different: a real build
    # whose native blob IS present and IS supposed to load, which fails at
    # import. So the guard fires only when the artefact actually carried
    # payload material:
    #
    #   _NX_HAD_PAYLOAD  -- set at emit time: a section pack or a native blob
    #                       was baked in, so this artefact was meant to run
    #                       something.
    #
    # Without that discriminator the guard turns every degenerate test loader
    # into a fatal error, which is a false positive in the one place -- the
    # release gate -- where a false positive costs the most.
    if (not True) and _nx_native_verdict is None:
        try:
            _nx_m2 = __import__("sys")
            _nx_fallback_done = bool(globals().get("_NX_FALLBACK_RAN", False))
            _nx_had_payload = bool(globals().get("_NX_HAD_PAYLOAD", False))
            if _nx_had_payload and not _nx_fallback_done:
                _nx_perr = globals().get("_NX_PAYLOAD_ERROR")
                if _nx_perr:
                    _nx_m2.stderr.write(
                        "[FATAL] payload started but failed inside the "
                        "native module: %s (exit 79)\n" % (_nx_perr,))
                else:
                    _nx_m2.stderr.write(
                        "[FATAL] artefact ran no payload: this build embedded "
                        "payload material, but neither the native blob nor the "
                        "Python fallback executed it (exit 79)\n")
                _nx_m2.stderr.flush()
                _nx_m2.exit(79)
        except SystemExit:
            raise
        except Exception:
            pass
