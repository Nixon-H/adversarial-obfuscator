"""LA-348 regression pins: cache population must fail closed when
attestation tooling is absent — no silent trust-root downgrade."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

PC = os.path.join(os.path.dirname(__file__), "..", "scripts", "ci",
                  "populate_cache.py")


def test_no_silent_skip():
    src = open(PC).read()
    assert "attestation: skipped (gh/token absent)" not in src


def test_fail_closed_gate():
    src = open(PC).read()
    assert "POPULATE-FAIL: attestation tooling absent" in src
    assert "CI_CACHE_ALLOW_UNATTESTED" in src


def test_refusal_before_install():
    src = open(PC).read()
    i_fail = src.find("POPULATE-FAIL: attestation tooling absent")
    i_store = src.find("cache_mod.store")
    assert i_fail != -1 and i_store != -1
    assert i_fail < i_store  # refusal precedes any cache install


def test_explicit_override_documented():
    src = open(PC).read()
    # override must be explicit operator opt-in, never default
    assert 'os.environ.get("CI_CACHE_ALLOW_UNATTESTED") != "1"' in src
