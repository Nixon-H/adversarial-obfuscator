"""
reachability/feature_map.py — Feature definition registry for reachability analysis (F169)

Purpose:
    Defines ALL_FEATURES, a comprehensive mapping from feature names to their
    CLI controls, phase names, implementation modules, runtime files, and test
    files. This map is the ground truth for reachability tracing.

    ``cli_flag`` means the exact live control surface, not necessarily an
    enable flag: default-on stages are represented by their skip/exclude
    control (for example ``--skip obfuscate`` or ``--exclude rea.traps``),
    while opt-in research and reports use the consolidated ``--research``
    and ``--verify`` namespaces. Archived features carry ``archived: True``
    and intentionally have no live CLI/phase/implementation/runtime link.

Architectural Role:
    Data layer consumed by ReachabilityAnalyzer and RetirementAnalyzer (F176).
    Also referenced by the Reality Score (F167) for evidence checks.

Security Relevance:
    Central registration ensures every protection feature is discoverable and
    traceable. Features missing from this map are invisible to all downstream
    analysis.
"""


def control_polarity(cli_flag):
    """LA-791: classify a CLI control by what its presence evidences.

    A NEGATIVE control (--skip X, --exclude X, --no-X) is a way to DISABLE
    a default-on feature.  Its presence in the CLI grammar proves only
    that a control surface exists -- it is not evidence that the feature
    executes, let alone that it protects the artifact.  A POSITIVE
    control (--enable-X, opt-in flags) at least requires a deliberate
    user action to activate the feature, which is stronger (though still
    textual) evidence of wiring.

    Returns "negative" or "positive".
    """
    if not cli_flag:
        return "positive"
    head = cli_flag.split()[0] if cli_flag.split() else cli_flag
    if head.startswith("--no-") or head in ("--skip", "--exclude"):
        return "negative"
    return "positive"


ALL_FEATURES = {
    "obfuscation": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_obfuscate",
        "impl_module": "obfuscator.core.pipeline",
        "runtime_file": None,
        "test_file": "test_obfuscator.py",
    },
    "ir_compilation": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_ir_compile",
        "impl_module": "irgen.compile",
        "runtime_file": None,
        "test_file": "test_core.py",
    },
    "llvm_codegen": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_llvm_codegen",
        "impl_module": "llvmgen.lower",
        "runtime_file": None,
        # Directly exercises lower_ir_to_llvm emission validity; the
        # previous native-compile test never touched llvmgen.lower.
        "test_file": "test_llvmgen_float_emission.py",
    },
    "encryption": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_encrypt_binary",
        "impl_module": "scripts.stages.stage04_encrypt",
        "runtime_file": "decrypt.rs",
        "test_file": "test_encrypt.py",
    },
    "rust_relay": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_compile_relay",
        "impl_module": "scripts.stages.stage03_compile",
        "runtime_file": None,
        "test_file": "test_rust_relay.py",
    },
    "cross_compile": {
        "cli_flag": "--package cross=TARGETS",
        "stage_name": "stage_cross_compile",
        "impl_module": "scripts.stages.stage03_compile",
        "runtime_file": None,
        "test_file": None,
    },
    "payload_header": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_generate_payload_h",
        "impl_module": "scripts.stages.stage05_payload_h",
        "runtime_file": None,
        "test_file": None,
    },
    "runtime_manifest": {
        "cli_flag": None,
        "stage_name": "stage_runtime_manifest",
        "impl_module": "runtime.gen_manifest",
        "runtime_file": None,
        "test_file": "test_runtime_manifest.py",
    },
    "packaging": {
        "cli_flag": None,
        "stage_name": "stage_package",
        "impl_module": "scripts.stages.stage06_package",
        "runtime_file": None,
        "test_file": None,
    },
    "cfg_flatten": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.transforms",
        "runtime_file": None,
        "test_file": "test_flatten_entry.py",
    },
    "opaque_predicates": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.transforms",
        "runtime_file": None,
        "test_file": "test_opaque_predicates_are_true.py",
    },
    "bogus_exceptions": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.transforms",
        "runtime_file": None,
        "test_file": "test_linefix_bogus_except_docstring.py",
    },
    "mba_substitutions": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.pipeline",
        "runtime_file": None,
        "test_file": "test_mba_validator.py",
    },
    "string_fragmentation": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.transforms",
        "runtime_file": None,
        "test_file": "test_chacha20_strings.py",
    },
    "unicode_identifiers": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.core.transforms",
        "runtime_file": None,
        "test_file": "test_rename_not_invertible.py",
    },
    "adversarial_injection": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_adversarial_injection",
        "impl_module": "obfuscator.adversarial",
        "runtime_file": None,
        "test_file": "test_adversarial_deadcode.py",
    },
    "adversarial_loop": {
        "cli_flag": "--research adversarial-loop",
        "stage_name": "stage_adversarial_loop",
        "impl_module": "scripts.stages.stage09_adversarial",
        "runtime_file": None,
        "test_file": "test_adversarial_loop_regression.py",
    },
    "provenance_poisoning": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_provenance_poison",
        "impl_module": "scripts.provenance.poisoner",
        "runtime_file": None,
        "test_file": "test_provenance.py",
    },
    "provenance_removal": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_provenance_removal",
        "impl_module": "obfuscator.provenance",
        "runtime_file": None,
        "test_file": "test_item_fixes.py",
    },
    "cfg_mutation": {
        "cli_flag": "--research cfg-mutation",
        "stage_name": "stage_cfg_mutation",
        "impl_module": "scripts.stages.stage11_cfg_mutation",
        "runtime_file": None,
        "test_file": "test_cfg_mutation.py",
    },
    "class_dispatch": {
        "cli_flag": "--research class-dispatch",
        "stage_name": "stage_class_dispatch",
        "impl_module": "irgen.class_specializer",
        "runtime_file": None,
        "test_file": "test_class_dispatch.py",
    },
    "rolling_keys": {
        "cli_flag": "--research rolling-keys",
        "stage_name": "stage_rolling_keys",
        "impl_module": "scripts.binding.crypto_binding",
        "runtime_file": None,
        "test_file": "test_linefix_rolling_keys.py",
    },
    "ssa_mutation": {
        "cli_flag": "--research ssa-mutation",
        "stage_name": "stage_ssa_mutation",
        "impl_module": "scripts.stages.stage13_ssa_mutation",
        "runtime_file": None,
        "test_file": "test_ssa_mutation.py",
    },
    "state_isa": {
        "cli_flag": "--research state-isa",
        "stage_name": "stage_state_isa",
        "impl_module": "scripts.stages.stage_state_isa",
        "runtime_file": None,
        "test_file": "test_vm_ephemeral_isa.py",
    },
    "per_exec_recompile": {
        "cli_flag": "--research per-exec-recompile",
        "stage_name": "stage_per_exec_recompile",
        "impl_module": "scripts.stages.stage14_per_exec_recompile",
        "runtime_file": None,
        "test_file": None,
    },
    "self_healing": {
        "cli_flag": "--research self-healing",
        "stage_name": "stage_self_healing",
        "impl_module": "scripts.stages.stage15_self_healing",
        "runtime_file": None,
        "test_file": None,
    },
    "code_genome": {
        "cli_flag": "--research code-genome",
        "stage_name": "stage_code_genome",
        "impl_module": "scripts.stages.stage16_code_genome",
        "runtime_file": None,
        "test_file": "test_code_genome.py",
    },
    "struct_randomization": {
        "cli_flag": "--research struct-random",  # sidecar re-scoped 2026-12-08
        "stage_name": "stage_struct_randomization",
        "impl_module": "scripts.stages.stage17_struct_random",
        "runtime_file": "struct_random.rs",
        "test_file": None,
    },
    "history_bound_decryption": {
        "cli_flag": "--research history-bound-decryption",
        "stage_name": "stage_execution_history_binding",
        "impl_module": "scripts.stages.stage12_history_bound",
        "runtime_file": None,
        "test_file": None,
    },
    "hpc_integration": {
        "cli_flag": "--research hpc",
        "stage_name": "stage_hpc",
        "impl_module": "scripts.stages.stage18_hpc",
        "runtime_file": "hpc.rs",
        "test_file": "test_hardware.py",
    },
    "hpc_key_derivation": {
        "cli_flag": "--research hpc-key",
        "stage_name": "stage_hpc_key",
        "impl_module": "scripts.stages.stage19_hpc_key",
        "runtime_file": "hpc_key.rs",
        "test_file": "test_hardware.py",
    },
    "hpc_detect": {
        "cli_flag": None,
        "stage_name": None,
        # Archived 2026-10-27: the Rust module has no call path from
        # init_runtime and the validation phase only ran cargo tests
        # against it, matching zero tests after the archive.
        "impl_module": None,
        "archived": True,
        "runtime_file": None,
        "test_file": "test_hardware.py",
    },
    "hw_entropy": {
        "cli_flag": None,
        "stage_name": None,
        # Archived 2026-10-27: the Rust module has no call path from
        # init_runtime and the validation phase only ran cargo tests
        # against it, matching zero tests after the archive.
        "impl_module": None,
        "archived": True,
        "runtime_file": None,
        "test_file": "test_hardware.py",
    },
    "cache_bound": {
        "cli_flag": None,
        "stage_name": None,
        # Archived 2026-10-27: the Rust module has no call path from
        # init_runtime and the validation phase only ran cargo tests
        # against it, matching zero tests after the archive.
        "impl_module": None,
        "archived": True,
        "runtime_file": None,
        "test_file": "test_hardware2.py",
    },
    "branch_entangle": {
        "cli_flag": None,
        "stage_name": None,
        # Archived 2026-10-27: the Rust module has no call path from
        # init_runtime and the validation phase only ran cargo tests
        # against it, matching zero tests after the archive.
        "impl_module": None,
        "archived": True,
        "runtime_file": None,
        "test_file": "test_hardware2.py",
    },
    "multicore_entangle": {
        "cli_flag": None,
        "stage_name": None,
        # Archived 2026-10-27: the Rust module has no call path from
        # init_runtime and the validation phase only ran cargo tests
        # against it, matching zero tests after the archive.
        "impl_module": None,
        "archived": True,
        "runtime_file": None,
        "test_file": "test_hardware2.py",
    },
    "tee": {
        "cli_flag": "--research tee",
        "stage_name": "stage_tee",
        "impl_module": "scripts.stages.stage25_tee",
        "runtime_file": "tee.rs",
        "test_file": "test_hardware2.py",
    },
    "sgx": {
        "cli_flag": "--research sgx",
        "stage_name": "stage_sgx",
        "impl_module": "scripts.stages.stage26_sgx",
        "runtime_file": "tee_sgx.rs",
        "test_file": "test_hardware2.py",
    },
    "cpu_port": {
        "cli_flag": "--research cpu-port",
        "stage_name": "stage_cpu_port",
        "impl_module": "scripts.stages.stage27_cpu_port",
        "runtime_file": "port_entangle.rs",
        "test_file": "test_hardware2.py",
    },
    "gpu_execution": {
        "cli_flag": "--research gpu-execution",
        # No stage_name: the GPU fragment execution logic is inline in
        # build.py (the `if opts.gpu_execution:` block), not a phase
        # function, so there is no phase call site to trace.
        "stage_name": None,
        "impl_module": "scripts.gpu.gpu_execution",
        "runtime_file": None,
        "test_file": "test_gpu_execution.py",
    },
    "gpu_hybrid": {
        "cli_flag": "--research gpu-hybrid",
        "stage_name": "stage_gpu_hybrid",
        "impl_module": "scripts.gpu.hybrid_protection",
        "runtime_file": None,
        "test_file": "test_hybrid_protection.py",
    },
    "micro_fragment": {
        "cli_flag": "--research micro-fragment",
        "stage_name": "stage_micro_fragment",
        "impl_module": "scripts.stages.stage30_micro_fragment",
        "runtime_file": None,
        "test_file": "test_micro_fragment.py",
    },
    "poly_engine": {
        "cli_flag": "--research poly-engine",
        "stage_name": "stage_poly_engine",
        "impl_module": "scripts.stages.stage31_poly_engine",
        "runtime_file": None,
        "test_file": "test_poly_engine.py",
    },
    "temporal_keys": {
        "cli_flag": "--research temporal-keys",
        "stage_name": "stage_temporal_keys",
        "impl_module": "scripts.binding.temporal_key",
        "runtime_file": None,
        "test_file": "test_temporal_key.py",
    },
    "payload_dispersal": {
        "cli_flag": "--research payload-dispersal",
        "stage_name": "stage_payload_dispersal",
        "impl_module": "scripts.stages.stage33_payload_dispersal",
        "runtime_file": None,
        "test_file": "test_payload_dispersal.py",
    },
    "proof_carrying": {
        "cli_flag": "--verify proof-carrying",
        "stage_name": None,
        "impl_module": "scripts.proofs.proof_carrying",
        "runtime_file": None,
        "test_file": "test_proof_carrying.py",
    },
    "proof_coverage": {
        "cli_flag": "--verify proof-coverage",
        "stage_name": "stage_proof_coverage",
        "impl_module": "scripts.stages.stage_proof_coverage",
        "runtime_file": None,
        "test_file": "test_proof_coverage.py",
    },
    "analyst_time": {
        "cli_flag": "--verify analyst-time",
        "stage_name": None,
        "impl_module": "scripts.evaluation.analyst_time",
        "runtime_file": None,
        "test_file": "test_analyst_time.py",
    },
    "cost_model": {
        "cli_flag": "--verify cost-model",
        "stage_name": None,
        "impl_module": "scripts.evaluation",
        "runtime_file": None,
        "test_file": "test_cost_model.py",
    },
    "multi_tool": {
        "cli_flag": "--verify multi-tool",
        "stage_name": None,
        "impl_module": "scripts.evaluation",
        "runtime_file": None,
        "test_file": "test_multi_tool.py",
    },
    "survivability": {
        "cli_flag": "--verify survivability",
        "stage_name": None,
        "impl_module": "scripts.evaluation",
        "runtime_file": None,
        "test_file": "test_survivability.py",
    },
    "evaluation_summary": {
        "cli_flag": "--verify eval-summary",
        "stage_name": None,
        "impl_module": "scripts.evaluation",
        "runtime_file": None,
        "test_file": "test_summary_report.py",
    },
    "benchmark": {
        "cli_flag": "--verify benchmark",
        "stage_name": None,
        "impl_module": "scripts.benchmark",
        "runtime_file": None,
        "test_file": "test_benchmark.py",
    },
    "watermark": {
        "cli_flag": "--watermark",
        "stage_name": None,
        "impl_module": "scripts.watermark.semantic_watermark",
        "runtime_file": None,
        "test_file": "test_watermark.py",
    },
    "uarch_watermark": {
        "cli_flag": "--research uarch-watermark",
        "stage_name": None,
        "impl_module": "scripts.watermark.uarch_watermark",
        "runtime_file": None,
        "test_file": "test_uarch_watermark.py",
    },
    "data_obfuscation": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "scripts.data_obfuscation",
        "runtime_file": None,
        "test_file": "test_data_obfuscation.py",
    },
    "oram": {
        "cli_flag": "--research oram",
        "stage_name": None,
        "impl_module": "irgen.oram",
        "runtime_file": None,
        "test_file": "test_review_followup_regression.py",
    },
    "rop": {
        "cli_flag": "--research rop",
        "stage_name": "stage_rop_compile",
        "impl_module": "scripts.stages.stage08_rop",
        "runtime_file": None,
        "test_file": "test_rop.py",
    },
    "crypto_binding": {
        "cli_flag": "--research crypto-binding",
        "stage_name": None,
        "impl_module": "scripts.binding.crypto_binding",
        "runtime_file": None,
        "test_file": "test_crypto_binding.py",
    },
    "challenge_response": {
        "cli_flag": "--research challenge-response",
        "stage_name": None,
        "impl_module": "scripts.runtime.challenge_response",
        "runtime_file": None,
        "test_file": "test_linefix_challenge_response.py",
    },
    "attestation": {
        "cli_flag": "--research attestation",
        "stage_name": None,
        "impl_module": None,
        "runtime_file": "sw_attestation.rs",
        "test_file": "test_attestation.py",
    },
    "flow_entangle": {
        "cli_flag": "--research flow-entangle",
        "stage_name": None,
        "impl_module": "scripts.whitebox.flow_entangle",
        "runtime_file": None,
        "test_file": "test_flow_entangle.py",
    },
    "ephemeral_isa": {
        "cli_flag": "--research ephemeral-isa",
        "stage_name": None,
        "impl_module": "vm.ephemeral_isa",
        "runtime_file": None,
        "test_file": "test_vm_ephemeral_isa.py",
    },
    "microjit": {
        "cli_flag": "--research microjit",
        "stage_name": None,
        "impl_module": None,
        "runtime_file": "jit.rs",
        "test_file": "test_microjit.py",
    },
    "fragment_reassembly": {
        "cli_flag": "--research fragment",
        "stage_name": None,
        "impl_module": "scripts.fragment.micro_fragment",
        "runtime_file": None,
        "test_file": "test_microjit.py",
    },
    "speculation_obfuscation": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.speculation_obfuscation",
        "runtime_file": "speculative.rs",
        "test_file": "test_speculation.py",
    },
    "simd_vm": {
        "cli_flag": "--research simd-vm",
        "stage_name": None,
        "impl_module": None,
        "runtime_file": "simd_vm.rs",
        "test_file": None,
    },
    "semantic_leakage": {
        "cli_flag": "--verify semantic-leakage",
        "stage_name": "stage_leakage",
        "impl_module": "scripts.leakage.scorer",
        "runtime_file": None,
        "test_file": "test_leakage.py",
    },
    "plaintext_exposure": {
        "cli_flag": "--verify plaintext-exposure",
        "stage_name": "stage_exposure",
        "impl_module": "scripts.exposure.metric",
        "runtime_file": None,
        "test_file": "test_exposure.py",
    },
    "diversity": {
        # LA-789: the pre-fix registry referenced "--research diversity=N"
        # -- a control spelling build.py never registers.  Diversity is
        # pipeline-automatic (seedless builds keep variant diversity);
        # honest wiring is no CLI flag plus the real stage evidence.
        "cli_flag": None,
        "stage_name": None,
        "impl_module": "scripts.diversity",
        "runtime_file": None,
        "test_file": "test_diversity.py",
    },
    "uarch_diversity": {
        "cli_flag": "--research uarch-diversity",
        "stage_name": None,
        "impl_module": "scripts.diversity.uarch_diversity",
        "runtime_file": None,
        "test_file": "test_uarch_diversity.py",
    },
    "distributed_multi_binary": {
        "cli_flag": "--research multi-binary",
        "stage_name": None,
        "impl_module": "scripts.distributed.multi_binary",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_cross_process": {
        "cli_flag": "--research cross-process",
        "stage_name": None,
        "impl_module": "scripts.distributed.cross_process",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_remote_unlock": {
        "cli_flag": "--research remote-unlock",
        "stage_name": None,
        "impl_module": "scripts.distributed.remote_unlock",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_vm": {
        "cli_flag": "--research distributed-vm",
        "stage_name": None,
        "impl_module": "scripts.distributed.vm_cluster",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_multi_host": {
        "cli_flag": "--research multi-host",
        "stage_name": None,
        "impl_module": "scripts.distributed.multi_host",
        "runtime_file": None,
        "test_file": "test_distributed_integration.py",
    },
    "distributed_fragment_migration": {
        "cli_flag": "--research fragment-migration",
        "stage_name": None,
        "impl_module": "scripts.distributed.fragment_migration",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_attestation": {
        "cli_flag": "--research dist-attestation",
        "stage_name": None,
        "impl_module": "scripts.distributed.dist_attestation",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_watermark": {
        "cli_flag": "--research dist-watermark",
        "stage_name": None,
        "impl_module": "scripts.distributed.dist_watermark",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_diversity": {
        "cli_flag": "--research dist-diversity",
        "stage_name": None,
        "impl_module": "scripts.distributed.diversity_pool",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "distributed_recovery_prevention": {
        "cli_flag": "--research recovery-prevention",
        "stage_name": None,
        "impl_module": "scripts.distributed.recovery_prevention",
        "runtime_file": None,
        "test_file": "test_distributed.py",
    },
    "attention_poison": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": 'obfuscator.attention_poison',
        "runtime_file": None,
        "test_file": "test_attention_poison.py",
    },
    "decoy_apis": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": 'obfuscator.decoy_apis',
        "runtime_file": None,
        "test_file": "test_decoy_apis.py",
    },
    "multi_agent_deception": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": 'scripts.provenance.poisoner',
        "runtime_file": None,
        "test_file": "test_provenance_storylines.py",
    },
    "llm_fingerprint": {
        "cli_flag": "--research llm-fingerprint",
        "stage_name": None,
        "impl_module": "obfuscator.llm_fingerprint",
        "runtime_file": None,
        "test_file": "test_llm_fingerprint.py",
    },
    "reasoning_traps": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.reasoning_traps",
        "runtime_file": None,
        "test_file": "test_reasoning_traps.py",
    },
    "function_intent": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "obfuscator.function_intent",
        "runtime_file": None,
        "test_file": "test_function_intent.py",
    },
    "context_saturation": {
        "cli_flag": "--verify context-saturation",
        "stage_name": None,
        "impl_module": "scripts.metrics.context_saturation",
        "runtime_file": None,
        "test_file": "test_context_saturation.py",
    },
    "prompt_resistance": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": None,
        "impl_module": "scripts.metrics.prompt_resistance",
        "runtime_file": None,
        "test_file": "test_prompt_resistance.py",
    },
    "vm_correctness_proof": {
        "cli_flag": "--verify prove-vm",
        "stage_name": None,
        "impl_module": "scripts.proofs.vm_correctness",
        "runtime_file": None,
        "test_file": "test_vm_correctness.py",
    },
    "fragment_safety_proof": {
        "cli_flag": "--verify prove-fragments",
        "stage_name": None,
        "impl_module": "scripts.proofs.fragment_safety",
        "runtime_file": None,
        "test_file": "test_fragment_safety.py",
    },
    "watermark_survivability_proof": {
        "cli_flag": "--verify verify-watermark-survivability",
        "stage_name": None,
        "impl_module": "scripts.proofs.watermark_survivability",
        "runtime_file": None,
        "test_file": "test_watermark_survivability.py",
    },
    "mutation_safety_proof": {
        "cli_flag": "--verify verify-mutations",
        "stage_name": None,
        "impl_module": "scripts.proofs.mutation_safety",
        "runtime_file": None,
        "test_file": "test_mutation_safety.py",
    },
    "jit_reassembly_proof": {
        "cli_flag": "--verify verify-jit",
        "stage_name": None,
        "impl_module": "scripts.proofs.jit_reassembly",
        "runtime_file": None,
        "test_file": "test_jit_reassembly.py",
    },
    "proof_aware_optimizer": {
        "cli_flag": "--research proof-aware-optimizer",
        "stage_name": None,
        "impl_module": "scripts.optimizer.proof_aware",
        "runtime_file": None,
        "test_file": "test_proof_optimizer.py",
    },
    "semantic_preservation_proof": {
        "cli_flag": "--verify verify-preservation-formal",
        "stage_name": None,
        "impl_module": "scripts.proofs.semantic_preservation",
        "runtime_file": None,
        "test_file": "test_semantic_preservation.py",
    },
    "adaptive_classifier_loop": {
        "cli_flag": "--research adaptive-classifier-loop",
        "stage_name": "stage_adaptive_classifier_loop",
        "impl_module": "scripts.stages.stage07_advanced_protection",
        "runtime_file": None,
        "test_file": "test_item_fixes.py",
    },
    "adaptive_adversarial": {
        "cli_flag": "--research adaptive-adversarial",
        "stage_name": None,
        "impl_module": "scripts.benchmark.feedback",
        "runtime_file": None,
        "test_file": "test_benchmark_feedback.py",
    },
    "ai_guided_diversity": {
        "cli_flag": "--research ai-guided-diversity",
        "stage_name": None,
        "impl_module": "scripts.diversity.guided_generator",
        "runtime_file": None,
        "test_file": "test_diversity_guided.py",
    },
    "adaptive_protection": {
        "cli_flag": "--research adaptive",
        "stage_name": None,
        "impl_module": "scripts.classification",
        "runtime_file": None,
        "test_file": "test_adaptive_classifier.py",
    },
    "certificates": {
        "cli_flag": "--verify emit-certificates",
        "stage_name": None,
        "impl_module": "scripts.certificates",
        "runtime_file": None,
        "test_file": "test_certificates.py",
    },
    "flatten": {
        "cli_flag": None,
        "stage_name": "stage_entropy_flatten",
        "impl_module": "scripts.stages.stage04_encrypt",
        "runtime_file": None,
        "test_file": None,
    },
    "smt_validation": {
        "cli_flag": "--validate",
        "stage_name": None,
        "impl_module": "scripts.validation.smt_validator",
        "runtime_file": None,
        "test_file": "test_smt_validation.py",
    },
    "optimizer": {
        "cli_flag": "--optimize",
        "stage_name": None,
        "impl_module": "scripts.optimizer.cost_optimizer",
        "runtime_file": None,
        "test_file": "test_optimizer.py",
    },
    "preservation": {
        "cli_flag": "--verify verify-preservation",
        "stage_name": None,
        "impl_module": "scripts.preservation.engine",
        "runtime_file": None,
        "test_file": "test_preservation.py",
    },
    "redteam": {
        "cli_flag": None,  # unconditional since 2026-12-08 (control surface deleted)
        "stage_name": "stage_redteam",
        "impl_module": "scripts.stages.stage_redteam",
        "runtime_file": None,
        "test_file": "test_redteam.py",
    },
    "attack_replay": {
        "cli_flag": "--verify capture-attacks",
        "stage_name": "stage_attack_replay",
        "impl_module": "scripts.stages.stage_attack_replay",
        "runtime_file": "replay_poison.rs",
        "test_file": "test_attack_replay.py",
    },
    "security_gates": {
        "cli_flag": "--verify security-gates",
        "stage_name": "stage_security_gates",
        "impl_module": "scripts.stages.stage_security_gates",
        "runtime_file": None,
        "test_file": "test_security_gates.py",
    },
    "synthesis": {
        "cli_flag": "--research synthesis",
        "stage_name": "stage_synthesis",
        "impl_module": "scripts.stages.stage_synthesis",
        "runtime_file": None,
        "test_file": "test_synthesis.py",
    },
    "knowledge_graph": {
        "cli_flag": "--verify knowledge-graph",
        "stage_name": "stage_knowledge_graph",
        "impl_module": "scripts.stages.stage_knowledge_graph",
        "runtime_file": None,
        "test_file": "test_knowledge_graph.py",
    },
    "fhe_vm": {
        "cli_flag": "--research fhe-vm",
        "stage_name": "stage_fhe_vm",
        "impl_module": "scripts.stages.stage_fhe_vm",
        "runtime_file": None,
        "test_file": "test_fhe_vm.py",
    },
    "io_research": {
        "cli_flag": "--research io-research",
        "stage_name": "stage_io_research",
        "impl_module": "scripts.stages.stage_io_research",
        "runtime_file": None,
        "test_file": "test_io_research.py",
    },
    "kernel_assist": {
        "cli_flag": "--research kernel-assist",
        "stage_name": "stage_kernel_assist",
        "impl_module": "scripts.stages.stage_kernel_assist",
        "runtime_file": None,
        "test_file": "test_kernel_assist.py",
    },
    "zk_state": {
        "cli_flag": "--research zk-state",
        "stage_name": "stage_zk_state",
        "impl_module": "scripts.stages.stage_zk_state",
        "runtime_file": None,
        "test_file": "test_zk_state.py",
    },
    "coverage_map": {
        "cli_flag": "--verify coverage-map",
        "stage_name": "stage_coverage",
        "impl_module": "scripts.stages.stage_coverage",
        "runtime_file": None,
        "test_file": "test_coverage.py",
    },
    "classify_features": {
        "cli_flag": "--verify classify-features",
        "stage_name": None,
        "impl_module": "scripts.classify_features",
        "runtime_file": None,
        "test_file": "test_classify_features.py",
    },
    "artifacts": {
        "cli_flag": "--verify generate-artifacts",
        "stage_name": "stage_artifacts",
        "impl_module": "scripts.stages.stage_artifacts",
        "runtime_file": None,
        "test_file": "test_artifacts.py",
    },
}


def check_registry_completeness(root: str) -> dict:
    """Compare ALL_FEATURES against the discoverable feature inventory.

    LA-788: the analyzer can only assess entries hand-written into
    ALL_FEATURES -- features missing from the registry are invisible,
    and there was no check noticing the gap.  This audit scans the
    pipeline surface that actually carries features -- protection config
    keys and stage modules -- and reports which ones the registry never
    mentions.  It cannot prove completeness (nothing can, for a
    hand-maintained map), but silence is no longer the default.
    """
    import json
    import os

    registry_text = open(os.path.abspath(__file__), encoding="utf-8").read()
    uncovered = {"config_features": [], "stage_modules": []}

    # protection config feature keys
    cfg_path = os.path.join(root, "config", "default.json")
    if os.path.isfile(cfg_path):
        try:
            with open(cfg_path, encoding="utf-8") as f:
                cfg = json.load(f)
            keys = set()
            adv = cfg.get("advanced_protection", {})
            keys.update((adv.get("features") or {}).keys())
            keys.update(((adv.get("extras") or {}).get("features") or {}).keys())
            for key in sorted(keys):
                if key not in registry_text:
                    uncovered["config_features"].append(key)
        except (OSError, json.JSONDecodeError):
            pass

    # stage modules
    stages_dir = os.path.join(root, "scripts", "stages")
    if os.path.isdir(stages_dir):
        for fname in sorted(os.listdir(stages_dir)):
            if fname.startswith("stage") and fname.endswith(".py"):
                stem = fname[:-3]
                if stem not in registry_text:
                    uncovered["stage_modules"].append(stem)

    uncovered["complete"] = not (uncovered["config_features"] or uncovered["stage_modules"])
    return uncovered
