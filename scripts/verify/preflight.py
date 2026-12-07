"""Pre-push verification gate: fast checks that catch the recurring
failure classes regression tests cannot.

Recurring classes this gates (analysis of CI failures 2026-11-28/29/30):

1. COLLECTION CASCADE -- one stale import in any test module aborts
   collection of the entire suite (31k+ tests red from a single missing
   module, exactly what happened with scripts.reachability.validation).
   ``pytest --collect-only`` catches it in seconds.
2. TOOLCHAIN LINT DRIFT -- CI compiles rust with warnings denied; local
   builds do not, so lint regressions only fail remotely.  This gate
   runs cargo check with the same strictness.
3. LINT -- ruff over the python tree.

Runtime is seconds-to-a-minute, not the full suite's tens of minutes;
it is the fast local approximation of "will CI be red".  It does NOT
replace the full suite -- it catches the classes that historically
slipped through because nobody ran anything before pushing.

Usage: python3 scripts/verify/preflight.py [--quick]
  exit 0 = clean, exit 1 = failures (details on stdout)
"""

import subprocess
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

PYTEST = os.path.expanduser("~/.local/bin/pytest")
if not os.path.exists(PYTEST):
    PYTEST = "pytest"


def _run(label, cmd, cwd=ROOT, env_extra=None, timeout=600):
    env = dict(os.environ)
    # LA-1024: the gate must not fail for environment reasons unrelated to
    # repository correctness.  Honour an operator-set TMPDIR; otherwise use
    # a directory that actually exists (created on demand), never a
    # hard-coded machine-specific path.
    if "TMPDIR" not in env:
        import tempfile as _tf
        candidate = os.path.join(_tf.gettempdir(), "preflight-tmp")
        try:
            os.makedirs(candidate, exist_ok=True)
            env["TMPDIR"] = candidate
        except OSError:
            pass  # leave the platform default in place
    if env_extra:
        env.update(env_extra)
    print(f"[preflight] {label} ...", flush=True)
    try:
        r = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True,
                           text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        print(f"[preflight] FAIL {label}: timed out after {timeout}s")
        return False
    if r.returncode != 0:
        tail = (r.stdout + "\n" + r.stderr).strip().splitlines()[-15:]
        print(f"[preflight] FAIL {label}:")
        for line in tail:
            print(f"  {line}")
        return False
    print(f"[preflight] ok   {label}")
    return True


def main():
    quick = "--quick" in sys.argv
    failures = []

    # 1. collection health -- the cascade guard
    if not _run("test collection integrity",
                [PYTEST, "-q", "tests/", "--collect-only", "-p", "no:cacheprovider"],
                timeout=300):
        failures.append("collection")

    # 2. python lint
    if not _run("ruff",
                ["python3", "-m", "ruff", "check", "--no-cache",
                 "scripts/", "obfuscator/", "irgen/", "tests/"],
                timeout=300):
        failures.append("ruff")

    # 2a-2. the rest of the Makefile lint chain. The facade drift of
    # 2026-12-03 (new transform class added without regenerating
    # obfuscator/core/__init__.py) passed this gate and only failed in the
    # Nixon Build Pipeline lint job -- because the gate ran ruff but not
    # these two fast companions. Both complete in seconds.
    if not _run("undefined globals",
                ["python3", "scripts/lint/check_undefined_globals.py"],
                timeout=120):
        failures.append("undefined-globals")
    if not _run("core facade currency",
                ["python3", "scripts/lint/generate_core_facade.py", "--check"],
                timeout=120):
        failures.append("facade")

    # 2b. generated CLI reference must match the live parser surface.
    # The drift guard test exists and runs in CI, but rapid successive
    # pushes cancelled the in-flight runs and the stale block shipped to
    # master (audit 2026-12-03): the local gate is the only place this
    # cannot be masked by cancellation.
    if not _run("cli reference drift",
                [PYTEST, "-q", "tests/test_readme_matches_cli.py",
                 "--tb=line", "-p", "no:cacheprovider"], timeout=180):
        failures.append("cli-drift")

    # 3. workflow files must not just parse -- GitHub's parser rejects
    # what PyYAML accepts silently.  The coverage-lane edit shipped a
    # duplicate `env:` key that killed the workflow before any job
    # started; a plain yaml.safe_load reported the file as valid.
    if not _run("workflow yaml integrity",
                ["python3", "scripts/verify/check_workflows.py"], timeout=60):
        failures.append("workflows")

    # 4. rust warnings-as-errors, matching CI strictness
    for crate in ("runtime", "relay"):
        crate_dir = os.path.join(ROOT, crate)
        if os.path.exists(os.path.join(crate_dir, "Cargo.toml")):
            if not _run(f"cargo check -D warnings ({crate})",
                        ["cargo", "check"], cwd=crate_dir,
                        env_extra={"RUSTFLAGS": "-D warnings"}, timeout=600):
                failures.append(f"cargo-{crate}")

    # 5. unless --quick: the fast unit core that catches most breakage
    if not quick:
        if not _run("core unit smoke (evidence+cli+zk)",
                    [PYTEST, "-q", "tests/test_evidence.py", "tests/test_zk_state.py",
                     "tests/test_round2_defect_regression.py", "--tb=line", "-p", "no:cacheprovider"],
                    timeout=600):
            failures.append("unit-smoke")

    if failures:
        print(f"[preflight] FAILED: {', '.join(failures)}")
        return 1
    print("[preflight] all gates pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
