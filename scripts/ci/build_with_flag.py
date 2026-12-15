"""Build with scripts/build.py, then run the artefact and compare to its source.

build_on_platform.py drives `ai-obf build`, whose flag set is small. The live
scripts/build.py catalogue currently has 30 entries (18 isolatable, 12
excluded), so isolating an individual transform needs this path instead.

NX_EXTRA_FLAGS carries the flags to apply; NX_PAYLOAD the payload.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PAYLOAD = os.path.join(ROOT, "tests", "fixtures", "portable", "secure_demo_source.py")
SOURCE = os.path.normpath(os.environ.get("NX_PAYLOAD", DEFAULT_PAYLOAD))
EXTRA = [f for f in os.environ.get("NX_EXTRA_FLAGS", "").split() if f]


def run(cmd, **kw):
    env = dict(os.environ, PYTHONIOENCODING="utf-8", NIXON_LOG_REDIRECT="0")
    try:
        return subprocess.run(
            # 2700s fit the native-chain build on ubuntu/windows runners
            # (measured 2026-12-15: the heaviest matrix flag, --build-id,
            # completes end-to-end in 26.7 minutes on windows) but NOT on
            # the shared macOS ARM runners, which run the same chain at
            # roughly twice the wall-clock -- every macOS matrix lane died
            # mid-FHE-VM compilation at the cap on 2026-12-15, a structural
            # mismatch no rerun can survive.  5400s matches the cost class
            # the x86 test lanes already accept (76-90 minute lanes) and
            # fits the matrix job budget raised alongside it.  A hung build
            # still fails; only the calibration changed.
            cmd, cwd=ROOT, capture_output=True, timeout=5400, env=env, **kw)
    except subprocess.TimeoutExpired as e:
        # A timeout with capture_output swallows exactly the evidence the
        # diagnosis needs: the captured bytes sit on the exception and the
        # lane log shows only a bare TimeoutExpired traceback (measured on
        # the 2026-12-10 matrix lanes: a black-box 30 minutes, no stage
        # attribution).  Emit the tail of each stream BEFORE re-raising so
        # the lane log carries which pipeline stage consumed the window.
        for label, blob in (("stdout", e.stdout), ("stderr", e.stderr)):
            if blob:
                text = blob.decode("utf-8", "replace") if isinstance(blob, bytes) else str(blob)
                lines = text.strip().splitlines()
                # Stage-marker lines across the WHOLE capture first: the
                # tail alone fills with per-file scan noise (measured on
                # the 2026-12-10 --seed lane: 40/40 lines of one repeated
                # false-confidence warning, zero stage attribution).  The
                # stage timeline is what reveals which phase ate the window.
                import re as _re
                markers = [ln for ln in lines
                           if _re.match(r"\s*\[?\d{2}:\d{2}:\d{2}\]?\s*\[", ln)
                           or _re.match(r"\s*\[[A-Z][A-Z_]{3,}\]", ln)]
                if markers:
                    print("TIMEOUT-CAPTURED-%s-STAGES (%d markers, first/last):" % (label, len(markers)))
                    shown = markers[:6] + (["  ..."] if len(markers) > 12 else []) + markers[-6:]
                    for line in shown:
                        print("  " + line[:200])
                tail = lines[-40:]
                print("TIMEOUT-CAPTURED-%s-TAIL (last %d lines):" % (label, len(tail)))
                for line in tail:
                    print("  " + line)
        raise


def norm(text):
    return text.replace("\r\n", "\n")


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    stem = os.path.splitext(os.path.basename(SOURCE))[0]
    print("payload:", os.path.basename(SOURCE), "| flags:", EXTRA or ["(none)"])
    print("platform:", sys.platform, "python:", sys.version.split()[0])

    # The retired weakening spellings are gone with the ladder: no
    # --opt-level (fixed at maximum), no --skip (stages are unconditional).
    # The isolated flag under test rides on the full maximal pipeline.
    cmd = [sys.executable, "scripts/build.py", "--payload", SOURCE,
           "-o", os.path.join(ROOT, "build", stem + "_ci.py"), "--force-output",
           ] + EXTRA
    built = run(cmd)
    if built.returncode != 0:
        print("FAIL: builder exited %d" % built.returncode)
        print(built.stdout.decode("utf-8", "replace")[-2500:])
        print(built.stderr.decode("utf-8", "replace")[-2500:])
        return 1

    artefact = os.path.join(ROOT, "build", stem + "_obfuscated.py")
    if not os.path.exists(artefact):
        print("FAIL: expected", artefact, "| build/ has:",
              sorted(os.listdir(os.path.join(ROOT, "build")))[:12])
        return 1
    print("built:", os.path.getsize(artefact), "bytes")

    a = run([sys.executable, artefact])
    s = run([sys.executable, SOURCE])
    out_a = norm(a.stdout.decode("utf-8", "replace"))
    out_s = norm(s.stdout.decode("utf-8", "replace"))
    err_a = a.stderr.decode("utf-8", "replace")

    failures = []
    if a.returncode != 0:
        failures.append("artefact exited %d" % a.returncode)
    if out_a != out_s:
        failures.append("output differs from source")

    if failures:
        for f in failures:
            print("FAIL:", f)
        print("--- artefact stdout ---\n" + out_a)
        print("--- artefact stderr ---\n" + err_a[:3000])
        print("--- source stdout ---\n" + out_s)
        keep = os.path.join(ROOT, "ci-artifacts")
        os.makedirs(keep, exist_ok=True)
        with open(os.path.join(keep, "failing_artefact.py"), "w", encoding="utf-8") as fh:
            fh.write(open(artefact, encoding="utf-8", errors="replace").read())
        return 1
    print("PASS: built with", EXTRA or "no extra flags", "and ran correctly")
    return 0


if __name__ == "__main__":
    sys.exit(main())
