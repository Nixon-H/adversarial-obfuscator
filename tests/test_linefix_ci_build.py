"""LA-1058: build-linux installs the Python dependency surface.

The job ran `python3 scripts/build.py` on a fresh runner with no
setup-python and no dependency install -- builds silently degraded
or failed depending on runner-image accident.
"""
import os

import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _job():
    d = yaml.safe_load(open(ROOT + "/.github/workflows/build.yml", encoding="utf-8"))
    return d["jobs"]["build-linux"]


def test_setup_python_present():
    steps = _job()["steps"]
    assert any("setup-python" in str(s.get("uses", "")) for s in steps), \
        "LA-1058: fresh-runner builds need a Python environment"


def test_pinned_deps_installed_before_build():
    steps = _job()["steps"]
    dep_idx = next((i for i, s in enumerate(steps)
                    if "requirements.lock" in str(s.get("run", ""))), None)
    build_idx = next((i for i, s in enumerate(steps)
                      if "scripts/build.py" in str(s.get("run", ""))), None)
    assert dep_idx is not None and build_idx is not None
    assert dep_idx < build_idx, "deps must install before the builder runs"
    assert "--require-hashes" in str(steps[dep_idx].get("run", "")), \
        "unpinned install would reintroduce supply-chain drift"


def test_positive_control_yaml_valid():
    job = _job()
    assert job["runs-on"] == "ubuntu-latest"
