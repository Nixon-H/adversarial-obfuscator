"""Structural-signature attack (Experiment v2.0, T_CFG_hash).

Level: Python BYTECODE CFG. Source is compiled with builtin compile()
(never executed); basic blocks split at jump targets/sources; node
labels are opname-only tuples (names/consts/args normalized away, so
renaming is invisible by construction). Cython/binaries are never
involved: no C-boilerplate mass confound (v1.0 Ghidra lesson).

Profile per function: out-degree multiset + edge multiset
((src_block, dst_block)) + block multiset + cyclomatic count.
Primary S: multiset-Jaccard over OUT-DEGREES (pure topology:
content-free, so rep/MBA tuple-rewrites that only change intra-block
opcodes cannot move it; flattening/junk that add blocks and branches
do). Secondary: content edge-Jaccard. Tertiary: block-hash Jaccard.

Gate history (disclosed): the first primary (content-labeled edges)
failed the H2->H2 gate at 0.767 -- rep tuple-rewrites change block
contents, which relabels edges even when topology is identical. The
gate worked as designed (rejected a confounded instrument before any
cross-arm number was measured); primary switched to topology-only,
re-gated, then cross-arm measured.

Alignment across builds: (argcount, occurrence-index) among module-level
functions, excluding the _demo entry point (name-stable: entry contract).
Module order is preserved by the pipeline (reorder repair); alignment
coverage is reported per cell, unaligned functions omitted.

S(B_j | P_i): mean edge-Jaccard over aligned pairs. Symmetric in (i,j)
by construction (documented, not hidden); directionality lives in the
arm-pair cells (H2->H0 vs H0->H0), not in the measure.
"""
import dis
import importlib.util
import platform
import sys
from collections import Counter

_UNCOND_JUMPS = {
    "JUMP_FORWARD", "JUMP_ABSOLUTE", "JUMP_BACKWARD",
    "JUMP_BACKWARD_NO_INTERRUPT", "RETURN_VALUE", "RETURN_CONST",
    "RAISE_VARARGS", "RERAISE", "RETURN_GENERATOR",
}
_HAS_TARGET = set(dis.hasjabs) | set(dis.hasjrel)


# LA-946: bytecode is an interpreter-versioned representation, not a
# portable CFG format.  Profiles carry the exact environment and use a
# small explicit canonicalization layer for known representation-only
# opcode differences.  Canonicalization is deliberately conservative: it
# does not pretend cross-version equivalence where control-flow semantics
# changed, so cross-environment comparison is invalid unless the recorded
# compatibility keys match.
BYTECODE_PROFILE_FORMAT = "cpython-bytecode-cfg-canonical-v1"
_CANONICAL_OPCODE_MAP = {
    # CPython 3.14 small-int inline literals are constant loads in the
    # semantic model used here (values are already normalized away).
    "LOAD_SMALL_INT": "LOAD_CONST",
    # Representation-only fast forms of the same semantic operations at
    # the content-free granularity of this instrument.
    "RETURN_CONST": "RETURN_VALUE",
    "LOAD_FAST_AND_CLEAR": "LOAD_FAST",
    "STORE_FAST_MAYBE_NULL": "STORE_FAST",
    "LOAD_SUPER_ATTR": "LOAD_ATTR",
}


def canonical_opname(opname):
    """Canonical semantic opcode label for the CFG profile."""
    return _CANONICAL_OPCODE_MAP.get(opname, opname)


def interpreter_metadata():
    """Compatibility metadata required before a profile comparison is valid."""
    return {
        "profile_format": BYTECODE_PROFILE_FORMAT,
        "implementation": platform.python_implementation(),
        "python_version": sys.version.split()[0],
        "python_version_major_minor": list(sys.version_info[:2]),
        "bytecode_magic_hex": importlib.util.MAGIC_NUMBER.hex(),
        "compile_optimize": 0,
        "canonical_opcode_map_version": "v1-conservative",
        "valid_comparison_scope": (
            "same Python implementation, major.minor version, bytecode magic, "
            "optimization level, and profile format"),
        "residual_uncertainty": (
            "canonicalization covers only explicitly mapped representation-"
            "level opcode differences; cross-version semantic/compiler changes "
            "are invalid evidence, not portable measurements"),
    }


def profiles_compatible(ext_a, ext_b):
    """True only when two profiles share the recorded bytecode environment."""
    ma = (ext_a or {}).get("environment") or {}
    mb = (ext_b or {}).get("environment") or {}
    keys = ("profile_format", "implementation", "python_version_major_minor",
            "bytecode_magic_hex", "compile_optimize",
            "canonical_opcode_map_version")
    return all(ma.get(k) == mb.get(k) for k in keys)


def _code_objects(source):
    """Module-level function code objects in definition order.

    Returns list of (key, code) with key = (argcount, occurrence-index
    among same-argcount functions), entry point (_demo shape: called
    under `if __name__`) excluded by name `_demo` or by trailing
    position? _demo keeps its name (entry contract) in all builds.
    """
    # optimize=0 removes host PYTHONOPTIMIZE variability; interpreter
    # version/magic are still recorded and compatibility-gated (LA-946).
    top = compile(source, "<nxk>", "exec", optimize=0)
    out = []
    counts = {}
    for const in top.co_consts:
        if not hasattr(const, "co_name"):
            continue
        if const.co_name == "_demo" or const.co_name.startswith("<"):
            continue
        key = (const.co_argcount, counts.get(const.co_argcount, 0))
        counts[const.co_argcount] = counts.get(const.co_argcount, 0) + 1
        out.append((key, const))
    return out


def _blocks(code):
    """Split instructions into basic blocks. Returns (blocks, edges).

    blocks: list of opname tuples. edges: list of (src_idx, dst_idx).
    """
    insns = list(dis.get_instructions(code))
    if not insns:
        return [], []
    off2idx = {ins.offset: n for n, ins in enumerate(insns)}
    leaders = {0}
    for n, ins in enumerate(insns):
        if ins.opcode in _HAS_TARGET and ins.argval in off2idx:
            leaders.add(off2idx[ins.argval])
            if n + 1 < len(insns):
                leaders.add(n + 1)
    bounds = sorted(leaders)
    starts = {b: i for i, b in enumerate(bounds)}
    blocks, bens = [], []
    for i, b in enumerate(bounds):
        e = bounds[i + 1] if i + 1 < len(bounds) else len(insns)
        blocks.append(tuple(canonical_opname(ins.opname) for ins in insns[b:e]))
        bens.append((insns[b].offset, insns[e - 1]))
    edges = []
    for i, (start_off, last) in enumerate(bens):
        nxt = bounds[i + 1] if i + 1 < len(bounds) else None
        if last.opcode in _HAS_TARGET and last.argval in off2idx:
            tgt = starts[off2idx[last.argval]]
            if last.opname in _UNCOND_JUMPS:
                edges.append((i, tgt))
            else:
                edges.append((i, tgt))
                if nxt is not None:
                    edges.append((i, i + 1))
        elif last.opname in _UNCOND_JUMPS:
            pass  # return/raise: no outgoing edge
        elif nxt is not None:
            edges.append((i, i + 1))
    # LA-943: the pre-fix inferred edges only from jump instructions and
    # fallthrough -- Python exception tables (try/except/finally/with
    # cleanup) were never modeled, so the CFG omitted real control-flow
    # edges exactly where obfuscation uses exception flow heavily.
    # Every block overlapping a protected range now gains an edge to
    # the range's handler block, per the bytecode exception table.
    try:
        entries = dis.Bytecode(code).exception_entries
    except Exception:
        entries = []
    for ent in entries:
        if ent.target not in off2idx:
            continue
        handler_block = starts.get(off2idx[ent.target])
        if handler_block is None:
            # handler target is mid-block: treat the containing block as
            # the handler (conservative over-approximation)
            tgt_off = ent.target
            containing = None
            for bi, b in enumerate(bounds):
                e = bounds[bi + 1] if bi + 1 < len(bounds) else len(insns)
                offs = [insns[x].offset for x in range(b, min(e, len(insns)))]
                if offs and offs[0] <= tgt_off <= offs[-1]:
                    containing = bi
                    break
            handler_block = containing
        if handler_block is None:
            continue
        for bi, (start_off, last) in enumerate(bens):
            # block instruction offset range
            e_idx = bounds[bi + 1] if bi + 1 < len(bounds) else len(insns)
            b_idx = bounds[bi]
            offs = [insns[x].offset for x in range(b_idx, min(e_idx, len(insns)))]
            if not offs:
                continue
            # overlap with protected range [ent.start, ent.end] (offsets)
            if any(ent.start <= o <= ent.end for o in offs) or \
               (offs[0] <= ent.start <= offs[-1]):
                edge = (bi, handler_block)
                if edge not in edges and bi != handler_block:
                    edges.append(edge)
    return blocks, edges


def _jaccard(a, b):
    if not a and not b:
        return 1.0
    if not a or not b:
        return 0.0
    inter = sum((a & b).values())
    union = sum((a | b).values())
    return inter / union if union else 1.0


def profile(source):
    """Extract per-function CFG profiles.

    Returns {"ok": True, "functions": {key: {...}}} or not-ok.
    """
    try:
        items = _code_objects(source)
    except SyntaxError as e:
        return {"ok": False, "reason": "uncompilable: %s" % e}
    funcs = {}
    for key, code in items:
        try:
            blocks, edges = _blocks(code)
        except Exception as e:
            return {"ok": False, "reason": "cfg-split: %s" % e}
        ekeys = [((blocks[s], blocks[d])) for s, d in edges]
        outdeg = Counter()
        for i in range(len(blocks)):
            outdeg[sum(1 for (a, b) in edges if a == i)] += 1
        funcs[key] = {
            "edges": Counter(ekeys),
            "blocks": Counter(blocks),
            "outdeg": outdeg,
            "n_blocks": len(blocks),
            "n_insns": sum(len(b) for b in blocks),
        }
    if not funcs:
        return {"ok": False, "reason": "no-functions"}
    return {"ok": True, "functions": funcs,
            "environment": interpreter_metadata()}


def pair_score(f_i, f_j):
    """(topo_Jaccard, edge_Jaccard, block_Jaccard) between profiles."""
    return (_jaccard(f_i["outdeg"], f_j["outdeg"]),
            _jaccard(f_i["edges"], f_j["edges"]),
            _jaccard(f_i["blocks"], f_j["blocks"]))


def decode_score(target_source, ext_i):
    """S(B_j | P_i): coverage-weighted mean edge-Jaccard over target functions.

    LA-944: the pre-fix primary score was multiset Jaccard of block
    OUT-DEGREES -- it discarded edge connectivity, block order, and
    instruction content, so unrelated graphs collided.  The primary
    score (position 0) is now edge-Jaccard, whose keys are (source
    block opnames, target block opnames) pairs -- connectivity- and
    content-aware.  Block-content Jaccard is position 1; the coarse
    out-degree topology score survives only as a supplementary
    diagnostic at position 2.

    LA-945: the pre-fix mean covered ONLY aligned functions -- arity-
    or order-altering transformations silently dropped functions and
    the mean over the surviving subset was survivor-biased.  Means are
    now coverage-weighted: every target function missing from the
    extraction contributes 0.0, so omitted coverage penalises the
    score instead of vanishing.  (n_aligned, n_total) are still
    returned so callers can inspect alignment directly.

    Returns (S_edge, S_block, S_topo_diag, n_aligned, n_total) or
    (None, None, None, 0, n) when nothing aligns (caller excludes).
    """
    ext_j = profile(target_source)
    if not ext_j["ok"]:
        return None, None, None, 0, 0
    if not profiles_compatible(ext_i, ext_j):
        # LA-946 fail-closed portability boundary: unlike-profile bytecode
        # environments are unmeasured evidence, never comparable scores.
        return None, None, None, 0, 0
    n_total = len(ext_j["functions"])
    st, se, sb, n = 0.0, 0.0, 0.0, 0
    for key, fj in ext_j["functions"].items():
        fi = ext_i["functions"].get(key)
        if fi is None:
            continue  # missing function contributes 0.0 via n_total divisor
        t, e, b = pair_score(fi, fj)
        st += t
        se += e
        sb += b
        n += 1
    if n == 0:
        return None, None, None, 0, n_total
    return se / n_total, sb / n_total, st / n_total, n, n_total


def self_score(source):
    """S(B_j | P_j): always 1.0 for deterministic compile (sanity).

    Position 0 is the coverage-weighted edge-Jaccard primary score.

    The informative gate for this arm is same-arm cross-seed
    (H2->H2) >= 0.80, measured in the experiment, not here.
    """
    ext = profile(source)
    if not ext["ok"]:
        return None, None, None, 0, 0, ext["reason"]
    s = decode_score(source, ext)
    return s[0], s[1], s[2], s[3], s[4], "ok"
