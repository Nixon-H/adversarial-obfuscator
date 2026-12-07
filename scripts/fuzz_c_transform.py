"""Fuzz the C transform layer: any seed must produce compilable C.

The 2026-11-18 audit found that a random seed produced invalid C
("expected identifier before '{' token", plus an undeclared Cython symbol).
The transform was only ever validated with the seed one build happened to
draw, so "it compiles" was a single sample.  This runs N seeds over the
payload's real Cython output and reports every distinct failure.

Usage: python3 -I scripts/fuzz_c_transform.py <payload.py> [n_seeds]

Per-seed transform time budget: CTFUZZ_TRANSFORM_SECONDS (default 120).
"""
import contextlib
import functools
import hashlib
import os
import re
import signal
import subprocess
import sys
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "scripts"))

TRANSFORM_TIMEOUT_SECONDS = int(os.environ.get("CTFUZZ_TRANSFORM_SECONDS", "120"))


class TransformTimeout(Exception):
    """A single seed's transform exceeded its time budget."""


@contextlib.contextmanager
def _time_limit(seconds):
    """Raise TransformTimeout inside the with-body after `seconds`.

    LA-588: the pre-fix fuzzed transform_file in-process with no time
    bound -- a pathological seed could hang the sweep indefinitely
    before any compiler validation ran, and no other seed would ever be
    tried.  POSIX SIGALRM/setitimer interruption is appropriate here
    because this is a standalone script whose main thread runs the
    transform directly; it is not a library-safe mechanism (signal
    handlers are process-global and only fire in the main thread), but
    this module's only consumer is the script entry point below.
    """
    def _handler(signum, frame):
        raise TransformTimeout(
            "transform_file exceeded %ds budget" % seconds)
    previous = signal.signal(signal.SIGALRM, _handler)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


@functools.lru_cache(maxsize=1)
def _python_include_dir():
    """Discover the Python include directory ONCE per process.

    LA-589: the pre-fix launched a fresh Python subprocess to recompute
    this identical answer inside compile_errors() on every single seed.
    The include path cannot change mid-process, so cache it.
    """
    return subprocess.run(
        [sys.executable, "-c",
         "import sysconfig;print(sysconfig.get_paths()['include'])"],
        capture_output=True, text=True, timeout=60).stdout.strip()


def cython_once(src_path, work):
    r = subprocess.run([sys.executable, "-m", "cython", "-3",
                        os.path.abspath(src_path)], cwd=work,
                       capture_output=True, text=True, timeout=600)
    if r.returncode != 0:
        raise SystemExit("cython failed: %s" % r.stderr[-800:])
    stem = os.path.splitext(os.path.basename(src_path))[0]
    return os.path.join(work, stem + ".c")


def compile_errors(c_path, work):
    inc = _python_include_dir()
    r = subprocess.run(["gcc", "-fsyntax-only", "-std=c99", "-I", inc,
                        "-I", work, c_path],
                       capture_output=True, text=True, timeout=600)
    if r.returncode == 0:
        return []
    errs = [ln for ln in r.stderr.splitlines() if "error:" in ln]
    if errs:
        return errs
    lines = r.stderr.splitlines()
    if lines:
        return [lines[-1]]
    # LA-590: a gcc failure with empty stderr used to raise IndexError
    # here, masking the compiler result and aborting the sweep.
    return ["gcc exited %d with no stderr output" % r.returncode]


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    payload = sys.argv[1]
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 40
    # LA-589: TemporaryDirectory removes the workspace (Cython output
    # plus every transformed C file) on success AND on failure -- the
    # pre-fix mkdtemp leaked everything across repeated sweeps.
    with tempfile.TemporaryDirectory(prefix="ctfuzz-") as work:
        # Cython once; the transform is what is being fuzzed, not Cython.
        src = os.path.join(work, os.path.basename(payload))
        with open(payload, "r", encoding="utf-8") as fh:
            open(src, "w", encoding="utf-8").write(fh.read())
        base_c = cython_once(src, work)
        base = open(base_c, encoding="utf-8", errors="surrogateescape").read()
        print("baseline C: %d bytes, %d lines"
              % (len(base), base.count("\n")))

        import c_transform
        fails = {}
        ok = 0
        for i in range(n):
            seed = hashlib.sha256(b"fuzz-%d" % i).digest()
            out = os.path.join(work, "t%03d.c" % i)
            try:
                with _time_limit(TRANSFORM_TIMEOUT_SECONDS):
                    res = c_transform.transform_file(base_c, seed, out_path=out)
            except TransformTimeout as exc:
                fails.setdefault(("transform-timeout", str(exc)[:120]), []).append(i)
                continue
            except Exception as exc:
                fails.setdefault(("transform-raise", str(exc)[:120]), []).append(i)
                continue
            errs = compile_errors(out, work)
            if not errs:
                ok += 1
                continue
            # Group by the first distinct error signature (line numbers vary).
            sig = re.sub(r":\d+:\d+:", ":L:C:", errs[0])
            sig = re.sub(r"'__pyx_[A-Za-z0-9_]+'", "'__pyx_X'", sig)
            fails.setdefault(sig, []).append((i, res.transforms_applied))

        print("\n%d/%d seeds produced compilable C" % (ok, n))
        if not fails:
            return 0
        print("%d distinct failure signature(s):\n" % len(fails))
        for sig, hits in sorted(fails.items(), key=lambda kv: -len(kv[1])):
            # LA-591: transform failures group under ("transform-raise",
            # message) / ("transform-timeout", message) tuples -- printing
            # element zero alone discarded the diagnostic that tells one
            # failure cause from another.
            if isinstance(sig, tuple):
                label = "%s: %s" % (sig[0], sig[1])
            else:
                label = sig
            print("  [%d seeds] %s" % (len(hits), label))
            print("      first: %r" % (hits[0],))
        return 1


if __name__ == "__main__":
    sys.exit(main())
