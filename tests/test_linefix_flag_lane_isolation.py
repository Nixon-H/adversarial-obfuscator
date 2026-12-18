"""LA-351 regression pins: flag-isolation lanes must be hermetic — each
lane builds in its own NX_BUILD_DIR tree so no sidecar residue can leak
from one flag's lane into the next."""
import os
import subprocess
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ISOLATE = os.path.join(os.path.dirname(__file__), "..", "scripts", "ci",
                       "isolate_flags.py")


def test_lane_dirs_are_per_flag():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "scripts", "ci"))
    import isolate_flags
    d1 = isolate_flags.lane_dir({"flag": "--alpha"})
    d2 = isolate_flags.lane_dir({"flag": "--beta"})
    assert d1 != d2
    assert "lanes" in d1 and "lanes" in d2
    assert os.path.isdir(d1) and os.path.isdir(d2)


def test_build_subprocess_gets_lane_env():
    src = open(ISOLATE).read()
    assert "NX_BUILD_DIR" in src
    assert "extra_env=lane_env" in src
    # artefact is expected inside the lane, not the shared build root
    assert 'os.path.join(lane, "%s_obfuscated.py"' in src


def test_common_build_dir_honors_env_override():
    """Behavioral witness: a subprocess with NX_BUILD_DIR set resolves
    BUILD_DIR there, so every sidecar of the lane build lands in the
    lane tree."""
    env = dict(os.environ, NX_BUILD_DIR="/tmp/nx-lane-witness")
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys; sys.path.insert(0, '.');"
         "from scripts.common import BUILD_DIR; print(BUILD_DIR)"],
        capture_output=True, text=True, env=env,
        cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert out.stdout.strip() == "/tmp/nx-lane-witness", out.stdout


def test_common_build_dir_default_unchanged():
    env = {k: v for k, v in os.environ.items() if k != "NX_BUILD_DIR"}
    out = subprocess.run(
        [sys.executable, "-c",
         "import sys, os; sys.path.insert(0, '.');"
         "from scripts.common import BUILD_DIR, ROOT;"
         "print(BUILD_DIR == os.path.join(ROOT, 'build'))"],
        capture_output=True, text=True, env=env,
        cwd=os.path.join(os.path.dirname(__file__), ".."))
    assert out.stdout.strip() == "True", out.stdout


def test_no_shared_staging_path_in_source():
    src = open(ISOLATE).read()
    # the shared-tree staging/artifact shapes must be gone
    assert 'os.path.join(ROOT, "build", "%s_iso.py"' not in src
    assert 'os.path.join(ROOT, "build", "%s_obfuscated.py"' not in src


def test_lane_tree_is_reset_before_build():
    src = open(ISOLATE).read()
    assert "_lane_shutil.rmtree(lane)" in src
    assert "stale artefact" in src


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="POSIX process groups required")
def test_interrupt_kills_builder_process_group(tmp_path, monkeypatch):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "scripts", "ci"))
    import isolate_flags

    pid_file = tmp_path / "child.pid"
    child_src = (
        "import os,time;"
        "open(%r,'w').write(str(os.getpid()));"
        "time.sleep(300)" % str(pid_file)
    )
    real_popen = isolate_flags.subprocess.Popen

    def interrupting_popen(*args, **kwargs):
        proc = real_popen(*args, **kwargs)
        original_communicate = proc.communicate
        raised = {"done": False}

        def communicate(timeout=None):
            if not raised["done"]:
                deadline = time.time() + 2
                while not pid_file.exists() and time.time() < deadline:
                    time.sleep(0.01)
                raised["done"] = True
                raise KeyboardInterrupt
            return original_communicate(timeout=timeout)

        proc.communicate = communicate
        return proc

    monkeypatch.setattr(isolate_flags.subprocess, "Popen", interrupting_popen)
    with pytest.raises(KeyboardInterrupt):
        isolate_flags.run(
            [sys.executable, "-c", child_src],
            os.path.join(os.path.dirname(__file__), ".."), 30)
    child = int(pid_file.read_text())
    alive = True
    for _ in range(30):
        try:
            os.kill(child, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.05)
    if alive:
        try:
            os.kill(child, 9)
        except ProcessLookupError:
            alive = False
    assert not alive, "interrupted builder survived lane cleanup"


@pytest.mark.skipif(not hasattr(os, "killpg"), reason="POSIX process groups required")
def test_timeout_kills_builder_process_group(tmp_path):
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..",
                                    "scripts", "ci"))
    import isolate_flags

    pid_file = tmp_path / "grandchild.pid"
    child_src = (
        "import subprocess,sys,time;"
        "p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(300)']);"
        "open(%r,'w').write(str(p.pid));"
        "time.sleep(300)" % str(pid_file)
    )
    result = isolate_flags.run(
        [sys.executable, "-c", child_src],
        os.path.join(os.path.dirname(__file__), ".."), 1)
    assert result is None
    grandchild = int(pid_file.read_text())
    alive = True
    for _ in range(30):
        try:
            os.kill(grandchild, 0)
        except ProcessLookupError:
            alive = False
            break
        time.sleep(0.05)
    if alive:
        try:
            os.kill(grandchild, 9)
        except ProcessLookupError:
            alive = False
    assert not alive, "timed-out builder's grandchild survived"
