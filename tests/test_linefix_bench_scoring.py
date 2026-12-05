"""LA-158/159/160 regression pins: cracked gates resistance, models union,
error cells are invalid evidence."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_cracked_gates_resistance():
    from obfuscator.bench_layers import score_layers
    cracked = score_layers([{"arm": "a", "cracked": True, "recall": 0.0, "surface_chars": 1000}])
    assert cracked[0].resistance == 0.0
    solid = score_layers([{"arm": "b", "cracked": False, "recall": 0.5, "surface_chars": 1000}])
    assert solid[0].resistance == 0.5


def test_legacy_recall_only_compatible():
    from obfuscator.bench_layers import score_layers
    legacy = score_layers([{"arm": "c", "recall": 0.4, "surface_chars": 1000}])
    assert abs(legacy[0].resistance - 0.6) < 1e-9


def test_error_cells_excluded():
    from obfuscator.bench_layers import score_layers
    only_err = score_layers([{"arm": "z", "status": "error", "recall": 0.0, "surface_chars": 0}])
    assert len(only_err) == 0
    mixed = score_layers([
        {"arm": "x", "status": "error", "recall": 0.0, "surface_chars": 0},
        {"arm": "y", "status": "ok", "recall": 0.5, "surface_chars": 100, "cracked": False},
    ])
    assert [s.layer for s in mixed] == ["y"]


def test_models_union_not_collapse(tmp_path):
    import json
    from obfuscator.bench_layers import recommend
    doc = {"cells": [
        {"arm": "vm_dispatch", "model": "m1", "recall": 0.5, "surface_chars": 500, "cracked": False},
        {"arm": "vm_dispatch", "model": "m2", "recall": 0.5, "surface_chars": 500, "cracked": False},
    ]}
    p = tmp_path / "camp.json"
    p.write_text(json.dumps(doc))
    rec = recommend([str(p)])
    assert set(rec.models) == {"m1", "m2"}, f"models collapsed: {rec.models}"
