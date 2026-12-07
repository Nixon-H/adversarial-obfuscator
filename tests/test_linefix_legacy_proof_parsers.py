"""LA-754/LA-757 regression pins: no parallel broken proof-parser semantics."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import scripts.proofs.jit_reassembly as jit_module  # noqa: E402
import scripts.proofs.mutation_safety as mutation_module  # noqa: E402
from scripts.proofs.jit_reassembly import JITReassemblyProver  # noqa: E402
from scripts.proofs.mutation_safety import MutationSafetyProver  # noqa: E402


def test_mutation_legacy_parser_surface_removed():
    for name in (
        "_parse_rhs", "_formula_from_ir", "_canonicalize_ir",
        "_collect_defs", "_rename_defs", "_RHS_TOKEN_RE",
    ):
        assert not hasattr(mutation_module, name), name


def test_jit_legacy_parser_surface_removed():
    for name in (
        "_parse_rhs", "_ir_block_to_z3", "_canonicalize_ir",
        "_collect_defs", "_rename_defs", "_RHS_TOKEN_RE",
    ):
        assert not hasattr(jit_module, name), name
    assert not hasattr(JITReassemblyProver, "_build_joint_formula")


def test_mutation_shared_proof_path_still_positive_and_negative():
    prover = MutationSafetyProver(timeout_ms=30000)
    original = "%x = %y + 1\n%z = %x * 2\nret %z"
    renamed = "%a = %y + 1\n%z = %a * 2\nret %z"
    changed = "%a = %y + 2\n%z = %a * 2\nret %z"
    assert prover.prove_mutation(original, renamed).equivalent is True
    assert prover.prove_mutation(original, changed).equivalent is False


def test_jit_shared_proof_path_still_positive_and_negative():
    prover = JITReassemblyProver(timeout_ms=30000)
    fragment = "%x = %a + %b\n%r = %x + 1\nret %r"
    renamed = "%y = %a + %b\n%r = %y + 1\nret %r"
    changed = "%y = %a + %b\n%r = %y + 2\nret %r"
    assert prover.prove_fragment(fragment, renamed).equivalent is True
    assert prover.prove_fragment(fragment, changed).equivalent is False
