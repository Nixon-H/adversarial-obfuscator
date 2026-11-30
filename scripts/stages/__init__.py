"""
phases/__init__.py

Purpose:
Phase registry — imports every pipeline stage function from its dedicated
module and re-exports them under a flat namespace. build.py imports the
entire pipeline as:
    from scripts.stages import stage_obfuscate, stage_generate_config, ...

Architectural Role:
Central wiring point. Each phase is developed in isolation in its own file;
this module assembles them into an ordered, importable catalog. Adding a
new phase requires (1) creating the module, (2) adding one import line here.

Execution Context:
Imported at module load time by build.py. All phase functions share a
convention-similar signature pattern that takes an opts namespace and/or
file paths.

Dependencies:
- All phase modules under scripts/stages/phase_*.py
"""

# ---- Stage 1–2: Obfuscation & Config ----
from .stage01_obfuscate import stage_obfuscate
from .stage02_config import stage_generate_config, load_advanced_protection_config

# ---- Stage 3: Compilation Pipeline (Relay, Cross, IR, LLVM) ----
from .stage03_compile import stage_compile_relay, stage_cross_compile, stage_ir_compile, stage_llvm_codegen

# ---- Stage 4: Encryption & Entropy ----
from .stage04_encrypt import stage_encrypt_binary, stage_entropy_flatten

# ---- Stage 5: Payload Header & Runtime Manifest ----
from .stage05_payload_h import stage_generate_payload_h, stage_embed_crypto_binding, stage_runtime_manifest

# ---- Stage 6: Packaging ----
from .stage06_package import stage_package, stage_optional_extras

# ---- Stage 7: Phase-2 Advanced Protection (Classification, VM, JIT, Watermark) ----
from .stage07_advanced_protection import (
    stage_classify,
    stage_variant_pool,
    stage_provenance_removal,
    stage_dataflow_obfuscation,
    stage_watermark_embedding,
    stage_vm_compile,
    stage_jit_generate,
    stage_adaptive_classifier_loop,
)

# ---- Stage 8: ROP Compilation ----
from .stage08_rop import stage_rop_compile

# ---- Stage 9: Adversarial Injection ----
from .stage09_adversarial import stage_adversarial_loop, stage_adversarial_injection

# ---- Stage 10: Provenance Poisoning ----
from .stage10_provenance import stage_provenance_poison

# ---- Stage 11–17: Runtime Evolution Research (Items 80–89) ----
from .stage11_cfg_mutation import stage_cfg_mutation
from .stage12_history_bound import stage_execution_history_binding
from .stage13_ssa_mutation import stage_ssa_mutation
from .stage14_per_exec_recompile import stage_per_exec_recompile
from .stage15_self_healing import stage_self_healing
from .stage16_code_genome import stage_code_genome
from .stage17_struct_random import stage_struct_randomization

# ---- Stage 18–28: Hardware Research Integration (Items 120–129) ----
from .stage18_hpc import stage_hpc
from .stage19_hpc_key import stage_hpc_key
from .stage25_tee import stage_tee
from .stage26_sgx import stage_sgx
from .stage27_cpu_port import stage_cpu_port
from .stage28_gpu_hybrid import stage_gpu_hybrid

# ---- Miscellaneous Pipeline Features (Class Dispatch, Keys, ISA) ----
from .stage_class_dispatch import stage_class_dispatch
from .stage_rolling_keys import stage_rolling_keys
from .stage_state_isa import stage_state_isa

# ---- Items 50, 58, 59, 69, 91, 101: Micro-Fragment, Poly-Engine, Dispersal, Proofs ----
from .stage30_micro_fragment import stage_micro_fragment
from .stage31_poly_engine import stage_poly_engine
from .stage32_temporal_keys import stage_temporal_keys
from .stage33_payload_dispersal import stage_payload_dispersal

# ---- Research Features: FHE-VM, Kernel Assist, IO, ZK State ----
from .stage_fhe_vm import stage_fhe_vm
from .stage_kernel_assist import stage_kernel_assist
from .stage_io_research import stage_io_research
from .stage_zk_state import stage_zk_state

# ---- Proof & Verification Features (153, 174) ----
from .stage_proof_coverage import stage_proof_coverage
from .stage_leakage import stage_leakage

# ---- Conflict Detection, Coverage, Synthesis, Artifacts ----
from .stage_conflicts import stage_check_conflicts
from .stage_coverage import stage_coverage
from .stage_redteam import stage_redteam
from .stage_exposure import stage_exposure
from .stage_artifacts import stage_artifacts
from .stage_synthesis import stage_synthesis
from .stage_security_gates import stage_security_gates
from .stage_knowledge_graph import stage_knowledge_graph
from .stage_attack_replay import stage_attack_replay

# ---- Feature Retirement Framework ----
from .stage_retirement import stage_retirement

# ---- Proof Soundness & Reproducibility ----
from .stage_proof_soundness import stage_proof_soundness
from .stage_reproducibility import stage_reproducibility
from .stage_reachability import stage_reachability

# ---- Adversarial Benchmark & Assumptions ----
from .stage_adversarial_bench import stage_adversarial_bench
from .stage_assumptions import stage_assumptions

# ---- Evaluation & Reality Features (167–170) ----
from .stage_reality import stage_reality
from .stage_false_confidence import stage_false_confidence
from .stage_evidence import stage_evidence
from .stage_self_check import stage_self_check
from .stage_claim_verifier import stage_claim_verification
from .stage_security_debt import stage_security_debt
from .stage_verification_bundle import stage_verification_bundle
from .stage_confidence import stage_confidence

# ---- Trust, Evidence, Dependency, Attack Surface ----
from .stage_trust_boundary import stage_trust_boundary
from .stage_evidence_completeness import stage_evidence_completeness
from .stage_dependency_graph import stage_dependency_graph
from .stage_attack_surface import stage_attack_surface
from .stage_invariant_engine import stage_invariant_engine
from .stage_independent_review import stage_independent_review
from .stage_manipulation_detector import stage_manipulation_detector
from .stage_benchmark_integrity import stage_benchmark_integrity
from .stage_verification_diversity import stage_verification_diversity
from .stage_drift_check import stage_drift_check

# ---- Batch-2: PyTOC native extension path ----
from .stage_pytoc import stage_pytoc, cythonize_obfuscated

# ---- Runtime Integrity Features (191–199) ----
from .stage_silent_fallback import stage_silent_fallback
from .stage_runtime_truth import stage_runtime_truth
from .stage_feature_effectiveness import stage_feature_effectiveness
from .stage_protection_roi import stage_protection_roi
from .stage_longitudinal_tracking import stage_longitudinal_tracking
from .stage_attack_corpus import stage_attack_corpus
from .stage_release_confidence import stage_release_confidence
from .stage_threat_coverage import stage_threat_coverage
from .stage_knowledge_base import stage_knowledge_base
from .stage_self_critique import stage_self_critique

# Re-exported names: listed explicitly so the intent is
# unambiguous and the unused-import check does not flag them.
__all__ = [
    "cythonize_obfuscated",
    "load_advanced_protection_config",
    "stage_adaptive_classifier_loop",
    "stage_adversarial_bench",
    "stage_adversarial_injection",
    "stage_adversarial_loop",
    "stage_artifacts",
    "stage_assumptions",
    "stage_attack_corpus",
    "stage_attack_replay",
    "stage_attack_surface",
    "stage_drift_check",
    "stage_benchmark_integrity",
    "stage_cfg_mutation",
    "stage_check_conflicts",
    "stage_claim_verification",
    "stage_class_dispatch",
    "stage_classify",
    "stage_code_genome",
    "stage_compile_relay",
    "stage_confidence",
    "stage_coverage",
    "stage_cpu_port",
    "stage_cross_compile",
    "stage_dataflow_obfuscation",
    "stage_dependency_graph",
    "stage_embed_crypto_binding",
    "stage_encrypt_binary",
    "stage_entropy_flatten",
    "stage_evidence",
    "stage_evidence_completeness",
    "stage_execution_history_binding",
    "stage_exposure",
    "stage_false_confidence",
    "stage_feature_effectiveness",
    "stage_fhe_vm",
    "stage_generate_config",
    "stage_generate_payload_h",
    "stage_gpu_hybrid",
    "stage_hpc",
    "stage_hpc_key",
    "stage_independent_review",
    "stage_invariant_engine",
    "stage_io_research",
    "stage_ir_compile",
    "stage_jit_generate",
    "stage_kernel_assist",
    "stage_knowledge_base",
    "stage_knowledge_graph",
    "stage_leakage",
    "stage_llvm_codegen",
    "stage_longitudinal_tracking",
    "stage_manipulation_detector",
    "stage_micro_fragment",
    "stage_obfuscate",
    "stage_optional_extras",
    "stage_package",
    "stage_payload_dispersal",
    "stage_per_exec_recompile",
    "stage_poly_engine",
    "stage_proof_coverage",
    "stage_proof_soundness",
    "stage_protection_roi",
    "stage_provenance_poison",
    "stage_provenance_removal",
    "stage_pytoc",
    "stage_reachability",
    "stage_reality",
    "stage_redteam",
    "stage_release_confidence",
    "stage_reproducibility",
    "stage_retirement",
    "stage_rolling_keys",
    "stage_rop_compile",
    "stage_runtime_manifest",
    "stage_runtime_truth",
    "stage_security_debt",
    "stage_security_gates",
    "stage_self_check",
    "stage_self_critique",
    "stage_self_healing",
    "stage_sgx",
    "stage_silent_fallback",
    "stage_ssa_mutation",
    "stage_state_isa",
    "stage_struct_randomization",
    "stage_synthesis",
    "stage_tee",
    "stage_temporal_keys",
    "stage_threat_coverage",
    "stage_trust_boundary",
    "stage_variant_pool",
    "stage_verification_bundle",
    "stage_verification_diversity",
    "stage_vm_compile",
    "stage_watermark_embedding",
    "stage_zk_state",
]
