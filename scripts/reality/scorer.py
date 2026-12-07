"""
reality/scorer.py — Reality Score computation engine (F167)

Purpose:
    Evaluates each feature from the FEATURE_REGISTRY across four dimensions:
    implementation existence, CLI/phase reachability, runtime execution evidence,
    and attack-impact data. Produces a weighted per-feature reality score.

Architectural Role:
    Core scoring module consumed by the reality __init__.py aggregation layer.
    Reads pipeline artefacts from the build directory (manifest, metrics,
    red-team reports, benchmark data, security-gate results).

Security Relevance:
    Prevents "security theatre" by ensuring every claimed protection has
    verifiable artefacts (source, phase file, test, benchmark, runtime trace,
    attack result) backing it up.
"""

from __future__ import annotations

import ast
import json
import os
import re
import sys
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, _ROOT)

from scripts.common import BUILD_DIR


@dataclass
class FeatureReality:
    """Per-feature reality breakdown across four scoring dimensions.

    Attributes:
        feature_name: Human-readable feature identifier.
        implemented_score: Weighted evidence that source/phases/tests/benchmarks exist.
        reachability_score: Evidence that the feature is wired into build.py CLI.
        runtime_execution_score: Evidence the feature executes at runtime (manifest + tests).
        attack_impact_score: Evidence from red-team, metrics, and security gates.
        reality_score: Composite weighted average (25 % each dimension).
        evidence_count: Number of distinct evidence categories present.
        missing_evidence: List of missing evidence labels for diagnostics.
    """
    feature_name: str
    implemented_score: float = 0.0
    reachability_score: float = 0.0
    runtime_execution_score: float = 0.0
    attack_impact_score: float = 0.0
    reality_score: float = 0.0
    evidence_count: int = 0
    missing_evidence: List[str] = field(default_factory=list)


@dataclass
class RealityReport:
    """Aggregate report across all registered features.

    Attributes:
        overall_reality_score: Mean of all per-feature reality scores.
        feature_scores: Mapping from feature name to FeatureReality.
        grade: Letter grade derived from the overall score.
        critical_gaps: Features with reality_score < 25 (urgent attention).
        timestamp: ISO-8601 generation timestamp.
    """

    overall_reality_score: float = 0.0
    feature_scores: Dict[str, FeatureReality] = field(default_factory=dict)
    grade: str = "F"
    critical_gaps: List[str] = field(default_factory=list)
    timestamp: str = ""


def score_to_grade(score: float) -> str:
    """Map a numeric score to a letter grade (A–F)."""
    if score >= 90:
        return "A"
    if score >= 75:
        return "B"
    if score >= 50:
        return "C"
    if score >= 25:
        return "D"
    return "F"


# ------------------------------------------------------------------ #
# Registry of every known protection feature. Each entry carries the
# feature name, optional module/class path, CLI flag, and pipeline phase.
# Used as the ground-truth list for reality scoring.
# ------------------------------------------------------------------ #
FEATURE_REGISTRY: List[Dict[str, Any]] = [
    {"name": "CFG Flattening", "module": "obfuscator.core", "class": None, "cli_flag": "--no-cfg-flatten", "phase": "stage01_obfuscate"},
    {"name": "Opaque Predicates", "module": "obfuscator.core", "class": None, "cli_flag": "--no-opaque-predicates", "phase": "stage01_obfuscate"},
    {"name": "MBA Substitutions", "module": "obfuscator.core", "class": None, "cli_flag": "--no-mba-subs", "phase": "stage01_obfuscate"},
    {"name": "Bogus Exceptions", "module": "obfuscator.core", "class": None, "cli_flag": "--no-bogus-exceptions", "phase": "stage01_obfuscate"},
    {"name": "String Fragmentation", "module": "obfuscator.core", "class": None, "cli_flag": "--no-fragment-strings", "phase": "stage01_obfuscate"},
    {"name": "SMT Validation", "module": "scripts.validation.smt_validator", "class": "SMTValidator", "cli_flag": "--validate", "phase": None},
    {"name": "Adversarial Injection", "module": None, "class": None, "cli_flag": "--exclude rea.adversarial", "phase": "stage09_adversarial"},
    {"name": "Adversarial Loop", "module": None, "class": None, "cli_flag": "--research adversarial-loop", "phase": "stage09_adversarial"},
    {"name": "ROP Compilation", "module": "scripts.rop.rop_compiler", "class": "RopCompiler", "cli_flag": "--research rop", "phase": "stage08_rop"},
    {"name": "CFG Mutation", "module": None, "class": None, "cli_flag": "--research cfg-mutation", "phase": "stage11_cfg_mutation"},
    {"name": "Class Dispatch", "module": None, "class": None, "cli_flag": "--research class-dispatch", "phase": "stage_class_dispatch"},
    {"name": "Rolling Keys", "module": None, "class": None, "cli_flag": "--research rolling-keys", "phase": "stage_rolling_keys"},
    {"name": "SSA Mutation", "module": None, "class": None, "cli_flag": "--research ssa-mutation", "phase": "stage13_ssa_mutation"},
    {"name": "State ISA", "module": None, "class": None, "cli_flag": "--research state-isa", "phase": "stage_state_isa"},
    {"name": "Per-Exec Recompile", "module": None, "class": None, "cli_flag": "--research per-exec-recompile", "phase": "stage14_per_exec_recompile"},
    {"name": "Self-Healing", "module": None, "class": None, "cli_flag": "--research self-healing", "phase": "stage15_self_healing"},
    {"name": "Code Genome", "module": None, "class": None, "cli_flag": "--research code-genome", "phase": "stage16_code_genome"},
    {"name": "Structure Randomization", "module": None, "class": None, "cli_flag": "--transforms struct", "phase": "stage17_struct_random"},
    {"name": "History-Bound Decryption", "module": None, "class": None, "cli_flag": "--research history-bound-decryption", "phase": "stage12_history_bound"},
    {"name": "HPC Integration", "module": None, "class": None, "cli_flag": "--research hpc", "phase": "stage18_hpc"},
    {"name": "HPC Key Derivation", "module": None, "class": None, "cli_flag": "--research hpc-key", "phase": "stage19_hpc_key"},
    {"name": "Emulator Detection", "module": None, "class": None, "cli_flag": None, "phase": None},
    {"name": "Hardware Entropy", "module": None, "class": None, "cli_flag": None, "phase": None},
    {"name": "Cache-Bound Execution", "module": None, "class": None, "cli_flag": None, "phase": None},
    {"name": "Branch Entanglement", "module": None, "class": None, "cli_flag": None, "phase": None},
    {"name": "Multi-Core Entanglement", "module": None, "class": None, "cli_flag": None, "phase": None},
    {"name": "TEE Partition", "module": None, "class": None, "cli_flag": "--research tee", "phase": "stage25_tee"},
    {"name": "SGX Enclave", "module": None, "class": None, "cli_flag": "--research sgx", "phase": "stage26_sgx"},
    {"name": "CPU Port", "module": None, "class": None, "cli_flag": "--research cpu-port", "phase": "stage27_cpu_port"},
    {"name": "GPU Hybrid", "module": None, "class": None, "cli_flag": "--research gpu-hybrid", "phase": "stage28_gpu_hybrid"},
    {"name": "Micro-Fragment", "module": "scripts.fragment.micro_fragment", "class": "MicroFragmentExecutor", "cli_flag": "--research micro-fragment", "phase": "stage30_micro_fragment"},
    {"name": "Poly-Engine", "module": "scripts.environment.poly_engine", "class": "EnvironmentalPolyEngine", "cli_flag": "--research poly-engine", "phase": "stage31_poly_engine"},
    {"name": "Temporal Keys", "module": "scripts.binding.temporal_key", "class": "TemporalKeyChain", "cli_flag": "--research temporal-keys", "phase": "stage32_temporal_keys"},
    {"name": "Payload Dispersal", "module": "scripts.payload.dispersal", "class": "PayloadDisperser", "cli_flag": "--research payload-dispersal", "phase": "stage33_payload_dispersal"},
    {"name": "FHE-VM", "module": None, "class": None, "cli_flag": "--research fhe-vm", "phase": "stage_fhe_vm"},
    {"name": "IO Research", "module": None, "class": None, "cli_flag": "--research io-research", "phase": "stage_io_research"},
    {"name": "Kernel Assist", "module": None, "class": None, "cli_flag": "--research kernel-assist", "phase": "stage_kernel_assist"},
    {"name": "ZK State", "module": None, "class": None, "cli_flag": "--research zk-state", "phase": "stage_zk_state"},
    {"name": "Proof Coverage", "module": None, "class": None, "cli_flag": "--verify proof-coverage", "phase": "stage_proof_coverage"},
    {"name": "Semantic Leakage", "module": "scripts.stages.stage_leakage", "class": None, "cli_flag": "--verify semantic-leakage", "phase": "stage_leakage"},
    {"name": "Plaintext Exposure", "module": "scripts.exposure.tracker", "class": "ExposureTracker", "cli_flag": "--verify plaintext-exposure", "phase": "stage_exposure"},
    {"name": "Coverage Map", "module": "scripts.coverage.coverage_map", "class": None, "cli_flag": "--verify coverage-map", "phase": "stage_coverage"},
    {"name": "Security Gates", "module": "scripts.security_regression", "class": "RegressionChecker", "cli_flag": "--verify security-gates", "phase": "stage_security_gates"},
    {"name": "Knowledge Graph", "module": "scripts.knowledge_graph", "class": None, "cli_flag": "--verify knowledge-graph", "phase": "stage_knowledge_graph"},
    {"name": "Synthesis Engine", "module": "scripts.synthesis", "class": "SynthesisEngine", "cli_flag": "--research synthesis", "phase": "stage_synthesis"},
    {"name": "Attack Replay", "module": "scripts.attack_replay.replay", "class": "AttackReplay", "cli_flag": "--verify capture-attacks", "phase": "stage_attack_replay"},
    {"name": "Artifact Generator", "module": None, "class": None, "cli_flag": "--verify generate-artifacts", "phase": "stage_artifacts"},
    {"name": "Red Team Pipeline", "module": None, "class": None, "cli_flag": "--exclude rea.red-team", "phase": "stage_redteam"},
]


def _check_source_exists(module_path: str, class_name: Optional[str] = None) -> bool:
    """Return True if the module file (or its __init__.py) exists on disk.

    Optionally checks that a given class name appears inside the file.
    """
    if module_path is None:
        return False
    file_path = os.path.join(_ROOT, *module_path.split(".")) + ".py"
    if not os.path.isfile(file_path):
        file_path = os.path.join(_ROOT, *module_path.split("."), "__init__.py")
        if not os.path.isfile(file_path):
            return False
    if class_name is None:
        return True
    # LA-798: the pre-fix substring-matched "class X"/"def X" in raw
    # text -- comments, docstrings, and string literals mentioning the
    # name counted as implementation evidence.  Definition existence is
    # now AST-verified: only a real class/function/def node counts.
    try:
        with open(file_path, encoding="utf-8") as f:
            content = f.read()
        tree = ast.parse(content)
    except (OSError, SyntaxError):
        return False
    for node in ast.walk(tree):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if node.name == class_name:
                return True
    return False


def _literal_catalogs(build_py_source: str) -> Dict[str, Dict[str, Any]]:
    """Extract literal CLI catalogs from build.py without importing it."""
    try:
        tree = ast.parse(build_py_source)
    except SyntaxError:
        return {}
    catalogs: Dict[str, Dict[str, Any]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        for target in node.targets:
            # LA-795: the whitelist omitted _VERIFY_CATALOG/_VERIFY_PARAMS,
            # so every `--verify` namespaced control resolved against an
            # empty catalog and no verify feature could ever score as
            # wired -- the extraction must cover the catalogs resolution
            # reads.
            if not isinstance(target, ast.Name) or not target.id.startswith(("_AUDIT", "_RESEARCH", "_REA", "_VERIFY")):
                continue
            try:
                value = ast.literal_eval(node.value)
            except (ValueError, TypeError, SyntaxError):
                continue
            if isinstance(value, dict):
                catalogs[target.id] = value
            elif isinstance(value, (tuple, list, set)):
                catalogs[target.id] = {item: item for item in value}
    return catalogs


def _check_cli_flag_exists(feature: Dict[str, Any], build_py_source: str) -> bool:
    """Return True when the exact live CLI control resolves in build.py.

    A substring search is not evidence: ``--cfg-flatten`` is a substring-shaped
    neighbour of the real ``--no-cfg-flatten``, and retired flag names still
    occur in prose.  Namespaced controls are resolved against the same literal
    catalogs argparse applies.
    """
    flag = feature.get("cli_flag", "")
    if not flag:
        return False
    parts = flag.split()
    catalogs = _literal_catalogs(build_py_source)
    if len(parts) == 2:
        namespace, item = parts
        if namespace == "--verify":
            key = item.split("=", 1)[0]
            catalog = "_VERIFY_PARAMS" if "=" in item else "_VERIFY_CATALOG"
            return key in catalogs.get(catalog, {})
        if namespace == "--research":
            key = item.split("=", 1)[0]
            catalog = "_RESEARCH_PARAMS" if "=" in item else "_RESEARCH_CATALOG"
            return key in catalogs.get(catalog, {})
        if namespace == "--transforms":
            return item in {"data", "function-intent", "speculation", "struct"}
        if namespace == "--exclude" and item.startswith("rea."):
            return item[4:] in catalogs.get("_REA_FAMILIES", {})
        if namespace == "--package":
            return item in {"all", "everything", "pytoc", "pyinstaller"} or item.startswith(
                ("pytoc-out=", "python-dll=", "rust-exe=", "cross="))
    pattern = r"add_argument\(\s*[\"']" + re.escape(flag) + r"[\"']"
    return re.search(pattern, build_py_source) is not None


def _cli_destination(flag: str, build_py_source: str) -> str:
    """Map a live CLI control to the argparse destination build.py reads."""
    parts = flag.split()
    catalogs = _literal_catalogs(build_py_source)
    if len(parts) == 2:
        namespace, item = parts
        if namespace == "--verify":
            key = item.split("=", 1)[0].replace("_", "-")
            if "=" in item:
                return key.replace("-", "_")
            return str(catalogs.get("_VERIFY_CATALOG", {}).get(key, ""))
        if namespace == "--research":
            key = item.split("=", 1)[0].replace("_", "-")
            if "=" in item:
                return key.replace("-", "_")
            return str(catalogs.get("_RESEARCH_CATALOG", {}).get(key, ""))
        if namespace == "--transforms":
            return {
                "data": "data_obfuscation",
                "function-intent": "function_intent",
                "speculation": "speculation_obfuscation",
                "struct": "struct_randomization",
            }.get(item, "")
        if namespace == "--exclude" and item.startswith("rea."):
            return {
                "adversarial": "adversarial_injection",
                "red-team": "red_team",
                "poison": "provenance_poison",
                "decoy": "decoy_apis",
                "attention": "attention_poison",
                "traps": "reasoning_traps",
                "prompt": "prompt_resistance",
                "multi-agent": "multi_agent_deception",
            }.get(item[4:], "")
    bare = flag.lstrip("-").replace("-", "_")
    if bare.startswith("no_") and bare[3:] in {
        "cfg_flatten", "opaque_predicates", "bogus_exceptions",
        "mba_subs", "fragment_strings", "unicode_ids",
    }:
        return bare[3:]
    return bare


def _check_cli_wired(feature: Dict[str, Any], build_py_source: str) -> bool:
    """Return True if the CLI destination (opts.xxx) is referenced in build.py."""
    flag = feature.get("cli_flag", "")
    if not flag:
        stage_name = feature.get("phase", "")
        return stage_name in build_py_source if stage_name else False
    flag_var = _cli_destination(flag, build_py_source)
    return bool(flag_var) and f"opts.{flag_var}" in build_py_source


def _check_stage_exists(feature: Dict[str, Any]) -> bool:
    """Return True if the feature's pipeline phase file exists on disk."""
    stage_name = feature.get("phase", "")
    if not stage_name:
        return False
    stage_file = os.path.join(_ROOT, "scripts", "stages", f"{stage_name}.py")
    return os.path.isfile(stage_file)


def _load_manifest(build_dir: str = BUILD_DIR) -> Dict[str, Any]:
    """Load the build manifest JSON from build_dir."""
    manifest_path = os.path.join(build_dir, "manifest.json")
    if os.path.isfile(manifest_path):
        try:
            with open(manifest_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _load_metrics_report(build_dir: str = BUILD_DIR) -> Dict[str, Any]:
    """Load the metrics report JSON from build_dir."""
    metrics_path = os.path.join(build_dir, "metrics_report.json")
    if os.path.isfile(metrics_path):
        try:
            with open(metrics_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _load_redteam_report(build_dir: str = BUILD_DIR) -> Dict[str, Any]:
    """Load the red-team attack report JSON from build_dir/redteam/."""
    rt_path = os.path.join(build_dir, "redteam", "attack_report.json")
    if os.path.isfile(rt_path):
        try:
            with open(rt_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _load_benchmark_report(build_dir: str = BUILD_DIR) -> Dict[str, Any]:
    """Load the benchmark report JSON from build_dir."""
    bm_path = os.path.join(build_dir, "benchmark_report.json")
    if os.path.isfile(bm_path):
        try:
            with open(bm_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _load_security_gate_report(build_dir: str = BUILD_DIR) -> Dict[str, Any]:
    """Load the security-gate report JSON from build_dir."""
    sg_path = os.path.join(build_dir, "security_gate_report.json")
    if os.path.isfile(sg_path):
        try:
            with open(sg_path) as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return {}
    return {}


def _file_references_feature(fpath: str, feature_name: str) -> bool:
    """True when a Python file contains real function/class definitions
    whose bodies reference the feature name -- not mere filename
    similarity or textual mention in comments/strings (LA-798)."""
    try:
        with open(fpath, encoding="utf-8", errors="replace") as fh:
            tree = ast.parse(fh.read())
    except (OSError, SyntaxError):
        return False
    slug = feature_name.lower().replace(" ", "_").replace("-", "_").replace("/", "_")
    squashed = slug.replace("_", "")
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            # the definition's own name referencing the feature is
            # structural evidence (test_feature_x, FeatureXBench)
            node_name = node.name.lower().replace("_", "")
            if squashed and squashed in node_name:
                return True
            # body references: any attribute/name/constant in the
            # definition body mentioning the feature slug
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and squashed and squashed in sub.id.lower().replace("_", ""):
                    return True
                if isinstance(sub, ast.Attribute) and squashed and squashed in sub.attr.lower().replace("_", ""):
                    return True
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str) and slug in sub.value.lower():
                    return True
    return False


def _check_test_exists(feature_name: str) -> bool:
    """True when a filename-matched test file genuinely exercises the
    feature -- LA-798: filename similarity alone is no evidence."""
    test_name = feature_name.lower().replace(" ", "_").replace("-", "_").replace("/", "_")
    test_dir = os.path.join(_ROOT, "tests")
    if not os.path.isdir(test_dir):
        return False
    for fname in os.listdir(test_dir):
        if fname.endswith(".py") and fname != "__init__.py":
            if test_name in fname.lower().replace("test_", "").replace("_test", ""):
                if _file_references_feature(os.path.join(test_dir, fname), feature_name):
                    return True
    return False


def _check_benchmark_exists(feature_name: str) -> bool:
    """True when a filename-matched benchmark file genuinely exercises
    the feature -- LA-798: filename similarity alone is no evidence."""
    bench_name = feature_name.lower().replace(" ", "_").replace("-", "_").replace("/", "_")
    test_dir = os.path.join(_ROOT, "tests")
    if not os.path.isdir(test_dir):
        return False
    for fname in os.listdir(test_dir):
        if fname.startswith("bench_") and fname.endswith(".py"):
            if bench_name in fname.lower():
                if _file_references_feature(os.path.join(test_dir, fname), feature_name):
                    return True
    return False


def compute_feature_reality(feature: Dict[str, Any], pipeline_state: Dict[str, Any]) -> FeatureReality:
    """Compute the four-dimensional reality score for a single feature.

    Scoring breakdown:
        - implementation (30 % module, 30 % phase, 25 % test, 15 % benchmark)
        - reachability   (40 % CLI flag, 40 % CLI wired, 20 % phase)
        - runtime exec   (40 % manifest, 20 % phase, 20 % test, 20 % benchmark)
        - attack impact  (60 % red-team, 30 % metrics, 10 % security gates)
    The final reality_score weights each dimension at 25 %.
    """
    name = feature["name"]
    # Accumulate missing evidence labels and total evidence count.
    missing: List[str] = []
    evidence_count = 0

    build_py_source = pipeline_state.get("build_py_source", "")

    # ---- Implementation dimension (module, phase, test, benchmark) ---- #
    impl_score = 0.0
    mod_path = feature.get("module")
    class_name = feature.get("class")
    module_ok = _check_source_exists(mod_path, class_name) if mod_path else False
    stage_ok = _check_stage_exists(feature)
    test_ok = _check_test_exists(name)
    bench_ok = _check_benchmark_exists(name)

    if module_ok:
        impl_score += 30.0
        evidence_count += 1
    else:
        missing.append(f"module/{feature.get('module', 'N/A')}")
    if stage_ok:
        impl_score += 30.0
        evidence_count += 1
    else:
        missing.append("stage_file")
    if test_ok:
        impl_score += 25.0
        evidence_count += 1
    else:
        missing.append("tests")
    if bench_ok:
        impl_score += 15.0
        evidence_count += 1
    else:
        missing.append("benchmarks")
    impl_score = min(impl_score, 100.0)

    # ---- Reachability dimension (CLI flag, CLI wired, phase) ---- #
    reachability_score = 0.0
    cli_flag_exists = _check_cli_flag_exists(feature, build_py_source)
    cli_wired = _check_cli_wired(feature, build_py_source)
    if cli_flag_exists:
        reachability_score += 40.0
        evidence_count += 1
    else:
        missing.append("cli_flag")
    if cli_wired:
        reachability_score += 40.0
        evidence_count += 1
    else:
        missing.append("cli_wired")
    if stage_ok:
        reachability_score += 20.0
    reachability_score = min(reachability_score, 100.0)

    # ---- Runtime execution dimension (manifest, phase, test, bench) ---- #
    runtime_execution_score = 0.0
    manifest = pipeline_state.get("manifest", {})
    manifest_features = set()
    for entry in manifest.get("features", []):
        if isinstance(entry, dict):
            manifest_features.add(entry.get("name", ""))
        elif isinstance(entry, str):
            manifest_features.add(entry)
    feature_name_lower = name.lower()
    in_manifest = any(feature_name_lower in mf.lower() for mf in manifest_features) if manifest_features else False
    if in_manifest:
        runtime_execution_score += 100.0
        evidence_count += 1
    else:
        missing.append("manifest_entry")
    # LA-796: the pre-fix added 20 points each for stage/test/bench FILE
    # PRESENCE -- up to 60/100 "runtime execution" with zero execution
    # evidence anywhere.  Files existing is not the feature running;
    # presence already feeds the reachability dimension.  Runtime score
    # is now positive execution evidence or nothing.
    # LA-799: the benchmark report WAS loaded into pipeline_state but
    # never read -- benchmark execution evidence had no effect despite
    # being a documented input.  Feature-linked benchmark entries now
    # contribute execution evidence: a benchmark result naming this
    # feature with a completed/passed status is positive execution
    # evidence, partial credit alongside the manifest dimension.
    benchmark_report = pipeline_state.get("benchmark_report", {})
    benchmark_execution = False
    if isinstance(benchmark_report, dict) and benchmark_report:
        for key, value in benchmark_report.items():
            # result entries keyed by benchmark/feature name
            if feature_name_lower in str(key).lower():
                if isinstance(value, dict):
                    status = value.get("status", value.get("result", ""))
                    if status in ("completed", "passed", "ok", "success", True):
                        benchmark_execution = True
                        break
                    # numeric results are completed measurements
                    if any(isinstance(v, (int, float)) for v in value.values()):
                        benchmark_execution = True
                        break
                elif isinstance(value, (int, float)):
                    benchmark_execution = True
                    break
        # entries-list shape: [{"name": ..., "status": ...}]
        entries = benchmark_report.get("results", benchmark_report.get("benchmarks", []))
        if isinstance(entries, list):
            for entry in entries:
                if isinstance(entry, dict) and feature_name_lower in str(entry.get("name", "")).lower():
                    status = entry.get("status", entry.get("result", "completed"))
                    if status in ("completed", "passed", "ok", "success", True) or status == "":
                        benchmark_execution = True
                        break
    if benchmark_execution and not in_manifest:
        # benchmark execution is real but weaker than manifest evidence:
        # it shows the feature ran in a benchmark harness, not that the
        # production pipeline executed it.
        runtime_execution_score += 50.0
        evidence_count += 1
    elif benchmark_execution:
        # both channels agree -- full execution evidence
        evidence_count += 1
    runtime_execution_score = min(runtime_execution_score, 100.0)

    # ---- Attack-impact dimension (red-team, metrics, security gates) ---- #
    attack_impact_score = 0.0
    redteam = pipeline_state.get("redteam_report", {})
    metrics = pipeline_state.get("metrics_report", {})
    security_gates = pipeline_state.get("security_gate_report", {})

    rt_score = 0.0
    for attack_type in ["angr_result", "ghidra_result", "bninja_result", "llm_result", "symbolic_result"]:
        attack_data = redteam.get(attack_type, {})
        if not (attack_data and isinstance(attack_data, dict) and attack_data.get("status") in ("completed", "passed")):
            continue
        # LA-807: the symbolic lane can carry synthetic_self_test=True --
        # toy self-constraints, not binary-derived attack evidence.
        # Counting it inflates reality with a lane the redteam itself
        # declares synthetic.
        if attack_data.get("synthetic_self_test") is True:
            continue
        # LA-797: the pre-fix added these points to EVERY feature -- a
        # single unrelated completed attack inflated the entire catalog.
        # Impact is feature-linked or it is not evidence: the attack
        # record must name this feature in its targets/features/scope.
        linked = False
        for key in ("features", "targets", "target_features", "scope"):
            refs = attack_data.get(key)
            if isinstance(refs, str):
                refs = [refs]
            if isinstance(refs, list) and any(
                isinstance(r, str) and feature_name_lower in r.lower() for r in refs
            ):
                linked = True
                break
        if linked:
            rt_score = max(rt_score, 60.0)
    if rt_score > 0:
        attack_impact_score += rt_score
        evidence_count += 1
    else:
        missing.append("redteam_results_feature_linked")

    metrics_overall = metrics.get("overall", 0.0) if metrics else 0.0
    if isinstance(metrics_overall, (int, float)) and metrics_overall > 0:
        attack_impact_score += min(metrics_overall * 30.0, 30.0)
        evidence_count += 1
    else:
        missing.append("metrics_data")

    if security_gates and isinstance(security_gates, dict) and security_gates.get("all_passed", False):
        attack_impact_score += 10.0
        evidence_count += 1
    else:
        missing.append("security_gates")

    attack_impact_score = min(attack_impact_score, 100.0)

    # ---- Composite reality score: equal-weight four dimensions ---- #
    reality_score = (
        0.25 * impl_score
        + 0.25 * reachability_score
        + 0.25 * runtime_execution_score
        + 0.25 * attack_impact_score
    )

    # Apply penalties for missing evidence and missing metrics data.
    if evidence_count == 0:
        reality_score = max(reality_score - 10.0, 0.0)
    if "metrics_data" in missing:
        reality_score = max(reality_score - 20.0, 0.0)

    return FeatureReality(
        feature_name=name,
        implemented_score=round(impl_score, 1),
        reachability_score=round(reachability_score, 1),
        runtime_execution_score=round(runtime_execution_score, 1),
        attack_impact_score=round(attack_impact_score, 1),
        reality_score=round(reality_score, 1),
        evidence_count=evidence_count,
        missing_evidence=missing,
    )


def compute_reality_scores(pipeline_state: Dict[str, Any]) -> RealityReport:
    """Compute reality scores for every feature in the registry.

    Iterates FEATURE_REGISTRY, computes per-feature reality, and
    aggregates into a RealityReport with an overall grade.
    """
    feature_scores: Dict[str, FeatureReality] = {}
    critical_gaps: List[str] = []

    for feat in FEATURE_REGISTRY:
        fr = compute_feature_reality(feat, pipeline_state)
        feature_scores[fr.feature_name] = fr
        if fr.reality_score < 25.0:
            critical_gaps.append(
                f"{fr.feature_name}: score={fr.reality_score}, missing={', '.join(fr.missing_evidence)}"
            )

    report = RealityReport(
        feature_scores=feature_scores,
        timestamp=datetime.now(timezone.utc).isoformat(),
        critical_gaps=critical_gaps,
    )
    report.overall_reality_score = aggregate_reality_score(report)
    report.grade = score_to_grade(report.overall_reality_score)
    return report


def aggregate_reality_score(report: RealityReport) -> float:
    """Compute the mean reality score across all features in the report."""
    scores = [fr.reality_score for fr in report.feature_scores.values()]
    if not scores:
        return 0.0
    return round(sum(scores) / len(scores), 1)


def load_from_build(build_dir: str) -> RealityReport:
    """Load all pipeline artefacts from a build directory and compute reality scores.

    Reads build.py source, manifest, metrics, red-team, benchmark, and
    security-gate reports, then delegates to compute_reality_scores.
    """
    build_py_path = os.path.join(_ROOT, "scripts", "build.py")
    build_py_source = ""
    if os.path.isfile(build_py_path):
        with open(build_py_path) as f:
            build_py_source = f.read()

    pipeline_state: Dict[str, Any] = {
        "build_py_source": build_py_source,
        "manifest": _load_manifest(build_dir),
        "metrics_report": _load_metrics_report(build_dir),
        "redteam_report": _load_redteam_report(build_dir),
        "benchmark_report": _load_benchmark_report(build_dir),
        "security_gate_report": _load_security_gate_report(build_dir),
    }
    return compute_reality_scores(pipeline_state)
