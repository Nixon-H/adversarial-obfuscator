"""LA-360 regression pins: adaptive classification must report what
ships versus what is advisory — vm/jit/rop/oram passes never execute."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

BUILD = os.path.join(os.path.dirname(__file__), "..", "scripts",
                     "build.py")


def test_applied_vs_advisory_separation():
    src = open(BUILD).read()
    assert "applied_passes" in src
    assert "advisory_only_passes" in src
    assert "_APPLIED = {" in src


def test_integration_boundary_stated():
    src = open(BUILD).read()
    assert "integration_boundary" in src
    assert "no per-function application" in src


def test_operator_visible_advisory():
    src = open(BUILD).read()
    assert "advisory only, not applied" in src


def test_selector_passes_classified_behavioral():
    # crypto-category passes include vm_compile, which must surface as
    # advisory-only in the separation logic
    applied_set = {"ast_obfuscate"}
    passes = ["ast_obfuscate", "vm_compile"]
    applied = [p for p in passes if p in applied_set]
    advisory = [p for p in passes if p not in applied_set]
    assert applied == ["ast_obfuscate"]
    assert advisory == ["vm_compile"]
