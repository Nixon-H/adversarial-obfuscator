"""Item 69: Payload dispersal execution model.

Spread payload execution across multiple disjoint contexts that must be
combined to reconstruct the original behavior.  A payload function is split
into disjoint slices, each executed independently, with reconstructed state
at merge points.
"""

import ast
import os
import random
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


@dataclass
class Slice:
    index: int
    source: str
    input_vars: List[str] = field(default_factory=list)
    output_vars: List[str] = field(default_factory=list)
    entry_condition: str = ""


@dataclass
class MergePoint:
    slice_indices: List[int]
    output_map: Dict[str, str]


class PayloadDisperser:
    """Splits a payload function into disjoint slices, each executed
    independently.  State is reconstructed at merge points by combining
    outputs from multiple slices."""

    def __init__(self, seed: Optional[int] = None):
        # LA-708: seed=0 is a real seed, not a request for randomness.
        # The seed deterministically controls slice boundary variability;
        # it is a reproducibility partition seed, not cryptographic key
        # material or an entropy source for secrets.
        if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
            raise TypeError("dispersal seed must be an integer or None")
        self.seed = seed if seed is not None else int.from_bytes(os.urandom(4), "big")
        self.slices: List[Slice] = []
        self.merge_points: List[MergePoint] = []

    def _parse_function(self, source: str) -> ast.FunctionDef:
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                return node
        raise ValueError("No function definition found in source")

    def _extract_var_names(self, node: ast.AST) -> List[str]:
        vars_found: List[str] = []
        nodes = node if isinstance(node, list) else [node]
        for nd in nodes:
            for n in ast.walk(nd):
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
                    if n.id not in vars_found:
                        vars_found.append(n.id)
                if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
                    if n.id not in vars_found:
                        vars_found.append(n.id)
        return vars_found

    def _dataflow_vars(self, stmts) -> tuple:
        """LA-705: correct input/output analysis for a statement group.

        inputs  -- names READ before any write within the group (state the
                   slice must RECEIVE from upstream slices)
        outputs -- names WRITTEN anywhere in the group (state the slice
                   must PRODUCE for downstream slices)
        The pre-fix took only the first/last statement's variables, so
        cross-slice dependencies were invisible and reconstruction was
        unsound.
        """
        import builtins as _builtins
        builtin_names = set(dir(_builtins))
        written: set = set()
        inputs: List[str] = []
        outputs: List[str] = []
        params = set()
        for stmt in stmts:
            # names read by this statement that were never written inside
            # the group are true external inputs
            reads = []
            writes = []
            for n in ast.walk(stmt):
                if isinstance(n, ast.Name):
                    if isinstance(n.ctx, ast.Load):
                        reads.append(n.id)
                    elif isinstance(n.ctx, (ast.Store, ast.Del)):
                        writes.append(n.id)
                # LA-705: for/with/comprehension targets bind names
                # within the statement -- loop variables must not count
                # as external inputs.
                elif isinstance(n, (ast.For, ast.AsyncFor)):
                    for t in ast.walk(n.target):
                        if isinstance(t, ast.Name):
                            writes.append(t.id)
                elif isinstance(n, ast.comprehension):
                    for t in ast.walk(n.target):
                        if isinstance(t, ast.Name):
                            writes.append(t.id)
                elif isinstance(n, (ast.With, ast.AsyncWith)):
                    for item in n.items:
                        if item.optional_vars is not None:
                            for t in ast.walk(item.optional_vars):
                                if isinstance(t, ast.Name):
                                    writes.append(t.id)
                elif isinstance(n, ast.ExceptHandler) and n.name:
                    writes.append(n.name)
            # names bound INSIDE this statement (loop targets, with-as,
            # comprehension vars, except names) satisfy their own reads
            local_writes = set(writes)
            for r in reads:
                if (r not in written and r not in local_writes
                        and r not in inputs and r not in params
                        and r not in builtin_names):
                    inputs.append(r)
            for w in writes:
                written.add(w)
                if w not in outputs:
                    outputs.append(w)
        return inputs, outputs

    def disperse(self, source: str, num_slices: int = 3) -> List[Slice]:
        """Split a payload function's body into disjoint slices."""
        func = self._parse_function(source)
        body_stmts = func.body
        if len(body_stmts) < num_slices:
            num_slices = max(1, len(body_stmts))
        # LA-708: choose ordered, non-empty partition boundaries from the
        # dispersal seed.  Statement order itself is never permuted -- that
        # would change program semantics -- but the seed now genuinely
        # controls reproducible slice-shape variability.  A fresh Random
        # per disperse call means the same seed+input shape reproduces the
        # same partition rather than depending on prior calls.
        rng = random.Random(self.seed)
        if num_slices <= 1 or len(body_stmts) <= 1:
            cut_points: List[int] = []
        else:
            cut_points = sorted(rng.sample(
                range(1, len(body_stmts)), num_slices - 1))
        boundaries = [0] + cut_points + [len(body_stmts)]
        self.slices = []
        all_vars: List[str] = []
        for n in ast.walk(func):
            if isinstance(n, ast.Name):
                if n.id not in all_vars:
                    all_vars.append(n.id)
        for i in range(num_slices):
            start = boundaries[i]
            end = boundaries[i + 1]
            stmts = body_stmts[start:end]
            # LA-705: bare unwrapped statements are not executable
            # contexts -- the pre-fix emitted raw statement sequences as
            # 'slices' with first/last-statement-only dependency analysis,
            # so execution order and cross-slice state flow were both
            # broken.  Each slice is now a proper function receiving its
            # upstream inputs and returning its outputs; inputs/outputs
            # come from real dataflow analysis of the whole group.
            # LA-705: original 'return expr' statements are incompatible
            # with executable slice wrappers -- the slice itself is a
            # function, so an inner return would exit the slice with the
            # raw value instead of the outputs dict.  Rewrite them into
            # ordinary bindings; the chain consumer treats
            # '_slice_return' as the function result.
            stmts = list(stmts)
            for si, st in enumerate(stmts):
                if isinstance(st, ast.Return):
                    val = st.value or ast.Constant(value=None)
                    stmts[si] = ast.Assign(
                        targets=[ast.Name(id="_slice_return", ctx=ast.Store())],
                        value=val)
                    ast.fix_missing_locations(stmts[si])
            vars_in, vars_out = self._dataflow_vars(stmts) if stmts else ([], [])
            # function parameters are part of the threaded state: slices
            # read them like any other upstream binding, so they must be
            # unpacked from state at slice entry (LA-705).

            body_src = ast.unparse(stmts) if stmts else "pass"
            indented = "\n".join(
                "    " + line if line.strip() else line
                for line in body_src.split("\n"))
            # inputs are read out of the state dict at slice entry
            unpack = "\n".join(
                f'    {v} = state["{v}"]' for v in vars_in)
            slice_src = (
                f"def slice_{i}(state):\n"
                f"{unpack + chr(10) if unpack else ''}"
                f"{indented}\n"
                f"    return {{{', '.join(chr(34) + v + chr(34) + ': ' + v for v in vars_out)}}}"
                if vars_out else
                f"def slice_{i}(state):\n"
                f"{unpack + chr(10) if unpack else ''}"
                f"{indented}\n"
                f"    return {{}}"
            )
            sl = Slice(
                index=i,
                source=slice_src,
                input_vars=vars_in,
                output_vars=vars_out,
            )
            self.slices.append(sl)
        return self.slices

    def create_merge_points(self) -> List[MergePoint]:
        """Create merge points that reconstruct state from slice outputs."""
        self.merge_points = []
        if len(self.slices) < 2:
            return self.merge_points
        # LA-707: the pre-fix paired only (0,1), (2,3), ... so the
        # dependency edges 1->2, 3->4, ... were never modeled -- a
        # sequential chain of slices cannot be reconstructed from
        # disjoint pairings.  Merge points now chain every adjacent pair.
        for i in range(len(self.slices) - 1):
            pair = [self.slices[i], self.slices[i + 1]]
            output_map: Dict[str, str] = {}
            for s in pair:
                for v in s.output_vars:
                    if v not in output_map:
                        output_map[v] = f"merged_{v}_{i}"
            mp = MergePoint(
                slice_indices=[s.index for s in pair],
                output_map=output_map,
            )
            self.merge_points.append(mp)
        return self.merge_points

    def reconstruct(self, slice_results: Dict[int, Dict[str, Any]],
                    merge_strategy: Callable = None) -> Dict[str, Any]:
        """Reconstruct final state from independent slice execution results."""
        if merge_strategy is None:
            merge_strategy = self._default_merge
        return merge_strategy(slice_results)

    def _default_merge(self, slice_results: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
        """Reconstruct final state, detecting rather than hiding conflicts.

        LA-707: the pre-fix overwrote keys in numeric slice order with no
        disjointness validation -- a variable produced differently by two
        slices silently resolved to whichever slice ran later numerically,
        with no evidence the merged state equals normal execution.
        Conflicting writes now fail closed; agreement is the only silent
        merge.  Slice-order overwrite remains the documented resolution
        for keys only one slice produces.
        """
        merged: Dict[str, Any] = {}
        provenance: Dict[str, int] = {}
        conflicts = []
        for idx in sorted(slice_results.keys()):
            result = slice_results[idx]
            for k, v in result.items():
                if k in merged and merged[k] != v:
                    conflicts.append({
                        "key": k,
                        "slice_a": provenance[k],
                        "slice_b": idx,
                        "value_a": repr(merged[k])[:60],
                        "value_b": repr(v)[:60],
                    })
                else:
                    merged[k] = v
                    provenance[k] = idx
        if conflicts:
            raise ValueError(
                "dispersal merge conflict: %d key(s) produced differently "
                "by multiple slices -- merged state cannot equal normal "
                "execution: %s" % (len(conflicts), conflicts[:3]))
        return merged

    def get_dispersal_summary(self) -> dict:
        return {
            "seed": self.seed,
            "seed_semantics": "deterministic_statement_partition_boundaries_not_cryptographic_randomness",
            "num_slices": len(self.slices),
            "num_merge_points": len(self.merge_points),
            "slices": [
                {"index": s.index, "source_len": len(s.source),
                 "input_vars": s.input_vars, "output_vars": s.output_vars}
                for s in self.slices
            ],
            "merge_points": [
                {"indices": mp.slice_indices, "outputs": list(mp.output_map.keys())}
                for mp in self.merge_points
            ],
        }
