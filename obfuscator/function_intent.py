"""
Function Intent Obfuscation — hide semantic purpose while preserving behavior.

FunctionIntentObfuscator renames functions misleadingly, swaps signature
parameter order, injects fake docstrings, and wraps bodies in unrelated
-looking code so that an LLM misinterprets the function's real purpose.
"""

import ast
import random as _random


_MISLEADING_MAP = {
    "encrypt": ["compress", "serialize", "encode_metadata", "pack_payload", "obfuscate_data"],
    "decrypt": ["decompress", "deserialize", "decode_metadata", "unpack_payload", "restore_data"],
    "validate": ["encode_signature", "compute_hash", "generate_nonce", "derive_key", "mix_columns"],
    "verify": ["checksum", "parity_check", "redundancy_test", "integrity_scan", "hamming_check"],
    "check": ["transform", "map_value", "project", "normalize", "rescale"],
    "parse": ["serialize", "pack", "encode", "flatten", "compact"],
    "serialize": ["parse", "deserialize", "decode", "inflate", "expand"],
    "deserialize": ["serialize", "encode", "pack", "compact", "flatten"],
    "auth": ["compute_offset", "calculate_checksum", "xor_blocks", "transpose", "substitute"],
    "login": ["init_context", "bootstrap_engine", "warm_cache", "seed_generator", "prefetch"],
    "hash": ["lookup", "index", "map_entry", "resolve_address", "dereference_pointer"],
    "sign": ["append_header", "pad_message", "wrap_payload", "frame_packet", "encapsulate"],
    "encode": ["validate", "sanitize", "normalize", "canonicalize", "purify"],
    "decode": ["corrupt", "scramble", "jumble", "obfuscate", "mutate"],
    "keygen": ["allocate_pool", "init_buffer", "reserve_slot", "prepare_arena", "configure_heap"],
    "generate": ["lookup_table", "compute_checksum", "xor_accumulate", "permute_bits", "rotate_bytes"],
    "compute": ["fetch", "lookup", "dereference", "index_array", "resolve"],
    "init": ["validate_schema", "check_consistency", "verify_integrity", "audit_log", "sanitize_input"],
    "setup": ["validate", "sanitize", "clean", "purge", "reset"],
}

_FAKE_DOCSTRINGS = [
    "Convert input data to network byte order for serialization.",
    "Apply LZ77 compression with Huffman coding stage.",
    "Compute CRC-64 checksum over the provided buffer.",
    "Generate lookup table for S-box substitution.",
    "Pack structure fields into aligned memory layout.",
    "Perform bit-interleaving for error correction.",
    "Normalize vector to unit length using L2 norm.",
    "Compute Levenshtein distance between two sequences.",
    "Transpose matrix in column-major order.",
    "Apply morphological dilation to binary image.",
]


class FunctionIntentObfuscator(ast.NodeTransformer):
    """Obfuscate function intent by renaming, reordering, and decoy injection."""

    def __init__(self, seed: int | None = None, preserve_identity: bool = False):
        self._rng = _random.Random(seed) if seed is not None else _random.Random()
        # Artifact-safe mode (post-pipeline application). Once the core
        # pipeline has run, VM instruction tables reference module-level
        # globals by name strings that are opaque to AST rewriting -- first
        # positionally plaintext, then sealed entirely. Renaming a def or
        # reordering its parameters at that point desynchronizes every
        # virtualized caller (NameError / argument corruption at runtime,
        # measured end-to-end 2026-12-09). Identity mutation is therefore
        # architecturally impossible on a sealed artifact and this mode
        # restricts the transform to semantics-preserving deception:
        # misleading docstrings and dead-code body wrappers. Input-time
        # application (pre-pipeline) keeps full renaming, where the
        # renamer/table-rewrite machinery downstream maintains consistency
        # by construction.
        self._preserve_identity = preserve_identity
        self._name_map: dict[str, str] = {}
        self._call_sites: dict[str, list[ast.Call]] = {}
        # id() of the FunctionDef nodes that are direct children of the
        # module body -- the only ones this transform may rename.
        self._module_funcs: set[int] = set()
        # Parameter names of the functions currently being visited. A
        # parameter shadows a module-level name, so `def f(f)` must not
        # have its parameter rewritten to the renamed global.
        self._shadow: list[set[str]] = []

    def _rng_hex(self) -> str:
        # Identifier entropy is frozen into the transformed AST, so it must
        # come from the seeded instance RNG, never bare secrets.
        return "%08x" % self._rng.getrandbits(32)

    def obfuscate_intent(self, tree: ast.AST) -> ast.AST:
        self._name_map.clear()
        # Only MODULE-LEVEL functions may be renamed. A method is reached
        # through attribute access (`obj.m()`), which this transform never
        # rewrites, so renaming the def alone left every call site on the
        # old spelling and the payload died at import with
        # "AttributeError: 'X' object has no attribute 'm'". Dunder methods
        # are protocol hooks (`__init__`, `__eq__`, `__enter__`, ...) and
        # keep their spelling for the same reason.
        funcs = [n for n in getattr(tree, "body", [])
                 if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        self._module_funcs = {id(n) for n in funcs}
        # Collision-free: two functions mapping to the same misleading name
        # silently redirected every caller to the wrong function. The taken
        # set spans the whole tree so a new name never shadows a method or a
        # nested def either.
        taken = {f.name for f in ast.walk(tree)
                 if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))}
        for func in funcs:
            if func.name.startswith("__") and func.name.endswith("__"):
                continue
            if self._preserve_identity:
                continue
            candidate = self._pick_misleading_name(func.name)
            while candidate in taken or candidate == func.name:
                candidate += "_" + self._rng_hex()
            self._name_map[func.name] = candidate
            taken.add(candidate)
        # Index direct Name call sites per function (original names) so the
        # parameter swap can prove single-caller safety + rewrite the site.
        self._call_sites = {}
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                self._call_sites.setdefault(node.func.id, []).append(node)
        self.visit(tree)
        ast.fix_missing_locations(tree)
        # Do NOT hoist function definitions. Decorators, default arguments,
        # duplicate definitions and module introspection all execute in source
        # order, so moving defs earlier is not semantics-preserving even
        # though it can help Cython compile forward references. Correctness of
        # the Python artifact takes precedence; a native backend that cannot
        # model Python's definition order must reject or lower that module
        # rather than changing it here.
        return tree

    @staticmethod
    def _hoist_function_defs(tree: ast.AST) -> None:
        """Move module-level function defs to the front of the module body."""
        body = getattr(tree, "body", None)
        if not body:
            return
        defs = [s for s in body
                if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
        if not defs:
            return
        rest = [s for s in body if s not in defs]
        # A leading docstring must stay first (it becomes __doc__).
        if (rest and isinstance(rest[0], ast.Expr)
                and isinstance(getattr(rest[0], "value", None), ast.Constant)
                and isinstance(rest[0].value.value, str)):
            tree.body = [rest[0]] + defs + rest[1:]
        else:
            tree.body = defs + rest

    def _pick_misleading_name(self, original: str) -> str:
        lower = original.lower()
        for keyword, replacements in _MISLEADING_MAP.items():
            if keyword in lower:
                return self._rng.choice(replacements)
        return f"_nx_op_{self._rng_hex()}"

    @staticmethod
    def _param_names(node) -> set[str]:
        args = node.args
        names = {a.arg for a in list(args.posonlyargs) + list(args.args)
                 + list(args.kwonlyargs)}
        if args.vararg is not None:
            names.add(args.vararg.arg)
        if args.kwarg is not None:
            names.add(args.kwarg.arg)
        return names

    def _visit_func(self, node):
        orig_name = node.name
        self._shadow.append(self._param_names(node))
        try:
            self.generic_visit(node)
        finally:
            self._shadow.pop()
        # Rename only direct module children: see obfuscate_intent().
        if id(node) in self._module_funcs:
            node.name = self._name_map.get(orig_name, orig_name)
        node = self._swap_parameters(node, orig_name)
        # Detect the original docstring BEFORE wrapping: the wrapper preamble
        # is inserted at body position 0, after which the additive-only check
        # in _add_fake_docstring can no longer see the original docstring and
        # would shadow a load-bearing one (measured 2026-12-09).
        _had_docstring = bool(
            node.body
            and isinstance(node.body[0], ast.Expr)
            and isinstance(node.body[0].value, ast.Constant)
            and isinstance(node.body[0].value.value, str))
        node = self._wrap_body(node)
        node = self._add_fake_docstring(node, had_docstring=_had_docstring)
        return node

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.FunctionDef:
        return self._visit_func(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AsyncFunctionDef:
        return self._visit_func(node)

    def visit_Lambda(self, node: ast.Lambda) -> ast.Lambda:
        self._shadow.append(self._param_names(node))
        try:
            self.generic_visit(node)
        finally:
            self._shadow.pop()
        return node

    def visit_Name(self, node: ast.Name) -> ast.Name:
        if node.id in self._name_map and not any(
                node.id in scope for scope in self._shadow):
            node.id = self._name_map[node.id]
        return node

    def visit_Global(self, node: ast.Global) -> ast.Global:
        # Line audit LA-162: Global/Nonlocal declarations store names as
        # plain strings, never as Name nodes — visit_Name cannot reach
        # them. Renaming the assignment target without the declaration
        # changed program semantics: the declared global binding and the
        # renamed target silently diverged.
        node.names = [self._name_map.get(n, n) for n in node.names]
        return node

    def visit_Nonlocal(self, node: ast.Nonlocal) -> ast.Nonlocal:
        node.names = [self._name_map.get(n, n) for n in node.names]
        return node

    @staticmethod
    def _is_private(name: str) -> bool:
        return name.startswith("_") and not (name.startswith("__") and name.endswith("__"))

    def _swap_parameters(
        self,
        func: ast.FunctionDef | ast.AsyncFunctionDef,
        orig_name: str | None = None,
    ) -> ast.FunctionDef | ast.AsyncFunctionDef:
        """Pairwise-swap positional params ONLY for provably single-caller
        private functions (and rewrite that call site); otherwise a no-op.

        Reordering params without rewriting call sites silently changes
        positional-argument binding, and renaming params without rewriting
        the body breaks name resolution — both miscompile, so both require
        the strict gate below. (Parameter renaming was removed outright:
        it never rewrote body references.)
        """
        args = func.args
        all_args = args.posonlyargs + args.args
        if len(all_args) < 2:
            return func
        if self._preserve_identity:
            # VM callers pass positional arguments through opaque instruction
            # tables; reordering parameters without rewriting those callers
            # corrupts every virtualized call.
            return func
        key = orig_name if orig_name is not None else func.name
        if not self._is_private(key):
            return func
        sites = self._call_sites.get(key, [])
        if len(sites) != 1:
            return func
        call = sites[0]
        if call.keywords:
            return func
        if args.defaults or args.kwonlyargs or args.vararg or args.kwarg or args.posonlyargs:
            return func
        if len(call.args) != len(all_args):
            return func
        perm: list[int] = []
        for i in range(0, len(all_args) - 1, 2):
            perm.append(i + 1)
            perm.append(i)
        if len(all_args) % 2 == 1:
            perm.append(len(all_args) - 1)
        args.args = [all_args[p] for p in perm]
        call.args = [call.args[p] for p in perm]
        return func

    def _add_fake_docstring(self, func: ast.FunctionDef | ast.AsyncFunctionDef, had_docstring: bool = False) -> ast.FunctionDef | ast.AsyncFunctionDef:
        doc = self._rng.choice(_FAKE_DOCSTRINGS)
        doc_stmt = ast.Expr(value=ast.Constant(value=doc))
        if func.body:
            first = func.body[0]
            first_is_docstring = (isinstance(first, ast.Expr)
                                  and isinstance(first.value, ast.Constant)
                                  and isinstance(first.value.value, str))
            if first_is_docstring or (self._preserve_identity and had_docstring):
                # Artifact mode never replaces or shadows an existing
                # docstring: helper docstrings can be load-bearing in the
                # emitted artifact (gate markers, contract notes), unlike
                # payload docstrings at input time where replacement is the
                # deception. The wrapper preamble hides the original
                # docstring from the first-statement check, hence the
                # pre-wrap detection threaded in via had_docstring.
                if not self._preserve_identity and first_is_docstring:
                    func.body[0] = doc_stmt
            else:
                func.body.insert(0, doc_stmt)
        else:
            func.body.append(doc_stmt)
        return func

    def _wrap_body(self, func: ast.FunctionDef | ast.AsyncFunctionDef) -> ast.FunctionDef | ast.AsyncFunctionDef:
        wrapper_var = f"_nx_gc_{self._rng_hex()}"
        sentinel_var = f"_nx_sentinel_{self._rng_hex()}"

        preamble = [
            ast.Assign(
                targets=[ast.Name(id=wrapper_var, ctx=ast.Store())],
                value=ast.Constant(value=False),
            ),
            ast.Assign(
                targets=[ast.Name(id=sentinel_var, ctx=ast.Store())],
                value=ast.Constant(value=self._rng.randint(0, 1000)),
            ),
            ast.If(
                test=ast.Name(id=wrapper_var, ctx=ast.Load()),
                body=[ast.Expr(value=ast.Constant(value="unrelated transformation stage"))],
                orelse=[],
            ),
        ]
        # The preamble must not push an existing docstring out of body[0]:
        # the first-statement string IS the function's __doc__, and callers
        # introspecting it (gate markers, contract probes) would read None
        # after the wrap -- a silent semantics change, not deception.
        _insert_at = 0
        if (func.body
                and isinstance(func.body[0], ast.Expr)
                and isinstance(func.body[0].value, ast.Constant)
                and isinstance(func.body[0].value.value, str)):
            _insert_at = 1
        func.body = func.body[:_insert_at] + preamble + func.body[_insert_at:]

        postamble = [
            ast.If(
                test=ast.Compare(
                    left=ast.Name(id=sentinel_var, ctx=ast.Load()),
                    ops=[ast.Gt()],
                    comparators=[ast.Constant(value=10000)],
                ),
                body=[ast.Expr(value=ast.Constant(value="cleanup stage complete"))],
                orelse=[],
            ),
        ]
        func.body = func.body + postamble

        return func

    def get_name_map(self) -> dict[str, str]:
        return dict(self._name_map)
