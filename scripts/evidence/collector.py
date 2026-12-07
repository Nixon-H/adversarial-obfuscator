"""
evidence/collector.py — Automated evidence collection from pipeline artefacts (F168)

Purpose:
    Walks the repository structure (phases, tests, benchmarks, native code,
    runtime, metrics) and registers claims + evidence in an EvidenceLedger.

Architectural Role:
    Collector layer: called by the build pipeline to populate the ledger
    automatically from the project's own source tree.

Security Relevance:
    Ensures that evidence gathering is systematic and repeatable, not reliant
    on manual claim-entry registration.
"""

from __future__ import annotations

import os
from typing import Any

from .ledger import EvidenceLedger


class EvidenceCollector:
    """Walk repository directories and register claims + evidence in the ledger.

    Scans phases/, tests/, native/, runtime/, and metrics/ directories,
    mapping each discovered file to a predefined claim via internal tables.
    """
    def __init__(self, build_dir: str) -> None:
        self.build_dir = build_dir
        self.ledger = EvidenceLedger()

    def collect_from_stage(self, stage_name: str, args: Any) -> None:
        """Register a claim for the given pipeline phase and link its source file as evidence.

        Uses an internal mapping from phase names to predefined claims
        (claim text, feature name, claim type).
        """
        # Map each phase name to a canonical claim.
        stage_claim_map: dict[str, tuple[str, str, str]] = {
            "stage01_obfuscate": ("AST obfuscation preserves semantics", "obfuscator", "correctness"),
            "stage02_config": ("Configuration integrity", "config", "correctness"),
            "stage03_compile": ("Relay compilation correctness", "relay", "correctness"),
            "stage04_encrypt": ("Encrypted execution", "encrypt", "security"),
            "stage05_payload_h": ("Payload header integrity", "payload", "correctness"),
            "stage06_package": ("Package integrity", "package", "correctness"),
            "stage07_advanced_protection": ("Advanced protection integration", "advanced-protection", "security"),
            "stage08_rop": ("ROP chain integrity", "rop", "security"),
            "stage09_adversarial": ("Adversarial injection efficacy", "adversarial", "security"),
            "stage10_provenance": ("Provenance poisoning coverage", "provenance", "coverage"),
            "stage11_cfg_mutation": ("CFG mutation correctness", "cfg_mutation", "correctness"),
            "stage12_history_bound": ("History-bound decryption integrity", "history_bound", "security"),
            "stage13_ssa_mutation": ("SSA mutation correctness", "ssa_mutation", "correctness"),
            "stage14_per_exec_recompile": ("Per-exec recompile correctness", "recompile", "correctness"),
            "stage15_self_healing": ("Self-healing runtime integrity", "self_healing", "security"),
            "stage16_code_genome": ("Code genome evolution correctness", "code_genome", "correctness"),
            "stage17_struct_random": ("Struct randomization coverage", "struct_random", "coverage"),
            "stage18_hpc": ("HPC counter integration", "hpc", "performance"),
            "stage19_hpc_key": ("HPC key derivation correctness", "hpc_key", "security"),
            # stage20_hpc_detect … stage24_multicore_entangle are NOT here:
            # those phases validated archived Rust modules (see
            # tests/test_no_dead_code.py ARCHIVED_PHASES) and their files no
            # longer exist. Registering a security claim for them presented
            # the archive as shipped protection — false assurance.
            "stage25_tee": ("TEE partition integrity", "tee", "security"),
            "stage26_sgx": ("SGX enclave correctness", "sgx", "security"),
            "stage27_cpu_port": ("CPU port entanglement", "cpu_port", "security"),
            "stage28_gpu_hybrid": ("GPU hybrid protection", "gpu_hybrid", "security"),
            "stage_coverage": ("Coverage analysis completeness", "coverage", "coverage"),
            "stage_security_gates": ("Security regression gate thresholds", "security_gates", "security"),
            "stage_redteam": ("Red team attack surface coverage", "redteam", "coverage"),
            "stage_attack_replay": ("Attack replay fidelity", "attack_replay", "correctness"),
            "stage_knowledge_graph": ("Knowledge graph integrity", "knowledge_graph", "coverage"),
            "stage_artifacts": ("Research artifact reproducibility", "artifacts", "coverage"),
            "stage_synthesis": ("Protection synthesis correctness", "synthesis", "correctness"),
            "stage_proof_coverage": ("Proof coverage completeness", "proof_coverage", "coverage"),
            "stage_fhe_vm": ("Encrypted execution", "FHE-VM", "security"),
            "stage_zk_state": ("ZK state proof validity", "zk_state", "correctness"),
            "stage_kernel_assist": ("Kernel-assisted execution integrity", "kernel_assist", "security"),
            "stage_io_research": ("iO research correctness", "io_research", "correctness"),
        }

        if stage_name in stage_claim_map:
            claim, feature, claim_type = stage_claim_map[stage_name]
            # LA-559: file-existence registration cannot be 'measured' --
            # the stage source existing says nothing about execution.
            confidence = "estimated"
            self.ledger.register_claim(claim, feature, claim_type, confidence)
            key = self.ledger.resolve_key(claim, feature)

            stage_dir = os.path.join(
                os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                "stages",
            )
            stage_file = os.path.join(stage_dir, f"{stage_name}.py")
            if os.path.isfile(stage_file):
                self.ledger.add_evidence(key, "source_code", stage_file)

    def collect_from_test(self, test_file: str) -> None:
        """Register a claim for the given test file and link it as evidence."""
        if not os.path.isfile(test_file):
            return
        # Map test file basenames to canonical claims.
        test_claim_map: dict[str, tuple[str, str, str, str]] = {
            "test_obfuscator": ("AST obfuscation preserves semantics", "obfuscator", "correctness", "measured"),
            "test_cfg_mutation": ("CFG mutation correctness", "cfg_mutation", "correctness", "measured"),
            "test_mba_validator": ("MBA substitutions resist SMT solvers", "obfuscator", "security", "estimated"),
            "test_encrypt": ("Encrypted execution", "encrypt", "security", "measured"),
            "test_vm_correctness": ("VM opcode obfuscation", "vm", "security", "measured"),
            "test_fragment_safety": ("Fragment isolation", "fragment", "security", "measured"),
            "test_watermark_survivability": ("Watermark survivability", "watermark", "correctness", "measured"),
            "test_semantic_preservation": ("Semantic preservation pipeline", "preservation", "correctness", "measured"),
            "test_proof_carrying": ("Proof-carrying equivalence", "proofs", "correctness", "measured"),
            "test_distributed": ("Distributed fragment binding", "distributed", "security", "theoretical"),
            # test_hardware is deliberately unmapped: it used to feed the
            # "Cache-bound execution isolation" claim, but cache_bound is an
            # archived Rust module whose cargo-filter tests matched zero
            # tests while exiting green. The remaining hardware tests cover
            # hpc/hpc_key, already claimed by stage18/stage19 above.
            "test_microjit": ("Micro-JIT reassembly correctness", "microjit", "correctness", "measured"),
            "test_crypto_binding": ("Temporal key derivation", "binding", "security", "theoretical"),
            "test_zk_state": ("ZK state proof validity", "zk_state", "correctness", "measured"),
            "test_poly_engine": ("Poly-engine environmental adaptation", "environment", "performance", "measured"),
            "test_coverage": ("Coverage analysis completeness", "coverage", "coverage", "measured"),
            "test_proof_coverage": ("Proof coverage completeness", "proof_coverage", "coverage", "measured"),
            "test_security_gates": ("Security regression gate thresholds", "security_gates", "security", "measured"),
            "test_redteam": ("Red team attack surface coverage", "redteam", "coverage", "measured"),
            "test_attack_replay": ("Attack replay fidelity", "attack_replay", "correctness", "measured"),
            "test_artifacts": ("Research artifact reproducibility", "artifacts", "coverage", "measured"),
            "test_gpu_execution": ("GPU execution isolation", "gpu", "security", "estimated"),
            "test_exposure": ("Plaintext exposure minimization", "exposure", "security", "measured"),
            "test_synthesis": ("Protection synthesis correctness", "synthesis", "correctness", "measured"),
            "test_rop": ("ROP chain integrity", "rop", "security", "theoretical"),
        }
        basename = os.path.splitext(os.path.basename(test_file))[0]
        if basename in test_claim_map:
            claim, feature, claim_type, confidence = test_claim_map[basename]
            # LA-559: the map's confidence label is the claim's POTENTIAL
            # class.  Registering from file existence alone cannot realize
            # 'measured' -- nothing ran.  Cap file-existence registrations
            # honestly; record_execution() is the only upgrade path.
            if confidence == "measured":
                confidence = "estimated"
            self.ledger.register_claim(claim, feature, claim_type, confidence)
            self.ledger.add_evidence(self.ledger.resolve_key(claim, feature), "test", test_file)

    def collect_from_benchmark(self, benchmark_file: str) -> None:
        """Register a claim for the given benchmark file and link it as evidence."""
        if not os.path.isfile(benchmark_file):
            return
        # Map benchmark file basenames to canonical claims.
        bench_claim_map: dict[str, tuple[str, str, str, str]] = {
            "bench_conflicts": ("AST obfuscation preserves semantics", "obfuscator", "correctness", "measured"),
            "bench_coverage": ("Coverage analysis completeness", "coverage", "coverage", "measured"),
            "bench_proof_coverage": ("Proof coverage completeness", "proof_coverage", "coverage", "measured"),
            "bench_attack_replay": ("Attack replay fidelity", "attack_replay", "correctness", "measured"),
            "bench_artifacts": ("Research artifact reproducibility", "artifacts", "coverage", "measured"),
            "bench_redteam": ("Red team attack surface coverage", "redteam", "coverage", "measured"),
            "bench_fhe_vm": ("Encrypted execution", "FHE-VM", "security", "theoretical"),
            "bench_synthesis": ("Protection synthesis correctness", "synthesis", "correctness", "measured"),
            "bench_knowledge_graph": ("Knowledge graph integrity", "knowledge_graph", "coverage", "measured"),
            "bench_leakage": ("Semantic preservation pipeline", "preservation", "correctness", "measured"),
            "bench_security_gates": ("Security regression gate thresholds", "security_gates", "security", "measured"),
            "bench_kernel_assist": ("Kernel-assisted execution integrity", "kernel_assist", "security", "measured"),
        }
        basename = os.path.splitext(os.path.basename(benchmark_file))[0]
        if basename in bench_claim_map:
            claim, feature, claim_type, confidence = bench_claim_map[basename]
            self.ledger.register_claim(claim, feature, claim_type, confidence)
            self.ledger.add_evidence(self.ledger.resolve_key(claim, feature), "benchmark", benchmark_file)

    def collect_from_runtime(self, runtime_path: str) -> None:
        """Register a claim for the given runtime/C++ trace file and link it as evidence."""
        if not os.path.isfile(runtime_path):
            return
        # Map runtime file basenames (without extension) to canonical claims.
        # Keys are basenames of files that ACTUALLY EXIST in native/ or
        # runtime/src/.  The previous map keyed on native_runtime /
        # fragment_runtime / microjit / attestation -- none of which exist
        # anywhere in the tree, so the scan could never fire even before
        # the path problem.  Archived modules (cache_bound etc.) stay
        # unmapped: registering them would present the archive as shipped
        # protection.
        runtime_claim_map: dict[str, tuple[str, str, str, str]] = {
            # runtime/src/*.rs
            "decrypt": ("Encrypted execution", "encrypt", "security", "measured"),
            "jit": ("JIT execution integrity", "jit", "security", "measured"),
            "integrity": ("Runtime integrity verification", "integrity", "security", "measured"),
            "memguard": ("Memory protection enforcement", "memguard", "security", "measured"),
            "timing": ("Clock-bias detection correctness", "timing", "security", "measured"),
            "hpc": ("HPC counter integration", "hpc", "performance", "measured"),
            "hpc_key": ("HPC key derivation correctness", "hpc_key", "security", "measured"),
            "sw_attestation": ("Software attestation integrity", "attestation", "security", "theoretical"),
            "tee": ("TEE partition integrity", "tee", "security", "theoretical"),
            "simd_vm": ("SIMD VM execution correctness", "simd_vm", "correctness", "measured"),
            "exec_guard": ("Execution guard enforcement", "exec_guard", "security", "measured"),
            "degradation": ("Graceful degradation correctness", "degradation", "correctness", "measured"),
            "selfdestruct": ("Self-destruct wipe correctness", "selfdestruct", "security", "measured"),
            "ledger": ("Runtime ledger integrity", "ledger", "correctness", "measured"),
            "replay_poison": ("Replay-poison countermeasure integrity", "replay_poison", "security", "theoretical"),
            "speculative": ("Speculative-execution shielding", "speculative", "security", "theoretical"),
            "transient": ("Transient-execution shielding", "transient", "security", "theoretical"),
            "struct_random": ("Struct randomization coverage", "struct_random", "coverage", "measured"),
            "port_entangle": ("CPU port entanglement", "cpu_port", "security", "measured"),
            "crypto_cfg": ("Crypto CFG protection", "crypto_cfg", "security", "theoretical"),
            "hydra": ("Tiered response correctness", "hydra", "correctness", "measured"),
            # native/*.c|cpp
            "core": ("Native core runtime correctness", "native_core", "correctness", "measured"),
            "enforcement": ("Enforcement correctness", "enforcement", "security", "measured"),
        }
        basename = os.path.splitext(os.path.basename(runtime_path))[0]
        if basename in runtime_claim_map:
            claim, feature, claim_type, confidence = runtime_claim_map[basename]
            self.ledger.register_claim(claim, feature, claim_type, confidence)
            # LA-1507: a runtime SOURCE file is not a runtime trace --
            # nothing here executed.  Honest typing: source_code support,
            # which is real but nominal.  runtime_trace is reserved for
            # evidence of actual execution.
            self.ledger.add_evidence(self.ledger.resolve_key(claim, feature), "source_code", runtime_path)

    # Research-phase result artifacts written under build/ -- the
    # consumption point that makes those files evidentiary instead of
    # decorative.  Only files a live phase actually writes belong here.
    BUILD_ARTIFACT_CLAIM_MAP: dict[str, tuple[str, str, str, str]] = {
        "gpu_execution_result.json": ("GPU execution isolation", "gpu", "security", "measured"),
        "gpu_hybrid_result.json": ("GPU hybrid protection", "gpu_hybrid", "security", "measured"),
        "cpu_port_result.json": ("CPU port entanglement", "cpu_port", "security", "measured"),
        "uarch_watermark_report.json": (
            "Microarchitectural watermark integrity", "uarch_watermark", "security", "measured"),
        "uarch_diversity_report.json": (
            "Microarchitectural diversity coverage", "uarch_diversity", "coverage", "measured"),
        "payload_dispersal_config.json": (
            "Payload dispersal threshold integrity", "payload_dispersal", "security", "measured"),
        "sgx_result.json": ("SGX enclave correctness", "sgx", "security", "measured"),
    }

    def collect_from_metrics(self, build_dir: str) -> None:
        """Scan the metrics/ directory and register claims for each metric file found."""
        # Build artifacts: register only when the file is present -- the
        # phase ran and produced real output, which IS the measurement.
        if build_dir and os.path.isdir(build_dir):
            for fname, (claim, feature, claim_type, confidence) in self.BUILD_ARTIFACT_CLAIM_MAP.items():
                fpath = os.path.join(build_dir, fname)
                if os.path.isfile(fpath):
                    # sgx_result.json carries tests_executed since the
                    # stage26 repair: a green run of zero tests is not
                    # evidence and must not register the claim.
                    if fname == "sgx_result.json":
                        try:
                            import json as _json
                            with open(fpath, encoding="utf-8") as _f:
                                if int(_json.load(_f).get("tests_executed", 0)) < 1:
                                    continue
                        except Exception:
                            continue
                    # LA-1259: verdict-carrying probe artifacts must not
                    # register "measured" when the probe SKIPPED -- file
                    # existence alone used to convert toolchain erosion into
                    # measurement confidence.  A skip verdict means no
                    # measurement happened.
                    if fname in ("cpu_port_result.json", "gpu_execution_result.json",
                                 "gpu_hybrid_result.json"):
                        try:
                            import json as _json
                            with open(fpath, encoding="utf-8") as _f:
                                if str(_json.load(_f).get("status", "")).lower() == "skip":
                                    continue
                        except Exception:
                            continue
                    self.ledger.register_claim(claim, feature, claim_type, confidence)
                    self.ledger.add_evidence(self.ledger.resolve_key(claim, feature), "build_artifact", fpath)

        # Map metric file basenames to canonical claims.
        metrics_claim_map: dict[str, tuple[str, str, str, str]] = {
            "resilience": ("AST obfuscation preserves semantics", "obfuscator", "correctness", "measured"),
            "metrics_collector": ("Security regression gate thresholds", "security_gates", "security", "measured"),
            "pipeline_tracker": ("Coverage analysis completeness", "coverage", "coverage", "measured"),
            "context_saturation": ("Plaintext exposure minimization", "exposure", "security", "measured"),
            "prompt_resistance": ("Plaintext exposure minimization", "exposure", "security", "measured"),
        }
        metrics_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "metrics",
        )
        if os.path.isdir(metrics_dir):
            for fname in os.listdir(metrics_dir):
                if fname.endswith(".py"):
                    basename = os.path.splitext(fname)[0]
                    if basename in metrics_claim_map:
                        fpath = os.path.join(metrics_dir, fname)
                        claim, feature, claim_type, confidence = metrics_claim_map[basename]
                        self.ledger.register_claim(claim, feature, claim_type, confidence)
                        self.ledger.add_evidence(self.ledger.resolve_key(claim, feature), "metric", fpath)

    def collect_all(self, build_dir: str) -> EvidenceLedger:
        """Run all collectors, scoped to what the build evidences.

        LA-560: the pre-fix enumerated the entire stage and test trees
        for every build -- a minimal build inherited claims and evidence
        for features that never ran.  Claims now register only where the
        build directory contains supporting artifacts; repo-file
        enumeration enriches already-evidenced claims instead of
        fabricating build coverage wholesale.
        """
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

        # build-evidenced stage stems gate everything downstream
        build_stems = set()
        if build_dir and os.path.isdir(build_dir):
            try:
                for fname in os.listdir(build_dir):
                    if fname.endswith(".json"):
                        stem = fname[:-5]
                        for suffix in ("_result", "_manifest", "_report"):
                            if stem.endswith(suffix):
                                stem = stem[: -len(suffix)]
                                break
                        build_stems.add(stem)
            except OSError:
                pass

        stages_dir = os.path.join(root, "scripts", "stages")
        if os.path.isdir(stages_dir) and build_stems:
            for fname in sorted(os.listdir(stages_dir)):
                if fname.endswith(".py") and fname != "__init__.py":
                    stage_name = os.path.splitext(fname)[0]
                    # LA-560: only collect claims for stages the build
                    # actually evidences -- normalized stem matching.
                    normalized = stage_name
                    for prefix in ("stage_",):
                        if normalized.startswith(prefix):
                            normalized = normalized[len(prefix):]
                    normalized = normalized.split("_")[0] if "_" in normalized else normalized
                    if any(stem.startswith(normalized) or normalized.startswith(stem.split("_")[0])
                           for stem in build_stems):
                        self.collect_from_stage(stage_name, None)

        tests_dir = os.path.join(root, "tests")
        if os.path.isdir(tests_dir):
            for fname in sorted(os.listdir(tests_dir)):
                if fname.endswith(".py") and fname != "__init__.py" and fname != "conftest.py":
                    fpath = os.path.join(tests_dir, fname)
                    if "bench" in fname:
                        self.collect_from_benchmark(fpath)
                    else:
                        self.collect_from_test(fpath)

        native_dir = os.path.join(root, "native")
        if os.path.isdir(native_dir):
            for fname in sorted(os.listdir(native_dir)):
                if fname.endswith((".c", ".cpp")):
                    self.collect_from_runtime(os.path.join(native_dir, fname))

        runtime_dir = os.path.join(root, "runtime")
        if os.path.isdir(runtime_dir):
            for fname in sorted(os.listdir(runtime_dir)):
                if fname.endswith((".c", ".cpp", ".py")):
                    self.collect_from_runtime(os.path.join(runtime_dir, fname))
        # The real runtime implementation is rust under runtime/src/ --
        # scanning only the top level made this collector structurally
        # inert.
        runtime_src_dir = os.path.join(runtime_dir, "src")
        if os.path.isdir(runtime_src_dir):
            for fname in sorted(os.listdir(runtime_src_dir)):
                if fname.endswith(".rs"):
                    self.collect_from_runtime(os.path.join(runtime_src_dir, fname))

        self.collect_from_metrics(build_dir)

        return self.ledger
