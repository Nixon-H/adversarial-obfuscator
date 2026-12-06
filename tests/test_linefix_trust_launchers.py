"""Trust launchers are removed entirely; neither feature nor flag exists.

Operator directive (2026-12-07): the smart-launcher feature is removed
completely. The Windows launcher elevated to admin, installed a
self-signed root certificate into the user trust store, and added a
Windows Defender exclusion path; the macOS launcher stripped the
Gatekeeper quarantine attribute. Each behaviour weakens the end user's
machine security, which is exactly what the product exists to prevent --
nothing that reduces security may exist in the product, as a flag or
otherwise. The feature and its dummy-certificate support must not come
back.
"""
import pytest


@pytest.fixture(scope="module")
def pipeline_src():
    return open("obfuscator/core/pipeline.py").read()


def test_no_trust_launchers_flag(pipeline_src):
    assert "--trust-launchers" not in pipeline_src
    assert "add_argument('--trust-launchers'" not in pipeline_src


def test_generation_feature_is_gone(pipeline_src):
    assert "def generate_trust_launchers" not in pipeline_src, \
        "the launcher feature is removed entirely, not just its flag"
    assert "generate_trust_launchers(" not in pipeline_src
    assert "def generate_dummy_cert" not in pipeline_src, \
        "the dummy certificate existed solely for the launchers"


def test_no_trust_weakening_mechanics_in_pipeline(pipeline_src):
    for mechanics in ("addstore Root", "Add-MpPreference -ExclusionPath",
                      "com.apple.quarantine"):
        assert mechanics not in pipeline_src, \
            "%s is trust-weakening mechanics and must not ship" % mechanics


def test_exports_are_gone():
    import obfuscator.core as core
    assert not hasattr(core, "generate_trust_launchers")
    assert not hasattr(core, "generate_dummy_cert")
