"""LA-331 regression pins: the Kern agent benchmark key must never
travel in curl process arguments."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

KERN = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "benchmark", "kern_agent_bench.py")


def test_no_secret_in_argv_shape():
    src = open(KERN).read()
    assert '"-H", f"Authorization: Bearer {key}"' not in src


def test_fd_mechanism_wired():
    src = open(KERN).read()
    assert "_secret_config_fd" in src
    assert "_run_curl(cmd + _sec_argv, body, timeout)" in src


def test_shared_helper_not_duplicated():
    src = open(KERN).read()
    # imports the LA-328 shared helper rather than copying it
    assert "from scripts.benchmark.ai_layer_bench import" in src
