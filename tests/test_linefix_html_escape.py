"""LA-310 regression pins: generated HTML reports must escape all
data-carrying interpolated values — unescaped markup must not execute."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

RG = os.path.join(os.path.dirname(__file__), "..", "scripts", "artifacts",
                  "report_generator.py")
TG = os.path.join(os.path.dirname(__file__), "..", "scripts", "artifacts",
                  "table_generator.py")


def test_table_generator_escapes_centrally():
    src = open(TG).read()
    assert "_esc(h)" in src
    assert "_esc(c)" in src


def test_report_generator_escapes_data_sites():
    src = open(RG).read()
    assert "_esc(rec)" in src
    assert "_esc(key)" in src and "_esc(value)" in src
    # unescaped data-carrying shapes must be gone
    assert 'f"<li>{rec}</li>"' not in src
    assert "<td>{k}</td><td>{v}</td>" not in src


def test_injection_neutralized_behavioral():
    from scripts.artifacts.table_generator import _html_table
    tbl = _html_table(["<script>alert(1)</script>"], [["<img src=x onerror=alert(2)>"]])
    assert "<script>" not in tbl
    assert "<img src=x" not in tbl
    assert "&lt;script&gt;" in tbl
    # table structure itself intact
    assert "<table" in tbl and "<th>" in tbl and "<td>" in tbl
