"""LA-1596 pins: live-handle lowering ops have behavioral parity evidence."""

import builtins

from obfuscator import lowering
from obfuscator import lowering_shim as shim
from tests.test_lowering_parity_141 import CASE_OPS


def test_parity_matrix_includes_input_and_open():
    assert "input" in CASE_OPS
    assert "open" in CASE_OPS


def test_input_lowered_call_executes_stubbed_live_builtin(monkeypatch):
    prompts = []

    def fake_input(*args, **kwargs):
        prompts.append((args, kwargs))
        return "operator response"

    monkeypatch.setattr(builtins, "input", fake_input)
    lowered, count = lowering.lower_source("out = input('type here')\n", "io")
    assert count == 1
    assert "_nxk_input('type here')" in lowered

    namespace = {"_nxk_input": shim._nxk_input}
    exec(compile(lowered, "<lowered-input>", "exec"), namespace)
    assert namespace["out"] == "operator response"
    assert prompts == [(("type here",), {})]


def test_open_lowered_call_reads_real_file(tmp_path):
    evidence = tmp_path / "handle-evidence.txt"
    evidence.write_text("live handle contents\n", encoding="utf-8")
    source = "out = open(%r, 'r', encoding='utf-8').read()\n" % str(evidence)

    lowered, count = lowering.lower_source(source, "io")
    assert count == 1
    assert "_nxk_open(" in lowered

    namespace = {"_nxk_open": shim._nxk_open}
    exec(compile(lowered, "<lowered-open>", "exec"), namespace)
    assert namespace["out"] == "live handle contents\n"
