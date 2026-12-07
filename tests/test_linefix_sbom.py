"""LA-856/857 regression pins: valid CycloneDX SBOM, visible omissions."""
import sys

sys.path.insert(0, ".")
from scripts.sbom import build_sbom

_REQ = "\n".join(["flask==3.0.0", "requests>=2.0", "-r other.txt", "cryptography==41.0.0", ""])


def _bom(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text(_REQ)
    return build_sbom(str(req))


def test_la856_cyclonedx_identity(tmp_path):
    bom = _bom(tmp_path)
    assert bom["bomFormat"] == "CycloneDX"
    assert "specVersion" in bom
    assert len(bom["components"]) == 2


def test_la856_components_have_purls(tmp_path):
    bom = _bom(tmp_path)
    for comp in bom["components"]:
        assert comp["purl"].startswith("pkg:pypi/")
        assert comp["bom-ref"]


def test_la857_unparsed_visible(tmp_path):
    bom = _bom(tmp_path)
    assert len(bom["unparsed_requirement_lines"]) == 2


def test_la857_coverage_note(tmp_path):
    bom = _bom(tmp_path)
    assert "unparsed" in bom["coverage_note"]


def test_la857_full_coverage_note(tmp_path):
    req = tmp_path / "req.txt"
    req.write_text("flask==3.0.0\n")
    bom = build_sbom(str(req))
    assert bom["coverage_note"] == "all requirement lines parsed"
