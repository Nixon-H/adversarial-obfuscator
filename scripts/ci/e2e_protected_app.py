"""Protected-application end-to-end integration test.

Proves the COMPLETE journey, not just components (2026-12-02):
  1. small legitimate app (scripts/ci/reference_payload.py, byte-identical
     copy so the CI-built carrier's payload digest matches)
  2. build in native-only mode
  3. native binary comes from the verified CI cache — not local compilation
  4. protected artifact generated
  5. executes correctly in-place
  6. transferred to a clean environment (no repo, no PYTHONPATH, empty env)
  7. executes correctly there
  8. tampered artifact rejected
  9. native-only with an unavailable target fails closed
 10. no Python fallback embedded in the artifact

Every stage records evidence into the report JSON: hashes, exit codes,
origins, sizes. Exit non-zero if any stage fails.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
report = {"stages": {}, "started": int(time.time())}


def record(stage, ok, **kw):
    report["stages"][stage] = dict(ok=bool(ok), **kw)
    print("  [%s] %s %s" % ("PASS" if ok else "FAIL", stage,
                            " ".join("%s=%s" % (k, str(v)[:70]) for k, v in kw.items()
                                     if k in ("origin", "sha256", "detail", "rc"))))
    return ok


def main():
    work = tempfile.mkdtemp(prefix="e2e-protected-", dir="/home/nixon/absmax-tmp")
    app_src = os.path.join(work, "myapp.py")
    shutil.copyfile(os.path.join(REPO, "scripts/ci/reference_payload.py"), app_src)
    src_digest = hashlib.sha256(open(app_src, "rb").read()).hexdigest()
    record("1-app-created", True, sha256=src_digest[:16])

    # 2+3: native-only build; the blob must come from the CI cache
    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "obfuscator.core.pipeline", "build", app_src,
           "--in-place", "--package", "native-only",
           "--opt-level", "1"]
    t0 = time.time()
    proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, timeout=1200)
    blog = ""
    try:
        blog = open(os.path.join(work, "build.log"), encoding="utf-8", errors="replace").read()
    except OSError:
        pass
    combined = (proc.stdout or "") + blog
    artifact = os.path.join(work, "dist", "myapp_protected.py")
    cache_hit = "verified CI cache" in combined
    record("2-build-native-only", proc.returncode == 0 and os.path.exists(artifact),
           rc=proc.returncode, duration=int(time.time() - t0),
           detail="artifact present" if os.path.exists(artifact) else (combined[-160:]))
    record("3-carrier-from-ci-cache", cache_hit,
           origin="ci-cache" if cache_hit else "local-compile-or-missing")

    if not os.path.exists(artifact):
        finalize(work)
        return 1

    art_bytes = open(artifact, "rb").read()
    art_sha = hashlib.sha256(art_bytes).hexdigest()
    report["artifact"] = {"sha256": art_sha, "size": len(art_bytes)}

    # 10. no python fallback: native-only must embed FALLBACK disabled
    no_fallback = b'FALLBACK_BLOB = "DISABLED"' in art_bytes or b"FALLBACK_BLOB='DISABLED'" in art_bytes
    record("10-no-python-fallback", no_fallback)

    # 5. execute in-place (harness gate vars per repo test convention)
    runenv = {"NIXON_VERIFY_SKIP_VERSION_CHECK": "1", "NIXON_CI": "1",
              "PYTHONFAULTHANDLER": "1", "PATH": os.environ.get("PATH", "")}
    r1 = subprocess.run([sys.executable, artifact], capture_output=True, text=True,
                        timeout=300, env=runenv, cwd=work)
    expect = "reference-payload-ok"
    ok1 = r1.returncode == 0 and expect in (r1.stdout or "")
    record("5-execute-inplace", ok1, rc=r1.returncode,
           detail=(r1.stdout or "")[:80] if ok1 else ((r1.stderr or "")[-140:]))

    # 6+7. clean environment: bare dir, no repo, no PYTHONPATH, minimal env
    clean = os.path.join(work, "cleanenv")
    os.makedirs(clean)
    shutil.copyfile(artifact, os.path.join(clean, "app.py"))
    r2 = subprocess.run(["env", "-i", "PATH=/usr/bin:/bin", "HOME=/nonexistent",
                         "NIXON_VERIFY_SKIP_VERSION_CHECK=1", "NIXON_CI=1",
                         sys.executable, os.path.join(clean, "app.py")],
                        capture_output=True, text=True, timeout=300, cwd=clean)
    ok2 = r2.returncode == 0 and expect in (r2.stdout or "")
    record("6-transfer-clean-env", True, detail="isolated dir, env -i")
    record("7-execute-clean-env", ok2, rc=r2.returncode,
           detail=(r2.stdout or "")[:80] if ok2 else ((r2.stderr or "")[-140:]))

    # 8. tamper: flip bytes inside the artifact — must NOT produce correct output
    tampered = bytearray(art_bytes)
    mid = len(tampered) // 2
    for i in range(mid, mid + 64):
        tampered[i] ^= 0xFF
    tpath = os.path.join(clean, "app_tampered.py")
    open(tpath, "wb").write(bytes(tampered))
    try:
        r3 = subprocess.run(["env", "-i", "PATH=/usr/bin:/bin",
                             "NIXON_VERIFY_SKIP_VERSION_CHECK=1", "NIXON_CI=1",
                             sys.executable, tpath],
                            capture_output=True, text=True, timeout=120, cwd=clean)
        correct_output = r3.returncode == 0 and expect in (r3.stdout or "")
    except subprocess.TimeoutExpired:
        correct_output = False
    record("8-tamper-rejected", not correct_output,
           detail="tampered copy did not produce correct output" if not correct_output
           else "TAMPERED ARTIFACT RAN CORRECTLY — integrity failure")

    # 9. native-only with a payload the cache cannot satisfy fails closed:
    #    write a different app; its digest matches nothing in the cache and
    #    no local blob exists — but local compilation would kick in, so test
    #    the selection layer directly instead (the build decision logic).
    sys.path.insert(0, REPO)
    from obfuscator.cibuild import selection
    from obfuscator.cibuild.manifest import environment_fingerprint
    fake_env = dict(environment_fingerprint())
    fake_env["abi_tag"] = "cp310"  # no cp310 binary exists in the cache
    fake_env["arch"] = "mips64"    # definitely never built
    try:
        # no darwin-x86_64 vs host mismatch combination should yield a host build
        sel = selection.select_from_cache(env=fake_env)
        closed = sel is None  # None = nothing compatible; acquire() would raise
        detail = "selection returned None (nothing compatible)"
        if not closed:
            detail = "selection returned a binary for an impossible target"
    except selection.SelectionError as tax_err:
        # The documented fail-closed taxonomy: NativeUnavailable and its
        # sibling selection errors ARE the intended closed behavior.
        closed = True
        detail = "taxonomy error: %s" % type(tax_err).__name__
    except Exception as exc:  # noqa: BLE001 -- recorded as failure detail
        # Line audit LA-350: a non-taxonomy exception (TypeError,
        # AttributeError, corrupted cache implementation, ...) is an
        # implementation bug, NOT fail-closed behavior.  Recording it as
        # success let a broken implementation pass the check without
        # proving anything about the selection contract.
        closed = False
        detail = "non-taxonomy exception: %s: %s" % (type(exc).__name__, exc)
    record("9-unavailable-target-fails-closed", closed, detail=detail)

    finalize(work)
    return 0 if all(s["ok"] for s in report["stages"].values()) else 1


def finalize(work):
    report["finished"] = int(time.time())
    out = os.path.join(work, "e2e-report.json")
    with open(out, "w") as f:
        json.dump(report, f, indent=1, sort_keys=True)
    print("\nreport: %s" % out)
    ok = sum(1 for s in report["stages"].values() if s["ok"])
    print("stages passed: %d/%d" % (ok, len(report["stages"])))


if __name__ == "__main__":
    sys.exit(main())
