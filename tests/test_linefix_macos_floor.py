"""LA-147 regression pins: macOS deployment target is enforced as a floor
under the same conservative rule as glibc."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

ENV = {"os": "macos", "arch": "arm64", "python_impl": "cpython",
       "abi_tag": "abi3", "libc": None, "macos_version": (13, 0)}


def _base(mf):
    return {"schema": mf.SCHEMA_VERSION, "os": "macos", "arch": "arm64",
            "python_impl": "cpython", "abi_tag": "abi3"}


def test_newer_target_rejected():
    import obfuscator.cibuild.manifest as mf
    m = dict(_base(mf), macos_target="14.0")
    probs = mf.compatibility_problems(m, ENV)
    assert any("macos floor" in p for p in probs)


def test_equal_target_accepted():
    import obfuscator.cibuild.manifest as mf
    m = dict(_base(mf), macos_target="13.0")
    probs = mf.compatibility_problems(m, ENV)
    assert not any("macos" in p for p in probs)


def test_unknown_target_fails_closed():
    import obfuscator.cibuild.manifest as mf
    m = dict(_base(mf), macos_target=None)
    probs = mf.compatibility_problems(m, ENV)
    assert any("macos target" in p for p in probs)


def test_fingerprint_carries_macos_version():
    src = open(os.path.join(REPO, "obfuscator", "cibuild", "manifest.py")).read()
    assert "macos_version" in src
    assert "def macos_version" in src
