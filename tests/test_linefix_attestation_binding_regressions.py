"""LA-095 regression pins: attestation must bind real memory measurement
through the global engine — never a vacuous ephemeral substitute."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ROOT = os.path.join(os.path.dirname(__file__), "..")


def test_no_ephemeral_engine_in_attest():
    """The vacuous pattern — constructing a fresh engine inside attest — must
    not exist."""
    src = open(os.path.join(ROOT, "runtime", "src", "tee.rs")).read()
    idx = src.index("pub fn attest")
    body = src[idx:idx + 3500]
    assert "AttestationEngine::new" not in body


def test_attest_requires_global_engine():
    src = open(os.path.join(ROOT, "runtime", "src", "tee.rs")).read()
    idx = src.index("pub fn attest")
    body = src[idx:idx + 3500]
    assert "global_engine()" in body
    assert "registered_region_count() == 0" in body
    # fail-closed on missing coverage
    assert "refusing vacuous response" in body


def test_response_binds_measurement():
    """The engine challenge response must include the memory measurement in
    the HMAC input."""
    src = open(os.path.join(ROOT, "runtime", "src", "sw_attestation.rs")).read()
    idx = src.index("pub fn handle_challenge(&self, challenge: &[u8]) -> Vec<u8> {\n        // Line audit LA-095")
    body = src[idx:idx + 1200]
    assert "memory_measurement()" in body
    assert "mac_input.extend_from_slice(&measurement)" in body


def test_global_registry_exists():
    src = open(os.path.join(ROOT, "runtime", "src", "sw_attestation.rs")).read()
    assert "install_global_engine" in src
    assert "pub fn global_engine()" in src


def test_lib_installs_global_engine():
    src = open(os.path.join(ROOT, "runtime", "src", "lib.rs")).read()
    assert "install_global_engine" in src
