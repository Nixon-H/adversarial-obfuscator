"""
stage_artifacts.py

Purpose:
Generates research artifacts from all build outputs — collects coverage
maps, benchmark data, metrics, and knowledge graphs, then bundles them
into a reproducibility package (tar.gz) with a manifest.

Architectural Role:
Final output phase — produces the reproducible artifact bundle.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, time, ..common, ..artifacts.*

Security Relevance:
Reproducibility artifacts enable independent verification of all
protection claims and build outputs.
"""

from __future__ import annotations

import json
import os
import time  # noqa: F401 (this line binds a name used by an embedded template)

from ..common import log, BUILD_DIR
from ..artifacts.builder import ArtifactBuilder
from ..artifacts.bundler import ReproducibilityBundle


def stage_artifacts(args, all_metrics: dict | None = None) -> dict:
    """
    Generate research artifacts and reproducibility bundle from build outputs.

    Args:
        args: argparse.Namespace
        all_metrics: optional pre-collected metrics dict

    Returns:
        manifest dict with artifact summary
    """
    log("ARTIFACTS", "Starting research artifact generation...")

    output_dir = getattr(args, "artifacts_output", os.path.join(BUILD_DIR, "artifacts"))
    os.makedirs(output_dir, exist_ok=True)

    builder = ArtifactBuilder(BUILD_DIR, output_dir)

    artifacts = builder.collect_artifacts()
    log("ARTIFACTS", f"Collected {artifacts.get('file_count', 0)} build artifacts")

    coverage_map = artifacts.get("coverage_map", {"functions": {}, "per_protection_stats": {}, "summary": {"total_functions": 0}})

    benchmark_data = {}
    bench_paths = [
        os.path.join(BUILD_DIR, "benchmark_report.json"),
        os.path.join(BUILD_DIR, "benchmark", "results.json"),
    ]
    for bp in bench_paths:
        if os.path.isfile(bp):
            try:
                with open(bp, encoding='utf-8') as f:
                    benchmark_data = json.load(f)
                log("ARTIFACTS", f"Loaded benchmark data from {bp}")
                break
            except Exception as _bench_exc:
                # Line audit LA-292: corrupt evidence used to be swallowed
                # silently, indistinguishable from never-collected
                # evidence.  Corruption is worse than absence and must be
                # visible in both the log and the artifact evidence.
                log("ERROR", f"Benchmark evidence file corrupt: {bp}: {_bench_exc}")
                benchmark_data = {"corrupt": True, "path": bp,
                                  "error": str(_bench_exc)}
                break

    metrics = all_metrics or {}
    if not metrics:
        metrics_paths = [
            os.path.join(BUILD_DIR, "metrics_report.json"),
            os.path.join(BUILD_DIR, "metrics", "final.json"),
        ]
        for mp in metrics_paths:
            if os.path.isfile(mp):
                try:
                    with open(mp, encoding='utf-8') as f:
                        metrics = json.load(f)
                    log("ARTIFACTS", f"Loaded metrics from {mp}")
                    break
                except Exception as _met_exc:
                    # LA-292: corruption must be visible, not erased.
                    log("ERROR", f"Metrics evidence file corrupt: {mp}: {_met_exc}")
                    metrics = {"corrupt": True, "path": mp,
                               "error": str(_met_exc)}
                    break

    # Line audit LA-291: the module list used to name every protection
    # unconditionally regardless of whether its stage ran in this build.
    # Activation is now derived from the build configuration where a
    # feature flag exists, and every entry carries an explicit "enabled"
    # field so the artifact cannot claim coverage the build did not
    # exercise.  Entries whose features have no discernible flag are
    # marked unknown rather than asserted.
    def _flag(*names):
        for n in names:
            v = getattr(args, n, None)
            if v is not None:
                return bool(v)
        return None  # no discernible flag -- honestly unknown

    modules_list = [
        {"name": "ast_obfuscation", "label": "AST Obfuscation", "category": "obfuscation",
         "enabled": _flag("obfuscate", "ast_obfuscation")},
        {"name": "ir_compilation", "label": "IR Compilation", "category": "analysis",
         "enabled": _flag("ir_compile", "ir")},
        {"name": "llvm_codegen", "label": "LLVM Codegen", "category": "analysis",
         "enabled": _flag("llvm", "llvm_codegen")},
        {"name": "encryption", "label": "Binary Encryption", "category": "obfuscation",
         "enabled": _flag("encrypt", "encryption")},
        {"name": "vm_compile", "label": "VM Compilation", "category": "obfuscation",
         "enabled": _flag("vm", "vm_compile", "vm_dispatch")},
        {"name": "rop_compile", "label": "ROP Compilation", "category": "obfuscation",
         "enabled": _flag("rop", "rop_compile")},
        {"name": "fragment_reassembly", "label": "Fragment Reassembly", "category": "obfuscation",
         "enabled": _flag("fragment", "fragmentation")},
        {"name": "provenance_poison", "label": "Provenance Poisoning", "category": "attack",
         "enabled": _flag("provenance_poison")},
        {"name": "adversarial_injection", "label": "Adversarial Injection", "category": "attack",
         "enabled": _flag("adversarial_injection")},
        {"name": "proof_generation", "label": "Proof Generation", "category": "proof",
         "enabled": _flag("proof", "proof_generation")},
        {"name": "metrics_collection", "label": "Metrics Collection", "category": "metric",
         "enabled": _flag("metrics")},
        {"name": "benchmark_evaluation", "label": "Benchmark Evaluation", "category": "metric",
         "enabled": _flag("benchmark")},
        {"name": "red_team", "label": "Red Team Attack", "category": "attack",
         "enabled": _flag("redteam", "red_team")},
        {"name": "coverage_analysis", "label": "Coverage Analysis", "category": "metric",
         "enabled": _flag("coverage", "coverage_map")},
    ]

    knowledge_graph = _build_knowledge_graph(args, BUILD_DIR)

    builder.generate_all(
        modules_list=modules_list,
        coverage_map=coverage_map,
        benchmark_data=benchmark_data,
        metrics=metrics,
        knowledge_graph=knowledge_graph,
    )

    bundle_dir = os.path.join(output_dir, "bundle")
    bundle = ReproducibilityBundle(bundle_dir)

    for entry in sorted(os.listdir(output_dir)):
        epath = os.path.join(output_dir, entry)
        if os.path.isfile(epath):
            bundle.add_file(epath, entry)
        elif os.path.isdir(epath) and entry != "bundle":
            for root, _dirs, files in os.walk(epath):
                for fn in files:
                    fpath = os.path.join(root, fn)
                    rel = os.path.relpath(fpath, output_dir)
                    bundle.add_file(fpath, rel)

    bundle.add_metrics(metrics)
    bundle.generate_manifest()

    bundle_path = os.path.join(output_dir, "reproducibility_package.tar.gz")
    bundle.bundle(bundle_path)

    manifest = bundle.generate_manifest()
    manifest_path = os.path.join(output_dir, "manifest.json")
    with open(manifest_path, "w", encoding='utf-8') as f:
        json.dump(manifest, f, indent=2)

    log("ARTIFACTS", f"All artifacts generated → {output_dir}")
    log("ARTIFACTS", f"Manifest → {manifest_path}")
    log("ARTIFACTS", f"Bundle → {bundle_path}")
    log("ARTIFACTS", f"Files generated: {manifest.get('file_count', 0)}")

    print()
    print("=" * 60)
    print("  RESEARCH ARTIFACT GENERATOR — COMPLETE")
    print("=" * 60)
    print(f"  Output:      {output_dir}")
    print(f"  Files:       {manifest.get('file_count', 0)}")
    print(f"  Bundle:      {bundle_path}")
    print(f"  Bundle size: {manifest.get('total_size_bytes', 0)} bytes")
    print("=" * 60)
    print()

    return manifest


def _build_knowledge_graph(args, build_dir: str) -> dict:
    # LA-291: this graph is a static threat-model taxonomy -- a fixed
    # enumeration of attack classes, target classes, and mitigation
    # classes the tool reasons about.  It is NOT derived from what this
    # build did or resisted, and the labeling must say so.
    attack_vectors = []
    targets = []
    mitigations = []
    attack_target_map: dict[str, list[int]] = {}
    mitigation_map: dict[str, list[int]] = {}

    attack_vectors_raw = [
        ("Static Analysis", "medium"),
        ("Dynamic Analysis", "high"),
        ("Symbolic Execution", "high"),
        ("LLM Deobfuscation", "medium"),
        ("Side-Channel", "medium"),
        ("Differential Analysis", "high"),
        ("Fault Injection", "low"),
    ]

    targets_raw = [
        "Control Flow",
        "Data Flow",
        "String Constants",
        "Function Names",
        "Encryption Keys",
        "VM Opcodes",
        "Fragment Layout",
    ]

    mitigations_raw = [
        "CFG Flattening",
        "MBA Substitutions",
        "Opaque Predicates",
        "String Fragmentation",
        "Provenance Poisoning",
        "VM Compilation",
        "Fragment Reassembly",
        "Proof Carrying Code",
    ]

    for i, (aname, sev) in enumerate(attack_vectors_raw):
        attack_vectors.append({"name": aname, "severity": sev})
        attack_target_map[str(i)] = [0, 1, 2, 3]
        mitigation_map[str(i)] = [i % len(mitigations_raw)]

    for j, tname in enumerate(targets_raw):
        targets.append({"name": tname})

    for k, mname in enumerate(mitigations_raw):
        mitigations.append({"name": mname})

    # Missing reports stay missing: substituting 0.2/0.8 defaults fabricated
    # a before/after improvement out of thin air (audit round 2).
    before_metrics = _load_json_if_exists(os.path.join(build_dir, "metrics_report.json"), {})
    after_metrics = _load_json_if_exists(os.path.join(build_dir, "benchmark_report.json"), {})

    return {
        # LA-291: static threat-model taxonomy, not build-derived
        # measurement -- consumers must not read this as what the build
        # did or resisted.
        "taxonomy_only": True,
        "attack_vectors": attack_vectors,
        "targets": targets,
        "mitigations": mitigations,
        "attack_target_map": attack_target_map,
        "mitigation_map": mitigation_map,
        "before_metrics": before_metrics,
        "after_metrics": after_metrics,
        "threats": [
            {"name": "Reverse Engineering", "severity": "high", "mitigation": "CFG Flattening, MBA", "status": "declared"},
            {"name": "Decompilation", "severity": "high", "mitigation": "VM Compilation", "status": "declared"},
            {"name": "String Analysis", "severity": "medium", "mitigation": "String Fragmentation", "status": "declared"},
            {"name": "Symbolic Execution", "severity": "critical", "mitigation": "Opaque Predicates", "status": "declared"},
            {"name": "LLM-Assisted Analysis", "severity": "medium", "mitigation": "Provenance Poisoning, Reasoning Traps", "status": "declared"},
        ],
    }


def _load_json_if_exists(path: str, default: dict) -> dict:
    if os.path.isfile(path):
        try:
            with open(path, encoding='utf-8') as f:
                return json.load(f)
        except Exception as _load_exc:
            # LA-292: corruption must be visible, never indistinguishable
            # from absence.
            log("ERROR", f"Evidence file corrupt: {path}: {_load_exc}")
            return {"corrupt": True, "path": path, "error": str(_load_exc)}
    return default
