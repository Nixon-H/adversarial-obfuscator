"""LA-328 regression pins: provider API keys must never travel in curl
process arguments — secret headers move through inherited pipe fds."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ALB = os.path.join(os.path.dirname(__file__), "..", "scripts", "benchmark",
                   "ai_layer_bench.py")


def test_no_secret_in_argv_shape():
    src = open(ALB).read()
    assert '"-H", f"Authorization: Bearer {key}"' not in src


def test_fd_config_mechanism():
    src = open(ALB).read()
    assert "_secret_config_fd" in src
    assert "/dev/fd/" in src
    assert "pass_fds" in src


def test_secret_never_in_argv_behavioral():
    from scripts.benchmark.ai_layer_bench import _secret_config_fd
    fd, argv = _secret_config_fd(["Authorization: Bearer SECRETXYZZY"])
    assert not any("SECRETXYZZY" in a for a in argv)
    assert any("/dev/fd/" in a for a in argv)
    config = os.read(fd, 4096).decode()
    os.close(fd)
    assert "SECRETXYZZY" in config  # travels in the pipe instead


def test_all_three_providers_wired():
    src = open(ALB).read()
    assert src.count("_secret_config_fd(") >= 4  # helper def + 3 call sites
    assert src.count("_run_curl(cmd + _sec_argv, body, timeout)") == 3
