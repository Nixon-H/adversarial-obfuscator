"""Trust launchers are generated unconditionally; there is no flag.

Operator hard rule (2026-12-06): no new CLI flags, features enabled at
maximum.  The LA-236 opt-in flag was reverted at the operator's explicit
direction — the launchers are a feature of the build and ship with it.
The flag must not come back.
"""
import pytest


@pytest.fixture(scope="module")
def pipeline_src():
    return open("obfuscator/core/pipeline.py").read()


def test_no_trust_launchers_flag(pipeline_src):
    assert "--trust-launchers" not in pipeline_src, \
        "the operator directed no new flags; the launchers ship unconditionally"
    assert "add_argument('--trust-launchers'" not in pipeline_src


def test_generation_unconditional(pipeline_src):
    import re
    assert not re.search(
        r"if getattr\(args, 'trust_launchers'", pipeline_src), \
        "launcher generation must not be gated on anything"


def test_generation_present(pipeline_src):
    assert "launchers = generate_trust_launchers(" in pipeline_src, \
        "the launchers are a build feature and must be generated"


def test_ui_does_not_claim_disabled(pipeline_src):
    assert "trust-launchers opts in" not in pipeline_src
    assert "disabled (default)" not in pipeline_src
