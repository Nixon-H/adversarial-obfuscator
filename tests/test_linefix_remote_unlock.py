"""LA-399/400 regression pins: no key material in build logs, honest
remote-unlock integration boundary."""
import ast
import re
import sys


def _build_source():
    return open("scripts/build.py").read()


def test_no_key_material_in_log_lines():
    src = _build_source()
    for i, line in enumerate(src.splitlines(), 1):
        if "log(" in line and "key.hex()" in line:
            raise AssertionError(f"line {i}: key material interpolated into a build log line")


def test_no_misleading_persistence_claim():
    src = _build_source()
    assert "Remote unlock configured in" not in src, \
        "must not claim configuration when nothing is persisted"


def test_honest_boundary_logged():
    src = _build_source()
    assert "research demonstration only" in src
    assert "no server endpoint, enrollment, or" in src
    assert "fragment key material is persisted or integrated" in src


def test_machinery_still_exercised():
    # positive control: the token derivation still runs (machinery demo)
    src = _build_source()
    assert "client.derive_key(fid, token)" in src
    tree = ast.parse(src)
    assert tree is not None
