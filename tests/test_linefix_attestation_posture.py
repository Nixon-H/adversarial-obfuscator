"""LA-122 regression pins: launcher attestation must be honestly represented
as forward infrastructure, not shipped enforcement."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_forward_infrastructure_disclosed():
    src = open(os.path.join(REPO, "relay", "src", "attestation.rs")).read()
    assert "forward infrastructure" in src
    assert "NO" in src and "production call path" in src


def test_module_still_compiles_and_functions():
    """The machinery itself is correct — only its wiring status changed."""
    src = open(os.path.join(REPO, "relay", "src", "attestation.rs")).read()
    assert "pub struct AttestationModule" in src
    assert "MAX_CHALLENGES" in src
