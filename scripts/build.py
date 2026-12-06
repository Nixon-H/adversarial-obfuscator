#!/usr/bin/env python3
"""
build.py

Purpose:
Main pipeline entry point for the Nixon Shadow Compiler — a multi-stage
obfuscation and protection system. Transforms a Python payload through 30+
pipeline phases: AST obfuscation, IR compilation, LLVM codegen, encryption,
relay/Rust binding, and a vast array of advanced protections (VM compilation,
JIT generation, ROP chains, hardware integration, formal proofs, etc.).

Architectural Role:
Orchestrator. This file is the CLI entry point that:
  1. Parses 200+ CLI flags controlling every protection feature.
  2. Validates system dependencies (Python >= 3.10, cargo, g++, llc, Python.h).
  3. Runs conflict detection among requested protections.
  4. Sequentially invokes phase functions imported from scripts/stages/.

Execution Context:
Invoked directly:
    python3 build.py --payload myscript.py [--flag ...]
Runs inside the project root. All build artifacts land in BUILD_DIR (build/).

Dependencies:
- scripts.common: path constants, atomic_write, log, run
- scripts.stages.*: 90+ phase functions registered in phases/__init__.py
- scripts.metrics: ResilienceMetrics, ContextSaturationMetrics, etc.
- scripts.binding.crypto_binding: CryptoFragmentBinder
- scripts.validation.smt_validator: SMTValidator
- scripts.classification: FunctionClassifier, StrategySelector
- obfuscator.*: AST obfuscation passes
- irgen.*: Python-to-IR compiler
- llvmgen.*: IR-to-LLVM code generator
- vm.*: VM compilation and ephemeral ISA

Security Relevance:
Central security gateway — every protection feature is gated behind a CLI
flag. Conflicts between incompatible protections are detected early. SMT
validation can optionally abort the build on semantic divergence.
"""

import argparse
# Seed BEFORE the heavy modules are imported: a transform that draws random
# numbers at import time consumed entropy before the --seed below ran, so two
# seeded builds still differed. NX_BUILD_SEED is read here, at the top.
import os as _os_early
import random as _random_early
if _os_early.environ.get("NX_BUILD_SEED"):
    try:
        _random_early.seed(int(_os_early.environ["NX_BUILD_SEED"]))
    except ValueError:
        pass
import json
import os
import hashlib
import secrets
import shutil
import struct
import platform
import subprocess
import sys
import tempfile


_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _ROOT)

import scripts.common as _scripts_common
from scripts.common import ROOT, BUILD_DIR, DEFAULT_CONFIG
from obfuscator.version import version_string
from scripts.common import atomic_write, log, run  # noqa: F401 (this line binds a name used by an embedded template)
from scripts.config_schema import ConfigError

from scripts.binding.crypto_binding import CryptoFragmentBinder, Fragment
from scripts.metrics import ResilienceMetrics
from scripts.benchmark.score_control import control_permitted

from scripts.validation.smt_validator import SMTValidator  # noqa: F401 (this line binds a name used by an embedded template)

from scripts.classification import FunctionClassifier, StrategySelector

from scripts.stages import (
    stage_obfuscate,
    stage_claim_verification,
    stage_generate_config,
    load_advanced_protection_config,
    stage_compile_relay,
    stage_cross_compile,
    stage_ir_compile,
    stage_llvm_codegen,
    stage_encrypt_binary,
    stage_entropy_flatten,
    stage_generate_payload_h,
    stage_embed_crypto_binding,
    stage_runtime_manifest,
    stage_package,
    stage_optional_extras,
    stage_classify,
    stage_variant_pool,
    stage_provenance_removal,
    stage_provenance_poison,
    stage_dataflow_obfuscation,
    stage_watermark_embedding,
    stage_vm_compile,
    stage_jit_generate,
    stage_adaptive_classifier_loop,
    stage_rop_compile,
    stage_adversarial_loop,
    stage_adversarial_injection,
    stage_cfg_mutation,
    stage_execution_history_binding,
    stage_ssa_mutation,
    stage_per_exec_recompile,
    stage_self_healing,
    stage_code_genome,
    stage_struct_randomization,
    stage_tee,
    stage_sgx,
    stage_cpu_port,
    stage_gpu_hybrid,
    stage_class_dispatch,
    stage_rolling_keys,
    stage_state_isa,
    stage_io_research,
    stage_kernel_assist,
    stage_zk_state,
    stage_leakage,
    stage_proof_coverage,
    stage_proof_soundness,
    stage_redteam,
    stage_security_gates,
    stage_attack_replay,
    stage_assumptions,
    stage_synthesis,
    stage_artifacts,
    stage_adversarial_bench,
    stage_reproducibility,
    stage_security_debt,
    stage_verification_bundle,
    stage_check_conflicts,
    stage_self_check,
    stage_trust_boundary,
    stage_evidence_completeness,
    stage_dependency_graph,
    stage_attack_surface,
    stage_invariant_engine,
    stage_independent_review,
    stage_manipulation_detector,
    stage_benchmark_integrity,
    stage_verification_diversity,
    stage_drift_check,
    stage_silent_fallback,
    stage_runtime_truth,
    stage_feature_effectiveness,
    stage_protection_roi,
    stage_longitudinal_tracking,
    stage_attack_corpus,
    stage_release_confidence,
    stage_threat_coverage,
    stage_knowledge_base,
    stage_self_critique,
    stage_coverage,
    stage_knowledge_graph,
    stage_false_confidence,
    stage_confidence,
    stage_micro_fragment,
    stage_poly_engine,
    stage_temporal_keys,
    stage_payload_dispersal,
    stage_pytoc,
)



# ===========================================================================
# Dependency Validation
# ===========================================================================

def _check_exe(name: str, install_hint: str) -> bool:
    """
    _check_exe

    Purpose:
    Verify that a system executable is available on PATH. Prints an error
    with install instructions on failure.

    Inputs:
    - name (str): executable name
    - install_hint (str): user-facing install command/message

    Outputs:
    - bool: True if found
    """
    if shutil.which(name) is not None:
        return True
    print(f"ERROR: Missing dependency: {name}")
    print(f"Install: {install_hint}")
    return False


def _warn_dangling(opts, parent, subs):
    """Log a warning when sub-options are set but their parent flag is off.

    Args:
        opts: argparse.Namespace with parsed CLI options.
        parent (str): dest name of the enabling flag (truthiness enables).
            A parent value of None also counts as off.
        subs (list[tuple[str, object]]): (dest, default) pairs; a sub-option
            counts as "set" when its current value != default (with None
            meaning "flag absent"). Only warns when at least one sub is set
            while the parent is off. Never fails the build.
    """
    try:
        parent_on = bool(getattr(opts, parent, False))
    except Exception:
        return
    if parent_on:
        return
    if parent in _MANAGED_DESTS:
        return
    dangling = []
    for sub, default in subs:
        try:
            val = getattr(opts, sub, default)
        except Exception:
            continue
        if val != default:
            dangling.append(f"--{sub.replace('_', '-')}")
    if dangling:
        log("WARN", f"{', '.join(dangling)} set without --{parent.replace('_', '-')} (ignored)")


def _warn_all_dangling(opts):
    """Single call-site: check every known parent → sub-option group."""
    groups = [
        ("watermark", [("verify_watermark", False)]),
        ("confidence_interval", [("confidence_level", 0.95)]),
        ("benchmark", [("benchmark_model", None), ("benchmark_report", False)]),
        ("decoy_apis", [("decoy_api_count", 5)]),
        ("multi_agent_deception", [("storyline_count", 3)]),
        ("reasoning_traps", [("trap_depth", 5)]),
        ("llm_fingerprint", [("fingerprint_model", "gpt")]),
        ("temporal_keys", [("temporal_window", 60.0)]),
        ("payload_dispersal", [("dispersal_slices", 3)]),
        ("tee", [("tee_type", "software")]),
        ("coverage_map", [("coverage_output", None)]),
        ("knowledge_graph", [("knowledge_graph_output", None)]),
        ("fhe_vm", [("fhe_vm_functions", None)]),
        ("io_research", [("io_research_functions", None)]),
        ("kernel_assist", [("kernel_assist_features", None)]),
        ("red_team", [("red_team_output", os.path.join(BUILD_DIR, "redteam"))]),
        ("diversity", [("diversity_dir", os.path.join(BUILD_DIR, "variants")),
                       ("diversity_threshold", 0.3),
                       ("diversity_report", False)]),
        ("synthesis", [("synthesis_target_security", 70.0),
                       ("synthesis_max_overhead", 50.0),
                       ("synthesis_max_size", 3.0),
                       ("synthesis_output", None),
                       ("apply_synthesis", False)]),
        ("adversarial_bench", [("adversarial_bench_count", 20)]),
        ("dist_attestation", [("dist_attestation_nodes", 5)]),
        ("dist_watermark", [("dist_watermark_shares", 5)]),
        ("dist_diversity", [("dist_diversity_variants", 8),
                            ("dist_diversity_nodes", 4),
                            ("dist_diversity_rotation", 3600.0)]),
        ("class_dispatch", [("class_dispatch_count", 4)]),
        ("ssa_mutation", [("ssa_variants", 4)]),
        ("cfg_mutation", [("cfg_mutation_variants", 4)]),
        ("state_isa", [("state_isa_history_len", 8)]),
        ("code_genome", [("genome_generations", 50),
                         ("genome_population", 30)]),
        ("struct_randomization", [("randomization_level", 3)]),
        ("micro_fragment", [("micro_fragment_size", 64)]),
        ("multi_binary", [("multi_binary_num", 4)]),
        ("multi_host", [("multi_host_count", 3)]),
        ("remote_unlock", [("remote_unlock_ttl", 30.0)]),
    ]
    for parent, subs in groups:
        _warn_dangling(opts, parent, subs)


def validate_dependencies(opts=None) -> bool:
    """
    validate_dependencies

    Purpose:
    Check all system-level prerequisites before the pipeline starts:
      - Python >= 3.10
      - cargo (Rust toolchain)
      - g++ (C++ compiler)
      - llc (LLVM static compiler)
      - Python.h (Python dev headers)

    Outputs:
    - bool: True if all dependencies are satisfied
    """
    ok = True

    # Compat floor: 3.10 (matches nyser/py_matrix payload range 3.10-3.14
    # and CI matrix). Recon 2026-09: no match statements, no tomllib,
    # no except*, no 3.11-only stdlib APIs in the build import closure
    # (whole-tree ast.parse(feature_version=(3,10)) passes); version-gated
    # paths use sys.version_info branches, not syntax gates.
    if sys.version_info < (3, 10):
        print(f"ERROR: Python >= 3.10 required, got {sys.version_info.major}.{sys.version_info.minor}")
        print("Install: https://www.python.org/downloads/")
        ok = False

    if getattr(opts, "skip_relay", False):
        print("SKIP: cargo not required (--skip relay)")
    elif not _check_exe("cargo", "curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh"):
        ok = False

    # gcc (not g++): the SIMD-VM compile and the C-transform syntax
    # checks invoke gcc; g++ is never invoked anywhere in the
    # pipeline, so requiring it rejected builds that could not
    # have used it. gcc is only needed when the native chain runs:
    # the documented stdlib-only quick start skips irgen+llvmgen,
    # so requiring gcc there rejected a build that could not have
    # used it (same defect class as the unconditional llc check).
    _native_skipped = (getattr(opts, "skip_irgen", False)
                       and getattr(opts, "skip_llvmgen", False))
    if _native_skipped:
        print("SKIP: gcc not required (--skip irgen llvmgen)")
    elif not _check_exe("gcc", "apt install gcc  (or: pacman -S gcc / brew install gcc)"):
        ok = False

    # llc is only used by the LLVM codegen stage.  Requiring it for a
    # build that skips that stage rejected a build that could not have
    # used it -- and the security-artifact CI job runs exactly that.
    if getattr(opts, "skip_llvmgen", False):
        print("SKIP: llc not required (--skip llvmgen)")
    elif not _check_exe("llc", "apt install llvm  (or: pacman -S llvm / brew install llvm)"):
        ok = False

    try:
        import sysconfig
        include_path = sysconfig.get_config_var("INCLUDEPY")
        if include_path and os.path.isfile(os.path.join(include_path, "Python.h")):
            pass
        else:
            raise FileNotFoundError
    except (FileNotFoundError, TypeError):
        print("ERROR: Missing dependency: Python.h (Python dev headers)")
        print("Install: apt install python3-dev  (or: pacman -S python / brew install python)")
        ok = False

    return ok


# ===========================================================================
# Phase functions moved to scripts/stages/ — see imports above
# ===========================================================================


# ===========================================================================
# Main Pipeline
# ===========================================================================

def _stage_seed(opts, stage):
    """The build seed for one stage, derived per-stage.

    These stages used `secrets.randbits(32)` unconditionally, so a `--seed` build was
    NOT reproducible through them even though the surrounding stages honoured the
    flag. Falls back to fresh entropy when no seed was given, which keeps per-build
    variation for ordinary builds.

    Line audit LA-265: the derivation used to hash ONLY the base seed, so
    despite the comment below every caller received the SAME integer --
    exactly the shared-stream correlation the derivation exists to
    prevent.  The stage identity is now mandatory and mixed into the
    hash, so two stages never share a deterministic stream while each
    stays reproducible under `--seed`.
    """
    base = getattr(opts, 'seed', None)
    if base is None:
        return secrets.randbits(32)
    if not stage:
        raise ValueError("_stage_seed requires a stage identity; an empty "
                         "one would recreate the shared-stream defect")
    # Derive a per-stage value so two stages do not share a stream.
    return int(hashlib.sha256(
        ("stage:%s:%s" % (base, stage)).encode()).hexdigest()[:8], 16)


def _payload_demo_inputs(payload_path):
    """Machinery-demonstration inputs derived from the REAL payload.

    Line audit LA-266: the distributed-protection research phases used to
    run hard-coded toy inputs (fragment_0..2, three fixed arithmetic
    instructions, func_a/func_b/func_c, twenty synthetic instruction
    strings) while logging as enabled protection phases -- canned
    simulations unrelated to the artifact.  These phases are simulations:
    they integrate nothing into the artifact, and their outputs now say
    so.  But the demonstration should at least exercise the machinery on
    inputs derived from the artifact being built, which is what this
    helper extracts:

      fragments           -- byte chunks of the payload file itself
      functions           -- (name, source summary) of real payload functions
      call_edges          -- caller->callee index pairs from name references
      arith_instructions  -- VM-representable ops from the payload's own
                             integer constants
      op_strings          -- operation descriptors from the payload's
                             statement structure

    Every key degrades to an empty list when the payload is unreadable or
    unrepresentable; the callers log that honestly rather than falling
    back to canned inputs.
    """
    import ast as _ast_pdi
    out = {"fragments": [], "functions": [], "call_edges": [],
           "arith_instructions": [], "op_strings": []}
    try:
        with open(payload_path, "rb") as fh:
            data = fh.read()
    except (OSError, IOError):
        return out
    if data:
        # ceil-division so three chunks tile the whole payload without
        # dropping tail bytes.
        chunk = max(1, -(-len(data) // 3))
        out["fragments"] = [data[i:i + chunk]
                            for i in range(0, len(data), chunk)][:3]
    try:
        source = data.decode("utf-8", "replace")
        tree = _ast_pdi.parse(source)
    except (SyntaxError, ValueError, RecursionError):
        return out

    # Real payload functions (capped) with a compact source summary.
    fns = [n for n in _ast_pdi.walk(tree)
           if isinstance(n, (_ast_pdi.FunctionDef, _ast_pdi.AsyncFunctionDef))]
    fns = fns[:12]
    names = [fn.name for fn in fns]
    for fn in fns:
        try:
            segment = _ast_pdi.get_source_segment(source, fn) or ""
        except Exception:
            segment = ""
        summary = (segment[:200] if segment
                   else "def %s(...): <%d statements>" % (fn.name, len(fn.body)))
        out["functions"].append((fn.name, summary))

    # Call edges: caller index -> callee index where the caller's body
    # references the callee's name.
    for i, caller in enumerate(fns):
        referenced = set()
        for node in _ast_pdi.walk(caller):
            if isinstance(node, _ast_pdi.Name):
                referenced.add(node.id)
            elif isinstance(node, _ast_pdi.Attribute):
                referenced.add(node.attr)
        for j, callee_name in enumerate(names):
            if i != j and callee_name in referenced:
                out["call_edges"].append((i, j))

    # VM-representable arithmetic: the payload's own integer constants
    # loaded into registers, folding the first two as the original demo
    # shape did -- but with real payload values.
    ints = []
    for node in _ast_pdi.walk(tree):
        if isinstance(node, _ast_pdi.Constant) and isinstance(node.value, int) \
                and not isinstance(node.value, bool):
            if -2 ** 31 <= node.value < 2 ** 31 and node.value not in ints:
                ints.append(node.value)
        if len(ints) >= 4:
            break
    regs = ["r0", "r1", "r2", "r3"]
    for reg, val in zip(regs, ints):
        out["arith_instructions"].append({"op": "loadi", "rd": reg, "val": val})
    if len(ints) >= 2:
        out["arith_instructions"].append(
            {"op": "add", "rd": "acc", "rs1": "r0", "rs2": "r1"})

    # Operation descriptors from the payload's statement structure.
    for node in _ast_pdi.walk(tree):
        if isinstance(node, _ast_pdi.stmt):
            label = type(node).__name__
            if isinstance(node, (_ast_pdi.FunctionDef, _ast_pdi.AsyncFunctionDef)):
                label = "def:" + node.name
            elif isinstance(node, _ast_pdi.ClassDef):
                label = "class:" + node.name
            out["op_strings"].append(label)
        if len(out["op_strings"]) >= 20:
            break
    return out


_REA_SHIELD_FAMILIES = (
    "poison", "honey", "decoy", "attention", "traps", "storyline",
    "llm-resilient", "red-team", "self-critique", "manipulation",
    "prompt", "false-confidence", "multi-agent",
)


def _apply_rea_shields(opts):
    """Resolve the counter-REA/deception gate onto the shield destinations.

    One gate, one exclusion list: the per-knob poison/honey/decoy/trap/
    red-team/self-critique flags were removed on 2026-11-12 and their
    destinations are now computed here.  Defaults are ON at maximum.
    """
    level = getattr(opts, "anti_rea_level", "maximum")
    excluded = set(getattr(opts, "_rea_excluded", ()) or ())

    def fam(name):
        return level != "off" and name not in excluded

    # Level semantics: maximum = every shield at full strength; balanced =
    # mid-strength poison/honey/attention plus the reports; stealth = the
    # cheapest layer only (semantic decoy APIs), everything else off.
    maximum = level == "maximum"
    balanced = level == "balanced"
    stealth = level == "stealth"
    poison = fam("poison") and not stealth
    opts.poison_level = (5 if maximum else 3 if balanced else 0) if poison else 0
    opts.provenance_poison = poison
    opts.provenance_replace = poison
    opts.poison_call_graph = poison
    opts.poison_apis = poison
    opts.poison_protocols = poison
    opts.poison_paths = poison
    opts.poison_imports = poison
    opts.llm_resilient = fam("llm-resilient") and not stealth
    opts.llm_resilient_depth = 15
    opts.llm_resilient_vars = 50
    opts.honey_functions = ((10 if maximum else 4) if fam("honey") else 0) \
        if not stealth else 0
    opts.decoy_apis = fam("decoy")
    opts.decoy_api_count = 5
    opts.reasoning_traps = fam("traps") and not stealth
    opts.trap_depth = 5
    opts.attention_poison = ((8 if maximum else 3) if fam("attention") else 0) \
        if not stealth else 0
    opts.adversarial_injection = fam("adversarial") and not stealth
    opts.adversarial_level = 3
    opts.multi_agent_deception = fam("multi-agent") and not stealth
    # Keep the count at its declared default even when the family is off:
    # the phase is gated by multi_agent_deception, and a divergent value
    # would trip the dangling-set warning on every stealth build.
    opts.storyline_count = 3
    opts.red_team = fam("red-team") and not stealth
    opts.red_team_output = os.path.join(BUILD_DIR, "redteam")
    opts.self_critique = fam("self-critique") and not stealth
    opts.manipulation_detector = fam("manipulation") and not stealth
    opts.prompt_resistance = fam("prompt") and not stealth
    opts.false_confidence_audit = fam("false-confidence") and not stealth
    # Effective per-family verdicts, stealth-aware. These let downstream
    # consumers subtract config-file enables when the user disabled a
    # family explicitly: config union semantics are additive by design,
    # but a CLI disable is the highest-priority user intent -- otherwise
    # "off" is a lie for every config-backed shield (the protection config
    # ships features.adversarial=true in config/default.json, and the
    # injection phase ORs the two sources).
    _stealth_survivors = {"decoy"}
    opts._rea_family_enabled = {
        _n: fam(_n) and (_n in _stealth_survivors or not stealth)
        for _n in ("poison", "honey", "decoy", "attention", "traps",
                   "llm-resilient", "adversarial", "multi-agent",
                   "red-team", "self-critique", "manipulation", "prompt",
                   "false-confidence", "storyline")
    }
    return opts



_VERIFY_CATALOG = {'analyst-time': 'analyst_time', 'assumptions-report': 'assumptions_report', 'attack-corpus': 'attack_corpus', 'attack-surface': 'attack_surface', 'drift-check': 'drift_check', 'benchmark': 'benchmark', 'benchmark-integrity': 'benchmark_integrity', 'benchmark-report': 'benchmark_report', 'capture-attacks': 'capture_attacks', 'claim-verification': 'claim_verification', 'classify': 'classify', 'classify-features': 'classify_features', 'confidence-interval': 'confidence_interval', 'context-saturation': 'context_saturation', 'cost-model': 'cost_model', 'coverage-map': 'coverage_map', 'dependency-graph': 'dependency_graph', 'embed-proof': 'embed_proof', 'emit-certificates': 'emit_certificates', 'eval-summary': 'eval_summary', 'evaluate': 'evaluate', 'evidence-completeness': 'evidence_completeness', 'evidence-ledger': 'evidence_ledger', 'feature-effectiveness': 'feature_effectiveness', 'generate-artifacts': 'generate_artifacts', 'independent-review': 'independent_review', 'invariant-engine': 'invariant_engine', 'knowledge-base': 'knowledge_base', 'knowledge-graph': 'knowledge_graph', 'longitudinal-tracking': 'longitudinal_tracking', 'metrics': 'metrics', 'multi-tool': 'multi_tool', 'plaintext-exposure': 'plaintext_exposure', 'proof-carrying': 'proof_carrying', 'proof-coverage': 'proof_coverage', 'proof-soundness': 'proof_soundness', 'protection-roi': 'protection_roi', 'prove-fragments': 'prove_fragments', 'prove-vm': 'prove_vm', 'reachability-report': 'reachability_report', 'reality-score': 'reality_score', 'release-confidence': 'release_confidence', 'replay-attacks': 'replay_attacks', 'reproducibility-score': 'reproducibility_score', 'retirement-report': 'retirement_report', 'runtime-truth': 'runtime_truth', 'security-debt': 'security_debt', 'security-gates': 'security_gates', 'semantic-leakage': 'semantic_leakage', 'silent-fallback': 'silent_fallback', 'survivability': 'survivability', 'threat-coverage': 'threat_coverage', 'trust-boundary': 'trust_boundary', 'update-baseline': 'update_baseline', 'verification-bundle': 'verification_bundle', 'verification-diversity': 'verification_diversity', 'verify-jit': 'verify_jit', 'verify-mba': 'verify_mba', 'verify-mutations': 'verify_mutations', 'verify-preservation': 'verify_preservation', 'verify-preservation-formal': 'verify_preservation_formal', 'verify-watermark': 'verify_watermark', 'verify-watermark-survivability': 'verify_watermark_survivability', 'self-check': 'self_check'}
_VERIFY_PARAMS = {'attack-store': os.path.join(BUILD_DIR, 'attacks'), 'artifacts-output': os.path.join(BUILD_DIR, 'artifacts'), 'benchmark-model': None, 'confidence-level': 0.95, 'coverage-output': None, 'gate-threshold': None, 'knowledge-graph-output': None, 'max-cpu-overhead': 20.0, 'max-size-mult': 3.0, 'min-resilience': None, 'min-security': 0.5, 'require-live-features': None, 'verification-bundle-output': None}
_RESEARCH_CATALOG = {'adaptive': 'adaptive', 'adaptive-adversarial': 'adaptive_adversarial', 'adaptive-classifier-loop': 'adaptive_classifier_loop', 'adversarial-bench': 'adversarial_bench', 'adversarial-loop': 'adversarial_loop', 'ai-guided-diversity': 'ai_guided_diversity', 'apply-synthesis': 'apply_synthesis', 'attestation': 'attestation', 'cfg-mutation': 'cfg_mutation', 'challenge-response': 'challenge_response', 'class-dispatch': 'class_dispatch', 'code-genome': 'code_genome', 'cpu-port': 'cpu_port', 'cross-process': 'cross_process', 'crypto-binding': 'crypto_binding', 'dist-attestation': 'dist_attestation', 'dist-diversity': 'dist_diversity', 'dist-watermark': 'dist_watermark', 'distributed-vm': 'distributed_vm', 'ephemeral-isa': 'ephemeral_isa', 'fhe-vm': 'fhe_vm', 'flow-entangle': 'flow_entangle', 'fragment': 'fragment', 'fragment-migration': 'fragment_migration', 'gpu-execution': 'gpu_execution', 'gpu-hybrid': 'gpu_hybrid', 'history-bound-decryption': 'history_bound_decryption', 'hpc': 'hpc', 'hpc-key': 'hpc_key', 'io-research': 'io_research', 'kernel-assist': 'kernel_assist', 'llm-fingerprint': 'llm_fingerprint', 'micro-fragment': 'micro_fragment', 'microjit': 'microjit', 'multi-binary': 'multi_binary', 'multi-host': 'multi_host', 'oram': 'oram', 'payload-dispersal': 'payload_dispersal', 'per-exec-recompile': 'per_exec_recompile', 'poly-engine': 'poly_engine', 'recovery-prevention': 'recovery_prevention', 'remote-unlock': 'remote_unlock', 'rolling-keys': 'rolling_keys', 'rop': 'rop', 'self-healing': 'self_healing', 'sgx': 'sgx', 'simd-vm': 'simd_vm', 'ssa-mutation': 'ssa_mutation', 'state-isa': 'state_isa', 'synthesis': 'synthesis', 'tee': 'tee', 'temporal-keys': 'temporal_keys', 'uarch-diversity': 'uarch_diversity', 'uarch-watermark': 'uarch_watermark', 'zk-state': 'zk_state', 'proof-aware-optimizer': 'proof_aware_optimizer'}
_RESEARCH_PARAMS = {'adversarial-bench-count': 20, 'cfg-mutation-variants': 4, 'class-dispatch-count': 4, 'deobfuscation-threshold': 0.7, 'dispersal-slices': 3, 'dist-attestation-nodes': 5, 'dist-diversity-nodes': 4, 'dist-diversity-rotation': 3600.0, 'dist-diversity-variants': 8, 'dist-watermark-shares': 5, 'distributed-mode': 'simulation', 'diversity': 0, 'diversity-dir': os.path.join(BUILD_DIR, 'variants'), 'diversity-threshold': 0.3, 'evolution-generations': 3, 'evolution-iterations': 1, 'fingerprint-model': 'gpt', 'fhe-vm-functions': None, 'fragment-functions': None, 'fragment-size': 5, 'genome-generations': 50, 'genome-population': 30, 'io-research-functions': None, 'kernel-assist-features': None, 'micro-fragment-size': 64, 'multi-binary-num': 4, 'multi-host-count': 3, 'recovery-prevention-nodes': 5, 'remote-unlock-ttl': 30.0, 'ssa-variants': 4, 'state-isa-history-len': 8, 'synthesis-max-overhead': 50.0, 'synthesis-max-size': 3.0, 'synthesis-output': None, 'synthesis-target-security': 70.0, 'tee-type': 'software', 'temporal-window': 60.0, 'zk-state-config': None, 'diversity-report': None}
_SKIP_CATALOG = {'conflict': 'skip_conflict_check', 'obfuscate': 'skip_obfuscate', 'irgen': 'skip_irgen', 'llvmgen': 'skip_llvmgen', 'encrypt': 'skip_encrypt', 'relay': 'skip_relay', 'extras': 'skip_extras'}
_REA_FAMILIES = ("poison", "honey", "decoy", "attention", "traps",
                 "storyline", "llm-resilient", "red-team", "self-critique",
                 "manipulation", "prompt", "false-confidence", "multi-agent",
                 "adversarial")
_MANAGED_DESTS = set(_VERIFY_CATALOG.values()) | set(_RESEARCH_CATALOG.values()) \
    | set(_VERIFY_PARAMS.keys()) | set(_RESEARCH_PARAMS.keys()) \
    | {"pytoc", "pytoc_out", "pyinstaller_spec", "python_dll", "rust_exe",
       "cross", "data_obfuscation", "data_obf_level", "function_intent",
       "speculation_obfuscation", "struct_randomization",
       "randomization_level", "randomization_seed", "validate", "validate_fail",
       "advanced_protection", "advanced_protection_extras", "advanced_protection_only",
       "cfg_flatten", "opaque_predicates", "bogus_exceptions", "mba_subs",
       "fragment_strings", "unicode_ids"}


# Research features enabled by default.  Each is (a) non-destructive --
# writes sidecar evidence under build/ only, never touches the artefact;
# (b) cheap -- sub-second measured cost; (c) non-cancelling -- they
# produce complementary evidence claims (GPU isolation vs hybrid-path
# divergence vs watermark integrity vs diversity coverage), none undoes
# another; and (d) now consumed by the evidence chain
# (evidence/collector.py BUILD_ARTIFACT_CLAIM_MAP).  Opt out per-feature
# with --research no-<name>.
_RESEARCH_DEFAULT_ON = frozenset({
    # NOTE: gpu_execution is deliberately absent: the conflict database
    # (scripts/conflicts/known_conflicts.py) records it as SUBSUMED by
    # gpu_hybrid (overlap) and as ERROR-incompatible with --skip-llvmgen,
    # so defaulting it on both overlaps and breaks every legitimate
    # llvmgen-skipping build.  gpu_hybrid is the non-overlapping superset.
    # NOTE: uarch_watermark exec()s the watermarked payload during the
    # build to measure its timing signature -- that execution is inherent
    # to what the feature IS (a timing measurement cannot run without
    # running the code), and the payload is the user's own code built on
    # their own machine.  Confirmed acceptable by the project owner; the
    # feature does not mutate the shipped artifact.
    "gpu_hybrid",
    "uarch_watermark",
    "uarch_diversity",
    # IR/LLVM-dependent research features, enabled through the graceful
    # degradation machinery in _degrade_unsupported_defaults: they run in
    # full builds and automatically stand down in stage-skipping ones, so
    # they no longer break the lanes that legitimately skip irgen/llvmgen.
    # Each produces REAL measured evidence (no artifact mutation):
    #   fhe-vm        -- real BGV circuit execution + overhead benchmarks
    #   io-research   -- honestly-labelled measured-only iO research
    #   kernel-assist -- real kernel capability detection (~0.3s)
    #   rop           -- real ROP chain compilation output
    # Excluded deliberately:
    #   zk-state      -- measured 155s safe-prime generation per build
    #   distributed-vm-- feeds hardcoded demo instructions, not payload IR
    #   multi-binary  -- changes the deployment shape of the artifact
    #   gpu-execution -- subsumed by gpu-hybrid (overlap)
    "fhe_vm",
    "io_research",
    "kernel_assist",
    "rop",
})


def _set_defaults(opts):
    """Every destination a consumer reads must exist after parsing."""
    for dest in _VERIFY_CATALOG.values():
        if not hasattr(opts, dest):
            setattr(opts, dest, False)
    for name, default in _VERIFY_PARAMS.items():
        dest = name.replace("-", "_")
        if not hasattr(opts, dest):
            setattr(opts, dest, default)
    for dest in _RESEARCH_CATALOG.values():
        if not hasattr(opts, dest):
            setattr(opts, dest, dest in _RESEARCH_DEFAULT_ON)
    for name, default in _RESEARCH_PARAMS.items():
        dest = name.replace("-", "_")
        if not hasattr(opts, dest):
            setattr(opts, dest, default)
    if not hasattr(opts, "skip_conflict_check"):
        opts.skip_conflict_check = False
    if not hasattr(opts, "skip_obfuscate"):
        opts.skip_obfuscate = False
    if not hasattr(opts, "skip_irgen"):
        opts.skip_irgen = False
    if not hasattr(opts, "skip_llvmgen"):
        opts.skip_llvmgen = False
    if not hasattr(opts, "skip_encrypt"):
        opts.skip_encrypt = False
    if not hasattr(opts, "skip_relay"):
        opts.skip_relay = False
    if not hasattr(opts, "skip_extras"):
        opts.skip_extras = False
    if not hasattr(opts, "generate_payload_h"):
        opts.generate_payload_h = True
    for dest in ("cfg_flatten", "opaque_predicates", "bogus_exceptions",
                 "mba_subs", "fragment_strings", "unicode_ids"):
        if not hasattr(opts, dest):
            setattr(opts, dest, True)
    opts.advanced_protection_extras = False
    opts.advanced_protection_only = None
    opts._rea_excluded = set()


def _run_report_namespace(opts, values, catalog, params, flag):
    """Apply --verify/--research names and key=value parameter overrides."""
    if not values:
        return
    # Track which destinations the user explicitly requested.  Default-on
    # features whose pipeline dependencies are skipped degrade gracefully
    # (off + log); explicitly requested ones must still hard-fail through
    # the conflict detector, because silently dropping a request is worse.
    explicit = getattr(opts, "_explicit_dests", None)
    if explicit is None:
        explicit = set()
        opts._explicit_dests = explicit
    # Mutation entries never ride the 'all' expansion: a report-generation
    # command must not silently rewrite source-controlled state (the
    # security gate baseline) as a side effect.  They run when explicitly
    # named only.
    _MUTATING = {"update-baseline"}
    # Line audit LA-255: expanding 'all' BEFORE iterating made a later
    # 'no-x' entry look up a non-existent catalog key and exit as unknown,
    # so the natural `--verify all no-expensive-check` combination was
    # impossible.  Expansion now happens inline in order: each 'all' entry
    # contributes the full catalog (minus mutating entries) at its position,
    # and 'no-x' negations apply to entries the expansion actually produced.
    names = []
    for value in values:
        if value == "all":
            names.extend(n for n in catalog if n not in _MUTATING)
        else:
            names.append(value)
    for item in names:
        if item.startswith("no-") and "=" not in item:
            negated = item[3:]
            if negated not in catalog:
                raise SystemExit("--%s: unknown name %r (see --help)" % (flag, item))
            setattr(opts, catalog[negated], False)
            continue
        if "=" in item:
            key, raw = item.split("=", 1)
            key = key.strip().replace("_", "-")
            if key not in params:
                raise SystemExit("--%s: unknown parameter %r" % (flag, key))
            default = params[key]
            dest = key.replace("-", "_")
            try:
                if isinstance(default, bool):
                    setattr(opts, dest, raw.strip().lower() in ("1", "true", "yes", "on"))
                elif isinstance(default, float):
                    setattr(opts, dest, float(raw))
                elif isinstance(default, int):
                    setattr(opts, dest, int(raw))
                else:
                    setattr(opts, dest, raw.strip())
            except ValueError:
                raise SystemExit("--%s %s=%r: bad value" % (flag, key, raw))
            continue
        if item not in catalog:
            raise SystemExit("--%s: unknown name %r (see --help)" % (flag, item))
        setattr(opts, catalog[item], True)
        opts._explicit_dests.add(catalog[item])


def _degrade_unsupported_defaults(opts):
    """Turn off default-on features whose pipeline dependencies are skipped.

    The conflict database (scripts/conflicts/known_conflicts.py) encodes
    feature->stage dependencies as ERROR-level incompatibilities, e.g.
    fhe_vm requires IR generation.  For an explicitly requested feature
    that combination is a genuine user error and the conflict detector
    correctly aborts.  For a feature that is merely on by default, the
    correct semantics is graceful degradation -- the same contract
    microjit already has with --skip-encrypt: the feature does not
    activate, the build continues, and the degradation is visible in the
    log.  Without this layer, defaulting any IR/LLVM-dependent feature on
    makes every legitimate stage-skipping build impossible (this exact
    failure turned master CI red in the gpu_execution experiment).
    """
    from scripts.conflicts.known_conflicts import KNOWN_CONFLICTS
    from scripts.conflicts.detector import ConflictType, Severity
    explicit = getattr(opts, "_explicit_dests", set()) or set()
    degraded = []
    for rule in KNOWN_CONFLICTS:
        if rule.conflict_type != ConflictType.INCOMPATIBLE or rule.severity != Severity.ERROR:
            continue
        for skip_flag, feature in ((rule.flag_a, rule.flag_b), (rule.flag_b, rule.flag_a)):
            if not skip_flag.startswith("skip_"):
                continue
            if feature.startswith("skip_") or feature in explicit:
                continue
            if getattr(opts, feature, False) and getattr(opts, skip_flag, False):
                setattr(opts, feature, False)
                degraded.append((feature, skip_flag))
    for feature, skip_flag in degraded:
        print("[ DEGRADED ] %s: off (requires stage disabled by --%s)" % (feature, skip_flag.replace("_", "-")))


def _split_ns_tokens(values):
    """Line audit LA-254: the documented CLI examples use comma-separated
    forms (`--skip obfuscate,relay`) but tokens were treated as indivisible
    stage names, so the documented invocation exited unknown-stage.  Both
    whitespace and comma separation now work, matching the documentation."""
    out = []
    for value in values or []:
        for token in str(value).split(","):
            token = token.strip()
            if token:
                out.append(token)
    return out


def _apply_build_namespaces(opts):
    _set_defaults(opts)
    for stage in _split_ns_tokens(getattr(opts, "skip", None)):
        stage = str(stage).strip().lower()
        if stage == "generate-payload-h":
            opts.generate_payload_h = False
        elif stage in _SKIP_CATALOG:
            setattr(opts, _SKIP_CATALOG[stage], True)
        else:
            raise SystemExit("--skip: unknown stage %r" % (stage,))
    for family in _split_ns_tokens(getattr(opts, "exclude", None)):
        family = str(family).strip().lower()
        if family == "advanced-protection":
            opts.advanced_protection = False
            opts._advanced_protection_excluded = True
        elif family.startswith("transforms."):
            dest = {"cfg-flatten": "cfg_flatten",
                    "opaque-predicates": "opaque_predicates",
                    "bogus-exceptions": "bogus_exceptions",
                    "mba-subs": "mba_subs",
                    "fragment-strings": "fragment_strings",
                    "unicode-ids": "unicode_ids"}.get(family[11:])
            if dest is None:
                raise SystemExit("--exclude: unknown transform %r" % (family,))
            setattr(opts, dest, False)
        elif family == "rea":
            opts._rea_excluded.update(_REA_FAMILIES)
        elif family.startswith("rea.") and family[4:] in _REA_FAMILIES:
            opts._rea_excluded.add(family[4:])
        else:
            raise SystemExit("--exclude: unknown family %r" % (family,))
    _run_report_namespace(opts, getattr(opts, "verify", None),
                          _VERIFY_CATALOG, _VERIFY_PARAMS, "verify")
    _run_report_namespace(opts, getattr(opts, "research", None),
                          _RESEARCH_CATALOG, _RESEARCH_PARAMS, "research")
    _degrade_unsupported_defaults(opts)
    # Advanced protection is a security feature: ON by default. Disable it
    # through the one exclusion flag: --exclude advanced-protection.
    if not getattr(opts, "_advanced_protection_excluded", False):
        opts.advanced_protection = True
    # --vm-dispatch: the native pipeline reads NIXON_VM_DISPATCH (the one
    # control channel, documented in the flag help).  The CLI value must
    # not override an explicit operator env setting.
    _vmd_cli = getattr(opts, "vm_dispatch", None)
    if _vmd_cli and not os.environ.get("NIXON_VM_DISPATCH"):
        os.environ["NIXON_VM_DISPATCH"] = str(_vmd_cli)

    # --package: packaging options onto their destinations.
    for dest, default in {
        "pytoc": False, "pytoc_out": "", "pyinstaller_spec": False,
        "python_dll": None, "rust_exe": None, "cross": None,
    }.items():
        if not hasattr(opts, dest):
            setattr(opts, dest, default)
    for item in (getattr(opts, "package", None) or []):
        item = str(item).strip()
        low = item.lower()
        if low in ("all", "everything"):
            # "package with everything else": every packaging option, plus
            # (applied after the other namespaces below) every opt-in
            # protection pass and fail-strict validation.
            opts.pytoc = True
            opts.pyinstaller_spec = True
            opts.cross = "win,linux,macos,linux-arm"
            opts._package_all = True
        elif low in ("pytoc", "pyinstaller"):
            setattr(opts, "pyinstaller_spec" if low == "pyinstaller" else "pytoc", True)
        elif low.startswith("pytoc-out="):
            opts.pytoc_out = item.split("=", 1)[1]
        elif low.startswith("python-dll="):
            opts.python_dll = item.split("=", 1)[1]
        elif low.startswith("rust-exe="):
            opts.rust_exe = item.split("=", 1)[1]
        elif low.startswith("cross="):
            opts.cross = item.split("=", 1)[1]
        else:
            raise SystemExit("--package: unknown option %r" % (item,))

    # --transforms: opt-in AST passes onto their destinations.
    for dest, default in {
        "data_obfuscation": False, "data_obf_level": 3,
        "function_intent": False, "speculation_obfuscation": False,
        "struct_randomization": False, "randomization_level": 3,
        "randomization_seed": None,
    }.items():
        if not hasattr(opts, dest):
            setattr(opts, dest, default)
    for item in (getattr(opts, "transforms", None) or []):
        item = str(item).strip()
        low = item.lower()
        if low == "data":
            opts.data_obfuscation = True
        elif low.startswith("data-level="):
            opts.data_obf_level = int(item.split("=", 1)[1])
        elif low == "function-intent":
            opts.function_intent = True
        elif low == "speculation":
            opts.speculation_obfuscation = True
        elif low == "struct":
            opts.struct_randomization = True
        elif low.startswith("struct-level="):
            opts.randomization_level = int(item.split("=", 1)[1])
        else:
            raise SystemExit("--transforms: unknown option %r" % (item,))

    if getattr(opts, "randomization_seed", None) is None and getattr(opts, "seed", None) is not None:
        opts.randomization_seed = getattr(opts, "seed")

    # --validate: one flag; 'fail' also aborts on validation failure.
    # Line audit LA-256: the argparse const for the bare form used to be
    # "fail", so plain `--validate` -- which the help text implies is the
    # non-fatal spelling ("'fail' ALSO aborts") -- was silently the fatal
    # one, and the only non-fatal spelling was the undocumented
    # `--validate true`.  The bare form is now non-fatal validation as
    # documented; fatal validation is exactly and only `--validate fail`.
    value = getattr(opts, "validate", None)
    if value is None:
        opts.validate = False
        opts.validate_fail = False
    else:
        low = str(value).strip().lower()
        if low in ("fail", "true", "yes", "1"):
            opts.validate = True
            opts.validate_fail = low == "fail"
        elif low in ("false", "no", "0"):
            opts.validate = False
            opts.validate_fail = False
        else:
            raise SystemExit(
                "--validate: expected no value, 'fail', or a boolean "
                "(true/yes/1/false/no/0)")

    # --package all also pulls in everything else: the opt-in transform
    # passes and fail-strict validation. (Anti-REA is already at maximum
    # by default and the six AST transforms are on unless excluded.)
    if getattr(opts, "_package_all", False):
        opts.data_obfuscation = True
        opts.function_intent = True
        opts.speculation_obfuscation = True
        opts.struct_randomization = True
        opts.validate = True
        opts.validate_fail = True

    # Loader-only access gates are refused with a pointer, not accepted.
    if getattr(opts, "access", None):
        raise SystemExit("--access configures the packed loader; run: "
                         "python3 -m obfuscator.core.pipeline build --access ...")
    return opts


class _AccumulateOpts(argparse.Action):
    """nargs='+' action that accumulates across repetitions.

    Plain argparse semantics overwrite: ``--skip irgen --skip llvmgen``
    silently discards ``irgen`` and skips only ``llvmgen`` -- documented
    examples in the wild used the repeated form, so builds quietly ran
    stages the user believed were skipped.  Repetition now extends.
    """

    def __call__(self, parser, namespace, values, option_string=None):
        current = getattr(namespace, self.dest, None) or []
        merged = list(current) + list(values)
        setattr(namespace, self.dest, merged)


def run_sw_attestation_tests(build_dir=BUILD_DIR, root=ROOT, timeout=120) -> dict:
    """Execute the canonical Rust attestation test surface.

    Returns structured evidence instead of treating a cargo invocation as
    success by proximity.  Evidence is valid only when cargo itself exits
    zero AND the filter executed at least one test; a green run of nothing
    and a failing run with some passing tests are both non-evidence.  The
    sidecar is written only for valid evidence.
    """
    import re

    proc = subprocess.run(
        ["cargo", "test", "--lib", "--", "sw_attestation::tests"],
        cwd=os.path.join(root, "runtime"),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    passed = sum(
        int(m.group(1))
        for m in re.finditer(r"test result: \w+\. (\d+) passed", proc.stdout)
    )
    success = proc.returncode == 0 and passed >= 1
    result = {
        "tests_executed": passed,
        "backend": "sw_attestation.rs",
        "returncode": proc.returncode,
        "success": success,
    }
    if success:
        os.makedirs(build_dir, exist_ok=True)
        atomic_write(os.path.join(build_dir, "attestation_result.json"),
                     json.dumps(result, indent=2))
    return result


def _diag_mark(opts, stage: str) -> None:
    """Stamp the diagnostic clock at a pipeline stage landmark.

    Line audit LA-386: the clock only ever recorded parse/obfuscate and
    the package/done pair, so the advertised per-stage timings omitted
    irgen/llvmgen/encrypt/relay -- the stages diagnostic mode exists to
    measure.  Best-effort: diagnostic instrumentation never fails a
    build.
    """
    if not getattr(opts, "diagnostic", False):
        return
    _dc = getattr(opts, "_diag_clock", None)
    if _dc is None:
        return
    try:
        _dc.mark(stage)
    except Exception:
        pass


def main():
    """
    main

    Purpose:
    Pipeline entry point. Validates dependencies, parses CLI arguments,
    runs conflict detection, then executes all requested pipeline stages
    sequentially. Each stage is guarded by its corresponding CLI flag.

    Inputs:
    - None (reads sys.argv)

    Outputs:
    - Exits with code 0 on success, 1 on failure.
    """
    os.environ.setdefault("NIXON_LOG_REDIRECT", "0")
    _scripts_common.ERROR_COUNT = 0



    parser = argparse.ArgumentParser(
        description="Nixon Build Pipeline — Shadow Compiler Multi-Stage Architecture",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python3 build.py --payload myscript.py
  python3 build.py --payload myscript.py --skip obfuscate,relay
  python3 build.py --payload myscript.py --skip irgen,llvmgen
  python3 build.py --payload myscript.py --package cross=win,linux,linux-arm
  python3 build.py --payload myscript.py --transforms data speculation
  python3 build.py --payload myscript.py --verify all
  python3 build.py --payload myscript.py --research cfg-mutation

For an encrypted packed artefact with a payload key (licence binding,
customer salt), use the packed-loader build instead:
  python3 -m obfuscator.core.pipeline build myscript.py --licence token=f

The ROP target functions are a config key, not a flag: set
  shadow_compiler.llvmgen.rop.target_functions
in config/default.json.
        """,
    )
    parser.add_argument("--version", action="version", version=version_string())
    parser.add_argument("--payload", required=True, help="Python script to obfuscate")
    parser.add_argument("-o", "--output", help="Staging path for the obfuscated script "
                                                "(the final artifact is written to build/)")
    parser.add_argument("--force-output", action="store_true", default=False,
                        help="Allow -o/--output outside the repo build dir "
                             "(default: refuse absolute/escaping paths)")
    parser.add_argument("--include-original", action="store_true", help="Include original payload in build/")
    parser.add_argument("--no-cfg-flatten", action="store_false", default=True, dest="cfg_flatten",
                        help="Disable control-flow flattening (default: on)")
    parser.add_argument("--no-opaque-predicates", action="store_false", default=True, dest="opaque_predicates",
                        help="Disable opaque-predicate insertion (default: on)")
    parser.add_argument("--no-bogus-exceptions", action="store_false", default=True, dest="bogus_exceptions",
                        help="Disable fake exception handlers (default: on)")
    parser.add_argument("--no-mba-subs", action="store_false", default=True, dest="mba_subs",
                        help="Disable MBA expression substitution (default: on)")
    parser.add_argument("--no-fragment-strings", action="store_false", default=True, dest="fragment_strings",
                        help="Disable string fragmentation (default: on)")
    parser.add_argument("--no-unicode-ids", action="store_false", default=True, dest="unicode_ids",
                        help="Disable Unicode symbol renaming (default: on)")

    # §9 FUNCTION-LEVEL VIRTUALISATION (audit 2026-11-19). The VM transformer
    # existed, was tested (12 tests), and was wired in sources.py — but NO
    # caller ever set options['vm_dispatch'], so it was unreachable in every
    # real build: the same "tested but unreachable" defect as the crash-
    # suppress header. Two families exist (a = switch dispatcher, b = threaded
    # handlers); 'alternate' picks one per build from the build id so
    # successive releases do not share a dispatcher.
    parser.add_argument("--vm-dispatch", choices=("a", "b", "alternate"), default=None,
                        dest="vm_dispatch",
                        help="Function-level virtualisation: compile eligible "
                             "functions to a per-seed stack VM (a=switch "
                             "dispatcher, b=threaded handlers, alternate=pick "
                             "per build). Default ON at 'alternate' in the "
                             "native pipeline; NO opt-out (2026-12-12): "
                             "a|b|alternate select the family, anything "
                             "else fails closed. Coverage spans the widened "
                             "ISA; ineligible shapes skip as plaintext.")

    # SMT Validation flags

    # Advanced Protection flags

    # Function-Level Adaptive Protection

    # New feature flags

    # Micro-JIT Fragment Reassembly flags

    # Optimizer flags
    parser.add_argument("--optimize", action="store_true", help="Enable cost-aware protection optimizer")

    # Formal Proof flags (Items 92-99)

    # Proof Coverage flag (Feature 153)

    # Proof Soundness flag (Feature 174)

    # New pipeline flags

    # Live CFG Mutation flags (Item 80)

    # Execution-Path-Specific Codegen flags (Item 81)

    # Rolling Key Schedules flag (Item 82)

    # State-Dependent Opcode Sets flags (Item 84)

    # Execution-History-Bound Decryption flag (Item 89)

    # Runtime SSA Mutation flags (Item 83)

    # Per-Execution Recompilation flags (Item 85)

    # Self-Healing Runtime flags (Item 86)

    # Code Genome Evolution flags (Item 87)

    # Structure Randomization flags (Item 88)
    parser.add_argument("--seed", type=int, default=None,
                        help="seed every randomised domain: transform order, struct randomization, and the semantic-lowering kernel (reproducible builds)")

    # Adversarial loop flags

    # Adversarial Benchmark Generator (Feature 175)


    # Provenance Replace flag

    # Provenance Poisoning flags

    # LLM-Resilient flags

    # LLM Fingerprint flags (Item 73)

    # Reasoning Trap flags (Item 75)

    # Function Intent Obfuscation flags (Item 78)

    # Context Saturation Metrics flag (Item 76)

    # Prompt Resistance Metrics flag (Item 77)

    # Item 50: Micro-Fragment Execution

    # Item 58: Environmental Poly-Engine

    # Item 59: Temporal Micro-Key Evolution

    # Item 63: Whitebox-Flow Entanglement

    # Item 69: Payload Dispersal Execution Model

    # Item 91: Proof-Carrying Obfuscation

    # Item 101: Analyst Time Estimation

    # Data Obfuscation flags

    # Watermark flags
    parser.add_argument("--watermark", type=str, default=None, help="Embed semantic watermark string into IR")

    # Certificate flags

    # Verified MBA flags

    # Preservation flags

    # Plaintext Exposure Metric (Feature 151)

    # Metrics flags

    # Semantic Leakage Metric (Feature 152)

    # Diversity generation flags

    # Distributed Protection flags (Items 110–119)

    # Hardware Research Integration flags (Items 120-124)

    # Hardware Research Integration flags (Items 125-129)

    # Speculation Obfuscation flag (Item 123)

    # SIMD-VM flag (Item 124)

    # Attention Poison flags

    # Decoy API flags

    # Multi-Agent Deception flags

    # Adaptive Classifier Loop flag

    # Adaptive Adversarial Rewriting flags

    # AI-Guided Diversity flags

    # Benchmark flags

    # Evaluation research flags

    # Unified evaluation report flag

    # FHE-VM flags

    # IO Research flags

    # Kernel-Assisted Execution Research flags

    # ZK State-Bound Execution flags

    # Protection Coverage Map flags (Feature 147)

    # Security Knowledge Graph flag (Feature 149)

    # Protection Synthesis Engine flags (Feature 150)

    # Feature 169: Reachability Coverage Report

    # Feature classification flag (Phase 5)

    # Security Regression Gates flags (Feature 146)

    # Autonomous Red Team Pipeline (Feature 145)

    # Attack Replay Framework (Feature 154)

    # False Confidence Detector (Feature 173)

    # Research Artifact Generator (Feature 155)

    # Reproducibility Score (Feature 178)

    # Feature 180: Self-Audit Agent

    # Feature 171: Assumption Tracker

    # Feature 176: Feature Retirement Framework

    # Reality Score (Feature 167)

    # Security Debt Index (Feature 170)

    # Evidence Ledger (Feature 168)

    # Independent Verification Bundle (Feature 177)

    # Feature 186: Trust Boundary Mapper

    # Feature 187: Evidence Completeness Score

    # Feature 188: Dependency Graph Validation

    # Feature 189: Attack Surface Enumerator

    # Feature 190: Security Invariant Engine

    # Feature 181: Independent Auditor Mode

    # Feature 182: Metric Manipulation Detector

    # Feature 183: Benchmark Integrity Framework

    # Feature 184: Verification Diversity

    # Feature 185: Audit Drift Detection

    # Feature 191: Silent Fallback Detector

    # Feature 192: Runtime Truth Monitor

    # Feature 193: Feature Effectiveness Score

    # Feature 194: Protection ROI Engine

    # Feature 195: Longitudinal Security Tracking

    # Feature 196: Attack Corpus

    # Feature 197: Release Confidence Score

    # Feature 198: Formal Threat Coverage

    # Feature 199: Security Knowledge Base

    # Feature 200: Self-Critique Engine

    # Security Confidence Interval (Feature 179)

    # Phase-2 delivery: optimization ladder + PyTOC placeholder
    parser.add_argument("--opt-level", type=int, default=4, choices=range(0, 6),
                        help="Optimization/protection ladder O0-O5 (default: 4, recommended)")

    # Loader-emission features.  They are applied by the LOADER build
    # path (python3 -m obfuscator.core.pipeline build), which emits the
    # hybrid loader.  This pipeline compiles the payload to a native
    # binary and emits no hybrid loader, so these flags have NO effect
    # here: they are accepted for backward compatibility and are
    # reported as ignored at run time rather than silently pretended to
    # work.
    parser.add_argument("--anti-rea-level", dest="anti_rea_level", default="maximum",
                        choices=("off", "stealth", "balanced", "maximum"),
                        help="Counter-REA shields are ON by default at maximum: "
                             "there is no enable flag. Pass this only to LOWER the "
                             "intensity (stealth or balanced) or 'off' to disable "
                             "every counter-REA/deception layer. Per-family control: "
                             "--exclude rea.FAMILY")
    parser.add_argument("--package", nargs="+", action=_AccumulateOpts, default=None, metavar="OPT",
                        help="Packaging. All options: pytoc = compile the result "
                             "to a Cython .so; pytoc-out=PATH = where that .so "
                             "goes; pyinstaller = write a PyInstaller spec; "
                             "python-dll=PATH = embed a Python DLL in the payload "
                             "header; rust-exe=PATH = embed a Rust EXE in the "
                             "payload header; cross=TARGETS = cross-compile for "
                             "win,linux,macos,linux-arm; all (or everything) = "
                             "package with everything else: pytoc pyinstaller "
                             "cross=all targets plus every --transforms pass and "
                             "--validate fail")
    parser.add_argument("--transforms", nargs="+", action=_AccumulateOpts, default=None, metavar="OPT",
                        help="Extra protection passes (off by default). Options: "
                             "data = obfuscate data layout, data-level=3 = 1-3 "
                             "intensity; function-intent = rename functions by "
                             "what they do; speculation = speculation-resistant "
                             "code; struct = randomise stack/heap/register "
                             "layout, struct-level=3 = 1-3 intensity"
                             "pin the pass RNG for reproducible builds")
    parser.add_argument("--validate", nargs="?", const="true", default=None,
                        metavar="[fail]",
                        help="Run SMT semantic validation (non-fatal when bare); "
                             "'fail' also aborts the build when validation fails")
    parser.add_argument("--access", nargs="+", action=_AccumulateOpts, default=None, metavar="OPT",
                        help="Loader-only access gates (hwid, trial, kod, ...). This "
                             "native pipeline emits no packed loader, so --access is "
                             "refused here; use 'python3 -m obfuscator.core.pipeline "
                             "build --access ...' instead")
    parser.add_argument("--verify", nargs="+", action=_AccumulateOpts, default=None, metavar="NAME",
                        help="Run report/verification phases. Names are the old "
                             "flag names without '--' (e.g. reality-score, "
                             "security-gates, proof-coverage, verify-preservation); "
                             "'all' runs every report. key=value tunes a phase, "
                             "e.g. confidence-level=0.99 or gate-threshold=0.8")
    parser.add_argument("--research", nargs="+", action=_AccumulateOpts, default=None, metavar="NAME",
                        help="Run experimental/sidecar phases (the ones that write "
                             "build/ metadata but do not change the artefact), e.g. "
                             "cfg-mutation, code-genome, tee, gpu-execution. "
                             "'all' runs every research phase")
    parser.add_argument("--skip", nargs="+", action=_AccumulateOpts, default=None, metavar="STAGE",
                        help="Skip build stages: conflict, obfuscate, irgen, "
                             "llvmgen, encrypt, relay, extras, generate-payload-h")
    parser.add_argument("--exclude", nargs="+", action=_AccumulateOpts, default=None, metavar="FAMILY",
                        help="Skip shield families. 'rea' turns every counter-REA "
                             "layer off; namespaced entries skip one: rea.poison, "
                             "rea.honey, rea.decoy, rea.attention, rea.traps, "
                             "rea.storyline, rea.llm-resilient, rea.red-team, "
                             "rea.self-critique, rea.manipulation, rea.prompt, "
                             "rea.false-confidence, rea.multi-agent, rea.adversarial")
    parser.add_argument("--sign-key-env", type=str, default="",
                        help="Env var name holding hex key for artifact signing sidecars (.sig.json; default: '' = disabled)")
    parser.add_argument("--lowering", type=str, default="",
                        help="Semantic-lowering families CSV (io,scalar,string,container,service,protocol,function,import,fusion + opt-in: arithmetic,truth,slice,format,augassign); default '' = disabled")
    parser.add_argument("--diagnostic", action="store_true", default=False,
                        help="Diagnostic build: per-stage timings + transform counts + NOT-FOR-RELEASE marker")
    parser.add_argument("--build-id", dest="build_id", type=str, default="",
                        help="Stable build id: seeds the semantic-lowering kernel and is "
                             "recorded in the signature sidecar, so two builds with the same "
                             "--build-id lower identically. It does not by itself make the "
                             "whole build reproducible (default: empty = random per build)")

    opts = parser.parse_args()
    _apply_build_namespaces(opts)
    _apply_rea_shields(opts)

    # Deterministic builds. Without a seed every run of the same command
    # produced a DIFFERENT artefact (verified: two builds, two md5s), which is
    # why a flag could pass locally and fail in CI with no reproducible cause --
    # the transform order is randomised. --seed pins it so a failure can be
    # rebuilt exactly.
    if getattr(opts, "seed", None) is not None:
        import random as _random
        _random.seed(opts.seed)
        # Seeding numpy is deliberately NOT done here. On Windows with CPython
        # 3.14 numpy faults natively (ACCESS_VIOLATION, 0xC0000005) during import,
        # and a native crash is not catchable -- so any in-process `import numpy`
        # on that pairing kills the builder regardless of the guard around it. A
        # subprocess probe is not sufficient either: it can report numpy healthy
        # while an in-process import still crashes, depending on import order.
        # Python's own RNG is seeded above, which is what the transforms use.


    # Dependency validation runs after parsing so it can honour the skip
    # flags: --skip llvmgen never invokes llc, so requiring it there made
    # a legitimate build fail (and made --help fail on a box without
    # llc).  See the security-artifact CI job.
    if not validate_dependencies(opts):
        sys.exit(1)


    # SEED/NIXON_SEED env fallback for --randomization-seed (reproducible
    # builds; documented in docs/DEVELOPER.md). Explicit flag always wins.
    if getattr(opts, "randomization_seed", None) is None:
        for _seed_var in ("NIXON_SEED", "SEED"):
            try:
                _seed_raw = os.environ.get(_seed_var, "")
                if str(_seed_raw).strip() != "":
                    opts.randomization_seed = int(str(_seed_raw).strip())
                    break
            except Exception:
                continue

    # Phase-2 delivery: report resolved opt-level via log() (no behavior change).
    try:
        from obfuscator.opt_levels import describe as _opt_describe
        log("OPT", _opt_describe(opts.opt_level))
    except Exception as _opt_err:
        log("OPT", f"opt-level {getattr(opts, 'opt_level', '?')}: ({_opt_err})")
    _warn_all_dangling(opts)
    if getattr(opts, "pytoc", False):
        log("OPT", "PyTOC native-extension path requested (best-effort Cython build)")
    if getattr(opts, "pyinstaller_spec", False):
        log("OPT", "PyInstaller .spec generation requested (best-effort)")

    # Loader-emission features.  This pipeline emits a native binary and
    # no hybrid loader, so these flags cannot take effect here.  They are
    # reported as ignored rather than logged as if they had been applied:
    # a flag that silently does nothing is a lie in the help text.
    _LOADER_ONLY = (
        ("hwid", "hw-id string"),
        ("trial", "trial period"),
        ("vm_threshold", "VM-score threshold"),
        ("kod", "kill-on-detect"),
        ("hostguard", "hostguard snippet"),
        ("hwid_lock", "HWID-locked fallback"),
        ("hook_detector_plant_off", "audit-hook plant detector"),
        ("driver_check", "kernel-driver gate"),
        ("split_bootstrap", "split-bootstrap threshold key"),
        ("snapshot_off", "frozen-stdlib snapshot gate"),
        ("stdlib_verify_off", "stdlib function-audit gate"),
    )
    _ignored = []
    for _dest, _label in _LOADER_ONLY:
        _value = getattr(opts, _dest, None)
        if _value in (None, "", False):
            continue
        if _dest == "vm_threshold" and _value == 50.0:
            continue
        _ignored.append(_label)
    if _ignored:
        log("WARN", "These flags configure the HYBRID LOADER and are ignored "
                    "by this native pipeline: " + ", ".join(_ignored))
        log("WARN", "Use `python3 -m obfuscator.core.pipeline build` for the "
                    "loader build path.")
    if getattr(opts, "sign_key_env", ""):
        log("OPT", f"Artifact signing via env: {opts.sign_key_env}")
    if getattr(opts, "name_gate", False):
        log("OPT", "Runtime API name gate requested")
    if getattr(opts, "rename_internal", False):
        log("OPT", "Proven-internal method rename requested")
    if getattr(opts, "lowering", ""):
        log("OPT", f"Semantic lowering families: {opts.lowering}")
    if getattr(opts, "diagnostic", False):
        log("OPT", "DIAGNOSTIC BUILD (not for release)")
        try:
            from scripts.diagnostic import DiagClock as _DiagClock, banner as _diag_banner
            opts._diag_clock = _DiagClock()
            opts._diag_clock.mark("obfuscate")
            log("DIAG", _diag_banner().splitlines()[0])
        except Exception as _diag_err:
            log("DIAG", f"diagnostic init failed (non-fatal): {_diag_err}")
    if getattr(opts, "hook_detector_plant_off", False):
        log("OPT", "Audit-hook plant detector disabled (--no-audit-hook-plant)")
    if getattr(opts, "driver_check", False):
        log("OPT", "Kernel-driver gate baked into loader (--driver-check; also armable via NIXON_DRIVER_CHECK=1)")
    if getattr(opts, "split_bootstrap", False):
        log("OPT", "Split-bootstrap threshold key + fragmented decoder baked into loader (--split-bootstrap)")
    if getattr(opts, "snapshot_off", False):
        log("OPT", "Frozen-stdlib snapshot gate disabled (--no-snapshot)")
    if getattr(opts, "stdlib_verify_off", False):
        log("OPT", "Stdlib function-audit gate disabled (--no-stdlib-audit)")

    # =========================================================================
    # Stage 0: Pre-Flight Checks
    # =========================================================================

    if not stage_check_conflicts(opts):
        sys.exit(1)

    if not os.path.exists(opts.payload):
        log("ERROR", f"Payload not found: {opts.payload}")
        sys.exit(1)

    os.makedirs(BUILD_DIR, exist_ok=True)

    # Certificate collector
    certificate_collector = None
    if opts.emit_certificates or opts.embed_proof or opts.verify_preservation:
        from scripts.certificates import CertificateCollector
        certificate_collector = CertificateCollector(
            os.path.join(BUILD_DIR, "certificates")
        )

    # MBA validator
    mba_validator = None
    if opts.verify_mba:
        from scripts.validation.mba_validator import MBAValidator
        mba_validator = MBAValidator()
        opts._mba_validator = mba_validator

    base = os.path.splitext(os.path.basename(opts.payload))[0]
    obfuscated_name = f"{base}_obfuscated.py"
    # The staging file belongs in the build directory, not in the
    # repository root: the root is the user's working tree, and a
    # failed build used to leave its staging file there.
    os.makedirs(BUILD_DIR, exist_ok=True)
    obfuscated_output = opts.output or os.path.join(
        BUILD_DIR, f".build_tmp_{obfuscated_name}")
    obfuscated_output = os.path.abspath(obfuscated_output)
    # Output guard: -o outside the repo build dir overwrites silently
    # (audit: refuse absolute/escaping paths unless --force-output).
    if getattr(opts, "output", None):
        try:
            _inside = os.path.commonpath(
                [obfuscated_output, os.path.abspath(BUILD_DIR)])
            _ok = (_inside == os.path.abspath(BUILD_DIR))
        except Exception:
            _ok = False
        if not _ok and not getattr(opts, "force_output", False):
            log("ERROR", f"Refusing -o outside build dir: {obfuscated_output} "
                         "(use --force-output to override)")
            sys.exit(1)

    # Load Advanced Protection config from JSON (phase-2 feature matrix).
    # Fail-closed: a malformed/poisoned config aborts with a clean ERROR,
    # never a traceback and never a silently unprotected build.
    try:
        protection_cfg = load_advanced_protection_config(opts)
    except ConfigError as e:
        log("ERROR", "Refusing to build: %s" % e)
        sys.exit(1)
    # CLI disable beats config enable: the shadow-config union semantics
    # are additive by design (a config file can only turn things ON), but
    # an explicit --anti-rea-level off / --exclude rea.xxx is the user
    # saying "this must not ship". Subtract those families from the
    # config-derived feature set so the downstream phases cannot OR them
    # back to life.
    for _famname, _fam_on in (getattr(opts, "_rea_family_enabled", {}) or {}).items():
        if not _fam_on and _famname in protection_cfg.get("features", {}):
            protection_cfg["features"][_famname] = False
    opts._advanced_protection_cfg = protection_cfg

    # RESEARCH STATUS (2026-09-27): the following phases emit JSON sidecars
    # into BUILD_DIR that currently have ZERO downstream consumers (no
    # pipeline stage or runtime loader reads them back — verified by grep):
    #   per_exec_recompile → per_exec_recompile_config.json
    #   self_healing       → self_healing_config.json
    #   struct_randomization → struct_randomization_config.json
    #   micro_fragment     → micro_fragment_config.json
    #   poly_engine        → poly_engine_config.json
    #   temporal_keys      → temporal_key_config.json
    #   payload_dispersal  → payload_dispersal_config.json
    #   rolling_keys       → rolling_keys_config.json
    #   state_isa          → state_isa_config.json
    #   class_dispatch     → class_dispatch_config.json
    # They are kept as research-sidecar outputs (evidence/audit trail).
    # Do NOT wire them into the artifact path blindly — each needs a
    # consumer contract (schema + loader + test) first.

    # Protection Synthesis Engine (Feature 150).  This MUST run before the
    # protection stages: the apply path mutates opts (enabling protections
    # and flags), and for most of this file's history it was invoked near
    # the END of the pipeline, thousands of lines after the stages it
    # claimed to configure -- the mutations landed in a namespace nothing
    # downstream would ever read.  Degradation re-runs after application
    # so a synthesized feature whose stage is skipped stands down instead
    # of breaking the build.
    if opts.synthesis:
        log("SYNTHESIS", "Running protection synthesis engine...")
        try:
            stage_synthesis(opts)
            _degrade_unsupported_defaults(opts)
        except Exception as e:
            log("ERROR", f"Protection synthesis failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Protection synthesis not enabled (use --research synthesis)")

    # =========================================================================
    # Stage 0.5: Cost-Aware Protection Optimizer
    # =========================================================================
    optimizer_assignment = None
    if opts.optimize:
        log("OPTIMIZE", "Running protection cost optimizer...")
        try:
            import ast
            from scripts.optimizer import PROTECTION_COSTS
            from scripts.optimizer.profiler import FunctionProfiler
            from scripts.optimizer.cost_optimizer import CostOptimizer

            with open(opts.payload, encoding="utf-8") as f:
                source = f.read()
            tree = ast.parse(source)
            profiler = FunctionProfiler()
            functions = profiler.profile(tree)
            optimizer = CostOptimizer(
                max_overhead_pct=opts.max_cpu_overhead,
                max_size_mult=opts.max_size_mult,
                min_security=opts.min_security,
            )
            available = list(PROTECTION_COSTS.keys())
            optimizer_assignment = optimizer.optimize(functions, available)
            report = optimizer.generate_report(functions, optimizer_assignment)
            print(report)
            report_path = os.path.join(BUILD_DIR, 'optimizer_report.json')
            atomic_write(report_path, json.dumps({
                'assignment': {k: v for k, v in optimizer_assignment.items()},
                'budget': {
                    'max_cpu_overhead': opts.max_cpu_overhead,
                    'max_size_mult': opts.max_size_mult,
                    'min_security': opts.min_security,
                },
            }, indent=2))
            log("OPTIMIZE", f"Optimizer assigned protections for {len(functions)} functions")
            log("OPTIMIZE", f"Report → {report_path}")
        except Exception as e:
            log("ERROR", f"Optimizer failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Optimizer not enabled (use --optimize)")

    # =========================================================================
    # Stage 0.6: Function-Level Adaptive Protection
    # =========================================================================
    adaptive_decisions = None
    if opts.adaptive:
        log("CLASSIFIER", "Function-Level Adaptive Protection enabled")
        classifier = FunctionClassifier()
        selector = StrategySelector()
        with open(opts.payload, 'r', encoding='utf-8') as f:
            source = f.read()
        classifications = classifier.classify_from_source(source)
        adaptive_decisions = {}
        print()
        print(f"  {'='*58}")
        print("  Function-Level Adaptive Classification Report")
        print(f"  {'='*58}")
        # LA-360: the selected pass lists (vm_compile/jit_compile/
        # rop_compile/oram_compile) never execute -- there is no
        # per-function compile application machinery, and the adaptive
        # path below only unions ast_obfuscate booleans into global
        # pipeline options.  Report what SHIPS versus what is advisory
        # honestly instead of implying the full stack protects the
        # function.
        _APPLIED = {'ast_obfuscate'}
        for fn, category in sorted(classifications.items()):
            passes = selector.select(category)
            desc = selector.get_description(category)
            line = f"  [{category:18s}] {fn}"
            print(f"  {line:55s} → {desc}")
            applied = [p for p in passes if p in _APPLIED]
            advisory = [p for p in passes if p not in _APPLIED]
            if advisory:
                print(f"  {'':55s}   (advisory only, not applied: "
                      f"{', '.join(advisory)})")
            adaptive_decisions[fn] = {
                'category': category,
                'passes': passes,
                'applied_passes': applied,
                'advisory_only_passes': advisory,
                'integration_boundary': (
                    'advisory passes have no per-function application '
                    'machinery; only ast_obfuscate-derived global '
                    'protections ship') if advisory else '',
                'config': selector.get_config(category),
            }
        print(f"  {'='*58}")
        print(f"  Total: {len(classifications)} functions classified")
        print()
        report_path = os.path.join(BUILD_DIR, 'classification_report.json')
        atomic_write(report_path, json.dumps(adaptive_decisions, indent=2))
        log("CLASSIFIER", f"Classification report → {report_path}")

        # Item 46: Adaptive Protection — protect → benchmark → re-classify → re-protect
        if not opts.skip_obfuscate:
            log("ADAPTIVE", "Applying protections based on classification...")
            key_map = {
                'rename_vars': 'symbol_rename',
                'strip_metadata': 'strip_meta',
                'opaque_predicates': 'opaque_predicates',
                'mba_subs': 'mba_subs',
                'cfg_flatten': 'cfg_flatten',
                'bogus_exceptions': 'bogus_exceptions',
                'fragment_strings': 'fragment_strings',
            }
            pipeline_opts = {}
            for fn, decision in adaptive_decisions.items():
                config = decision.get('config', {})
                for layer_cfg in config.values():
                    if not isinstance(layer_cfg, dict):
                        continue
                    for cfg_key, cfg_val in layer_cfg.items():
                        if cfg_val and cfg_key in key_map:
                            pipeline_opts[key_map[cfg_key]] = True

            from obfuscator.core.pipeline import build_pipeline as _adapt_pipe
            _protected = _adapt_pipe(source, extra_options=pipeline_opts)
            # .replace('.py', ...) is a no-op on extensionless payloads,
            # which resolved to the payload path itself and OVERWROTE the
            # user's original source.  Adaptive output is an intermediate:
            # it belongs in BUILD_DIR, never beside the payload.
            _adapt_path = os.path.join(
                BUILD_DIR,
                os.path.splitext(os.path.basename(opts.payload))[0] + '_adaptive.py')
            with open(_adapt_path, 'w', encoding='utf-8') as f:
                f.write(_protected)
            log("ADAPTIVE", f"Protected → {_adapt_path}")

            try:
                from scripts.benchmark import AIBenchmark
                _bm = AIBenchmark()
                _bench_results = _bm.evaluate(opts.payload, _adapt_path)

                from scripts.benchmark.feedback import BenchmarkFeedbackAnalyzer
                _analyzer = BenchmarkFeedbackAnalyzer()
                _profile = _analyzer.analyze(_bench_results)

                reclassified = classifier.classify_from_source(_protected)
                log("ADAPTIVE", f"Re-classified {len(reclassified)} functions after protection")

                _control_ok, _control_reason = control_permitted(_bench_results)
                if not _control_ok:
                    log("SKIP", f"Adaptive rewrite disabled: {_control_reason}")
                else:
                    from obfuscator.adaptive_rewriter import AdaptiveRewriter
                    _rewriter = AdaptiveRewriter()
                    _rewritten = _rewriter.rewrite(_profile, _protected)
                    with open(_adapt_path, 'w', encoding='utf-8') as f:
                        f.write(_rewritten)
                    log("ADAPTIVE", f"Applied {len(_profile.recommended_actions)} adaptive rewrites ({_control_reason})")

                opts.payload = _adapt_path
            except Exception as ae:
                log("ADAPTIVE", f"Benchmark/re-classify/re-protect step failed: {ae}")
                import traceback
                traceback.print_exc()
    else:
        log("SKIP", "Adaptive protection not enabled (use --research adaptive)")

    # =========================================================================
    # Stage 0.7: Pre-Obfuscation AST Passes (Attention Poison, Decoy APIs)
    # =========================================================================
    if not opts.skip_obfuscate:
        preprocessed_payload = opts.payload
        if opts.attention_poison > 0:
            log("ATTENTION_POISON", f"Injecting attention poison with fan-out {opts.attention_poison}")
            try:
                import ast as _ap_ast
                from obfuscator.attention_poison import AttentionPoisonInjector
                with open(preprocessed_payload, encoding='utf-8') as _f:
                    _ap_src = _f.read()
                _ap_tree = _ap_ast.parse(_ap_src)
                _ap_injector = AttentionPoisonInjector(fan_out=opts.attention_poison)
                _ap_tree = _ap_injector.visit(_ap_tree)
                _ap_ast.fix_missing_locations(_ap_tree)
                _ap_out = _ap_ast.unparse(_ap_tree)
                # Pipeline intermediates belong in BUILD_DIR: writing
                # beside the user's payload pollutes the source tree.
                preprocessed_payload = os.path.join(
                    BUILD_DIR, os.path.basename(opts.payload) + ".attention_poison.py")
                with open(preprocessed_payload, "w", encoding='utf-8') as _f:
                    _f.write(_ap_out)
                log("ATTENTION_POISON", f"Written to {preprocessed_payload} (explosion ratio: {_ap_injector.explosion_ratio():.2f}x)")
            except Exception as _e:
                # Opt-in transform: reverting to the original payload ships an
                # untransformed build indistinguishable from success (audit:
                # fail-open transform). Enabled means required: fail the build.
                raise RuntimeError(
                    f"attention poison failed (explicitly enabled): {_e}") from _e
        if opts.decoy_apis:
            log("DECOY_APIS", f"Injecting {opts.decoy_api_count} decoy API functions")
            try:
                import ast as _da_ast
                from obfuscator.decoy_apis import SemanticDecoyApiInjector
                with open(preprocessed_payload, encoding='utf-8') as _f:
                    _da_src = _f.read()
                _da_tree = _da_ast.parse(_da_src)
                # Seed it: unseeded it uses secrets.SystemRandom(), which made
                # every level>=1 build different and no CI failure reproducible.
                _da_injector = SemanticDecoyApiInjector(
                    count=opts.decoy_api_count, seed=getattr(opts, 'seed', None))
                _da_tree = _da_injector.inject(_da_tree)
                _da_ast.fix_missing_locations(_da_tree)
                _da_out = _da_ast.unparse(_da_tree)
                _da_path = os.path.join(
                    BUILD_DIR,
                    os.path.basename(opts.payload) + ".decoy.py")
                with open(_da_path, "w", encoding='utf-8') as _f:
                    _f.write(_da_out)
                preprocessed_payload = _da_path
                log("DECOY_APIS", f"Written to {preprocessed_payload}")
            except Exception as _e:
                raise RuntimeError(
                    f"decoy api injection failed (explicitly enabled): {_e}") from _e

    # =========================================================================
    # Stage 1: AST Obfuscation
    # =========================================================================

    if not opts.skip_obfuscate:
        try:
            stage_obfuscate(preprocessed_payload, obfuscated_output, opts)
        except RuntimeError as e:
            log("ERROR", f"Obfuscation failed: {e}")
            sys.exit(1)

        # Record certificate for obfuscation phase with real Z3 equivalence check
        if certificate_collector is not None:
            with open(preprocessed_payload, encoding='utf-8') as f:
                orig_src = f.read()
            with open(obfuscated_output, encoding='utf-8') as f:
                obf_src = f.read()
            try:
                import ast
                # Do NOT re-import SMTValidator here. A function-local import
                # binds the name as a local of main() for the whole function, so
                # the `--validate` block below (line ~1426), which runs when
                # certificate_collector is None and this branch did not execute,
                # raised UnboundLocalError -- caught by the surrounding
                # `except Exception` and logged as "Validation error". The net
                # effect was that --validate never validated anything and the
                # build reported success anyway. The module-level import at the
                # top of this file is the binding to use.
                from irgen.compile import compile_py_to_ir
                tree = ast.parse(orig_src)
                ir_module = compile_py_to_ir(obf_src)
                validator = SMTValidator(timeout_ms=30000)
                result = validator.validate(tree, ir_module, "obfuscation")
                smt_result = {"equivalent": result.equivalent, "error": result.error}
            except Exception as e:
                smt_result = {"equivalent": None, "note": "SMT validation unavailable, marking uncertain", "error": str(e)}
            cert = certificate_collector.record(
                pass_name="obfuscation",
                input_data=orig_src,
                output_data=obf_src,
                smt_result=smt_result,
                duration_ms=0.0,
            )
            log("CERT", f"Recorded certificate: {cert.pass_name} ({cert.input_hash[:12]}...)")

        # SMT Validation: check semantic equivalence after obfuscation
        if opts.validate:
            log("VALIDATE", "Running SMT semantic validation...")
            try:
                import ast as _ast_val
                from irgen.compile import compile_py_to_ir
                from scripts.validation.mba_validator import MBAValidator

                with open(opts.payload, encoding='utf-8') as f:
                    orig_source = f.read()

                validator = SMTValidator(timeout_ms=30000)
                with open(obfuscated_output, encoding='utf-8') as f:
                    obf_source = f.read()
                obf_ir = compile_py_to_ir(obf_source)

                result = validator.validate_source_vs_ir(orig_source, obf_ir)

                if result.equivalent is True:
                    log("VALIDATE", f"PASS: {result.function_name} "
                        f"({result.duration_ms:.1f}ms)")
                elif result.equivalent is None:
                    # The translator declined to model this payload (an
                    # unmodelable constant, a multi-block CFG, a construct it
                    # does not support).  That is uncertainty, not a
                    # refutation: aborting here made --validate fail kill
                    # every build whose payload it could not model, with an
                    # empty counterexample.  Record it and carry on.
                    log("VALIDATE", f"DECLINED: {result.function_name} "
                        f"({result.error or 'not modelled'})")
                else:
                    ce = result.check_result.counterexample if result.check_result else {}
                    log("VALIDATE", f"FAIL: {result.function_name} "
                        f"counterexample={ce}")
                    if opts.validate_fail:
                        log("VALIDATE", "Aborting build due to --validate-fail")
                        sys.exit(1)
                    if result.error:
                        log("VALIDATE", f"Error: {result.error}")

                # MBA validation: verify that MBA substitutions preserve semantics
                if opts.verify_mba and mba_validator is not None:
                    orig_tree = _ast_val.parse(orig_source)
                    obf_tree = _ast_val.parse(obf_source)
                    mba_validations = 0
                    mba_passed = 0
                    for orig_fn, obf_fn in zip(
                        [n for n in _ast_val.walk(orig_tree) if isinstance(n, _ast_val.FunctionDef)],
                        [n for n in _ast_val.walk(obf_tree) if isinstance(n, _ast_val.FunctionDef)],
                    ):
                        try:
                            vresult = mba_validator.validate(orig_fn, obf_fn)
                            mba_validations += 1
                            # validate() returns a plain bool; the earlier
                            # .equivalent attribute access raised AttributeError
                            # into the surrounding except on every pair, so MBA
                            # verification silently never ran (audit F3).
                            if vresult:
                                mba_passed += 1
                        except Exception as _mba_err:
                            log("VALIDATE", f"MBA validation error on function pair: {_mba_err}")
                    log("VALIDATE", f"MBA validation: {mba_passed}/{mba_validations} functions equivalent")
            except Exception as e:
                log("VALIDATE", f"Validation error: {e}")
    else:
        log("SKIP", "Obfuscation skipped")
        shutil.copy2(opts.payload, obfuscated_output)

    # =========================================================================
    # Stage 1.5: Adversarial Injection (dead code + prompt injection)
    # =========================================================================

    if not opts.skip_obfuscate:
        adv_inj_output = os.path.join(
            BUILD_DIR, f".build_tmp_adv_{obfuscated_name}")
        stage_adversarial_injection(obfuscated_output, adv_inj_output, opts)
        if os.path.exists(adv_inj_output):
            shutil.copy2(adv_inj_output, obfuscated_output)
            os.remove(adv_inj_output)

    # =========================================================================
    # Stage 1.6: Provenance Poisoning
    # =========================================================================

    if not opts.skip_obfuscate:
        if any([
            opts.provenance_poison,
            opts.poison_call_graph,
            opts.poison_apis,
            opts.poison_protocols,
            opts.poison_paths,
            opts.poison_imports,
            opts.poison_level,
        ]):
            poison_input = obfuscated_output
            stage_provenance_poison(poison_input, obfuscated_output, opts)
        else:
            log("SKIP", "Provenance poisoning disabled by the anti-REA gate (selective control: --exclude rea.poison)")
    else:
        log("SKIP", "Provenance poisoning skipped (not enabled)")

    # =========================================================================
    # Stage 1.6b: Speculation Obfuscation (Item 123, AST-level)
    # =========================================================================
    if opts.speculation_obfuscation and not opts.skip_obfuscate:
        log("SPECULATION", "Applying speculation obfuscation...")
        try:
            from obfuscator.speculation_obfuscation import obfuscate_with_speculation
            with open(obfuscated_output, encoding='utf-8') as f:
                source = f.read()
            spec_source = obfuscate_with_speculation(source, seed=opts.randomization_seed or 0xCAFEBABE)
            with open(obfuscated_output, "w", encoding='utf-8') as f:
                f.write(spec_source)
            log("SPECULATION", "Speculation obfuscation applied successfully")
        except Exception as e:
            log("ERROR", f"Speculation obfuscation failed: {e}")

    # =======================================================================
    # Stage 1.7: Multi-Agent Deception Storylines
    # =======================================================================

    # Stages 1.7-1.10 were indented one level too deep, which nested them
    # inside the `if opts.speculation_obfuscation` block above: the
    # multi-agent deception, LLM-fingerprint, reasoning-trap and
    # function-intent passes only ran when --transforms speculation was
    # also enabled, and were silently inert otherwise -- including on a
    # default maximum anti-REA build, which arms them. They are gated by
    # their own flags and by skip_obfuscate, nothing else.
    if not opts.skip_obfuscate:
        if opts.multi_agent_deception:
            log("STORYLINES", "Injecting multi-agent deception storylines...")
            try:
                import ast as _ast
                from scripts.provenance.poisoner import ProvenancePoisoner
                from scripts.provenance.storylines import get_all_storylines

                with open(obfuscated_output, encoding='utf-8') as f:
                    _source = f.read()
                _tree = _ast.parse(_source)
                _poisoner = ProvenancePoisoner()
                storyline_names = [sl["name"] for sl in get_all_storylines()[:opts.storyline_count]]
                _tree = _poisoner.poison_with_storylines(_tree, storyline_names)
                with open(obfuscated_output, "w", encoding='utf-8') as f:
                    f.write(_ast.unparse(_tree))
                log("STORYLINES", f"Injected {len(storyline_names)} storylines")
            except Exception as e:
                log("ERROR", f"Storyline injection failed: {e}")
        else:
            log("SKIP", "Multi-agent deception disabled by the anti-REA gate (selective control: --exclude rea.multi-agent)")

        # ===================================================================
        # Stage 1.8: LLM Fingerprint Embedding (Item 73)
        # ===================================================================

        if opts.llm_fingerprint:
            log("LLM_FINGERPRINT", f"Embedding fingerprint for model: {opts.fingerprint_model}")
            try:
                import ast as _ast_fp
                from obfuscator.llm_fingerprint import LLMFingerprinter

                with open(obfuscated_output, encoding='utf-8') as f:
                    _src_fp = f.read()
                _tree_fp = _ast_fp.parse(_src_fp)
                # Honour --seed so a build can be reproduced exactly. With no
                # seed the injector used secrets.randbits(32), which is why two
                # identical commands produced different artefacts and a CI
                # failure could never be rebuilt locally.
                _fp = LLMFingerprinter(seed=(opts.seed if getattr(opts, 'seed', None) is not None
                                             else secrets.randbits(32)))
                _tree_fp = _fp.embed_fingerprint(_tree_fp, opts.fingerprint_model)
                with open(obfuscated_output, "w", encoding='utf-8') as f:
                    f.write(_ast_fp.unparse(_tree_fp))
                log("LLM_FINGERPRINT", f"Fingerprint embedded: {opts.fingerprint_model}")
            except Exception as e:
                log("ERROR", f"LLM fingerprinting failed: {e}")
        else:
            log("SKIP", "LLM fingerprinting not enabled (use --research llm-fingerprint)")

        # ===================================================================
        # Stage 1.9: Reasoning-Loop Traps (Item 75)
        # ===================================================================

        if opts.reasoning_traps:
            log("REASONING_TRAPS", f"Injecting reasoning traps with depth {opts.trap_depth}")
            try:
                import ast as _ast_rt
                from obfuscator.reasoning_traps import ReasoningLoopInjector

                with open(obfuscated_output, encoding='utf-8') as f:
                    _src_rt = f.read()
                _tree_rt = _ast_rt.parse(_src_rt)
                _ri = ReasoningLoopInjector(seed=_stage_seed(opts, "reasoning-traps"))
                _tree_rt = _ri.inject_loop(_tree_rt, depth=opts.trap_depth)
                with open(obfuscated_output, "w", encoding='utf-8') as f:
                    f.write(_ast_rt.unparse(_tree_rt))
                log("REASONING_TRAPS", "Trap functions injected")
            except Exception as e:
                log("ERROR", f"Reasoning traps failed: {e}")
        else:
            log("SKIP", "Reasoning traps disabled by the anti-REA gate (selective control: --exclude rea.traps)")

        # ===================================================================
        # Stage 1.10: Function Intent Obfuscation (Item 78)
        # ===================================================================

        if opts.function_intent:
            log("FUNCTION_INTENT", "Obfuscating function intent...")
            try:
                import ast as _ast_fi
                from obfuscator.function_intent import FunctionIntentObfuscator

                with open(obfuscated_output, encoding='utf-8') as f:
                    _src_fi = f.read()
                _tree_fi = _ast_fi.parse(_src_fi)
                _fio = FunctionIntentObfuscator(seed=_stage_seed(opts, "function-intent"))
                _tree_fi = _fio.obfuscate_intent(_tree_fi)
                with open(obfuscated_output, "w", encoding='utf-8') as f:
                    f.write(_ast_fi.unparse(_tree_fi))
                log("FUNCTION_INTENT", f"Renamed {len(_fio.get_name_map())} functions")
            except Exception as e:
                log("ERROR", f"Function intent obfuscation failed: {e}")
        else:
            log("SKIP", "Function intent obfuscation not enabled (use --transforms function-intent)")

    # =========================================================================
    # Stage 2: Advanced Protection — Classification Pass
    # =========================================================================
    classifications = None
    if opts.classify or protection_cfg.get("enabled", False):
        classifications = stage_classify(opts.payload, protection_cfg)
        if classifications:
            log("CLASSIFY", f"Summary: {len(classifications)} functions classified")
        else:
            log("CLASSIFY", "Summary: no functions classified (empty result)")
    else:
        log("SKIP", "Classification pass skipped")

    # =========================================================================
    # Stage 2a: Adaptive Classifier Loop
    # =========================================================================

    # NOTE: the provenance/dataflow/adaptive passes below operate on a
    # BUILD_DIR scratch copy of the payload, NEVER on opts.payload itself
    # (earlier revisions clobbered the user's source file in place). They
    # run AFTER stage_obfuscate, so their outputs are diagnostic sidecars
    # only and are NOT fed back into the artifact pipeline — in particular,
    # stage_dataflow_obfuscation emits references to _affine_enc without a
    # definition, so feeding its output downstream would break artifacts.
    _sidecar_src = os.path.join(BUILD_DIR, "sidecar_payload.py")
    try:
        shutil.copy2(opts.payload, _sidecar_src)
        log("SIDECAR", f"Scratch copy for diagnostic passes: {_sidecar_src}")
    except OSError as e:
        log("ERROR", f"Sidecar scratch copy failed: {e}")
        _sidecar_src = None

    if opts.adaptive_classifier_loop:
        if _sidecar_src is not None:
            stage_adaptive_classifier_loop(_sidecar_src, opts)
        else:
            log("SKIP", "Adaptive classifier loop skipped (no scratch copy)")
    else:
        log("SKIP", "Adaptive classifier loop not enabled (use --research adaptive-classifier-loop)")

    # =========================================================================
    # Stage 2b: Provenance Removal
    # =========================================================================
    provenance_replace = opts.provenance_replace or (
        protection_cfg.get("enabled", False) and
        protection_cfg.get("features", {}).get("provenance_removal", False)
    )
    if provenance_replace:
        if _sidecar_src is not None:
            stage_provenance_removal(
                _sidecar_src, protection_cfg,
                replace_mode=opts.provenance_replace
            )
        else:
            log("SKIP", "Provenance removal skipped (no scratch copy)")
    else:
        log("SKIP", "Provenance removal skipped (not enabled)")

    # =========================================================================
    # Stage 2c: Data-Flow Obfuscation
    # =========================================================================

    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("dataflow_obfuscation", False):
        if _sidecar_src is not None:
            stage_dataflow_obfuscation(_sidecar_src, protection_cfg)
        else:
            log("SKIP", "Data-flow obfuscation skipped (no scratch copy)")
    else:
        log("SKIP", "Data-flow obfuscation skipped (not enabled)")

    # =========================================================================
    # Stage 2d: Config Generation
    # =========================================================================

    stage_generate_config(opts)

    # =========================================================================
    # Stage 2e: Payload Header Generation
    # =========================================================================
    if opts.generate_payload_h:
        stage_generate_payload_h(obfuscated_output, opts)
    else:
        log("SKIP", "payload.h generation skipped")

    ir_module = None

    # Pipeline paths
    ir_output = os.path.join(BUILD_DIR, "program.ir")
    obj_output = os.path.join(BUILD_DIR, "program.o")
    enc_output = os.path.join(BUILD_DIR, "encrypted.o")
    manifest_output = os.path.join(BUILD_DIR, "manifest.json")

    # =========================================================================
    # Stage 2c: Advanced Protection — Variant Pool (pre-IR injection)
    # =========================================================================
    # Variants are Python-level transforms: they must run BEFORE irgen so the
    # seeded selection lands in obfuscated_output and actually reaches the IR
    # and the shipped artifact. The previous post-IR position both crashed on
    # LLVM text (ir_output is not Python) and, where irgen was skipped, ran on
    # the raw payload instead of the obfuscated intermediate — either way the
    # protection could never reach an artifact.
    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("variant_pool", False):
        stage_variant_pool(obfuscated_output, protection_cfg)
    else:
        log("SKIP", "Variant pool skipped (not enabled)")

    # =========================================================================
    # Stage 3: IR Compilation (Python AST to intermediate representation)
    # =========================================================================

    _diag_mark(opts, "irgen")
    if not opts.skip_irgen:
        stage_ir_compile(obfuscated_output, ir_output)

        # Line audit LA-258: the stage wrote IR TEXT and discarded the
        # module object, so `ir_module` stayed None unless the unrelated
        # preservation branch happened to run -- and --verify coverage-map
        # then hit the explicit "No IR module available" skip even though
        # the IR stage ran.  The requested verification silently did not
        # happen while the build succeeded.  Compile the module in-process
        # from the same input the stage compiles, so downstream consumers
        # (coverage map, VM/kernel stages) can actually use it.  Failure
        # here fails closed in step with the stage itself: emitting IR
        # text while being unable to represent it in-process is a pipeline
        # inconsistency, not a degradation.
        try:
            from irgen.compile import compile_py_to_ir as _cpti
            with open(obfuscated_output, encoding="utf-8") as _ir_src_fh:
                ir_module = _cpti(_ir_src_fh.read())
        except Exception as _ir_mod_exc:
            raise SystemExit(
                "IR stage wrote program.ir but in-process compilation of "
                "the same input failed: %s; refusing to continue with "
                "verification consumers silently starved" % (_ir_mod_exc,))

        # Preservation check: AST -> IR
        if opts.verify_preservation:
            log("PRESERVATION", "Checking AST -> IR semantic preservation...")
            try:
                from scripts.preservation.stage_ast_ir import check_ast_ir
                import ast as py_ast
                with open(opts.payload, encoding='utf-8') as f:
                    source = f.read()
                tree = py_ast.parse(source)
                from irgen.compile import compile_py_to_ir
                ir_module = compile_py_to_ir(source)
                result = check_ast_ir(tree, ir_module)
                status = "PASS" if result.passed else "FAIL"
                log("PRESERVATION", f"  AST->IR: {status} ({result.duration_ms:.1f}ms)")
                if certificate_collector is not None:
                    certificate_collector.record(
                        pass_name="preservation_ast_ir",
                        input_data=source,
                        output_data=str(ir_module),
                        smt_result={"equivalent": result.passed},
                        duration_ms=result.duration_ms,
                    )
            except Exception as e:
                log("PRESERVATION", f"  AST->IR Error: {e}")
    else:
        log("SKIP", "IR compilation skipped")

    # =========================================================================
    # Stage 3a: Semantic Leakage Metric (Feature 152)
    # =========================================================================
    if opts.semantic_leakage:
        log("LEAKAGE", "Semantic leakage measurement enabled")
        try:
            from irgen.compile import compile_py_to_ir
            with open(opts.payload, encoding='utf-8') as f:
                _orig_source = f.read()
            with open(obfuscated_output, encoding='utf-8') as f:
                _obf_source = f.read()
            original_ir = compile_py_to_ir(_orig_source)
            obfuscated_ir = compile_py_to_ir(_obf_source)
            leakage_report = stage_leakage(opts, original_ir, obfuscated_ir)
            if leakage_report is not None:
                log("LEAKAGE", f"Summary: SLI={leakage_report.overall_sli:.2f}/100")
        except Exception as e:
            log("LEAKAGE", f"Error computing semantic leakage: {e}")
    else:
        log("SKIP", "Semantic leakage measurement not enabled (use --verify semantic-leakage)")

    # =========================================================================
    # Stage 3b: Semantic Watermarking (on IR)
    # =========================================================================
    if opts.watermark:
        log("WATERMARK", f"Embedding semantic watermark: '{opts.watermark}'")
        try:
            from scripts.watermark.semantic_watermark import embed_watermark, verify_watermark
            from irgen.compile import compile_py_to_ir, ir_module_to_text

            # The watermark must embed into the OBFUSCATED artifact's IR,
            # not the original payload's: stage_ir_compile built ir_output
            # from obfuscated_output, and recompiling the plaintext input
            # here used to overwrite it -- silently discarding every
            # obfuscation layer for the entire native/LLVM path.
            with open(obfuscated_output, encoding='utf-8') as f:
                payload_source = f.read()

            module = compile_py_to_ir(payload_source)
            module = embed_watermark(module, opts.watermark)

            wm_text = ir_module_to_text(module)

            if not opts.skip_irgen:
                wm_ir_output = ir_output.replace(".ir", "_wm.ir")
                atomic_write(wm_ir_output, wm_text)
                log("WATERMARK", f"Watermarked IR written to {wm_ir_output}")
                atomic_write(ir_output, wm_text)
                log("WATERMARK", f"Replaced {ir_output} with watermarked IR")
            else:
                wm_ir_output = os.path.join(BUILD_DIR, "program_wm.ir")
                atomic_write(wm_ir_output, wm_text)
                log("WATERMARK", f"Watermarked IR written to {wm_ir_output}")

            if opts.verify_watermark:
                if verify_watermark(module, opts.watermark):
                    log("WATERMARK", "Watermark verification: PASSED")
                else:
                    log("WATERMARK", "Watermark verification: FAILED")
                    sys.exit(1)
        except Exception as e:
            # --watermark is an explicit opt-in: a failing embed must fail
            # the build rather than ship an unwatermarked artifact behind
            # an ERROR log that looks identical to success in the output
            # (audit F9, driver layer).
            raise RuntimeError(f"watermark embedding failed (explicitly enabled): {e}") from e
    else:
        log("SKIP", "Semantic watermarking not enabled (use --watermark)")

    # =========================================================================
    # Stage 3d: Advanced Protection — Watermark Embedding (on IR)
    # =========================================================================
    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("watermarking", False):
        if not opts.skip_irgen:
            stage_watermark_embedding(ir_output, protection_cfg)
        else:
            log("SKIP", "Watermark embedding skipped (requires IR; --skip irgen set)")
    else:
        log("SKIP", "Watermark embedding skipped (not enabled)")

    # =========================================================================
    # Stage 3e: Advanced Protection — Semantic Fragmentation (on IR)
    # =========================================================================
    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("semantic_fragmentation", False):
        # LA-257: this stage used to be the entire implementation -- a log
        # line reading "would run here on IR" -- while both config tables
        # enabled the feature, so every default build claimed a protection
        # that did not exist.  Correct LLVM-level function fragmentation
        # needs SSA-aware outlining (dominance, phi repair); a textual
        # approximation would emit invalid IR and break the downstream
        # native link.  Until a real implementation lands, enabling the
        # feature must fail the build rather than ship an artefact behind
        # a false protection claim.
        raise SystemExit(
            "semantic_fragmentation is enabled in the protection config but "
            "has no implementation: the build refuses to ship an artefact "
            "whose manifest claims a protection that does not exist.  Set "
            "shadow_compiler irgen/extras semantic_fragmentation to false.")
    else:
        log("SKIP", "Semantic fragmentation skipped (not enabled)")

    # =========================================================================
    # Stage 3f: FHE-VM Compilation
    # =========================================================================

    if opts.fhe_vm:
        from scripts.stages.stage_fhe_vm import stage_fhe_vm
        stage_fhe_vm(opts, ir_module if not opts.skip_irgen and ir_module is not None else None)

    # =========================================================================
    # Stage 3g: IO Research (Approximate Indistinguishability Obfuscation)
    # =========================================================================

    if opts.io_research:
        stage_io_research(opts)

    # =========================================================================
    # Stage 3h: Kernel-Assisted Execution Research
    # =========================================================================

    if opts.kernel_assist:
        stage_kernel_assist(opts, ir_module if not opts.skip_irgen else None)

    # =========================================================================
    # Stage 4: LLVM Codegen
    # =========================================================================
    _diag_mark(opts, "llvmgen")
    if not opts.skip_llvmgen:
        stage_llvm_codegen(ir_output if not opts.skip_irgen else obfuscated_output, obj_output)

        # Preservation check: IR -> LLVM
        if opts.verify_preservation and not opts.skip_irgen:
            log("PRESERVATION", "Checking IR -> LLVM semantic preservation...")
            try:
                from scripts.preservation.stage_ir_llvm import check_ir_llvm
                from llvmgen.lower import lower_ir_to_llvm
                with open(ir_output, encoding='utf-8') as f:
                    ir_text = f.read()
                from irgen.compile import compile_py_to_ir
                with open(opts.payload, encoding='utf-8') as f:
                    source = f.read()
                ir_module = compile_py_to_ir(source)
                llvm_ir = lower_ir_to_llvm(ir_text)
                result = check_ir_llvm(ir_module, llvm_ir)
                status = "PASS" if result.passed else "FAIL"
                log("PRESERVATION", f"  IR->LLVM: {status} ({result.duration_ms:.1f}ms)")
                if certificate_collector is not None:
                    certificate_collector.record(
                        pass_name="preservation_ir_llvm",
                        input_data=ir_text,
                        output_data=llvm_ir,
                        smt_result={"equivalent": result.passed},
                        duration_ms=result.duration_ms,
                    )
            except Exception as e:
                log("PRESERVATION", f"  IR->LLVM Error: {e}")
    else:
        log("SKIP", "LLVM codegen skipped")

    # =========================================================================
    # Stage 4b: ROP Compile (alternative to LLVM codegen for crown jewels)
    # -------------------------------------------------------------------------
    # TWO ROP compilers coexist (documented, both tested — NOT duplicates):
    # - stage_rop_compile() above uses irgen.rop_compiler.RopFunctionCompiler
    #   (needs a reference ELF binary for real gadgets; sys.exit(1) when the
    #   config lacks reference_binary — binary-gated path).
    # - The block below uses scripts.rop.rop_compiler (GadgetFinder +
    #   RopCompiler + PayloadDisperser): synthetic gadget DB, works on any
    #   payload's first FunctionDef, emits build/rop_runtime.c. This is the
    #   default --rop path.
    # =========================================================================
    rop_cfg = {}
    if os.path.exists(DEFAULT_CONFIG):
        with open(DEFAULT_CONFIG, "r", encoding='utf-8') as f:
            default = json.load(f)
        rop_cfg = default.get("shadow_compiler", {}).get("llvmgen", {}).get("rop", {})
    if rop_cfg.get("enabled", False) or opts.rop:
        rop_output = os.path.join(BUILD_DIR, "rop_chain.bin")
        _rop_status = stage_rop_compile(ir_output, rop_output, rop_cfg)
        if isinstance(_rop_status, dict):
            log("ROP", f"Status: ok={_rop_status.get('ok')} ({_rop_status.get('reason', 'n/a')})")
        elif _rop_status is not None:
            log("ROP", f"Status: {_rop_status}")
        # Generate runtime C source using rop_exec.h
        try:
            rop_runtime_path = os.path.join(BUILD_DIR, "rop_runtime.c")
            rop_key = secrets.token_bytes(32)
            from scripts.rop.rop_compiler import GadgetFinder, RopCompiler, PayloadDisperser
            finder = GadgetFinder()
            finder.find_gadgets()
            compiler = RopCompiler(finder=finder)
            import ast as _ast_rop
            # Line audit LA-278: this path used to parse opts.payload --
            # the UNOBFUSCATED input -- and compile only the first
            # top-level FunctionDef before breaking.  The protected
            # artifact's functions are the correct input, and coverage
            # must honour the target_functions config (falling back to
            # every top-level function), matching stage_rop_compile.
            _rop_input = obfuscated_output if os.path.isfile(obfuscated_output) else None
            if _rop_input is None:
                raise SystemExit(
                    "ROP runtime generation requires the obfuscated "
                    "intermediate, but none exists -- refusing to compile "
                    "pre-obfuscation plaintext functions")
            with open(_rop_input, encoding='utf-8') as f:
                _src_rop = f.read()
            _tree_rop = _ast_rop.parse(_src_rop)
            _target_fns = set(rop_cfg.get("target_functions") or [])
            _rop_fns = [
                fn for fn in _tree_rop.body
                if isinstance(fn, _ast_rop.FunctionDef)
                and (not _target_fns or fn.name in _target_fns or "*" in _target_fns)
            ]
            if not _rop_fns:
                log("ERROR", "ROP runtime generation: no target functions found in the protected source")
            _rop_written = 0
            for fn in _rop_fns:
                chain = compiler.compile(fn)
                disperser = PayloadDisperser()
                # obfuscated function names are frequently non-ASCII --
                # they cannot go into a filename verbatim.
                _safe = "".join(
                    ch if (ch.isascii() and ch.isalnum()) else "_"
                    for ch in fn.name) or "fn"
                _fn_rt = (rop_runtime_path if len(_rop_fns) == 1
                          else rop_runtime_path.replace(
                              ".c", "_%s.c" % _safe))
                # X3: indirection-table dispersion is the default
                # strengthening.  disperse() cannot re-space a chain
                # (position-sensitive entries — the honest
                # NotImplementedError path); routing control-flow
                # entries through a jmp-thunk table disperses the
                # chain's byte signature without breaking semantics.
                # Config escape hatch: rop.indirection=false restores
                # the spacing-passthrough + plain runtime source.
                if rop_cfg.get("indirection", True):
                    indirected = disperser.remap_through_indirection_table(chain)
                    disperser.save_indirected_runtime_source(
                        indirected, rop_key, _fn_rt)
                    log("ROP", f"Indirected runtime source written to {_fn_rt} "
                               f"({len(chain.entries)} entries, "
                               f"{len(indirected.slot_map)} indirected)")
                else:
                    dispersed = disperser.disperse(chain)
                    disperser.save_runtime_source(dispersed, rop_key, _fn_rt)
                    log("ROP", f"Runtime source written to {_fn_rt} ({len(chain.entries)} gadgets)")
                _rop_written += 1
            log("ROP", f"Runtime sources written for {_rop_written}/{len(_rop_fns)} functions")
        except Exception as e:
            log("ERROR", f"ROP runtime source generation failed: {e}")
    else:
        log("SKIP", "ROP compile skipped (not enabled)")

    # =========================================================================
    # Stage 4.9: Entropy Flatten (operates on pre-encryption ELF object file)
    # =========================================================================
    # Line audit LA-269: this stage used to run AFTER encryption and
    # preferentially rewrite program.o -- so encrypted.o still contained
    # the unflattened bytes and the advertised protection never reached
    # the shipped artifact (or, when the object was absent, it selected
    # the encrypted blob, which is not an ELF input and failed the stage's
    # own magic check).  It now runs BEFORE encryption so the flattened
    # bytes are what actually get encrypted, and never selects the
    # encrypted output as input.
    _ef_config = {}
    if os.path.exists(DEFAULT_CONFIG):
        try:
            with open(DEFAULT_CONFIG, "r", encoding='utf-8') as _f:
                _ef_config = json.load(_f).get("shadow_compiler", {}).get("encrypt", {})
        except (json.JSONDecodeError, KeyError):
            _ef_config = {}
    ef_enabled = _ef_config.get("entropy_flatten", {}).get("enabled", False)
    if ef_enabled:
        if os.path.exists(obj_output):
            stage_entropy_flatten(obj_output, obj_output, _ef_config)
        elif getattr(opts, "skip_llvmgen", False):
            log("SKIP", "Entropy flatten skipped: no ELF object exists because llvmgen was explicitly skipped")
        else:
            log("ERROR", "Entropy flatten enabled in config but no ELF object available; the protection cannot reach the artifact")

    # =========================================================================
    # Stage 5: Encrypt Binary (post-link encryption)
    # =========================================================================
    _diag_mark(opts, "encrypt")
    if not opts.skip_encrypt:
        stage_encrypt_binary(obj_output if not opts.skip_llvmgen else ir_output, enc_output)
    else:
        log("SKIP", "Encryption skipped")

    # =========================================================================
    # Stage 5.6: MicroJIT — Polymorphic Reassembly
    # =========================================================================

    _microjit_on = (opts.microjit
                    or protection_cfg.get("features", {}).get("microjit", True))
    jit_config_path = os.path.join(BUILD_DIR, "microjit_config.json")
    if _microjit_on and not opts.skip_encrypt:
        # The polymorphic .text rewrite is applied in-band by the encrypt
        # stage on the plaintext before AEAD sealing (encrypt_binary's
        # enable_microjit default is on; stage04 only passes
        # --no-microjit when this same config flag disables it).  There is
        # nothing left to transform here: .text is ciphertext by now.
        log("MICROJIT", "Polymorphic .text rewrite applied inside Stage 5 "
                        "encryption (pre-seal, seeded from the build seed)")
        atomic_write(jit_config_path, json.dumps(
            {"enabled": True, "applied_in": "encrypt-stage"}, indent=2))
        log("MICROJIT", f"Config written to {jit_config_path}")
    elif _microjit_on:
        # MicroJIT is not a standalone post-pass over ciphertext, nor a
        # plaintext-object mutation outside the encryption pipeline.  Its
        # semantic insertion point is INSIDE Stage 5: rewrite the plaintext
        # .text immediately before AEAD sealing, so the decryptor restores the
        # transformed bytes.  With encrypt skipped there is no encrypt-phase
        # artifact for that insertion point.  In the common skip combination
        # (--skip llvmgen encrypt) there is no ELF at all; trying to open
        # build/encrypted.o here made an explicitly unencrypted obfuscation-only
        # build fail.  Skip honestly and record the reason instead of either
        # fabricating success or treating a missing artifact as a phase error.
        log("SKIP", "MicroJIT skipped: encrypt phase is disabled; the .text "
                    "rewrite is defined only inside encryption before AEAD sealing")
        atomic_write(jit_config_path, json.dumps(
            {"enabled": True,
             "applied": False,
             "skipped_reason": "encrypt phase disabled"}, indent=2))
        log("MICROJIT", f"Config written to {jit_config_path}")
    else:
        atomic_write(jit_config_path, json.dumps(
            {"enabled": False}, indent=2))
        log("SKIP", "MicroJIT not enabled")

    # =========================================================================
    # Item 58: Environmental Poly-Engine
    # =========================================================================
    if opts.poly_engine:
        log("POLY_ENGINE", "Running poly-engine phase (Item 58)...")
        try:
            stage_poly_engine(opts.payload, opts)
        except Exception as e:
            log("ERROR", f"Poly-engine failed: {e}")
    else:
        log("SKIP", "Poly-engine not enabled (use --research poly-engine)")

    # =========================================================================
    # Item 50: Micro-Fragment Execution
    # =========================================================================

    if opts.micro_fragment:
        log("MICRO_FRAGMENT", "Applying micro-fragment execution (Item 50)...")
        try:
            with open(obfuscated_output, encoding="utf-8") as f:
                _code = f.read()
            stage_micro_fragment(_code, opts)
        except Exception as e:
            # Opted-in explicitly via --research micro-fragment: a failed
            # validation must fail the build, not log and ship green.
            raise RuntimeError(
                f"micro-fragment stage failed (explicitly enabled): {e}") from e
    else:
        log("SKIP", "Micro-fragment execution not enabled (use --research micro-fragment)")

    # =========================================================================
    # Micro-JIT Fragment Reassembly: decrypt -> execute -> wipe
    # =========================================================================

    if opts.fragment or protection_cfg.get("features", {}).get("fragment_reassembly", False):
        log("FRAGMENT", "Applying micro-JIT fragment reassembly...")
        fragment_size = opts.fragment_size
        frag_functions = opts.fragment_functions or "auto"
        chain_key = secrets.token_bytes(32)
        config = {
            "chain_key": chain_key.hex(),
            "fragment_size": fragment_size,
            "fragment_functions": frag_functions,
            "enabled": True,
        }
        frag_config_path = os.path.join(BUILD_DIR, "fragment_config.json")
        atomic_write(frag_config_path, json.dumps(config, indent=2))
        log("FRAGMENT", f"Fragment config written to {frag_config_path} ({fragment_size} inst/fragment)")

        # native/microjit.c was removed as dead code on 2026-10-23
        # (rationale in git history): the object it produced was compiled
        # into build/ and never linked or loaded.  The fragment config
        # above is the live part of this feature.
        log("FRAGMENT", "  microjit native backend archived (was never loaded)")
    else:
        log("SKIP", "Fragment reassembly not enabled (use --research fragment)")

    # =========================================================================
    # ORAM: Oblivious RAM Controller (post-encryption, pre-VM)
    # =========================================================================

    oram_cfg = {}
    if os.path.exists(DEFAULT_CONFIG):
        with open(DEFAULT_CONFIG, "r", encoding='utf-8') as f:
            default = json.load(f)
        oram_cfg = default.get("shadow_compiler", {}).get("runtime", {}).get("oram", {})
    if oram_cfg.get("enabled", False) or opts.oram:
        log("ORAM", "Applying Oblivious RAM controller...")
        try:
            from irgen.oram import generate_oram_config
            vars_list = oram_cfg.get("protected_variables", [])
            # Use the build seed so --seed builds stay reproducible; the old
            # committed constant made the position map public.
            oram_seed = _stage_seed(opts, "oram")
            oram_config = generate_oram_config(
                vars_list, oram_cfg.get("num_blocks", 256),
                seed=oram_seed.to_bytes(8, "big"))
            oram_config_path = os.path.join(BUILD_DIR, "oram_config.json")
            atomic_write(oram_config_path, json.dumps(oram_config, indent=2))
            log("ORAM", f"ORAM config written to {oram_config_path} ({oram_config['num_blocks']} blocks)")
        except ImportError:
            log("SKIP", "irgen.oram not importable")
    else:
        log("SKIP", "ORAM not enabled")

    # =========================================================================
    # The C core: the FHE/ORAM bootstrap's hardware-accelerated backend.
    # The loader loads "nixon_core.so" from the directory of ITS OWN
    # file -- the artifact's directory.  Nothing ever built it there,
    # so the loader always fell back to the pure-Python path, where
    # encrypt_batch/dec_batch are NO-OPS: the FHE bootstrap verified
    # nothing while the report counted FHE and ORAM as enabled.
    #
    # The fallback stays (a Python-only host must still run), but the
    # accelerated path must be reachable in a normal build.
    try:
        from obfuscator.core.c_core_build import (
            build_c_core,
            missing_loader_symbols,
        )
        _core = build_c_core(BUILD_DIR, root=ROOT)
        if _core:
            log("FHE", f"C core built: {_core}")
            _missing = missing_loader_symbols(_core)
            if _missing:
                log("WARN", f"The C core does NOT export {', '.join(_missing)} -- "
                            "the loader will use its pure-Python fallback, where "
                            "the FHE encrypt/decrypt are no-ops. The FHE/ORAM "
                            "bootstrap is a self-test, not a protection.")
            else:
                log("FHE", "The FHE/ORAM C backend is live (the bootstrap's "
                           "round-trip runs against it)")
        else:
            log("WARN", "C core not built; the loader will use the pure-Python "
                        "fallback (the FHE bootstrap verifies nothing)")
    except Exception as _e:
        log("WARN", f"C core not built ({_e}); the loader will use the "
                    "pure-Python fallback")

    # =========================================================================
    # Stage 6: VM Compile (crown jewel functions into custom VM bytecode)
    # =========================================================================

    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("vm", False):
        if not opts.skip_irgen:
            # Ephemeral ISA: generate the per-build opcode map BEFORE
            # compilation and thread it into the compiler -- generating it
            # after compile produced a map nothing was ever remapped with.
            if opts.ephemeral_isa or protection_cfg.get("features", {}).get("ephemeral_isa", False):
                log("EPHEMERAL_ISA", "Applying ephemeral per-build opcode mapping...")
                try:
                    from vm.ephemeral_isa import generate_ephemeral_opcode_map
                    # Line audit LA-259: the --seed help promises to seed
                    # every randomized domain, but this path always used
                    # fresh entropy -- two builds with identical --seed
                    # emitted different opcode maps, defeating
                    # reproducibility.  Derive from the build seed when one
                    # is given; keep fresh entropy for ordinary unseeded
                    # builds so per-build variation is preserved there.
                    if getattr(opts, "seed", None) is not None:
                        build_seed = hashlib.sha256(
                            ("ephemeral-isa:%s" % opts.seed).encode()).digest()
                    else:
                        build_seed = secrets.token_bytes(32)
                    protection_cfg["opcode_map"] = generate_ephemeral_opcode_map(build_seed)
                    isa_path = os.path.join(BUILD_DIR, "ephemeral_isa.json")
                    atomic_write(isa_path, json.dumps({"opcode_map": {str(k): v for k, v in protection_cfg["opcode_map"].items()}}, indent=2))
                    log("EPHEMERAL_ISA", f"Ephemeral opcode map written to {isa_path}")
                except ImportError:
                    log("SKIP", "vm.ephemeral_isa not importable")

            # compile_to_bytecode needs IrFunction objects, which only
            # exist when compiling PYTHON source -- feeding it the lowered
            # IR text made the phase skip every time.  The obfuscated
            # python artifact is the correct input: it is both python
            # source and the thing that actually ships.
            vm_input = obfuscated_output if os.path.isfile(obfuscated_output) else opts.payload
            stage_vm_compile(vm_input, protection_cfg)
        else:
            log("SKIP", "VM compile needs IR")
        # Preservation check: LLVM -> VM
        if opts.verify_preservation and not opts.skip_llvmgen and not opts.skip_irgen:
            log("PRESERVATION", "Checking LLVM -> VM semantic preservation...")
            try:
                from scripts.preservation.stage_llvm_vm import check_llvm_vm
                from llvmgen.lower import lower_ir_to_llvm
                with open(ir_output, encoding='utf-8') as f:
                    ir_text = f.read()
                llvm_ir = lower_ir_to_llvm(ir_text)
                from vm.bytecode_compiler import compile_to_bytecode
                from irgen.compile import compile_py_to_ir
                with open(opts.payload, encoding='utf-8') as f:
                    source = f.read()
                ir_module = compile_py_to_ir(source)
                vm_bytecode = bytearray()
                for func in ir_module.functions:
                    bc = compile_to_bytecode(func)
                    vm_bytecode.extend(bc)
                result = check_llvm_vm(llvm_ir, bytes(vm_bytecode))
                status = "PASS" if result.passed else "FAIL"
                log("PRESERVATION", f"  LLVM->VM: {status} ({result.duration_ms:.1f}ms)")
                if certificate_collector is not None:
                    certificate_collector.record(
                        pass_name="preservation_llvm_vm",
                        input_data=llvm_ir,
                        output_data=bytes(vm_bytecode).hex(),
                        smt_result={"equivalent": result.passed},
                        duration_ms=result.duration_ms,
                    )
            except ImportError:
                log("PRESERVATION", "  LLVM->VM: SKIPPED (vm.bytecode_compiler not available)")
            except Exception as e:
                log("PRESERVATION", f"  LLVM->VM Error: {e}")
    else:
        log("SKIP", "VM compile skipped (not enabled)")

    # =========================================================================
    # Stage 6a: JIT Template Generation
    # =========================================================================

    if protection_cfg.get("enabled", False) and protection_cfg.get("features", {}).get("jit_templates", False):
        if not opts.skip_irgen:
            stage_jit_generate(obfuscated_output, protection_cfg)
        else:
            log("SKIP", "JIT generation needs IR")
    else:
        log("SKIP", "JIT generation skipped (not enabled)")

    # =========================================================================
    # Stage 6b: Crypto Binding
    # =========================================================================

    if opts.crypto_binding:
        log("CRYPTO_BINDING", "Binding code fragments with cryptographic chain...")
        crypto_binding_output = os.path.join(BUILD_DIR, "crypto_bound_fragments.bin")
        try:
            fragments = []
            # Line audit LA-261: the chain used to bind opts.payload --
            # the ORIGINAL unobfuscated source -- so the "self-contained
            # chained-decryption executable" decrypted and ran
            # pre-obfuscation plaintext, not the protected artifact the
            # pipeline claims to bind.  The chain now binds the obfuscated
            # intermediate, and fails closed when no protected form exists:
            # chaining plaintext is the exact failure this feature means
            # to avoid, not a degradation.
            if os.path.isfile(obfuscated_output):
                payload_path = obfuscated_output
            else:
                raise SystemExit(
                    "crypto-binding requires the obfuscated intermediate, "
                    "but none exists (obfuscation skipped?) — refusing to "
                    "chain pre-obfuscation plaintext")
            with open(payload_path, "rb") as f:
                data = f.read()
            chunk_size = max(32, len(data) // 4)
            fragments = [
                Fragment(fragment_id=str(i), payload=data[i:i+chunk_size])
                for i in range(0, len(data), chunk_size)
            ]

            chain_secret = secrets.token_bytes(32)
            binder = CryptoFragmentBinder(chain_secret=chain_secret)
            bound = binder.bind_fragments(fragments)

            with open(crypto_binding_output, "wb") as f:
                f.write(struct.pack(">I", len(bound)))
                for bf in bound:
                    f.write(bf.serialize())

            log("CRYPTO_BINDING", f"Bound {len(bound)} fragments → {crypto_binding_output}")
            # The chain secret stays in memory. It used to be written to
            # build/chain_secret.bin and then read back only to decide whether
            # to log that it was withheld; the file was never embedded and no
            # consumer needed it. Persisting a key beside its ciphertext is the
            # exact failure mode this stage exists to avoid.
            # The .bin above was previously the END of the feature: the chain
            # secret was random per build and discarded, so nothing anywhere
            # could ever decrypt the fragments -- pure theater.  The real
            # artifact is a self-contained chained-decryption executable whose
            # root secret derives at runtime from the artifact's own
            # self-digest (execution-state binding): patch the bootstrap and
            # derivation yields the wrong key; tamper with or reorder
            # fragments and the chain fails closed.
            try:
                from scripts.binding.chain_bootstrap import build_chained_artifact
                chained_out = os.path.join(
                    BUILD_DIR, f"crypto_chained_{os.path.basename(payload_path)}")
                with open(payload_path, "rb") as _pf:
                    _payload_bytes = _pf.read()
                cb_meta = build_chained_artifact(_payload_bytes, chained_out)
                log("CRYPTO_BINDING",
                    f"Chained artifact -> {chained_out} "
                    f"({cb_meta['fragments']} fragments, digest {cb_meta['digest_hex'][:16]}...)")
            except Exception as _cb_chain_err:
                log("ERROR", f"Chained artifact emission failed: {_cb_chain_err}")
            # payload.h was generated ~430 lines earlier (Stage 2e), before
            # these binding files existed, so its embed step silently skipped.
            # Re-run it now (best-effort) so --crypto-binding actually lands.
            try:
                stage_embed_crypto_binding(os.path.join(ROOT, "native", "payload.h"))
            except Exception as _cb_err:
                log("CRYPTO_BINDING", f"Late embed skipped (non-fatal): {_cb_err}")
        except Exception as e:
            log("ERROR", f"Crypto binding failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Crypto binding not enabled (use --research crypto-binding)")

    # =========================================================================
    # Item 63: Whitebox-Flow Entanglement
    # =========================================================================

    if opts.flow_entangle:
        log("FLOW_ENTANGLE", "Applying whitebox-flow entanglement (Item 63)...")
        try:
            from scripts.whitebox.flow_entangle import FlowEntangler
            fe = FlowEntangler(seed=secrets.token_bytes(16))
            fe.make_decision("init", 0)
            fe.make_decision("setup", 1)
            fe_state = fe.get_state_bytes()
            fe_config = {
                "state_hex": fe_state.hex(),
                "decisions": fe.get_entanglement_summary()["decisions"],
                "enabled": True,
            }
            fe_config_path = os.path.join(BUILD_DIR, "flow_entangle_config.json")
            atomic_write(fe_config_path, json.dumps(fe_config, indent=2))
            log("FLOW_ENTANGLE", f"Entanglement state: {fe_state.hex()[:16]}... → {fe_config_path}")
        except Exception as e:
            log("ERROR", f"Flow entanglement failed: {e}")
    else:
        log("SKIP", "Whitebox-flow entanglement not enabled (use --research flow-entangle)")

    # =========================================================================
    # Challenge-Response: standalone protocol
    # =========================================================================

    if opts.challenge_response:
        log("CHALLENGE_RESPONSE", "Running standalone challenge-response protocol...")
        try:
            from scripts.runtime.challenge_response import ChallengeResponse
            cr = ChallengeResponse(timeout=5.0)
            peers = ["node_a", "node_b", "node_c"]
            results = cr.run_pairwise(peers)
            passed = sum(1 for v in results.values() if v)
            total = len(results)
            log("CHALLENGE_RESPONSE", f"Challenge-response: {passed}/{total} pairs verified")
            cr_path = os.path.join(BUILD_DIR, "challenge_response_result.json")
            atomic_write(cr_path, json.dumps({
                "peers": peers,
                "results": {f"{a}->{b}": v for (a, b), v in results.items()},
                "passed": passed,
                "total": total,
            }, indent=2))
        except Exception as e:
            log("ERROR", f"Challenge-response failed: {e}")

    # =========================================================================
    # Attestation: compile native attestation module
    # =========================================================================

    # NOTE: native/attestation.c was DELETED (unwired experimental sim).
    # Canonical attestation is runtime/src/sw_attestation.rs (see
    # docs/ATTESTATION.md). This block is kept as a redirect, not a build.
    if opts.attestation:
        log("ATTESTATION", "native/attestation.c retired; canonical: runtime/src/sw_attestation.rs")
        protection_cfg.setdefault("extras", {}).setdefault("features", {})["attestation"] = True
        # The rust implementation exists and carries real tests, but for
        # most of this feature's life nothing ever invoked them -- the
        # block above only logged a redirect.  Run the test surface and
        # require at least one executed test: a green run of nothing is
        # not evidence.
        try:
            _att = run_sw_attestation_tests()
            if _att["success"]:
                log("ATTESTATION",
                    f"sw_attestation tests passed ({_att['tests_executed']} executed)")
            elif _att["returncode"] == 0 and _att["tests_executed"] == 0:
                log("WARN", "ATTESTATION: cargo filter matched zero tests -- a green run of nothing is not evidence")
            else:
                log("WARN",
                    "ATTESTATION: sw_attestation tests failed "
                    f"(rc={_att['returncode']}, executed={_att['tests_executed']})")
        except Exception as _at_err:
            log("WARN", f"ATTESTATION: test run failed ({_at_err})")
    else:
        log("SKIP", "Attestation not enabled (use --research attestation)")

    # =========================================================================
    # Optional Extras (anti-debug, packing, timing checks, etc.)
    # =========================================================================

    if not opts.skip_extras:
        stage_optional_extras(protection_cfg)
    else:
        log("SKIP", "Optional extras skipped by --skip extras")

    # =========================================================================
    # Adversarial Loop: deobfuscation agent + compiler mutation
    # =========================================================================

    if opts.adversarial_loop:
        _adv_input = ir_output if not opts.skip_irgen else obfuscated_output
        _evolved = stage_adversarial_loop(_adv_input, opts)
        # Line audit LA-277: apply the evolved configuration or the loop is
        # write-only theatre.  The obfuscator feature portion maps directly
        # onto build_pipeline options; apply it as ONE strengthening
        # re-obfuscation pass over the intermediate.  Adoption is
        # validated (output must parse); a failed application of a
        # requested protection is an ERROR, not a silent no-op.
        if _evolved and isinstance(_evolved, dict) and _evolved.get("obfuscator"):
            _evo_flags = {k: v for k, v in _evolved["obfuscator"].items() if v is True}
            if _evo_flags and os.path.isfile(obfuscated_output):
                try:
                    from obfuscator.core.pipeline import build_pipeline as _evo_bp
                    with open(obfuscated_output, encoding="utf-8") as _ef:
                        _cur = _ef.read()
                    _out = _evo_bp(_cur, extra_options=dict(_evo_flags))
                    if isinstance(_out, str) and _out:
                        import ast as _evo_ast
                        _evo_ast.parse(_out)
                        if _out != _cur:
                            atomic_write(obfuscated_output, _out)
                            log("ADVERSARIAL",
                                f"Evolved config applied: {sorted(_evo_flags)} "
                                "strengthening pass written into the intermediate")
                        else:
                            log("ADVERSARIAL",
                                "Evolved pass produced identical output -- "
                                "intermediate already carries the strengthened features")
                    else:
                        log("ERROR", "Evolved re-obfuscation returned no output")
                except Exception as _evo_exc:
                    log("ERROR", f"Evolved config application failed: {_evo_exc}")

    # =========================================================================
    # Runtime Evolution Research Features (Items 80-89)
    # =========================================================================

    if opts.cfg_mutation and not opts.skip_irgen:
        stage_cfg_mutation(ir_output, opts.cfg_mutation_variants)
    elif opts.cfg_mutation and opts.skip_irgen:
        log("SKIP", "CFG mutation skipped (requires IR; --skip irgen set)")
    else:
        log("SKIP", "CFG mutation not enabled (use --research cfg-mutation)")

    if opts.class_dispatch:
        log("CLASS_DISPATCH", f"Class dispatch enabled ({opts.class_dispatch_count} classes)")
        stage_class_dispatch(num_classes=opts.class_dispatch_count)

    # =========================================================================
    # Item 59: Temporal Micro-Key Evolution
    # =========================================================================

    if opts.temporal_keys:
        log("TEMPORAL_KEYS", "Applying temporal micro-key evolution (Item 59)...")
        try:
            stage_temporal_keys(opts)
        except Exception as e:
            log("ERROR", f"Temporal key evolution failed: {e}")
    else:
        log("SKIP", "Temporal key evolution not enabled (use --research temporal-keys)")

    if opts.rolling_keys:
        log("ROLLING_KEYS", "Rolling key schedules enabled")
        stage_rolling_keys(payload_path=opts.payload)

    if opts.ssa_mutation:
        stage_ssa_mutation(ir_output if not opts.skip_irgen else None, opts.ssa_variants)

    if opts.state_isa:
        # Hardcoding seed=42 gave every artefact the identical ISA rotation
        # schedule, defeating the diversity the stage exists for.  Same
        # contract as the other randomized stages: --seed reproduces,
        # otherwise derive from the process random source.
        _isa_explicit = getattr(opts, 'seed', None)
        _isa_seed = (int(_isa_explicit) & 0xFFFFFFFF) if _isa_explicit is not None             else int.from_bytes(__import__('secrets').token_bytes(4), 'big')
        stage_state_isa(history_len=opts.state_isa_history_len, seed=_isa_seed)

    if opts.per_exec_recompile:
        stage_per_exec_recompile()

    if opts.self_healing:
        stage_self_healing()

    if opts.code_genome:
        # LA-281: seed the genome from the protected intermediate, not
        # from nothing (which used to fall back to toy inputs).
        _genome_seed = obfuscated_output if os.path.isfile(obfuscated_output) else None
        stage_code_genome(base_genome_path=_genome_seed,
                          generations=opts.genome_generations,
                          population_size=opts.genome_population)

    # =========================================================================
    # Item 122: Microarchitectural Watermark
    # =========================================================================

    # NOTE: the Item-122 uarch watermark runs once, later in the pipeline
    # (the UARCH_WM block).  A copy/paste duplicate used to live here and
    # overwrote opts.output/obfuscated_output with the watermarked ORIGINAL
    # payload -- silently discarding every obfuscation transform applied up
    # to this point whenever --research uarch-watermark was enabled.

    # =========================================================================
    # Item 125: GPU Fragment Execution
    # =========================================================================

    # NOTE: Item-125 gpu_execution runs once, later in the pipeline (the
    # GPU evidence block).  A divergent copy/paste duplicate that used to
    # live here was removed: same logical feature executing twice per build
    # with different inputs, seeds, and log namespaces.


    # =========================================================================
    # Item 126: Hybrid CPU/GPU Protection
    # =========================================================================

    # NOTE: Item-126 gpu_hybrid runs once, later in the pipeline
    # (stage_gpu_hybrid + the CPU/GPU hybrid evidence block).  A divergent
    # copy/paste duplicate that used to live here was removed.


    # =========================================================================
    # Item 129: Microarchitectural Diversity Generation
    # =========================================================================

    # NOTE: Item-129 uarch_diversity runs once, later in the pipeline (the
    # UARCH_DIV evidence block).  A divergent copy/paste duplicate that used
    # to live here was removed.


    if opts.struct_randomization:
        stage_struct_randomization(seed=opts.randomization_seed, level=opts.randomization_level)

    if opts.history_bound_decryption:
        stage_execution_history_binding({"payload_path": opts.payload})

    # =========================================================================
    # Hardware Research Integration (Items 120-129)
    # =========================================================================

    if opts.hpc:
        from scripts.stages.stage18_hpc import stage_hpc
        stage_hpc(ir_output, obfuscated_output)

    if opts.hpc_key:
        from scripts.stages.stage19_hpc_key import stage_hpc_key
        stage_hpc_key()

    # --hpc-detect, --hw-entropy and --cache-bound are gone: their backends have
    # no call path, so the flags could only log "archived" and continue.

    # =========================================================================
    # Item 124: SIMD-VM Pipeline Integration
    # =========================================================================

    if opts.simd_vm:
        log("SIMD_VM", "Compiling SIMD-VM native code...")
        native_dir = os.path.join(_ROOT, "native")
        simd_src = os.path.join(native_dir, "simd_vm.c")
        simd_obj = os.path.join(BUILD_DIR, "simd_vm.o")
        # -msse4.1 is x86-only. On an arm64 host (the macOS runners) clang rejects
        # it outright -- "unsupported option '-msse4.1' for target
        # arm64-apple-darwin" -- and that is a platform gap, not a broken build.
        # simd_vm.c guards its SSE path with __x86_64__ && __SSE4_1__, so on ARM it
        # compiles cleanly AS the scalar implementation; building it that way gives
        # real coverage there instead of a skip.
        _simd_arch = platform.machine().lower()
        _simd_x86 = _simd_arch in ("x86_64", "amd64", "i386", "i686")
        _simd_cflags = ["-msse4.1"] if _simd_x86 else []
        if not _simd_x86:
            log("SIMD_VM", f"{_simd_arch}: SSE path unavailable, building the scalar fallback")
        try:
            subprocess.run(
                ["gcc", "-c", "-O2"] + _simd_cflags + ["-o", simd_obj, simd_src],
                check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
                timeout=300,
            )
            log("SIMD_VM", f"Compiled SIMD-VM to {simd_obj}")
            # Also compile and run a test binary to verify
            simd_test_src = os.path.join(native_dir, "simd_vm_test.c")
            if os.path.exists(simd_test_src):
                simd_test_bin = os.path.join(BUILD_DIR, "simd_vm_test")
                subprocess.run(
                    ["gcc", "-O2"] + _simd_cflags
                    + ["-o", simd_test_bin, simd_test_src, simd_src, "-lm"],
                    check=True, capture_output=True, text=True, encoding="utf-8", errors="replace",
                    timeout=300,
                )
                log("SIMD_VM", f"SIMD-VM test binary: {simd_test_bin}")
                # A timeout, so a wedged test binary fails instead of hanging the
                # whole build at the end of a long run.
                test_result = subprocess.run([simd_test_bin], capture_output=True,
                                             text=True, encoding="utf-8", errors="replace", timeout=120)
                if test_result.returncode == 0:
                    log("SIMD_VM", "SIMD-VM tests ALL PASSED")
                else:
                    # FAIL THE BUILD. This logged ERROR and carried on, so a
                    # broken native VM still produced a green build -- and the VM is
                    # the thing that just had a memory-corruption bug go unnoticed.
                    log("ERROR", f"SIMD-VM tests FAILED:\n{test_result.stdout}\n{test_result.stderr}")
                    sys.exit(1)
            else:
                log("ERROR", "SIMD-VM test source not found: native/simd_vm_test.c")
                sys.exit(1)
        except subprocess.CalledProcessError as e:
            log("ERROR", f"SIMD-VM compilation failed: {e.stderr}")
            sys.exit(1)
        except subprocess.TimeoutExpired:
            log("ERROR", "SIMD-VM test binary timed out")
            sys.exit(1)
        except FileNotFoundError:
            # No gcc is an environment gap, not a broken build: --simd-vm was asked
            # for and cannot be honoured, which is worth a hard skip message but not
            # a failure on a box without a toolchain.
            log("SKIP", "gcc not found, SIMD-VM compilation skipped")

    # =========================================================================
    # Stage 7: Build Relay (Rust)
    # =========================================================================

    _diag_mark(opts, "relay")
    if not opts.skip_relay:
        try:
            stage_compile_relay()
        except RuntimeError as e:
            log("ERROR", f"Relay build failed: {e}")
            sys.exit(1)
    else:
        log("SKIP", "Rust relay build skipped")

    # =========================================================================
    # Cross-Compile (if requested)
    # =========================================================================

    if opts.cross:
        try:
            _xc_results = stage_cross_compile(opts.cross)
        except RuntimeError as e:
            log("ERROR", f"Cross-compile failed: {e}")
            sys.exit(1)
        else:
            # ok is True (built), False (the toolchain ran and rejected the
            # code) or None (no toolchain on this host -> skipped).  Only a
            # real failure aborts: a missing cross-toolchain is an
            # environment limitation, and failing the build for it meant
            # `--package all` could never finish on a host without every
            # target's linker installed.
            _xc_failed = [t for t, ok, _ in (_xc_results or []) if ok is False]
            _xc_skipped = [t for t, ok, _ in (_xc_results or []) if ok is None]
            if _xc_skipped:
                log("WARN", "Cross-compile skipped (toolchain not installed): "
                            + ", ".join(_xc_skipped))
            if _xc_failed:
                log("ERROR", f"Cross-compile failed for: {', '.join(_xc_failed)}")
                sys.exit(1)

    # =========================================================================
    # Stage 8: Runtime Manifest
    # =========================================================================

    stage_runtime_manifest(manifest_output)

    # =========================================================================
    # Stage 9: Package
    # =========================================================================

    stage_package(opts.payload, obfuscated_output, obfuscated_name, opts)

    # Diagnostic finalization (V10: per-stage timings + transform counts +
    # key freshness + visible NOT-FOR-RELEASE marker). Best-effort: never
    # fails the build. Marks the packaged artifact when resolvable.
    if getattr(opts, "diagnostic", False):
        try:
            from scripts.diagnostic import banner as _diag_banner2
            _dc = getattr(opts, "_diag_clock", None)
            if _dc is not None:
                try:
                    _dc.mark("package")
                    _dc.mark("done")
                    for _st, _dt in sorted(_dc.report().items()):
                        log("DIAG", f"stage { _st }: {_dt:.3f}s")
                except Exception:
                    pass
            try:
                from scripts.diagnostic import key_freshness as _diag_key_freshness2, mark_diagnostic as _mark_diagnostic2, summarize_transforms as _diag_summarize2
                _ts = _diag_summarize2(
                    int(getattr(opts, "opt_level", 4) or 4),
                    name_gate=bool(getattr(opts, "name_gate", False)),
                    lowering=str(getattr(opts, "lowering", "") or ""))
                log("DIAG", f"transforms: {_ts.get('enabled_count')} flags on "
                            f"(opt-level {_ts.get('opt_level')})")
            except Exception:
                pass
            _marked = False
            for _cand in (os.path.join(BUILD_DIR, obfuscated_name),
                          obfuscated_output):
                try:
                    if _cand and os.path.isfile(_cand):
                        _mark_diagnostic2(_cand)
                        _marked = True
                        break
                except Exception:
                    continue
            try:
                from scripts.diagnostic import resolve_blob_key as _diag_resolve_key
                _kr = _diag_resolve_key(
                    enc_output,
                    skip_encrypt=bool(getattr(opts, "skip_encrypt", False)))
                if _kr.get("key_hex"):
                    _kf = _diag_key_freshness2(_kr["key_hex"])
                    _kf["source"] = _kr["source"]
                else:
                    _kf = {"fresh": False, "reason": _kr["reason"]}
                log("DIAG", f"key freshness: {_kf}")
            except Exception:
                pass
            log("DIAG", _diag_banner2().splitlines()[0]
                + (" (artifact marked)" if _marked else " (marker skipped)"))
        except Exception as _diag_err2:
            log("DIAG", f"diagnostic finalize failed (non-fatal): {_diag_err2}")

    # =========================================================================
    # Batch-2: REAL --pytoc native-extension path (best-effort, never fails)
    # V10 Phase 2: when --lowering is also set, the native lowering kernel
    # is built first and the lowered output's shim import is swapped for
    # the native module import (identical call shapes, per-build symbols).
    # =========================================================================
    if getattr(opts, "pytoc", False):
        try:
            _pytoc_src = obfuscated_output
            if not os.path.exists(_pytoc_src):
                _pytoc_src = os.path.join(BUILD_DIR, obfuscated_name)
            _low_spec = str(getattr(opts, "lowering", "") or "")
            if _low_spec:
                try:
                    from obfuscator.kernel_gen import build_kernel as _kb, cythonize_kernel as _kc, emit_native_import as _ke
                    from obfuscator.lowering import resolve_families as _kr
                    import ast as _ka
                    # One reproducibility knob: --seed seeds every domain
                    # (transform order, this kernel, struct randomization).
                    # --build-id remains the fallback kernel seed source and
                    # keeps its identity-recording role in the sidecar.
                    _kseed_src = None
                    if getattr(opts, "seed", None) is not None:
                        _kseed_src = "seed:%s" % getattr(opts, "seed")
                    else:
                        _kseed_src = str(getattr(opts, "build_id", "") or "") or None
                    import os as _ko
                    _kseed = (_kseed_src.encode() if _kseed_src
                              else _ko.urandom(16))
                    _k_active = _kr(_low_spec)
                    _k_tmp = os.path.join(BUILD_DIR, "nxk_build")
                    _k_pyx, _k_mod, _k_map = _kb(_k_tmp, _kseed)
                    _k_so, _k_msg = _kc(_k_pyx, BUILD_DIR)
                    log("PYTOC", f"lowering kernel: {_k_msg}")
                    if _k_so:
                        # Swap the shim import for the native module import.
                        # Both expose identical _nxk_* names; only the
                        # provider changes (shim .py -> native .so).
                        with open(_pytoc_src, encoding="utf-8") as _kf:
                            _k_src = _kf.read()
                        _k_tokens = sorted({
                            _t.id for _t in _ka.walk(_ka.parse(_k_src))
                            if isinstance(_t, _ka.Name) and _t.id.startswith("_nxk_")
                        })
                        _k_new = _k_src.replace(
                            "from lowering_shim import",
                            f"from {_k_mod} import",
                        )
                        if _k_new == _k_src and _k_tokens:
                            # No shim import line (shim inlined?) — prepend.
                            _k_new = _ke(_k_mod, _k_tokens) + _k_src
                        if _k_new != _k_src:
                            with open(_pytoc_src, "w", encoding="utf-8") as _kf:
                                _kf.write(_k_new)
                            log("PYTOC", f"kernel swap: {_k_mod} provides {len(_k_tokens)} ops")
                except Exception as _ke2:
                    log("PYTOC", f"kernel swap skipped (non-fatal): {_ke2}")
            _pytoc_out = getattr(opts, "pytoc_out", "") or None
            if not _pytoc_out:
                _base, _ = os.path.splitext(_pytoc_src)
                _ext = ".pyd" if sys.platform == "win32" else ".so"
                _pytoc_out = _base + "_pytoc" + _ext
            _built, _msg = stage_pytoc(_pytoc_src, _pytoc_out)
            log("PYTOC", _msg)
        except Exception as _pe:
            log("PYTOC", f"pytoc skipped (non-fatal): {_pe}")

    # =========================================================================
    # Batch-2: --pyinstaller-spec .spec generation (best-effort, never fails)
    # =========================================================================
    if getattr(opts, "pyinstaller_spec", False):
        try:
            from scripts.pyinstaller_spec import collect_hidden_imports, generate_spec
            _spec_src = obfuscated_output
            if not os.path.exists(_spec_src):
                _spec_src = os.path.join(BUILD_DIR, obfuscated_name)
            try:
                with open(_spec_src, encoding="utf-8") as _sf:
                    _spec_code = _sf.read()
            except Exception:
                _spec_code = ""
            _his = collect_hidden_imports(_spec_code)
            _spec_name = os.path.splitext(obfuscated_name)[0]
            _spec_text = generate_spec(_spec_name, _spec_src, _his)
            _spec_path = os.path.splitext(_spec_src)[0] + ".spec"
            with open(_spec_path, "w", encoding="utf-8") as _sf:
                _sf.write(_spec_text)
            log("SPEC", f"PyInstaller spec written: {_spec_path}")
        except Exception as _se:
            log("SPEC", f"spec generation skipped (non-fatal): {_se}")

    # =========================================================================
    # Feature 145: Autonomous Red Team Pipeline
    # =========================================================================

    if opts.red_team:
        binary_path = os.path.join(BUILD_DIR, obfuscated_name)
        if not os.path.exists(binary_path):
            binary_path = obfuscated_output
        stage_redteam(opts, binary_path, opts.payload)
    else:
        log("SKIP", "Red team pipeline disabled by the anti-REA gate (selective control: --exclude rea.red-team)")

    # =========================================================================
    # Feature 154: Attack Replay Framework
    # =========================================================================

    if opts.capture_attacks or opts.replay_attacks:
        binary_path = os.path.join(BUILD_DIR, obfuscated_name)
        if not os.path.exists(binary_path):
            binary_path = obfuscated_output
        opts.binary_path = binary_path
        stage_attack_replay(opts)
    else:
        log("SKIP", "Attack replay not enabled (use --verify capture-attacks or --verify replay-attacks)")

    # =========================================================================
    # Embed Proof into packaged artifact
    # =========================================================================

    if opts.embed_proof and certificate_collector is not None:
        certificate_collector.emit_all()

        # Auto-generate ledger proof from build artifacts before embedding
        try:
            from scripts.ledger_proof import generate_ledger_proof
            object_path = os.path.join(BUILD_DIR, "program.o")
            if os.path.exists(object_path):
                generate_ledger_proof(object_path, BUILD_DIR)
                log("PROOF", "Ledger proof auto-generated from build artifacts")
            else:
                obj_dirs = [d for d in os.listdir(BUILD_DIR) if d.endswith(".o") or d.endswith(".obj")]
                if obj_dirs:
                    generate_ledger_proof(os.path.join(BUILD_DIR, obj_dirs[0]), BUILD_DIR)
                    log("PROOF", f"Ledger proof auto-generated from {obj_dirs[0]}")
                else:
                    log("SKIP", "No object file found, ledger proof not auto-generated")
        except Exception as e:
            log("ERROR", f"Ledger proof generation failed: {e}")

        chain_path = os.path.join(certificate_collector.output_dir, "certificate_chain.json")
        if os.path.exists(chain_path):
            from scripts.verifier import BinaryReader
            reader = BinaryReader()
            with open(chain_path, "rb") as f:
                proof_data = f.read()
            packaged_file = os.path.join(BUILD_DIR, obfuscated_name)
            if os.path.exists(packaged_file):
                reader.inject_proof_section(packaged_file, proof_data)
                log("PROOF", f"Proof embedded in {packaged_file}")
            else:
                log("SKIP", f"Packaged file not found for proof embedding: {packaged_file}")
    elif opts.emit_certificates and certificate_collector is not None:
        certificate_collector.emit_all()
        log("CERT", "Certificates emitted to build/certificates/")

    # =========================================================================
    # Preservation: Run Unified Engine Report
    # =========================================================================

    if opts.verify_preservation:
        try:
            from scripts.preservation.engine import PreservationEngine
            engine = PreservationEngine()
            stage_fns = []

            def make_stage_fn(stage_name, stage_input, stage_output,
                              translator_input, translator_output):
                def fn(ctx):
                    return engine.check_stage(
                        stage_name, stage_input, stage_output,
                        translator_input, translator_output,
                    )
                return fn

            pipeline_ctx = {"stage_fns": stage_fns}
            report = engine.run_all(pipeline_ctx)
            report.print_summary()
            report_path = os.path.join(BUILD_DIR, "preservation_report.json")
            atomic_write(report_path, report.to_json())
            log("PRESERVATION", f"Report saved to {report_path}")
        except Exception as e:
            log("PRESERVATION", f"Engine report error: {e}")

    # =========================================================================
    # Metrics Collection (--metrics / --min-resilience)
    # =========================================================================

    if opts.metrics or opts.min_resilience is not None:
        metrics = ResilienceMetrics()
        payload_source = opts.payload
        prot_source = os.path.join(BUILD_DIR, obfuscated_name)
        if not os.path.exists(prot_source):
            prot_source = obfuscated_output

        if opts.min_resilience is not None:
            target = max(0.0, min(1.0, opts.min_resilience))
            for iteration in range(4):
                m = metrics.measure(payload_source, prot_source)
                score = m["overall"]
                log("METRICS", f"Iteration {iteration} resilience: {score:.4f} (target: {target})")
                if score >= target or iteration == 3:
                    break
                log("METRICS", f"Score {score:.4f} < {target}, increasing obfuscation intensity...")
                # Never resurrect a transform the user explicitly disabled:
                # store_false flags are False ONLY when the user passed the
                # --no-* form, so a False here is always an explicit choice.
                # Overriding it would ship a binary built contrary to the
                # documented invocation -- a flag the builder silently
                # reverses is a lie in the help text.
                for _tflag in ("opaque_predicates", "mba_subs", "bogus_exceptions", "cfg_flatten"):
                    if getattr(opts, _tflag, True) is not False:
                        setattr(opts, _tflag, True)
                    else:
                        log("METRICS", f"auto-tune: respecting explicit --no-{_tflag.replace('_', '-')}")
                opts.honey_functions = max(opts.honey_functions or 0, (iteration + 1) * 5)
                try:
                    stage_obfuscate(opts.payload, obfuscated_output, opts)
                except RuntimeError as e:
                    log("ERROR", f"Obfuscation failed during auto-tune iteration {iteration}: {e}")
                    break
                shutil.copy2(obfuscated_output, prot_source)
        else:
            metrics.measure(payload_source, prot_source)

        report_path = os.path.join(BUILD_DIR, "metrics_report.json")
        metrics.to_json(report_path)
        log("METRICS", f"Report saved to {report_path}")
        metrics.print_summary()

    # =========================================================================
    # Item 76: Context Saturation Metrics
    # =========================================================================

    if opts.context_saturation:
        log("CONTEXT_SATURATION", "Computing context window saturation metrics...")
        try:
            from scripts.metrics.context_saturation import ContextSaturationMetrics

            _prot_src_sat = obfuscated_output
            if not os.path.exists(_prot_src_sat):
                _prot_src_sat = os.path.join(BUILD_DIR, obfuscated_name)
            if os.path.exists(_prot_src_sat):
                with open(_prot_src_sat, encoding='utf-8') as f:
                    _code_sat = f.read()
                _cs = ContextSaturationMetrics()
                _token_util = _cs.measure_token_utilization(_code_sat)
                _attn_degr = _cs.measure_attention_degradation(_code_sat)
                _ctx_coll = _cs.measure_context_collapse(_code_sat)
                _score = _cs.compute_saturation_score(_code_sat)

                print("\n" + "=" * 60)
                print("  CONTEXT SATURATION METRICS")
                print("=" * 60)
                print(f"  Token utilization (noise ratio):    {_token_util:.4f}")
                print(f"  Attention degradation:             {_attn_degr:.4f}")
                print(f"  Context collapse:                  {_ctx_coll:.4f}")
                print(f"  SATURATION SCORE (0-100):          {_score:.2f}")
                print("=" * 60 + "\n")

                _sat_path = os.path.join(BUILD_DIR, "context_saturation_report.json")
                # LA-688: these numbers are static AST heuristics --
                # no LLM is involved in their production and their
                # relationship to transformer attention degradation is
                # unvalidated.  The report must say so.
                atomic_write(_sat_path, json.dumps({
                    "measurement_basis": "static_ast_heuristic_not_llm_behavior",
                    "validated_against_llm": False,
                    "token_utilization": _token_util,
                    "attention_degradation": _attn_degr,
                    "context_collapse": _ctx_coll,
                    "saturation_score": _score,
                }, indent=2))
                log("CONTEXT_SATURATION", f"Report saved to {_sat_path}")
            else:
                log("CONTEXT_SATURATION", f"Protected file not found: {_prot_src_sat}, skipping")
        except Exception as e:
            log("ERROR", f"Context saturation metrics failed: {e}")
    else:
        log("SKIP", "Context saturation metrics not enabled (use --verify context-saturation)")

    # Prompt Resistance Metrics (Item 77)
    if opts.prompt_resistance:
        log("PROMPT_RESISTANCE", "Computing prompt reconstruction resistance...")
        try:
            from scripts.metrics.prompt_resistance import PromptResistanceMetrics

            _orig_src_pr = opts.payload
            _prot_src_pr = obfuscated_output
            if not os.path.exists(_prot_src_pr):
                _prot_src_pr = os.path.join(BUILD_DIR, obfuscated_name)
            if os.path.exists(_orig_src_pr) and os.path.exists(_prot_src_pr):
                with open(_orig_src_pr, encoding='utf-8') as f:
                    _orig_code = f.read()
                with open(_prot_src_pr, encoding='utf-8') as f:
                    _prot_code = f.read()
                _pr = PromptResistanceMetrics()
                _intent_obs = _pr.measure_intent_obscurity(_orig_code, _prot_code)
                _sem_recov = _pr.measure_semantic_recoverability(_prot_code)
                _res_score = _pr.compute_prompt_resistance_score(_orig_code, _prot_code)

                print("\n" + "=" * 60)
                print("  PROMPT RECONSTRUCTION RESISTANCE")
                print("=" * 60)
                print(f"  Intent obscurity:           {_intent_obs:.4f}")
                print(f"  Semantic recoverability:    {_sem_recov:.4f}")
                print(f"  PROMPT RESISTANCE (0-100):  {_res_score:.2f}")
                print("=" * 60 + "\n")

                _pr_path = os.path.join(BUILD_DIR, "prompt_resistance_report.json")
                atomic_write(_pr_path, json.dumps({

                    "measurement_basis": "static_ast_comparison_not_llm_behavior",
                    "validated_against_llm": False,                    "intent_obscurity": _intent_obs,
                    "semantic_recoverability": _sem_recov,
                    "prompt_resistance_score": _res_score,
                }, indent=2))
                log("PROMPT_RESISTANCE", f"Report saved to {_pr_path}")
            else:
                log("PROMPT_RESISTANCE", "Source or protected file not found, skipping")
        except Exception as e:
            log("ERROR", f"Prompt resistance metrics failed: {e}")
    else:
        log("SKIP", "Prompt resistance metrics disabled by the anti-REA gate (selective control: --exclude rea.prompt)")

    # Benchmark
    if opts.benchmark:
        log("BENCHMARK", "Running AI obfuscation benchmark...")
        try:
            from scripts.benchmark import AIBenchmark, LLMEvaluator, BenchmarkReport

            payload_source = opts.payload
            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output
            if not os.path.exists(prot_source):
                log("BENCHMARK", f"Protected file not found: {prot_source}, skipping")
            else:
                bm = AIBenchmark()
                results = bm.evaluate(payload_source, prot_source)

                if opts.benchmark_model:
                    llm = LLMEvaluator()
                    if opts.benchmark_model == "all":
                        results["_llm_results"] = {}
                        with open(prot_source, encoding="utf-8") as _f:
                            prot_code = _f.read()
                        for _model in llm.models:
                            results["_llm_results"][_model] = llm.evaluate(prot_code, _model)
                        log("BENCHMARK", f"Evaluated against {len(llm.models)} models")
                    else:
                        with open(prot_source, encoding="utf-8") as _f:
                            prot_code = _f.read()
                        results["_llm_results"] = {
                            opts.benchmark_model: llm.evaluate(prot_code, opts.benchmark_model)
                        }
                        log("BENCHMARK", f"Evaluated against {opts.benchmark_model}")

                report = BenchmarkReport()
                text_summary = report.generate_text_summary(results)
                print(text_summary)

                bench_report_path = os.path.join(BUILD_DIR, "benchmark_report.json")
                with open(bench_report_path, "w", encoding='utf-8') as f:
                    json.dump(results, f, indent=2, default=str)
                log("BENCHMARK", f"JSON report saved to {bench_report_path}")

                if opts.benchmark_report:
                    html = report.generate_html(results)
                    html_path = os.path.join(BUILD_DIR, "benchmark_report.html")
                    with open(html_path, "w", encoding='utf-8') as f:
                        f.write(html)
                    log("BENCHMARK", f"HTML report saved to {html_path}")
        except ImportError as e:
            log("BENCHMARK", f"Benchmark module not available: {e}")
        except Exception as e:
            log("BENCHMARK", f"Benchmark error: {e}")

    # Item 101: Analyst Time Estimation
    analyst_time_result = None
    if opts.analyst_time:
        log("ANALYST_TIME", "Estimating analyst reverse-engineering time (Item 101)...")
        try:
            from scripts.evaluation.analyst_time import AnalystTimeEstimator
            payload_source = opts.payload
            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output
            if os.path.exists(payload_source) and os.path.exists(prot_source):
                with open(payload_source, encoding='utf-8') as f:
                    _orig_at = f.read()
                with open(prot_source, encoding='utf-8') as f:
                    _prot_at = f.read()
                at_estimator = AnalystTimeEstimator()
                analyst_time_result = at_estimator.estimate(_orig_at, _prot_at)
                print("\n" + "=" * 60)
                print("  ANALYST TIME ESTIMATION")
                print("=" * 60)
                print(f"  Static analysis:    {analyst_time_result['static_analysis_hours']:>8.2f} hours")
                print(f"  Dynamic analysis:   {analyst_time_result['dynamic_analysis_hours']:>8.2f} hours")
                print(f"  Deobfuscation:      {analyst_time_result['deobfuscation_hours']:>8.2f} hours")
                print(f"  {'─' * 40}")
                print(f"  TOTAL:              {analyst_time_result['total_hours']:>8.2f} hours")
                print(f"  Confidence interval: {analyst_time_result['confidence_interval'][0]:.2f} – {analyst_time_result['confidence_interval'][1]:.2f}")
                print(f"  Cost class:         {analyst_time_result['cost_class']}")
                print("=" * 60 + "\n")
                at_path = os.path.join(BUILD_DIR, "analyst_time_report.json")
                atomic_write(at_path, json.dumps(analyst_time_result, indent=2))
                log("ANALYST_TIME", f"Report saved to {at_path}")
            else:
                log("ANALYST_TIME", "Source or protected file not found, skipping")
        except Exception as e:
            log("ANALYST_TIME", f"Analyst time estimation failed: {e}")
    else:
        log("SKIP", "Analyst time estimation not enabled (use --verify analyst-time)")

    # Evaluation Research: Reverse Engineering Cost Model
    cost_model_result = None
    if opts.cost_model:
        log("COST_MODEL", "Running reverse engineering cost model...")
        try:
            from scripts.evaluation import ReverseEngineeringCostModel

            payload_source = opts.payload
            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output

            metrics_obj = ResilienceMetrics()
            m = metrics_obj.measure(payload_source, prot_source)

            cost_model = ReverseEngineeringCostModel()
            cost_model_result = cost_model.estimate(m)
            print("\n" + "=" * 60)
            print("  REVERSE ENGINEERING COST MODEL")
            print("=" * 60)
            print(f"  Static analysis:    {cost_model_result.static_analysis_hours:>8.2f} hours")
            print(f"  Dynamic analysis:   {cost_model_result.dynamic_analysis_hours:>8.2f} hours")
            print(f"  Deobfuscation:      {cost_model_result.deobfuscation_hours:>8.2f} hours")
            print(f"  {'─' * 40}")
            print(f"  TOTAL:              {cost_model_result.total_hours:>8.2f} hours")
            print(f"  Confidence interval: {cost_model_result.confidence_interval[0]:.2f} – {cost_model_result.confidence_interval[1]:.2f}")
            print(f"  Cost class:         {cost_model_result.cost_class}")
            print("=" * 60 + "\n")

            cm_path = os.path.join(BUILD_DIR, "cost_model_report.json")
            atomic_write(cm_path, json.dumps({
                'static_analysis_hours': cost_model_result.static_analysis_hours,
                'dynamic_analysis_hours': cost_model_result.dynamic_analysis_hours,
                'deobfuscation_hours': cost_model_result.deobfuscation_hours,
                'total_hours': cost_model_result.total_hours,
                'confidence_interval': list(cost_model_result.confidence_interval),
                'cost_class': cost_model_result.cost_class,
            }, indent=2))
            log("COST_MODEL", f"Report saved to {cm_path}")
        except ImportError as e:
            log("COST_MODEL", f"Cost model module not available: {e}")
        except Exception as e:
            log("COST_MODEL", f"Cost model error: {e}")

    # Evaluation Research: Multi-Tool Resistance Score
    multi_tool_result = None
    if opts.multi_tool:
        log("MULTI_TOOL", "Running multi-tool resistance evaluation...")
        try:
            from scripts.evaluation import MultiToolEvaluator

            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output

            if os.path.exists(prot_source):
                evaluator = MultiToolEvaluator()
                multi_tool_result = evaluator.evaluate(prot_source)
                print("\n" + "=" * 60)
                print("  MULTI-TOOL RESISTANCE SCORE")
                print("=" * 60)
                print(f"  Tools tested:  {', '.join(multi_tool_result['tools_tested'])}")
                print(f"  Tools found:   {multi_tool_result['tools_found']}")
                print(f"  Tools sim.:    {multi_tool_result['tools_simulated']}")
                for tool, scores in multi_tool_result['scores'].items():
                    avg = sum(scores.values()) / max(len(scores), 1)
                    print(f"  {tool:12s}: bb={scores['bb_accuracy']:3d}  fn={scores['function_recovery']:3d}  "
                          f"dec={scores['decompilation']:3d}  avg={avg:.1f}")
                print(f"  {'─' * 40}")
                if multi_tool_result.get('composite_measured'):
                    print(f"  COMPOSITE SCORE: {multi_tool_result['composite_score']:.2f}/100")
                else:
                    # LA-1276: never print an unmeasured composite as a score.
                    print("  COMPOSITE SCORE: unmeasured (no RE tool genuinely analyzed the artifact; simulated estimates are not evidence)")
                print("=" * 60 + "\n")

                mt_path = os.path.join(BUILD_DIR, "multi_tool_report.json")
                atomic_write(mt_path, json.dumps(multi_tool_result, indent=2))
                log("MULTI_TOOL", f"Report saved to {mt_path}")
            else:
                log("MULTI_TOOL", f"Protected file not found: {prot_source}, skipping")
        except ImportError as e:
            log("MULTI_TOOL", f"Multi-tool module not available: {e}")
        except Exception as e:
            log("MULTI_TOOL", f"Multi-tool error: {e}")

    # =========================================================================
    # Distributed Protection Features (Items 110–119)
    # =========================================================================

    # Item 110: Multi-Binary Fragment Distribution
    if opts.multi_binary:
        log("DISTRIBUTED", "Multi-binary fragment distribution enabled")
        from scripts.distributed.multi_binary import MultiBinaryDistributor
        dmode = opts.distributed_mode
        mbd = MultiBinaryDistributor(mode=dmode)
        num_binaries = opts.multi_binary_num
        fragments = []
        payload_path = opts.payload
        with open(payload_path, "rb") as f:
            data = f.read()
        chunk_size = max(32, len(data) // 4)
        fragments = [data[i:i+chunk_size] for i in range(0, len(data), chunk_size)]
        if dmode == "multiprocess":
            binaries, index = mbd.distribute_to_processes(fragments, num_binaries)
            log("DISTRIBUTED", f"Distributed {len(fragments)} fragments across {num_binaries} binaries via multiprocess")
        else:
            binaries, index = mbd.distribute(fragments, num_binaries)
        mb_dir = os.path.join(BUILD_DIR, "multi_binary")
        os.makedirs(mb_dir, exist_ok=True)
        for i, binary in enumerate(binaries):
            path = os.path.join(mb_dir, f"binary_{i}.bin")
            atomic_write(path, binary, mode="wb")
        index_path = os.path.join(mb_dir, "master_index.bin")
        atomic_write(index_path, index.serialize(), mode="wb")
        log("DISTRIBUTED", f"Distributed {len(fragments)} fragments across {num_binaries} binaries → {mb_dir}")

    # Item 111: Cross-Process Fragment Binding
    if opts.cross_process:
        log("DISTRIBUTED", "Cross-process fragment binding enabled")
        from scripts.distributed.cross_process import CrossProcessBinder
        cpb = CrossProcessBinder()
        # LA-266: bind chunks of the REAL payload, not hard-coded
        # fragment_0..2 bytes.  This is still a machinery simulation --
        # nothing is integrated into the artifact -- but the chain now
        # binds material derived from the artifact being built.
        _cp_inputs = _payload_demo_inputs(opts.payload)
        if _cp_inputs["fragments"]:
            fragments = [(chunk, 1000 + i)
                         for i, chunk in enumerate(_cp_inputs["fragments"])]
        else:
            fragments = []
            log("DISTRIBUTED", "Cross-process: payload unreadable/empty; "
                "no payload fragments to bind (demonstration skipped)")
        chain = cpb.bind_across_processes(fragments)
        chain_path = os.path.join(BUILD_DIR, "cross_process_chain.bin")
        atomic_write(chain_path, chain.serialize(), mode="wb")
        log("DISTRIBUTED", f"Cross-process chain written to {chain_path} "
            "(machinery simulation over payload-derived fragments; "
            "not integrated into the artifact)")

    # Item 112: Remote Fragment Unlocking
    if opts.remote_unlock:
        log("DISTRIBUTED", "Remote fragment unlocking enabled")
        from scripts.distributed.remote_unlock import RemoteUnlockServer, RemoteUnlockClient
        server = RemoteUnlockServer(token_ttl=opts.remote_unlock_ttl)
        client = RemoteUnlockClient()
        client.bind_server(server)
        issued = 0
        for fid in range(3):
            token = client.request_unlock(fid)
            if token:
                # LA-399: the key bytes must never touch the build log --
                # key.hex()[:16] disclosed 8 of the exact keystream bytes
                # into retained/shared artifacts.  Exercise the derivation
                # (so the machinery is genuinely demonstrated) and record
                # only that it succeeded.
                client.derive_key(fid, token)
                issued += 1
        # LA-400: honest integration boundary.  The server and client are
        # ephemeral in-memory objects; nothing here persists an endpoint,
        # enrollment secret, token, or fragment ciphertext, so this stage
        # CANNOT produce an artifact a real unlock server could later
        # authorize.  It demonstrates the token-issue/derive machinery
        # only.  Wiring remote unlock into the artifact is a research
        # integration, not a build flag.
        log("DISTRIBUTED",
            f"remote-unlock: token machinery demonstrated ({issued}/3 fragments); "
            "research demonstration only -- no server endpoint, enrollment, or "
            "fragment key material is persisted or integrated into the artifact")

    # Item 113: Distributed VM Execution
    if opts.distributed_vm:
        log("DISTRIBUTED", "Distributed VM execution enabled")
        from scripts.distributed.vm_cluster import DistributedVMExecutor
        dvm = DistributedVMExecutor(mode=opts.distributed_mode)
        # LA-266: execute the payload's own integer constants rather than
        # three hard-coded arithmetic instructions.  Compilation of real
        # payload code to this VM is a research project; what this stage
        # honestly demonstrates is the partitioned-execution machinery
        # running a payload-derived input.
        _vm_inputs = _payload_demo_inputs(opts.payload)
        instructions = _vm_inputs["arith_instructions"]
        if not instructions:
            log("DISTRIBUTED", "Distributed VM: payload carries no "
                "representable integer constants; empty program "
                "(no canned fallback)")
        dvm.load_program(instructions)
        state = dvm.run()
        log("DISTRIBUTED", f"Distributed VM executed: acc={state.registers.get('acc')} (mode={opts.distributed_mode})")
        vm_config_path = os.path.join(BUILD_DIR, "distributed_vm_config.json")
        atomic_write(vm_config_path, json.dumps({
            # LA-266: honest scope -- a machinery simulation over
            # payload-derived inputs, not integrated protection.
            "integrated": False,
            "evidence_scope": "machinery_demo_simulation",
            "program_source": ("payload_derived" if instructions
                               else "no_representable_payload_ops"),
            "instruction_count": len(instructions),
            "hosts": 3,
            "partitions": ["registers", "memory", "stack"],
            "final_pc": state.program_counter,
            "sync_count": state.sync_counter,
            "mode": opts.distributed_mode,
        }, indent=2))

    # Item 114: Multi-Host Execution Graphs
    if opts.multi_host:
        log("DISTRIBUTED", "Multi-host execution graphs enabled")
        from scripts.distributed.multi_host import MultiHostExecutor
        mhe = MultiHostExecutor(num_hosts=opts.multi_host_count, deployment_seed=secrets.randbits(32),
                                mode=opts.distributed_mode)
        # LA-266: assign the payload's REAL functions and the call edges
        # between them, not hard-coded func_a/func_b/func_c.  Simulation
        # scope is unchanged -- nothing integrates into the artifact --
        # but the deployment graph now reflects the artifact's own
        # structure.
        _mh_inputs = _payload_demo_inputs(opts.payload)
        fns = _mh_inputs["functions"]
        if not fns:
            log("DISTRIBUTED", "Multi-host: payload defines no functions; "
                "nothing to assign (no canned fallback)")
        mhe.assign_functions(fns)
        mhe.build_call_graph(_mh_inputs["call_edges"])
        trace = mhe.simulate_execution()
        deploy_path = os.path.join(BUILD_DIR, "multi_host_deployment.json")
        atomic_write(deploy_path, json.dumps(trace, indent=2))
        log("DISTRIBUTED", f"Multi-host deployment: {len(fns)} functions across {opts.multi_host_count} hosts (mode={opts.distributed_mode})")

    # Item 69: Payload Dispersal Execution Model
    if opts.payload_dispersal:
        log("PAYLOAD_DISPERSAL", "Applying payload dispersal execution model (Item 69)...")
        try:
            stage_payload_dispersal(opts.payload, opts)
        except Exception as e:
            log("ERROR", f"Payload dispersal failed: {e}")
    else:
        log("SKIP", "Payload dispersal not enabled (use --research payload-dispersal)")

    # Item 115: Cross-Platform Fragment Migration
    if opts.fragment_migration:
        log("DISTRIBUTED", "Cross-platform fragment migration enabled")
        from scripts.distributed.fragment_migration import FragmentMigrator, Platform
        fm = FragmentMigrator(mode=opts.distributed_mode)
        variants = {
            Platform.X86: b"\x90\x90\xc3",
            Platform.ARM: b"\x00\x00\x00\x00\x00",
            Platform.WASM: b"\x00\x61\x73\x6d\x01\x00\x00\x00",
        }
        fragment = fm.create_fragment(0, variants)
        migrated = fm.atomic_migrate(fragment, Platform.ARM)
        if migrated:
            log("DISTRIBUTED", f"Fragment migrated from X86 to ARM (count={migrated.migration_count}, mode={opts.distributed_mode})")
        mig_dir = os.path.join(BUILD_DIR, "fragment_migration")
        os.makedirs(mig_dir, exist_ok=True)
        log("DISTRIBUTED", f"Migration state in {mig_dir}")

    # Item 116: Distributed Attestation
    if opts.dist_attestation:
        log("DISTRIBUTED", "Distributed attestation enabled")
        from scripts.distributed.dist_attestation import DistributedAttestation
        da = DistributedAttestation(num_nodes=opts.dist_attestation_nodes, challenge_timeout=5.0)
        result = da.run_consensus_protocol()
        log("DISTRIBUTED", f"Distributed attestation consensus: {'PASS' if result else 'FAIL'}")
        att_path = os.path.join(BUILD_DIR, "dist_attestation_result.json")
        atomic_write(att_path, json.dumps({
            "consensus_passed": result,
            "num_nodes": opts.dist_attestation_nodes,
        }, indent=2))

    # Item 117: Distributed Watermarking
    if opts.dist_watermark:
        log("DISTRIBUTED", "Distributed watermarking enabled")
        from scripts.distributed.dist_watermark import DistributedWatermark
        # LA-426: the pre-fix build constructed DistributedWatermark with
        # no secret -- ephemeral process memory -- so the encrypted share
        # files it wrote could never be verified or reconstructed by any
        # later process.  The watermark secret must be OWNER-DERIVABLE:
        # explicit env secret first, then HKDF from the owner's signing
        # key.  With neither available the shares are honestly labelled
        # build-validation-only rather than silently undecryptable.
        _wm_secret = None
        _wm_provenance = "ephemeral-validation-only"
        _env_hex = os.environ.get("NIXON_WATERMARK_SECRET_HEX", "").strip()
        if _env_hex:
            try:
                _wm_secret = bytes.fromhex(_env_hex)
                _wm_provenance = "env:NIXON_WATERMARK_SECRET_HEX"
            except ValueError:
                pass
        if _wm_secret is None:
            _owner_hex = os.environ.get("NIXON_ED25519_PRIVATE_KEY_HEX", "").strip()
            if _owner_hex:
                try:
                    from scripts.binding.crypto_binding import hkdf_expand as _wm_hkdf
                    _wm_secret = _wm_hkdf(bytes.fromhex(_owner_hex), b"dist-watermark-v1", 32)
                    _wm_provenance = "hkdf:NIXON_ED25519_PRIVATE_KEY_HEX"
                except ValueError:
                    pass
        dw = DistributedWatermark(watermark_secret=_wm_secret, mode=opts.distributed_mode)
        if _wm_secret is None:
            log("DISTRIBUTED", "WARNING: no owner secret available -- watermark shares are build-validation-only")
        watermark_text = opts.watermark.encode() if opts.watermark else b"NixonCorp-Distributed"
        if opts.distributed_mode == "multiprocess":
            shares = dw.shard_and_distribute(watermark_text, opts.dist_watermark_shares)
            log("DISTRIBUTED", f"Watermark sharded and distributed to {len(shares)} processes")
        else:
            shares = dw.shard_watermark(watermark_text, opts.dist_watermark_shares)
        wm_dir = os.path.join(BUILD_DIR, "dist_watermark")
        os.makedirs(wm_dir, exist_ok=True)
        for i, share in enumerate(shares):
            share_path = os.path.join(wm_dir, f"share_{i}.bin")
            atomic_write(share_path, share.serialize(), mode="wb")
        log("DISTRIBUTED", f"Watermark split into {len(shares)} shares → {wm_dir}")
        # LA-426: validate the shares actually round-trip under the
        # secret before shipping them, and record the provenance so the
        # owner knows how verification re-derives it.
        _wm_ok = True
        try:
            # simulation/multiprocess modes split contiguous chunks --
            # reconstruction needs ALL shares; shamir needs threshold.
            # Passing all shares is correct for both.  In multiprocess mode
            # validate through the custody-recovery path itself (LA-430), not
            # merely through the caller-owned copies returned to this process.
            if opts.distributed_mode == "multiprocess":
                _rec = dw.extract_multiprocess(shares)
            else:
                _rec = dw.extract_from_shares(shares)
            _wm_ok = (_rec == watermark_text)
        except Exception as _wm_exc:
            _wm_ok = False
            log("DISTRIBUTED", f"watermark validation error: {_wm_exc}")
        finally:
            dw.close()
        if not _wm_ok:
            raise RuntimeError("distributed watermark shares fail round-trip validation")
        atomic_write(os.path.join(wm_dir, "provenance.json"), json.dumps({
            "secret_provenance": _wm_provenance,
            "validation": "round-trip verified in-build" if _wm_secret is not None
                          else "build-validation only -- shares are undecryptable without an owner secret",
            "threshold": dw.threshold,
            "num_shares": len(shares),
        }, indent=2))

    # Item 118: Distributed Diversity Pools
    if opts.dist_diversity:
        log("DISTRIBUTED", "Distributed diversity pools enabled")
        from scripts.distributed.diversity_pool import DistributedDiversityPool
        dp = DistributedDiversityPool(rotation_interval=opts.dist_diversity_rotation)
        with open(opts.payload, encoding='utf-8') as f:
            base_source = f.read()
        variants = dp.generate_variants(base_source, opts.dist_diversity_variants)
        dp.setup_nodes(opts.dist_diversity_nodes)
        deployment = dp.distribute_variants()
        dd_dir = os.path.join(BUILD_DIR, "dist_diversity")
        os.makedirs(dd_dir, exist_ok=True)
        for nid, vid in deployment.items():
            code = dp.get_node_variant_code(nid)
            if code:
                path = os.path.join(dd_dir, f"node_{nid}_variant_{vid}.py")
                atomic_write(path, code)
        log("DISTRIBUTED", f"Deployed {len(deployment)} variants across {opts.dist_diversity_nodes} nodes → {dd_dir}")

    # Item 119: Distributed Execution Recovery Prevention
    if opts.recovery_prevention:
        log("DISTRIBUTED", "Distributed execution recovery prevention enabled")
        from scripts.distributed.recovery_prevention import ExecutionRecoveryPreventer
        erp = ExecutionRecoveryPreventer(num_nodes=opts.recovery_prevention_nodes, mode=opts.distributed_mode)
        # LA-266: partition the payload's own operation structure rather
        # than twenty synthetic instruction strings (machinery simulation
        # scope unchanged; the input is now artifact-derived).
        ops = _payload_demo_inputs(opts.payload)["op_strings"]
        if not ops:
            log("DISTRIBUTED", "Recovery prevention: payload has no "
                "statements to partition (no canned fallback)")
        if opts.distributed_mode == "multiprocess":
            result = erp.run_multiprocess(ops)
            log("DISTRIBUTED", f"Recovery prevention: multiprocess execution returned {result}")
        else:
            erp.partition_algorithm(ops)
            noise = erp.generate_noise_traffic(density=5)
            erp.mix_traffic([], noise)
        log("DISTRIBUTED", f"Recovery prevention: {opts.recovery_prevention_nodes} nodes (mode={opts.distributed_mode})")
        rp_dir = os.path.join(BUILD_DIR, "recovery_prevention")
        os.makedirs(rp_dir, exist_ok=True)
        log("DISTRIBUTED", f"Recovery prevention state in {rp_dir}")

    # Evaluation Research: Protection Survivability Index
    survivability_result = None
    if opts.survivability:
        log("SURVIVABILITY", "Running protection survivability index...")
        try:
            from scripts.evaluation import SurvivabilityIndex

            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output

            if os.path.exists(prot_source):
                index = SurvivabilityIndex()
                survivability_result = index.measure(prot_source)
                print("\n" + "=" * 60)
                print("  PROTECTION SURVIVABILITY INDEX")
                print("=" * 60)
                print(f"  Active layers:     {', '.join(survivability_result.active_layers)}")
                if survivability_result.watermark_survival is not None:
                    print(f"  Watermark survival: {survivability_result.watermark_survival:.4f}")
                if survivability_result.vm_opcode_recovery is not None:
                    print(f"  VM opcode recovery: {survivability_result.vm_opcode_recovery:.4f}")
                if survivability_result.cfg_reconstruction is not None:
                    print(f"  CFG reconstruction: {survivability_result.cfg_reconstruction:.4f}")
                if survivability_result.fragment_isolation is not None:
                    print(f"  Fragment isolation: {survivability_result.fragment_isolation:.4f}")
                print(f"  {'─' * 40}")
                print(f"  COMBINED INDEX:     {survivability_result.combined_index:.4f}")
                print("=" * 60 + "\n")

                sv_path = os.path.join(BUILD_DIR, "survivability_report.json")
                atomic_write(sv_path, json.dumps({
                    'watermark_survival': survivability_result.watermark_survival,
                    'vm_opcode_recovery': survivability_result.vm_opcode_recovery,
                    'cfg_reconstruction': survivability_result.cfg_reconstruction,
                    'fragment_isolation': survivability_result.fragment_isolation,
                    'combined_index': survivability_result.combined_index,
                    'active_layers': survivability_result.active_layers,
                }, indent=2))
                log("SURVIVABILITY", f"Report saved to {sv_path}")
            else:
                log("SURVIVABILITY", f"Protected file not found: {prot_source}, skipping")
        except ImportError as e:
            log("SURVIVABILITY", f"Survivability module not available: {e}")
        except Exception as e:
            log("SURVIVABILITY", f"Survivability error: {e}")

    # Evaluation Research: Summary Report
    if opts.eval_summary:
        log("EVAL_SUMMARY", "Generating evaluation summary report...")
        try:
            from scripts.evaluation import EvaluationSummary, ReverseEngineeringCostModel

            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output

            if os.path.exists(prot_source):
                payload_source = opts.payload
                metrics_obj = ResilienceMetrics()
                m = metrics_obj.measure(payload_source, prot_source)

                summary = EvaluationSummary()
                result = summary.generate(prot_source, m)

                print("\n" + "=" * 60)
                print("  EVALUATION SUMMARY REPORT")
                print("=" * 60)
                print(result['executive_summary'])
                print("=" * 60)

                es_path = os.path.join(BUILD_DIR, "evaluation_summary.json")
                with open(es_path, "w", encoding='utf-8') as f:
                    json.dump(result, f, indent=2, default=str)
                log("EVAL_SUMMARY", f"Report saved to {es_path}")
            else:
                log("EVAL_SUMMARY", f"Protected file not found: {prot_source}, skipping")
        except ImportError as e:
            log("EVAL_SUMMARY", f"Evaluation summary module not available: {e}")
        except Exception as e:
            log("EVAL_SUMMARY", f"Evaluation summary error: {e}")

    # Unified Evaluation Report (Phase 4)
    if opts.evaluate:
        log("EVALUATE", "Generating unified evaluation report...")
        try:
            from scripts.evaluation.unified_report import generate_evaluation_report

            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output

            payload_source = opts.payload

            report = generate_evaluation_report(
                obfuscated_source_path=prot_source,
                original_source_path=payload_source,
                output_path=os.path.join(BUILD_DIR, "evaluation_report.json"),
            )

            summary = report.get("summary", {})
            log("EVALUATE", f"Measured: {summary.get('measured', 0)}/{summary.get('total_metrics', 9)}, "
                f"errors: {summary.get('errors', 0)}, skipped: {summary.get('skipped', 0)}")
            log("EVALUATE", f"Report saved to {os.path.join(BUILD_DIR, 'evaluation_report.json')}")
        except ImportError as e:
            log("EVALUATE", f"Unified report module not available: {e}")
        except Exception as e:
            log("EVALUATE", f"Unified report error: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Unified evaluation report not enabled (use --verify evaluate)")

    # Adaptive Adversarial Rewriting (based on benchmark feedback)
    if opts.adaptive_adversarial:
        log("ADAPTIVE", "Running adaptive adversarial rewriting...")
        try:
            from scripts.benchmark.feedback import BenchmarkFeedbackAnalyzer
            from scripts.benchmark import AIBenchmark
            from obfuscator.adaptive_rewriter import AdaptiveRewriter

            prot_source = os.path.join(BUILD_DIR, obfuscated_name)
            if not os.path.exists(prot_source):
                prot_source = obfuscated_output
            if os.path.exists(prot_source):
                with open(prot_source, encoding='utf-8') as f:
                    _adapted_code = f.read()

                # Try to use real benchmark results from build artifacts
                _bench_report_path = os.path.join(BUILD_DIR, "benchmark_report.json")
                _bench_results_path2 = os.path.join(BUILD_DIR, "results", "benchmark_results.json")
                _results = None
                if os.path.exists(_bench_report_path):
                    try:
                        with open(_bench_report_path, encoding='utf-8') as _bf:
                            _results = json.load(_bf)
                        log("ADAPTIVE", f"Using real benchmark results from {_bench_report_path}")
                    except Exception:
                        pass
                if _results is None and os.path.exists(_bench_results_path2):
                    try:
                        with open(_bench_results_path2, encoding='utf-8') as _bf:
                            _results = json.load(_bf)
                        log("ADAPTIVE", f"Using real benchmark results from {_bench_results_path2}")
                    except Exception:
                        pass

                if _results is None:
                    # Run benchmark on the fly
                    log("ADAPTIVE", "No prior benchmark results found, running benchmark now...")
                    try:
                        _bm = AIBenchmark()
                        _results = _bm.evaluate(opts.payload, prot_source)
                    except Exception as _be:
                        log("ERROR", f"Benchmark failed: {_be}, adaptive rewrite requires real benchmark data")
                        _results = None

                if _results is None:
                    log("SKIP", "No benchmark results available — adaptive rewrite skipped")
                else:
                    _analyzer = BenchmarkFeedbackAnalyzer()
                    _profile = _analyzer.analyze(_results)

                    _feedback_history_path = os.path.join(BUILD_DIR, "feedback_history.json")
                    _historical = _analyzer.load_history(_feedback_history_path)
                    if _historical:
                        historical_actions = set()
                        for h in _historical:
                            historical_actions.update(h.get('recommended_actions', []))
                        for action in sorted(historical_actions):
                            if action not in _profile.recommended_actions:
                                _profile.recommended_actions.append(action)
                        log("ADAPTIVE", f"Enhanced with {len(historical_actions)} historical recommendations")
                    _analyzer.save_history(_profile, _feedback_history_path)

                    _control_ok, _control_reason = control_permitted(_results)
                    if not _control_ok:
                        log("SKIP", f"Adaptive adversarial rewrite disabled: {_control_reason}")
                    else:
                        _rewriter = AdaptiveRewriter()
                        _adapted_code = _rewriter.rewrite(_profile, _adapted_code)
                        with open(prot_source, "w", encoding='utf-8') as f:
                            f.write(_adapted_code)
                        log("ADAPTIVE", f"Applied {len(_profile.recommended_actions)} adaptive protections based on benchmark feedback ({_control_reason})")
        except Exception as e:
            log("ERROR", f"Adaptive rewriting failed: {e}")
    else:
        log("SKIP", "Adaptive adversarial rewriting not enabled (use --research adaptive-adversarial)")

    # AI-Guided Diversity Generation
    if opts.ai_guided_diversity:
        log("GUIDED_DIVERSITY", "Running AI-guided diversity generation...")
        try:
            from scripts.diversity.guided_generator import GuidedDiversityGenerator
            diversities_dir = os.path.join(BUILD_DIR, "guided_variants")
            guided_gen = GuidedDiversityGenerator(
                population_size=opts.diversity or 10,
                generations=opts.evolution_generations,
            )
            guided_paths = guided_gen.evolve(opts.payload, diversities_dir)
            log("GUIDED_DIVERSITY", f"Generated {len(guided_paths)} guided variants over {opts.evolution_generations} generations")
        except Exception as e:
            log("ERROR", f"Guided diversity generation failed: {e}")
    else:
        log("SKIP", "AI-guided diversity not enabled (use --research ai-guided-diversity)")

    # Diversity generation
    if opts.diversity is not None and opts.diversity > 0:
        log("DIVERSITY", f"Generating {opts.diversity} variants in {opts.diversity_dir}")
        from scripts.diversity import DiversityGenerator, DiversityMetrics

        gen = DiversityGenerator()
        variants = gen.generate(opts.payload, opts.diversity, opts.diversity_dir)
        log("DIVERSITY", f"Generated {len(variants)} variants")

        dm = DiversityMetrics()
        min_div = opts.diversity_threshold

        for iteration in range(5):
            all_ok = True
            for i, a in enumerate(variants):
                for j, b in enumerate(variants):
                    if i >= j:
                        continue
                    if not os.path.exists(a) or not os.path.exists(b):
                        continue
                    result = dm.compare(a, b)
                    div = result["overall_diversity"]
                    if div < min_div:
                        log("DIVERSITY",
                            f"Pair ({i},{j}) diversity {div:.4f} < {min_div}, regenerating...")
                        tag = f"v{iteration}_{j}"
                        new_path = os.path.join(opts.diversity_dir, f"variant_{tag}.py")
                        gen = DiversityGenerator()
                        tmpdir = tempfile.mkdtemp(dir=opts.diversity_dir)
                        try:
                            single = gen.generate(opts.payload, 1, tmpdir)
                            shutil.copy2(single[0], new_path)
                        finally:
                            shutil.rmtree(tmpdir, ignore_errors=True)
                        variants[j] = new_path
                        all_ok = False
            if all_ok:
                log("DIVERSITY", "All variant pairs meet diversity threshold")
                break

        if opts.diversity_report:
            report_path = os.path.join(opts.diversity_dir, "diversity_report.json")
            dm.generate_report(variants, report_path)
            log("DIVERSITY", f"Report saved to {report_path}")
            summary = dm.compare_all(variants)
            print("\n" + "=" * 60)
            print("  DIVERSITY MATRIX REPORT")
            print("=" * 60)
            print(f"  Variants:        {summary['num_variants']}")
            print(f"  Pairs compared:  {summary['num_pairs']}")
            print(f"  Min diversity:   {summary['min_diversity']:.4f}")
            print(f"  Max diversity:   {summary['max_diversity']:.4f}")
            print(f"  Mean diversity:  {summary['mean_diversity']:.4f}")
            fingerprints = summary.get("fingerprints", {})
            if fingerprints:
                print(f"  Unique FPs:      {summary.get('unique_fingerprints', 'N/A')}")
                print(f"  All unique:      {summary.get('all_unique', False)}")
            print("=" * 60 + "\n")
            for pair_str, metrics in sorted(summary["matrix"].items()):
                print(f"    {pair_str}: diversity={metrics['overall_diversity']:.4f}  "
                      f"(cfg={metrics['cfg_similarity']:.3f} ast={metrics['ast_similarity']:.3f} "
                      f"ir={metrics['ir_similarity']:.3f} bc={metrics['bytecode_similarity']:.3f})")

    # =========================================================================
    # Formal Proof Verification (Items 91-99)
    # =========================================================================

    # Item 91: Proof-Carrying Obfuscation
    if opts.proof_carrying:
        log("PROOF_CARRYING", "Running proof-carrying obfuscation (Item 91)...")
        # Line audit LA-262: this stage used to prove hard-coded toy
        # arithmetic identities (x == x, x+y == y+x) and write PASS
        # certificates into the build evidence chain.  Those results did
        # not depend on the payload, the generated IR, or any actual
        # obfuscation transformation -- they were fabricated assurance.
        # Proof-carrying certificates are only meaningful when bound to a
        # transformation this build actually applied.  No per-expression
        # transformation pairs are currently extractable in the prover's
        # bit-vector format, so the honest outcome is: no certificates.
        log("PROOF_CARRYING",
            "No build-bound transformation pairs available for certification "
            "-- emitting no certificates (fabricated toy proofs are not "
            "build evidence)")
        try:
            proof_dir = os.path.join(BUILD_DIR, "proofs", "proof_carrying")
            os.makedirs(proof_dir, exist_ok=True)
            atomic_write(
                os.path.join(proof_dir, "NO_CERTIFICATES.txt"),
                "proof-carrying produced no certificates for this build: "
                "no obfuscation transformation pairs were available in a "
                "formalism the prover consumes. Any pre-LA-262 certificates "
                "in this directory proved unrelated toy examples and are "
                "not evidence about the artifact.\n")
        except Exception as e:
            log("ERROR", f"Proof-carrying obfuscation failed: {e}")
    else:
        log("SKIP", "Proof-carrying obfuscation not enabled (use --verify proof-carrying)")

    # Item 61: Formal Semantic Preservation Proofs
    if opts.verify_preservation_formal:
        log("PROOF", "Running formal semantic preservation proofs (Item 61)...")
        try:
            from scripts.proofs.semantic_preservation import SemanticPreservationProver
            prover = SemanticPreservationProver(timeout_ms=30000)
            with open(opts.payload, encoding='utf-8') as f:
                src_a = f.read()
            obf_path = obfuscated_output if os.path.exists(obfuscated_output) else os.path.join(BUILD_DIR, obfuscated_name)
            if os.path.exists(obf_path):
                with open(obf_path, encoding='utf-8') as f:
                    src_b = f.read()
                result = prover.prove_equivalence(src_a, src_b, "obfuscation_pipeline")
                status = "PASS" if result.equivalent else "FAIL"
                log("PROOF", f"  Pipeline semantic preservation: {status} ({result.solver_time_ms:.1f}ms)")
                if not result.equivalent and result.error:
                    log("PROOF", f"  Error: {result.error}")
            proof_dir = os.path.join(BUILD_DIR, "proofs", "semantic_preservation")
            os.makedirs(proof_dir, exist_ok=True)
            for p in prover.proofs:
                fname = f"preservation_proof_{p.transformation_type}.json"
                with open(os.path.join(proof_dir, fname), "w") as f:
                    json.dump(p.to_certificate_dict(), f, indent=2)
            log("PROOF", f"Proof certificates → {proof_dir}")
        except Exception as e:
            log("ERROR", f"Formal preservation proof failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Formal preservation proof not enabled (use --verify verify-preservation-formal)")

    if opts.prove_vm:
        log("PROOF", "Running VM correctness proofs (Item 92)...")
        try:
            from scripts.proofs.vm_correctness import VMCorrectnessProver
            prover = VMCorrectnessProver(timeout_ms=30000)
            results = prover.prove_all_instructions()
            passed = sum(1 for r in results if r.equivalent)
            total = len(results)
            log("PROOF", f"VM correctness: {passed}/{total} instructions proven")
            for r in results:
                status = "PASS" if r.equivalent else "FAIL"
                log("PROOF", f"  {r.opcode:8s} {status} ({r.solver_time_ms:.1f}ms)")
            proof_dir = os.path.join(BUILD_DIR, "proofs", "vm")
            os.makedirs(proof_dir, exist_ok=True)
            for r in results:
                fname = f"vm_proof_{r.opcode.lower()}.json"
                with open(os.path.join(proof_dir, fname), "w") as f:
                    json.dump(r.to_certificate_dict(), f, indent=2)
            log("PROOF", f"Proof certificates → {proof_dir}")
        except Exception as e:
            log("ERROR", f"VM correctness proof failed: {e}")
            import traceback
            traceback.print_exc()

    if opts.prove_fragments:
        log("PROOF", "Running fragment safety proofs (Item 93)...")
        # Line audit LA-262: this stage proved fixed toy fragments
        # (x+y chained into x*y) unrelated to any fragment this build
        # produced, then wrote PASS certificates as build evidence.
        # Fragment safety certificates are only meaningful when bound to
        # fragments this build actually emitted; the fragment pipeline
        # does not currently export fragments in the prover's bit-vector
        # expression format, so the honest outcome is: no certificates.
        log("PROOF",
            "No build-produced fragments available in prover-compatible "
            "form -- emitting no certificates (fabricated toy proofs are "
            "not build evidence)")
        try:
            proof_dir = os.path.join(BUILD_DIR, "proofs", "fragment")
            os.makedirs(proof_dir, exist_ok=True)
            atomic_write(
                os.path.join(proof_dir, "NO_CERTIFICATES.txt"),
                "fragment-safety produced no certificates for this build: "
                "no build-emitted fragments were available in a formalism "
                "the prover consumes. Any pre-LA-262 certificates in this "
                "directory proved unrelated toy examples and are not "
                "evidence about the artifact.\n")
        except Exception as e:
            log("ERROR", f"Fragment safety proof failed: {e}")

    if opts.verify_watermark_survivability:
        log("PROOF", "Running watermark survivability proofs (Item 95)...")
        try:
            from scripts.proofs.watermark_survivability import (
                WatermarkSurvivabilityProver, IDENTITY, RENAME, DEADCODE, CFG_FLATTEN,
            )
            prover = WatermarkSurvivabilityProver(timeout_ms=30000)
            wm = "NixonCorp-Proof-95"
            for t in [IDENTITY, RENAME, DEADCODE, CFG_FLATTEN]:
                proof = prover.prove_survives_pass(wm, t)
                status = "PASS" if proof.survived else "FAIL"
                log("PROOF", f"  {t.name:25s} {status} ({proof.solver_time_ms:.1f}ms)")
            pipeline = [RENAME, DEADCODE, CFG_FLATTEN]
            pipe_proof = prover.prove_survives_pipeline(wm, pipeline)
            log("PROOF", f"  pipeline{' ':>21s} {'PASS' if pipe_proof.survived else 'FAIL'} ({pipe_proof.solver_time_ms:.1f}ms)")
            proof_dir = os.path.join(BUILD_DIR, "proofs", "watermark")
            os.makedirs(proof_dir, exist_ok=True)
            for proof in prover.proofs:
                fname = f"watermark_proof_{proof.transformation[:20]}.json"
                with open(os.path.join(proof_dir, fname), "w") as f:
                    json.dump(proof.to_certificate_dict(), f, indent=2)
            log("PROOF", f"Proof certificates → {proof_dir}")
        except Exception as e:
            log("ERROR", f"Watermark survivability proof failed: {e}")
            import traceback
            traceback.print_exc()

    if opts.verify_mutations:
        log("PROOF", "Running mutation safety proofs (Item 96)...")
        # Line audit LA-262: this stage proved a fixed toy IR string pair
        # unrelated to any mutation this build applied, then wrote PASS
        # certificates as build evidence.  Mutation safety certificates
        # are only meaningful when bound to (pre, post) mutation pairs
        # this build actually produced; the mutation stages do not
        # currently export pairs in the prover's IR format, so the honest
        # outcome is: no certificates.
        log("PROOF",
            "No build-produced mutation pairs available in prover-compatible "
            "form -- emitting no certificates (fabricated toy proofs are "
            "not build evidence)")
        try:
            proof_dir = os.path.join(BUILD_DIR, "proofs", "mutation")
            os.makedirs(proof_dir, exist_ok=True)
            atomic_write(
                os.path.join(proof_dir, "NO_CERTIFICATES.txt"),
                "mutation-safety produced no certificates for this build: "
                "no build-emitted mutation pairs were available in a "
                "formalism the prover consumes. Any pre-LA-262 certificates "
                "in this directory proved unrelated toy examples and are "
                "not evidence about the artifact.\n")
        except Exception as e:
            log("ERROR", f"Mutation safety proof failed: {e}")

    if opts.verify_jit:
        log("PROOF", "Running JIT reassembly proofs (Item 97)...")
        # Line audit LA-262: this stage proved a fixed toy fragment pair
        # unrelated to any JIT output this build produced, then wrote PASS
        # certificates as build evidence.  Reassembly certificates are
        # only meaningful when bound to fragments and reassembled output
        # this build actually emitted; the JIT pipeline does not export
        # these in the prover's IR format, so the honest outcome is: no
        # certificates.
        log("PROOF",
            "No build-produced JIT fragments available in prover-compatible "
            "form -- emitting no certificates (fabricated toy proofs are "
            "not build evidence)")
        try:
            proof_dir = os.path.join(BUILD_DIR, "proofs", "jit")
            os.makedirs(proof_dir, exist_ok=True)
            atomic_write(
                os.path.join(proof_dir, "NO_CERTIFICATES.txt"),
                "jit-reassembly produced no certificates for this build: "
                "no build-emitted JIT fragments were available in a "
                "formalism the prover consumes. Any pre-LA-262 certificates "
                "in this directory proved unrelated toy examples and are "
                "not evidence about the artifact.\n")
        except Exception as e:
            log("ERROR", f"JIT reassembly proof failed: {e}")

    if opts.proof_aware_optimizer:
        log("PROOF", "Running proof-aware optimizer (Item 99)...")
        try:
            from scripts.optimizer.proof_aware import ProofAwareOptimizer
            from scripts.optimizer.profiler import FunctionInfo
            optimizer = ProofAwareOptimizer(
                max_overhead_pct=opts.max_cpu_overhead,
                max_size_mult=opts.max_size_mult,
                min_security=opts.min_security,
            )
            import ast as _ast
            with open(opts.payload, encoding='utf-8') as f:
                source = f.read()
            tree = _ast.parse(source)
            functions = [
                FunctionInfo(name=n.name if hasattr(n, 'name') else f"fn_{i}",
                             lines_of_code=len(n.body) if hasattr(n, 'body') else 1,
                             exec_frequency=1.0,
                             category="general")
                for i, n in enumerate(_ast.walk(tree)) if isinstance(n, _ast.FunctionDef)
            ]
            if not functions:
                functions = [FunctionInfo(name="main", lines_of_code=10, exec_frequency=1.0, category="general")]

            # Read actual proof results from build artifacts instead of hardcoding
            proofs = {
                "ast_rename": False,
                "ast_dead_code": False,
                "ast_mba": False,
                "cfg_flatten": False,
                "vm_exec": False,
                "jit_compile": False,
                "rop_exec": False,
            }

            # Read certificates from build/certificates/
            cert_dir = os.path.join(BUILD_DIR, "certificates")
            if os.path.isdir(cert_dir):
                for fname in sorted(os.listdir(cert_dir)):
                    if fname.endswith(".json") and fname != "certificate_chain.json":
                        fpath = os.path.join(cert_dir, fname)
                        try:
                            with open(fpath, encoding='utf-8') as _f:
                                cert_data = json.load(_f)
                            pass_name = cert_data.get("pass_name", "")
                            validated = cert_data.get("validated", False)
                            if validated:
                                if pass_name == "obfuscation":
                                    proofs["ast_rename"] = True
                                    proofs["ast_dead_code"] = True
                                    proofs["ast_mba"] = True
                                    proofs["cfg_flatten"] = True
                        except Exception:
                            pass

            # Read VM correctness proof results (Item 92)
            vm_dir = os.path.join(BUILD_DIR, "proofs", "vm")
            if os.path.isdir(vm_dir):
                vm_pass = True
                for fname in sorted(os.listdir(vm_dir)):
                    if fname.endswith(".json"):
                        try:
                            with open(os.path.join(vm_dir, fname)) as _f:
                                data = json.load(_f)
                            if not data.get("validated", False):
                                vm_pass = False
                                break
                        except Exception:
                            vm_pass = False
                            break
                proofs["vm_exec"] = vm_pass
                log("PROOF", f"VM proofs: {vm_pass}")

            # Read JIT reassembly proof results (Item 97)
            jit_dir = os.path.join(BUILD_DIR, "proofs", "jit")
            if os.path.isdir(jit_dir):
                jit_pass = True
                for fname in sorted(os.listdir(jit_dir)):
                    if fname.endswith(".json"):
                        try:
                            with open(os.path.join(jit_dir, fname)) as _f:
                                data = json.load(_f)
                            if not data.get("validated", False):
                                jit_pass = False
                                break
                        except Exception:
                            jit_pass = False
                            break
                proofs["jit_compile"] = jit_pass
                log("PROOF", f"JIT proofs: {jit_pass}")
            assignment = optimizer.optimize_with_proofs(
                functions, proofs,
                budget={"max_cpu_overhead": opts.max_cpu_overhead,
                        "max_size_mult": opts.max_size_mult,
                        "min_security": opts.min_security},
            )
            report = optimizer.generate_proof_report(functions, assignment, proofs)
            print(report)
            proof_dir = os.path.join(BUILD_DIR, "proofs", "optimizer")
            os.makedirs(proof_dir, exist_ok=True)
            report_path = os.path.join(proof_dir, "proof_aware_report.json")
            atomic_write(report_path, json.dumps({
                "assignment": {k: v for k, v in assignment.items()},
                "proofs": proofs,
            }, indent=2))
            log("PROOF", f"Proof-aware optimizer report → {report_path}")
        except Exception as e:
            log("ERROR", f"Proof-aware optimizer failed: {e}")
            import traceback
            traceback.print_exc()

    # Proof Coverage Report (Feature 153)
    if opts.proof_coverage:
        stage_proof_coverage(opts)
    else:
        log("SKIP", "Proof coverage report not enabled (use --verify proof-coverage)")

    # Proof Soundness Harness (Feature 174)
    if opts.proof_soundness:
        stage_proof_soundness(opts)
    else:
        log("SKIP", "Proof soundness harness not enabled (use --verify proof-soundness)")

    # =========================================================================
    # Hardware Research Integration (Items 125-129)
    # =========================================================================
    # --branch-entangle and --multicore-entangle are gone: their backends
    # (runtime/src/branch_entangle.rs, multicore_entangle.rs) have no call path,
    # so the flags could only ever log "archived" and continue. A flag that can
    # never do anything is worse than no flag -- it reads as a protection.

    if opts.tee:
        stage_tee(tee_type=opts.tee_type)
    else:
        log("SKIP", "TEE not enabled (use --research tee)")

    if opts.sgx:
        stage_sgx()
    else:
        log("SKIP", "SGX not enabled (use --research sgx)")

    if opts.cpu_port:
        stage_cpu_port(seed=opts.randomization_seed)
    else:
        log("SKIP", "CPU port not enabled (use --research cpu-port)")

    if opts.gpu_hybrid:
        stage_gpu_hybrid()
    else:
        log("SKIP", "GPU hybrid not enabled (use --research gpu-hybrid)")

    # Item 125: GPU Fragment Execution
    if opts.gpu_execution:
        log("GPU", "Running GPU fragment execution (Item 125)...")
        try:
            from scripts.gpu.gpu_execution import GPUExecutor, is_gpu_available
            gpu_avail = is_gpu_available()
            executor = GPUExecutor(use_gpu=None)
            kernel = executor.generate_kernel("encrypt", num_threads=8)
            kernel["args"] = [256]
            test_data = bytes(range(64))
            executor.transfer_to_gpu(test_data)
            results = executor.execute_kernel(kernel)
            gpu_trace = executor.get_trace()
            log("GPU", f"GPU available: {gpu_avail}, kernel results: {len(results)} values")
            gpu_result_path = os.path.join(BUILD_DIR, "gpu_execution_result.json")
            atomic_write(gpu_result_path, json.dumps({
                "gpu_available": gpu_avail,
                "num_results": len(results),
                "trace": gpu_trace,
            }, indent=2))
            log("GPU", f"Report → {gpu_result_path}")
        except Exception as e:
            log("ERROR", f"GPU execution failed: {e}")
    else:
        log("SKIP", "GPU execution not enabled (use --research gpu-execution)")

    # NOTE: Item-126 gpu_hybrid runs once via stage_gpu_hybrid() above.
    # A divergent copy/paste duplicate here ran the feature a second time
    # with fixed self-test input and wrote an evidence file nothing reads.

    # Item 122: Microarchitectural Watermark
    if opts.uarch_watermark:
        log("UARCH_WM", "Embedding microarchitectural watermark (Item 122)...")
        try:
            from scripts.watermark.uarch_watermark import MicroarchitecturalWatermark
            payload_path = opts.payload
            with open(payload_path, encoding='utf-8') as f:
                src = f.read()
            wm = MicroarchitecturalWatermark()
            watermarked = wm.embed(src, "NixonCorp-UARCH-122")
            wm_path = os.path.join(BUILD_DIR, "uarch_watermarked.py")
            atomic_write(wm_path, watermarked)
            timings, delta = wm.measure_timing_signature(watermarked)
            log("UARCH_WM", f"Embedded; timing delta: {delta}ns")
            uarch_path = os.path.join(BUILD_DIR, "uarch_watermark_report.json")
            atomic_write(uarch_path, json.dumps({
                "timing_delta_ns": delta,
                "timings": timings,
                "watermark": "NixonCorp-UARCH-122",
            }, indent=2))
        except Exception as e:
            log("ERROR", f"UARCH watermark failed: {e}")
    else:
        log("SKIP", "UARCH watermark not enabled (use --research uarch-watermark)")

    # Item 129: Microarchitectural Diversity Generation
    if opts.uarch_diversity:
        log("UARCH_DIV", "Running microarchitectural diversity generation (Item 129)...")
        try:
            from scripts.diversity.uarch_diversity import MicroarchitecturalDiversityGenerator, detect_microarchitecture, select_variant_for_uarch
            uarch_info = detect_microarchitecture()
            gen = MicroarchitecturalDiversityGenerator()
            payload_path = opts.payload
            with open(payload_path, encoding='utf-8') as f:
                src = f.read()
            variants = gen.generate_all_variant_types(src)
            selected = select_variant_for_uarch(variants, uarch_info)
            variants_dir = os.path.join(BUILD_DIR, "uarch_variants")
            os.makedirs(variants_dir, exist_ok=True)
            for vtype, vcode in variants.items():
                vpath = os.path.join(variants_dir, f"uarch_variant_{vtype}.py")
                atomic_write(vpath, vcode)
            sel_path = os.path.join(variants_dir, "uarch_selected_variant.py")
            atomic_write(sel_path, selected)
            uarch_div_path = os.path.join(BUILD_DIR, "uarch_diversity_report.json")
            atomic_write(uarch_div_path, json.dumps({
                "uarch": uarch_info,
                "variants_generated": list(variants.keys()),
                "selected_variant_type": "detected",
                "hardware_vendor": uarch_info.get("vendor", "unknown"),
            }, indent=2))
            log("UARCH_DIV", f"Generated {len(variants)} uarch-aware variants, selected for {uarch_info['vendor']}")
        except Exception as e:
            log("ERROR", f"UARCH diversity generation failed: {e}")
    else:
        log("SKIP", "UARCH diversity not enabled (use --research uarch-diversity)")

    # ZK State-Bound Execution
    if opts.zk_state:
        log("ZK_STATE", "Running ZK state-bound execution phase...")
        try:
            manifest = stage_zk_state(opts, None)
            if manifest:
                log("ZK_STATE", f"State valid: {manifest['state_machine']['transition_valid']}, "
                                f"total latency: {manifest['latency_ms']['total']:.2f}ms")
        except Exception as e:
            log("ERROR", f"ZK state phase failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "ZK state-bound execution not enabled (use --research zk-state)")

    # Plaintext Exposure Metric (Feature 151)
    if opts.plaintext_exposure:
        try:
            from scripts.stages.stage_exposure import stage_exposure
            stage_exposure(opts, ir_module, {
                "microjit": opts.microjit,
                "fragmentation": opts.fragment,
                "history_bound": opts.history_bound_decryption,
                "fhe_vm": opts.fhe_vm,
            })
        except Exception as e:
            log("ERROR", f"Plaintext exposure metric failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Plaintext exposure metric not enabled (use --verify plaintext-exposure)")

    # Protection Coverage Map (Feature 147) — after ALL protection stages
    coverage_map_result = None
    if opts.coverage_map and ir_module is not None:
        # LA-1549: construct a real shared PipelineTracker so the
        # evidence channel EXISTS in production.  Coverage verdicts are
        # fail-closed positive-evidence-only; a tracker that passes can
        # record into is the channel genuine evidence flows through.
        # Protections with no recorded application evidence are honestly
        # reported unprotected rather than flag-inferred.
        from scripts.coverage.pipeline_tracker import PipelineTracker
        pipeline_state = type('PipelineState', (), {
            'opts': opts,
            'globals': {'tracker': PipelineTracker()},
        })()
        coverage_map_result = stage_coverage(opts, ir_module, pipeline_state)
    else:
        if not opts.coverage_map:
            log("SKIP", "Coverage map not enabled (use --verify coverage-map)")
        elif ir_module is None:
            log("SKIP", "No IR module available for coverage map (use --verify coverage-map with IR-enabled pipeline)")

    # Security Regression Gates (Feature 146)
    if opts.security_gates:
        if not stage_security_gates(opts):
            log("SECURITY_GATES", "BLOCKER gates failed — exiting with error")
            sys.exit(1)
    else:
        log("SKIP", "Security gates not enabled (use --verify security-gates)")

    # Security Knowledge Graph (Feature 149) — after coverage + conflict stages
    if opts.knowledge_graph:
        try:
            from scripts.conflicts import KNOWN_CONFLICTS, ConflictGraph
            conflict_graph = ConflictGraph()
            for c in KNOWN_CONFLICTS:
                conflict_graph.add_conflict_obj(c)
            stage_knowledge_graph(opts, coverage_map=coverage_map_result, conflict_graph=conflict_graph)
        except Exception as e:
            log("ERROR", f"Knowledge graph generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Security knowledge graph not enabled (use --verify knowledge-graph)")

    # Adversarial Benchmark Generator (Feature 175)
    if opts.adversarial_bench:
        log("ADV_BENCH", "Running adversarial benchmark generator...")
        try:
            stage_adversarial_bench(opts)
        except Exception as e:
            log("ERROR", f"Adversarial benchmark failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Adversarial benchmark not enabled (use --research adversarial-bench)")

    # Feature classification (Phase 5)
    if opts.classify_features:
        log("CLASSIFY_FEATURES", "Running feature classification...")
        try:
            from scripts.classify_features import (
                build_report, print_summary, load_artefact_manifest,
            )
            from scripts.artifacts.manifest import manifest_path, write_manifest
            # Line audit LA-260: the package step writes the manifest
            # immediately after copying the payload, but later stages can
            # mutate the same artifact (diagnostic marking, proof-section
            # injection, adaptive adversarial rewriting) — leaving the
            # manifest's hashes/gates describing a stale artifact and
            # corrupting the exercised/live evidence chain built on it.
            # Regenerate against what is actually on disk NOW, after every
            # mutation stage has run, before any consumer reads it.
            try:
                _mut_cands = sorted(
                    f for f in os.listdir(BUILD_DIR)
                    if f.endswith("_obfuscated.py"))
                _mut_art = (os.path.join(BUILD_DIR, _mut_cands[0])
                            if _mut_cands else None)
                write_manifest(BUILD_DIR, _mut_art)
                log("CLASSIFY_FEATURES",
                    "artefact manifest regenerated against post-mutation bytes")
            except Exception as _mregen_exc:
                raise SystemExit(
                    "artefact manifest regeneration failed: %s; refusing "
                    "to classify against stale evidence" % (_mregen_exc,))
            # The manifest the package step wrote is what makes
            # "exercised" answerable. Without it every feature is
            # reported LIVE (unverified) rather than LIVE.
            _manifest = manifest_path(BUILD_DIR)
            if os.path.exists(_manifest):
                load_artefact_manifest(_manifest)
            else:
                log("CLASSIFY_FEATURES",
                    "No artefact manifest — 'exercised' will be unverified")
            report = build_report()
            print_summary(report)
            out_path = os.path.join(BUILD_DIR, "feature_classification.json")
            os.makedirs(BUILD_DIR, exist_ok=True)
            atomic_write(out_path, json.dumps(report, indent=2))
            log("CLASSIFY_FEATURES", f"Report → {out_path}")
            _need = getattr(opts, "require_live_features", None)
            if _need is not None and report["summary"].get("live", 0) < int(_need):
                raise RuntimeError(
                    "feature liveness gate: %d LIVE feature(s), %d required"
                    % (report["summary"].get("live", 0), int(_need)))
        except ImportError as e:
            log("ERROR", f"Feature classification not available: {e}")
        except Exception as e:
            log("ERROR", f"Feature classification failed: {e}")

    # Reproducibility Score (Feature 178)
    if opts.reproducibility_score:
        stage_reproducibility(opts)
    else:
        log("SKIP", "Reproducibility score not enabled (use --verify reproducibility-score)")

    # Research Artifact Generator (Feature 155) — ABSOLUTE END of pipeline
    if opts.generate_artifacts:
        stage_artifacts(opts, locals().get("_all_metrics"))
    else:
        log("SKIP", "Artifact generation not enabled (use --verify generate-artifacts)")

    # Reality Score (Feature 167) — after all metrics stages
    if opts.reality_score:
        try:
            from scripts.stages.stage_reality import stage_reality
            stage_reality(opts)
        except Exception as e:
            log("ERROR", f"Reality score computation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Reality score not enabled (use --verify reality-score)")

    # Security Debt Index (Feature 170) — after all other stages
    if opts.security_debt:
        try:
            stage_security_debt(opts)
        except Exception as e:
            log("ERROR", f"Security debt index computation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Security debt index not enabled (use --verify security-debt)")

    # Evidence Ledger (Feature 168) — after all other stages
    if opts.evidence_ledger:
        try:
            from scripts.stages.stage_evidence import stage_evidence
            stage_evidence(opts)
        except Exception as e:
            log("ERROR", f"Evidence ledger generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Evidence ledger not enabled (use --verify evidence-ledger)")

    # Independent Verification Bundle (Feature 177) — after all other stages
    if opts.verification_bundle:
        try:
            stage_verification_bundle(opts)
        except Exception as e:
            log("ERROR", f"Verification bundle generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Verification bundle not enabled (use --verify verification-bundle)")

    # Feature 169: Reachability Coverage Report
    if opts.reachability_report:
        try:
            from scripts.stages.stage_reachability import stage_reachability
            stage_reachability(opts)
        except Exception as e:
            log("ERROR", f"Reachability report failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Reachability report not enabled (use --verify reachability-report)")

    # False Confidence Detector (Feature 173) — audit only, no payload required
    if opts.false_confidence_audit:
        result = stage_false_confidence(opts)
        if result and result.critical_count > 0:
            log("FALSE_CONFIDENCE", f"{result.critical_count} critical issues found — review recommended")
    else:
        log("SKIP", "False confidence audit disabled by the anti-REA gate (selective control: --exclude rea.false-confidence)")

    # Claim Auditor (Feature 172) — scan for unsupported security claims
    if opts.claim_verification:
        result = stage_claim_verification(opts)
        if result and result.critical_count > 0:
            log("CLAIM_AUDIT", f"{result.critical_count} critical unsupported claims — review recommended")
    else:
        log("SKIP", "Claim audit not enabled (use --verify claim-verification)")

    # Feature 179: Security Confidence Interval
    if opts.confidence_interval:
        try:
            stage_confidence(opts)
        except Exception as e:
            log("ERROR", f"Confidence interval computation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Confidence interval not enabled (use --verify confidence-interval)")

    # Feature 180: Self-Audit Agent — final pipeline stage
    if opts.self_check:
        try:
            stage_self_check(opts)
        except Exception as e:
            log("ERROR", f"Self-audit failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Self-check not enabled (use --verify self-check)")

    # Feature 171: Assumption Tracker — absolute end of pipeline
    if opts.assumptions_report:
        try:
            stage_assumptions(opts)
        except Exception as e:
            log("ERROR", f"Assumption report failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Assumption report not enabled (use --verify assumptions-report)")

    # Feature 176: Feature Retirement Framework — after all other analysis
    if opts.retirement_report:
        try:
            from scripts.stages.stage_retirement import stage_retirement
            stage_retirement(opts)
        except Exception as e:
            log("ERROR", f"Retirement report failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Retirement report not enabled (use --verify retirement-report)")

    # Feature 186: Trust Boundary Mapper
    if opts.trust_boundary:
        try:
            stage_trust_boundary(opts)
        except Exception as e:
            log("ERROR", f"Trust boundary mapping failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Trust boundary mapping not enabled (use --verify trust-boundary)")

    # Feature 187: Evidence Completeness Score
    if opts.evidence_completeness:
        try:
            stage_evidence_completeness(opts)
        except Exception as e:
            log("ERROR", f"Evidence completeness scoring failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Evidence completeness not enabled (use --verify evidence-completeness)")

    # Feature 188: Dependency Graph Validation
    if opts.dependency_graph:
        try:
            stage_dependency_graph(opts)
        except Exception as e:
            log("ERROR", f"Dependency graph validation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Dependency graph validation not enabled (use --verify dependency-graph)")

    # Feature 189: Attack Surface Enumerator
    if opts.attack_surface:
        try:
            stage_attack_surface(opts)
        except Exception as e:
            log("ERROR", f"Attack surface enumeration failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Attack surface enumeration not enabled (use --verify attack-surface)")

    # Feature 190: Security Invariant Engine
    if opts.invariant_engine:
        try:
            stage_invariant_engine(opts)
        except Exception as e:
            log("ERROR", f"Invariant engine verification failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Invariant engine not enabled (use --verify invariant-engine)")

    # Feature 181: Independent Auditor Mode
    if opts.independent_review:
        try:
            stage_independent_review(opts)
        except Exception as e:
            log("ERROR", f"Independent audit failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Independent review not enabled (use --verify independent-review)")

    # Feature 182: Metric Manipulation Detector
    if opts.manipulation_detector:
        try:
            stage_manipulation_detector(opts)
        except Exception as e:
            log("ERROR", f"Manipulation detection failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Manipulation detector disabled by the anti-REA gate (selective control: --exclude rea.manipulation)")

    # Feature 183: Benchmark Integrity Framework
    if opts.benchmark_integrity:
        try:
            stage_benchmark_integrity(opts)
        except Exception as e:
            log("ERROR", f"Benchmark integrity verification failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Benchmark integrity not enabled (use --verify benchmark-integrity)")

    # Feature 184: Verification Diversity
    if opts.verification_diversity:
        try:
            stage_verification_diversity(opts)
        except Exception as e:
            log("ERROR", f"Verification diversity analysis failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Verification diversity not enabled (use --verify verification-diversity)")

    # Feature 185: Audit Drift Detection
    if opts.drift_check:
        try:
            stage_drift_check(opts)
        except Exception as e:
            log("ERROR", f"Audit drift detection failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Drift detection not enabled (use --verify drift-check)")

    # Feature 191: Silent Fallback Detector
    if opts.silent_fallback:
        try:
            stage_silent_fallback(opts)
        except Exception as e:
            log("ERROR", f"Silent fallback detection failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Silent fallback detector not enabled (use --verify silent-fallback)")

    # Feature 192: Runtime Truth Monitor
    if opts.runtime_truth:
        try:
            stage_runtime_truth(opts)
        except Exception as e:
            log("ERROR", f"Runtime truth monitoring failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Runtime truth monitor not enabled (use --verify runtime-truth)")

    # Feature 193: Feature Effectiveness Score
    if opts.feature_effectiveness:
        try:
            stage_feature_effectiveness(opts)
        except Exception as e:
            log("ERROR", f"Feature effectiveness scoring failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Feature effectiveness not enabled (use --verify feature-effectiveness)")

    # Feature 194: Protection ROI Engine
    if opts.protection_roi:
        try:
            stage_protection_roi(opts)
        except Exception as e:
            log("ERROR", f"Protection ROI computation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Protection ROI not enabled (use --verify protection-roi)")

    # Feature 195: Longitudinal Security Tracking
    if opts.longitudinal_tracking:
        try:
            stage_longitudinal_tracking(opts)
        except Exception as e:
            log("ERROR", f"Longitudinal tracking failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Longitudinal tracking not enabled (use --verify longitudinal-tracking)")

    # Feature 196: Attack Corpus
    if opts.attack_corpus:
        try:
            stage_attack_corpus(opts)
        except Exception as e:
            log("ERROR", f"Attack corpus generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Attack corpus not enabled (use --verify attack-corpus)")

    # Feature 197: Release Confidence Score
    if opts.release_confidence:
        try:
            stage_release_confidence(opts)
        except Exception as e:
            log("ERROR", f"Release confidence scoring failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Release confidence not enabled (use --verify release-confidence)")

    # Feature 198: Formal Threat Coverage
    if opts.threat_coverage:
        try:
            stage_threat_coverage(opts)
        except Exception as e:
            log("ERROR", f"Threat coverage mapping failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Threat coverage not enabled (use --verify threat-coverage)")

    # Feature 199: Security Knowledge Base
    if opts.knowledge_base:
        try:
            stage_knowledge_base(opts)
        except Exception as e:
            log("ERROR", f"Knowledge base generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Knowledge base not enabled (use --verify knowledge-base)")

    # Feature 200: Self-Critique Engine
    if opts.self_critique:
        try:
            stage_self_critique(opts)
        except Exception as e:
            log("ERROR", f"Self-critique generation failed: {e}")
            import traceback
            traceback.print_exc()
    else:
        log("SKIP", "Self-critique disabled by the anti-REA gate (selective control: --exclude rea.self-critique)")

    # Final-artifact re-signing: stage06 signs at package time, but later
    # phases mutate the packaged file (diagnostic marker, proof-section
    # injection, adaptive rewrite) and every mutation invalidates the
    # sidecar.  Re-signing here -- after the last possible mutation --
    # authenticates the artifact the user actually receives.  No-op when
    # signing is not configured or nothing was packaged.
    try:
        _sign_env2 = str(getattr(opts, "sign_key_env", "") or "")
        _raw_key2 = os.environ.get(_sign_env2, "") if _sign_env2 else ""
        from scripts.artifact_sign import (
            sign_artifact_auto as _rs_sign,
            default_metadata as _rs_meta,
            write_sidecar as _rs_write,
            resolve_ed25519_private_key as _rs_ed,
        )
        _ed_priv2 = _rs_ed()
        _final_art = os.path.join(BUILD_DIR, obfuscated_name)
        if (_raw_key2 or _ed_priv2 is not None) and os.path.exists(_final_art):
            _meta2 = _rs_meta(extra={
                "build_id": str(getattr(opts, "build_id", "") or ""),
                "file": os.path.basename(_final_art),
            })
            _key2 = bytes.fromhex(_raw_key2) if _raw_key2 else None
            _sig2 = _rs_sign(_final_art, _key2, _meta2)
            if _sig2 is not None:
                _sidecar2 = _rs_write(_final_art, _sig2)
                log("SIGN", f"Final artifact re-signed: {_sidecar2}")
    except Exception as _rs_err:
        log("WARN", f"final re-signing failed (non-fatal): {_rs_err}")
    if _scripts_common.ERROR_COUNT:
        log("ERROR", f"Pipeline incomplete: {_scripts_common.ERROR_COUNT} phase error(s); refusing successful exit")
        sys.exit(1)
    log("DONE", "Pipeline complete")
    log("DONE", f"Build artifacts: {BUILD_DIR}/")
    log("DONE", "Run: build/orbital-relay --help")


if __name__ == "__main__":
    main()
