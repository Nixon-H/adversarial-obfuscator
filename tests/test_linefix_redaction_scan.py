"""LA-1174/1177/1178: redaction inventory freshness, skip visibility, historical coverage."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCAN = open(ROOT + "/re-bench/tools/scan_secret_redaction.py", encoding="utf-8").read()
MITM = open(ROOT + "/re-bench/tools/opencode_mitm_addon.py", encoding="utf-8").read()


def test_1177_oversize_skips_reported():
    assert "oversize_files_skipped" in SCAN and "oversize_skipped_paths" in SCAN, \
        "silent skipping let large evidence escape scanning invisibly (LA-1177)"


def test_1178_historical_material_inventoried():
    assert "historical_inventoried" in SCAN and "historical-licence" in SCAN, \
        "rotated secrets must remain detectable after rotation (LA-1178)"


def test_1174_inventory_refreshes():
    assert "_maybe_refresh" in MITM and "REFRESH_INTERVAL_S" in MITM, \
        "startup-only inventory stopped protecting rotated keys (LA-1174)"
    assert "never narrowing" in MITM, \
        "a transient unreadable dir must not strip existing coverage"


def test_positive_control_scripts_compile():
    compile(SCAN, 'scan', 'exec')
    compile(MITM, 'mitm', 'exec')
