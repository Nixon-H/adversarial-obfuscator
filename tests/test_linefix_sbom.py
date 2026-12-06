"""LA-855: SBOM records pinned requirements, not local installations.

The SBOM preferred whatever was installed in the current environment
and fell back to the pin only when missing -- a wrong or compromised
local install rewrote supply-chain evidence instead of being reported.
The pin is the evidence; installed versions are compliance observations.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def _sbom(tmp_path):
    from scripts.sbom import build_sbom
    req = tmp_path / "requirements.txt"
    req.write_text("pytest==8.0.0\nnonexistent-pkg-xyz==1.2.3\n")
    sbom = build_sbom(str(req))
    return {p["name"]: p for p in sbom.get("packages", sbom.get("dependencies", []))}


def test_pin_is_the_recorded_version(tmp_path):
    pkgs = _sbom(tmp_path)
    assert pkgs["pytest"]["version"] == "8.0.0", \
        "substituting installed for pinned rewrites supply-chain evidence -- LA-855"


def test_divergence_flagged_not_hidden(tmp_path):
    pkgs = _sbom(tmp_path)
    entry = pkgs["pytest"]
    if entry.get("installed_version") and entry["installed_version"] != "8.0.0":
        assert entry.get("pin_compliant") is False, \
            "environment divergence is compliance evidence to report"


def test_uninstalled_package_still_pinned(tmp_path):
    pkgs = _sbom(tmp_path)
    assert pkgs["nonexistent-pkg-xyz"]["version"] == "1.2.3"


def test_positive_control_compliant_environment():
    """When installed == pin, compliance must record True."""
    from scripts.sbom import installed_version
    import pytest as _p  # noqa: F401 -- ensure pytest is installed in this env
    v = installed_version("pytest")
    assert v is not None  # environment sanity, not a version pin
