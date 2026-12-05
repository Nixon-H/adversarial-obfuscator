"""LA-084 regression pins: hydra respawn must not fabricate liveness."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_respawn_does_not_mark_alive():
    src = open(os.path.join(REPO, "runtime", "src", "hydra.rs")).read()
    idx = src.index("pub fn respawn_dead")
    block = src[idx:idx + 900]
    assert "alive.insert" not in block, \
        "respawn_dead must not optimistically mark nodes alive"


def test_heartbeat_is_the_liveness_path():
    src = open(os.path.join(REPO, "runtime", "src", "hydra.rs")).read()
    idx = src.index("pub fn heartbeat")
    block = src[idx:idx + 400]
    assert "alive.insert" in block, \
        "heartbeat — demonstrated liveness — is the correct alive path"


def test_truthful_semantics_test_in_crate():
    src = open(os.path.join(REPO, "runtime", "src", "hydra.rs")).read()
    assert "test_enforce_respawn_reports_without_false_liveness" in src
