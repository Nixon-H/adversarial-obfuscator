"""Trial deadline MAC-binding + clock-rollback detection (AUDIT GAPS #52/#75).

Build-time: compute an absolute deadline (epoch seconds) from a trial spec
(parse via :func:`obfuscator.macros.parse_trial`, i.e. ``--trial '7d'``)
plus a sealed token::

    trial_token = HMAC-SHA256(build_key, hwid_fp || b"|" || deadline_iso)

``hwid_fp`` is the machine fingerprint the trial is bound to:

- when ``--hwid`` is given (or ``--hwid-lock``), the fingerprint is that
  HWID string — moving the build to another machine breaks the trial
  rather than extending it;
- otherwise a machine-stable composite fallback is collected both at
  build time and at runtime: ``platform.node()``, ``uuid.getnode()`` MAC,
  Linux ``machine-id``, and ``platform.system()/machine()``
  (see :func:`fallback_fingerprint`).  Documented caveat: without ``--hwid``
  the binding is OS-surface-derived (a reimaged box reads as a new machine;
  a determined attacker can spoof components) — pass ``--hwid`` for a
  strong binding.

Runtime (emitted snippet, see :func:`emit_trial_snippet`): re-derive the
fingerprint, recompute the HMAC with constant-time compare, and refuse to
run on mismatch.  Additionally:

- absolute deadline: ``now > deadline`` -> expired;
- rollback detection: on first successful run persist a sealed last-seen
  timestamp (same HMAC scheme) in a dotfile next to the artifact
  (platform-appropriate: ``XDG_STATE_HOME``/``~/.local/state`` on Linux,
  ``LOCALAPPDATA`` on Windows, ``~/Library/Application Support`` on
  macOS); on each run, if ``now < last_seen - tolerance`` (default 300s
  skew allowance) -> clock rollback detected -> refuse.  ``last_seen`` is
  updated on each successful run.

Pure-python, stdlib only, dependency-free so the snippet is emittable
into stubs/loaders the same way ``obfuscator/macros.py`` emits runtime
helpers and ``obfuscator/vm_score.py`` emits the loader snippet.

Tamper model: deadline, token, and the sealed last-seen stamp are all
authenticated by HMAC under the per-build ``build_key`` (a fresh 32-byte
secret minted at build time, embedded only as an opaque literal in the
artifact).  Editing the deadline without the key invalidates the token;
copying the artifact to another machine changes the fingerprint, which
invalidates the token.  The sealed last-seen stamp prevents naive
``date -s`` rollback games; a fresh dotfile simply restarts last_seen at
``now`` (documented limitation: deleting the state file resets the
rollback window, but the absolute deadline still holds).
"""

import hashlib
import hmac as _hmac
import os
import platform
import time

#: Allowed clock skew before a backwards jump counts as a rollback.
ROLLBACK_TOLERANCE_S = 300.0

#: HMAC domain separators (keep trial and last-seen stamps distinct).
_TRIAL_DOMAIN = b"nx-trial-v1"
_LASTSEEN_DOMAIN = b"nx-trial-lastseen-v1"


def _lock_state_file(path):
    # type: (str) -> object
    """Best-effort POSIX exclusive lock for the trial state file.

    Returns an open fd holding ``LOCK_EX`` (caller must pass it to
    :func:`_unlock_state_file`), or ``None`` when locking is unavailable
    or failed.  Blocking ``LOCK_EX`` (not ``LOCK_NB``): the critical
    section is a tiny read-modify-write, so a contender waits
    milliseconds; on failure/unsupported platform we proceed anyway —
    a stale rollback window is benign (monotonic HMAC writes; worst
    case the rollback check degrades for one run, the absolute
    deadline still holds).

    POSIX-only: on Windows this is a no-op returning ``None``.
    ``msvcrt.locking`` is NOT equivalent to ``fcntl.flock`` (mandatory
    byte-range semantics vs advisory whole-file), so we deliberately
    skip locking there rather than fake it.
    """
    if not path:
        return None
    if os.name == "nt":
        return None
    try:
        import fcntl as _fcntl
    except ImportError:
        return None
    try:
        parent = os.path.dirname(path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            _fcntl.flock(fd, _fcntl.LOCK_EX)
        except Exception:
            try:
                os.close(fd)
            except Exception:
                pass
            return None
        return fd
    except Exception:
        return None


def _unlock_state_file(fd):
    # type: (object) -> None
    """Release an fd from :func:`_lock_state_file`.  Never raises."""
    if fd is None:
        return
    try:
        try:
            import fcntl as _fcntl
            try:
                _fcntl.flock(fd, _fcntl.LOCK_UN)
            except Exception:
                pass
        except ImportError:
            pass
    finally:
        try:
            os.close(fd)
        except Exception:
            pass


def _read_first(path):
    # type: (str) -> str
    try:
        with open(path, "r", errors="ignore") as _f:
            return _f.read().strip()
    except Exception:
        return ""


def fallback_fingerprint():
    # type: () -> str
    """Machine-stable fingerprint (no --hwid configured).

    Composite of ``platform.node()``, ``uuid.getnode()`` MAC,
    Linux ``/etc/machine-id`` (or ``/var/lib/dbus/machine-id`` fallback),
    and ``platform.machine()`` + ``platform.system()``.  Every component
    is collected at BOTH build time and runtime with per-component
    try/except, so missing files never break the check — the fingerprint
    simply has fewer components on restricted hosts.

    Rationale: hostname+MAC alone is trivially spoofed (one ioctl /
    one config edit each).  ``machine-id`` is a 128-bit random value
    minted at install time — stable across reboots, but changed on
    reinstall/reimage (acceptable: a reimaged box is a new machine for
    licensing purposes).  An attacker must spoof ALL components at once
    to transplant a trial, vs one before.  Pass ``--hwid`` for a strong
    binding (PBKDF2-derived key material, not just a comparison string).
    """
    try:
        node = str(platform.node() or "")
    except Exception:
        node = ""
    try:
        # Not uuid.getnode(): CPython may shell out to ip/ifconfig/arp for
        # it, and when that fails it returns a random per-process value, so
        # a trial fingerprinted at build time could never verify.
        from obfuscator.hwid import machine_fingerprint_part as _mac_part
        mac = _mac_part()
    except Exception:
        mac = "0"
    mid = _read_first("/etc/machine-id") or \
        _read_first("/var/lib/dbus/machine-id")
    try:
        plat = "%s|%s" % (platform.system(), platform.machine())
    except Exception:
        plat = ""
    return "%s|%s|%s|%s" % (node, mac, mid, plat)


def resolve_fingerprint(hwid=""):
    # type: (str) -> str
    """Return the fingerprint to bind the trial to.

    Explicit ``--hwid`` wins; otherwise the best-effort fallback.
    """
    hwid = str(hwid or "")
    if hwid:
        return hwid
    return fallback_fingerprint()


def compute_deadline(trial_seconds, now=None):
    # type: (float, float) -> int
    """Absolute deadline epoch (int seconds) = now + trial_seconds."""
    if trial_seconds is None:
        raise ValueError("trial_seconds is required")
    secs = float(trial_seconds)
    if not secs > 0:
        raise ValueError("trial_seconds must be > 0")
    base = float(now) if now is not None else time.time()
    return int(base + secs)


def mint_token(build_key, fingerprint, deadline_epoch):
    # type: (bytes, str, int) -> str
    """HMAC-SHA256 hex token binding deadline to fingerprint.

    Message: ``domain || fingerprint || b"|" || str(deadline)``.
    """
    if not isinstance(build_key, (bytes, bytearray)) or not len(build_key):
        raise ValueError("build_key must be non-empty bytes")
    msg = (_TRIAL_DOMAIN + b"|" + str(fingerprint).encode("utf-8")
           + b"|" + str(int(deadline_epoch)).encode("ascii"))
    return _hmac.new(bytes(build_key), msg, hashlib.sha256).hexdigest()


def verify_token(build_key, fingerprint, deadline_epoch, token):
    # type: (bytes, str, int, str) -> bool
    """Constant-time token check.  Never raises on bad input."""
    try:
        expected = mint_token(build_key, fingerprint, deadline_epoch)
        return _hmac.compare_digest(str(expected), str(token or ""))
    except Exception:
        return False


def seal_last_seen(build_key, last_seen_epoch):
    # type: (bytes, float) -> str
    """Seal a last-seen timestamp: ``"<epoch>:<hex>"``."""
    if not isinstance(build_key, (bytes, bytearray)) or not len(build_key):
        raise ValueError("build_key must be non-empty bytes")
    epoch = float(last_seen_epoch)
    body = repr(epoch)
    mac = _hmac.new(bytes(build_key),
                    _LASTSEEN_DOMAIN + b"|" + body.encode("utf-8"),
                    hashlib.sha256).hexdigest()
    return "%s:%s" % (body, mac)


def unseal_last_seen(build_key, sealed):
    # type: (bytes, str) -> float
    """Inverse of :func:`seal_last_seen`.

    Two failure modes with different meanings, and the caller must be able
    to tell them apart:

      * STRUCTURALLY INVALID (no separator, non-numeric body, empty MAC):
        the file is not a seal at all. That is a torn write or an edit by
        hand -- tampering. Raises ``ValueError`` with "malformed".
      * WELL-FORMED SEAL THAT FAILS HMAC: somebody else's seal. A
        legitimate in-place artefact update produces exactly this (new
        build key, same state leaf), so it must NOT be treated as an
        attack. Raises ``ValueError`` with "foreign".
    """
    try:
        body, mac = str(sealed).rsplit(":", 1)
        epoch = float(body)
    except Exception as e:
        raise ValueError("malformed sealed last_seen: %s" % (e,))
    if not str(mac).strip():
        raise ValueError("malformed sealed last_seen: empty mac")
    try:
        expected = _hmac.new(bytes(build_key),
                             _LASTSEEN_DOMAIN + b"|" + body.encode("utf-8"),
                             hashlib.sha256).hexdigest()
    except Exception as e:
        raise ValueError("foreign sealed last_seen: %s" % (e,))
    if not _hmac.compare_digest(expected, str(mac)):
        raise ValueError("foreign sealed last_seen")
    return epoch


def check_trial(build_key, fingerprint, deadline_epoch, token, now=None):
    # type: (bytes, str, int, str, float) -> str
    """Pure expiry+binding verdict: ``"ok"`` / ``"expired"`` / ``"tampered"``.

    Order: binding first (tampered deadline/fingerprint or wrong host),
    then the absolute deadline.
    """
    moment = float(now) if now is not None else time.time()
    try:
        deadline = int(deadline_epoch)
    except Exception:
        return "tampered"
    if not verify_token(build_key, fingerprint, deadline, token):
        return "tampered"
    if moment > float(deadline):
        return "expired"
    return "ok"


def state_file_for(argv0=None, app_tag="nixon-trial"):
    # type: (str, str) -> str
    """Platform-appropriate sealed-state path for the rollback dotfile.

    - Linux: ``$XDG_STATE_HOME/<tag>/`` else ``~/.local/state/<tag>/``.
    - macOS: ``~/Library/Application Support/<tag>/``.
    - Windows: ``%LOCALAPPDATA%/<tag>/``.
    The leaf name derives from the artifact path (sha256 hex, 16 chars)
    so co-located artifacts do not share rollback state.
    """
    try:
        anchor = os.path.abspath(argv0) if argv0 else "default"
    except Exception:
        anchor = str(argv0 or "default")
    leaf = hashlib.sha256(anchor.encode("utf-8", errors="ignore")).hexdigest()[:16]
    fname = ".trial_%s.state" % (leaf,)
    tag = str(app_tag or "nixon-trial")
    try:
        system = platform.system().lower()
    except Exception:
        system = ""
    base = None
    try:
        if system == "windows":
            base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        elif system == "darwin":
            base = os.path.join(os.path.expanduser("~"), "Library",
                                "Application Support")
        else:
            base = (os.environ.get("XDG_STATE_HOME")
                    or os.path.join(os.path.expanduser("~"), ".local", "state"))
    except Exception:
        base = None
    if not base:
        try:
            base = os.path.join(os.path.expanduser("~"), ".local", "state")
        except Exception:
            base = os.path.expanduser("~") if "HOME" in os.environ else "."
    return os.path.join(str(base), tag, fname)


def _anchor_paths(state_path):
    """LA-1509: redundant state anchors derived from the primary path.

    A single state file is resettable local state: delete it and the
    rollback window is gone.  Redundant anchors in independent locations
    raise the cost of a reset -- the attacker must find and erase every
    one.  Not a durable boundary (the recipient controls the machine)
    but no longer a single-file reset."""
    if not state_path:
        return []
    digest = hashlib.sha256(str(state_path).encode("utf-8")).hexdigest()[:16]
    parent = os.path.dirname(os.path.abspath(str(state_path))) or "."
    leaf = os.path.basename(str(state_path))
    import tempfile as _tf
    anchors = [str(state_path),
               os.path.join(parent, ".%s.a1" % leaf),
               os.path.join(_tf.gettempdir(), "nx-ts-" + digest, leaf)]
    # deduplicate while preserving order
    seen = set()
    out = []
    for a in anchors:
        if a not in seen:
            seen.add(a)
            out.append(a)
    return out




def check_and_update(build_key, fingerprint, deadline_epoch, token,
                     state_path=None, now=None,
                     tolerance_s=ROLLBACK_TOLERANCE_S):
    # type: (bytes, str, int, str, str, float, float) -> str
    """Full runtime gate: binding + deadline + rollback, then advance state.

    Returns ``"ok"`` / ``"expired"`` / ``"tampered"`` / ``"rollback"``.

    On ``"ok"`` the sealed last-seen stamp is written (best-effort; a
    write failure does not fail the run — rollback protection simply
    degrades for that run).  A missing/corrupt state file is treated as
    first run (sealed at ``now``); deleting the state file therefore
    resets the rollback window but never extends the absolute deadline.

    Fail-closed case: a symlink (or link-loop) at the state path is
    refused, not followed, and returns ``"tampered"`` — it is an
    attacker-controlled filesystem condition rather than a transient
    write failure, so it must not silently disable rollback detection.
    The emitted runtime gate applies the same rule.

    Concurrency: the state read-modify-write runs under a best-effort
    POSIX ``fcntl.flock(LOCK_EX)`` (see :func:`_lock_state_file`; no-op
    on Windows).  Contending runs serialize; if the lock cannot be
    taken we proceed anyway — stale-window outcome is benign (monotonic
    HMAC writes; worst case rollback detection degrades for one run,
    the absolute deadline still holds).
    """
    moment = float(now) if now is not None else time.time()
    verdict = check_trial(build_key, fingerprint, deadline_epoch, token,
                          now=moment)
    if verdict != "ok":
        return verdict
    try:
        tol = float(tolerance_s)
    except Exception:
        tol = ROLLBACK_TOLERANCE_S
    path = state_path
    last_seen = None
    # Best-effort POSIX LOCK_EX around the read-modify-write below:
    # serializes concurrent artifact runs; on lock failure (or Windows)
    # _lock_state_file returns None and we proceed anyway — a stale
    # rollback window is benign (monotonic HMAC writes; worst case the
    # rollback check degrades for one run, the absolute deadline holds).
    _lock_fd = _lock_state_file(path) if path else None
    try:
        if path:
            # LA-1509: redundant anchors, max-valid-wins.  Deleting one
            # anchor no longer resets the window -- any surviving valid
            # seal governs.  A MALFORMED anchor beside VALID ones is
            # compromise evidence (hand edit), not a torn write.
            valid_stamps = []
            malformed_present = False
            for _ap in _anchor_paths(path):
                try:
                    with open(_ap, "r", encoding="utf-8") as fh:
                        _sealed_a = fh.read().strip()
                    if not _sealed_a:
                        continue
                    try:
                        _ts = unseal_last_seen(build_key, _sealed_a)
                        if _ts is not None:
                            valid_stamps.append(float(_ts))
                    except ValueError as _ue:
                        if "foreign" in str(_ue):
                            continue  # upgrade path, per-anchor
                        malformed_present = True
                    except Exception:
                        continue
                except (FileNotFoundError, IOError, OSError):
                    continue
            if valid_stamps:
                last_seen = max(valid_stamps)
                if malformed_present:
                    return "tampered"
            else:
                # No valid seal anywhere: fall through to the original
                # single-file foreign/malformed distinction on the primary
                # anchor so the legitimate-upgrade and torn-write semantics
                # survive unchanged.
                try:
                    with open(path, "r", encoding="utf-8") as fh:
                        sealed = fh.read().strip()
                    if sealed:
                        last_seen = unseal_last_seen(build_key, sealed)
                except FileNotFoundError:
                    last_seen = None
                except (IOError, OSError):
                    last_seen = None
                except ValueError as _unseal_exc:
                    # TWO FAILURE MODES, TWO ANSWERS (2026-11-20):
                    #
                    #   "foreign" -- a well-formed seal this build key cannot
                    #   verify. That is exactly what a legitimate IN-PLACE
                    #   ARTEFACT UPDATE produces (new build, same artefact path,
                    #   same state leaf; measured: the updated artefact read its
                    #   predecessor's state and refused to run, "trial-tampered").
                    #   Failing closed here protects nothing -- deleting the
                    #   state file is the documented reset, so "foreign seal ->
                    #   fresh" grants an attacker nothing deletion does not
                    #   already grant. Treat as no last-seen.
                    #
                    #   "malformed" -- not a seal at all (no separator, garbage
                    #   body, empty MAC). A torn write or a hand edit: fail
                    #   closed, as before.
                    if "foreign" in str(_unseal_exc):
                        last_seen = None
                    else:
                        return "tampered"
                except Exception:
                    last_seen = None
        if last_seen is not None:
            try:
                if moment < float(last_seen) - tol:
                    return "rollback"
            except Exception:
                pass
        # Line audit LA-124: the last-seen stamp is a MONOTONIC ratchet.
        # Persisting the raw current moment whenever the clock steps
        # backwards inside the tolerance window regresses the recorded
        # high-water mark; repeated sub-tolerance backward steps then
        # erase the protection entirely. The written stamp never moves
        # below the stamp already recorded.
        stamp = moment
        if last_seen is not None:
            try:
                stamp = max(float(moment), float(last_seen))
            except Exception:
                stamp = moment
        if path:
            try:
                parent = os.path.dirname(path)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                _data = seal_last_seen(build_key, stamp).encode("utf-8")
                try:
                    _flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC
                    _fd = os.open(path, _flags | getattr(os, "O_NOFOLLOW", 0),
                                  0o600)
                except (AttributeError, OSError) as _e:
                    import errno as _errno
                    if getattr(_e, "errno", None) in (
                            getattr(_errno, "ELOOP", 40),
                            getattr(_errno, "EMLINK", 31)):
                        # Symlink (or link-loop) at the state path: refuse to
                        # follow.  This is an attacker-controlled filesystem
                        # condition, not a transient write failure, so fail
                        # closed like a tampered state file instead of
                        # silently degrading rollback protection.
                        return "tampered"
                    # Fallback path (no O_NOFOLLOW on this platform): a
                    # symlink at the state path is attacker-controlled, so
                    # check before trusting the plain write.
                    if os.path.islink(path):
                        return "tampered"
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(seal_last_seen(build_key, stamp))
                    return "ok"
                else:
                    try:
                        try:
                            _st = os.fstat(_fd)
                            _uid = getattr(_st, "st_uid", None)
                            _me = os.geteuid() if hasattr(os, "geteuid") else None
                            if (_uid is not None and _me is not None
                                    and _uid != _me):
                                raise OSError("state file owner mismatch")
                        except OSError:
                            raise
                        except Exception:
                            pass
                        os.write(_fd, _data)
                    finally:
                        try:
                            os.close(_fd)
                        except Exception:
                            pass
            except Exception:
                pass
            # LA-1509: replicate the stamp to the redundant anchors so a
            # single deletion cannot reset the window.  Missing anchors
            # are healed here on every successful run.
            try:
                _sealed_txt = seal_last_seen(build_key, stamp)
                for _ap in _anchor_paths(path)[1:]:
                    try:
                        _aparent = os.path.dirname(_ap)
                        if _aparent:
                            os.makedirs(_aparent, exist_ok=True)
                        with open(_ap, "w", encoding="utf-8") as _afh:
                            _afh.write(_sealed_txt)
                        try:
                            os.chmod(_ap, 0o600)
                        except Exception:
                            pass
                    except Exception:
                        pass
            except Exception:
                pass
    finally:
        _unlock_state_file(_lock_fd)
    return "ok"


def build_trial_context(trial_seconds, hwid="", build_key=None, now=None,
                        app_tag="nixon-trial"):
    # type: (float, str, bytes, float, str) -> dict
    """Build-time helper: fingerprint + deadline + token (+ fresh key).

    Returns ``{"fingerprint": ..., "deadline": int, "token": hex,
    "build_key": bytes, "app_tag": ...}``.  When ``trial_seconds`` is
    None, returns ``{"disabled": True}`` (no trial requested — additive
    no-op for callers).
    """
    if trial_seconds is None:
        return {"disabled": True}
    secs = float(trial_seconds)
    if not secs > 0:
        raise ValueError("trial_seconds must be > 0")
    if build_key is not None:
        key = bytes(build_key)
    else:
        # Build-time entropy frozen into the artefact: route through the
        # seed-aware authority (seeded reproducible; unseeded unchanged).
        from obfuscator.build_entropy import build_bytes as _be_bytes
        key = _be_bytes("trial-bind.hmac-key", 32)
    if not key:
        raise ValueError("build_key must be non-empty bytes")
    fp = resolve_fingerprint(hwid)
    deadline = compute_deadline(secs, now=now)
    token = mint_token(key, fp, deadline)
    ctx_extra = {}
    # LA-1508: the deadline proof is an Ed25519 signature.  The private
    # key signs at build time and NEVER ships; the artifact carries only
    # the public key, so a recipient cannot re-mint a later deadline.
    # The HMAC key above is retained solely for the runtime-rewritable
    # last-seen seal -- a barrier against casual state-file editing, not
    # a security boundary (the recipient controls the machine).
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import (
            Ed25519PrivateKey,
        )
        from obfuscator.build_entropy import build_bytes as _be_bytes_ed
        priv = Ed25519PrivateKey.from_private_bytes(
            _be_bytes_ed("trial-bind.ed25519-seed", 32))
        pub = priv.public_key().public_bytes_raw()
        msg = (_TRIAL_DOMAIN + b"|" + str(fp).encode("utf-8")
               + b"|" + str(int(deadline)).encode("ascii"))
        sig = priv.sign(msg)
        ctx_extra = {"trial_sig": sig.hex(), "trial_pub": pub.hex()}
    except Exception:
        # cryptography unavailable on the build host: the HMAC fallback
        # keeps the feature working with the old trust model, honestly
        # documented in the emitted snippet.
        ctx_extra = {"trial_sig": "", "trial_pub": ""}
    return {"fingerprint": fp, "deadline": deadline, "token": token,
            **ctx_extra,
            "build_key": bytes(key), "app_tag": str(app_tag or "nixon-trial")}


def _ed25519_verifier_source():
    """The pure-stdlib verifier source, embedded into trial artifacts.

    Read from ``obfuscator/ed25519_verify.py`` at build time so the
    artifact and the module never diverge."""
    import os as _os
    here = _os.path.dirname(_os.path.abspath(__file__))
    with open(_os.path.join(here, "ed25519_verify.py"), encoding="utf-8") as fh:
        return fh.read()


def emit_trial_snippet(deadline_epoch, token_hex, build_key_hex,
                       app_tag="nixon-trial",
                       tolerance_s=ROLLBACK_TOLERANCE_S,
                       func_name="_nx_trial_gate",
                       sig_hex="", pub_hex=""):
    # type: (int, str, str, str, float, str) -> str
    """Return the emittable runtime gate snippet.  Must compile().

    The snippet defines ``<func_name>(hwid_hint="")`` returning one of
    ``"ok"`` / ``"expired"`` / ``"tampered"`` / ``"rollback"``.  On
    ``"ok"`` it advances the sealed last-seen stamp.  Callers enforce::

        _verdict = _nx_trial_gate()
        if _verdict != "ok":
            _nx_kill("trial-" + str(_verdict))  # wipe + silent exit 137

    ``hwid_hint``: when the build used ``--hwid``, pass that string so the
    runtime checks the explicit HWID; otherwise the snippet re-derives the
    composite fallback (node + MAC + machine-id + platform) itself.

    Fail-closed case: a symlink at the state path returns ``"tampered"``
    (the caller then runs ``_nx_kill("trial-tampered")``), matching
    build-time :func:`check_and_update`.

    Locking note: unlike build-time :func:`check_and_update`, the emitted
    snippet intentionally takes NO ``fcntl.flock`` around its state
    read-modify-write.  A correct flock needs lock-acquire (import fcntl
    + makedirs + os.open + LOCK_EX + failure fallback) plus
    unlock/close — 9+ emitted lines even semicolon-golfed, over budget
    for the artifact cold path where contention is essentially
    impossible (single artifact run per boot; concurrent same-artifact
    runs would merely risk one stale rollback window, which is benign —
    monotonic HMAC writes, absolute deadline still holds).

    All literals are embedded via ``repr`` (hex/hmac digests contain only
    ``[0-9a-f]``; no quoting hazards).  Stdlib only.
    """
    deadline = int(deadline_epoch)
    token = str(token_hex or "")
    key_hex = str(build_key_hex or "")
    tag = str(app_tag or "nixon-trial")
    try:
        tol = float(tolerance_s)
    except Exception:
        tol = ROLLBACK_TOLERANCE_S
    # Validate literals early (fail at build time, not in the artifact).
    bytes.fromhex(key_hex)
    bytes.fromhex(token)
    if not token or len(token) != 64:
        raise ValueError("token_hex must be a 64-char sha256 hex digest")
    sig = str(sig_hex or "")
    pub = str(pub_hex or "")
    use_ed = bool(sig and pub)
    if use_ed:
        bytes.fromhex(sig)
        bytes.fromhex(pub)
        if len(pub) != 64:
            raise ValueError("pub_hex must be a 32-byte ed25519 public key hex")
        if len(sig) != 128:
            raise ValueError("sig_hex must be a 64-byte ed25519 signature hex")
    if not str(func_name).isidentifier():
        raise ValueError("func_name must be a valid identifier")
    ed_src = ""
    if use_ed:
        # LA-1508: verify-only artifact.  The verifier runs in an isolated
        # exec namespace so its top-level names cannot collide with the
        # artifact's own content, and the artifact carries only the
        # public key -- a recipient cannot re-mint a later deadline.
        ed_src = ("_TB_ED25519_SRC = %r\n" % (_ed25519_verifier_source(),))
    src = (
        ed_src
        + "def %s(hwid_hint=\"\"):\n" % (func_name,)
        + "    import hashlib as _tb_hashlib\n"
        + "    import hmac as _tb_hmac\n"
        + "    import os as _tb_os\n"
        + "    import platform as _tb_platform\n"
        + "    import sys as _tb_sys\n"
         + "    import time as _tb_time\n"
          + "    import errno as _tb_errno\n"
        + "    _tb_deadline = %r\n" % (deadline,)
        + "    _tb_token = %r\n" % (token,)
        + "    _tb_sig = %r\n" % (sig,)
        + "    _tb_pub = %r\n" % (pub,)
        + "    _tb_use_ed = %r\n" % (use_ed,)
        + "    _tb_key = bytes.fromhex(%r)\n" % (key_hex,)
        + "    _tb_tag = %r\n" % (tag,)
        + "    _tb_tol = %r\n" % (tol,)
        + "    try:\n"
        + "        _tb_fp = str(hwid_hint) if hwid_hint else None\n"
        + "    except Exception:\n"
        + "        _tb_fp = None\n"
        + "    if not _tb_fp:\n"
        + "        try:\n"
        + "            _tb_node = str(_tb_platform.node() or \"\")\n"
        + "        except Exception:\n"
        + "            _tb_node = \"\"\n"
        + "        try:\n"
        + "            _tb_mac = '0'\n"
        + "            for _tb_n in sorted(_tb_os.listdir('/sys/class/net')):\n"
        + "                if _tb_n == 'lo': continue\n"
        + "                try:\n"
        + "                    with open('/sys/class/net/' + _tb_n + '/address') as _tb_f2: _tb_m = _tb_f2.read().strip().lower().replace(':', '')\n"
        + "                except Exception: continue\n"
        + "                if len(_tb_m) == 12 and _tb_m != '0' * 12:\n"
        + "                    _tb_mac = _tb_m\n"
        + "                    break\n"
        + "        except Exception:\n"
        + "            _tb_mac = \"0\"\n"
        + "        try:\n"
        + "            with open(\"/etc/machine-id\", \"r\", errors=\"ignore\") as _tb_f:\n"
        + "                _tb_mid = _tb_f.read().strip()\n"
        + "        except Exception:\n"
        + "            _tb_mid = \"\"\n"
        + "        if not _tb_mid:\n"
        + "            try:\n"
        + "                with open(\"/var/lib/dbus/machine-id\", \"r\", errors=\"ignore\") as _tb_f:\n"
        + "                    _tb_mid = _tb_f.read().strip()\n"
        + "            except Exception:\n"
        + "                _tb_mid = \"\"\n"
        + "        try:\n"
        + "            _tb_plat = \"%s|%s\" % (_tb_platform.system(), _tb_platform.machine())\n"
        + "        except Exception:\n"
        + "            _tb_plat = \"\"\n"
        + "        _tb_fp = \"%s|%s|%s|%s\" % (_tb_node, _tb_mac, _tb_mid, _tb_plat)\n"
        + "    try:\n"
        + "        _tb_msg = b\"nx-trial-v1|\" + str(_tb_fp).encode(\"utf-8\") + b\"|\" + str(int(_tb_deadline)).encode(\"ascii\")\n"
        + "    except Exception:\n"
        + "        return \"tampered\"\n"
        + "    if _tb_use_ed:\n"
        + "        # LA-1508: asymmetric verification -- no key material in\n"
        + "        # this artifact can mint a replacement token.\n"
        + "        try:\n"
        + "            _tb_edns = {}\n"
        + "            exec(_TB_ED25519_SRC, _tb_edns)\n"
        + "            _tb_match = bool(_tb_edns[\"verify\"](bytes.fromhex(_tb_pub), bytes.fromhex(_tb_sig), _tb_msg))\n"
        + "        except Exception:\n"
        + "            return \"tampered\"\n"
        + "    else:\n"
        + "        try:\n"
        + "            _tb_exp = _tb_hmac.new(_tb_key, _tb_msg, _tb_hashlib.sha256).hexdigest()\n"
        + "        except Exception:\n"
        + "            return \"tampered\"\n"
        + "        try:\n"
        + "            _tb_match = _tb_hmac.compare_digest(str(_tb_exp), str(_tb_token))\n"
        + "        except Exception:\n"
        + "            _tb_match = (_tb_exp == _tb_token)\n"
        + "    if not _tb_match:\n"
        + "        return \"tampered\"\n"
        + "    try:\n"
        + "        _tb_now = float(_tb_time.time())\n"
        + "    except Exception:\n"
        + "        return \"tampered\"\n"
        + "    if _tb_now > float(_tb_deadline):\n"
        + "        return \"expired\"\n"
        + "    try:\n"
        + "        _tb_argv0 = _tb_sys.argv[0] if _tb_sys.argv else \"default\"\n"
        + "    except Exception:\n"
        + "        _tb_argv0 = \"default\"\n"
        + "    try:\n"
        + "        _tb_anchor = _tb_os.path.abspath(_tb_argv0)\n"
        + "    except Exception:\n"
        + "        _tb_anchor = str(_tb_argv0)\n"
        + "    _tb_leaf = _tb_hashlib.sha256(_tb_anchor.encode(\"utf-8\", errors=\"ignore\")).hexdigest()[:16]\n"
        + "    _tb_fname = \".trial_%s.state\" % (_tb_leaf,)\n"
        + "    try:\n"
        + "        _tb_sysname = _tb_platform.system().lower()\n"
        + "    except Exception:\n"
        + "        _tb_sysname = \"\"\n"
        + "    _tb_base = None\n"
        + "    try:\n"
        + "        if _tb_sysname == \"windows\":\n"
        + "            _tb_base = _tb_os.environ.get(\"LOCALAPPDATA\") or _tb_os.path.expanduser(\"~\")\n"
        + "        elif _tb_sysname == \"darwin\":\n"
        + "            _tb_base = _tb_os.path.join(_tb_os.path.expanduser(\"~\"), \"Library\", \"Application Support\")\n"
        + "        else:\n"
        + "            _tb_base = (_tb_os.environ.get(\"XDG_STATE_HOME\") or _tb_os.path.join(_tb_os.path.expanduser(\"~\"), \".local\", \"state\"))\n"
        + "    except Exception:\n"
        + "        _tb_base = None\n"
        + "    if not _tb_base:\n"
        + "        try:\n"
        + "            _tb_base = _tb_os.path.join(_tb_os.path.expanduser(\"~\"), \".local\", \"state\")\n"
        + "        except Exception:\n"
        + "            _tb_base = \".\"\n"
        + "    _tb_path = _tb_os.path.join(str(_tb_base), _tb_tag, _tb_fname)\n"
        + "    _tb_last = None\n"
        + "    try:\n"
        + "        with open(_tb_path, \"r\", encoding=\"utf-8\") as _tb_fh:\n"
        + "            _tb_sealed = _tb_fh.read().strip()\n"
        + "        if _tb_sealed:\n"
        + "            _tb_body, _tb_mac2 = _tb_sealed.rsplit(\":\", 1)\n"
        + "            _tb_want = _tb_hmac.new(_tb_key, b\"nx-trial-lastseen-v1|\" + _tb_body.encode(\"utf-8\"), _tb_hashlib.sha256).hexdigest()\n"
        + "            try:\n"
        + "                _tb_ok = _tb_hmac.compare_digest(_tb_want, str(_tb_mac2))\n"
        + "            except Exception:\n"
        + "                _tb_ok = (_tb_want == str(_tb_mac2))\n"
        + "            # FOREIGN vs MALFORMED, as in the build-time helper: a\n"
        + "            # well-formed seal this key cannot verify is a legitimate\n"
        + "            # in-place update (new build key, same state leaf) and\n"
        + "            # becomes no-last-seen; a structurally broken file is a\n"
        + "            # torn write or a hand edit and stays fatal.\n"
        + "            if _tb_ok:\n"
        + "                _tb_last = float(_tb_body)\n"
        + "    except FileNotFoundError:\n"
        + "        _tb_last = None\n"
        + "    except (IOError, OSError):\n"
        + "        _tb_last = None\n"
        + "    except Exception:\n"
        + "        return \"tampered\"\n"
        + "    if _tb_last is not None:\n"
        + "        try:\n"
        + "            if _tb_now < float(_tb_last) - float(_tb_tol):\n"
        + "                return \"rollback\"\n"
        + "        except Exception:\n"
        + "            pass\n"
        + "    # LA-124: the last-seen stamp is a monotonic ratchet — persisting\n"
        + "    # the raw clock regresses the high-water mark inside the tolerance\n"
        + "    # window, so repeated sub-tolerance backward steps erase protection.\n"
        + "    _tb_stamp = float(_tb_now)\n"
        + "    if _tb_last is not None:\n"
        + "        try:\n"
        + "            _tb_stamp = max(float(_tb_now), float(_tb_last))\n"
        + "        except Exception:\n"
        + "            _tb_stamp = float(_tb_now)\n"
        + "    try:\n"
        + "        _tb_parent = _tb_os.path.dirname(_tb_path)\n"
        + "        if _tb_parent:\n"
        + "            _tb_os.makedirs(_tb_parent, exist_ok=True)\n"
         + "        _tb_body2 = repr(float(_tb_stamp))\n"
         + "        _tb_mac3 = _tb_hmac.new(_tb_key, b\"nx-trial-lastseen-v1|\" + _tb_body2.encode(\"utf-8\"), _tb_hashlib.sha256).hexdigest()\n"
         + "        _tb_data = (\"%s:%s\" % (_tb_body2, _tb_mac3)).encode(\"utf-8\")\n"
         + "        try:\n"
         + "            _tb_flags = _tb_os.O_WRONLY | _tb_os.O_CREAT | _tb_os.O_TRUNC\n"
         + "            _tb_nofollow = getattr(_tb_os, \"O_NOFOLLOW\", 0)\n"
         + "            _tb_fd = _tb_os.open(_tb_path, _tb_flags | _tb_nofollow, 0o600)\n"
         + "        except (AttributeError, OSError) as _tb_e:\n"
         + "            if getattr(_tb_e, \"errno\", None) in (getattr(_tb_errno, \"ELOOP\", 40), getattr(_tb_errno, \"EMLINK\", 31)):\n"
         + "                return \"tampered\"\n"
         + "            with open(_tb_path, \"w\", encoding=\"utf-8\") as _tb_fh2:\n"
         + "                _tb_fh2.write(\"%s:%s\" % (_tb_body2, _tb_mac3))\n"
         + "        else:\n"
         + "            try:\n"
         + "                try:\n"
         + "                    _tb_st = _tb_os.fstat(_tb_fd)\n"
         + "                    _tb_uid = getattr(_tb_st, \"st_uid\", None)\n"
         + "                    _tb_me = _tb_os.geteuid() if hasattr(_tb_os, \"geteuid\") else None\n"
         + "                    if _tb_uid is not None and _tb_me is not None and _tb_uid != _tb_me:\n"
         + "                        raise OSError(\"state file owner mismatch\")\n"
         + "                except OSError:\n"
         + "                    raise\n"
         + "                except Exception:\n"
         + "                    pass\n"
         + "                _tb_os.write(_tb_fd, _tb_data)\n"
         + "            finally:\n"
         + "                try:\n"
         + "                    _tb_os.close(_tb_fd)\n"
         + "                except Exception:\n"
         + "                    pass\n"
        + "    except Exception:\n"
        + "        pass\n"
        + "    return \"ok\"\n"
    )
    compile(src, "<nx_trial_gate>", "exec")
    return src
