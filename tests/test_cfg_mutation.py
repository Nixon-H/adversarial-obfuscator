"""Tests for the real CFG-mutation build phase.

This file previously contained a second Python implementation of the ordering
algorithm and tested that reimplementation against itself. It never imported
``scripts.phases.phase11_cfg_mutation``, so the same defect in both copies
would have stayed green. These tests exercise the shipped implementation.
"""

import json

from scripts.phases import phase11_cfg_mutation as cfgm


def test_generate_orderings_produces_exact_valid_permutations():
    orderings = cfgm._generate_orderings(6, 5, "function_a")
    assert len(orderings) == 5
    for ordering in orderings:
        assert len(ordering) == 6
        assert sorted(ordering) == list(range(6))


def test_generate_orderings_is_deterministic_for_a_name():
    first = cfgm._generate_orderings(7, 4, "function_a")
    second = cfgm._generate_orderings(7, 4, "function_a")
    assert first == second


def test_generate_orderings_is_name_sensitive():
    assert cfgm._generate_orderings(8, 5, "function_a") != cfgm._generate_orderings(
        8, 5, "function_b")


def test_generate_orderings_edge_cases_do_not_invent_blocks():
    assert cfgm._generate_orderings(0, 3, "empty") == [[], [], []]
    assert cfgm._generate_orderings(1, 3, "single") == [[0], [0], [0]]
    assert cfgm._generate_orderings(3, 0, "none") == []


def test_phase_writes_variant_data_for_multi_block_functions(tmp_path, monkeypatch):
    ir_path = tmp_path / "input.ir"
    ir_path.write_text(
        "module @test\n"
        "func @multi() -> i32 {\n"
        "entry:\n"
        "  ret i32 0\n"
        "second:\n"
        "  ret i32 1\n"
        "}\n"
        "func @single() -> i32 {\n"
        "entry:\n"
        "  ret i32 0\n"
        "}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(cfgm, "BUILD_DIR", str(tmp_path))

    cfgm.phase_cfg_mutation(str(ir_path), num_variants=4)

    out = tmp_path / "cfg_mutation_variants.json"
    assert out.exists()
    data = json.loads(out.read_text(encoding="utf-8"))
    assert set(data) == {"@multi"}
    entry = data["@multi"]
    assert entry["num_blocks"] == 2
    assert entry["num_variants"] == 4
    assert len(entry["orderings"]) == 4
    assert all(sorted(ordering) == [0, 1] for ordering in entry["orderings"])


def test_phase_unparseable_ir_fails_soft_without_a_variant_file(tmp_path, monkeypatch):
    bad = tmp_path / "bad.ir"
    bad.write_text("not nixon IR\n", encoding="utf-8")
    monkeypatch.setattr(cfgm, "BUILD_DIR", str(tmp_path))

    cfgm.phase_cfg_mutation(str(bad), num_variants=4)

    assert not (tmp_path / "cfg_mutation_variants.json").exists()
