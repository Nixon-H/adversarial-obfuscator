import ast
import hashlib
import json
import math
import os
from collections import Counter
from typing import Dict, Tuple

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _normalised_ast_dump(tree):
    """The tree with names, attributes and constant VALUES erased.

    This is the definition of "shape" the diversity tests use: two variants that
    differ only in identifier spelling or literal contents are the same shape.
    Everything else -- nesting, statement order, expression structure -- survives.
    """
    import copy
    t = copy.deepcopy(tree)
    for node in ast.walk(t):
        for attr in ("id", "name", "arg", "attr"):
            if hasattr(node, attr):
                try:
                    setattr(node, attr, "_")
                except (AttributeError, TypeError):
                    pass
        if isinstance(node, ast.Constant):
            node.value = "_"
    return ast.dump(t)


def _parse(path_or_source):
    if os.path.exists(path_or_source):
        with open(path_or_source, encoding="utf-8") as f:
            return ast.parse(f.read())
    return ast.parse(path_or_source)


def _ast_node_type_distribution(tree):
    types = Counter()
    for node in ast.walk(tree):
        types[type(node).__name__] += 1
    return types


def _ast_depth(tree):
    max_depth = 0

    def _walk(node, depth):
        nonlocal max_depth
        max_depth = max(max_depth, depth)
        for child in ast.iter_child_nodes(node):
            _walk(child, depth + 1)

    _walk(tree, 0)
    return max_depth


def _cfg_blocks_and_edges(tree):
    """Control-flow shape extraction over the WHOLE tree.

    LA-452: only direct control-statement children of FunctionDef used to
    count -- module-level control flow, nested conditionals and loops,
    exception handlers, async functions and match statements were all
    invisible, so structurally different programs certified as similar.
    Every control-flow node anywhere in the tree now contributes, typed
    by construct.
    """
    blocks = 0
    edges = Counter()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            blocks += 1
            edges["sequential"] += 1
        elif isinstance(node, ast.If):
            blocks += 1
            edges["branch_conditional"] += 1
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            blocks += 1
            edges["branch_loop"] += 1
        elif isinstance(node, ast.While):
            blocks += 1
            edges["branch_loop"] += 1
        elif isinstance(node, ast.Try):
            blocks += 1
            edges["branch_exception"] += len(node.handlers) or 1
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            edges["context"] += 1
        elif isinstance(node, ast.Match) if hasattr(ast, "Match") else False:
            blocks += 1
            edges["branch_match"] += len(getattr(node, "cases", [])) or 1
        if isinstance(node, (ast.Return, ast.Raise)):
            edges["exit"] += 1
        if isinstance(node, ast.Call):
            edges["call"] += 1

    return blocks, edges


def _kl_divergence(p, q, eps=1e-10):
    divergence = 0.0
    all_keys = set(p.keys()) | set(q.keys())
    for k in all_keys:
        pk = p.get(k, 0) + eps
        qk = q.get(k, 0) + eps
        divergence += pk * math.log2(pk / qk)
    return divergence


def _jensen_shannon(p, q, eps=1e-10):
    m = {}
    all_keys = set(p.keys()) | set(q.keys())
    for k in all_keys:
        pk = p.get(k, 0) + eps
        qk = q.get(k, 0) + eps
        m[k] = (pk + qk) / 2.0

    return (_kl_divergence(p, m, eps) + _kl_divergence(q, m, eps)) / 2.0


def _normalize_counter(c: Counter):
    total = sum(c.values())
    if total == 0:
        return {}
    return {k: v / total for k, v in c.items()}


def compute_cfg_similarity(tree_a, tree_b) -> float:
    blocks_a, edges_a = _cfg_blocks_and_edges(tree_a)
    blocks_b, edges_b = _cfg_blocks_and_edges(tree_b)

    norm_a = _normalize_counter(edges_a)
    norm_b = _normalize_counter(edges_b)

    js = _jensen_shannon(norm_a, norm_b)
    similarity = 1.0 - min(1.0, js)

    block_ratio = min(blocks_a, blocks_b) / max(max(blocks_a, blocks_b), 1)
    similarity = similarity * 0.6 + block_ratio * 0.4
    return round(similarity, 4)


def compute_ast_similarity(tree_a, tree_b) -> float:
    types_a = _ast_node_type_distribution(tree_a)
    types_b = _ast_node_type_distribution(tree_b)

    norm_a = _normalize_counter(types_a)
    norm_b = _normalize_counter(types_b)

    js = _jensen_shannon(norm_a, norm_b)
    tree_sim = 1.0 - min(1.0, js)

    depth_a = _ast_depth(tree_a)
    depth_b = _ast_depth(tree_b)
    depth_ratio = min(depth_a, depth_b) / max(max(depth_a, depth_b), 1)

    total_sim = tree_sim * 0.7 + depth_ratio * 0.3
    return round(total_sim, 4)


def compute_bytecode_similarity(path_a: str, path_b: str) -> float:
    """Similarity of the COMPILED bytecode of two Python variants.

    LA-451: this metric opened both paths as raw bytes and n-grammed
    whatever file text it found -- Python SOURCE, not bytecode -- while
    feeding every overall-diversity score under the bytecode meaning.
    The inputs are source variants, so the honest bytecode comparison is:
    compile each source, extract the opcode stream of every code object
    (module plus nested functions), and n-gram THAT.  Sources that fail
    to compile contribute nothing rather than fake bytecode.
    """
    try:
        with open(path_a, encoding="utf-8") as f:
            src_a = f.read()
        with open(path_b, encoding="utf-8") as f:
            src_b = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        # LA-454: returning 0.0 here conflated every operational failure
        # (missing file, permissions, encoding) with the legitimate score
        # for completely dissimilar inputs -- a measurement failure
        # silently became "maximum diversity".  It is not a score; raise.
        raise ValueError(
            f"bytecode similarity cannot be measured: {exc}") from exc

    def opcode_stream(source):
        try:
            code = compile(source, "<variant>", "exec")
        except (SyntaxError, ValueError):
            return b""
        import dis
        stream = bytearray()

        def walk_code(co):
            for ins in dis.get_instructions(co):
                stream.append(ins.opcode)
            for const in co.co_consts:
                if hasattr(const, "co_code"):
                    walk_code(const)

        walk_code(code)
        return bytes(stream)

    data_a = opcode_stream(src_a)
    data_b = opcode_stream(src_b)
    if not data_a or not data_b:
        raise ValueError(
            "bytecode similarity cannot be measured: at least one input "
            "does not compile, so there is no bytecode to compare")

    def ngrams(data, n=4):
        c = Counter()
        for i in range(len(data) - n + 1):
            c[data[i:i + n]] += 1
        return c

    ng_a = ngrams(data_a)
    ng_b = ngrams(data_b)
    norm_a = _normalize_counter(ng_a)
    norm_b = _normalize_counter(ng_b)
    js = _jensen_shannon(norm_a, norm_b)
    return round(1.0 - min(1.0, js), 4)


def compute_ir_similarity(tree_a, tree_b) -> float:
    def count_ssa_features(tree):
        features = Counter()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                features["assign"] += len(node.targets)
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                features["store"] += 1
            if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                features["load"] += 1
            if isinstance(node, ast.BinOp):
                features["binop"] += 1
            if isinstance(node, ast.Call):
                features["call"] += 1
            if isinstance(node, ast.If):
                features["branch"] += 1
            if isinstance(node, (ast.For, ast.While)):
                features["loop"] += 1
            if isinstance(node, ast.FunctionDef):
                features["func"] += 1
        return features

    fa = count_ssa_features(tree_a)
    fb = count_ssa_features(tree_b)

    norm_a = _normalize_counter(fa)
    norm_b = _normalize_counter(fb)

    js = _jensen_shannon(norm_a, norm_b)
    return round(1.0 - min(1.0, js), 4)


def compute_diversity_matrix(variants: list) -> Dict[Tuple[int, int], dict]:
    trees = {}
    for path in variants:
        try:
            trees[path] = _parse(path)
        except SyntaxError:
            trees[path] = None

    matrix = {}
    for i, a in enumerate(variants):
        for j, b in enumerate(variants):
            if i >= j:
                continue
            pair = (i, j)
            # LA-453: pairs involving unparsable or unmeasurable variants
            # used to VANISH from the matrix entirely while num_variants
            # still counted every supplied path -- consumers computed
            # diversity statistics over a silently censored sample.  An
            # invalid pair is now present and explicitly marked, so the
            # consumer must reckon with it.
            if trees[a] is None or trees[b] is None:
                matrix[pair] = {
                    "valid": False,
                    "error": "unparseable variant in pair",
                }
                continue
            try:
                cfg_sim = compute_cfg_similarity(trees[a], trees[b])
                ast_sim = compute_ast_similarity(trees[a], trees[b])
                ir_sim = compute_ir_similarity(trees[a], trees[b])
                bytecode_sim = compute_bytecode_similarity(a, b)
            except ValueError as exc:
                matrix[pair] = {"valid": False, "error": str(exc)}
                continue

            overall_diversity = 1.0 - (
                cfg_sim * 0.30 + ast_sim * 0.25 + ir_sim * 0.25 + bytecode_sim * 0.20
            )

            matrix[pair] = {
                "valid": True,
                "cfg_similarity": cfg_sim,
                "ast_similarity": ast_sim,
                "ir_similarity": ir_sim,
                "bytecode_similarity": bytecode_sim,
                "overall_diversity": round(overall_diversity, 4),
            }
    return matrix


class DiversityMetrics:
    def __init__(self):
        self._cache = {}

    def compare(self, variant_a_path: str, variant_b_path: str) -> dict:
        tree_a = _parse(variant_a_path)
        tree_b = _parse(variant_b_path)

        cfg_sim = compute_cfg_similarity(tree_a, tree_b)
        ast_sim = compute_ast_similarity(tree_a, tree_b)
        ir_sim = compute_ir_similarity(tree_a, tree_b)
        bytecode_sim = compute_bytecode_similarity(variant_a_path, variant_b_path)

        overall_diversity = 1.0 - (
            cfg_sim * 0.30 + ast_sim * 0.25 + ir_sim * 0.25 + bytecode_sim * 0.20
        )

        return {
            "cfg_similarity": cfg_sim,
            "ast_similarity": ast_sim,
            "ir_similarity": ir_sim,
            "bytecode_similarity": bytecode_sim,
            "overall_diversity": round(overall_diversity, 4),
        }

    def fingerprint(self, variant_path: str) -> str:
        tree = _parse(variant_path)

        types = _ast_node_type_distribution(tree)
        blocks, edges = _cfg_blocks_and_edges(tree)
        depth = _ast_depth(tree)

        fingerprint_parts = []
        fingerprint_parts.append(f"blocks:{blocks}")
        for etype, count in sorted(edges.items()):
            fingerprint_parts.append(f"edge_{etype}:{count}")
        for ntype, count in sorted(types.most_common(15)):
            fingerprint_parts.append(f"node_{ntype}:{count}")
        fingerprint_parts.append(f"depth:{depth}")
        # The counts above are a SUMMARY: two structurally different variants can
        # share every one of them, and then they got the same fingerprint. That is
        # what made this test fail once on CI with "2 distinct fingerprints, 3
        # distinct shapes" while passing locally -- the variants differed in
        # arrangement, not in any counted total.
        #
        # The normalised AST dump makes the fingerprint faithful: equal
        # fingerprints now mean equal shapes, which is what the API is used for.
        fingerprint_parts.append(
            "ast:" + hashlib.sha256(
                _normalised_ast_dump(tree).encode()).hexdigest())

        raw = "|".join(fingerprint_parts)
        h = hashlib.sha256(raw.encode()).hexdigest()
        return h

    def compare_all(self, variants: list) -> dict:
        matrix = compute_diversity_matrix(variants)
        valid = [v for v in matrix.values() if v.get("valid")]
        invalid = [v for v in matrix.values() if not v.get("valid")]
        diversities = [v["overall_diversity"] for v in valid]
        return {
            "num_variants": len(variants),
            "num_pairs": len(matrix),
            # LA-453: the diversity statistics are explicitly scoped to
            # the pairs that could be measured, and the censorship is
            # visible in the summary rather than silent.
            "num_valid_pairs": len(valid),
            "num_invalid_pairs": len(invalid),
            "min_diversity": round(min(diversities), 4) if diversities else None,
            "max_diversity": round(max(diversities), 4) if diversities else None,
            "mean_diversity": round(sum(diversities) / len(diversities), 4) if diversities else None,
            "matrix": {f"({i},{j})": v for (i, j), v in matrix.items()},
        }

    def generate_report(self, variants: list, output_path: str):
        report = self.compare_all(variants)

        fingerprints = {}
        for path in variants:
            fprint = self.fingerprint(path)
            fprint_short = fprint[:12]
            fingerprints[os.path.basename(path)] = {
                "fingerprint": fprint,
                "fingerprint_short": fprint_short,
            }
        report["fingerprints"] = fingerprints

        unique_fps = set(v["fingerprint"] for v in fingerprints.values())
        report["unique_fingerprints"] = len(unique_fps)
        report["all_unique"] = len(unique_fps) == len(variants)

        with open(output_path, "w") as f:
            json.dump(report, f, indent=2)
        return report
