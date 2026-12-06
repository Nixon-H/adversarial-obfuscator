"""LA-1166: unknown parser flags classify as unverified, never implemented."""
import json
import os
import importlib.util

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _rows():
    inv_dir = os.path.join(ROOT, "re-bench/ABSOLUTE_MAXIMUM_RAW_RESULTS")
    os.makedirs(inv_dir, exist_ok=True)
    row_p = {"flags": ["--unknown-xyz-pin"], "line": 1}
    created = []
    for fn, data in (
        ("live_inventory.json", {"cli": {"pipeline": [row_p], "build": []},
                                 "api": {}, "other": {}, "environment": {},
                                 "unified_specs": {}}),
        ("env_classification.json", {"variables": {}}),
    ):
        p = os.path.join(inv_dir, fn)
        if not os.path.exists(p):
            json.dump(data, open(p, "w"))
            created.append(p)
    try:
        spec = importlib.util.spec_from_file_location(
            "ci", os.path.join(ROOT, "re-bench/tools/classify_inventory.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.cli_rows()
    finally:
        for p in created:
            os.unlink(p)


def test_unknown_flags_unverified():
    rows = _rows()
    unk = [r for r in rows if "--unknown-xyz-pin" in r.get("flags", [])]
    assert unk and all(r.get("status") == "unverified" for r in unk), \
        "parser existence is not consumption evidence (LA-1166)"


def test_no_implemented_fallthrough():
    src = open(ROOT + "/re-bench/tools/classify_inventory.py", encoding="utf-8").read()
    assert "else: status='implemented'\n" not in src, \
        "the implemented fallthrough was the fabrication"


def test_positive_control_classifier_runs():
    assert len(_rows()) >= 1
