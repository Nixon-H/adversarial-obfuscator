"""Protected-artifact execution test — runs ON the CI runner itself.

This is the cross-platform assurance leg: not merely compiling or importing
the carrier, but building a real protected application with the project's
own pipeline on this OS/arch and verifying runtime behavior:

  1. build the reference payload as a native-only protected artifact
  2. artifact executes and produces correct output
  3. tampered copy does NOT produce correct output
  4. artifact carries no Python fallback
  5. enforcement proof: the loader's protection layer is active — verified
     by the enforcement export being present in the embedded blob and the
     artifact refusing to run correctly when tampered (the integrity chain
     is enforcement behavior, not output matching)

Exit non-zero on any failure — a failed leg never reports success.
"""
import os
import shutil
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
EXPECT = "reference-payload-ok"


def fail(msg):
    print("EXEC-TEST-FAIL: %s" % msg)
    sys.exit(1)


def main():
    work = tempfile.mkdtemp(prefix="runner-exec-")
    print("workdir: %s" % work)
    app = os.path.join(work, "myapp.py")
    shutil.copyfile(os.path.join(REPO, "scripts/ci/reference_payload.py"), app)

    env = dict(os.environ)
    env["NIXON_LOG_REDIRECT"] = "0"
    env["PYTHONPATH"] = REPO + os.pathsep + env.get("PYTHONPATH", "")
    cmd = [sys.executable, "-m", "obfuscator.core.pipeline", "build", app,
           "--in-place", "--package", "native-only",
           "--opt-level", "1"]
    # pre-flight: module startup must work before diagnosing the build itself
    pre = subprocess.run([sys.executable, "-m", "obfuscator.core.pipeline", "version"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120, env=env, cwd=work)
    print("pre-flight version rc=%d out=%s err=%s"
          % (pre.returncode, (pre.stdout or "")[-120:], (pre.stderr or "")[-200:]))
    print("building protected artifact (native-only)...")
    proc = subprocess.run(cmd, cwd=work, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace",
                          timeout=1500)
    # A nonzero build rc is a failed build even when a stale/partial artifact
    # exists on disk; checking only artifact presence let CI green-light
    # failed builds (audit F7).
    if proc.returncode != 0:
        fail("build failed rc=%d stdout=%s stderr=%s"
             % (proc.returncode, (proc.stdout or "")[-200:], (proc.stderr or "")[-400:]))
    artifact = os.path.join(work, "dist", "myapp_protected.py")
    if not os.path.exists(artifact):
        fail("no artifact produced rc=%d stdout=%s stderr=%s"
             % (proc.returncode, (proc.stdout or "")[-200:], (proc.stderr or "")[-400:]))
    print("build: OK")

    art_bytes = open(artifact, "rb").read()
    if b'FALLBACK_BLOB = "DISABLED"' not in art_bytes and b"FALLBACK_BLOB='DISABLED'" not in art_bytes:
        fail("python fallback embedded in a native-only artifact")
    print("no-fallback: OK")

    runenv = {"PATH": os.environ.get("PATH", ""), "NIXON_CI": "1",
              "NIXON_VERIFY_SKIP_VERSION_CHECK": "1", "PYTHONFAULTHANDLER": "1",
              "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
    r1 = subprocess.run([sys.executable, artifact], capture_output=True, text=True, encoding="utf-8", errors="replace",
                        timeout=300, env=runenv, cwd=work)
    if r1.returncode != 0 or EXPECT not in (r1.stdout or ""):
        fail("artifact execution rc=%d stderr=%s" % (r1.returncode, (r1.stderr or "")[-160:]))
    print("execution: OK (%s)" % (r1.stdout or "").strip()[:60])

    # tamper probe (LA-354): pass ONLY on positive evidence the integrity
    # gate fired (kill-ladder exit 137 / nx-kill debug reason).  The probe
    # corrupts syntax-preserving regions — a copy that dies with a mere
    # SyntaxError or crash is not enforcement evidence and fails the probe
    # honestly instead of passing as "rejection".
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from tamper_probe import probe_tampered_copy
    status, detail = probe_tampered_copy(art_bytes, EXPECT, runenv, work)
    if status == "ran_correct":
        fail("TAMPERED artifact produced correct output — integrity chain broken")
    if status != "enforced":
        fail("tamper probe unproven [%s]: %s" % (status, detail))
    print("tamper-rejection: OK (%s)" % detail)

    # enforcement proof: the embedded carrier must contain the enforcement
    # export — the loader refuses blobs without it, so its presence in the
    # artifact is proof the enforcement chain is armed, not decorative
    if b"nx_apply_protections" not in art_bytes:
        fail("enforcement export nx_apply_protections missing from artifact bytes")
    print("enforcement-armed: OK")

    print("EXEC-TEST-PASS %s %s" % (sys.platform, os.uname().machine if hasattr(os, 'uname') else os.environ.get('PROCESSOR_ARCHITECTURE', '?')))


if __name__ == "__main__":
    main()
