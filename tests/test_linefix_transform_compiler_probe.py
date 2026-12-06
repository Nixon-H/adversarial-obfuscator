"""LA-1593 pins: the opaque-predicate probe runs a real compiler."""

import random

import pytest

from pydeobsbench import transform_solvers as ts
from scripts.c_transform import insert_opaque_predicates


def test_real_gcc_probe_distinguishes_transformed_and_plain_sources(tmp_path):
    transformed, count = insert_opaque_predicates(
        ts.FOLD_PROBE_SOURCE, b"pin-real-gcc", random.Random(1), rate=1.0)
    assert count >= 1

    transformed_result = ts.probe_opaque_predicate(
        lambda source: ts.gcc_opaque_compiler(source, str(tmp_path)), [transformed])
    plain_result = ts.probe_opaque_predicate(
        lambda source: ts.gcc_opaque_compiler(source, str(tmp_path)),
        [ts.FOLD_PROBE_SOURCE])

    assert transformed_result["survived"] == 1
    assert transformed_result["folded"] == 0
    assert plain_result["survived"] == 0
    assert plain_result["folded"] == 1
    assert "gcc -O3" in transformed_result["rows"][0]["detail"]


def test_compiler_probe_toolchain_absence_is_loud(monkeypatch, tmp_path):
    monkeypatch.setattr(ts.shutil, "which", lambda _name: None)
    with pytest.raises(RuntimeError, match="no C compiler available"):
        ts.gcc_opaque_compiler(ts.FOLD_PROBE_SOURCE, str(tmp_path))


def test_function_branch_scan_stops_at_next_function_label():
    listing = (
        "0000000000000000 <main>:\n"
        "   0:\t75 09                \tjne    8 <main+0x8>\n"
        "0000000000000010 <next>:\n"
        "  10:\t75 09                \tjne    18 <next+0x8>\n"
    )
    assert ts.count_function_branches(listing, "main") == 1
    assert ts.count_function_branches(listing, "next") == 1
