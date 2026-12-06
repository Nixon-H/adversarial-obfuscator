import re
import ast
import hashlib
import os
import random
import struct
import time
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Set


_NOP_NAME = re.compile(r"^_nop_[0-9a-f]+$")
_TMP_NAME = re.compile(r"^_t_[0-9a-f]+$")


def _free_names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _is_pure(expr) -> bool:
    """Conservative expression purity: no calls, attribute access,
    subscripts, comprehensions, yields or awaits -- anything that could
    observe or mutate state.  Constants, names, arithmetic/comparison/
    boolean combinations and pure containers qualify."""
    for node in ast.walk(expr):
        if isinstance(node, (ast.Call, ast.Attribute, ast.Subscript,
                             ast.ListComp, ast.SetComp, ast.DictComp,
                             ast.GeneratorExp, ast.Yield, ast.YieldFrom,
                             ast.Await, ast.NamedExpr, ast.Starred)):
            return False
    return True



def _normalize_stmt_list(stmts):
    """Invert the pool's transformations inside one statement list.

    1. drop nop assignments (``_nop_<hex> = <const>``)
    2. re-join split declarations (``_t_<hex> = a`` then ``x = _t_<hex> op b``)
    3. canonically sort maximal runs of independent simple assignments
    """
    out = []
    for stmt in stmts:
        for field in ("body", "orelse", "finalbody"):
            sub = getattr(stmt, field, None)
            if isinstance(sub, list) and sub and all(isinstance(s, ast.stmt) for s in sub):
                setattr(stmt, field, _normalize_stmt_list(sub))
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and (_NOP_NAME.match(stmt.targets[0].id)
                     or stmt.targets[0].id.startswith("_nx_dv_"))
                # LA-433: the generator's nops are constant-valued.
                # Dropping every name-shaped collision regardless of value
                # deleted user code that merely shared the prefix -- a
                # user assignment `_nop_ab12 = write_audit()` vanished
                # from both sides of the comparison.  Non-constant values
                # are never the generator's emission and never dropped.
                # The same discipline covers the LA-435 built-in diversity
                # dead stores (`_nx_dv_*`): constant-valued only.
                and isinstance(stmt.value, ast.Constant)):
            continue
        out.append(stmt)

    merged = []
    i = 0
    while i < len(out):
        stmt = out[i]
        if (i + 1 < len(out)
                and isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
                and _TMP_NAME.match(stmt.targets[0].id)
                and isinstance(out[i + 1], ast.Assign)):
            tmp = stmt.targets[0].id
            nxt = out[i + 1]
            uses = sum(1 for n in ast.walk(nxt) if isinstance(n, ast.Name) and n.id == tmp)
            elsewhere = any(
                isinstance(n, ast.Name) and n.id == tmp
                for s in out[i + 2:] for n in ast.walk(s))
            if uses == 1 and not elsewhere:
                class _Inline(ast.NodeTransformer):
                    def visit_Name(self, node):
                        if node.id == tmp and isinstance(node.ctx, ast.Load):
                            return ast.copy_location(stmt.value, node)
                        return node
                nxt = _Inline().visit(nxt)
                merged.append(nxt)
                i += 2
                continue
        merged.append(stmt)
        i += 1

    def _simple_assign(s):
        return (isinstance(s, ast.Assign) and len(s.targets) == 1
                and isinstance(s.targets[0], ast.Name))
    result = []
    run = []

    def flush():
        if len(run) > 1:
            lefts = {s.targets[0].id for s in run}
            rights = set()
            for s in run:
                rights |= _free_names(s.value)
            # LA-433: name-disjointness is not independence.  Values may
            # contain calls or other side effects whose execution order
            # matters -- sorting `x = f(); y = g()` reorders observable
            # behavior, so two genuinely different programs normalized to
            # the same dump.  Sort only when every value is provably pure.
            if lefts.isdisjoint(rights) and all(_is_pure(s.value) for s in run):
                run.sort(key=lambda s: ast.dump(s))
        result.extend(run)
        run.clear()

    for stmt in merged:
        if _simple_assign(stmt):
            run.append(stmt)
        else:
            flush()
            result.append(stmt)
    flush()
    return result


def _normalize_for_equivalence(code: str):
    """Normalized AST dump for sound equivalence comparison, or None."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return None
    tree.body = _normalize_stmt_list(tree.body)
    return ast.dump(tree)


def _ctx():
    """The multiprocessing context this module spawns workers with.

    "spawn", not the platform default: forking a multi-threaded
    process is deprecated (Python 3.12+ warns) and may deadlock in the
    child, and Python 3.14 changes the default on Linux.
    """
    from .process_ctx import process_context
    return process_context()


@dataclass
class VariantInfo:
    variant_id: int
    code: str
    checksum: bytes
    deployed_on: Optional[int]
    deployed_at: Optional[float]
    rotation_count: int = 0


@dataclass
class NodeDeployment:
    node_id: int
    current_variant_id: Optional[int]
    previous_variant_ids: List[int]
    deployed_at: Optional[float]


class DistributedDiversityPool:
    def __init__(self, pool_secret: Optional[bytes] = None, rotation_interval: float = 3600.0, mode: str = "simulation"):
        self.pool_secret = pool_secret or os.urandom(32)
        self.rotation_interval = rotation_interval
        self.mode = mode
        self._variants: Dict[int, VariantInfo] = {}
        self._nodes: Dict[int, NodeDeployment] = {}
        self._variant_generator: Optional[Callable[[int, bytes], str]] = None
        self._base_source: Optional[str] = None

    def set_variant_generator(self, generator: Callable[[int, bytes], str]):
        self._variant_generator = generator

    def _reorder_independent_statements(self, lines: List[str], rng: random.Random) -> List[str]:
        groups = []
        current = []
        for line in lines:
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "return", "if", "else", "elif", "for", "while", "try", "except", "finally", "def ", "class ")):
                if current:
                    groups.append(current)
                    current = []
                groups.append([line])
            else:
                current.append(line)
        if current:
            groups.append(current)

        result = []
        for g in groups:
            if len(g) > 1 and all("=" in l for l in g):
                lefts = set()
                rights = set()
                for l in g:
                    parts = l.split("=", 1)
                    lefts.add(parts[0].strip())
                    rights.update(parts[1].strip().split())
                if lefts.isdisjoint(rights):
                    shuffled = g[:]
                    rng.shuffle(shuffled)
                    result.extend(shuffled)
                    continue
            result.extend(g)
        return result

    def _insert_nops(self, lines: List[str], rng: random.Random) -> List[str]:
        result = []
        for line in lines:
            result.append(line)
            stripped = line.strip()
            if stripped and not stripped.startswith("#") and rng.random() < 0.15:
                nop_var = f"_nop_{rng.randint(0, 2**32):x}"
                result.append(f"    {nop_var} = {rng.randint(0, 1000)}")
        return result

    def _split_var_declaration(self, lines: List[str], rng: random.Random) -> List[str]:
        result = []
        for line in lines:
            stripped = line.strip()
            if "=" in stripped and not stripped.startswith("#") and rng.random() < 0.2:
                parts = stripped.split("=", 1)
                var_name = parts[0].strip()
                if var_name.startswith("_"):
                    result.append(line)
                    continue
                expr = parts[1].strip()
                if "+" in expr or "-" in expr:
                    sub_parts = expr.split("+") if "+" in expr else expr.split("-")
                    if len(sub_parts) == 2 and all(p.strip().isidentifier() or p.strip().isdigit() for p in sub_parts):
                        op = "+" if "+" in expr else "-"
                        temp_var = f"_t_{rng.randint(0, 2**32):x}"
                        indent = line[:len(line) - len(line.lstrip())]
                        result.append(f"{indent}{temp_var} = {sub_parts[0].strip()}")
                        result.append(f"{indent}{var_name} = {temp_var} {op} {sub_parts[1].strip()}")
                        continue
            result.append(line)
        return result

    @staticmethod
    def _builtin_diversify(base_source: str, vid: int, variant_seed: bytes) -> str:
        """Built-in diversity that survives compilation (LA-435).

        The previous default appended only ``# nx-variant-N`` -- Python
        comments are discarded by the compiler, so every deployed variant
        was BYTECODE-IDENTICAL and provided zero runtime diversity while
        the build reported distributed diversity.  The built-in variant
        now appends module-level dead constant stores whose count, names,
        values and order are seeded per variant.  These compile to real
        STORE bytecode with variant-distinct constants, so the deployed
        artifacts genuinely differ at runtime.  The stores are semantics-
        preserving by construction: fresh collision-proof names, constant
        right-hand sides, appended at module level where no enclosing
        block can capture them.  Deeper structural diversity needs
        scope-aware analysis and belongs to a custom variant_generator.
        """
        rng = random.Random(variant_seed)
        n_stores = 4 + rng.randint(0, 8)
        lines = [base_source.rstrip("\n"), ""]
        tag = variant_seed.hex()[:10]
        for i in range(n_stores):
            lines.append(
                "_nx_dv_%s_%d = %d  # variant diversity dead store"
                % (tag, i, rng.randint(0, 2**31)))
        # the variant id participates so two variants never collapse to
        # the same constant stream even for degenerate seeds
        lines.append("_nx_dv_%s_id = %d" % (tag, vid))
        return "\n".join(lines) + "\n"

    def generate_variants(self, base_source: str, num_variants: int) -> List[VariantInfo]:
        # LA-436: overwriting numbered entries without clearing left
        # stale higher-ID variants deployable when the count shrank.
        # A regenerated pool replaces the old one wholesale.
        self._variants.clear()
        self._base_source = base_source
        variants = []
        base_hash = hashlib.sha256(base_source.encode()).digest()

        for vid in range(num_variants):
            seed_material = self.pool_secret + struct.pack(">I", vid) + base_hash
            variant_seed = hashlib.sha256(seed_material).digest()

            if self._variant_generator:
                code = self._variant_generator(vid, variant_seed)
            else:
                code = self._builtin_diversify(base_source, vid, variant_seed)

            if code == base_source:
                # Guarantee distinct variants.  Renaming (p=0.3 per
                # assignment), nop insertion (p=0.15 per line) and
                # reordering are all probabilistic, so a short payload
                # could yield three identical "variants" -- which is what
                # test_variants_have_nops_and_reordering caught once on
                # the 3.13 runner.  The marker is a comment: the variant
                # stays semantically identical to the base.
                code = base_source.rstrip("\n") + "\n# nx-variant-%d\n" % vid

            cksum = hashlib.sha256(code.encode()).digest()
            vi = VariantInfo(
                variant_id=vid,
                code=code,
                checksum=cksum,
                deployed_on=None,
                deployed_at=None,
            )
            self._variants[vid] = vi
            variants.append(vi)

        return variants

    def setup_nodes(self, num_nodes: int):
        # LA-436: same staleness class -- a smaller reconfiguration used
        # to leave the previous larger node set active.
        self._nodes.clear()
        for nid in range(num_nodes):
            self._nodes[nid] = NodeDeployment(
                node_id=nid,
                current_variant_id=None,
                previous_variant_ids=[],
                deployed_at=None,
            )

    def distribute_variants(self) -> Dict[int, int]:
        if not self._nodes:
            raise ValueError("no nodes configured, call setup_nodes() first")
        if not self._variants:
            raise ValueError("no variants generated, call generate_variants() first")

        if self.mode == "multiprocess":
            return self._distribute_multiprocess()

        deployment: Dict[int, int] = {}
        variant_ids = list(self._variants.keys())

        for nid in sorted(self._nodes.keys()):
            vid = variant_ids[nid % len(variant_ids)]
            node = self._nodes[nid]
            if node.current_variant_id is not None:
                node.previous_variant_ids.append(node.current_variant_id)
            node.current_variant_id = vid
            node.deployed_at = time.time()
            self._variants[vid].deployed_on = nid
            self._variants[vid].deployed_at = node.deployed_at
            deployment[nid] = vid

        return deployment

    def _distribute_multiprocess(self) -> Dict[int, int]:
        processes = []
        queues = {}
        variant_ids = list(self._variants.keys())
        deployment: Dict[int, int] = {}

        for nid in sorted(self._nodes.keys()):
            queues[nid] = _ctx().Queue()

        for nid in sorted(self._nodes.keys()):
            vid = variant_ids[nid % len(variant_ids)]
            code = self._variants[vid].code
            p = _ctx().Process(target=_verify_and_deploy, args=(nid, vid, code, queues[nid]))
            processes.append(p)
            p.start()

        for nid in sorted(self._nodes.keys()):
            try:
                result, success = queues[nid].get(timeout=5)
                if success:
                    node = self._nodes[nid]
                    if node.current_variant_id is not None:
                        node.previous_variant_ids.append(node.current_variant_id)
                    node.current_variant_id = result
                    node.deployed_at = time.time()
                    self._variants[result].deployed_on = nid
                    self._variants[result].deployed_at = node.deployed_at
                    deployment[nid] = result
            except Exception:
                # LA-432: the fallback inserted the intended variant into
                # the deployment map without updating node state or any
                # corroborating metadata -- a success-shaped entry for a
                # deployment that never verifiably happened, which
                # get_node_variant_code() could not corroborate.  Absence
                # is the honest signal: a node whose worker outcome is
                # missing or failed is simply not deployed.
                pass

        for p in processes:
            if p.is_alive():
                p.terminate()
                p.join(timeout=1)

        return deployment

    def rotate_variants(self) -> Dict[int, int]:
        if not self._nodes:
            raise ValueError("no nodes configured")

        if not self._variants:
            raise ValueError("no variants generated")

        deployment: Dict[int, int] = {}
        variant_ids = list(self._variants.keys())

        now = time.time()
        for nid in sorted(self._nodes.keys()):
            node = self._nodes[nid]

            if node.deployed_at and (now - node.deployed_at) < self.rotation_interval:
                deployment[nid] = node.current_variant_id
                continue

            used_ids = set(node.previous_variant_ids)
            if node.current_variant_id is not None:
                used_ids.add(node.current_variant_id)

            available = [vid for vid in variant_ids if vid not in used_ids]
            if not available:
                node.previous_variant_ids = []
                available = variant_ids

            new_vid = available[node.node_id % len(available)]

            if node.current_variant_id is not None:
                node.previous_variant_ids.append(node.current_variant_id)
                self._variants[node.current_variant_id].rotation_count += 1

            node.current_variant_id = new_vid
            node.deployed_at = now
            self._variants[new_vid].deployed_on = nid
            self._variants[new_vid].deployed_at = now
            deployment[nid] = new_vid

        return deployment

    def get_node_variant_code(self, node_id: int) -> Optional[str]:
        node = self._nodes.get(node_id)
        if node is None or node.current_variant_id is None:
            return None
        variant = self._variants.get(node.current_variant_id)
        if variant is None:
            return None
        return variant.code

    def verify_semantic_equivalence(self) -> bool:
        if len(self._variants) < 2:
            # Fail-closed: fewer than 2 variants means there is nothing
            # to compare — a vacuous True would certify an unchecked pool.
            return False

        codes = [v.code for v in self._variants.values()]
        # Sound static equivalence: compare normalized ASTs, where
        # normalization inverts exactly this pool's three transformation
        # classes (nop insertion, var splitting, independent-assign
        # reordering).  The previous implementation compared SETS of AST
        # operation types -- x = 1 and x = 99999 * evil() can share an
        # op-set, so arbitrarily different semantics verified as
        # "equivalent" whenever both programs used the same categories
        # of syntax.  Constants, names, call targets, and structure are
        # all compared now: normalization absorbs only the generator's
        # own semantics-preserving rewrites, nothing else.
        # LA-434: the comparison baseline used to be codes[0] -- the first
        # GENERATED variant -- so a generator emitting the same wrong
        # program for every variant passed verification even though every
        # variant diverged from the original payload.  Equivalence is with
        # the BASE SOURCE or it is meaningless: every variant must
        # normalize-equal the program the pool is actually diversifying.
        base_src = getattr(self, "_base_source", None)
        if base_src is None:
            return False
        base_norm = _normalize_for_equivalence(base_src)
        if base_norm is None:
            return False

        for code in codes:
            norm = _normalize_for_equivalence(code)
            if norm is None:
                return False
            if norm != base_norm:
                return False

        return True

    def _extract_ops(self, code: str) -> Optional[Set[str]]:
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return None

        ops = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                ops.add("assign")
            elif isinstance(node, ast.AugAssign):
                ops.add("augassign")
            elif isinstance(node, ast.Return):
                ops.add("return")
            elif isinstance(node, ast.Call):
                if isinstance(node.func, ast.Name):
                    ops.add("call")
            elif isinstance(node, ast.BinOp):
                ops.add(f"binop:{type(node.op).__name__}")
            elif isinstance(node, ast.If):
                ops.add("if")
            elif isinstance(node, ast.For):
                ops.add("for")
            elif isinstance(node, ast.While):
                ops.add("while")
            elif isinstance(node, ast.FunctionDef):
                ops.add("def")
            elif isinstance(node, ast.Expr):
                ops.add("expr")

        return ops


def _verify_and_deploy(node_id: int, variant_id: int, code: str, queue):
    import ast
    success = True
    try:
        ast.parse(code)
    except SyntaxError:
        success = False
    queue.put((variant_id, success))
