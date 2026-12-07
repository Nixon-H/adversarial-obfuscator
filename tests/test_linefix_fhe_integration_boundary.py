"""LA-1589/LA-1590 pins: FHE feasibility is not artifact protection.

The scheme is real enough to measure compile feasibility, but its default
parameters are demonstration-scale and the stage never rewrites or dispatches
artifact code.  These pins keep both sides honest: strict plaintext behavior
and successful circuit compilation remain positive controls, while modular
plaintext loss, insecure parameter claims, silent IR mutation, and any claim
of runtime protection are negative controls.
"""

import argparse

import pytest
from irgen.compile import compile_py_to_ir

from scripts.fhe_vm.scheme import BGVParameters, BGVScheme
from scripts.stages.stage_fhe_vm import stage_fhe_vm


def _run_stage(source):
    args = argparse.Namespace(fhe_vm=True, fhe_vm_functions=None, payload=None)
    ir_module = compile_py_to_ir(source)
    before = str(ir_module)
    manifest = stage_fhe_vm(args, ir_module)
    return manifest, ir_module, before


def test_stage_marks_feasibility_only_and_leaves_ir_unmodified():
    manifest, ir_module, before = _run_stage(
        "def add(a, b):\n    return a + b\n")

    assert manifest is not None
    assert manifest["artifact_modified"] is False
    assert manifest["runtime_dispatch"] is False
    assert manifest["protection_evidence"] is False
    assert "compile-feasibility" in manifest["evidence_scope"]
    assert manifest["security_assessment"]["demonstration_only"] is True
    assert str(ir_module) == before

    add_entry = manifest["functions"]["add"]
    # Positive control: the arithmetic circuit really was compiled and
    # executed for feasibility; it simply is not artifact protection.
    assert add_entry["status"] == "compiled"
    assert add_entry["integrated"] is False


def test_security_verdict_tracks_actual_parameters_not_a_hardcoded_answer():
    params = BGVParameters()
    assessment = params.security_assessment()
    expected_production = params.n >= 4096 and params.q >= 2 ** 120
    assert assessment["production_grade"] is expected_production
    assert assessment["demonstration_only"] is not expected_production

    # Positive control for the assessment logic itself: production-scale
    # inputs flip the verdict.  This mutates only the local object used for
    # assessment arithmetic; it is not a validatable key-generation shape.
    params.n = 4096
    params.q = 2 ** 121 + 1
    upgraded = params.security_assessment()
    assert upgraded["production_grade"] is True
    assert upgraded["demonstration_only"] is False


def test_plaintext_domain_strictness_has_both_controls():
    scheme = BGVScheme()
    scheme.keygen()

    in_domain = scheme.encrypt(3)
    assert scheme.decrypt(in_domain) == 3

    for value in (scheme.params.t, scheme.params.t + 1, -1):
        with pytest.raises(ValueError, match="outside plaintext domain"):
            scheme.encrypt(value)

    explicit_modular = scheme.encrypt(10, strict_range=False)
    assert scheme.decrypt(explicit_modular) == 10 % scheme.params.t
