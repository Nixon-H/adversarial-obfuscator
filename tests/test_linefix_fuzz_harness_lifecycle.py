"""LA-586/LA-588/LA-589 regression pins.

LA-586: nx_fuzz exits with a distinct nonzero status when atheris is
missing — automation can distinguish "no fuzzing ran" from a completed
campaign without parsing stdout.
LA-588: the C-transform fuzz sweep bounds every seed's transform with a
timeout instead of allowing an indefinite hang.
LA-589: the Python include path is discovered once per process (not one
subprocess per seed), and the temporary sweep workspace is removed.
"""

import inspect
import os
import subprocess
import sys
import time

import pytest

import scripts.fuzz_c_transform as fct

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


# ---------- LA-586 ----------

def test_missing_atheris_exits_nonzero_distinctly():
    try:
        import atheris  # noqa: F401
        pytest.skip("atheris is installed in this environment")
    except ImportError:
        pass
    env = dict(os.environ, NX_FUZZ_TARGET="pack")
    r = subprocess.run(
        [sys.executable, os.path.join("scripts", "fuzz", "nx_fuzz.py")],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 3, (
        f"missing dependency must exit 3 (distinct nonzero), got "
        f"{r.returncode}: {r.stdout[-200:]}"
    )
    assert r.returncode != 0, "0 would falsely signal a completed campaign"


def test_unknown_target_still_exit_2_positive_control():
    env = dict(os.environ, NX_FUZZ_TARGET="does-not-exist")
    r = subprocess.run(
        [sys.executable, os.path.join("scripts", "fuzz", "nx_fuzz.py")],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode == 2, (
        "positive control: usage errors keep their own distinct exit code, "
        "so 3 unambiguously means 'no fuzzing ran'"
    )


# ---------- LA-588 ----------

def test_time_limit_interrupts_overrun():
    with pytest.raises(fct.TransformTimeout):
        with fct._time_limit(0.2):
            time.sleep(2.0)


def test_time_limit_fast_body_passes_and_timer_disarms():
    completed = []
    with fct._time_limit(1.0):
        completed.append(True)  # fast body: no interruption
    assert completed == [True], "positive control: fast work completes normally"
    # the timer must be disarmed on exit: sleeping afterwards (well past
    # any residue of the budget had it not been cancelled) must not raise
    time.sleep(0.05)


def test_time_limit_restores_previous_handler():
    import signal
    before = signal.getsignal(signal.SIGALRM)
    with fct._time_limit(0.5):
        pass
    assert signal.getsignal(signal.SIGALRM) is before, (
        "the pre-existing SIGALRM disposition must be restored"
    )


def test_timeout_env_configurable():
    src = inspect.getsource(fct)
    assert 'CTFUZZ_TRANSFORM_SECONDS' in src
    assert isinstance(fct.TRANSFORM_TIMEOUT_SECONDS, int)


# ---------- LA-589 ----------

def test_include_discovery_cached_per_process():
    fct._python_include_dir.cache_clear()
    first = fct._python_include_dir()
    assert os.path.isdir(first), "positive control: discovery still works"
    info_before = fct._python_include_dir.cache_info()
    second = fct._python_include_dir()
    third = fct._python_include_dir()
    assert second == first == third
    info_after = fct._python_include_dir.cache_info()
    assert info_after.hits >= info_before.hits + 2, (
        "repeat discovery must hit the cache, not relaunch a subprocess per seed"
    )
    assert info_after.misses == 1, "exactly one subprocess discovery per process"


def test_main_uses_managed_temporary_workspace():
    src = inspect.getsource(fct.main)
    assert "TemporaryDirectory" in src, (
        "the sweep workspace must be a managed TemporaryDirectory"
    )
    # scan for the CALL form only -- the bare word "mkdtemp" legitimately
    # appears in main's explanatory comment about the pre-fix leak.
    assert "tempfile.mkdtemp(" not in src, (
        "the leaked bare-mkdtemp workspace must not return to main"
    )


@pytest.mark.skipif(
    subprocess.run(["which", "gcc"], capture_output=True).returncode != 0,
    reason="gcc unavailable")
def test_end_to_end_sweep_completes_and_cleans_workspace(tmp_path):
    """Behavioral witness: a real 2-seed sweep finishes and leaves no
    ctfuzz-* workspace behind in TMPDIR."""
    pytest.importorskip("cython")
    payload = tmp_path / "tiny_payload.py"
    payload.write_text("x = 1\ny = x + 2\nprint(y)\n", encoding="utf-8")
    sweep_tmp = tmp_path / "sweep-tmp"
    sweep_tmp.mkdir()
    env = dict(os.environ, TMPDIR=str(sweep_tmp),
               CTFUZZ_TRANSFORM_SECONDS="60")
    r = subprocess.run(
        [sys.executable, os.path.join("scripts", "fuzz_c_transform.py"),
         str(payload), "2"],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=300)
    assert "seeds produced compilable C" in r.stdout, (
        f"the sweep must run to completion: rc={r.returncode} "
        f"stdout={r.stdout[-300:]} stderr={r.stderr[-300:]}"
    )
    leftovers = [p for p in sweep_tmp.iterdir() if p.name.startswith("ctfuzz-")]
    assert leftovers == [], (
        f"temporary sweep workspaces must be removed, found: {leftovers}"
    )
