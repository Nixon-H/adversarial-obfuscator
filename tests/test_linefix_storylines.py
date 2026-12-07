"""LA-779 regression pins: storyline decoys must be inert."""
import socket
import sys

sys.path.insert(0, ".")
from scripts.provenance.storylines import get_all_storylines


def _load_decoys():
    found = {}
    for sl in get_all_storylines():
        for fname, fsrc in sl.get("functions", []):
            ns = {}
            exec(fsrc, ns)
            found[fname] = ns[fname]
    return found


def test_la779_no_network_egress():
    attempts = []
    real = socket.create_connection
    def trap(*a, **k):
        attempts.append(a)
        raise AssertionError("egress attempt")
    socket.create_connection = trap
    try:
        decoys = _load_decoys()
        if "_nx_check_license_server" in decoys:
            r = decoys["_nx_check_license_server"]("http://evil.example.com/x")
            assert isinstance(r, bool)
    finally:
        socket.create_connection = real
    assert not attempts, "decoy attempted network egress"


def test_la779_system_info_static():
    decoys = _load_decoys()
    if "_nx_collect_system_info" in decoys:
        info = decoys["_nx_collect_system_info"]()
        assert info.get("hostname") == "redacted-narrative"
        assert info.get("os") == "redacted-narrative"


def test_la779_no_secret_shaped_material():
    content = open("scripts/provenance/storylines.py", "rb").read()
    assert b"HSM_SEED" not in content
    assert b"SEED_2024" not in content


def test_la779_no_socket_usage_in_decoys():
    src = open("scripts/provenance/storylines.py").read()
    assert "create_connection" not in src


def test_la779_no_platform_probing_in_decoys():
    src = open("scripts/provenance/storylines.py").read()
    assert "platform.node()" not in src
    assert "platform.system()" not in src
