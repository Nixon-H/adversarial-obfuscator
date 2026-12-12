"""Native-blob helper-name obscuring.

Cython turns module-level Python functions into PyMethodDef entries whose
``ml_name`` strings survive stripping.  The lowering kernel's ``_nxk_*``
helpers and the runtime-integrity/string-KEK helpers are implementation
plumbing, not payload API, yet their names used to ship verbatim in every
native blob.  This pass rewrites exactly those internal helper spellings to
per-build meaningless identifiers after the normal AST transforms have run.
It is deliberately syntax-aware: definitions and direct references move
together, and no string contracts are touched.
"""
from __future__ import annotations

import ast
import hashlib
import os
from typing import Dict, Iterable, Optional, Set, Tuple


# Exact names of pipeline-emitted internal helpers.  They are not part of a
# payload's external contract; every emitted use is a direct module-level
# reference in the same compilation unit.
_INTERNAL_HELPER_NAMES = frozenset({
    "_nx_kek_shard",
    "_nx_assert_kek_present",
    "_nx_baseline",
    "_nx_verify",
})


def _candidate_names(tree: ast.AST, include_kernel: bool = True) -> Set[str]:
    names: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name):
            ident = node.id
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            ident = node.name
        else:
            continue
        if ((include_kernel and ident.startswith("_nxk")
                and ident[len("_nxk"):].lstrip("0123456789").startswith("_"))
                or ident in _INTERNAL_HELPER_NAMES):
            names.add(ident)
    return names


def _bound_names(tree: ast.AST) -> Set[str]:
    bound: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            bound.add(node.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, ast.arg):
            bound.add(node.arg)
    return bound


def _meaningless_name(seed: bytes, old: str, taken: Set[str]) -> str:
    """Return a valid ASCII identifier with no semantic suffix."""
    for counter in range(1000):
        digest = hashlib.sha256(
            seed + b"/native-helper/" + old.encode("utf-8", "surrogatepass")
            + counter.to_bytes(2, "big")).hexdigest()
        candidate = "_nx" + digest[:18]
        if candidate.isidentifier() and candidate not in taken:
            taken.add(candidate)
            return candidate
    raise ValueError("unable to allocate collision-free native helper name")


def obscure_native_helper_names(
    source: str,
    *,
    seed: Optional[bytes] = None,
    extra_exact_names: Iterable[str] = (),
    include_kernel: bool = True,
) -> Tuple[str, Dict[str, str]]:
    """Rename internal helper identifiers in *source* consistently.

    Returns ``(new_source, mapping)``.  ``seed`` is optional so tests can pin
    determinism while production builds pass OS entropy.  The mapping is a
    build diagnostic only; it is never embedded in the artifact.
    """
    tree = ast.parse(source)
    candidates = _candidate_names(tree, include_kernel=include_kernel)
    for name in extra_exact_names or ():
        if isinstance(name, str) and name:
            candidates.add(name)
    if not candidates:
        return source, {}
    if seed is None:
        seed = os.urandom(32)
    seed = bytes(seed)
    taken = _bound_names(tree) - candidates
    mapping: Dict[str, str] = {}
    for old in sorted(candidates):
        mapping[old] = _meaningless_name(seed, old, taken)

    class _Rewrite(ast.NodeTransformer):
        def visit_Name(self, node):  # noqa: N802 - ast visitor API
            replacement = mapping.get(node.id)
            if replacement:
                node.id = replacement
            return node

        def visit_FunctionDef(self, node):  # noqa: N802
            replacement = mapping.get(node.name)
            if replacement:
                node.name = replacement
            return self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node):  # noqa: N802
            replacement = mapping.get(node.name)
            if replacement:
                node.name = replacement
            return self.generic_visit(node)

    tree = _Rewrite().visit(tree)
    ast.fix_missing_locations(tree)
    return ast.unparse(tree), mapping
