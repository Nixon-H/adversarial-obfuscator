import sys, os, zipfile, base64, io, shutil, tempfile, random, hashlib, lzma, struct, time, json, argparse, uuid, re, inspect, platform, subprocess, marshal, hmac, secrets, ctypes, importlib.util, atexit, warnings, zlib, codecs, string, builtins, math, dis, multiprocessing, types, traceback, gc, ast, socket, threading, concurrent.futures, logging  # noqa: F401 (this line binds a name used by an embedded template)
from .utils import get_random_var_name, C_LEGAL_BABEL_RANGES


def _new_rename_key():
    """Per-build secret for name derivation.

    Renamed identifiers must be stable *within* a build (several passes and
    both renamers have to agree on the same spelling) but must not be
    recoverable *from* the build. A bare hash of the original name satisfies
    the first property and fails the second: `_nx_` + md5(name)[:6] is a
    lookup table anyone can invert with a word list, which is how a captured
    payload gave up 10 of 12 original names in the 2026-11-14 bench.

    Keying the derivation keeps determinism and removes the inversion. The
    key comes from `secrets`, which `ObfuscationPipeline._patch_secrets`
    rebinds to the build RNG, so a `--seed` build stays reproducible.
    """
    return secrets.token_bytes(32)


def _keyed_name_tag(key, name, length=6):
    """Stable, non-invertible tag for `name` under this build's `key`."""
    return hmac.new(key, name.encode("utf-8"), hashlib.sha256).hexdigest()[:length]


class TypeHintStripper(ast.NodeTransformer):
    def _clear_args(self, args):
        try:
            for arg in list(getattr(args, 'posonlyargs', []) or []) + list(args.args or []) + list(getattr(args, 'kwonlyargs', []) or []):
                arg.annotation = None
            if getattr(args, 'vararg', None) is not None:
                args.vararg.annotation = None
            if getattr(args, 'kwarg', None) is not None:
                args.kwarg.annotation = None
        except Exception:
            pass
        return args
    def visit_FunctionDef(self, node):
        node.returns = None
        try:
            self._clear_args(node.args)
        except Exception:
            pass
        # Inside a method the class-body flag must be off: a bare annotation
        # there is a local hint, not a field.
        depth = getattr(self, "_class_body_depth", 0)
        self._class_body_depth = 0
        try:
            self.generic_visit(node)
        finally:
            self._class_body_depth = depth
        return node
    def visit_AsyncFunctionDef(self, node):
        return self.visit_FunctionDef(node)
    def visit_Lambda(self, node):
        try:
            self._clear_args(node.args)
        except Exception:
            pass
        self.generic_visit(node)
        return node
    def visit_AnnAssign(self, node):
        # An annotation directly in a class body is a FIELD, not a hint:
        # `@dataclass` reads exactly those statements to synthesise __init__.
        # That is true for `x: int` and for `x: int = 1` alike; rewriting the
        # valued form to a plain assignment drops it from __annotations__ and
        # the constructor loses the parameter. Anywhere else it is a hint and
        # can go.
        if getattr(self, "_class_body_depth", 0):
            return node
        if node.value is None:
            return None
        return ast.Assign(targets=[node.target], value=node.value, type_comment=None)

    def visit_ClassDef(self, node):
        # The previous guard only kept annotations when they were ALL the class
        # contained. Adding one method defeated it, generic_visit ran, and every
        # field was deleted -- a dataclass with a method then raised
        # "TypeError: __init__() takes 1 positional argument but 3 were given".
        # "Only annotations" was the wrong condition; the right one is "in a
        # class body".
        depth = getattr(self, "_class_body_depth", 0)
        self._class_body_depth = depth + 1
        try:
            self.generic_visit(node)
        finally:
            self._class_body_depth = depth
        if not node.body:
            node.body = [ast.Pass()]
        return node
    def visit_Import(self, node):
        # `import typing` is NOT stripped. Unlike `from typing import X`, where
        # the name can be an annotation the stripper removes, the MODULE form
        # binds `typing` and its uses are attribute accesses (`typing.Generic`)
        # that nothing removes. Dropping the import left seventeen references to
        # `typing` in urllib3/_collections.py, and the whole module raised
        # NameError. Ugly-but-correct beats tidy-but-broken.
        return node
    def visit_ImportFrom(self, node):
        if node.module == 'typing':
            # Not every `typing` name is an annotation. `NamedTuple`, `Protocol`,
            # `TypedDict` and `Literal` are RUNTIME base classes; stripping the
            # import leaves `class _Attributes(NamedTuple)` referring to nothing
            # and the module raises NameError at import. Found on attrs' _make.py.
            # Keeping the import costs a little obfuscation and cannot be wrong.
            _runtime = {'NamedTuple', 'Protocol', 'TypedDict', 'Literal',
                        'Generic', 'TypeVar', 'runtime_checkable', 'final'}
            kept = [a for a in node.names if (a.name or a.asname) in _runtime]
            if not kept:
                return None
            node.names = kept
        return node
class ModuleConstSinking:
    """Sink module-level string/bytes constants into the function bodies that
    read them, then drop the module-level binding.

    Motivation (measured 2026-12-03, openkodo scenario campaign): a Cython-
    compiled payload keeps every module-level constant as a plain Python
    string in the module namespace. An attacker who imports the carrier --
    even one the access gates refuse to run -- recovers the material with
    ``mod.__dict__`` introspection. Constants referenced only inside function
    bodies live in the function code objects instead and never materialize in
    the importable namespace, so the introspection surface closes.

    Conservative by construction: a name is sunk only when EVERY use is a
    read inside a function body. Any module/class-scope use, store, deletion,
    ``global`` declaration, identity comparison (``is``), decorator or
    default-argument use leaves the binding untouched. Semantic no-op for the
    cases it accepts: the same immutable value is bound at every read.
    """

    def __init__(self):
        self.sunk = 0

    def _collect_candidates(self, tree):
        cands = {}
        self._def_sites = set()
        for idx, node in enumerate(tree.body):
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name)
                    and isinstance(node.value, ast.Constant)
                    and isinstance(node.value.value, (str, bytes))):
                name = node.targets[0].id
                if name.startswith('__') and name.endswith('__'):
                    continue
                cands.setdefault(name, []).append(idx)
                self._def_sites.add(id(node.targets[0]))
        return cands

    class _UseScan(ast.NodeVisitor):
        """Classify every use of candidate names. Tracks whether the use sits
        inside a function body; decorators and argument defaults evaluate in
        the enclosing scope, so they are scanned at the outer depth."""

        def __init__(self, names, def_sites=()):
            self.names = names
            self.def_sites = set(def_sites)
            self.uses = {n: [] for n in names}
            self.bail = set()
            self.depth = 0

        def _record(self, node, ctx_ok):
            if isinstance(node, ast.Name) and node.id in self.names:
                if id(node) in self.def_sites:
                    return  # the candidate's own definition-site store
                if isinstance(node.ctx, (ast.Store, ast.Del)):
                    self.bail.add(node.id)
                elif self.depth < 1:
                    self.bail.add(node.id)
                else:
                    self.uses[node.id].append(node)

        def visit_Name(self, node):
            self._record(node, True)
            self.generic_visit(node)

        def visit_Global(self, node):
            for n in node.names:
                if n in self.names:
                    self.bail.add(n)

        def visit_Compare(self, node):
            if any(isinstance(op, (ast.Is, ast.IsNot)) for op in node.ops):
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Name) and sub.id in self.names:
                        self.bail.add(sub.id)
            self.generic_visit(node)

        def _visit_deflike(self, node):
            for dec in getattr(node, 'decorator_list', []) or []:
                self.visit(dec)
            args = getattr(node, 'args', None)
            if args is not None:
                for default in list(args.defaults) + [d for d in args.kw_defaults if d]:
                    self.visit(default)
                # Line audit LA-212: parameters bind WITHOUT a Store node, so
                # a function or lambda whose parameter reuses a module-level
                # constant's name never triggered the bail — and the sinker
                # rewrote the parameter's reads to the constant's value,
                # silently discarding whatever the caller passed. There is no
                # scope-precise rescue for this inside the scan's design, so
                # a shadowing parameter bails the name outright. The same
                # invisible-binding class covers exception-handler names
                # (``except E as x`` — a plain string in the AST) and import
                # aliases, neither of which ever appears as a Store Name.
                params = list(args.posonlyargs) + list(args.args) + list(args.kwonlyargs)
                if args.vararg:
                    params.append(args.vararg)
                if args.kwarg:
                    params.append(args.kwarg)
                for a in params:
                    if a.arg in self.names:
                        self.bail.add(a.arg)
            self.depth += 1
            if isinstance(node, ast.Lambda):
                # A lambda body is one expression, not a statement list —
                # iterating it walked the expression's fields as though they
                # were statements and crashed the scan outright for any
                # module combining a lambda with a sinkable constant.
                self.visit(node.body)
            else:
                for stmt in node.body:
                    self.visit(stmt)
            self.depth -= 1

        def visit_ExceptHandler(self, node):
            if node.name and node.name in self.names:
                self.bail.add(node.name)
            self.generic_visit(node)

        def visit_Import(self, node):
            for alias in node.names:
                bound = (alias.asname or alias.name).split(".")[0]
                if bound in self.names:
                    self.bail.add(bound)
            self.generic_visit(node)

        def visit_ImportFrom(self, node):
            for alias in node.names:
                bound = alias.asname or alias.name
                if bound in self.names:
                    self.bail.add(bound)
            self.generic_visit(node)

        def visit_FunctionDef(self, node):
            self._visit_deflike(node)

        visit_AsyncFunctionDef = visit_FunctionDef

        def visit_Lambda(self, node):
            self._visit_deflike(node)

        def visit_ClassDef(self, node):
            # Class-body statements execute in class scope, not function
            # scope, so direct reads there are a bail. Methods are functions:
            # they manage their own depth when visited.
            for dec in node.decorator_list or []:
                self.visit(dec)
            for base in node.bases or []:
                self.visit(base)
            for kw in node.keywords or []:
                self.visit(kw)
            for stmt in node.body:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.visit(stmt)
                else:
                    saved = self.depth
                    self.depth = 0
                    self.visit(stmt)
                    self.depth = saved

    class _UseRewrite(ast.NodeTransformer):
        def __init__(self, replace):
            self.replace = replace  # id(node) -> Constant value

        def visit_Name(self, node):
            val = self.replace.get(id(node))
            if val is not None:
                return ast.copy_location(ast.Constant(value=val), node)
            return node

    def run(self, tree):
        cands = self._collect_candidates(tree)
        if not cands:
            return tree
        multi = {n for n, idxs in cands.items() if len(idxs) > 1}
        scan = self._UseScan(set(cands), self._def_sites)
        scan.visit(tree)
        sinkable = {}
        for name, idxs in cands.items():
            if name in scan.bail or name in multi:
                continue
            if not scan.uses.get(name):
                # No reads anywhere: sinking would not change the introspection
                # surface (and removal could alter behaviour), so leave it.
                continue
            sinkable[name] = (idxs[0], tree.body[idxs[0]].value.value)
        if not sinkable:
            return tree
        replace = {}
        for name in sinkable:
            for node in scan.uses[name]:
                replace[id(node)] = sinkable[name][1]
        tree = self._UseRewrite(replace).visit(tree)
        drop = {sinkable[n][0] for n in sinkable}
        tree.body = [node for i, node in enumerate(tree.body) if i not in drop]
        ast.fix_missing_locations(tree)
        self.sunk = len(sinkable)
        return tree


class FStringLowering(ast.NodeTransformer):
    def visit_JoinedStr(self, node):
        # Do not approximate formatted values. f"{x}" invokes the format
        # protocol without a global/builtin name lookup; neither str(x) nor
        # format(x, "") is equivalent when the object defines __format__ or
        # the module shadows those names. Since Python has no lower-level
        # expression form with exactly that semantics, the only correct
        # lowering is no lowering for a JoinedStr containing a FormattedValue.
        if any(isinstance(value, ast.FormattedValue) for value in node.values):
            return node
        new_values = []
        for value in node.values:
            if isinstance(value, ast.Constant):
                new_values.append(value)
        if not new_values:
            return ast.Constant(value="")
        result = new_values[0]
        for val in new_values[1:]:
            result = ast.BinOp(left=result, op=ast.Add(), right=val)
        return result
class ScopeAnalyzer(ast.NodeVisitor):
    def __init__(self):
        self.function_scopes = {}
        self.current_function = None
    def visit_FunctionDef(self, node):
        old_function = self.current_function
        self.current_function = node.name        
        assignments = set()
        references = set()
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                if isinstance(child.ctx, (ast.Store, ast.Del)):
                    assignments.add(child.id)
                elif isinstance(child.ctx, ast.Load):
                    references.add(child.id)        
        potentially_unbound = references - assignments
        self.function_scopes[node.name] = {
            'assignments': assignments,
            'references': references,
            'potentially_unbound': potentially_unbound
        }
        self.generic_visit(node)
        self.current_function = old_function
    def visit_AsyncFunctionDef(self, node):
        return self.visit_FunctionDef(node)
    def visit_Lambda(self, node):
        self.generic_visit(node)
    def get_unsafe_functions(self):
        unsafe = []
        for func_name, scope in self.function_scopes.items():
            if scope['potentially_unbound']:
                unsafe.append((func_name, scope['potentially_unbound']))
        return unsafe
def _scope_declared_names(tree):
    """Every name that a `nonlocal` or `global` declaration refers to.

    Renaming happens in a single traversal, so a use inside a function can be
    rewritten before the traversal reaches that function's declaration. Reserving
    the names up front removes the ordering dependency: `nonlocal n` and `n += 1`
    then keep the same spelling regardless of which the walker meets first.

    `global` targets are included for the same reason even though module-level
    names are renamed -- a `global COUNT` must match `COUNT = 0`, and both are
    renamed together only if neither is reserved prematurely. That is why
    visit_Global still calls get_new_name.
    """
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Nonlocal,)):
            names.update(node.names)
    return names


def _module_bound_names(tree):
    """Names bound at module scope, without descending into nested scopes.

    The renamer needs this to distinguish `global builtin_name` used only to
    READ a builtin from the same declaration used with a real module-level
    binding. Over-counting is safe (it only makes a rename conservative), but
    function/class bodies must not count: their locals are not module bindings.
    """
    names = set()

    class _Collector(ast.NodeVisitor):
        def visit_FunctionDef(self, node):
            names.add(node.name)

        def visit_AsyncFunctionDef(self, node):
            names.add(node.name)

        def visit_ClassDef(self, node):
            names.add(node.name)

        def visit_Import(self, node):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])

        def visit_ImportFrom(self, node):
            for alias in node.names:
                if alias.name != "*":
                    names.add(alias.asname or alias.name)

        def visit_Name(self, node):
            if isinstance(node.ctx, (ast.Store, ast.Del)):
                names.add(node.id)

        def visit_ExceptHandler(self, node):
            if node.name:
                names.add(node.name)
            self.generic_visit(node)

        def visit_MatchAs(self, node):
            if node.name:
                names.add(node.name)
            self.generic_visit(node)

        def visit_MatchStar(self, node):
            if node.name:
                names.add(node.name)
            self.generic_visit(node)

        def visit_MatchMapping(self, node):
            if node.rest:
                names.add(node.rest)
            self.generic_visit(node)

    _Collector().visit(tree)
    return names


def _all_bound_names(tree):
    """Every statically visible binding name, in any scope.

    This is deliberately conservative: when a transform cannot resolve a name
    to the builtin with certainty, treating every binding as a shadow is safe.
    """
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
            names.add(node.id)
        elif isinstance(node, ast.arg):
            names.add(node.arg)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name != "*":
                    names.add(alias.asname or alias.name)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchAs) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchStar) and node.name:
            names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names.add(node.rest)
    return names


def _builtin_exception_names():
    """Every builtin exception class name, derived rather than listed.

    `ZeroDivisionError` was missing from all three hardcoded `reserved` sets, so
    `except ZeroDivisionError:` was renamed to a name nothing binds and the
    artefact raised NameError. A hand-maintained list of exception names can
    only ever be incomplete; `builtins` cannot.
    """
    import builtins as _b
    names = set()
    for name in dir(_b):
        try:
            obj = getattr(_b, name)
        except Exception:
            continue
        if isinstance(obj, type) and issubclass(obj, BaseException):
            names.add(name)
    return names


_BUILTIN_EXCEPTIONS = _builtin_exception_names()


class SymbolRenamer(ast.NodeTransformer):
    def __init__(self, mapping=None, ascii_ids=False):
        self.mapping = mapping if mapping is not None else {}
        self.reverse_mapping = {}
        self._renamed_values = set()
        # ASCII-only new names for a NATIVE build (measured 2026-11-20): the
        # babel pool puts non-ASCII identifiers in the payload, and Cython
        # 3.0.12 on the farm's Python 3.11 writes an intermediate stream as
        # latin-1, which raises UnicodeEncodeError. Scoped to this instance --
        # an environment flag leaked across calls and broke the renamer tests.
        self._ascii_ids = bool(ascii_ids)
        # Per-build key for the deterministic branches below. See
        # _new_rename_key: a bare hash of the original name is invertible.
        self._rename_key = _new_rename_key()
        self.protected_functions = set()
        self.current_function = None
        self._rename_log = []
        # V10 kwargs fix: when False (default), function PARAMETER names and
        # keyword-argument names are never renamed (call-site contracts).
        # Set rename_params=True only for whole-program builds where every
        # caller is rewritten consistently (not yet implemented).
        self.rename_params = False
        # V10 internal-rename (opt-in, default OFF): proven-internal
        # method/attribute renames. Default = safe: every public method
        # defined in a class body is preserved (external API intact).
        # Opt in via allow_internal_rename(names) with the
        # find_internal_methods() proof set: only those names rename,
        # and their *attribute* uses (self.m / obj.m) are rewritten
        # consistently. visit_Attribute honors the same set so renames
        # never desync defs from call sites.
        self.allow_internal_rename = set()
        # Stack of parameter sets, one per enclosing function.  A
        # `nonlocal` may only refer to a binding in an ENCLOSING function,
        # so the check must not see a sibling function's parameters.
        self._param_stack: list[set[str]] = []
        self.reserved = {
            'sum', 'min', 'max', 'abs', 'round', 'pow', 'divmod',
            'chr', 'ord', 'hex', 'oct', 'bin', 'ascii', 'repr',
            'print', 'str', 'int', 'float', 'bool', 'len', 'list', 'dict', 'set', 'tuple',
            'range', 'enumerate', 'zip', 'open', 'read', 'write', 'close', 'input',
            'type', 'isinstance', 'issubclass', 'callable', 'hasattr', 'getattr', 'setattr', 'delattr',
            'eval', 'exec', 'compile', 'globals', 'locals', 'vars', 'dir',
            'id', 'hash', 'object', 'super', 'property', 'classmethod', 'staticmethod',
            'bytes', 'bytearray', 'memoryview', 'format', 'slice', 'iter', 'next',
            'any', 'all', 'complex', 'frozenset', 'sorted', 'reversed', 'map', 'filter',
            'Exception', 'ValueError', 'TypeError', 'KeyError', 'IndexError', 'AttributeError',
            'RuntimeError', 'StopIteration', 'ImportError', 'NameError', 'OSError', 'IOError',
            'BaseException', 'SystemExit', 'KeyboardInterrupt', 'GeneratorExit', 'AssertionError',
            'FileNotFoundError', 'PermissionError', 'TimeoutError', 'ConnectionError', 'BrokenPipeError',
            'sys', 'os', 'asyncio', 'time', 'json', 'random', 'math', 'self', 'args', 'kwargs',
            're', 'io', 'threading', 'collections', 'functools', 'itertools', 'urllib', 'http',
            'socket', 'ssl', 'struct', 'base64', 'hashlib', 'hmac', 'secrets', 'pathlib',
            'uuid', 'multiprocessing',
            'requests', 'websockets', 'ipaddress', 'contextlib', 'subprocess', 'argparse',
            'getpass', 'string', 'urlparse', 'ConnectionClosed', 'WebSocketClientProtocol',
            'ws_connect', 'g_resolution_ledger', 'G_RESOLUTION_EXPIRATION_SEC',
            '__init__', '__main__', '__file__', '__name__', '__doc__', '__class__', '__dict__',
            '__module__', '__qualname__', '__annotations__', '__wrapped__', '__slots__',
            'Optional', 'Union', 'Any', 'List', 'Dict', 'Set', 'Tuple', 'Callable', 'Iterable',
            'Iterator', 'Generator', 'Sequence', 'Mapping', 'MutableMapping', 'MutableSequence',
            'Type', 'TypeVar', 'Generic', 'Protocol', 'Final', 'Literal', 'ClassVar', 'Annotated',
            'Awaitable', 'Coroutine', 'AsyncGenerator', 'AsyncIterable', 'AsyncIterator',
            'NamedTuple', 'TypedDict', 'cast', 'overload', 'no_type_check', 'get_type_hints',
            'gather', 'create_task', 'sleep', 'wait', 'wait_for', 'run', 'ensure_future',
            'get_event_loop', 'get_running_loop', 'new_event_loop', 'set_event_loop',
            'AbstractEventLoop', 'Task', 'Future', 'Queue', 'Lock', 'Event', 'Semaphore',
            'Condition', 'StreamReader', 'StreamWriter', 'open_connection', 'start_server',
            'TimeoutError', 'CancelledError', 'InvalidStateError', 'IncompleteReadError',
            'LimitOverrunError', 'BoundedSemaphore', 'shield', 'timeout', 'timeout_at',
            'dataclass', 'field', 'fields', 'asdict', 'astuple', 'make_dataclass',
            'True', 'False', 'None', 'NotImplemented', 'Ellipsis',            
            'path', 'fd', 'blob_key', 'ext', 'system', 'blobs',
            'encrypted_blob', 'blob_data', 'spec', 'module', 'fpath',
            'load_err', 'main_err', 'f', 'loader', 'target',
            'tempfile', 'mkstemp', 'importlib', 'util', 
            'spec_from_file_location', 'module_from_spec',
            'platform', 'lower', 'ANDROID_ROOT', 'environ',
            'cleanup', 'target_path',
            '_load_native', '_exec_fallback', '_xor_decrypt',
            '_nx_hwid_unlock', '_nx_trial_gate',
            '_NX_HWID_LOCK', '_NX_HWID_STATIC', '_NX_TRIAL_GATE', '_NX_TRIAL_SECONDS',
            '_NX_TRIAL_KEY', '_NX_TRIAL_DEADLINE', '_NX_TRIAL_TOKEN',
            '_NX_TRIAL_HWID_HINT', '_NX_KOD_ARMED', '_NX_VM_THRESHOLD',
            '_nx_totp_seed_bytes', '_nx_totp_normalize_code',
            '_nx_totp_code_at', '_nx_totp_verify', '_nx_totp_read_code',
            '_nx_totp_gate', '_NX_TOTP_GATE', '_NX_TOTP_SEED_MASK',
            '_NX_TOTP_SEED_ENC',
            # V10 kernel-driver gate (SAFE read-only gate): helper + marker
            # must survive renames or the armed gate breaks at runtime.
            '_nx_driver_stem', '_nx_driver_armed', '_nx_enum_drivers',
            '_nx_driver_hits', '_nx_driver_watch', 'driver_check',
            '_NX_DRIVER_BLOCKED', '_NX_DRIVER_ARMED_BUILD',
            '_NX_DRIVER_ARMED_VALUES', '_NX_DRIVER_INTERVAL',
            '_NX_DRIVER_VAR', '_NX_DRIVER_CHECK_ARMED',
            '_nx_watermark_gate',
            '_NX_WATERMARK_GATE', '_NX_WATERMARK_KEY', '_NX_WATERMARK_MSG',
            '_NX_WATERMARK_TAG', '_NX_WATERMARK_MARKER',
            # V10 unified kill ladder: single-failure-path wipe+exit helper.
            # _nx_kill must survive renames or every migrated gate breaks
            # at runtime.
            '_nx_kill',
            # V10 split-bootstrap (opt-in): fragmented-decoder helpers +
            # stub fragment markers must survive renames or the armed
            # lazy-activate path breaks at runtime.
            '_nx_sb_collect', '_nx_sb_combine', '_nx_sb_activate',
            '_NX_SB_HEAD', '_NX_SB_TRAIL', '_NX_SB_SALT', '_NX_SB_KEY',
            '_NX_SB_THIRD', '_NX_SPLIT_BOOTSTRAP',
            '_NX_SPLIT_BOOTSTRAP_ARMED', 'BLOB_KEY_SB',
            # Runtime integrity (frozen snapshots + stdlib audit): gate
            # helpers + marker literals must survive renames or the
            # armed gates break at runtime.
            '_nx_snapshot_gate', '_nx_stdlib_gate',
            '_NX_SNAPSHOT_GATE', '_NX_SNAPSHOT_TAG', '_NX_SNAPSHOT_FILES',
            '_NX_STDLIB_GATE', '_NX_STDLIB_TAG', '_NX_STDLIB_FUNCS',
            # VM loader helpers (public runtime API in vm_score.py):
            # vm_check / vm_score_percent must survive renames or the
            # armed VM gate breaks at runtime.
            'vm_check', 'vm_score_percent',
            '__all__',
            'NATIVE_BLOBS', 'FALLBACK_BLOB', 'BLOB_KEY',
        }
    def allow_internal_rename_names(self, names):
        """Opt-in helper (V10 internal-rename): allow proven-internal methods.

        ``names`` is an iterable of method/attribute names already proven
        internal-only by obfuscator.internal_rename.find_internal_methods.
        Additive: never removes reserved entries; ignores bad input.
        """
        try:
            for _n in (names or []):
                if isinstance(_n, str) and _n:
                    self.allow_internal_rename.add(_n)
        except Exception:
            pass
    def reserve_all_names(self, names):
        """Additive helper (GAP #64): reserve __all__ export names.

        ``names`` is an iterable of statically known public-export names
        (see obfuscator.all_preserve.extract_all_names). Never removes
        existing reserved entries; ignores non-string input safely.
        """
        try:
            for _n in (names or []):
                if isinstance(_n, str) and _n:
                    self.reserved.add(_n)
        except Exception:
            pass
    def get_new_name(self, old_name):
        # Idempotence: a name this renamer already produced must come back
        # unchanged. Without it, any node visited twice -- which happens as soon
        # as a visitor recurses into something the traversal already handled --
        # is renamed again, and the two references diverge. Round 189's
        # default-argument fix failed on exactly that.
        if old_name in self._renamed_values:
            return old_name
        # Builtin exception names must be checked BEFORE the dynamic_unbounds
        # branch, which renames without consulting `reserved`. `except
        # ZeroDivisionError:` reached that branch first and became `_nx_f640f1`
        # (md5("ZeroDivisionError")[:6]), a name nothing binds.
        if old_name in _BUILTIN_EXCEPTIONS:
            return old_name
        if hasattr(self, 'dynamic_unbounds') and old_name in self.dynamic_unbounds:
            if old_name not in self.mapping:
                self.mapping[old_name] = "_nx_" + _keyed_name_tag(self._rename_key, old_name)
                self.reverse_mapping[old_name] = self.mapping[old_name]
                self._renamed_values.add(self.mapping[old_name])
                self._rename_log.append((old_name, self.mapping[old_name]))
            return self.mapping[old_name]
        if old_name in self.reserved or old_name in _BUILTIN_EXCEPTIONS:
            return old_name
        if old_name.startswith('_nixon_') or old_name.startswith('_NX_'):
            return old_name
        if old_name not in self.mapping:
            for _ in range(100):
                # ascii_only MUST FOLLOW self._ascii_ids (measured 2026-11-21).
                # This is the site the farm run actually exercises -- a
                # top-level function such as `mix` becomes
                # `_nixon_<babel chars>` here -- and it was missed when the
                # scoped ascii_ids flag was threaded through: only the string
                # sealer's generator received it, so a native payload still
                # carried non-ASCII identifiers and Cython's latin-1
                # intermediate stream failed on the runners with
                #   UnicodeEncodeError: 'latin-1' codec can't encode ...
                new = get_random_var_name(old_name,
                                          ascii_only=self._ascii_ids)
                if new not in self.reserved and new not in self.mapping.values():
                    self.mapping[old_name] = new
                    self.reverse_mapping[old_name] = new
                    self._renamed_values.add(new)
                    self._rename_log.append((old_name, new))
                    break
            else:
                 return old_name
        return self.mapping[old_name]
    def save_rename_log(self, filepath):
        with open(filepath + '.renamelog', 'w', encoding='utf-8') as f:
            for old, new in self._rename_log:
                f.write(f"{old} -> {new}\n")

    def visit_Module(self, node):
        """Reserve bindings before traversal so order cannot split def/use.

        Imports often textually follow the functions that use them (the use is
        valid because the call happens after import). Reserving an import only
        when its statement is reached is then too late: the earlier use has
        already been renamed and the binding never catches up. The same module
        pre-pass records module-scope bindings for the `global` builtin-shadow
        distinction in visit_Global.
        """
        self._module_bindings = _module_bound_names(node)
        for sub in ast.walk(node):
            if isinstance(sub, ast.Import):
                for alias in sub.names:
                    self.reserved.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    if alias.name != "*":
                        self.reserved.add(alias.asname or alias.name)
        self.generic_visit(node)
        return node

    def visit_FunctionDef(self, node):
        # A nested `def` keeps its name (closures are preserved by design), so
        # its name must be RESERVED as well -- otherwise a reference to it in an
        # enclosing scope is renamed while the definition is not. `slots_getstate`
        # and `slots_setstate` are nested inside `_make_getstate_setstate` and
        # returned as a pair; the return was renamed, the defs were not.
        if getattr(self, '_func_depth', 0) > 0:
            self.reserved.add(node.name)
        old_function = self.current_function
        self.current_function = node.name
        if node.name not in self.protected_functions and not node.name.startswith("__") and not node.name.startswith("_") and node.name not in self.reserved:
            # V10 super() fix: zero-arg super() and method overrides depend
            # on the METHOD NAME surviving (override dispatch + implicit
            # __class__ cell). Never rename a method defined inside a class
            # body — track nesting via a depth counter (module-level
            # functions still rename; nested closures keep names too,
            # conservative and safe).
            # V10 internal-rename (opt-in): proven-internal methods
            # (allow_internal_rename set, from find_internal_methods)
            # DO rename — the proof guarantees every use rewrites too.
            _depth = getattr(self, '_class_depth', 0)
            _is_method = _depth > 0
            _allowed = node.name in getattr(self, 'allow_internal_rename', set())
            if not _is_method or _allowed:
                node.name = self.get_new_name(node.name)
        # V10 kwargs fix: parameter names are call-site contracts. Unless
        # rename_params is explicitly enabled (whole-program builds only),
        # record this function's params as NO-RENAME for the Store AND
        # Load paths below, and leave the definition's arg nodes alone.
        _param_names = set()
        if not getattr(self, 'rename_params', False):
            _param_names = {a.arg for a in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs)}
            if node.args.vararg is not None:
                _param_names.add(node.args.vararg.arg)
            if node.args.kwarg is not None:
                _param_names.add(node.args.kwarg.arg)
        # Visit default VALUES first, before this function's parameters are in
        # scope. A default is evaluated in the ENCLOSING scope, before the
        # parameter exists, so `def prop(self, i=i)` inside `for i in ...` must
        # rename the right-hand i with the outer mapping. Doing this after
        # _local_params is set meant visit_Name skipped it as a parameter and the
        # default kept a spelling the loop no longer binds (round 195 instrumented
        # the guard and found param=True for exactly that name).
        for _d in list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None]:
            self.visit(_d)
        _prev_params = getattr(self, '_local_params', None)
        _accum = set(_prev_params) if _prev_params else set()
        _accum.update(_param_names)
        self._local_params = _accum
        _prev_fdepth = getattr(self, '_func_depth', 0)
        self._func_depth = _prev_fdepth + 1
        self._param_stack.append(set(_param_names))
        try:
            self.generic_visit(node)
        finally:
            self._param_stack.pop()
            self._func_depth = _prev_fdepth
            self._local_params = _prev_params
            self.current_function = old_function
        return node
        # Default argument VALUES are ordinary expressions evaluated in the
        # enclosing scope and must be renamed with everything else. The names
        # are not: parameter names are call-site contracts. `def prop(self, i=i)`
        # inside `for i in ...` is the closure-in-a-loop idiom, and leaving its
        # default unrenamed made it reference a name the loop no longer binds.
        # Found on attrs/_make.py. `ast.arg` has no `default` -- defaults live
        # on `node.args`, which is why visiting them from visit_arg raised
        # AttributeError.


    def _visit_comp(self, node):
        """Track comprehension nesting so the class-body Store guard ignores it."""
        prev = getattr(self, '_comp_depth', 0)
        self._comp_depth = prev + 1
        try:
            self.generic_visit(node)
        finally:
            self._comp_depth = prev
        return node

    def visit_ListComp(self, node):
        return self._visit_comp(node)

    def visit_SetComp(self, node):
        return self._visit_comp(node)

    def visit_DictComp(self, node):
        return self._visit_comp(node)

    def visit_GeneratorExp(self, node):
        return self._visit_comp(node)

    def visit_ClassDef(self, node):
        # A NESTED class keeps its name. Its only access path is as an attribute
        # of the enclosing class (`ClassProps.Hashability`), and visit_Attribute
        # never renames attribute names -- so renaming the nested definition
        # alone makes every access miss. Found on attrs/_make.py, where
        # `class Hashability(enum.Enum)` sits inside `class ClassProps` and is
        # read as `ClassProps.Hashability.HASHABLE`.
        _nested = getattr(self, "_class_depth", 0) > 0
        if (not _nested and node.name not in self.reserved
                and not node.name.startswith("__") and not node.name.startswith("_")):
            node.name = self.get_new_name(node.name)
        # Reserve every name the class body binds. A class-body Store is already
        # left unrenamed (instance attributes are read via `self.kind`, which
        # never renames). But a class-level name can also be read as a BARE Name:
        # an enum member referenced as `Hashability`, or a class constant used as
        # a value. Those Loads were renamed while the declaration was not, giving
        # "type object ... has no attribute 'Hashability'". Reserving keeps both
        # legs in step; class constants then keep their spelling, which loses
        # little since they are reachable by name anyway.
        for _stmt in node.body:
            if isinstance(_stmt, ast.Assign):
                for _tgt in _stmt.targets:
                    for _n in ast.walk(_tgt):
                        if isinstance(_n, ast.Name) and isinstance(_n.ctx, ast.Store):
                            self.reserved.add(_n.id)
            elif isinstance(_stmt, ast.AnnAssign) and isinstance(_stmt.target, ast.Name):
                self.reserved.add(_stmt.target.id)
        # Reserve class-body names so a Load that refers to a class-level alias
        # (`getheaders = getlist`) keeps its spelling -- BUT ONLY when the opt-in
        # internal rename is inactive. `internal_rename` exists precisely to
        # rename proven-internal methods, so an unconditional reservation makes
        # that flag a no-op for its own target (round 214/215: 3 tests failed,
        # round 210's fix was reverted for exactly that).
        if not getattr(self, 'allow_internal_rename', None):
            _class_bound = set()
            for _stmt in node.body:
                if isinstance(_stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    _class_bound.add(_stmt.name)
            if _class_bound:
                _saved = self.reserved
                self.reserved = set(_saved) | _class_bound
                try:
                    _prev_depth = getattr(self, '_class_depth', 0)
                    self._class_depth = _prev_depth + 1
                    self.generic_visit(node)
                    self._class_depth = _prev_depth
                finally:
                    self.reserved = _saved
                return node
        _prev_depth = getattr(self, '_class_depth', 0)
        self._class_depth = _prev_depth + 1
        self.generic_visit(node)
        self._class_depth = _prev_depth
        return node

    def visit_Name(self, node):
        if self.current_function in self.protected_functions:
            return node
        # V10 kwargs fix: names bound as function parameters are
        # call-site contracts — skip them on BOTH Store and Load paths
        # (the _local_params set is built per-FunctionDef above).
        _params = getattr(self, '_local_params', None)
        if _params is not None and node.id in _params:
            return node
        # Class-body attribute stores (e.g. `kind = "box"` directly in a
        # class body) are read back via attribute access (`self.kind`),
        # which NEVER renames — so the Store must not rename either, or
        # def/use desync into AttributeError. Applies only to direct
        # class-body statements (inside a class, outside any function;
        # method locals still rename). Bare loads in methods that would
        # only resolve via class attrs raise NameError identically
        # before/after (no behavior change).
        if (isinstance(node.ctx, (ast.Store, ast.Del))
                and getattr(self, '_class_depth', 0) > 0
                and getattr(self, '_func_depth', 0) == 0
                # A comprehension gives its target its OWN scope. `{name for
                # name in ...}` inside a class body is not a class attribute, and
                # the guard was skipping the Store while renaming the Load in the
                # element expression -- the exact desync it exists to prevent.
                # Found on attrs/_make.py line 2536, where the target stayed
                # `name` and the body used `_nx_b06893`.
                and getattr(self, '_comp_depth', 0) == 0):
            return node
        if isinstance(node.ctx, (ast.Store, ast.Del)) and getattr(self, '_comp_depth', 0) > 0:
            pass  # comprehension target: rename it with its uses
        if isinstance(node.ctx, (ast.Load, ast.Store, ast.Del)) and not node.id.startswith("__") and not node.id.startswith("_") and node.id not in self.reserved:
            node.id = self.get_new_name(node.id)
        return node
    def visit_arg(self, node):
        if self.current_function in self.protected_functions:
            return node
        # V10 kwargs fix: keyword argument NAMES are part of the call
        # contract (f(1, c=2), dict(a=1), keyword-only args, **kwargs).
        # Renaming a parameter without rewriting every call site breaks
        # binding. The renamer has no whole-program call graph here, so
        # parameter names are NEVER renamed — only locals/globals are.
        return node
    def visit_keyword(self, node):
        # V10 kwargs fix (part 2): keyword ARGUMENT names at call sites
        # (f(1, c=2), dict(a=1)) are resolved against parameter names at
        # runtime — renaming them breaks binding exactly like renaming
        # visit_arg definitions. NEVER rename keyword.arg (None = **kwargs
        # splash, nothing to rename).
        #
        # But the VALUE must still be visited: returning early left every use
        # inside a keyword argument unrenamed while its import binding was
        # renamed, so `stop=isqrt(n)` referenced an unbound `isqrt`. arg is a
        # plain string, not a Name, so generic_visit cannot touch it.
        self.generic_visit(node)
        return node
    def visit_ExceptHandler(self, node):
        # Binding/use consistency: `except E as name` binds `name`, and
        # uses inside the handler are renamed via visit_Name — so the
        # binding MUST rename identically or the handler breaks. Params
        # are never renamed (call-site contracts), so a handler name
        # colliding with a param keeps its spelling (uses are skipped
        # as params too, staying consistent).
        if node.name:
            _params = getattr(self, '_local_params', None) or set()
            if node.name not in self.reserved and node.name not in _params:
                node.name = self.get_new_name(node.name)
        self.generic_visit(node)
        return node
    def visit_MatchAs(self, node):
        # Same binding/use contract as ExceptHandler: pattern-captured
        # names (case [x], case {"k": y}, case [*rest]) must rename
        # identically to their uses, or skip when colliding with params.
        if node.name:
            _params = getattr(self, '_local_params', None) or set()
            if node.name not in self.reserved and node.name not in _params:
                node.name = self.get_new_name(node.name)
        self.generic_visit(node)
        return node
    def visit_MatchStar(self, node):
        if node.name:
            _params = getattr(self, '_local_params', None) or set()
            if node.name not in self.reserved and node.name not in _params:
                node.name = self.get_new_name(node.name)
        self.generic_visit(node)
        return node
    def visit_MatchMapping(self, node):
        if node.rest:
            _params = getattr(self, '_local_params', None) or set()
            if node.rest not in self.reserved and node.rest not in _params:
                node.rest = self.get_new_name(node.rest)
        self.generic_visit(node)
        return node
    def visit_Lambda(self, node):
        # Lambda parameters are bindings: uses in the body must agree.
        # visit_arg never renames defs, so record lambda params as
        # no-rename (mirrors the FunctionDef _local_params contract).
        _prev_params = getattr(self, '_local_params', None)
        _accum = set(_prev_params) if _prev_params else set()
        for a in list(node.args.posonlyargs) + list(node.args.args) + list(node.args.kwonlyargs):
            _accum.add(a.arg)
        if node.args.vararg is not None:
            _accum.add(node.args.vararg.arg)
        if node.args.kwarg is not None:
            _accum.add(node.args.kwarg.arg)
        self._local_params = _accum
        _fd = getattr(self, '_func_depth', 0)
        self._func_depth = _fd + 1
        self.generic_visit(node)
        self._local_params = _prev_params
        self._func_depth = _fd
        return node
    def visit_Nonlocal(self, node):
        if self.current_function in self.protected_functions:
            return node
        # A `nonlocal` target must match a binding in an ENCLOSING scope, and
        # this renamer does not rename parameters -- so renaming the declaration
        # alone desynchronises the pair ("no binding for nonlocal"). A builtin
        # NAME is not special here: `nonlocal copyright` is valid only when an
        # enclosing scope really binds `copyright`, and that binding is renamed
        # through the same mapping. Keeping only the declaration verbatim split
        # exactly that pair.
        # A nonlocal target is either (a) a parameter of an ENCLOSING
        # function - parameters are never renamed, so the declaration must
        # stay verbatim or the pair desynchronises ("no binding for
        # nonlocal") - or (b) a renamed local, where the declaration must
        # use the SAME new name the binding got (get_new_name caches it).
        # Only the enclosing scopes count: a sibling function's parameter
        # of the same name must not keep this declaration verbatim.
        enclosing_params: set[str] = set()
        stack = getattr(self, '_param_stack', [])
        for _params in stack[:-1]:
            enclosing_params |= _params
        kept = set()
        for n in node.names:
            if n in self.reserved or n in enclosing_params:
                kept.add(n)
        node.names = [n if n in kept else self.get_new_name(n) for n in node.names]
        return node
    def visit_Global(self, node):
        if self.current_function in self.protected_functions:
            return node
        # Global targets that correspond to module-level bindings MUST be
        # renamed: module-level names are renamed, so the declaration has to
        # follow or `global COUNT` stops matching `COUNT = 0`. A builtin name
        # with NO module-level binding is different: `global copyright` may be
        # used only to read builtins.copyright, and inventing a new global for
        # it turns that read into NameError. The module pre-pass supplies the
        # binding set used for that distinction.
        module_bindings = getattr(self, '_module_bindings', set())
        new_names = []
        for n in node.names:
            if hasattr(builtins, n) and n not in module_bindings:
                # The declaration must be visited before any use of the same
                # name in this function (Python rejects use-before-global), so
                # reserving here also keeps those later Loads on the builtin.
                self.reserved.add(n)
                new_names.append(n)
            else:
                new_names.append(self.get_new_name(n))
        node.names = new_names
        return node
    def visit_Import(self, node):
        """Reserve plain imports the same way as `from` imports.

        `import numbers` binds `numbers`; renaming that binding while the
        module-level uses keep their spelling (or the reverse) leaves the
        module referencing a name nothing binds. The `numbers` module hit this
        as `_nx_...Real` in external/median_low.
        """
        for alias in node.names:
            if alias.asname:
                self.reserved.add(alias.asname)
            else:
                self.reserved.add(alias.name.split(".")[0])
        return node
    def visit_ImportFrom(self, node):
        """Reserve imported names so their uses are not renamed either.

        The renamer rewrites module-level USES but not module-level bindings, so
        an imported name was caught in between: `from sys import hexversion`
        kept its binding while `if hexversion >= ...` was renamed, and the
        module raised NameError at import. Renaming the alias instead made the
        opposite inconsistency: a `try/except ImportError` fallback that rebinds
        the same name kept the original spelling.

        Reserving the name is the only rule that is consistent in both cases:
        the binding and every use keep their spelling, and the module runs.
        """
        for alias in node.names:
            bound = alias.asname or alias.name
            if bound != "*":
                self.reserved.add(bound)
        return node
    def visit_AsyncFunctionDef(self, node):
        # Same policy as FunctionDef (async methods preserve by default,
        # rename only when proven internal + opted in).
        return self.visit_FunctionDef(node)
    def visit_Attribute(self, node):
        # V10 internal-rename: attribute uses (self.m / obj.m) rewrite
        # consistently ONLY for proven-internal names; everything else is
        # left untouched (external API / third-party attributes safe).
        self.generic_visit(node)
        try:
            _allowed = node.attr in getattr(self, 'allow_internal_rename', set())
        except Exception:
            _allowed = False
        if _allowed and node.attr not in self.reserved:
            try:
                node.attr = self.get_new_name(node.attr)
            except Exception:
                pass
        return node
class StringLiteralObfuscator(ast.NodeTransformer):
    # Hardening A1a: ChaCha20-AEAD is the default string mode; the legacy
    # single-byte XOR path (key literal shipped inline) is explicit
    # opt-in only via mode="xor"/"legacy" or {"string_crypto": "xor"}.
    # Per-string nonces (secrets.token_bytes) make every build unique;
    # tampered seals raise ValueError at runtime.
    def __init__(self, mode="chacha20", allowlist=None, string_key=None,
                 kek_env=None, part_prefix=None, ascii_ids=False):
        self.string_table = {}
        self.generated_vars = set()
        # NATIVE BUILDS NEED ASCII IDENTIFIERS ONLY (measured 2026-11-20).
        # The decoder helper and the string-table global were the last two
        # non-ASCII names in an otherwise ASCII payload, and Cython's latin-1
        # intermediate stream on the farm runners rejected them. The flag is
        # per-instance, not process-global, so a pure-Python build in the same
        # interpreter keeps its babel names.
        self._ascii_ids = bool(ascii_ids)
        self.decoder_name = self._generate_babel_name()
        self.xor_key = secrets.randbelow(255) + 1
        self._chacha_key = None
        self._allowlist = list(allowlist) if allowlist else []
        # Hardening A2.1: the build hands in its per-build payload-part
        # token so "<token><i>" globals stay plaintext.  Legacy "_NX_PART_"
        # is still honoured (default + explicit) so the sentinel contract
        # documented in string_crypto stays valid for external callers.
        self._part_prefix = part_prefix or "_NX_PART_"
        # Hardening A1c (opt-in): kek_env names an env var holding a hex
        # shard; seals bind to KDF(build_key, shard) and the stub fails
        # closed without it. Build-time read fails loud when absent.
        # Errors here must NOT fall back to weaker modes silently.
        self._kek_env = kek_env
        requested = mode
        try:
            from obfuscator.string_crypto import (
                LEGACY_MODE as _LEGACY, normalize_mode as _norm_mode)
            self.mode = _norm_mode(mode) if mode else _LEGACY
        except Exception:
            self.mode = "xor"
        if self.mode == "chacha20":
            try:
                from obfuscator.string_crypto import make_session as _mk
                self._session = _mk(string_key, kek_env=kek_env)
                self._chacha_key = self._session["key"]
            except SystemExit:
                raise
            except Exception as _cc_exc:
                # The operator asked for ChaCha20 string sealing. A silent
                # downgrade to XOR (weaker, inline key) is a confidentiality
                # regression; fail the build and let them choose.
                raise SystemExit(
                    "chacha20 string sealing requested but session setup "
                    "failed: %s" % (_cc_exc,))
            del requested
        else:
            self._session = None
    def _generate_babel_name(self):
        return get_random_var_name("STR_DEC",
                                   ascii_only=self._ascii_ids)
    def visit_JoinedStr(self, node):
        node.values = [self.visit(v) if isinstance(v, ast.FormattedValue) else v for v in node.values]
        return node
    def visit_FormattedValue(self, node):
        return self.generic_visit(node)
    def _xor_encode(self, s):
        encoded = ''.join(chr(ord(c) ^ self.xor_key) for c in s)
        return encoded[::-1]
    def visit_Compare(self, node):
        """Leave `__name__ == "<name>"` a literal comparison.

        The module guard is the one string comparison the IR backend can
        decide at compile time: irgen compiles ``__name__`` to the same
        literal, so both operands stay constant and fold.  Sealing the
        right-hand literal (what this pass does to every other string)
        turns it into a runtime string handle, and the LLVM lowering has
        no string comparison at all -- it refused the artifact build with
        "string literal used as a value".
        """
        left = node.left
        if isinstance(left, ast.Name) and left.id == "__name__":
            node.comparators = [
                c if isinstance(c, ast.Constant) and isinstance(c.value, str)
                else self.visit(c)
                for c in node.comparators
            ]
            node.left = self.visit(left)
            return node
        return self.generic_visit(node)
    def visit_MatchValue(self, node):
        """Never rewrite a string that is a match PATTERN.

        A constant pattern matches a value; replace the constant with an encoded
        lookup and the pattern becomes a CAPTURE, binding a name instead. Two
        alternatives then bind different names and CPython rejects the module:

            case 'normal' | 'gauss':     ->  case _n(A) | _n(B):  SyntaxError

        match patterns are not ordinary constants, so they are excluded here
        rather than repaired later.
        """
        return node

    def visit_MatchSingleton(self, node):
        return node

    def visit_Constant(self, node):
        # BYTES literals were never encrypted (benchmark 2026-11-17,
        # DeepSeek V4.1 Flash layer ablation): `SIGNING_SALT = b'wh-salt-...'`
        # survived every arm including `full`, because this visitor only
        # matched `str`.  Salts, HMAC keys and byte secrets are exactly the
        # constants worth hiding, so bytes are sealed too: the payload is
        # hex-encoded, sealed like a string, and rebuilt with
        # bytes.fromhex(<decoder>(seal)) at run time.
        if isinstance(node.value, bytes) and 2 <= len(node.value) <= 200000:
            return self._seal_bytes(node)
        if isinstance(node.value, str) and len(node.value) >= 2 and len(node.value) <= 200000:
            if node.value.startswith(self._part_prefix): return node
            if node.value.startswith("_NX_PART_"): return node
            if "PLACEHOLDER" in node.value: return node
            if "SENTINEL" in node.value: return node
            if "__NX_STR_KEY_" in node.value: return node
            if "__NX_STR_TABLE_" in node.value: return node
            original = node.value
            if getattr(self, "mode", "xor") == "chacha20" and self._session is not None:
                # ChaCha20 path: allowlisted strings stay plaintext (additive).
                try:
                    from obfuscator.string_crypto import is_allowlisted as _allowed
                    if _allowed(original, self._allowlist, extra_prefixes=(self._part_prefix,)):
                        return node
                except Exception:
                    pass
                try:
                    seal = self._session["encrypt"](original, self._allowlist)
                except Exception as exc:
                    # Fail closed: an encryption error must never ship the
                    # string as silent plaintext -- the artifact is weaker
                    # than requested and the log said nothing.  Content is
                    # deliberately not included (it may be the secret).
                    raise RuntimeError(
                        "string sealing failed (len=%d) -- refusing "
                        "plaintext fallback" % len(original)) from exc
                if seal is None:
                    return node
                if original in self.string_table:
                    var_name = self.string_table[original]
                else:
                    var_name = self._generate_babel_name()
                    self.string_table[original] = var_name
                node._nx_chacha_seal = seal
                return ast.Call(
                    func=ast.Name(id=self.decoder_name, ctx=ast.Load()),
                    args=[ast.Name(id=var_name, ctx=ast.Load())],
                    keywords=[]
                )
            if original in self.string_table:
                var_name = self.string_table[original]
            else:
                var_name = self._generate_babel_name()
                self.string_table[original] = var_name
            return ast.Call(
                func=ast.Name(id=self.decoder_name, ctx=ast.Load()),
                args=[ast.Name(id=var_name, ctx=ast.Load())],
                keywords=[]
            )
        return node
    def _seal_bytes(self, node):
        """Seal a bytes literal; rebuild it with bytes.fromhex at run time."""
        raw = node.value
        hexed = raw.hex()
        if len(hexed) > 200000:
            return node
        # The seal is a str; reuse the string table so identical byte
        # literals share one entry.
        if getattr(self, "mode", "xor") == "chacha20" and self._session is not None:
            try:
                from obfuscator.string_crypto import is_allowlisted as _allowed
                if _allowed(hexed, self._allowlist,
                            extra_prefixes=(self._part_prefix,)):
                    return node
            except Exception:
                pass
            try:
                seal = self._session["encrypt"](hexed, self._allowlist)
            except Exception as exc:
                raise RuntimeError(
                    "bytes sealing failed (len=%d) -- refusing "
                    "plaintext fallback" % len(hexed)) from exc
            if seal is None:
                return node
        else:
            seal = None
        if hexed in self.string_table:
            var_name = self.string_table[hexed]
        else:
            var_name = self._generate_babel_name()
            self.string_table[hexed] = var_name
        if seal is not None:
            node._nx_chacha_seal = seal
        return ast.Call(
            func=ast.Attribute(
                value=ast.Name(id="bytes", ctx=ast.Load()),
                attr="fromhex", ctx=ast.Load()),
            args=[ast.Call(
                func=ast.Name(id=self.decoder_name, ctx=ast.Load()),
                args=[ast.Name(id=var_name, ctx=ast.Load())],
                keywords=[])],
            keywords=[])

    def visit_Str(self, node):
        return self.visit_Constant(ast.Constant(value=node.s))
    def get_preamble(self):
        # GAP #55: ChaCha20 mode emits the self-contained AEAD stub; the
        # legacy XOR preamble is preserved verbatim in _get_xor_preamble.
        if getattr(self, "mode", "xor") == "chacha20" and self._session is not None:
            # Line audit LA-213: two fail-open paths lived here. If the AEAD
            # stub emission raised, the method silently returned the XOR
            # preamble — the operator asked for authenticated encryption and
            # got repeating-XOR obfuscation with no signal. And if one entry's
            # encryption raised, the ``except: pass`` skipped its emission
            # while the transformed call sites still referenced the variable,
            # guaranteeing a NameError in the artifact. Both are now fail
            # closed: a requested security mode either holds or the build
            # fails loudly.
            try:
                from obfuscator.string_crypto import (
                    emit_decoder_source as _emit, is_allowlisted as _allowed)
                stub = _emit(self.decoder_name, self._chacha_key,
                             kek_env=getattr(self, "_kek_env", None))
            except Exception as exc:
                raise RuntimeError(
                    "chacha20 string protection was requested but the AEAD "
                    "decoder stub could not be emitted — refusing to "
                    "downgrade silently to XOR: %s" % (exc,)) from exc
            lines = [stub]
            for original, var_name in self.string_table.items():
                if _allowed(original, self._allowlist, extra_prefixes=(self._part_prefix,)):
                    continue
                try:
                    seal = self._session["encrypt"](original, self._allowlist)
                except Exception as exc:
                    raise RuntimeError(
                        "string-table entry encryption failed for a variable "
                        "the transformed code still references (%s) — refusing "
                        "to emit a dangling artifact" % (var_name,)) from exc
                if seal is None:
                    raise RuntimeError(
                        "string-table entry encryption returned no seal for "
                        "%s while the transformed code references it — "
                        "refusing to emit a dangling artifact" % (var_name,))
                lines.append(f"{var_name} = '{seal}'")
            return '\n'.join(lines)
        return self._get_xor_preamble()
    def _get_xor_preamble(self):
        lines = []
        lines.append(f"def {self.decoder_name}(_s):")
        lines.append("    try:")
        lines.append("        _b = bytes.fromhex(_s)")
        lines.append("    except ValueError:")
        lines.append("        _a = ''")
        lines.append("        for _i in range(65, 91): _a += chr(_i)")
        lines.append("        for _i in range(97, 123): _a += chr(_i)")
        lines.append("        for _i in range(48, 58): _a += chr(_i)")
        lines.append("        _a += '+/'")
        lines.append("        _v = 0; _n = 0; _r = []")
        lines.append("        for _x in _s.rstrip('='):")
        lines.append("            _i = _a.find(_x)")
        lines.append("            if _i >= 0:")
        lines.append("                _v = (_v << 6) | _i")
        lines.append("                _n += 6")
        lines.append("                if _n >= 8:")
        lines.append("                    _n -= 8")
        lines.append("                    _r.append((_v >> _n) & 0xFF)")
        lines.append("        try:")
        lines.append("            _b = bytes.fromhex(bytes(_r).decode('ascii'))")
        lines.append("        except (ValueError, UnicodeDecodeError):")
        lines.append("            return _s")
        lines.append(f"    return bytes([_c ^ {self.xor_key} for _c in _b[::-1]]).decode()")
        for original, var_name in self.string_table.items():
            try:
                enc_bytes = bytes([b ^ self.xor_key for b in original.encode('utf-8')])
                hex_safe = enc_bytes[::-1].hex()
                lines.append(f"{var_name} = '{hex_safe}'")
            except Exception: pass
        return '\n'.join(lines)
class BuiltinAliaser(ast.NodeTransformer):
    # MEASURED C-LEGAL POOL (2026-11-20), shared with
    # utils.C_LEGAL_BABEL_RANGES: these identifiers are compiled into the
    # Cython blob, and clang rejects many XID characters inside C
    # identifiers -- "character <U+XXXX> not allowed in an identifier" --
    # which made the blob build FLAKY: a random draw with an illegal
    # character failed the whole native build, a legal one compiled. See
    # the constant's comment in core/utils.py for the measurement.
    BABEL_RANGES = C_LEGAL_BABEL_RANGES
    BUILTINS_TO_ALIAS = [
        'print', 'str', 'int', 'float', 'bool', 'list', 'dict', 'set', 'tuple',
        'len', 'range', 'enumerate', 'zip', 'map', 'filter', 'sorted', 'reversed',
        'min', 'max', 'sum', 'abs', 'round', 'pow', 'divmod',
        'chr', 'ord', 'hex', 'oct', 'bin', 'ascii', 'repr',
        'type', 'isinstance', 'issubclass', 'callable', 'hasattr', 'getattr', 'setattr', 'delattr',
        'open', 'input', 'eval', 'exec', 'compile', 'globals', 'locals', 'vars', 'dir',
        'id', 'hash', 'object', 'super', 'property', 'classmethod', 'staticmethod',
        'bytes', 'bytearray', 'memoryview', 'format', 'slice', 'iter', 'next',
        'any', 'all', 'complex', 'frozenset', 'Exception', 'ValueError', 'TypeError',
        'KeyError', 'IndexError', 'AttributeError', 'RuntimeError', 'StopIteration',
    ]
    def __init__(self):
        self.alias_map = {}
        self.generated_names = set()
        self._shadowed_names = set()
        for builtin in self.BUILTINS_TO_ALIAS:
            self.alias_map[builtin] = self._generate_babel_name()

    def visit_Module(self, node):
        # Aliasing is valid only for references that really resolve to the
        # builtin. A payload may shadow `str`/`len`/... in any scope; rewriting
        # those loads to a captured builtin changes the callee. Conservatively
        # disable that builtin's alias for the whole module.
        self._shadowed_names = _all_bound_names(node) & set(self.alias_map)
        return self.generic_visit(node)
    def _generate_babel_char(self):
        for _ in range(20):
            r_start, r_end = random.choice(self.BABEL_RANGES)
            char = chr(random.randint(r_start, r_end))
            if ("_" + char).isidentifier() and char.isprintable():
                return char
        return random.choice(['变', '関', 'ה', 'Д', 'Σ', '한', 'ก', 'က'])
    def _generate_babel_name(self):
        while True:
            name = "_nixon_"
            for _ in range(random.randint(6, 10)):
                name += self._generate_babel_char()
            if name not in self.generated_names:
                self.generated_names.add(name)
                return name
    def visit_Name(self, node):
        if (isinstance(node.ctx, ast.Load) and node.id in self.alias_map
                and node.id not in self._shadowed_names):
            node.id = self.alias_map[node.id]
        return node
    def get_preamble(self):
        lines = []
        for builtin, alias in self.alias_map.items():
            lines.append(f"{alias} = {builtin}")
        return '\n'.join(lines)
class VariableCapture(ast.NodeVisitor):
    def __init__(self, function_node):
        self.defined_in_function = set()
        self.used_in_function = set()
        self.nonlocal_vars = set()
        self.global_vars = set()
        self.params = set()
        if hasattr(function_node, 'args'):
            _a = function_node.args
            for arg in list(_a.posonlyargs) + list(_a.args) + list(_a.kwonlyargs):
                self.params.add(arg.arg)
            if _a.vararg is not None:
                self.params.add(_a.vararg.arg)
            if _a.kwarg is not None:
                self.params.add(_a.kwarg.arg)
        for node in ast.walk(function_node):
            if isinstance(node, ast.Nonlocal):
                self.nonlocal_vars.update(node.names)
            elif isinstance(node, ast.Global):
                self.global_vars.update(node.names)
            elif isinstance(node, ast.Name):
                if isinstance(node.ctx, (ast.Store, ast.Del)):
                    self.defined_in_function.add(node.id)
                elif isinstance(node.ctx, ast.Load):
                    self.used_in_function.add(node.id)
    def get_external_vars(self, code_block):
        block_defines = set()
        block_uses = set()
        for node in ast.walk(code_block):
            if isinstance(node, ast.Name):
                if isinstance(node.ctx, (ast.Store, ast.Del)):
                    block_defines.add(node.id)
                elif isinstance(node.ctx, ast.Load):
                    block_uses.add(node.id)
        external = block_uses - block_defines
        accessible = (self.defined_in_function | self.params | self.nonlocal_vars | self.global_vars)
        return external & accessible
class ASTMutator(ast.NodeTransformer):
    def __init__(self, junk_enabled=True):
        self.funcs = []
        self.junk_counter = 0
        # Junk/sandbox interleaving is governed by the caller's
        # enhanced_junk flag (O0 disables it; the O0-identity contract
        # requires byte-stable output when all transforms are off).
        # Default True preserves legacy always-on behavior.
        self.junk_enabled = junk_enabled
    def visit_Module(self, node):
        # Semantic-preservation rule: original statements keep their
        # relative order. Moving FunctionDefs after executable statements
        # breaks definition-before-use (module-level calls/constants);
        # shuffling defs breaks decorator/default-arg forward references.
        # Only pure junk may be INTERLEAVED; sandbox checks (may exit)
        # are appended after user statements, before __main__ guards.
        main_blocks = []
        others = []
        for n in node.body:
            is_main = False
            if isinstance(n, ast.If):
                try:
                    if isinstance(n.test, ast.Compare):
                        if isinstance(n.test.left, ast.Name) and n.test.left.id == "__name__":
                             if len(n.test.comparators) > 0 and isinstance(n.test.comparators[0], ast.Constant) and n.test.comparators[0].value == "__main__":
                                 is_main = True
                except Exception: pass
            if is_main:
                main_blocks.append(n)
            else:
                others.append(n)
        new_body = []
        for stmt in others:
            new_body.append(stmt)
            if not self.junk_enabled:
                continue
            r = random.random()
            if r < 0.2:
                new_body.append(self._generate_dead_code())
            elif r > 0.8:
                new_body.extend(self._generate_sandbox_check())
        node.body = new_body + main_blocks
        return node
    def _generate_dead_code(self):
        self.junk_counter += 1
        target = random.randint(0, 1000)
        mask = random.randint(0, 1000)
        check_val = target ^ mask
        test = ast.Compare(left=ast.BinOp(left=ast.Constant(value=check_val), op=ast.BitXor(), right=ast.Constant(value=mask)),ops=[ast.NotEq()],comparators=[ast.Constant(value=target)])
        return ast.If(test=test, body=[ast.Pass()], orelse=[])

    def _generate_sandbox_check(self):
        source = """
try:
    if (__import__('uuid').getnode() >> 24) in [0x000569, 0x000c29, 0x001c14, 0x005056, 0x080027, 0x00155d, 0x525400]:
        __import__('sys').exit()
except Exception: pass
try:
    if __import__('multiprocessing').cpu_count() < 2:
        __import__('sys').exit()
except Exception: pass
"""
        return ast.parse(source).body

class OpaquePredicateInjector(ast.NodeTransformer):
    def __init__(self):
        self.inject_count = 0
        self.predicates = [
            lambda: self._math_predicate_1(),
            lambda: self._math_predicate_2(),
            lambda: self._math_predicate_3(),
            lambda: self._math_predicate_fermat(),
            lambda: self._math_predicate_quadratic(),
            lambda: self._math_predicate_modular(),
            lambda: self._math_predicate_ec(),
            lambda: self._math_predicate_modexp(),
            lambda: self._math_predicate_poly3(),
            lambda: self._math_predicate_involution(),
            lambda: self._math_predicate_factored_mod(),
            lambda: self._math_predicate_sympy_like(),
        ]
    def _math_predicate_1(self):
        x = random.randint(1, 100)
        return ast.Compare(
            # x*(x+1) is the product of two consecutive integers, so it is
            # always even.  The previous form was (x*x + x) % 2 == x % 2,
            # which is false for every odd x -- half of all draws -- and it
            # was used to wrap whole function bodies.
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=x), op=ast.Mult(),
                               right=ast.BinOp(left=ast.Constant(value=x), op=ast.Add(),
                                               right=ast.Constant(value=1))),
                op=ast.Mod(),
                right=ast.Constant(value=2)
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=0)]
        )
    def _math_predicate_2(self):
        x = random.randint(1, 50)
        return ast.Compare(
            left=ast.Compare(
                left=ast.BinOp(left=ast.Constant(value=x), op=ast.BitOr(), right=ast.Constant(value=x)),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=x)]
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=True)]
        )
    def _math_predicate_3(self):
        x = random.randint(2, 20)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=7*x), op=ast.Sub(), right=ast.Constant(value=1)),
                op=ast.Mod(),
                right=ast.Constant(value=7)
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=6)]
        )
    def _math_predicate_fermat(self):
        p = 7
        a = random.randint(2, p-1)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=a), op=ast.Pow(), right=ast.Constant(value=p-1)),
                op=ast.Mod(),
                right=ast.Constant(value=p)
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=1)]
        )
    def _math_predicate_quadratic(self):
        x = random.randint(1, 100)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(
                    left=ast.BinOp(left=ast.Constant(value=x), op=ast.Pow(), right=ast.Constant(value=2)),
                    op=ast.Add(),
                    right=ast.Constant(value=x)
                ),
                op=ast.Mod(),
                right=ast.Constant(value=2)
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=0)]
        )
    def _math_predicate_modular(self):
        n = random.randint(5, 50)
        a = random.randint(10, 100)
        b = random.randint(10, 100)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=a), op=ast.Mult(), right=ast.Constant(value=b)),
                op=ast.Mod(),
                right=ast.Constant(value=n)
            ),
            ops=[ast.Eq()],
            comparators=[ast.BinOp(
                left=ast.BinOp(
                    left=ast.BinOp(left=ast.Constant(value=a), op=ast.Mod(), right=ast.Constant(value=n)),
                    op=ast.Mult(),
                    right=ast.BinOp(left=ast.Constant(value=b), op=ast.Mod(), right=ast.Constant(value=n))
                ),
                op=ast.Mod(),
                right=ast.Constant(value=n)
            )]
        )
    def _math_predicate_ec(self):
        """pow(y, 2, p) == (y * y) % p -- true for every y, by definition.

        The previous version built an elliptic-curve point and compared
        y**2 against (x**3 + b) % p.  That holds only when the derived y is a
        genuine square root, which the fallback did not guarantee, and it was
        false in 200 of 200 samples.  A predicate used to wrap function
        bodies must be true by construction, not by luck.
        """
        p = 65537
        y = random.randint(2, p - 2)
        return ast.Compare(
            # Use the power operator, not a pow() call: injected code must not
            # resolve a builtin name the payload is allowed to shadow.
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=y), op=ast.Pow(),
                               right=ast.Constant(value=2)),
                op=ast.Mod(),
                right=ast.Constant(value=p),
            ),
            ops=[ast.Eq()],
            comparators=[ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=y), op=ast.Mult(),
                               right=ast.Constant(value=y)),
                op=ast.Mod(),
                right=ast.Constant(value=p)
            )]
        )
    def _math_predicate_modexp(self):
        primes = [257, 509, 1021, 2053, 4099, 8209]
        p = random.choice(primes)
        g = random.randint(2, p - 2)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(left=ast.Constant(value=g), op=ast.Pow(),
                               right=ast.Constant(value=p - 1)),
                op=ast.Mod(),
                right=ast.Constant(value=p),
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=1)]
        )
    def _math_predicate_poly3(self):
        """(x^3 - x) % 3 == 0  (always true by Fermat's little theorem for mod 3)"""
        x = random.randint(1, 500)
        x3 = x * x * x
        return ast.Compare(
            left=ast.BinOp(
                left=ast.Constant(value=x3 - x),
                op=ast.Mod(),
                right=ast.Constant(value=3),
            ),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=0)],
        )
    def _math_predicate_involution(self):
        """~(x) == -x - 1  (two's complement identity)"""
        x = random.randint(1, 500)
        return ast.Compare(
            left=ast.UnaryOp(op=ast.Invert(), operand=ast.Constant(value=x)),
            ops=[ast.Eq()],
            comparators=[ast.BinOp(
                left=ast.UnaryOp(op=ast.USub(), operand=ast.Constant(value=x)),
                op=ast.Sub(),
                right=ast.Constant(value=1),
            )]
        )
    def _math_predicate_factored_mod(self):
        """(a^2 - b^2) == (a-b)*(a+b)  (always true)"""
        a = random.randint(10, 200)
        b = random.randint(5, a - 1)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.Constant(value=a * a),
                op=ast.Sub(),
                right=ast.Constant(value=b * b),
            ),
            ops=[ast.Eq()],
            comparators=[ast.BinOp(
                left=ast.Constant(value=a - b),
                op=ast.Mult(),
                right=ast.Constant(value=a + b),
            )]
        )
    def _math_predicate_sympy_like(self):
        """n^n ≡ n (mod 2)  — always true: parity of n^n == parity of n"""
        n = random.randint(1, 50)
        return ast.Compare(
            left=ast.BinOp(
                left=ast.BinOp(
                    left=ast.BinOp(left=ast.Constant(value=n), op=ast.Pow(),
                                   right=ast.Constant(value=n)),
                    op=ast.Mod(),
                    right=ast.Constant(value=2),
                ),
                op=ast.Mod(),
                right=ast.Constant(value=2),
            ),
            ops=[ast.Eq()],
            comparators=[ast.BinOp(
                left=ast.Constant(value=n),
                op=ast.Mod(),
                right=ast.Constant(value=2),
            )]
        )
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        _nonce = random.randint(3, 30)
        if random.random() < 0.60:
            ast.Compare(left=ast.BinOp(left=ast.Constant(value=_nonce * _nonce), op=ast.Mod(), right=ast.Constant(value=_nonce + 1)), ops=[ast.Eq()], comparators=[ast.BinOp(left=ast.Constant(value=_nonce), op=ast.Mod(), right=ast.Constant(value=_nonce + 1))])
            # Dead-branch marker: must NEVER execute. The modular cond
            # above is actually FALSE for 3 <= n <= 30 (n*n % (n+1) = 1,
            # n % (n+1) = n), so the print in `orelse` RUNS — a real
            # output-changing bug (V10-diversity failure). Fix: use a
            # trivially-TRUE nonce-based cond with the marker in `body`
            # and Pass in `orelse` (still per-build unique via _nonce).
            dead = [ast.Expr(value=ast.Call(
                func=ast.Name(id='print', ctx=ast.Load()),
                args=[ast.Constant(value=f"SIG_{_nonce:x}_OK")],
                keywords=[]
            ))]
            _true_cond = ast.Compare(
                left=ast.Constant(value=_nonce),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=_nonce)],
            )
            if node.body:
                node.body.insert(_scope_safe_insert_index(node.body),
                                 ast.If(test=_true_cond, body=[ast.Pass()], orelse=dead))
            
        if len(node.body) > 2 and random.random() < 0.60:
            _has_scope_decl = any(isinstance(ch, (ast.Nonlocal, ast.Global)) for ch in ast.walk(node))
            if not _has_scope_decl:
                pred = random.choice(self.predicates)()
                fake_body = [ast.Pass()]
                # A docstring wrapped inside the opaque if is no longer in
                # first position: f.__doc__ silently becomes None and
                # MetadataStripper can no longer find it.  Keep it outside.
                _body = node.body.copy()
                _doc = None
                if (_body and isinstance(_body[0], ast.Expr)
                        and isinstance(_body[0].value, ast.Constant)
                        and isinstance(_body[0].value.value, str)):
                    _doc = _body[0]
                    _body = _body[1:]
                opaque_if = ast.If(test=pred, body=_body, orelse=fake_body)
                node.body = ([_doc] if _doc is not None else []) + [opaque_if]
                self.inject_count += 1
        return node
class InstructionSubstitutor(ast.NodeTransformer):
    """MBA expression substitution with leveled intensity.

    The historical L1/L2 levels were weakening tiers.  The only supported
    posture is L3: deeper chains (depth up to 5) + compare rewrites always ON.
    The constructor still accepts the level keyword for internal caller
    compatibility, but rejects every value except 3 rather than honouring a
    lower-strength build.
    """
    MBA_LEVELS = (3,)

    def __init__(self, mba_validator=None, level: int = 3):
        if isinstance(level, bool) or level != 3:
            raise ValueError(f"unknown MBA level: {level!r} (valid: 3 only)")
        self.sub_count = 0
        self._mba_validator = mba_validator
        self.level = level

    def _expr_to_binop_funcdef(self, expr: ast.AST) -> ast.FunctionDef:
        ast.Name(id='a', ctx=ast.Load())
        ast.Name(id='b', ctx=ast.Load())
        ret = ast.Return(value=expr)
        args = ast.arguments(
            posonlyargs=[], args=[
                ast.arg(arg="a"), ast.arg(arg="b"),
            ],
            kwonlyargs=[], kw_defaults=[], defaults=[],
        )
        return ast.FunctionDef(
            name="_mba_check", args=args,
            body=[ret], decorator_list=[], returns=None,
        )

    def _maybe_validate_mba(self, original_node: ast.AST,
                            replacement_node: ast.AST,
                            default_return) -> ast.AST:
        if self._mba_validator is None:
            return replacement_node
        orig_func = self._expr_to_binop_funcdef(original_node)
        repl_func = self._expr_to_binop_funcdef(replacement_node)
        valid = self._mba_validator.validate(orig_func, repl_func)
        if valid:
            self.sub_count += 1
            return replacement_node
        else:
            return default_return

    def _chain_depth(self) -> int:
        import random as _r
        if self.level == 1:
            return 1
        if self.level == 3:
            return _r.randint(3, 5)
        return _r.randint(1, 3)

    def _rewrite_gate(self) -> bool:
        import random as _r
        if self.level == 1:
            return _r.random() < 0.30
        if self.level == 3:
            return _r.random() < 0.75
        return _r.random() < 0.47

    def _mba_chain(self, expr: ast.AST, depth: int = 2) -> ast.AST:
        """Wrap an expression in nested MBA identities to make AI simplification harder."""
        current = expr
        for _ in range(depth):
            choice = random.randint(0, 5)
            if choice == 0:
                # identity: x = (x + K) - K
                K = random.randint(1000, 999999)
                current = ast.BinOp(
                    left=ast.BinOp(left=current, op=ast.Add(), right=ast.Constant(value=K)),
                    op=ast.Sub(), right=ast.Constant(value=K),
                )
            elif choice == 1:
                # identity: x = (x ^ K) ^ K
                K = random.randint(100, 999999)
                current = ast.BinOp(
                    left=ast.BinOp(left=current, op=ast.BitXor(), right=ast.Constant(value=K)),
                    op=ast.BitXor(), right=ast.Constant(value=K),
                )
            elif choice == 2:
                # identity: x = ~(~x)
                current = ast.UnaryOp(op=ast.Invert(), operand=ast.UnaryOp(op=ast.Invert(), operand=current))
            elif choice == 3:
                # identity: x = (x & K) | (x & ~K)  (split on bits)
                K = random.randint(1, 999999)
                notK = ast.UnaryOp(op=ast.Invert(), operand=ast.Constant(value=K))
                current = ast.BinOp(
                    left=ast.BinOp(left=current, op=ast.BitAnd(), right=ast.Constant(value=K)),
                    op=ast.BitOr(),
                    right=ast.BinOp(left=current, op=ast.BitAnd(), right=notK),
                )
            elif choice == 4:
                # identity: x = (x | K) & (x | ~K)
                K = random.randint(100, 999999)
                notK = ast.UnaryOp(op=ast.Invert(), operand=ast.Constant(value=K))
                current = ast.BinOp(
                    left=ast.BinOp(left=current, op=ast.BitOr(), right=ast.Constant(value=K)),
                    op=ast.BitAnd(),
                    right=ast.BinOp(left=current, op=ast.BitOr(), right=notK),
                )
            elif choice == 5:
                # identity: x = (x * K) // K  (only if K != 0)
                K = random.randint(2, min(9999, 9999))
                current = ast.BinOp(
                    left=ast.BinOp(left=current, op=ast.Mult(), right=ast.Constant(value=K)),
                    op=ast.FloorDiv(), right=ast.Constant(value=K),
                )
        return current

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if not self._rewrite_gate():
            return node
        if not (isinstance(node.left, ast.Constant) and isinstance(node.left.value, int)):
            return node
        if not (isinstance(node.right, ast.Constant) and isinstance(node.right.value, int)):
            return node
        if isinstance(node.op, ast.Add):
            repl = ast.BinOp(
                left=ast.BinOp(left=node.left, op=ast.BitXor(), right=node.right),
                op=ast.Add(),
                right=ast.BinOp(
                    left=ast.Constant(value=2),
                    op=ast.Mult(),
                    right=ast.BinOp(left=node.left, op=ast.BitAnd(), right=node.right)
                )
            )
            repl = self._mba_chain(repl, depth=self._chain_depth())
            return self._maybe_validate_mba(node, repl, node)
        elif isinstance(node.op, ast.Sub):
            repl = ast.BinOp(
                left=ast.BinOp(left=node.left, op=ast.BitXor(), right=node.right),
                op=ast.Sub(),
                right=ast.BinOp(
                    left=ast.Constant(value=2),
                    op=ast.Mult(),
                    right=ast.BinOp(
                        left=ast.UnaryOp(op=ast.Invert(), operand=node.left),
                        op=ast.BitAnd(),
                        right=node.right
                    )
                )
            )
            repl = self._mba_chain(repl, depth=self._chain_depth())
            return self._maybe_validate_mba(node, repl, node)
        elif isinstance(node.op, ast.Mult):
            if isinstance(node.right, ast.Constant) and node.right.value == 2:
                repl = ast.BinOp(left=node.left, op=ast.LShift(), right=ast.Constant(value=1))
                return self._maybe_validate_mba(node, repl, node)
            elif random.random() < 0.54 and isinstance(node.right, ast.Constant) and isinstance(node.right.value, int):
                v = node.right.value
                # a * v = (a + v)^2 - a^2 - v^2 // 2  when parity permits
                k = random.randint(10, min(999, 999))
                repl = ast.BinOp(
                    left=ast.BinOp(left=ast.Constant(value=k), op=ast.Mult(), right=node.left),
                    op=ast.Add(),
                    right=ast.BinOp(left=node.left, op=ast.Mult(), right=ast.Constant(value=v - k)),
                )
                repl = self._mba_chain(repl, depth=self._chain_depth())
                return self._maybe_validate_mba(node, repl, node)
        return node
    def visit_Compare(self, node):
        self.generic_visit(node)
        import random as _rc
        _cmp_prob = 0.0 if self.level == 1 else (1.0 if self.level == 3 else 0.5)
        if len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq) and _rc.random() < _cmp_prob:
            if isinstance(node.left, ast.Constant) and isinstance(node.left.value, int) \
               and isinstance(node.comparators[0], ast.Constant) and isinstance(node.comparators[0].value, int):
                self.sub_count += 1
                return ast.Compare(
                    left=ast.BinOp(left=node.left, op=ast.BitXor(), right=node.comparators[0]),
                    ops=[ast.Eq()],
                    comparators=[ast.Constant(value=0)]
                )
        return node
def _scope_safe_insert_index(body):
    """Where a new statement may be inserted without breaking a scope declaration.

    `nonlocal x` / `global x` must precede any assignment to x in the same
    function. Injecting junk at index 0 put an assignment ABOVE the declaration
    and produced
      "SyntaxError: name 'count' is assigned to before nonlocal declaration"
    for any closure -- found by isolating --attention-poison on a payload that
    has one. A docstring must also stay first.
    """
    i = 0
    if body and isinstance(body[0], ast.Expr) and isinstance(
            getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
        i = 1
    while i < len(body) and isinstance(body[i], (ast.Nonlocal, ast.Global)):
        i += 1
    return i


def _module_insert_index(body):
    """Where a new statement may be inserted in a MODULE body without breaking
    the two prefix invariants: the docstring must stay first, and every
    ``from __future__ import`` must precede all other statements. Inserting
    above either produced a module that lost its ``__doc__`` or — for future
    imports — would not even compile (line audit LA-217).
    """
    i = 0
    if body and isinstance(body[0], ast.Expr) and isinstance(
            getattr(body[0], "value", None), ast.Constant) and isinstance(body[0].value.value, str):
        i = 1
    while (i < len(body) and isinstance(body[i], ast.ImportFrom)
           and body[i].module == "__future__"):
        i += 1
    return i


class CallGraphObfuscator(ast.NodeTransformer):
    def __init__(self):
        self.func_table = {}
        self._builtin_aliases = {}
        self._shadowed_names = set()
        # The table name is chosen in visit_Module from the input tree, not
        # from a process-global serial.  A global serial made the output depend
        # on how many unrelated generations had run earlier in the same Python
        # process, breaking the same-seed reproducibility contract.
        self.table_var = '_nx_ftable'
        self.func_counter = 0
    @staticmethod
    def _table_name_for(node):
        """First `_nx_ftable*` name not already present in this module tree.

        The transform can run more than once over the same module (a second
        optimisation pass), and two instances both emitting `_nx_ftable` meant
        the later assignment silently replaced the earlier one: a call site
        written for `bytes` then resolved through a table whose entry 0 was
        `sum`, so a key that should have been bytes became an int and the
        artefact died with
          "TypeError: can't concat int to bytes".
        Found by isolating --adaptive; the failure is silent at build time
        because each table is individually well-formed.

        Deriving the suffix from the module being rewritten preserves that
        collision avoidance without process state: the first pass deterministically
        uses `_nx_ftable`; a second pass sees that binding (and its call-site
        loads) in the input and deterministically uses `_nx_ftable_2`, and so
        on. Generated variants are independent modules, so identical names in
        two independent artefacts do not share a namespace.
        """
        occupied = _all_bound_names(node)
        occupied.update(
            n.id for n in ast.walk(node) if isinstance(n, ast.Name))
        serial = 1
        while True:
            suffix = "" if serial == 1 else "_%d" % serial
            candidate = '_nx_ftable' + suffix
            if candidate not in occupied:
                return candidate
            serial += 1
    def visit_Module(self, node):
        # Never indirect a builtin name the payload binds itself: `sum = ...`
        # makes `sum(...)` a user call, not a call to builtins.sum.
        self._shadowed_names = _all_bound_names(node)
        self.table_var = self._table_name_for(node)
        self.generic_visit(node)
        if self.func_table:
            table_items = [
                ast.Tuple(elts=[ast.Constant(value=k), ast.Name(id=v, ctx=ast.Load())], ctx=ast.Load())
                for k, v in self.func_table.items()
            ]
            table_init = ast.Assign(
                targets=[ast.Name(id=self.table_var, ctx=ast.Store())],
                value=ast.Call(
                    func=ast.Name(id='dict', ctx=ast.Load()),
                    args=[ast.List(elts=table_items, ctx=ast.Load())],
                    keywords=[]
                )
            )
            # Emit `_nx_bi_len = len` before the table so the alias resolves.
            # Insertion must respect the docstring/future-import prefix —
            # inserting at 0 broke both invariants (line audit LA-217).
            _mbase = _module_insert_index(node.body)
            for alias, builtin_name in self._builtin_aliases.items():
                # The VALUE must be an attribute access, not a bare Name:
                # a bare Name would be renamed like any local, which is the
                # bug this alias exists to avoid (`_nx_bi_exit = _nx_f24f62`).
                node.body.insert(_mbase, ast.Assign(
                    targets=[ast.Name(id=alias, ctx=ast.Store())],
                    value=ast.Attribute(
                        # __import__("builtins") is the MODULE; __builtins__ is
                        # a dict in a module namespace and has no attributes.
                        value=ast.Call(
                            func=ast.Name(id="__import__", ctx=ast.Load()),
                            args=[ast.Constant(value="builtins")],
                            keywords=[],
                        ),
                        attr=builtin_name,
                        ctx=ast.Load(),
                    ),
                ))
            node.body.insert(_mbase + len(self._builtin_aliases), table_init)
        return node
    def visit_Call(self, node):
        self.generic_visit(node)
        if isinstance(node.func, ast.Name) and random.random() < 0.3:
            func_name = node.func.id
            # V10 kwargs fix (part 4): indirecting a call through a table
            # preserves positional binding but DESTROYS keyword binding
            # whenever the callee is renamed (or the table holds a renamed
            # alias): f(1, c=2) looks up the wrong name. Never indirect
            # calls that pass keywords.
            if node.keywords:
                return node
            blacklist = ['print', 'len', 'str', 'int', 'float', 'list', 'dict', 'set', 'tuple',
                'range', 'open', 'type', 'isinstance', 'getattr', 'setattr', 'hasattr',
                'super', 'exec', 'eval', 'compile', 'globals', 'locals', 'vars',
                'asyncio', 'await', 'async', 'send', 'recv', 'accept', 'connect',
                'websocket', 'WebSocket', 'create_task', 'gather', 'wait', 'sleep']
            import builtins
            if (hasattr(builtins, func_name) and func_name not in blacklist
                    and func_name not in self._shadowed_names):
                idx = self.func_counter
                # Store an ALIAS, not the builtin's own name. The table values
                # are ordinary Name nodes, so both renamers rewrite them --
                # `len` became `_nx_f24f62`, which nothing binds, and the table
                # entry raised NameError at import. An `_nx_`-prefixed alias is
                # left alone by both renamers, which is why the rest of this
                # project's markers use that prefix.
                alias = "_nx_bi_%s" % func_name
                self.func_table[idx] = alias
                if alias not in self._builtin_aliases:
                    self._builtin_aliases[alias] = func_name
                self.func_counter += 1
                node.func = ast.Subscript(
                    value=ast.Name(id=self.table_var, ctx=ast.Load()),
                    slice=ast.Constant(value=idx),
                    ctx=ast.Load()
                )
        return node
class BogusExceptionHandler(ast.NodeTransformer):
    def __init__(self):
        self.wrap_count = 0
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        for child in ast.walk(node):
            if child is not node and isinstance(child, (ast.Nonlocal, ast.Global, ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor, ast.FunctionDef)):
                return node
        if isinstance(node, ast.AsyncFunctionDef):
            return node
        if len(node.body) >= 2 and random.random() < 0.4:
            # The decoy handler must re-raise: swallowing a real
            # BlockingIOError changed function semantics. And `builtins`
            # must be imported or matching the handler raises NameError.
            fake_except = ast.ExceptHandler(
                type=ast.Attribute(
                    value=ast.Call(
                        func=ast.Name(id='__import__', ctx=ast.Load()),
                        args=[ast.Constant(value='builtins')],
                        keywords=[]),
                    attr='BlockingIOError',
                    ctx=ast.Load()
                ),
                name='_nx_fake_e',
                body=[
                    ast.Assign(
                        targets=[ast.Name(id='_nx_state_dummy', ctx=ast.Store())],
                        value=ast.Constant(value=random.randint(1, 99999))
                    ),
                    ast.Raise()
                ]
            )
            # Line audit LA-218: the docstring is a docstring only when it is
            # the FIRST statement of the function body. Copying the entire
            # body into the Try made the try first, and every wrapped function
            # silently lost __doc__ — introspection and documentation tooling
            # broke even though no exception ever fired. The docstring stays
            # outside; only the real statements are wrapped.
            body_stmts = []
            wrapped = node.body.copy()
            if (wrapped and isinstance(wrapped[0], ast.Expr)
                    and isinstance(wrapped[0].value, ast.Constant)
                    and isinstance(wrapped[0].value.value, str)):
                body_stmts.append(wrapped[0])
                wrapped = wrapped[1:]
            if not wrapped:
                return node
            try_block = ast.Try(
                body=wrapped,
                handlers=[fake_except],
                orelse=[],
                finalbody=[]
            )
            body_stmts.append(try_block)
            node.body = body_stmts
            self.wrap_count += 1
        return node
class UnsafeCollector(ast.NodeVisitor):
    def __init__(self):
        self.unsafe = set()
        self.assign_counts = {}
    def visit_Nonlocal(self, node):
        self.unsafe.update(node.names)
    def visit_Global(self, node):
        self.unsafe.update(node.names)
    def visit_AugAssign(self, node):
        if isinstance(node.target, ast.Name): self.unsafe.add(node.target.id)
        self.generic_visit(node)
    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name): self.unsafe.add(node.target.id)
        self.generic_visit(node)
    def visit_Delete(self, node):
        for target in node.targets:
            if isinstance(target, ast.Name): self.unsafe.add(target.id)
        self.generic_visit(node)
    def visit_arg(self, node):
        self.unsafe.add(node.arg)
        self.generic_visit(node)
    def visit_Assign(self, node):
        for target in node.targets:
            if isinstance(target, ast.Name):
                self.assign_counts[target.id] = self.assign_counts.get(target.id, 0) + 1
        self.generic_visit(node)
    def finalize(self):
        for name, count in self.assign_counts.items():
            if count > 1: self.unsafe.add(name)
class VariableSplitter(ast.NodeTransformer):
    def __init__(self):
        self.split_map = {}
        self.split_count = 0
        self.unsafe_vars = set()
        self.collected = False
    def visit(self, node):
        if not self.collected:
            collector = UnsafeCollector()
            collector.visit(node)
            collector.finalize()
            self.unsafe_vars = collector.unsafe
            self._existing_names = {
                n.id for n in ast.walk(node) if isinstance(n, ast.Name)
            } | {
                n.arg for n in ast.walk(node) if isinstance(n, ast.arg)
            }
            # Splitting removes the original scalar binding. Reflection can
            # still observe that binding by name (`locals()["x"]`, `eval("x")`),
            # so no variable in a tree using reflective lookup may be split.
            self._reflection_present = any(
                isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id in {'eval', 'exec', 'locals', 'globals', 'vars'}
                for n in ast.walk(node))
            self.collected = True
        return super().visit(node)
    def visit_Assign(self, node):
        self.generic_visit(node)
        if len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if isinstance(node.value, ast.Constant) and isinstance(node.value.value, int):
                if getattr(self, '_reflection_present', False):
                    return node
                if random.random() < 0.3:
                    orig_name = node.targets[0].id
                    if orig_name in self.unsafe_vars:
                        return node
                    if orig_name.startswith('_') or orig_name in ['self', 'cls']:
                        return node
                    mask = random.randint(1, 0xFFFF)
                    val = node.value.value
                    masked_val = val ^ mask
                    var_a = f'_nx_s{self.split_count}a'
                    var_b = f'_nx_s{self.split_count}b'
                    if (var_a in getattr(self, '_existing_names', set())
                            or var_b in getattr(self, '_existing_names', set())):
                        return node
                    self.split_map[orig_name] = (var_a, var_b)
                    self.split_count += 1
                    assign_a = ast.Assign(
                        targets=[ast.Name(id=var_a, ctx=ast.Store())],
                        value=ast.Constant(value=masked_val)
                    )
                    assign_b = ast.Assign(
                        targets=[ast.Name(id=var_b, ctx=ast.Store())],
                        value=ast.Constant(value=mask)
                    )
                    return [assign_a, assign_b]
        return node
    def visit_Name(self, node):
        if isinstance(node.ctx, ast.Load) and node.id in self.split_map:
            var_a, var_b = self.split_map[node.id]
            return ast.BinOp(
                left=ast.Name(id=var_a, ctx=ast.Load()),
                op=ast.BitXor(),
                right=ast.Name(id=var_b, ctx=ast.Load())
            )
        return node
class ConstantUnfolder(ast.NodeTransformer):
    """Rewrites small integer constants as arithmetic expressions.

    HONEST EFFICACY NOTE: this transform is source-level cosmetics only.
    CPython's peephole optimizer constant-folds all three rewrite methods
    (addition chains, shift+add, xor) back into the original constant at
    compile time — verified: `x = (5 + 2 + 1)`, `x = ((2 << 2) + 0)` and
    `x = (9 ^ 1)` all compile to a constant pool containing exactly `8`.
    The value of this transform is therefore limited to source-shaped
    artifacts (it changes what a reader of the *source* sees), not to
    anything inspecting bytecode. Bytecode-effective constant hiding
    requires constant encryption with runtime decoding — a different
    feature, deliberately not faked here.
    """

    def __init__(self):
        self.unfold_count = 0
        self.max_unfolds = 500

    def visit_MatchValue(self, node):
        # Match constants are patterns, not ordinary expressions. Rewriting
        # `case 2` to an arithmetic expression either makes the pattern invalid
        # or reparses it as a class pattern with completely different meaning.
        return node

    def visit_MatchSingleton(self, node):
        return node

    def visit_Constant(self, node):
        if self.unfold_count >= self.max_unfolds: return node
        if isinstance(node.value, int) and 1 < node.value < 1000 and random.random() < 0.3:
            self.unfold_count += 1
            method = random.choice(['sum', 'shift', 'xor'])
            if method == 'sum':
                parts = []
                remaining = node.value
                while remaining > 0:
                    part = random.randint(1, max(1, remaining))
                    parts.append(part)
                    remaining -= part
                # Build the addition directly. A sum(...) call resolves the
                # builtin at run time, and payload code is allowed to shadow
                # that name; the rewrite would then change the value.
                result = ast.Constant(value=parts[0])
                for part in parts[1:]:
                    result = ast.BinOp(
                        left=result, op=ast.Add(),
                        right=ast.Constant(value=part))
                return result
            elif method == 'shift':
                shift = random.randint(1, 4)
                base = node.value >> shift
                remainder = node.value - (base << shift)
                return ast.BinOp(
                    left=ast.BinOp(
                        left=ast.Constant(value=base),
                        op=ast.LShift(),
                        right=ast.Constant(value=shift)
                    ),
                    op=ast.Add(),
                    right=ast.Constant(value=remainder)
                )
            else:
                mask = random.randint(1, 0xFF)
                return ast.BinOp(
                    left=ast.Constant(value=node.value ^ mask),
                    op=ast.BitXor(),
                    right=ast.Constant(value=mask)
                )
        return node
class MetadataStripper(ast.NodeTransformer):
    def visit(self, node):
        if hasattr(node, 'lineno'): node.lineno = 1
        if hasattr(node, 'col_offset'): node.col_offset = 0
        if hasattr(node, 'end_lineno'): node.end_lineno = 1
        if hasattr(node, 'end_col_offset'): node.end_col_offset = 0
        return super().visit(node)
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        if node.body and isinstance(node.body[0], ast.Expr):
            if isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
                node.body = node.body[1:]
        # A function whose only statement was its docstring is now empty, and
        # an empty body is not valid Python.
        if not node.body:
            node.body = [ast.Pass()]
        return node
    def visit_ClassDef(self, node):
        self.generic_visit(node)
        if node.body and isinstance(node.body[0], ast.Expr):
            if isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
                node.body = node.body[1:]
        if not node.body:
            node.body = [ast.Pass()]
        return node
    def visit_Module(self, node):
        self.generic_visit(node)
        if node.body and isinstance(node.body[0], ast.Expr):
            if isinstance(node.body[0].value, ast.Constant) and isinstance(node.body[0].value.value, str):
                node.body = node.body[1:]
        return node
class UnicodeIdentifierEncoder(ast.NodeTransformer):
    HOMOGLYPHS = {
        'a': 'а', 'c': 'с', 'e': 'е', 'o': 'о', 'p': 'р', 's': 'ѕ', 'x': 'х', 'y': 'у',
        'A': 'А', 'B': 'В', 'C': 'С', 'E': 'Е', 'H': 'Н', 'K': 'К', 'M': 'М', 'O': 'О',
        'P': 'Р', 'T': 'Т', 'X': 'Х'
    }
    def __init__(self):
        self.encoded_map = {}
        # Per-build key: the encoded spelling must be stable within a build
        # but must not be a bare hash of the original name. See
        # _new_rename_key.
        self._rename_key = _new_rename_key()
        self.reserved = {
            'sum', 'min', 'max', 'abs', 'round', 'pow', 'divmod',
            'chr', 'ord', 'hex', 'oct', 'bin', 'ascii', 'repr',
            'print', 'str', 'int', 'float', 'bool', 'len', 'list', 'dict', 'set', 'tuple',
            'range', 'enumerate', 'zip', 'open', 'read', 'write', 'close', 'input',
            'type', 'isinstance', 'issubclass', 'callable', 'hasattr', 'getattr', 'setattr', 'delattr',
            'eval', 'exec', 'compile', 'globals', 'locals', 'vars', 'dir',
            'id', 'hash', 'object', 'super', 'property', 'classmethod', 'staticmethod',
            'bytes', 'bytearray', 'memoryview', 'format', 'slice', 'iter', 'next',
            'any', 'all', 'complex', 'frozenset', 'sorted', 'reversed', 'map', 'filter',
            'Exception', 'ValueError', 'TypeError', 'KeyError', 'IndexError', 'AttributeError',
            'RuntimeError', 'StopIteration', 'ImportError', 'NameError', 'OSError', 'IOError',
            'BaseException', 'SystemExit', 'KeyboardInterrupt', 'GeneratorExit', 'AssertionError',
            'FileNotFoundError', 'PermissionError', 'TimeoutError', 'ConnectionError', 'BrokenPipeError',
            'sys', 'os', 'asyncio', 'time', 'json', 'random', 'math', 'self', 'cls', 'args', 'kwargs',
            're', 'io', 'threading', 'collections', 'functools', 'itertools', 'urllib', 'http',
            'socket', 'ssl', 'struct', 'base64', 'hashlib', 'hmac', 'secrets', 'pathlib',
            'uuid', 'multiprocessing',
            'requests', 'websockets', 'ipaddress', 'contextlib', 'subprocess', 'argparse',
            'getpass', 'string', 'urlparse', 'ConnectionClosed', 'WebSocketClientProtocol',
            'ws_connect', 'g_resolution_ledger', 'G_RESOLUTION_EXPIRATION_SEC',
            'importlib', 'platform', 'tempfile',
            '_nixon_b64',
            '__init__', '__main__', '__file__', '__name__', '__doc__', '__class__', '__dict__',
            '__module__', '__qualname__', '__annotations__', '__wrapped__', '__slots__',
            'Optional', 'Union', 'Any', 'List', 'Dict', 'Set', 'Tuple', 'Callable', 'Iterable',
            'Iterator', 'Generator', 'Sequence', 'Mapping', 'MutableMapping', 'MutableSequence',
            'Type', 'TypeVar', 'Generic', 'Protocol', 'Final', 'Literal', 'ClassVar', 'Annotated',
            'Awaitable', 'Coroutine', 'AsyncGenerator', 'AsyncIterable', 'AsyncIterator',
            'NamedTuple', 'TypedDict', 'cast', 'overload', 'no_type_check', 'get_type_hints',
            'gather', 'create_task', 'sleep', 'wait', 'wait_for', 'run', 'ensure_future',
            'get_event_loop', 'get_running_loop', 'new_event_loop', 'set_event_loop',
            'AbstractEventLoop', 'Task', 'Future', 'Queue', 'Lock', 'Event', 'Semaphore',
            'Condition', 'StreamReader', 'StreamWriter', 'open_connection', 'start_server',
            'CancelledError', 'InvalidStateError', 'IncompleteReadError',
            'LimitOverrunError', 'BoundedSemaphore', 'shield', 'timeout', 'timeout_at',
            'dataclass', 'field', 'fields', 'asdict', 'astuple', 'make_dataclass',
            'True', 'False', 'None', 'NotImplemented', 'Ellipsis',
            'path', 'fd', 'blob_key', 'ext', 'system', 'blobs',
            'encrypted_blob', 'blob_data', 'spec', 'module', 'fpath',
            '_nx_hwid_unlock', '_nx_trial_gate',
            '_NX_HWID_LOCK', '_NX_HWID_STATIC', '_NX_TRIAL_GATE', '_NX_TRIAL_SECONDS',
            '_NX_TRIAL_KEY', '_NX_TRIAL_DEADLINE', '_NX_TRIAL_TOKEN',
            '_NX_TRIAL_HWID_HINT', '_NX_KOD_ARMED', '_NX_VM_THRESHOLD',
            '_nx_totp_seed_bytes', '_nx_totp_normalize_code',
            '_nx_totp_code_at', '_nx_totp_verify', '_nx_totp_read_code',
            '_nx_totp_gate', '_NX_TOTP_GATE', '_NX_TOTP_SEED_MASK',
            '_NX_TOTP_SEED_ENC',
            # V10 kernel-driver gate (SAFE read-only gate): helper + marker
            # names must survive unicode encoding or the armed gate breaks.
            '_nx_driver_stem', '_nx_driver_armed', '_nx_enum_drivers',
            '_nx_driver_hits', '_nx_driver_watch', 'driver_check',
            '_NX_DRIVER_BLOCKED', '_NX_DRIVER_ARMED_BUILD',
            '_NX_DRIVER_ARMED_VALUES', '_NX_DRIVER_INTERVAL',
            '_NX_DRIVER_VAR', '_NX_DRIVER_CHECK_ARMED',
            '_nx_watermark_gate',
            '_NX_WATERMARK_GATE', '_NX_WATERMARK_KEY', '_NX_WATERMARK_MSG',
            '_NX_WATERMARK_TAG', '_NX_WATERMARK_MARKER',
            # V10 unified kill ladder: single-failure-path wipe+exit helper.
            # _nx_kill must survive unicode encoding or the migrated gates
            # break at runtime.
            '_nx_kill',
            # V10 split-bootstrap (opt-in): fragmented-decoder helpers +
            # stub fragment markers must survive unicode encoding or the
            # armed lazy-activate path breaks.
            '_nx_sb_collect', '_nx_sb_combine', '_nx_sb_activate',
            '_NX_SB_HEAD', '_NX_SB_TRAIL', '_NX_SB_SALT', '_NX_SB_KEY',
            '_NX_SB_THIRD', '_NX_SPLIT_BOOTSTRAP',
            '_NX_SPLIT_BOOTSTRAP_ARMED', 'BLOB_KEY_SB',
            # Runtime integrity (frozen snapshots + stdlib audit): gate
            # helpers + markers must survive unicode encoding or the
            # armed gates break at runtime.
            '_nx_snapshot_gate', '_nx_stdlib_gate',
            '_NX_SNAPSHOT_GATE', '_NX_SNAPSHOT_TAG', '_NX_SNAPSHOT_FILES',
            '_NX_STDLIB_GATE', '_NX_STDLIB_TAG', '_NX_STDLIB_FUNCS',
            # VM loader helpers (public runtime API in vm_score.py):
            # vm_check / vm_score_percent must survive unicode encoding
            # or the armed VM gate breaks at runtime.
            'vm_check', 'vm_score_percent',
            '__all__',
        }
        self._use_safe_mode = True
        # V10 internal-rename (opt-in, default OFF): proven-internal
        # method/attribute renames. Default = safe: every public method
        # defined in a class body is preserved. Opt in via
        # allow_internal_rename_names() — the encoder then renames only
        # those names (defs + attribute uses), consistently: _encode_name
        # maps old->new deterministically so defs and self.m/obj.m uses
        # stay in sync.
        self.allow_internal_rename = set()
    def allow_internal_rename_names(self, names):
        """Opt-in helper (V10 internal-rename): allow proven-internal methods.

        ``names`` is an iterable of method/attribute names already proven
        internal-only by obfuscator.internal_rename.find_internal_methods.
        Additive: never removes reserved entries; ignores bad input.
        """
        try:
            for _n in (names or []):
                if isinstance(_n, str) and _n:
                    self.allow_internal_rename.add(_n)
        except Exception:
            pass
    def reserve_all_names(self, names):
        """Additive helper (GAP #64): reserve __all__ export names."""
        try:
            for _n in (names or []):
                if isinstance(_n, str) and _n:
                    self.reserved.add(_n)
        except Exception:
            pass
    def _is_internal_allowed(self, name):
        try:
            return name in self.allow_internal_rename and name not in self.reserved
        except Exception:
            return False
    def visit_Import(self, node):
        """Reserve plain imports so the binding and its uses agree.

        This class previously had no visit_Import at all: `import zlib` kept its
        spelling while every use of `zlib` was encoded, so the artefact raised
        NameError on the mangled name. The reserved set held a hardcoded list of
        common modules, which covered `hashlib` and `secrets` but not `zlib` --
        a list that can only ever be incomplete.

        Reserving the actual bindings from the AST is the same fix SymbolRenamer
        uses for `numbers` and `hexversion`, and it cannot go stale.
        """
        for alias in node.names:
            if alias.asname:
                self.reserved.add(alias.asname)
            else:
                self.reserved.add(alias.name.split(".")[0])
        return node
    def visit_ImportFrom(self, node):
        """Reserve `from X import Y` bindings for the same reason."""
        for alias in node.names:
            if alias.name == "*":
                continue
            self.reserved.add(alias.asname or alias.name)
        return node
    def _encode_name(self, name):
        if name in self.reserved or name in _BUILTIN_EXCEPTIONS or name.startswith('_'):
            return name
        if name in self.encoded_map: 
            return self.encoded_map[name]
        # Keyed, not a bare hash: md5(name) made the encoded spelling a
        # lookup table over candidate names. Truncated to 32 hex chars so
        # the generated identifier keeps its previous length.
        h = hmac.new(self._rename_key, name.encode("utf-8"), hashlib.sha256).hexdigest()[:32]        
        if self._use_safe_mode:
            new_name = ""
            use_cyrillic = (int(h[0], 16) % 2 == 0)
            for char in h:
                if char.isdigit():
                    new_name += chr(ord('А') + int(char)) if use_cyrillic else chr(ord('A') + int(char))
                else:
                    upper_char = char.upper()
                    if use_cyrillic and upper_char in self.HOMOGLYPHS:
                        new_name += self.HOMOGLYPHS[upper_char]
                    else:
                        new_name += upper_char
        else:
            new_name = ""
            for char in h:
                if char.isdigit():
                    new_name += self.HOMOGLYPHS.get(random.choice(['A','B','C']), 'A')
                else:
                    new_name += self.HOMOGLYPHS.get(char.upper(), char)        
        if not new_name or len(new_name) < 2:
            new_name = "var_" + h[:8]        
        test_name = "_" + new_name
        if not test_name.isidentifier():
            new_name = "var_" + h[:8]
        self.encoded_map[name] = new_name
        return new_name
    def visit_Name(self, node):
        # V10 kwargs fix: parameter names are call-site contracts
        # (f(1, c=2), dict(a=1), **kwargs). The definition's arg nodes
        # are never renamed (see visit_arg), so uses of those params
        # must not be renamed either or def/body go out of sync.
        try:
            _params = getattr(self, '_local_params', None)
        except Exception:
            _params = None
        if _params is not None and node.id in _params:
            return node
        node.id = self._encode_name(node.id)
        self.generic_visit(node)
        return node
    def _collect_params(self, node):
        names = set()
        try:
            _a = node.args
            for a in list(getattr(_a, 'posonlyargs', []) or []) + list(_a.args or []) + list(getattr(_a, 'kwonlyargs', []) or []):
                names.add(a.arg)
            if getattr(_a, 'vararg', None) is not None:
                names.add(_a.vararg.arg)
            if getattr(_a, 'kwarg', None) is not None:
                names.add(_a.kwarg.arg)
        except Exception:
            pass
        return names
    def visit_FunctionDef(self, node):
        # V10 internal-rename: default = safe (class-body methods
        # preserved); only proven-internal names (allow set) encode.
        # Module-level functions keep legacy behavior (always encode).
        try:
            _depth = getattr(self, '_class_depth', 0)
        except Exception:
            _depth = 0
        if _depth > 0 and not self._is_internal_allowed(node.name):
            # This early return used to call generic_visit WITHOUT setting
            # _local_params, so a method's parameter uses were encoded while the
            # arg node kept its spelling: `def __init__(self, n)` kept `n`, but
            # `self.n = n` became a reference to an encoded name nothing binds.
            # The parameter bookkeeping must wrap this branch exactly as it
            # wraps the module-level one below.
            _prev_params = getattr(self, '_local_params', None)
            _accum = set(_prev_params) if _prev_params else set()
            _accum.update(self._collect_params(node))
            self._local_params = _accum
            try:
                self.generic_visit(node)
            finally:
                self._local_params = _prev_params
            return node
        node.name = self._encode_name(node.name)
        _prev_params = getattr(self, '_local_params', None)
        _accum = set(_prev_params) if _prev_params else set()
        _accum.update(self._collect_params(node))
        self._local_params = _accum
        try:
            self.generic_visit(node)
        finally:
            self._local_params = _prev_params
        return node
    def visit_ClassDef(self, node):
        node.name = self._encode_name(node.name)
        # A field declared as a bare annotation (`x: int`) is read by
        # @dataclass to build __init__, and every use of it is an ATTRIBUTE
        # (`self.x`), which this class never renames. Encoding the declaration
        # therefore desynchronises the two: the instance gets `self.<encoded>`
        # while the code asks for `self.x`, and the artefact dies with
        # "AttributeError: object has no attribute 'x'". Reserve the field names
        # for the same reason method names are preserved in a class body.
        for stmt in node.body:
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                try:
                    self.reserved.add(stmt.target.id)
                except Exception:
                    pass
        _prev = getattr(self, '_class_depth', 0)
        try:
            self._class_depth = _prev + 1
            self.generic_visit(node)
        finally:
            self._class_depth = _prev
        return node
    def visit_arg(self, node):
        # V10 kwargs fix: parameter names are call-site contracts.
        # Renaming the definition without rewriting every keyword call
        # site (f(1, c=2), dict(a=1)) breaks binding, and keyword.arg
        # strings are never visited — so params are NEVER renamed
        # (mirrors SymbolRenamer.visit_arg; visit_Name skips param
        # uses via _local_params to keep def/body in sync).
        return node
    def visit_Lambda(self, node):
        _prev_params = getattr(self, '_local_params', None)
        _accum = set(_prev_params) if _prev_params else set()
        _accum.update(self._collect_params(node))
        self._local_params = _accum
        try:
            self.generic_visit(node)
        finally:
            self._local_params = _prev_params
        return node
    def visit_AsyncFunctionDef(self, node):
        # Same policy as FunctionDef (async methods preserve by default,
        # encode only when proven internal + opted in).
        return self.visit_FunctionDef(node)
    def visit_Attribute(self, node):
        # V10 internal-rename: attribute uses rewrite ONLY for
        # proven-internal names (def/use stay in sync via _encode_name).
        # Everything else is left untouched (external API + third-party
        # attributes safe, e.g. obj.append / sys.exit survive).
        self.generic_visit(node)
        try:
            if self._is_internal_allowed(node.attr):
                node.attr = self._encode_name(node.attr)
        except Exception:
            pass
        return node
    def visit_Module(self, node):
        # Pre-pass: every name declared `nonlocal` or `global` anywhere must keep
        # one spelling for the whole module. Encoding the declaration but not the
        # binding (or the other way round) produces
        # "SyntaxError: no binding for nonlocal 'count' found" at import, which is
        # what a closure over a renamed counter did.
        for sub in ast.walk(node):
            if isinstance(sub, (ast.Nonlocal, ast.Global)):
                for name in sub.names:
                    try:
                        self.reserved.add(name)
                    except Exception:
                        pass
            elif isinstance(sub, ast.Import):
                # Import statements may textually follow a function whose body
                # uses the imported name (the call is still valid because it
                # happens after the import). Reserving only when the import is
                # reached is then too late: the earlier use has already been
                # encoded. Reserve every import binding before traversal.
                for alias in sub.names:
                    self.reserved.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(sub, ast.ImportFrom):
                for alias in sub.names:
                    if alias.name != "*":
                        self.reserved.add(alias.asname or alias.name)
        self.generic_visit(node)
        return node
    def visit_Nonlocal(self, node):
        # Names are reserved by visit_Module, so this is the original spelling.
        return node
    def visit_Global(self, node):
        node.names = [self._encode_name(n) for n in node.names]
        return node
    def visit_ExceptHandler(self, node):
        if node.name:
            # An exception target that collides with a parameter rebinds that
            # parameter's local slot. Parameters are never encoded (keyword
            # contracts), so the target must keep the same spelling too; uses
            # in the handler are skipped by the same `_local_params` rule.
            try:
                _params = getattr(self, '_local_params', None)
            except Exception:
                _params = None
            if _params is None or node.name not in _params:
                node.name = self._encode_name(node.name)
        self.generic_visit(node)
        return node
    def visit_MatchAs(self, node):
        # Pattern-captured names are bindings: uses are renamed via
        # visit_Name, so the binding must encode identically (or skip
        # when colliding with params, whose uses are never renamed).
        if node.name:
            try:
                _params = getattr(self, '_local_params', None)
            except Exception:
                _params = None
            if _params is None or node.name not in _params:
                node.name = self._encode_name(node.name)
        # A skipped outer capture does not skip the nested pattern: `case [x]
        # as y` may keep `y` verbatim because it is a parameter while `x` is
        # still an ordinary capture whose uses encode. generic_visit must run
        # on every path.
        self.generic_visit(node)
        return node
    def visit_MatchStar(self, node):
        if node.name:
            try:
                _params = getattr(self, '_local_params', None)
            except Exception:
                _params = None
            if _params is None or node.name not in _params:
                node.name = self._encode_name(node.name)
        self.generic_visit(node)
        return node
    def visit_MatchMapping(self, node):
        if node.rest:
            try:
                _params = getattr(self, '_local_params', None)
            except Exception:
                _params = None
            if _params is None or node.rest not in _params:
                node.rest = self._encode_name(node.rest)
        self.generic_visit(node)
        return node
class DependencyScanner:
    PACKAGE_MAP = {
        "PIL": "Pillow", "cv2": "opencv-python", "sklearn": "scikit-learn",
        "yaml": "PyYAML", "bs4": "beautifulsoup4", "crypto": "pycryptodome",
        "Cryptodome": "pycryptodome", "dns": "dnspython", "dotenv": "python-dotenv",
        "dateutil": "python-dateutil", "git": "GitPython", "jwt": "PyJWT",
        "telegram": "python-telegram-bot", "serial": "pyserial", "usb": "pyserial",
        "win32api": "pywin32", "win32con": "pywin32", "win32gui": "pywin32",
        "googleapiclient": "google-api-python-client", "protobuf": "protobuf",
        "discord": "discord.py", "playwright": "playwright"
    }
    STDLIB = {
        "os", "sys", "re", "time", "datetime", "json", "math", "random", "hashlib",
        "base64", "zlib", "gzip", "bz2", "lzma", "struct", "socket", "ssl", "string", "ipaddress",
        "sqlite3", "csv", "xml", "html", "http", "urllib", "logging", "argparse",
        "optparse", "getpass", "gettext", "locale", "copy", "pickle", "marshal",
        "shelve", "dbm", "tempfile", "shutil", "glob", "fnmatch", "linecache",
        "shlex", "threading", "queue", "multiprocessing", "subprocess", "ctypes",
        "typing", "collections", "abc", "itertools", "functools", "operator",
        "weakref", "enum", "numbers", "decimal", "fractions", "contextlib",
        "asyncio", "inspect", "ast", "dis", "codecs", "platform", "builtins",
        "importlib", "types", "zipfile", "io", "signal", "runpy", "atexit",
        "traceback", "gc", "uuid", "hmac", "secrets", "site", "warnings", "_thread"
    }
    def __init__(self):
        self.found_packages = set() 
        self.found_imports = set()  
    def scan_file(self, filepath):
        try:
            with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
                tree = ast.parse(f.read())
            self._visit(tree)
        except Exception: pass
    def _visit(self, node):
        for n in ast.walk(node):
            if isinstance(n, ast.Import):
                for name in n.names:
                    self._add_module(name.name)
            elif isinstance(n, ast.ImportFrom):
                if n.module:
                    self._add_module(n.module)
    def _add_module(self, module_name):
        root_pkg = module_name.split('.')[0]
        if root_pkg in self.STDLIB: return
        self.found_imports.add(root_pkg)
        pip_name = self.PACKAGE_MAP.get(root_pkg, root_pkg)
        self.found_packages.add(pip_name)
    def get_pip_install_cmd(self):
        # Nuitka removed from the defaults 2026-12-03: the architecture is
        # Cython/CPython-native; auto-installing a dead compiler into every
        # build environment was pure legacy weight. This whole method has no
        # callers in-tree (verified same day) and stays only because external
        # operator scripts may import it.
        defaults = {"zstandard", "ordered-set", "requests", "websockets"}
        final_set = defaults.union(self.found_packages)
        return "pip install " + " ".join(final_set)


def _is_main_guard(stmt):
    """True for `if __name__ == "__main__":` (either operand order)."""
    if not isinstance(stmt, ast.If):
        return False
    test = stmt.test
    if not isinstance(test, ast.Compare) or len(test.ops) != 1:
        return False
    if not isinstance(test.ops[0], ast.Eq):
        return False
    sides = [test.left] + list(test.comparators)
    names = [s for s in sides if isinstance(s, ast.Name) and s.id == '__name__']
    consts = [s for s in sides if isinstance(s, ast.Constant) and s.value == '__main__']
    return bool(names and consts)


class CodeChecksumInjector(ast.NodeTransformer):
    """Emit a runtime guard that detects post-import replacement of functions.

    The guard baselines the code object of every function this module defines
    and re-checks them on every call of any target.  It deliberately does NOT
    hash source text: this transform runs before the string/identifier passes,
    so a hash computed here describes a body that no longer exists in the
    emitted file, and `inspect.getsource` would then disagree with it on every
    single run -- the old implementation raised "integrity check failed" for
    every function of every build that enabled it.  Whole-file static
    integrity is the pipeline's job (the merkle/HMAC self-check); this covers
    the runtime half, which that check cannot see.

    The baseline scans `globals()` rather than naming the targets: a
    module-level tuple of function objects is a bare `Name` load, which
    `irgen` cannot represent, so emitting one broke every build that ran the
    IR phase.
    """

    _HELPERS = ('_nx_verify', '_nx_baseline')

    def __init__(self):
        self.checksums = {}
        self.check_var = '_nx_chk'
    def visit_Module(self, node):
        self.generic_visit(node)
        # Only DIRECT children of the module body are guaranteed to be bound
        # when the baseline runs, and only they are reachable through
        # globals().  A def inside `if`/`try` may never execute; a method or a
        # closure is not a module global at all.
        targets = [n for n in node.body
                   if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name not in self._HELPERS]
        if not targets:
            return node
        self.checksums = {n.name: True for n in targets}
        for fn in targets:
            # Cross-function check: a replaced function never runs its own
            # guard, so every target verifies all the others before working.
            body = fn.body
            idx = 1 if (body and isinstance(body[0], ast.Expr)
                        and isinstance(body[0].value, ast.Constant)
                        and isinstance(body[0].value.value, str)) else 0
            guard = ast.Expr(value=ast.Call(
                func=ast.Name(id='_nx_verify', ctx=ast.Load()),
                args=[], keywords=[]))
            body.insert(idx, ast.copy_location(guard, body[idx] if idx < len(body) else fn))
        check_code = f'''
{self.check_var} = {{}}
def _nx_baseline():
    {self.check_var}.clear()
    for _n, _f in list(globals().items()):
        # Only str keys are module-level names.  The payload also parks
        # non-str keys in globals() (the string table and the bytecode
        # bridge both do), and a bytes key can never be looked up again by
        # name -- tracking one made _nx_verify raise "missing function
        # b'...'" on the first call of every guarded function, which is how
        # the whole payload died at import.
        if not isinstance(_n, str):
            continue
        if (callable(_f) and hasattr(_f, "__code__")
                and getattr(_f, "__module__", None) == __name__):
            {self.check_var}[_n] = _f.__code__
def _nx_verify():
    for _n, _prev in list({self.check_var}.items()):
        # Same reason as _nx_baseline: a non-str key is not a name, so it can
        # never be looked up again and must not be reported as a missing
        # function.
        if not isinstance(_n, str):
            continue
        _f = globals().get(_n)
        if not callable(_f) or not hasattr(_f, "__code__"):
            raise RuntimeError("checksum: missing function %s" % _n)
        if _prev is not _f.__code__:
            raise RuntimeError("checksum: integrity check failed for %s" % _n)
'''
        try:
            helpers = ast.parse(check_code).body
        except Exception:
            return node
        baseline = ast.Expr(value=ast.Call(
            func=ast.Name(id='_nx_baseline', ctx=ast.Load()), args=[], keywords=[]))
        # Baseline once every module-level rebinding has happened -- a
        # `f = lru_cache(f)` after the def would otherwise look like tamper --
        # but before the `__main__` block, so the work a script actually does
        # is covered.
        at = len(node.body)
        for i, stmt in enumerate(node.body):
            if _is_main_guard(stmt):
                at = i
                break
        node.body[at:at] = [baseline]
        # The helpers must land after the docstring/future-import prefix —
        # prepending them at index 0 destroyed `__doc__` and invalidated any
        # future-import-bearing module outright (line audit LA-217).
        _hat = _module_insert_index(node.body)
        node.body[_hat:_hat] = helpers
        return node
class DynamicCodeGenerator(ast.NodeTransformer):
    def __init__(self, use_rust_jit=False):
        self.template_counter = 0
        self.templates = {}
        self.use_rust_jit = use_rust_jit
    def visit_ClassDef(self, node):
        # The wrapper this transform emits defines its template as a module-level
        # assignment. Applied to a METHOD, that assignment lands in the class body
        # instead: the method then reads `_nx_tmpl_N` as a global, finds a class
        # attribute, and raises "name '_nx_tmpl_N' is not defined". Only
        # module-level functions are safe to rewrite this way.
        depth = getattr(self, "_class_depth", 0)
        self._class_depth = depth + 1
        try:
            self.generic_visit(node)
        finally:
            self._class_depth = depth
        return node

    def visit_FunctionDef(self, node):
        _depth = getattr(self, "_fn_depth", 0)
        self._fn_depth = _depth + 1
        _scope_stack = getattr(self, "_scope_stack", None)
        if _scope_stack is None:
            _scope_stack = self._scope_stack = []
        _scope_stack.append(_bound_names(node))
        try:
            self.generic_visit(node)
        finally:
            self._fn_depth = _depth
            _scope_stack.pop()
        # A NESTED function may capture a free variable from its enclosing scope;
        # replaying its source in a fresh exec namespace leaves that name
        # undefined. Seen as "NameError: name 'fn' is not defined" for a decorator
        # wrapper that closes over `fn`.
        #
        # But that only applies to functions that ACTUALLY capture something. A
        # nested function that references nothing from the enclosing scopes -- only
        # its own locals and module globals, which the template's dict(globals())
        # provides -- replays exactly like a top-level one. Excluding all of them
        # threw away the whole of that population for a reason that did not apply.
        # A nested function that CAPTURES can still be transformed: the wrapper is
        # emitted in the same scope as the original, so the captured names are
        # resolvable there and can be injected into the exec namespace before the
        # template runs. Reading a cell is the same as reading its current value,
        # so this preserves semantics for closures that only READ their free
        # variables; `nonlocal` writes are rejected below, where the namespace
        # injection could not reproduce their effect.
        # The analysis is STATIC: it sees names bound by the enclosing function's
        # code, not names injected at run time through exec() or globals(). Both
        # of those were measured rather than assumed, and neither diverges:
        #
        #   exec("x = 5") in the enclosing scope then `return x` from the nested
        #   def raises NameError in the ORIGINAL too -- exec writes to locals(),
        #   never to a cell, so there is no closure to lose;
        #
        #   globals()['y'] = 7 then `return y` works in both, because the template
        #   execs with dict(globals()) at CALL time and sees the same global.
        #
        # So there is no gap here to close. A name the static pass cannot see is a
        # name the original could not have resolved as a closure either.
        #
        # Module-global reads must be injected too, at ANY depth: the exec
        # namespace snapshot ``dict(globals())`` keys bindings by their FINAL
        # (post-rename) spellings, while the encrypted template freezes the
        # original ones.  Without injection under the original key, a renamed
        # module global is invisible to the decrypted template — the
        # --vm-dispatch matrix lane NameError.  ``_global_load_names`` is a
        # superset of the closure set: every closure free variable is a
        # non-local, non-builtin load.
        _free = _global_load_names(node)
        # A function that declares `nonlocal` (or `global`) cannot be round-tripped
        # through this transform: it unparses the function and exec()s the text in
        # a NEW scope, where the enclosing cell the `nonlocal` refers to does not
        # exist. The result is a SyntaxError at run time --
        #   "no binding for nonlocal 'count' found (<jit__nx_tmpl_0>, line 2)"
        # -- inside the generated template, not in the payload file, so it read as
        # a mystery for several rounds while the real cause sat here.
        if any(isinstance(n, (ast.Nonlocal, ast.Global)) for n in ast.walk(node)):
            return node
        # A decorated function must also stay untouched: decorator side effects
        # (@app.route registration, class-table entries) run at DEF time in the
        # original, but the wrapper only replays the body at CALL time -- so a
        # never-called decorated function would never register at all, and a
        # called one would register late. The mutable-defaults guard in
        # FunctionTransformer is the same family of defect; this is its
        # decorator half.
        if node.decorator_list:
            return node
        # Defaults and annotations are evaluated when the original `def`
        # executes. Replaying the source inside the wrapper defers that work to
        # the first call, and a mutable default is rebuilt on EVERY call, so
        # `acc.append(...)` no longer accumulates. They cannot be round-tripped
        # through this transform.
        _args = node.args
        if (_args.defaults or any(d is not None for d in _args.kw_defaults)
                or node.returns is not None
                or any(getattr(a, 'annotation', None) is not None
                       for a in (list(_args.posonlyargs) + list(_args.args)
                                 + list(_args.kwonlyargs)
                                 + ([_args.vararg] if _args.vararg else [])
                                 + ([_args.kwarg] if _args.kwarg else [])))):
            return node
        # Zero-argument super() needs the compiler-created __class__ cell.
        # The replayed template is exec'd in a fresh namespace and has no such
        # cell, so a method using it dies with "super(): __class__ cell not
        # found". Explicit __class__ reads are closure state for the same
        # reason. Other methods remain eligible.
        if getattr(self, '_class_depth', 0) > 0:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Name) and sub.id == '__class__':
                    return node
                if (isinstance(sub, ast.Call)
                        and isinstance(sub.func, ast.Name)
                        and sub.func.id == 'super'
                        and not sub.args and not sub.keywords):
                    return node
        # Line audit LA-214: the wrapper re-creates the implementation in a
        # fresh exec namespace on EVERY call, so any self-referential behavior
        # diverges from the original. Measured live: a function mutating its
        # own attributes (``f.n = ...``) lost every write because it landed on
        # the per-call copy — call1=1 call2=1 where the original counts 1,2.
        # Recursion, identity comparisons, and attribute access through the
        # function's own name are the same class, and ``globals()`` inside the
        # replayed body returns the throwaway namespace rather than the module
        # one, so reads are stale snapshots and writes vanish. None of these
        # can round-trip through per-call re-creation; bail on all of them.
        for sub in ast.walk(node):
            if isinstance(sub, ast.Name) and sub.id == node.name:
                return node
            if (isinstance(sub, ast.Call)
                    and isinstance(sub.func, ast.Name)
                    and sub.func.id in ('globals', 'vars')
                    and not sub.args and not sub.keywords):
                return node
        if len(node.body) >= 3 and random.random() < 0.2:
            try:
                func_code = ast.unparse(node)
                key = random.randint(1, 255)
                template_name = f'_nx_tmpl_{self.template_counter}'
                self.template_counter += 1
                if self.use_rust_jit:
                    wrapper = self._make_rust_jit_wrapper(node, func_code, key, template_name, _free)
                else:
                    wrapper = self._make_python_jit_wrapper(node, func_code, key, template_name, _free)
                return ast.parse(wrapper).body
            except Exception: pass
        return node

    def _make_python_jit_wrapper(self, node, func_code, key, template_name, free_names=None):
        encrypted = ''.join(chr(ord(c) ^ key) for c in func_code)
        # Free variables of a capturing closure. The wrapper is emitted in the
        # same scope as the original def, so each name is resolvable here and can
        # be placed in the exec namespace before the template is compiled.
        # Sorted for reproducibility; the loop is only emitted when non-empty.
        free_inject = _jit_free_inject_lines(free_names)
        # The encrypted template is a LOCAL, declared inside the function.
        #
        # It used to be a module-level assignment emitted alongside the def. In a
        # class body that assignment became a class attribute while the method
        # still resolved the name as a global, so the artefact raised
        # "name '_nx_tmpl_N' is not defined". Keeping it local makes the wrapper
        # valid at module scope AND inside a class, which is what restores
        # coverage for methods.
        # XOR ciphertext bytes are arbitrary: for many keys the output
        # contains a raw double-quote byte, which unicode_escape does NOT
        # escape.  Embedded unescaped it terminated the literal early and
        # the remaining ciphertext spilled into executable code — either
        # syntactically invalid (the wrapper silently never applied, a
        # coverage hole) or, worse, valid-but-wrong (the windows py3.14
        # TypeError: 'not all arguments converted' when spilled bytes
        # parsed as `% 4` applied to a specifier-less ciphertext string).
        # Escape the quote explicitly after unicode_escape handles
        # backslashes and non-printables.
        _enc_lit = encrypted.encode('unicode_escape').decode('ascii').replace('"', '\\"')
        return f'''
def {node.name}(*args, **kwargs):
    import builtins
    {template_name} = "{_enc_lit}"
    _code = "".join(chr(ord(c) ^ {key}) for c in {template_name})
    # Exec into the MODULE's namespace, not an empty dict. A function that reads
    # any global -- a masking key, a lookup table, a constant -- raised
    # "NameError: name '_nx_M' is not defined" inside "<jit_N>" the moment it was
    # called, and the traceback pointed at the template rather than the payload.
    _ns = dict(globals())
{free_inject}    _compiled = builtins.compile(_code, "<jit_{template_name}>", "exec")
    builtins.exec(_compiled, _ns)
    # Take the name from the TEMPLATE SOURCE, not from a literal in the wrapper
    # and not from a namespace delta (which is empty when the module already
    # defines the same name). A literal made correctness depend on the wrapper and
    # template names staying in step through every renaming pass; when they
    # diverged the lookup raised KeyError for a name that existed nowhere.
    import ast as _ast_jit
    _defs = [n.name for n in _ast_jit.parse(_code).body
             if isinstance(n, (_ast_jit.FunctionDef, _ast_jit.AsyncFunctionDef))]
    # The name is emitted as a literal because the template defines exactly that
    # name, and the wrapper is emitted with the same name, so the two are in step
    # by construction. The AST scan stays as the fallback for a renaming pass that
    # rewrites one and not the other.
    #
    # The scan ALONE raised IndexError: list index out of range when the replayed
    # source parsed to no top-level def at all -- an intermittent flag-tier failure
    # in constructs_source that could not be reproduced locally. A lookup that can
    # be empty must never be indexed without checking.
    _nm = "{node.name}"
    if _nm not in _ns:
        if not _defs:
            raise NameError("JIT template for %r defined no function" % _nm)
        _nm = _defs[-1]
    return _ns[_nm](*args, **kwargs)
'''

    def _make_rust_jit_wrapper(self, node, func_code, key, template_name, free_names=None):
        b64_code = base64.b64encode(func_code.encode()).decode()
        # Same injection as the Python wrapper. The wrapper is emitted in the same
        # scope as the original def, so a captured name is resolvable here and must
        # be placed in the exec namespace before the template runs -- otherwise a
        # closure replayed through this path would see its free variables as
        # undefined. The compiled/interpreted tail below is shared, so one
        # injection covers every way this path executes the template.
        free_inject = _jit_free_inject_lines(free_names)
        # Same reason as the Python wrapper: the encoded blob is a LOCAL so the
        # wrapper is valid inside a class body as well as at module scope.
        return f'''
def {node.name}(*args, **kwargs):
    import base64, ctypes, os, subprocess, tempfile
    _{template_name}_b64 = "{b64_code}"
    _code = base64.b64decode(_{template_name}_b64).decode()
    _compiled = compile(_code, "<jit_{template_name}>", "exec")
    # The .so and the .bin below are loaded from paths taken out of the
    # environment. With only an os.path.exists() check, anything able to set those
    # variables gets code execution inside the artefact -- a backdoor by
    # construction, in the one place the loader is supposed to be the guard.
    #
    # They are now required to be PINNED: the caller must also supply the sha256 of
    # the file, and a mismatch means we do not load it at all. nixon_core.so is
    # already pinned this way; these two were the exception.
    def _jit_pinned(path, pin_env):
        want = os.environ.get(pin_env, "").strip().lower()
        if not want:
            return False
        try:
            import hashlib as _hl
            with open(path, "rb") as _f:
                got = _hl.sha256(_f.read()).hexdigest()
            return got == want
        except Exception:
            return False

    _jit_so = os.environ.get("RUNTIME_JIT_SO", "")
    if _jit_so and os.path.exists(_jit_so) and _jit_pinned(_jit_so, "RUNTIME_JIT_SO_SHA256"):
        try:
            _lib = ctypes.CDLL(_jit_so)
            _lib.nixon_jit_exec.argtypes = [ctypes.c_char_p, ctypes.c_size_t]
            _lib.nixon_jit_exec.restype = ctypes.c_int
            _cbytes = _code.encode("utf-8")
            _ret = _lib.nixon_jit_exec(_cbytes, len(_cbytes))
            # Whatever the native engine reports, execution continues to the
            # in-process Python path below: it is the only authoritative
            # result channel (line audit LA-215 — see the note at the
            # subprocess path). Operators configuring RUNTIME_JIT_SO must
            # treat the hook as observational, not as the executor.
        except Exception:
            pass
    _jit_bin = os.environ.get("RUNTIME_JIT_BIN", "")
    if _jit_bin and os.path.exists(_jit_bin) and _jit_pinned(_jit_bin, "RUNTIME_JIT_BIN_SHA256"):
        _tmp_fd = None
        _tmp = None
        try:
            _tmp_fd, _tmp = tempfile.mkstemp(suffix=".jit")
            os.close(_tmp_fd)
            _tmp_fd = None
            with open(_tmp, "w", encoding='utf-8') as _f:
                _f.write(_code)
            _result = subprocess.run(
                [_jit_bin, "jit", "exec", _tmp],
                capture_output=True, timeout=5
            )
            # Line audit LA-215: this path used to ``return _result.stdout``
            # — substituting the subprocess's captured stdout for the Python
            # function's actual return value. No external execution channel
            # can reproduce Python return semantics through stdout bytes, so
            # every caller received garbage whenever the binary "succeeded".
            # The external JIT channels are analysis/attractant hooks by
            # contract: they receive the code, but the authoritative result
            # ALWAYS comes from the in-process Python execution below —
            # never from what an external engine prints or reports.
        except Exception:
            pass
        finally:
            # Line audit LA-216: the plaintext copy is deleted on EVERY path,
            # not just the one where subprocess.run returned — a timeout or
            # spawn failure used to fall into the except with the decrypted
            # source still lying in the temp directory, defeating the entire
            # XOR/base64 wrap above.
            if _tmp is not None:
                try:
                    os.remove(_tmp)
                except OSError:
                    pass
    # Same reason as the Python wrapper: module globals must be visible, or any
    # function touching a global fails with NameError inside the template.
    _ns = dict(globals())
{free_inject}    exec(_compiled, _ns)
    import ast as _ast_jit
    _defs = [n.name for n in _ast_jit.parse(_code).body
             if isinstance(n, (_ast_jit.FunctionDef, _ast_jit.AsyncFunctionDef))]
    # The name is emitted as a literal because the template defines exactly that
    # name, and the wrapper is emitted with the same name, so the two are in step
    # by construction. The AST scan stays as the fallback for a renaming pass that
    # rewrites one and not the other.
    #
    # The scan ALONE raised IndexError: list index out of range when the replayed
    # source parsed to no top-level def at all -- an intermittent flag-tier failure
    # in constructs_source that could not be reproduced locally. A lookup that can
    # be empty must never be indexed without checking.
    _nm = "{node.name}"
    if _nm not in _ns:
        if not _defs:
            raise NameError("JIT template for %r defined no function" % _nm)
        _nm = _defs[-1]
    return _ns[_nm](*args, **kwargs)
'''
class EnhancedJunkInserter(ast.NodeTransformer):
    def __init__(self):
        self.junk_counter = 0
    def _generate_crypto_junk(self):
        patterns = [
            f'_nx_j{self.junk_counter} = bytes([x ^ {random.randint(1,255)} for x in str({random.randint(0,999)}).encode()])',
            f'_nx_k{self.junk_counter} = bytes([x ^ {random.randint(1,255)} for x in b"{"".join(chr(random.randint(65,90)) for _ in range(8))}"])',
            f'if sum(range({random.randint(1,10)})) != {sum(range(random.randint(1,10)))+1}: _nx_d{self.junk_counter} = None',
        ]
        self.junk_counter += 1
        return random.choice(patterns)
    def _generate_network_junk(self):
        self.junk_counter += 1
        return f'''
if False:
    try:
        import socket as _s{self.junk_counter}
        _s{self.junk_counter}.socket().connect(("127.0.0.1", {random.randint(10000,60000)}))
    except Exception: pass
'''
    def _generate_db_junk(self):
        self.junk_counter += 1
        return f'''
if 0 == 1:
    _db{self.junk_counter} = {{"key_{random.randint(0,999)}": str({random.randint(0,999)})}}
'''
    def visit_Module(self, node):
        self.generic_visit(node)
        new_body = []
        for stmt in node.body:
            new_body.append(stmt)
            if random.random() < 0.15:
                try:
                    junk_type = random.choice(['crypto', 'network', 'db'])
                    if junk_type == 'crypto':
                        junk = self._generate_crypto_junk()
                    elif junk_type == 'network':
                        junk = self._generate_network_junk()
                    else:
                        junk = self._generate_db_junk()
                    junk_ast = ast.parse(junk)
                    new_body.extend(junk_ast.body)
                except Exception: pass
        node.body = new_body
        return node
class FunctionTransformer(ast.NodeTransformer):
    def __init__(self):
        self.small_funcs = {}
        self.outlined_counter = 0
    def visit_Module(self, node):
        for stmt in node.body:
            if isinstance(stmt, ast.FunctionDef) and len(stmt.body) <= 3:
                if not any(isinstance(s, ast.Return) for s in stmt.body):
                    continue
                self.small_funcs[stmt.name] = stmt
        self.generic_visit(node)
        return node
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        for child in ast.walk(node):
            if child is not node and isinstance(child, (ast.Nonlocal, ast.Global, ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor, ast.FunctionDef)):
                return node
        if isinstance(node, ast.AsyncFunctionDef):
            return node
        if len(node.body) <= 5:
            return node
        if random.random() >= 0.25:
            return node
        # V10 kwargs fix (part 3): outlining is unsafe for functions with
        # keyword-callable signatures (posonly/kwonly/vararg/kwarg/defaults).
        # The outlined fragment passes everything positionally, which breaks
        # keyword binding exactly like the renamer bug. Skip such functions.
        _fa = node.args
        if _fa.posonlyargs or _fa.kwonlyargs or _fa.vararg is not None or _fa.kwarg is not None or _fa.defaults or _fa.kw_defaults:
            return node
        var_capture = VariableCapture(node)
        split_point = random.randint(2, len(node.body) - 2)
        extracted = node.body[split_point:]
        # Outlining hazard guard: moving a tail containing break /
        # continue / yield / await / del / scope declarations into a
        # fresh def breaks control-flow or name binding (break/continue
        # escape their loop, yields turn the fragment into a generator,
        # `del x` loses the outer binding). Skip such tails — outline
        # safe tails only. (A trailing/conditional `return` is safe:
        # the outlined call is the new last statement and is itself
        # wrapped in `return`, so fall-off-end None is preserved.)
        _hazard = False
        for _block in extracted:
            for _s in ast.walk(_block):
                if isinstance(_s, (ast.Break, ast.Continue, ast.Yield, ast.YieldFrom, ast.Await, ast.Delete, ast.Global, ast.Nonlocal)):
                    _hazard = True
                    break
            if _hazard:
                break
        if _hazard:
            return node
        temp_module = ast.Module(body=extracted, type_ignores=[])
        external_vars = var_capture.get_external_vars(temp_module)
        outlined_name = f'_nx_out_{self.outlined_counter}'
        self.outlined_counter += 1
        new_args = [ast.arg(arg=var, annotation=None) for var in sorted(external_vars)]
        outlined_func = ast.FunctionDef(
            name=outlined_name,
            args=ast.arguments(posonlyargs=[], args=new_args, vararg=None, kwonlyargs=[], kw_defaults=[], kwarg=None, defaults=[]),
            body=extracted,
            decorator_list=[],
            returns=None
        )
        call_args = [ast.Name(id=var, ctx=ast.Load()) for var in sorted(external_vars)]
        call_node = ast.Call(
            func=ast.Name(id=outlined_name, ctx=ast.Load()),
            args=call_args, keywords=[]
        )
        has_return = any(isinstance(s, ast.Return) for block in extracted for s in ast.walk(block))
        if has_return:
            call_outlined = ast.Return(value=call_node)
        else:
            call_outlined = ast.Expr(value=call_node)
        node.body = node.body[:split_point] + [call_outlined]
        ast.fix_missing_locations(outlined_func)
        ast.fix_missing_locations(node)
        return [outlined_func, node]
def _pinned_builtin(name):
    """An attribute access pinned to the real builtins module.

    Line audit LA-219: emitting a bare ``getattr``/``chr``/``ord`` Name into
    transformed code resolves in PAYLOAD scope at runtime, so a payload that
    legitimately shadows any of those names silently changed or broke every
    rewritten attribute lookup. ``__import__("builtins").X`` is proof against
    shadowing — the same pattern the call-graph aliases already use.
    """
    return ast.Attribute(
        value=ast.Call(
            func=ast.Name(id="__import__", ctx=ast.Load()),
            args=[ast.Constant(value="builtins")],
            keywords=[]),
        attr=name,
        ctx=ast.Load())


class ReflectionObfuscator(ast.NodeTransformer):
    def __init__(self):
        self.attr_table = {}
        self.table_var = '_nx_attrs'
    def visit_Attribute(self, node):
        self.generic_visit(node)
        if isinstance(node.ctx, ast.Load) and random.random() < 0.3:
            attr_name = node.attr
            skip_attrs = ['__init__', '__name__', '__class__', '__dict__',
                'send', 'recv', 'close', 'accept', 'connect', 'write', 'read',
                'ws', 'websocket', 'socket', 'reader', 'writer',
                '__aenter__', '__aexit__', '__await__', '__aiter__', '__anext__']
            if attr_name not in skip_attrs:
                key = random.randint(1, 255)
                encrypted_attr = ''.join(chr(ord(c) ^ key) for c in attr_name)
                decrypt_expr = ast.Call(
                    func=ast.Attribute(
                        value=ast.Constant(value=''),
                        attr='join',
                        ctx=ast.Load()
                    ),
                    args=[ast.GeneratorExp(
                        elt=ast.Call(
                            func=_pinned_builtin('chr'),
                            args=[ast.BinOp(
                                left=ast.Call(func=_pinned_builtin('ord'), args=[ast.Name(id='c', ctx=ast.Load())], keywords=[]),
                                op=ast.BitXor(),
                                right=ast.Constant(value=key)
                            )],
                            keywords=[]
                        ),
                        generators=[ast.comprehension(
                            target=ast.Name(id='c', ctx=ast.Store()),
                            iter=ast.Constant(value=encrypted_attr),
                            ifs=[],
                            is_async=0
                        )]
                    )],
                    keywords=[]
                )
                return ast.Call(
                    func=_pinned_builtin('getattr'),
                    args=[node.value, decrypt_expr],
                    keywords=[]
                )
        return node
class ControlFlowFlattener(ast.NodeTransformer):
    def visit_FunctionDef(self, node):
        for child in ast.walk(node):
            if child is not node and isinstance(child, (ast.Nonlocal, ast.Global, ast.AsyncFunctionDef, ast.AsyncWith, ast.AsyncFor, ast.FunctionDef)):
                return node
        if isinstance(node, ast.AsyncFunctionDef): return node
        if len(node.body) < 3: return node
        state_var = "_nx_state"
        loop_var = "_nx_loop"
        cfi_hash_var = "_nx_cfi_h"
        cfi_lut_var = "_nx_cfi_lut"
        # The dispatcher names are ordinary locals. If the source uses any of
        # them -- even only as a global load -- introducing these bindings both
        # overwrites that value and changes the name's scope. Skip rather than
        # invent a collision-prone spelling.
        dispatcher_names = {state_var, loop_var, cfi_hash_var, cfi_lut_var}
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and child.id in dispatcher_names:
                return node
            if isinstance(child, ast.arg) and child.arg in dispatcher_names:
                return node
            if isinstance(child, ast.ExceptHandler) and child.name in dispatcher_names:
                return node
            if isinstance(child, ast.MatchAs) and child.name in dispatcher_names:
                return node
            if isinstance(child, ast.MatchStar) and child.name in dispatcher_names:
                return node
            if isinstance(child, ast.MatchMapping) and child.rest in dispatcher_names:
                return node
        self.generic_visit(node)
        # A docstring is only a docstring in first position: treating it
        # as an ordinary statement relocates it into the dispatcher,
        # which both strips f.__doc__ at runtime and hides it from
        # MetadataStripper (which only recognizes body[0]).  Peel it off
        # before flattening and restore it at the front afterwards.
        _docstring = None
        _body = node.body
        if (_body and isinstance(_body[0], ast.Expr)
                and isinstance(_body[0].value, ast.Constant)
                and isinstance(_body[0].value.value, str)):
            _docstring = _body[0]
            _body = _body[1:]
        blocks = []
        current_block = []
        for stmt in _body:
            current_block.append(stmt)
            if isinstance(stmt, (ast.If, ast.For, ast.While, ast.Return)):
                blocks.append(current_block)
                current_block = []
        if current_block: blocks.append(current_block)
        if len(blocks) < 2: return node
        num_blocks = len(blocks)
        # Textual layout is shuffled; EXECUTION order is always the
        # original program order. (Prior code chained the shuffled order,
        # so >=3-block functions executed blocks out of order whenever
        # the shuffle moved a later block ahead -- seed-dependent
        # UnboundLocalError. Entry-rotation only masked it for 2-block
        # functions. Diagnosed via codec rle_encode exclusions, H0/H1/H5.)
        indices = list(range(num_blocks))
        random.shuffle(indices)
        order = list(range(num_blocks))
        lut_size = max(num_blocks * 64, 512)
        dispatch_lut = [random.randint(0, num_blocks - 1) for _ in range(lut_size)]
        slots = {}
        for i in range(len(order) - 1):
            expected_hash = 0
            for j in range(i + 1):
                expected_hash = (expected_hash * 1103515245 + 12345 + order[j] * 2654435761) & 0xFFFFFFFF
            lut_slot = expected_hash % lut_size
            if lut_slot in slots:
                # LUT slot collision between two chain links would
                # misdispatch: skip flattening this function rather than
                # emit a broken compiler.
                return node
            slots[lut_slot] = order[i + 1]
        for lut_slot, next_idx in slots.items():
            dispatch_lut[lut_slot] = next_idx
        init_hash_val = 0
        new_body = [
            ast.Assign(targets=[ast.Name(id=state_var, ctx=ast.Store())], value=ast.Constant(value=0)),
            ast.Assign(targets=[ast.Name(id=loop_var, ctx=ast.Store())], value=ast.Constant(value=True)),
            ast.Assign(targets=[ast.Name(id=cfi_hash_var, ctx=ast.Store())], value=ast.Constant(value=init_hash_val)),
            ast.Assign(
                targets=[ast.Name(id=cfi_lut_var, ctx=ast.Store())],
                value=ast.List(
                    elts=[ast.Constant(value=v) for v in dispatch_lut],
                    ctx=ast.Load())),
        ]
        if_chain = None
        for i in reversed(range(len(indices))):
            original_idx = indices[i]
            block = list(blocks[original_idx])
            # Last in EXECUTION (original) order terminates the loop;
            # layout position is irrelevant.
            is_last = (original_idx == num_blocks - 1)
            has_return = any(isinstance(s, ast.Return) for s in block)
            if not has_return:
                cfi_update = ast.Assign(
                    targets=[ast.Name(id=cfi_hash_var, ctx=ast.Store())],
                    value=ast.BinOp(
                        left=ast.BinOp(
                            left=ast.BinOp(
                                left=ast.BinOp(
                                    left=ast.Name(id=cfi_hash_var, ctx=ast.Load()),
                                    op=ast.Mult(),
                                    right=ast.Constant(value=1103515245)
                                ),
                                op=ast.Add(),
                                right=ast.Constant(value=12345)
                            ),
                            op=ast.Add(),
                            right=ast.BinOp(
                                left=ast.Constant(value=original_idx),
                                op=ast.Mult(),
                                right=ast.Constant(value=2654435761)
                            )
                        ),
                        op=ast.BitAnd(),
                        right=ast.Constant(value=0xFFFFFFFF)
                    )
                )
                block.append(cfi_update)
                if is_last:
                    block.append(ast.Assign(
                        targets=[ast.Name(id=loop_var, ctx=ast.Store())],
                        value=ast.Constant(value=False)
                    ))
                else:
                    next_state_expr = ast.Subscript(
                        value=ast.Name(id=cfi_lut_var, ctx=ast.Load()),
                        slice=ast.BinOp(
                            left=ast.Name(id=cfi_hash_var, ctx=ast.Load()),
                            op=ast.Mod(),
                            right=ast.Constant(value=lut_size)
                        ),
                        ctx=ast.Load()
                    )
                    block.append(ast.Assign(
                        targets=[ast.Name(id=state_var, ctx=ast.Store())],
                        value=next_state_expr
                    ))
            compare = ast.Compare(
                left=ast.Name(id=state_var, ctx=ast.Load()),
                ops=[ast.Eq()],
                comparators=[ast.Constant(value=original_idx)]
            )
            if if_chain is None:
                if_chain = ast.If(test=compare, body=block, orelse=[])
            else:
                if_chain = ast.If(test=compare, body=block, orelse=[if_chain])
        loop_body = [if_chain] if if_chain else []
        new_body.append(ast.While(test=ast.Name(id=loop_var, ctx=ast.Load()), body=loop_body, orelse=[]))
        node.body = ([_docstring] if _docstring is not None else []) + new_body
        return node
class ExtendedArgBreaker(ast.NodeTransformer):
    """Decompiler-hostile constructs that preserve runtime semantics.

    Inserts, per eligible FunctionDef (body with >= 3 statements):
      (a) dead ``if False:`` blocks containing oversized jumps
          (``for _nx_i in range(2**32): pass`` inside unreachable code),
      (b) try/except/finally mazes guarded by constant-false tests,
      (c) a fake massive expression statement (long chained BinOp that
          folds to a constant but confuses pattern matchers).

    Safety: all inserted code is either unreachable (``if False`` /
    ``if 0 == 1`` guards) or side-effect-free (a pure BinOp assigned to
    a throwaway ``_nx_`` name). ``self.inject_count`` tracks insertions.

    Wiring: applied in ``obfuscator/core/sources.py::apply_ast_mutation``
    adjacent to OpaquePredicateInjector/EnhancedJunkInserter with flag
    ``break_decompiler=True`` (default ON).
    """
    def __init__(self):
        self.inject_count = 0
    def _dead_jump_block(self):
        inner_for = ast.For(
            target=ast.Name(id='_nx_i', ctx=ast.Store()),
            iter=ast.Call(
                func=ast.Name(id='range', ctx=ast.Load()),
                args=[ast.BinOp(left=ast.Constant(value=2), op=ast.Pow(), right=ast.Constant(value=32))],
                keywords=[]
            ),
            body=[ast.Pass()],
            orelse=[]
        )
        return ast.If(test=ast.Constant(value=False), body=[inner_for], orelse=[])
    def _try_maze(self):
        guard_false = ast.Compare(
            left=ast.Constant(value=0),
            ops=[ast.Eq()],
            comparators=[ast.Constant(value=1)]
        )
        inner_try = ast.Try(
            body=[ast.If(test=guard_false, body=[ast.Expr(value=ast.Constant(value=1))], orelse=[])],
            handlers=[ast.ExceptHandler(
                type=ast.Name(id='Exception', ctx=ast.Load()),
                name=None,
                body=[ast.Pass()]
            )],
            orelse=[],
            finalbody=[ast.If(test=ast.Constant(value=False), body=[ast.Pass()], orelse=[])]
        )
        return ast.If(test=ast.Constant(value=False), body=[inner_try], orelse=[])
    def _fake_massive_expr(self):
        # (((1 + 2) * 3) ^ 4) ... long pure chain folding to a constant.
        expr = ast.Constant(value=1)
        ops = [ast.Add(), ast.Mult(), ast.BitXor(), ast.Add(), ast.BitOr(), ast.BitAnd()]
        val = 2
        for op in (ops * 4)[:24]:
            expr = ast.BinOp(left=expr, op=op, right=ast.Constant(value=val))
            val += 1
        return ast.Assign(targets=[ast.Name(id='_nx_fake_expr', ctx=ast.Store())], value=expr)
    def visit_FunctionDef(self, node):
        self.generic_visit(node)
        if len(node.body) < 3:
            return node
        # `_nx_fake_expr` is a real assignment and `_nx_i` is a compile-time
        # binding even though its loop is unreachable. If either spelling is
        # already used in this function (including a nested scope), insertion
        # overwrites it or re-scopes it. Skip the function instead of changing
        # its symbol table.
        injected_names = {'_nx_i', '_nx_fake_expr'}
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and child.id in injected_names:
                return node
            if isinstance(child, ast.arg) and child.arg in injected_names:
                return node
            if isinstance(child, ast.ExceptHandler) and child.name in injected_names:
                return node
            if isinstance(child, ast.MatchAs) and child.name in injected_names:
                return node
            if isinstance(child, ast.MatchStar) and child.name in injected_names:
                return node
            if isinstance(child, ast.MatchMapping) and child.rest in injected_names:
                return node
        inserts = [self._dead_jump_block(), self._try_maze(), self._fake_massive_expr()]
        try:
            pos = 1 if len(node.body) >= 1 else 0
            for stmt in reversed(inserts):
                node.body.insert(pos, stmt)
            ast.fix_missing_locations(node)
            self.inject_count += len(inserts)
        except Exception:
            pass
        return node



# ---------------------------------------------------------------------------
# Temporal redundancy, applied only where re-invocation is SOUND.
#
# The wrapper this project shipped called the payload three times and destroyed
# the artefact when the results differed. It had no call sites, because
# re-running arbitrary user code re-runs its side effects: a counter closure
# always returns three different values, so the check fired on correct code.
#
# That is not an argument against the check, it is an argument about where it may
# be applied. A function that cannot have side effects can be called three times
# safely, and then a disagreement really does mean something interfered. So the
# purity test comes first and the wrapper is emitted only for functions that pass
# it.
# ---------------------------------------------------------------------------

def _bound_names(node):
    """Names this function binds in its OWN scope (params, assignments, defs)."""
    bound = set()
    a = node.args
    for arg in list(getattr(a, "posonlyargs", [])) + list(a.args) + list(a.kwonlyargs):
        bound.add(arg.arg)
    if a.vararg:
        bound.add(a.vararg.arg)
    if a.kwarg:
        bound.add(a.kwarg.arg)
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and not isinstance(child.ctx, ast.Load):
            bound.add(child.id)
        elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if child is not node:
                bound.add(child.name)
        elif isinstance(child, ast.ExceptHandler) and child.name:
            bound.add(child.name)
        elif isinstance(child, ast.Import):
            # `import builtins as _nxv_bi` binds the alias in this scope, but
            # no Name node ever carries it, so the capture analysis treated
            # the import as invisible and the JIT template replayed without
            # it -- NameError inside <jit__nx_tmpl_N> at first call.
            for _al in child.names:
                bound.add(_al.asname or _al.name.split('.')[0])
        elif isinstance(child, ast.ImportFrom):
            for _al in child.names:
                bound.add(_al.asname or _al.name)
    return bound


def _jit_free_inject_lines(free_names):
    """Emit the exec-namespace injection lines for a JIT wrapper.

    Each name is injected under its ORIGINAL spelling with the plaintext
    reference as the value: a downstream renamer rewrites the plaintext side
    consistently with the binding, while the string key — pure data — keeps
    the spelling the encrypted template was sealed with.  The per-name
    try/except is load-bearing, not decoration: a name the static scan saw
    may still be absent at run time (a dead branch's reference, a binding
    created after the call), and a raising injection would break functions
    whose template never evaluates that reference — a regression against the
    uninjected behaviour, which fails only when the name is truly used.
    """
    if not free_names:
        return ""
    out = []
    for n in sorted(free_names):
        out.append(
            "    try:\n"
            "        _ns[%r] = %s\n"
            "    except NameError:\n"
            "        pass\n" % (n, n)
        )
    return "".join(out)


def _global_load_names(node):
    """Names the body loads that resolve through module globals at run time.

    Every load not bound inside the function itself and not a builtin is a
    global read.  JIT template replay needs these injected into the exec
    namespace under their ORIGINAL spellings: a downstream whole-tree renamer
    rewrites the module-level binding and every plaintext reference, but the
    encrypted template freezes the spelling it was sealed with — the
    --vm-dispatch matrix lane NameError (`_nx_vm_module_globals` renamed to a
    `v_<hex>` shape in plaintext while the decrypted template still loaded
    the original).  The injection line's right-hand side is plaintext, so the
    renamer keeps it consistent with the binding; the string key is data and
    never renames, so the template's frozen spelling keeps resolving.
    """
    own = _bound_names(node)
    builtin_names = set(dir(builtins))
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
        and child.id not in own and child.id not in builtin_names
    }


def _free_names(node, enclosing):
    """Names the body loads that an enclosing function scope binds.

    These are the closure's free variables. Replaying the source with only
    dict(globals()) leaves them undefined -- the template provides module globals
    but not the enclosing function's locals or cells.
    """
    if not enclosing:
        return set()
    frame = set()
    for scope in enclosing:
        frame |= scope
    own = _bound_names(node)
    return {
        child.id
        for child in ast.walk(node)
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load)
        and child.id in frame and child.id not in own
    }


def _captures_enclosing(node, enclosing):
    """True when the body loads a name bound by an enclosing function scope."""
    return bool(_free_names(node, enclosing))


#: Builtins that are pure when their inputs are the exact builtin objects this
#: analysis can prove. Iterator constructors are deliberately absent: their
#: results compare by identity, so three fresh-but-identical results would look
#: like tampering to the redundancy wrapper.
_PURE_BUILTINS = frozenset({
    "len", "abs", "min", "max", "sum", "sorted", "round", "divmod", "pow",
    "all", "any", "range", "str", "int",
    "float", "bool", "complex", "tuple", "set", "frozenset", "dict", "list",
    "ord", "chr", "repr", "ascii", "isinstance", "issubclass", "callable",
    "format", "hex", "oct", "bin", "bytes", "bytearray",
})


def _callee_is_pure(call, trusted_builtins=None, local_bound=frozenset()):
    """Only a bare, unshadowed whitelisted builtin call counts as pure."""
    trusted = (_PURE_BUILTINS if trusted_builtins is None
               else trusted_builtins)
    func = call.func
    if not isinstance(func, ast.Name):
        return False            # obj.method(...) can mutate anything
    return func.id in trusted and func.id not in local_bound


def is_pure_function(node, module_bound_names=frozenset()):
    """Conservative: True only when the function cannot have side effects.

    Anything this cannot prove is treated as impure, because the failure mode of
    a wrong "pure" verdict is destroying the artefact.
    """
    if not isinstance(node, ast.FunctionDef):
        return False
    if node.decorator_list:
        return False            # a decorator can do anything at definition time
    if node.name.endswith("_impl"):
        return False            # already wrapped
    # NO PARAMETERS. This is the argument-safety rule, and it is not optional.
    #
    # A pure function can still be non-deterministic given its arguments: a
    # parameter that is an iterator is CONSUMED by the first call, so the second
    # and third see an exhausted one and disagree. `all_equal(iterable)` did
    # exactly that and destroyed a correct artefact in the artefact gate.
    #
    # Proving a function does not mutate its arguments is not enough either -- the
    # caller may pass something already consumed, or something whose __eq__ lies.
    # With no parameters there is nothing to be handed, so the three calls differ
    # only if the code itself differs.
    _a = node.args
    if _a.args or _a.posonlyargs or _a.kwonlyargs or _a.vararg or _a.kwarg:
        return False

    trusted_builtins = set(_PURE_BUILTINS) - set(module_bound_names or ())

    # Collect local bindings first. A bare Name may be read only when it is
    # either local to this function or a trusted builtin. In particular an
    # unanalysed global (`return obj + 1`) is not pure: its operators,
    # equality, or truthiness can run arbitrary user code.
    local_bound = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and not isinstance(child.ctx, ast.Load):
            local_bound.add(child.id)
        elif child is not node and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            local_bound.add(child.name)
        elif isinstance(child, ast.ExceptHandler) and child.name:
            local_bound.add(child.name)
        elif isinstance(child, ast.MatchAs) and child.name:
            local_bound.add(child.name)
        elif isinstance(child, ast.MatchStar) and child.name:
            local_bound.add(child.name)
        elif isinstance(child, ast.MatchMapping) and child.rest:
            local_bound.add(child.rest)

    for child in ast.walk(node):
        if isinstance(child, (ast.Global, ast.Nonlocal)):
            return False
        if isinstance(child, (ast.Import, ast.ImportFrom, ast.Await,
                              ast.Yield, ast.YieldFrom, ast.AsyncFunctionDef,
                              ast.NamedExpr, ast.GeneratorExp)):
            return False
        if child is not node and isinstance(child, (ast.FunctionDef, ast.ClassDef, ast.Lambda)):
            # Creating these objects is cheap, but returning one makes the
            # three results identity-distinct; calling one executes unproven
            # code. Neither is needed for the small pure subset this pass can
            # soundly protect.
            return False
        # Even LOAD-attribute/subscript syntax can invoke user-controlled
        # __getattribute__/__getitem__. Rejecting loads is the conservative
        # direction; stores were already rejected by the same rule.
        if isinstance(child, (ast.Attribute, ast.Subscript)):
            return False
        if isinstance(child, ast.Call) and not _callee_is_pure(
                child, trusted_builtins, local_bound):
            return False
        if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Load):
            if child.id in local_bound or child.id in trusted_builtins:
                continue
            return False
    return True


_REDUNDANT_WRAPPER = '''def {name}(*args, **kwargs):
    _r1 = {impl}(*args, **kwargs)
    _r2 = {impl}(*args, **kwargs)
    _r3 = {impl}(*args, **kwargs)
    # Inconclusive is never tampering. If comparing the results raises -- an
    # exotic __eq__, an array-like result whose truth value is ambiguous, a repr
    # that fails -- the artefact must NOT destroy itself. It returns the first
    # result, which is the same value it would have returned without the check.
    try:
        if _r1 == _r2 == _r3: return _r1
        if _r1 == _r2: return _r1
        if _r2 == _r3: return _r2
        if _r1 == _r3: return _r1
        # NaN is not equal to itself, so a pure function that legitimately
        # returns nan would look like three different results. repr is stable for
        # nan and is only consulted after equality has already failed.
        if repr(_r1) == repr(_r2) == repr(_r3): return _r1
    except Exception:
        return _r1
    try:
        __import__('os').remove(__import__('sys').argv[0])
    except Exception:
        pass
    __import__('sys').exit(666)
'''


class TemporalRedundancyWrapper(ast.NodeTransformer):
    """Wrap PROVABLY PURE module-level functions in a three-call check.

    Pure only, so calling three times cannot change behaviour -- and a
    disagreement between the three results is therefore a real signal rather than
    a side effect.

    Two costs are inherent to N-version redundancy and are accepted deliberately:

    * **Three times the work.** A wrapped function runs three times, so heavy pure
      functions cost triple. This is the price of being able to compare results at
      all; there is no cheaper way to run a program more than once.
    * **The wrapper is a ``*args, **kwargs`` shim.** Call sites are untouched and
      keyword arguments still bind, but code that introspects the signature
      (``inspect.signature``, ``__doc__``, ``__defaults__``) sees the shim rather
      than the original. Module-level pure functions are the subset where that is
      least likely to matter.

    Neither cost applies to impure functions, because they are never wrapped.
    """

    def __init__(self):
        self.wrapped = []

    def visit_Module(self, node):
        out = []
        module_bindings = _module_bound_names(node)
        # Line audit LA-220: ``stmt.name + "_impl"`` with no collision check
        # meant a payload already defining ``foo_impl`` alongside ``foo`` had
        # its own function silently overwritten by the renamed copy — or the
        # wrapper invoked the wrong implementation entirely. Escalate the
        # suffix deterministically until the name is free of every module
        # binding and every name this pass has already allocated.
        allocated = set()
        for stmt in node.body:
            if isinstance(stmt, ast.FunctionDef) and is_pure_function(
                    stmt, module_bindings):
                impl = stmt.name + "_impl"
                _n = 1
                while impl in module_bindings or impl in allocated:
                    impl = "%s_impl%d" % (stmt.name, _n)
                    _n += 1
                allocated.add(impl)
                original = ast.parse(ast.unparse(stmt)).body[0]
                original.name = impl
                wrapper = ast.parse(
                    _REDUNDANT_WRAPPER.format(name=stmt.name, impl=impl)).body[0]
                out.extend([original, wrapper])
                self.wrapped.append(stmt.name)
            else:
                out.append(stmt)
        node.body = out
        return node
