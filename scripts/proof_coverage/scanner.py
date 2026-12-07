"""
proof_coverage/scanner.py

Purpose:
Scans all pipeline stages for formal proof presence and validity. Maps each
stage (ast_ir, ir_llvm, llvm_vm, watermark, fragmentation, mutation, jit)
to its corresponding proof module and checks whether Z3 is available and
the proof can be instantiated.

Security Relevance:
The scanner determines which stages have formal proof coverage. A missing
proof for an active transformation stage is a security gap that must be
remediated.

Dependencies:
- scripts.proof_coverage.coverage    (ProofCoverage data class)
- scripts.proof_coverage.inspector   (proof module inspection)
"""
from __future__ import annotations

import importlib
from typing import Any, Dict, Optional

from scripts.proof_coverage.coverage import ProofCoverage
from scripts.proof_coverage.inspector import (
    check_proof_validity,
    inspect_preservation_module,
    inspect_proofs_module,
    probe_z3_availability,
)


def _import_module_graceful(module_path: str) -> Optional[Any]:
    """Import a proof module, distinguishing absence from defect.

    LA-731: the pre-fix caught EVERY exception -- a proof module whose
    import-time code raised read exactly like a missing module, hiding
    real runtime defects as absence.  Returns (module, error) semantics
    via the module object itself: on defect, re-raise is wrong for a
    scanner, but the error must be visible -- attach it so callers can
    classify honestly instead of treating defects as absence.
    """
    try:
        return importlib.import_module(module_path)
    except (ImportError, AttributeError):
        return None
    except Exception as exc:
        # a module that EXISTS but fails at import time is defective
        # evidence, not absent evidence -- surface the defect class
        defective = type("_DefectiveModule", (), {
            "_import_defect": "%s: %s" % (type(exc).__name__, exc),
            "_defective": True,
        })
        return defective


def _count_functions_in_stage(stage_key: str) -> int:
    mapping = {
        "ast_ir": ["stage_ast_ir"],
        "ir_llvm": ["stage_ir_llvm"],
        "llvm_vm": ["stage_llvm_vm"],
    }
    total = 0
    for modname in mapping.get(stage_key, []):
        mod = _import_module_graceful(f"scripts.preservation.{modname}")
        if mod is None:
            continue
        import inspect
        total += sum(
            1 for name, obj in inspect.getmembers(mod)
            if inspect.isfunction(obj) and not name.startswith("_")
        )
    return total


STAGE_WEIGHTS = {
    "ast_ir": 0.15,
    "ir_llvm": 0.15,
    "llvm_vm": 0.20,
    "watermark": 0.10,
    "fragmentation": 0.15,
    "mutation": 0.10,
    "jit": 0.15,
}

PROOF_MODULE_MAP = {
    "ast_ir": "scripts.proofs.semantic_preservation",
    "ir_llvm": "scripts.proofs.semantic_preservation",
    "llvm_vm": "scripts.proofs.vm_correctness",
    "watermark": "scripts.proofs.watermark_survivability",
    "fragmentation": "scripts.proofs.fragment_safety",
    "mutation": "scripts.proofs.mutation_safety",
    "jit": "scripts.proofs.jit_reassembly",
}

PROOF_INSPECT_FUNCS = {
    "ast_ir": ("SemanticPreservationProver", "prove_equivalence"),
    "ir_llvm": ("SemanticPreservationProver", "prove_equivalence"),
    "llvm_vm": ("VMCorrectnessProver", "prove_all_instructions"),
    "watermark": ("WatermarkSurvivabilityProver", "prove_survives_pass"),
    "fragmentation": ("FragmentSafetyProver", "prove_fragment_chain"),
    "mutation": ("MutationSafetyProver", "prove_mutation"),
    "jit": ("JITReassemblyProver", "prove_fragment"),
}


class ProofCoverageScanner:
    def __init__(self):
        self.results: Dict[str, ProofCoverage] = {}
        self.z3_ok, self.z3_error = probe_z3_availability()
        self.preservation_info = inspect_preservation_module()
        self.proofs_info = inspect_proofs_module()

    def _probe_stage_proof(
        self,
        stage: str,
        module_path: str,
        class_name: str,
        method_name: str,
        functions_total: int = 1,
    ) -> ProofCoverage:
        mod = _import_module_graceful(module_path)
        has_proof = False
        proof_type = "none"
        proof_validated = False
        functions_covered = 0

        if mod is not None and getattr(mod, "_defective", False):
            # LA-731: a module that exists but fails at import time is
            # defective evidence -- the stage is unverifiable for a
            # DIFFERENT reason than absence, and the defect surfaces.
            record = ProofCoverage(
                stage=stage,
                has_proof=False,
                proof_type="import_defect",
                functions_covered=0,
                functions_total=functions_total,
                proof_validated=False,
            )
            record.evidence_basis = "import_defect:" + getattr(
                mod, "_import_defect", "unknown")
            return record

        if mod is not None and self.z3_ok:
            prover_cls = getattr(mod, class_name, None)
            has_required_entrypoint = (
                prover_cls is not None
                and callable(getattr(prover_cls, method_name, None))
            )
            has_proof = has_required_entrypoint
            proof_type = "z3" if has_required_entrypoint else "none"
            if has_required_entrypoint:
                proof_validated = check_proof_validity(
                    module_path,
                    class_name=class_name,
                    method_name=method_name,
                )
            functions_covered = functions_total if proof_validated else 0
        elif mod is not None:
            # LA-731: the pre-fix labeled the stage structural/has_proof
            # merely because the module imported while z3 was unavailable
            # -- no proof content was ever inspected.  Module presence is
            # intent, not proof: the classification is honestly
            # unverifiable until a solver exists.
            has_proof = False
            proof_type = "unverifiable_no_solver"

        record = ProofCoverage(
            stage=stage,
            has_proof=has_proof,
            proof_type=proof_type,
            functions_covered=functions_covered,
            functions_total=functions_total,
            proof_validated=proof_validated,
        )
        # LA-730: the denominator is a count of public helper functions
        # in the stage's preservation module -- NOT transformed payload
        # functions or proven semantic properties.  Coverage percentages
        # derived from it are inventory ratios, honestly labeled so no
        # consumer reads them as transformation-coverage evidence.
        record.evidence_basis = "denominator=module_helper_function_inventory_not_transformed_functions"
        return record

    def check_ast_ir_proof(self) -> ProofCoverage:
        pres_ok = self.preservation_info.get("ast_ir", False)
        total = _count_functions_in_stage("ast_ir") or 1
        pc = self._probe_stage_proof(
            "ast_ir",
            "scripts.proofs.semantic_preservation",
            "SemanticPreservationProver",
            "prove_equivalence",
            functions_total=total,
        )
        # LA-728: presence of a substantive-looking checker is not proof
        # coverage.  The pre-fix forced has_proof/proof_validated True
        # and fabricated functions_covered=total -- claiming every
        # function proven on the strength of a source-length heuristic.
        # Coverage claims require the prober's own evidence; checker
        # presence merely confirms capability exists, which the report
        # records as such.
        if pres_ok:
            pc.checker_present = True
        return pc

    def check_ir_llvm_proof(self) -> ProofCoverage:
        total = _count_functions_in_stage("ir_llvm") or 1
        pc = self._probe_stage_proof(
            "ir_llvm",
            "scripts.proofs.semantic_preservation",
            "SemanticPreservationProver",
            "prove_equivalence",
            functions_total=total,
        )
        pres_ok = self.preservation_info.get("ir_llvm", False)
        if pres_ok:
            pc.checker_present = True
        return pc

    def check_llvm_vm_proof(self) -> ProofCoverage:
        total = 20
        mod = _import_module_graceful("scripts.proofs.vm_correctness")
        if mod is not None and hasattr(mod, "VM_OPCODES"):
            total = len(getattr(mod, "VM_OPCODES"))
        pc = self._probe_stage_proof(
            "llvm_vm",
            "scripts.proofs.vm_correctness",
            "VMCorrectnessProver",
            "prove_all_instructions",
            functions_total=total,
        )
        pres_ok = self.preservation_info.get("llvm_vm", False)
        if pres_ok:
            pc.checker_present = True
        return pc

    def check_watermark_proof(self) -> ProofCoverage:
        mod = _import_module_graceful("scripts.proofs.watermark_survivability")
        total = 4
        if mod is not None:
            transforms = [n for n in dir(mod) if n.isupper() and not n.startswith("_")]
            total = max(len(transforms), 4)
        pc = self._probe_stage_proof(
            "watermark",
            "scripts.proofs.watermark_survivability",
            "WatermarkSurvivabilityProver",
            "prove_survives_pass",
            functions_total=total,
        )
        wm_info = self.proofs_info.get("watermark_survivability", {})
        if wm_info.get("has_prover", False):
            pc.has_proof = True
            if pc.proof_type == "none":
                pc.proof_type = "z3"
            pc.proof_validated = check_proof_validity(
                "scripts.proofs.watermark_survivability",
                class_name="WatermarkSurvivabilityProver",
                method_name="prove_survives_pass",
            )
            if pc.proof_validated:
                pc.functions_covered = total
        return pc

    def check_fragment_proof(self) -> ProofCoverage:
        pc = self._probe_stage_proof(
            "fragmentation",
            "scripts.proofs.fragment_safety",
            "FragmentSafetyProver",
            "prove_fragment_chain",
            functions_total=2,
        )
        frag_info = self.proofs_info.get("fragment_safety", {})
        if frag_info.get("has_prover", False):
            pc.has_proof = True
            if pc.proof_type == "none":
                pc.proof_type = "z3"
            pc.proof_validated = check_proof_validity(
                "scripts.proofs.fragment_safety",
                class_name="FragmentSafetyProver",
                method_name="prove_fragment_chain",
            )
            if pc.proof_validated:
                pc.functions_covered = 2
        return pc

    def check_mutation_proof(self) -> ProofCoverage:
        pc = self._probe_stage_proof(
            "mutation",
            "scripts.proofs.mutation_safety",
            "MutationSafetyProver",
            "prove_mutation",
            functions_total=2,
        )
        mut_info = self.proofs_info.get("mutation_safety", {})
        if mut_info.get("has_prover", False):
            pc.has_proof = True
            if pc.proof_type == "none":
                pc.proof_type = "z3"
            pc.proof_validated = check_proof_validity(
                "scripts.proofs.mutation_safety",
                class_name="MutationSafetyProver",
                method_name="prove_mutation",
            )
            if pc.proof_validated:
                pc.functions_covered = 2
        return pc

    def check_jit_proof(self) -> ProofCoverage:
        pc = self._probe_stage_proof(
            "jit",
            "scripts.proofs.jit_reassembly",
            "JITReassemblyProver",
            "prove_fragment",
            functions_total=2,
        )
        jit_info = self.proofs_info.get("jit_reassembly", {})
        if jit_info.get("has_prover", False):
            pc.has_proof = True
            if pc.proof_type == "none":
                pc.proof_type = "z3"
            pc.proof_validated = check_proof_validity(
                "scripts.proofs.jit_reassembly",
                class_name="JITReassemblyProver",
                method_name="prove_fragment",
            )
            if pc.proof_validated:
                pc.functions_covered = 2
        return pc

    def scan_all(self) -> Dict[str, ProofCoverage]:
        self.results["ast_ir"] = self.check_ast_ir_proof()
        self.results["ir_llvm"] = self.check_ir_llvm_proof()
        self.results["llvm_vm"] = self.check_llvm_vm_proof()
        self.results["watermark"] = self.check_watermark_proof()
        self.results["fragmentation"] = self.check_fragment_proof()
        self.results["mutation"] = self.check_mutation_proof()
        self.results["jit"] = self.check_jit_proof()
        return self.results

    def scan_pipeline(self, args: Any = None, ir_module: Any = None) -> Dict[str, ProofCoverage]:
        # LA-729: this scan reflects the static module inventory in the
        # repository -- which provers and checkers EXIST -- not which
        # transformations ran in the current pipeline or whether the
        # artifact being built was proven.  The pre-fix discarded args
        # and ir_module while presenting the inventory as pipeline
        # coverage.  Until execution-scoped proof recording exists, every
        # result is labeled with its true evidence basis.
        results = self.scan_all()
        for pc in results.values():
            pc.evidence_basis = "static_inventory_not_pipeline_execution"
        return results
