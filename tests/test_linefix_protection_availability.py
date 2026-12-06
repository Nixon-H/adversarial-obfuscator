"""LA-1029: component verification no longer conflates importability with
protection availability.

The old check imported ten hard-coded modules, caught only ImportError
(any other runtime exception aborted the whole check), and reported all
advanced protection as available without inspecting interfaces,
instantiating anything, validating configuration, or checking wiring.
The root fix is layered verification: total exception capture per
component, interface-completeness checks, deterministic instantiation
probes, canonical config resolution, pipeline-wiring evidence, and honest
coverage reporting.
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.verify_advanced_protection import (
    COMPONENT_SPEC,
    verify,
    verify_component,
)


def test_component_never_aborts_on_non_importerror(tmp_path, monkeypatch):
    """A module raising RuntimeError at import time must be reported
    unavailable -- not crash the verification -- and must not abort
    verification of other components (the old check died on anything
    that was not ImportError)."""
    broken = tmp_path / "la1029_broken_mod.py"
    broken.write_text("raise RuntimeError('boom at import')\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    row = verify_component({
        "feature": "x", "module": "la1029_broken_mod", "symbols": {},
    })
    assert row["importable"] is False
    assert "RuntimeError" in row["detail"], \
        "non-ImportError exceptions must be captured and reported, not fatal"
    # a second, healthy component still verifies in the same run
    good = tmp_path / "la1029_good_mod.py"
    good.write_text("def entry():\n    return 1\n")
    row2 = verify_component({
        "feature": "y", "module": "la1029_good_mod",
        "symbols": {"entry": "callable"},
    })
    assert row2["importable"] is True
    assert row2["interface"] == "complete"


def test_interface_completeness_is_checked(tmp_path, monkeypatch):
    mod = tmp_path / "la1029_iface_mod.py"
    mod.write_text("def present():\n    return 1\nNOTCALLABLE = 42\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    row = verify_component({
        "feature": "z", "module": "la1029_iface_mod",
        "symbols": {"present": "callable", "absent": "callable", "NOTCALLABLE": "callable"},
    })
    assert row["importable"] is True
    assert row["interface"] != "complete"
    assert "absent" in row["interface"], "missing symbols must be reported"
    assert "not-callable" in row["interface"], "wrong-kind symbols must be reported"


def test_instantiation_probe_genuine(tmp_path, monkeypatch):
    mod = tmp_path / "la1029_probe_mod.py"
    mod.write_text(
        "class Widget:\n"
        "    def __init__(self, seed):\n"
        "        if not isinstance(seed, int):\n"
        "            raise TypeError('seed must be int')\n"
        "        self.seed = seed\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    row = verify_component({
        "feature": "w", "module": "la1029_probe_mod",
        "symbols": {"Widget": "class"},
        "probe": {"class": "Widget", "args": [0]},
    })
    assert row["probe"] == "instantiated", \
        "the probe must genuinely instantiate the component class"


def test_function_based_modules_honestly_scoped():
    spec = [s for s in COMPONENT_SPEC if s["module"] == "obfuscator.classification"][0]
    row = verify_component(spec)
    assert "function-based" in row["probe"], \
        "modules without an instantiation surface must say so, not skip silently"


def test_real_tree_layered_verification_passes():
    """End-to-end: the shipped tree verifies with the layered matrix and
    config resolution through the canonical layer."""
    assert verify() is True


def test_coverage_is_honestly_reported(capsys):
    verify()
    out = capsys.readouterr().out
    assert "outside this surface" in out or "coverage:" in out, \
        "coverage limits must be disclosed, not implied-total"
    assert "master gate" in out, "configuration validation must be part of the output"
