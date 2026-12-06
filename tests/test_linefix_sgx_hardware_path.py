"""LA-096/097 regression pins: the SGX hardware path must fail closed
honestly and must not default to debug mode."""
import os


def _src(name):
    root = os.path.join(os.path.dirname(__file__), "..", "runtime", "src", name)
    with open(root) as fh:
        return fh.read()


def test_hardware_seal_fails_closed():
    # LA-096: sgx_seal_data/sgx_unseal_data are trusted in-enclave APIs;
    # the untrusted wrapper must return an honest error rather than execute
    # a broken path that hands back garbage shaped like sealed data.
    src = _src("tee_sgx.rs")
    seal_fn = src.split("pub fn seal(", 1)[1].split("pub fn ", 1)[0]
    unseal_fn = src.split("pub fn unseal(", 1)[1].split("\n}", 1)[0]
    assert "Err(" in seal_fn and "sgx_seal_data(" not in seal_fn
    assert "Err(" in unseal_fn and "sgx_unseal_data(" not in unseal_fn


def test_measurement_not_documented_as_real():
    # LA-096: the public field was documented as the real MRENCLAVE while
    # always zeros -- the doc must now disclose unavailability.
    src = _src("tee_sgx.rs")
    field_doc = src.split("pub measurement", 1)[0][-300:]
    assert "UNAVAILABLE" in field_doc or "not the real measurement" in field_doc


def test_debug_mode_not_hardcoded_on():
    # LA-097: debug=true hard-coded meant every hardware enclave was
    # inspectable. Debug must default off with an explicit opt-in.
    src = _src("tee.rs")
    assert "SgxEnclave::new(enclave_path, true)" not in src
    assert 'NX_SGX_DEBUG' in src
    # the defaulting expression must fall back to false (production)
    assert ".unwrap_or(false)" in src
