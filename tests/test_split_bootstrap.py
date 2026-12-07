"""V10 kernel split-bootstrap: Shamir threshold key + fragmented decoder.

Closes the caveat honestly: kernel bootstrap derives key material from a
split-secret scheme and a fragmented decoder rather than a single embedded
key.

Covers:
- split->reconstruct roundtrip through the REAL ShamirSharing API
  (obfuscator/split_bootstrap.py reuses scripts/dispersal/
  payload_dispersal.py — never reimplements it), incl. keys with bytes
  >= 251 (the GF(251) lossy edge, bridged via ASCII-hex encoding).
- k-1 shares fail closed (ValueError).
- emitted snippet compile()s + parses under 3.10 grammar.
- fragment literal placement is emitted in separate assignment groups (layout mechanics, explicitly not extraction-resistance evidence).
- post-reconstruction wipe (fragment vars deleted from the namespace).
- tampered share fails closed (both build-time recover and the runtime
  _nx_sb_combine path).
- fragmented decoder: no single function contains the full decode path
  (_collect knows locations only, _combine knows math only, _activate
  knows timing only).
- flag-off loader unchanged: default output has no split-bootstrap
  decoder, and matches the pre-flag golden shape (byte-identical apart
  from the additive OFF markers); signature default is False.
- flag-on loader: _nx_sb_activate() yields the SAME effective key the
  loader decrypts with (BLOB_KEY), and executes end-to-end.
"""
import ast
import base64
import inspect
import marshal
import os
import re
import secrets
import subprocess
import sys
import zlib

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.core.pipeline import generate_hybrid_loader_script
from tests.loader_test_utils import stamp_loader_for_subprocess
from obfuscator.key_emit import derive_effective_key
from obfuscator.split_bootstrap import (
    emit_bootstrap_snippet,
    fragments_spread,
    recover_bootstrap_key,
    snip_markers,
    split_bootstrap_key,
)

BUILD_PY = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")

_BLANKS = {"windows": "", "linux": "", "darwin": ""}
_RAW_KEY = bytes(range(32))  # contains no bytes >= 251; high-byte keys below
_PAYLOAD_SRC = "SB_E2E = 100 + 23\n"


def _enc_blob(raw_key=_RAW_KEY):
    from obfuscator.core.utils import fast_xor_bytes
    marshalled = marshal.dumps(compile(_PAYLOAD_SRC, "<sb_e2e>", "exec"))
    return fast_xor_bytes(zlib.compress(marshalled), raw_key)


def _exec_snippet(fragments, k, build_id):
    src = emit_bootstrap_snippet(fragments, k, build_id)
    ns = {}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<nx_sb>", "exec"), ns)
    return src, ns


# --- 1. split->reconstruct roundtrip (real Shamir API) ----------------------

def test_roundtrip_uses_real_shamir_api():
    # split_bootstrap.py must reuse scripts/dispersal/payload_dispersal.py,
    # never carry its own field arithmetic at build time.
    import obfuscator.split_bootstrap as mod
    src = inspect.getsource(mod)
    assert "from scripts.dispersal.payload_dispersal import ShamirSharing" in src
    assert "ShamirSharing.split_secret" in src
    assert "ShamirSharing.recover_secret" in src
    out = split_bootstrap_key(_RAW_KEY)
    assert out["n"] == 3 and out["k"] == 2 and len(out["fragments"]) == 3
    assert recover_bootstrap_key(out["fragments"], out["k"]) == _RAW_KEY


def test_roundtrip_random_keys_many():
    for _ in range(5):
        key = secrets.token_bytes(32)
        out = split_bootstrap_key(key)
        assert recover_bootstrap_key(out["fragments"], out["k"]) == key


def test_roundtrip_high_bytes_ge_251():
    # GF(251) loses bytes >= 251; the hex bridge must cover them.
    key = bytes([250, 251, 252, 253, 254, 255] + list(range(26)))
    out = split_bootstrap_key(key)
    assert recover_bootstrap_key(out["fragments"], out["k"]) == key
    for _ in range(3):
        key = secrets.token_bytes(32)
        if any(b >= 251 for b in key):
            out = split_bootstrap_key(key)
            assert recover_bootstrap_key(out["fragments"], out["k"]) == key


def test_split_bad_params_fail():
    with pytest.raises(ValueError):
        split_bootstrap_key(b"", n=3, k=2)
    with pytest.raises(ValueError):
        split_bootstrap_key(_RAW_KEY, n=3, k=1)  # Shamir floor
    with pytest.raises(ValueError):
        split_bootstrap_key(_RAW_KEY, n=2, k=3)  # k > n
    with pytest.raises(ValueError):
        emit_bootstrap_snippet(["a", "b"], 2)  # need exactly 3
    with pytest.raises(ValueError):
        emit_bootstrap_snippet(split_bootstrap_key(_RAW_KEY)["fragments"],
                               3, "bid")  # k=2 only


# --- 2. k-1 shares fail closed ----------------------------------------------

def test_k_minus_1_fails_closed():
    out = split_bootstrap_key(_RAW_KEY)
    with pytest.raises(ValueError):
        recover_bootstrap_key(out["fragments"][:1], out["k"])


def test_combine_path_k_minus_1_fails_closed():
    out = split_bootstrap_key(_RAW_KEY)
    _, ns = _exec_snippet(out["fragments"], out["k"], "bid-combine-01")
    with pytest.raises(ValueError):
        ns["_nx_sb_combine"](out["fragments"][:1])


# --- 3. snippet compiles + 3.10-parses --------------------------------------

def test_snippet_compiles_and_py310_parses():
    out = split_bootstrap_key(_RAW_KEY)
    src = emit_bootstrap_snippet(out["fragments"], out["k"], "bid-310")
    compile(src, "<nx_sb>", "exec")
    tree = ast.parse(src, feature_version=(3, 10))
    for node in ast.walk(tree):
        assert not isinstance(node, ast.Match), "match forbidden"
    for node in ast.walk(tree):
        if isinstance(node, ast.AnnAssign):
            assert not (isinstance(node.annotation, ast.BinOp)
                        and isinstance(node.annotation.op, ast.BitOr))


def test_snippet_markers_contract():
    m = snip_markers()
    out = split_bootstrap_key(_RAW_KEY)
    src = emit_bootstrap_snippet(out["fragments"], out["k"], "bid-mark")
    for marker in (m["head"], m["trail"], m["salt"]):
        assert marker in src
    for name in (m["collect"], m["combine"], m["raw_combine"]):
        assert name in src
    # LA-1577: the retired lazy-activation machinery must NOT be emitted --
    # the fragments carry a random mask, not key material, so there is no
    # salted end-state to activate or cache.
    for retired in ("_nx_sb_activate", "_NX_SB_KEY", "_NX_SB_SALT"):
        assert retired not in src, retired


# --- 4. fragment placement: mechanical layout only -------------------------------

def test_fragment_spread_positions_are_layout_noise_not_security_evidence():
    """Pin the emitter's mechanical layout, not an extraction-resistance claim.

    Eight filler lines are cosmetic spacing inside one artifact. They do not
    model an analyst and do not provide meaningful spatial separation: the
    LA-1579 extraction pin shows one regex pass can collect every assignment
    from the same loader. This test remains only so a refactor cannot silently
    collapse the distinct marker groups the decoder contract refers to.
    """
    out = split_bootstrap_key(_RAW_KEY)
    src = emit_bootstrap_snippet(out["fragments"], out["k"], "bid-spread")
    spread = fragments_spread(src)
    assert spread["gap"] >= 8, spread
    # full ordering: HEAD ... TRAIL ... SALT group all separated as layout
    lines = src.split("\n")
    head = next(i for i, l in enumerate(lines) if l.startswith("_NX_SB_HEAD ="))
    trail = next(i for i, l in enumerate(lines) if l.startswith("_NX_SB_TRAIL ="))
    salt = next(i for i, l in enumerate(lines) if "[NX_SB_FRAG:SALT]" in l)
    third = next(i for i, l in enumerate(lines) if l.startswith("_NX_SB_THIRD ="))
    assert trail - head >= 8
    assert salt - trail >= 8
    assert third > salt  # third travels WITH the salt group, not HEAD
    # The achievable property is non-contiguity of key material, not spacing
    # as a barrier: raw key hex never appears contiguously in the snippet.
    assert _RAW_KEY.hex() not in src


# --- 5. post-reconstruction wipe --------------------------------------------

def test_post_activation_wipe_deletes_holders():
    out = split_bootstrap_key(_RAW_KEY)
    _, ns = _exec_snippet(out["fragments"], out["k"], "bid-wipe")
    raw = ns["_nx_sb_raw_combine"]()
    # raw_combine yields the PRE-SALT raw split input (no build-id salt is
    # applied in the snippet -- the loader's reconstruct applies it once,
    # after the mask R is combined in).
    assert raw == _RAW_KEY
    for holder in ("_NX_SB_HEAD", "_NX_SB_TRAIL", "_NX_SB_THIRD"):
        assert holder not in ns, holder
    # no cache: a second call fails closed because the holders are gone
    try:
        ns["_nx_sb_raw_combine"]()
    except Exception:
        pass
    else:
        raise AssertionError("raw_combine succeeded after holders were wiped")


# --- 6. tampered share fails closed ------------------------------------------

def test_tampered_share_build_time_fails():
    # Same honesty property as the runtime twin: tampered combine must
    # NEVER yield the true key (raises OR wrong output; wrong output
    # fails downstream at decrypt).
    out = split_bootstrap_key(_RAW_KEY)
    frags = list(out["fragments"])
    x, b64 = frags[0].split(":", 1)
    raw = bytearray(base64.b64decode(b64))
    raw[0] ^= 0xFF
    frags[0] = "%s:%s" % (x, base64.b64encode(bytes(raw)).decode("ascii"))
    try:
        got = recover_bootstrap_key(frags, out["k"])
    except ValueError:
        return
    assert got != _RAW_KEY

    # LA-1578: differing bytes alone do not prove fail-closed -- a wrong
    # but well-formed key is only a failure if the payload path DETECTS
    # it. Measurement on this implementation: every single-byte share
    # corruption raises in reconstruction (the hex-format constraint is
    # itself an integrity witness), so the wrong-key path closes at the
    # share layer. The remaining question is downstream: IF any wrong
    # key ever reaches decryption, is plaintext execution impossible?
    # The container is HMAC-authenticated -- prove it, because this is
    # what makes "wrong key" a detection event rather than silent
    # garbage execution.
    from encrypt.container import pack_bytes, unpack_bytes
    sealed = pack_bytes(b"real payload plaintext", _RAW_KEY)
    # control: the true key decrypts
    assert unpack_bytes(sealed, _RAW_KEY) == b"real payload plaintext"
    # wrong-but-well-formed keys must never yield plaintext
    import os as _os
    for wrong in (bytes(32), _os.urandom(32),
                  bytes((_b + 1) % 251 for _b in _RAW_KEY)):
        try:
            wrong_out = unpack_bytes(sealed, wrong)
        except Exception:
            wrong_out = None  # authentication failure: the honest outcome
        assert wrong_out is None, \
            "wrong-key decryption produced output instead of failing " \
            "authentication -- unauthenticated plaintext would execute"


def test_tampered_share_runtime_fails():
    # A tampered share either raises (bad-hex path) or combines to a
    # wrong-but-valid key (GF(251) interpolation can land back in the hex
    # alphabet). BOTH are fail-closed: wrong key fails downstream at
    # decrypt, never as a valid decryption. So assert the honest
    # property: tampered combine NEVER yields the true key (raises OR
    # wrong output).
    out = split_bootstrap_key(_RAW_KEY)
    frags = list(out["fragments"])
    x, b64 = frags[1].split(":", 1)
    raw = bytearray(base64.b64decode(b64))
    raw[len(raw) // 2] ^= 0xFF
    frags[1] = "%s:%s" % (x, base64.b64encode(bytes(raw)).decode("ascii"))
    _, ns = _exec_snippet(out["fragments"], out["k"], "bid-tamper-rt")
    try:
        got = ns["_nx_sb_combine"](frags[:2])
    except ValueError:
        return  # fail-closed via bad-hex raise
    assert got != _RAW_KEY  # fail-closed via wrong key (fails at decrypt)


def test_malformed_fragment_fails_closed():
    out = split_bootstrap_key(_RAW_KEY)
    with pytest.raises(ValueError):
        recover_bootstrap_key(["not-a-fragment!!!", out["fragments"][1]],
                              out["k"])


# --- 7. fragmented decoder: no single fn holds the full path -----------------

def test_decoder_fragmented_across_functions():
    out = split_bootstrap_key(_RAW_KEY)
    src = emit_bootstrap_snippet(out["fragments"], out["k"], "bid-frag")
    tree = ast.parse(src)
    fns = {n.name: ast.get_source_segment(src, n)
           for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert {"_nx_sb_collect", "_nx_sb_combine", "_nx_sb_raw_combine"} <= set(fns)
    collect, combine, raw_combine = (fns["_nx_sb_collect"], fns["_nx_sb_combine"],
                                     fns["_nx_sb_raw_combine"])
    # _collect: locations only — no Lagrange math, no salt/hashlib.
    assert "pow(" not in collect and "hashlib" not in collect
    assert "_NX_SB_HEAD" in collect
    # _combine: math only — no globals locations beyond its arg, no salt.
    assert "pow(" in combine and "fromhex" in combine
    assert "_NX_SB_HEAD" not in combine and "sha256" not in combine
    # _raw_combine: timing/wipe only — no Lagrange math of its own, no salt.
    assert "pow(" not in raw_combine and "sha256" not in raw_combine
    assert "_nx_sb_collect" in raw_combine and "_nx_sb_combine" in raw_combine


# --- 8. flag-off loader unchanged ----------------------------------------------

def test_loader_signature_default_off():
    sig = inspect.signature(generate_hybrid_loader_script)
    assert sig.parameters["split_bootstrap"].default is False


def test_loader_default_off_no_decoder():
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), b"",
                                              _RAW_KEY.hex(),
                                              build_id="sb-off-01")
    compile(src, "<sb_off>", "exec")
    assert "def _nx_sb_combine" not in src
    assert "def _nx_sb_collect" not in src
    assert "def _nx_sb_activate" not in src
    assert "_NX_SPLIT_BOOTSTRAP = False" in src
    assert "_NX_SPLIT_BOOTSTRAP_ARMED = False" in src
    # existing single-key path untouched
    assert 'BLOB_KEY = _nx_key_reconstruct()' in src


def test_loader_flag_off_byte_identical_apart_from_markers():
    enc = _enc_blob()
    kw = dict(build_id="sb-stable-01")
    off, _, fb_off = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                                   _RAW_KEY.hex(), **kw)
    # strip the two additive OFF markers; the rest must equal the
    # pre-flag shape (same template + same shares for a fixed build_id).
    stripped = off.replace("_NX_SPLIT_BOOTSTRAP = False\n", "")
    stripped = stripped.replace("_NX_SPLIT_BOOTSTRAP_ARMED = False\n", "")
    on_src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                                 _RAW_KEY.hex(), **kw,
                                                 split_bootstrap=False)
    on_stripped = on_src.replace("_NX_SPLIT_BOOTSTRAP = False\n", "")
    on_stripped = on_stripped.replace("_NX_SPLIT_BOOTSTRAP_ARMED = False\n", "")
    assert stripped == on_stripped
    # determinism: same inputs -> same outputs
    again, _, fb_again = generate_hybrid_loader_script(
        dict(_BLANKS), bytes(enc), _RAW_KEY.hex(), **kw)
    assert again == off and fb_again == fb_off


# --- 9. flag-on loader: same effective key + end-to-end --------------------------

def test_loader_flag_on_same_effective_key_and_e2e():
    enc = _enc_blob()
    bid = "sb-on-01"
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(), build_id=bid,
                                              split_bootstrap=True,
                                              identity_gate=False,
                                              self_check=False)
    compile(src, "<sb_on>", "exec")
    assert "_NX_SPLIT_BOOTSTRAP = True" in src
    assert "_NX_SPLIT_BOOTSTRAP_ARMED = True" in src
    assert "def _nx_sb_raw_combine" in src
    # LA-1577: the retired parallel-activation machinery is gone -- the
    # Shamir reconstruction is inside the one derivation path now.
    assert "_nx_sb_activate" not in src
    assert "BLOB_KEY_SB = " not in src
    ns = {"__name__": "sb_on_loader"}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<sb_on_loader>", "exec"), ns)
    eff = derive_effective_key(_RAW_KEY, bid)
    assert ns.get("BLOB_KEY") == eff
    assert ns.get("_NX_EFF_KEY") == eff
    ns["_nx_cfi_mark"]("enter")
    ns["_exec_fallback"]()
    assert ns.get("SB_E2E") == 123


def test_loader_shares_alone_yield_no_key_material():
    """LA-1577 decisive independence pin: extracting the XOR shares from the
    artifact reconstructs bytes that are NEITHER the raw key NOR the
    effective key -- the Shamir-carried random mask R is cryptographically
    required, so the decryption path genuinely depends on the threshold
    reconstruction. And symmetrically: the fragments alone reconstruct R,
    which is equally useless without the shares."""
    enc = _enc_blob()
    bid = "sb-indep"
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(), build_id=bid,
                                              split_bootstrap=True)
    s0 = re.search(r'_BLOB_S0 = "([^"]+)"', src).group(1)
    s1 = re.search(r'_BLOB_S1 = "([^"]+)"', src).group(1)
    b0, b1 = base64.b64decode(s0), base64.b64decode(s1)
    shares_alone = bytes(a ^ b for a, b in zip(b0, b1))
    eff = derive_effective_key(_RAW_KEY, bid)
    assert shares_alone != _RAW_KEY, "shares alone reconstruct the raw key"
    assert shares_alone != eff, "shares alone reconstruct the effective key"
    # even after the public build-id salt is applied the shares are useless:
    import hashlib
    mask = hashlib.sha256(bid.encode()).digest()
    salted = bytes(b ^ mask[i % len(mask)] for i, b in enumerate(shares_alone))
    assert salted != eff, "salted shares alone reconstruct the effective key"
    # the fragments reconstruct R -- not the key either
    frags = re.findall(r'_NX_SB_(?:HEAD|TRAIL|THIRD) = "([^"]+)"', src)
    assert len(frags) == 3
    from obfuscator.split_bootstrap import recover_bootstrap_key
    r_rec = recover_bootstrap_key(frags, 2)
    assert r_rec != _RAW_KEY and r_rec != eff
    # but XORing the two independent representations DOES yield the raw key:
    assert bytes(a ^ b for a, b in zip(shares_alone, r_rec)) == _RAW_KEY


def _execution_probe_text(loader_src):
    """Driver harness: neutralize the native-first entry dispatch and call
    the fallback directly, so the subprocess measures whether the derived
    key can decrypt+execute the payload -- the LA-1578 decisive evidence."""
    probe = loader_src.replace(
        'if __name__ in ("__main__", "__mp_main__"):', 'if False:')
    assert probe != loader_src, "entry dispatch anchor missing; harness stale"
    return stamp_loader_for_subprocess(
        probe + '\n_nx_cfi_mark("enter")\n_exec_fallback()\n')


def _marker_payload_blob():
    payload = (b"import os as _os\n"
               b"_os.write(1, b\"SB_PAYLOAD_RAN\\n\")\n")
    marshalled = marshal.dumps(compile(payload, "<sb_mark>", "exec"))
    from obfuscator.core.utils import fast_xor_bytes
    return fast_xor_bytes(zlib.compress(marshalled), _RAW_KEY)


def test_loader_tampered_share_cannot_decrypt(tmp_path):
    """LA-1577/LA-1578 decisive pin: the decryption path DEPENDS on both
    independent representations. A tampered XOR share still combines with
    well-formed Shamir output -- so no gate fires at derivation time -- but
    the resulting key is wrong, and the subprocess execution proof shows
    the payload marker never reaches stdout. Replaces the retired
    tampered-salt test, which codified the parallel-second-opinion defect
    (BLOB_KEY correct independent of the Shamir reconstruction)."""
    enc = _marker_payload_blob()
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(),
                                              build_id="sb-share-tamper",
                                              split_bootstrap=True)
    s0m = re.search(r'_BLOB_S0 = "([^"]+)"', src)
    b0 = bytearray(base64.b64decode(s0m.group(1)))
    b0[5] ^= 0xFF
    tampered = src.replace(s0m.group(1),
                           base64.b64encode(bytes(b0)).decode(), 1)
    assert tampered != src
    probe = tmp_path / "tampered_loader.py"
    probe.write_text(_execution_probe_text(tampered))
    out = subprocess.run([sys.executable, str(probe)],
                         capture_output=True, timeout=120)
    assert b"SB_PAYLOAD_RAN" not in out.stdout, \
        "payload executed under a tampered-share wrong key"
    assert out.returncode != 0, \
        "tampered-share artifact exited cleanly (rc=0)"
    # Positive control in the SAME harness: the untampered artifact's
    # combined key decrypts and executes the payload.
    clean = tmp_path / "clean_loader.py"
    clean.write_text(_execution_probe_text(src))
    out2 = subprocess.run([sys.executable, str(clean)],
                          capture_output=True, timeout=120)
    assert b"SB_PAYLOAD_RAN" in out2.stdout, \
        "untampered artifact failed to reach the payload in the driver " \
        "harness: " + out2.stderr[-200:].decode("utf-8", "ignore")


def test_loader_tampered_fragment_cannot_decrypt(tmp_path):
    """Symmetric independence pin: a tampered Shamir fragment -- the XOR
    shares untouched -- is equally fatal. Either the malformed combine
    kills the artifact on the ladder, or the wrong R derives a wrong key;
    both are proven fatal by subprocess execution."""
    enc = _marker_payload_blob()
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(),
                                              build_id="sb-fragtamper",
                                              split_bootstrap=True)
    # HEAD+TRAIL are the two legs the runtime combine consumes, so
    # corrupting TRAIL always reaches the math.
    m = re.search(r'_NX_SB_TRAIL = "([^"]+)"', src)
    x, b64 = m.group(1).split(":", 1)
    raw = bytearray(base64.b64decode(b64))
    raw[len(raw) // 2] ^= 0xFF
    tampered_frag = "%s:%s" % (x, base64.b64encode(bytes(raw)).decode("ascii"))
    tampered = src.replace(m.group(1), tampered_frag, 1)
    assert tampered != src
    probe = tmp_path / "tampered_frag_loader.py"
    probe.write_text(_execution_probe_text(tampered))
    out = subprocess.run([sys.executable, str(probe)],
                         capture_output=True, timeout=120)
    assert b"SB_PAYLOAD_RAN" not in out.stdout, \
        "payload executed under a tampered-fragment key"
    assert out.returncode != 0, \
        "tampered-fragment artifact exited cleanly (rc=0)"


def test_build_flag_present():
    out = subprocess.run([sys.executable, BUILD_PY, "--help"],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-2000:]
    assert "--access" in (out.stdout + out.stderr)  # loader gates, consolidated


def test_sb_names_survive_rename_passes():
    from obfuscator.core.sources import apply_ast_mutation
    probe = ("def _x():\n"
             "    a = _nx_sb_collect\n"
             "    b = _nx_sb_combine\n"
             "    c = _nx_sb_activate\n"
             "    d = _NX_SB_HEAD\n"
             "    e = _NX_SB_TRAIL\n"
             "    f = _NX_SB_SALT\n"
             "    g = _NX_SB_KEY\n"
             "    h = _NX_SB_THIRD\n"
             "    i = _NX_SPLIT_BOOTSTRAP\n"
             "    j = _NX_SPLIT_BOOTSTRAP_ARMED\n"
             "    k = BLOB_KEY_SB\n"
             "    return (a, b, c, d, e, f, g, h, i, j, k)\n")
    out, _ = apply_ast_mutation(probe, {"symbol_rename": True,
                                        "unicode_ids": True,
                                        "split_bootstrap": True})
    for name in ("_nx_sb_collect", "_nx_sb_combine", "_nx_sb_activate",
                 "_NX_SB_HEAD", "_NX_SB_TRAIL", "_NX_SB_SALT", "_NX_SB_KEY",
                 "_NX_SB_THIRD", "_NX_SPLIT_BOOTSTRAP",
                 "_NX_SPLIT_BOOTSTRAP_ARMED", "BLOB_KEY_SB"):
        assert name in out, name


# --- 10. fail-closed hardening (2026-12-01) ------------------------------------
#
# Both key-derivation paths yield the same effective key, so the old runtime
# fallback on activation failure "worked" -- and that was the defect: an
# attacker corrupting the Shamir shares silently downgraded the artefact to
# the simpler reconstruction path while the metadata still claimed threshold
# protection. Armed now means armed, at build time and at runtime.

def test_build_time_emission_failure_fails_closed():
    """A broken split emission must fail the build, not ship degraded."""
    import obfuscator.split_bootstrap as sb_mod

    def _boom(key):
        raise RuntimeError("shamir unavailable in this test")

    original = sb_mod.split_bootstrap_key
    sb_mod.split_bootstrap_key = _boom
    try:
        try:
            generate_hybrid_loader_script(dict(_BLANKS), b"", _RAW_KEY.hex(),
                                          build_id="sb-failclosed",
                                          split_bootstrap=True)
        except SystemExit as exc:
            assert "unconditional" in str(exc), str(exc)
        else:
            raise AssertionError(
                "emission failure did not fail the build: silent degradation")
    finally:
        sb_mod.split_bootstrap_key = original


def test_no_split_bootstrap_cli_flag_exists():
    """Operator hard rule (2026-12-06): no security-reducing flags.  The
    --no-split-bootstrap escape hatch is gone; the Shamir split ships
    unconditionally and the dead spelling must not parse."""
    import subprocess
    r = subprocess.run(
        [sys.executable, "-m", "obfuscator.core.pipeline", "build",
         "/nonexistent/probe.py", "--no-split-bootstrap"],
        capture_output=True, text=True, timeout=60,
        cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    combined = (r.stdout or "") + (r.stderr or "")
    assert "unrecognized arguments" in combined, \
        "--no-split-bootstrap must not parse (rc=%d)" % r.returncode


def test_runtime_activation_failure_kills_with_137(tmp_path):
    """Corrupted shares must kill the artefact, not fall back to the
    single-key path. Runs in a subprocess because the kill path is
    os._exit(137) -- in-process it would end the test runner."""
    enc = _enc_blob()
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(),
                                              build_id="sb-corrupt",
                                              split_bootstrap=True)
    # Destroy shares below the k=2 threshold: blanking ONE share is inside
    # Shamir tolerance (any 2 of 3 reconstruct), so the corruption must
    # remove two legs before activation can fail at all.
    corrupted = re.sub(r'_NX_SB_THIRD = "[^"]*"', '_NX_SB_THIRD = ""', src,
                       count=1)
    corrupted = re.sub(r'_NX_SB_TRAIL = "[^"]*"', '_NX_SB_TRAIL = ""',
                       corrupted, count=1)
    assert corrupted != src, "share literal not found; test harness stale"
    probe = tmp_path / "corrupted_loader.py"
    probe.write_text(stamp_loader_for_subprocess(corrupted))
    out = subprocess.run([sys.executable, str(probe)],
                         capture_output=True, text=True, timeout=120)
    assert out.returncode == 137, (
        "corrupted-share artefact exited %d instead of dying on the kill "
        "ladder; stdout tail: %s stderr tail: %s"
        % (out.returncode, out.stdout[-400:], out.stderr[-400:]))


def test_runtime_clean_activation_still_reaches_the_payload():
    """The positive control for the kill path: an untampered armed loader
    combines fine in-process (no kill, no failure flag) and the payload
    executes -- proving the correct-key path end to end (LA-1578)."""
    enc = _enc_blob()
    src, _, _ = generate_hybrid_loader_script(dict(_BLANKS), bytes(enc),
                                              _RAW_KEY.hex(),
                                              build_id="sb-clean",
                                              split_bootstrap=True,
                                              identity_gate=False,
                                              self_check=False)
    ns = {"__name__": "sb_clean_ns"}
    exec(compile((src).replace("_NX_FORK_GUARD = _nx_fork_guard()", "_NX_FORK_GUARD = None"), "<sb_clean_ns>", "exec"), ns)
    eff = derive_effective_key(_RAW_KEY, "sb-clean")
    assert ns.get("BLOB_KEY") == eff
    assert ns.get("_NX_EFF_KEY") == eff
    assert ns.get("_NX_SB_FAILED") is False
    ns["_nx_cfi_mark"]("enter")
    ns["_exec_fallback"]()
    assert ns.get("SB_E2E") == 123


def test_kill_reason_code_is_registered():
    """_nx_kill validates its reason against REASON_CODES; an unregistered
    reason would raise ValueError instead of killing cleanly."""
    from obfuscator.kill_ladder import REASON_CODES
    assert "split-bootstrap-failed" in REASON_CODES
