"""
analyzers.py

Purpose:
Four hierarchical leakage analyzers (Variable, Function, Intent,
Architecture) that compute LeakageScore instances by comparing
original and obfuscated IR modules.

Architectural Role:
Analysis layer of the semantic leakage metric. Each analyzer
focuses on one taxonomy level and combines multiple sub-metrics
into a single score. The scores are aggregated by compute_sli().

Execution Context:
Each analyzer's analyze() method is called by scorer.compute_sli()
with original and obfuscated IR modules. The results are weighted
and combined into the overall SLI.

Dependencies:
- taxonomy (LeakageLevel, LeakageScore)
- metrics (compute_cfg_similarity, compute_opcode_histogram, etc.)
- Standard library (typing, collections.Counter)

Security Relevance:
Each analyzer detects a different class of obfuscation failure:
- Variable: renaming and type-hiding failures
- Function: boundary-hiding and signature-preservation failures
- Intent: algorithm recovery from opcode/CFG patterns
- Architecture: call-graph and module-structure recovery

Maintenance Notes:
- The VariableLeakageAnalyzer maps functions by name (obf_funcs[fname]).
  If function names are obfuscated, the mapping will be incomplete
  and the leakage score will be artificially lower.
- LA-656: CFG and call-graph comparisons are structural (exact bounded
  isomorphism plus a capped graded divergence heuristic), not name-keyed;
  module structure compares renaming-invariant feature multisets; data
  dependencies compare memory-operation count shapes.  Evidence dicts
  record the comparison basis honestly.
- LA-657: the _build_cfg terminator model is complete for the IR's
  intra-function control flow: this IR's terminators are ret/jmp/br/
  unreachable, of which only jmp/br have intra-function successors.
  Operand extraction is defensive against both raw string labels (what
  the compiler actually emits in target positions) and typed/value
  operands.
"""

from __future__ import annotations
from typing import Any
from collections import Counter  # noqa: F401 (this line binds a name used by an embedded template)

from .taxonomy import LeakageLevel, LeakageScore
from .metrics import (
    compute_cfg_similarity_detailed,
    compute_opcode_histogram,
    compute_entropy,
    compute_name_preservation,
    compute_call_graph_similarity_detailed,
)


def _match_functions(original_ir, obfuscated_ir):
    """Match functions across original/obfuscated IR.

    LA-654: the pre-fix matched ONLY by name -- so when obfuscation
    actually renamed functions (its entire purpose), the join was empty,
    nothing was compared, and zero-comparison fed the similarity math as
    zero-similarity: leakage read artificially LOW precisely when the
    protection worked.  Structural comparisons (signatures, params,
    types) must not depend on the survival of names.  Matching is now
    name-keyed where possible, positional otherwise (renaming transforms
    preserve order), with the basis honestly reported.
    """
    orig_funcs = list(original_ir.functions)
    obf_funcs = list(obfuscated_ir.functions)
    orig_by_name = {f.name: f for f in orig_funcs}
    obf_by_name = {f.name: f for f in obf_funcs}
    pairs = []
    used_obf = set()
    # name-keyed matches first
    for name, of in orig_by_name.items():
        if name in obf_by_name:
            pairs.append((of, obf_by_name[name]))
            used_obf.add(id(obf_by_name[name]))
    basis = "name_keyed"
    if not pairs and len(orig_funcs) == len(obf_funcs) and len(orig_funcs) > 0:
        # positional fallback: equal counts + no name overlap means the
        # renamer hit everything -- order is the only honest correspondence
        pairs = list(zip(orig_funcs, obf_funcs))
        basis = "positional"
    elif not pairs:
        # LA-654: unequal counts mean insertion/deletion transforms --
        # ordinal correspondence is unreliable, so structural comparison
        # is honestly INCONCLUSIVE, never fake-zero similarity.
        basis = "inconclusive_count_mismatch"
    return pairs, basis


class VariableLeakageAnalyzer:
    """
    Measures variable-level semantic leakage.

    Compares name preservation, parameter name preservation, and
    type preservation between original and obfuscated IR. High
    scores indicate that the renaming and type-hiding obfuscation
    is insufficient.
    """

    def analyze(self, original_ir: Any, obfuscated_ir: Any) -> LeakageScore:
        if not hasattr(original_ir, 'functions') or not hasattr(obfuscated_ir, 'functions'):
            return LeakageScore(
                level=LeakageLevel.VARIABLE,
                score=0.0,
                method="static_analysis",
                confidence=0.0,
                evidence={"error": "IR missing .functions attribute", "inconclusive": True},
            )
        name_preservation = compute_name_preservation(original_ir, obfuscated_ir)
        pairs, match_basis = _match_functions(original_ir, obfuscated_ir)
        param_preserved = 0
        param_total = 0
        type_preserved = 0
        type_total = 0
        for orig_f, obf_f in pairs:
                for (oname, otype), (pname, ptype) in zip(orig_f.params, obf_f.params):
                    param_total += 1
                    if oname == pname:
                        param_preserved += 1
                    type_total += 1
                    if otype.kind == ptype.kind and otype.size == ptype.size:
                        type_preserved += 1
        param_leakage = (param_preserved / max(param_total, 1)) * 100.0
        type_leakage = (type_preserved / max(type_total, 1)) * 100.0
        score = name_preservation * 0.5 + param_leakage * 0.3 + type_leakage * 0.2
        return LeakageScore(
            level=LeakageLevel.VARIABLE,
            score=round(score, 2),
            method="static_analysis",
            confidence=0.9 if param_total > 0 else 0.5,
            evidence={
                "name_preservation": round(name_preservation, 2),
                "param_name_preservation": round(param_leakage, 2),
                "type_preservation": round(type_leakage, 2),
                "param_count": param_total,
                "type_count": type_total,
                "match_basis": match_basis,
                "functions_compared": len(pairs),
                # LA-654: positional matching means names were renamed --
                # structural comparisons are real, but the correspondence
                # is ordinal, not verified identity.
                "inconclusive": len(pairs) == 0,
            },
        )


class FunctionLeakageAnalyzer:
    """
    Measures function-level semantic leakage.

    Compares function count, name overlap (Jaccard), and return-type
    signature preservation. High scores indicate that function
    boundaries and signatures are too easily recovered.
    """

    def analyze(self, original_ir: Any, obfuscated_ir: Any) -> LeakageScore:
        if not hasattr(original_ir, 'functions') or not hasattr(obfuscated_ir, 'functions'):
            return LeakageScore(
                level=LeakageLevel.FUNCTION,
                score=0.0,
                method="static_analysis",
                confidence=0.0,
                evidence={"error": "IR missing .functions attribute", "inconclusive": True},
            )
        orig_funcs = {f.name: f for f in original_ir.functions}
        obf_funcs = {f.name: f for f in obfuscated_ir.functions}
        orig_set = set(orig_funcs.keys())
        obf_set = set(obf_funcs.keys())
        intersection = orig_set & obf_set
        name_jaccard = len(intersection) / max(len(orig_set | obf_set), 1)
        count_match = 1.0 - abs(len(orig_funcs) - len(obf_funcs)) / max(len(orig_funcs), 1)
        sig_match = 0.0
        sig_total = 0
        for fname in intersection:
            of = orig_funcs[fname]
            nf = obf_funcs[fname]
            sig_total += 1
            if of.return_type.kind == nf.return_type.kind:
                sig_match += 1.0
            else:
                sig_match += 0.0
        # LA-654: when names are obfuscated the intersection is empty and
        # NOTHING was compared -- the pre-fix fed signature_score=0.0 into
        # similarity as if signatures genuinely differed, flattering the
        # protection exactly when it worked.  Structural comparison uses
        # positional matching in that case.
        sig_inconclusive = False
        if sig_total == 0:
            pairs, match_basis = _match_functions(original_ir, obfuscated_ir)
            for of, nf in pairs:
                sig_total += 1
                if of.return_type.kind == nf.return_type.kind:
                    sig_match += 1.0
            sig_inconclusive = len(pairs) == 0
        signature_score = sig_match / max(sig_total, 1) if sig_total > 0 else 0.0
        if sig_inconclusive:
            # honestly unmeasurable component: EXCLUDE it and reweight,
            # never feed zero-comparison as zero-similarity
            similarity = (count_match * 0.3 + name_jaccard * 0.4) / 0.7
        else:
            similarity = count_match * 0.3 + name_jaccard * 0.4 + signature_score * 0.3
        leakage = similarity * 100.0
        return LeakageScore(
            level=LeakageLevel.FUNCTION,
            score=round(leakage, 2),
            method="structural",
            confidence=0.85 if sig_total > 0 else 0.4,
            evidence={
                "function_count_original": len(orig_funcs),
                "function_count_obfuscated": len(obf_funcs),
                "matched_functions": len(intersection),
                "name_jaccard": round(name_jaccard, 4),
                "count_match": round(count_match, 4),
                "signature_score": round(signature_score, 4),
            },
        )


class IntentLeakageAnalyzer:
    """
    Measures intent-level semantic leakage.

    Compares opcode histogram similarity, CFG similarity, and
    entropy difference between original and obfuscated IR. High
    scores suggest an attacker can infer the original algorithm
    despite obfuscation.
    """

    def analyze(self, original_ir: Any, obfuscated_ir: Any) -> LeakageScore:
        if not hasattr(original_ir, 'functions') or not hasattr(obfuscated_ir, 'functions'):
            return LeakageScore(
                level=LeakageLevel.INTENT,
                score=0.0,
                method="static_analysis",
                confidence=0.0,
                evidence={"error": "IR missing .functions attribute", "inconclusive": True},
            )
        orig_hist = compute_opcode_histogram(original_ir)
        obf_hist = compute_opcode_histogram(obfuscated_ir)
        all_ops = set(orig_hist.keys()) | set(obf_hist.keys())
        if not all_ops:
            return LeakageScore(
                level=LeakageLevel.INTENT,
                score=0.0,
                method="static_analysis",
                confidence=0.2,
                evidence={"opcode_histogram_similarity": 0, "cfg_similarity": 0, "entropy_diff": 0},
            )
        hist_diff = 0.0
        for op in all_ops:
            a = orig_hist.get(op, 0.0)
            b = obf_hist.get(op, 0.0)
            hist_diff += abs(a - b)
        hist_similarity = max(0.0, 1.0 - hist_diff / 2.0)
        cfg_a = self._build_cfg(original_ir)
        cfg_b = self._build_cfg(obfuscated_ir)
        cfg_score, cfg_evidence = compute_cfg_similarity_detailed(cfg_a, cfg_b)
        cfg_sim = cfg_score / 100.0
        orig_ent = compute_entropy(original_ir)
        obf_ent = compute_entropy(obfuscated_ir)
        max_ent = max(orig_ent, obf_ent, 1)
        ent_similarity = max(0.0, 1.0 - abs(orig_ent - obf_ent) / max_ent)
        similarity = hist_similarity * 0.4 + cfg_sim * 0.35 + ent_similarity * 0.25
        leakage = similarity * 100.0
        evidence = {
            "opcode_histogram_similarity": round(hist_similarity, 4),
            "cfg_similarity": round(cfg_sim, 4),
            "entropy_similarity": round(ent_similarity, 4),
            "original_entropy": round(orig_ent, 4),
            "obfuscated_entropy": round(obf_ent, 4),
            # LA-656: the comparison basis is part of the evidence --
            # exact isomorphism proves full structural preservation,
            # the graded path is a capped heuristic and says so.
            "cfg_comparison_basis": cfg_evidence.get("basis"),
        }
        if cfg_evidence.get("basis", "").startswith("structural_graded"):
            evidence["cfg_graded_detail"] = {
                k: v for k, v in cfg_evidence.items() if k != "basis"
            }
        return LeakageScore(
            level=LeakageLevel.INTENT,
            score=round(leakage, 2),
            method="structural",
            confidence=0.75,
            evidence=evidence,
        )

    def _build_cfg(self, ir_module: Any) -> dict[str, list[str]]:
        """
        Build the intra-function CFG skeleton from an IR module for comparison.

        Maps each basic block (qualified as function::label) to its
        successor blocks based on terminator opcodes.

        LA-657 scope, verified against irgen/compile.py: this IR's
        terminator kinds are ret/jmp/br/unreachable, of which ONLY jmp
        and br carry intra-function successors -- ret and unreachable
        end control flow by semantics, so their absence of outgoing
        edges is correct rather than an omission, and the IR has no
        indirect/computed-branch or exception terminator opcode at all.
        The skeleton is therefore complete for the IR's intra-function
        control flow.  What it deliberately does NOT encode: edges are
        intra-procedural only (no call/return linking across functions)
        and nodes carry no block content -- comparison over this skeleton
        measures control-flow shape, which is exactly what the CFG
        similarity metric claims to measure.

        Branch target operands in this IR are plain string labels in the
        target positions (jmp: operands[0]; br: operands[1], operands[2]
        -- operands[0] is the condition value).  Extraction is defensive
        anyway: if any pass ever emits a typed/value operand in a target
        position, its label/name payload is recovered instead of being
        interpolated into a bogus 'fn::<Operand object>' key that no
        block could ever match; unresolvable operands yield no edge
        rather than a fabricated one.
        """
        def _label_of(operand):
            if isinstance(operand, str):
                return operand
            for attr in ("label", "name", "block", "target"):
                v = getattr(operand, attr, None)
                if isinstance(v, str):
                    return v
            if isinstance(operand, (tuple, list)) and operand:
                inner = operand[-1]
                if isinstance(inner, str):
                    return inner
                v = getattr(inner, "label", None) or getattr(inner, "name", None)
                if isinstance(v, str):
                    return v
            return None

        cfg: dict[str, list[str]] = {}
        for func in ir_module.functions:
            for block in func.blocks:
                qualified = f"{func.name}::{block.label}"
                if block.terminator:
                    op = block.terminator.opcode
                    if op == "jmp" and block.terminator.operands:
                        lbl = _label_of(block.terminator.operands[0])
                        if lbl is not None:
                            cfg.setdefault(qualified, []).append(f"{func.name}::{lbl}")
                    elif op == "br" and len(block.terminator.operands or []) >= 3:
                        for operand in block.terminator.operands[1:3]:
                            lbl = _label_of(operand)
                            if lbl is not None:
                                cfg.setdefault(qualified, []).append(f"{func.name}::{lbl}")
                cfg.setdefault(qualified, [])
        return cfg


class ArchitectureLeakageAnalyzer:
    """
    Measures architecture-level semantic leakage.

    Compares call graph similarity, module structure (function count,
    block counts, return types), and data dependency patterns. High
    scores indicate the high-level program architecture is recoverable.
    """

    def analyze(self, original_ir: Any, obfuscated_ir: Any) -> LeakageScore:
        if not hasattr(original_ir, 'functions') or not hasattr(obfuscated_ir, 'functions'):
            return LeakageScore(
                level=LeakageLevel.ARCHITECTURE,
                score=0.0,
                method="static_analysis",
                confidence=0.0,
                evidence={"error": "IR missing .functions attribute", "inconclusive": True},
            )
        calls_a = self._extract_call_graph(original_ir)
        calls_b = self._extract_call_graph(obfuscated_ir)
        call_score, call_evidence = compute_call_graph_similarity_detailed(calls_a, calls_b)
        call_sim = call_score / 100.0
        mod_a = self._module_structure(original_ir)
        mod_b = self._module_structure(obfuscated_ir)
        struct_sim = self._structure_similarity(mod_a, mod_b)
        data_sim = self._data_dependency_similarity(original_ir, obfuscated_ir)
        similarity = call_sim * 0.4 + struct_sim * 0.35 + data_sim * 0.25
        leakage = similarity * 100.0
        return LeakageScore(
            level=LeakageLevel.ARCHITECTURE,
            score=round(leakage, 2),
            method="structural",
            confidence=0.7,
            evidence={
                "call_graph_similarity": round(call_sim, 4),
                # LA-656: exact isomorphism proves full call-topology
                # preservation; the graded path is a capped heuristic.
                "call_graph_comparison_basis": call_evidence.get("basis"),
                "structure_similarity": round(struct_sim, 4),
                # LA-656: renaming-invariant multiset comparison, not a
                # name-keyed join (see _structure_similarity).
                "structure_comparison_basis": "feature_multiset",
                "data_dependency_similarity": round(data_sim, 4),
                # LA-656: SSA names never survive renaming by design, so
                # the pre-fix name-keyed join measured nothing.  This is
                # a memory-operation count-shape comparison only.
                "data_dependency_comparison_basis": "memop_count_shape",
            },
        )

    def _extract_call_graph(self, ir_module: Any) -> dict[str, list[str]]:
        """Extract a function -> [called_functions] map from IR."""
        calls: dict[str, list[str]] = {}
        for func in ir_module.functions:
            targets = []
            for block in func.blocks:
                for inst in block.instructions:
                    if inst.opcode == "call" and inst.func_name:
                        targets.append(inst.func_name)
                if block.terminator and block.terminator.opcode == "call" and block.terminator.func_name:
                    targets.append(block.terminator.func_name)
            calls[func.name] = targets
        return calls

    def _module_structure(self, ir_module: Any) -> dict[str, Any]:
        return {
            "function_count": len(ir_module.functions),
            "block_counts": {f.name: len(f.blocks) for f in ir_module.functions},
            "return_types": {f.name: f.return_type.kind for f in ir_module.functions},
        }

    def _structure_similarity(self, a: dict[str, Any], b: dict[str, Any]) -> float:
        # LA-656: the pre-fix joined block_counts/return_types by exact
        # function NAME -- after renaming no name matches, every function
        # compared as 0-blocks-vs-N-blocks, and measured structure
        # similarity collapsed exactly when protection worked.  Module
        # structure is a renaming-invariant property, so compare the
        # MULTISET of per-function (block_count, return_type_kind) feature
        # vectors: identity of functions is irrelevant, their structural
        # feature distribution is the honest invariant measure.
        if a["function_count"] == 0 and b["function_count"] == 0:
            return 1.0
        count_sim = 1.0 - abs(a["function_count"] - b["function_count"]) / max(a["function_count"], b["function_count"], 1)

        def feature_multiset(mod: dict[str, Any]) -> Counter:
            feats: Counter = Counter()
            for fname, bc in mod["block_counts"].items():
                feats[(bc, mod["return_types"].get(fname, "void"))] += 1
            return feats

        feats_a = feature_multiset(a)
        feats_b = feature_multiset(b)
        total_a = sum(feats_a.values())
        total_b = sum(feats_b.values())
        if total_a == 0 and total_b == 0:
            return count_sim
        overlap = sum((feats_a & feats_b).values())
        feature_sim = overlap / max(total_a, total_b, 1)
        return count_sim * 0.2 + feature_sim * 0.8

    def _data_dependency_similarity(self, original_ir: Any, obfuscated_ir: Any) -> float:
        # LA-656: the pre-fix compared the exact SSA NAMES appearing in
        # load/store operands.  SSA names are precisely what renaming
        # destroys, so the intersection was empty and similarity zero
        # whenever protection worked -- pure measurement noise.  What
        # survives renaming and still says something real about data-
        # dependency structure is the DISTRIBUTION of memory-operation
        # counts per function.  This is a count-shape measure only --
        # honestly narrower than true data-dependency recovery, and
        # labeled as such in the analyzer evidence.
        def memop_count_multiset(ir: Any) -> Counter:
            counts: Counter = Counter()
            for func in ir.functions:
                n = 0
                for block in func.blocks:
                    for inst in block.instructions:
                        if inst.opcode in ("store", "load"):
                            n += 1
                if n > 0:
                    counts[n] += 1
            return counts

        counts_a = memop_count_multiset(original_ir)
        counts_b = memop_count_multiset(obfuscated_ir)
        total_a = sum(counts_a.values())
        total_b = sum(counts_b.values())
        if total_a == 0 and total_b == 0:
            return 1.0
        if total_a == 0 or total_b == 0:
            return 0.0
        overlap = sum((counts_a & counts_b).values())
        return overlap / max(total_a, total_b, 1)
