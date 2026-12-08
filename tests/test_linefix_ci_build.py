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

    def active_lines(step):
        # Comments inside the dependency-install script mention
        # scripts/build.py as explanation.  They are not the builder invocation;
        # matching them made dep_idx == build_idx even though the workflow was
        # correctly ordered.  Measure executable shell lines only.
        return [ln.strip() for ln in str(step.get("run", "")).splitlines()
                if ln.strip() and not ln.strip().startswith("#")]

    dep_idx = next((i for i, s in enumerate(steps)
                    if any("requirements.lock" in ln for ln in active_lines(s))), None)
    build_idx = next((i for i, s in enumerate(steps)
                      if any("scripts/build.py" in ln for ln in active_lines(s))), None)
    assert dep_idx is not None and build_idx is not None
    assert dep_idx < build_idx, "deps must install before the builder runs"
    assert any("--require-hashes" in ln and "-r requirements.lock" in ln
               for ln in active_lines(steps[dep_idx])), \
        "unpinned install would reintroduce supply-chain drift"


def test_positive_control_yaml_valid():
    job = _job()
    assert job["runs-on"] == "ubuntu-latest"


"""LA-1061: encryption key sidecar never uploads with the ciphertext.

The shadow-build workflow uploaded all of build/ for 30 days --
including build/encrypted.o.key, the decryption key, voiding the
encryption for anyone with artifact access.
"""


def _upload_paths():
    d = yaml.safe_load(open(ROOT + "/.github/workflows/shadow-build.yml", encoding="utf-8"))
    steps = [s for j in d["jobs"].values() for s in j.get("steps", [])]
    return [str(s["with"].get("path", "")) for s in steps
            if "upload-artifact" in str(s.get("uses", ""))]


def test_key_sidecar_excluded():
    for path in _upload_paths():
        # only directory-level uploads of build/ can capture the key
        # sidecar; single-file uploads cannot
        if path.splitlines()[0].rstrip("/") == "build":
            assert "!build/*.key" in path, \
                "shipping the decryption key with the ciphertext voids the encryption (LA-1061)"


def test_shadow_workflow_still_uploads_artifacts():
    assert _upload_paths(), "workflow must still upload build artifacts"
