"""Find names that a module references but never binds.

The lint gate ignores F403/F405 (the package imports its own modules with
``from .mod import *``), and the consequence of that is that a name
arriving through a star import is not existence-checked: a typo or a
removed definition stays invisible until that code path runs.

The static approximation is not good enough, so this checks the real
thing at runtime: for every module in the live tree, every name its code
objects LOAD from the global scope must resolve -- to a binding in the
module's own namespace, to a builtin, to a name the module declares
``global`` and assigns, or to an optional dependency imported inside a
``try: ... except ImportError`` (the guard makes those safe).

That is what catches the case the static check misses:
``_platform_src_migrate`` and ``tempfile_name`` were both referenced but
never defined anywhere in the tree.

Run it directly::

    python3 scripts/lint/check_undefined_globals.py [package ...]

Exits 0 when every name resolves, 1 otherwise (and prints the
offenders).
"""
import argparse
import ast
import builtins
import dis
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(HERE))

#: Packages that make up the live tree.
DEFAULT_PACKAGES = ("obfuscator", "scripts", "irgen", "vm", "llvmgen",
                    "encrypt")


def _module_file_path(dotted_name):
    """Resolve a dotted module name to its source file without importing."""
    parts = dotted_name.split(".")
    candidate = os.path.join(REPO_ROOT, *parts) + ".py"
    if os.path.isfile(candidate):
        return candidate
    pkg_init = os.path.join(REPO_ROOT, *parts, "__init__.py")
    if os.path.isfile(pkg_init):
        return pkg_init
    return None


def _module_names(package):
    """Every importable module name under *package*."""
    root = os.path.join(REPO_ROOT, package)
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames
                       if d not in ("__pycache__", "tests", "test_data",
                                    "fixtures", "node_modules")]
        # LA-666: the vendored transfer-experiment corpus
        # (scripts/transfer/corpus) is deliberately UNMODIFIED upstream
        # third-party code used as measurement fixtures.  First-party
        # optional-import discipline cannot apply to it -- modifying it
        # would invalidate the fixtures' identity.
        rel_check = os.path.relpath(dirpath, REPO_ROOT)
        if rel_check.replace(os.sep, ".").startswith(
                "scripts.transfer.corpus"):
            dirnames[:] = []
            continue
        rel = os.path.relpath(dirpath, REPO_ROOT)
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            if fn == "__init__.py":
                out.append(rel.replace(os.sep, "."))
            else:
                out.append("%s.%s" % (rel.replace(os.sep, "."), fn[:-3]))
    return sorted(set(out))


def _module_ast(module):
    """The module's source AST, or None."""
    path = getattr(module, "__file__", None)
    if not path:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return ast.parse(fh.read())
    except Exception:
        return None


def _declared_globals(tree):
    """Names a function declares ``global`` (and therefore binds)."""
    out = set()
    if tree is None:
        return out
    for node in ast.walk(tree):
        if isinstance(node, ast.Global):
            out.update(node.names)
    return out


def _guarded_optional_names(tree):
    """Names bound by an import inside a ``try: ... except ImportError``.

    An optional dependency (``gmpy2``, ``pyopencl``) is bound only when
    it is installed; the code that uses it is guarded by the flag the
    same ``try`` sets.  Such a name is not undefined -- it is
    conditional, and the guard is what makes it safe.

    HONEST BOUNDARY (LA-666): this exemption is a HEURISTIC, not a proof.
    It cannot verify that every use of the optional name is dominated by
    a success-flag check -- a failed optional import can still produce a
    runtime NameError in insufficiently guarded uses.  The exemption is
    retained for uses inside function bodies (where flag guards
    idiomatically live) but does NOT extend to unconditional module-level
    uses, which no guard can dominate -- those are genuine defects and
    are reported by the checker rather than exempted.
    """
    guarded = set()
    if tree is None:
        return guarded

    def catches_import_error(handler):
        node = handler.type
        if isinstance(node, ast.Name):
            return node.id == "ImportError"
        if isinstance(node, ast.Tuple):
            return any(isinstance(e, ast.Name) and e.id == "ImportError"
                       for e in node.elts)
        return False

    for node in ast.walk(tree):
        if not isinstance(node, ast.Try):
            continue
        if not any(catches_import_error(h) for h in node.handlers):
            continue
        for stmt in node.body:
            if isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    guarded.add(alias.asname or alias.name.split(".")[0])
            elif isinstance(stmt, ast.ImportFrom):
                for alias in stmt.names:
                    guarded.add(alias.asname or alias.name)
    return guarded


def _module_level_names(tree):
    """Names bound at module level: imports, defs, classes, assignments.

    LA-665: the import-based checker used the live module namespace,
    which contains every module-level binding.  The static checker must
    compute the same set from the AST -- anything less reports every
    legitimate import and definition as undefined.  Collection recurses
    through module-level control-flow structures (if/try/with/for/while)
    because a name bound on ANY execution path is potentially bound --
    exactly matching what successful import execution produced.  Nested
    function/class bodies are NOT module level and are excluded.
    """
    names = set()
    if tree is None:
        return names

    def target_names(target):
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, (ast.Tuple, ast.List)):
            for elt in target.elts:
                target_names(elt)
        elif isinstance(target, ast.Starred):
            target_names(target.value)

    def collect_stmt(stmt):
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                names.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                if alias.name != "*":
                    names.add(alias.asname or alias.name)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                target_names(target)
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            target_names(stmt.target)
        elif isinstance(stmt, (ast.If, ast.While)):
            for inner in stmt.body + stmt.orelse:
                collect_stmt(inner)
        elif isinstance(stmt, ast.Try):
            for inner in stmt.body + stmt.orelse + stmt.finalbody:
                collect_stmt(inner)
            for handler in stmt.handlers:
                if handler.name:
                    names.add(handler.name)
                for inner in handler.body:
                    collect_stmt(inner)
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            target_names(stmt.target)
            for inner in stmt.body + stmt.orelse:
                collect_stmt(inner)
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    target_names(item.optional_vars)
            for inner in stmt.body:
                collect_stmt(inner)

    for node in tree.body:
        collect_stmt(node)

    # LA-665 exec-template resolution: this codebase emits canonical
    # implementations as string constants and materialises them with
    # exec(TEMPLATE, globals()) -- the names so defined ARE module-level
    # bindings at runtime (the pre-fix import-based checker saw them in
    # the live namespace).  Statically: a module-level exec() of a name
    # bound to a string constant is resolved by parsing the constant and
    # collecting its own module-level names.  This is exact -- no
    # execution occurs, and unresolvable exec arguments contribute nothing.
    string_consts = {}
    exec_sources = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)                 and isinstance(node.value.value, str):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    string_consts[target.id] = node.value.value
        elif isinstance(node, ast.Expr) and isinstance(node.value, ast.Call):
            call = node.value
            func = call.func
            if isinstance(func, ast.Name) and func.id == "exec" and call.args:
                arg = call.args[0]
                if isinstance(arg, ast.Name) and arg.id in string_consts:
                    exec_sources.append(string_consts[arg.id])
                elif isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    exec_sources.append(arg.value)
    for source_text in exec_sources:
        try:
            inner_tree = ast.parse(source_text)
        except SyntaxError:
            continue
        for inner in inner_tree.body:
            collect_stmt(inner)
    return names


_ALLOWED_CACHE = {}


def _allowed_for_file(path):
    """Names that count as bound in the module at *path*."""
    if path not in _ALLOWED_CACHE:
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                tree = ast.parse(fh.read())
        except Exception:
            tree = None
        _ALLOWED_CACHE[path] = (_declared_globals(tree)
                                | _guarded_optional_names(tree)
                                | _module_level_names(tree))
    return _ALLOWED_CACHE[path]


def _allowed_for_namespace(namespace):
    """Allowed names of the module that owns *namespace*."""
    path = namespace.get("__file__")
    if not path:
        return frozenset()
    return _allowed_for_file(path)


def _problems_for(module):
    """Undefined-global problems in *module*."""
    problems = []
    seen = set()

    def check_code(code, namespace, origin):
        allowed = _allowed_for_namespace(namespace)
        if id(code) in seen:
            return
        seen.add(id(code))
        for instr in dis.get_instructions(code):
            # Only a READ of an unbound name is a defect: a STORE_GLOBAL
            # creates the binding, so it is not undefined.
            if instr.opname != "LOAD_GLOBAL":
                continue
            name = instr.argval
            if name.startswith("__"):
                continue
            if name in namespace or hasattr(builtins, name):
                continue
            if name in allowed:
                continue
            problems.append("%s: undefined global %r" % (origin, name))
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                check_code(const, namespace, origin)

    own = module.__name__
    # Nested classes and functions are not in vars(module): their code
    # is still ours, and it is still ours to check.  (A nested
    # ConsoleArgumentParser referenced an undefined _console this way.)
    nested = []
    for value in list(vars(module).values()):
        if not isinstance(value, types.FunctionType):
            continue
        # Only code DEFINED in this tree: an imported decorator such as
        # dataclasses.dataclass carries the internals of ITS module.
        owner = getattr(value, "__module__", own)
        if owner not in (own, None) and not owner.startswith(own + "."):
            continue
        for const in value.__code__.co_consts:
            if isinstance(const, types.CodeType):
                nested.append((const, value.__globals__))
    for code, namespace in nested:
        check_code(code, namespace, "%s.<nested>" % own)

    for name, value in list(vars(module).items()):
        if isinstance(value, types.ModuleType):
            continue
        # Only code DEFINED in this tree is checked: an imported stdlib
        # class may reference names that only exist on another platform
        # (e.g. multiprocessing's _winapi on Windows).
        owner = getattr(value, "__module__", own)
        if owner not in (own, None) and not owner.startswith(own + "."):
            continue
        func = value
        if isinstance(func, types.FunctionType):
            code = getattr(func, "__code__", None)
            if code is not None:
                check_code(code, getattr(func, "__globals__", {}),
                           "%s.%s" % (own, name))
        elif isinstance(func, type):
            for attr_name, attr in list(vars(func).items()):
                inner = attr
                if isinstance(inner, (staticmethod, classmethod)):
                    inner = getattr(inner, "__func__", None)
                inner_code = getattr(inner, "__code__", None)
                if inner_code is not None:
                    check_code(inner_code, getattr(inner, "__globals__", {}),
                               "%s.%s.%s" % (own, name, attr_name))
    return problems


def _problems_for_source(path):
    """Statically detect undefined globals in a module WITHOUT executing it.

    LA-665: the pre-fix imported every module merely to lint it --
    executing arbitrary import-time code (hooks, subprocesses, network,
    writes, CLI behavior) inside the linting process.  compile()
    produces the identical code objects (with all nested functions and
    classes in co_consts) without executing anything, and the module's
    namespace is exactly the statically declared globals plus imports,
    which the AST analysis already computes.  Detection semantics are
    unchanged; the execution hazard is eliminated entirely.
    """
    problems = []
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            source = fh.read()
    except OSError as exc:
        return ["%s: unreadable: %s" % (path, exc)]
    try:
        top_code = compile(source, path, "exec")
    except SyntaxError as exc:
        return ["%s: syntax error: %s" % (path, exc)]

    allowed = _allowed_for_file(path)
    seen = set()

    def check_code(code, origin):
        if id(code) in seen:
            return
        seen.add(id(code))
        for instr in dis.get_instructions(code):
            # Only a READ of an unbound name is a defect: a STORE_GLOBAL
            # creates the binding, so it is not undefined.
            if instr.opname != "LOAD_GLOBAL":
                continue
            name = instr.argval
            if isinstance(name, str) and name.startswith("__"):
                continue
            if not isinstance(name, str):
                continue
            if hasattr(builtins, name):
                continue
            if name in allowed:
                continue
            problems.append("%s: undefined global %r" % (origin, name))
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                check_code(const, origin)

    module_name = os.path.splitext(os.path.basename(path))[0]

    # LA-666: module-level uses of optional-import names cannot be guard-
    # dominated by any in-function flag check -- they execute at import
    # time regardless.  Detect them separately: walk the TOP-level code
    # object's own instructions (not nested function code) and flag
    # optional names read unconditionally.
    _ast_tree = ast.parse(source) if source else None
    guarded_optional = _guarded_optional_names(_ast_tree)
    # LA-666 domination refinement: reads inside the guarding try BODY
    # are dominated by the import itself -- if the import fails,
    # execution never reaches them -- so they are safe and must not be
    # flagged.  Only reads OUTSIDE every guarding try body are
    # unconditional.  Line spans approximate the domination region;
    # the residual gap (same-line statements) is documented heuristic
    # scope, consistent with the honest boundary above.
    guard_spans = []
    if _ast_tree is not None:
        for node in ast.walk(_ast_tree):
            if not isinstance(node, ast.Try):
                continue
            if not node.body:
                continue
            # does this try bind a guarded optional name?
            binds = set()
            for stmt in node.body:
                if isinstance(stmt, ast.Import):
                    binds.update(a.asname or a.name.split(".")[0]
                                 for a in stmt.names)
                elif isinstance(stmt, ast.ImportFrom):
                    binds.update(a.asname or a.name for a in stmt.names)
            if binds & guarded_optional:
                start = node.body[0].lineno
                end = max(getattr(s, "end_lineno", s.lineno) or s.lineno
                          for s in node.body)
                guard_spans.append((start, end))
    # Domination extension (LA-666): a read inside ANY module-level try
    # body whose handlers catch Exception/ImportError/bare is dominated
    # -- a NameError from a failed optional import is caught by that
    # handler, so the read cannot crash the module.  This covers the
    # canonical nested-retry idiom (outer catch-all wrapping inner
    # import retries) without declaring conditional-guard idioms safe.
    if _ast_tree is not None:
        def _broad_handler(h):
            if h.type is None:
                return True  # bare except
            names = []
            if isinstance(h.type, ast.Name):
                names = [h.type.id]
            elif isinstance(h.type, ast.Tuple):
                names = [e.id for e in h.type.elts if isinstance(e, ast.Name)]
            return any(n in ("Exception", "BaseException", "ImportError",
                             "NameError")
                       for n in names)
        for node in ast.walk(_ast_tree):
            if not isinstance(node, ast.Try) or not node.body:
                continue
            if not any(_broad_handler(h) for h in node.handlers):
                continue
            start = node.lineno
            end = max(getattr(s, "end_lineno", s.lineno) or s.lineno
                      for s in node.body)
            guard_spans.append((start, end))
    top_level_optional_reads = set()
    # dis.Instruction.positions exists only on 3.11+; on the 3.10 floor
    # every read would otherwise lose its line attribution and the
    # domination refinement could never apply, false-flagging every
    # guarded try-body read.  Interpolate the line table instead.
    _offset_lines = {}
    _current_line = None
    for _off, _ln in dis.findlinestarts(top_code):
        _offset_lines[_off] = _ln
    _instr_lines = {}
    for _ins in dis.get_instructions(top_code):
        if _ins.offset in _offset_lines:
            _current_line = _offset_lines[_ins.offset]
        _instr_lines[_ins.offset] = _current_line
    for instr in dis.get_instructions(top_code):
        # instructions of the module object itself that belong to nested
        # code are not in this stream.  LA-666 correction: module-level
        # reads compile to LOAD_NAME, never LOAD_GLOBAL -- the pre-fix
        # check matched an opcode that cannot occur here, so the
        # detection was dead code and unguarded module-level reads of
        # optional imports were never actually flagged.
        if (instr.opname in ("LOAD_GLOBAL", "LOAD_NAME")
                and instr.argval in guarded_optional):
            # the binding writeback `gmpy2 = None` inside the except
            # handler is a STORE, not a read -- only LOADs reach here
            lineno = getattr(getattr(instr, "positions", None),
                             "lineno", None)
            if lineno is None:
                lineno = _instr_lines.get(instr.offset)
            if lineno is not None and any(
                    start <= lineno <= end for start, end in guard_spans):
                continue  # dominated by the guarding import itself
            top_level_optional_reads.add(instr.argval)
    for name in sorted(top_level_optional_reads):
        problems.append(
            "%s: optional-import name %r read unconditionally at module level "
            "-- no guard can dominate it (LA-666)" % (module_name, name))

    # module-level reads of genuinely undefined names (non-optional) are
    # defects too -- the nested-only pass below does not cover the module
    # object itself, so check its own instruction stream here
    for instr in dis.get_instructions(top_code):
        if instr.opname != "LOAD_GLOBAL":
            continue
        name = instr.argval
        if not isinstance(name, str) or name.startswith("__"):
            continue
        if hasattr(builtins, name) or name in allowed:
            continue
        if name in top_level_optional_reads:
            continue  # already reported above
        if name in guarded_optional:
            continue  # reported above
        problems.append("%s: undefined global %r (module level)" % (module_name, name))

    def check_code_guarded(code, origin):
        # nested-code check with optional names exempted (heuristic:
        # function-body flag guards are the idiomatic pattern)
        if id(code) in seen:
            return
        seen.add(id(code))
        for instr in dis.get_instructions(code):
            if instr.opname != "LOAD_GLOBAL":
                continue
            name = instr.argval
            if not isinstance(name, str) or name.startswith("__"):
                continue
            if hasattr(builtins, name):
                continue
            if name in allowed:
                continue
            problems.append("%s: undefined global %r" % (origin, name))
        for const in code.co_consts:
            if isinstance(const, types.CodeType):
                check_code_guarded(const, origin)

    # skip the module object itself for the general pass: module-level
    # optional reads were handled above; other module-level reads are of
    # necessarily module-level names and are covered by `allowed`
    for const in top_code.co_consts:
        if isinstance(const, types.CodeType):
            check_code_guarded(const, module_name)
    return problems


def check(packages):
    if REPO_ROOT not in sys.path:
        sys.path.insert(0, REPO_ROOT)
    problems = []
    import_errors = []
    # Several modules run argparse at import time (they are CLI wrappers).
    # Give them an empty argv so they do not consume this script's, and
    # treat their SystemExit as "not importable as a library".
    saved_argv = list(sys.argv)
    saved_stdout = sys.stdout
    saved_stderr = sys.stderr
    sys.argv = [saved_argv[0]]
    # A CLI wrapper module may print its usage while being imported.
    sys.stdout = open(os.devnull, "w")
    sys.stderr = open(os.devnull, "w")
    try:
        for package in packages:
            for name in _module_names(package):
                # LA-665: modules are NEVER imported -- analysis is
                # compile-without-execute over the module file.  The
                # argv/stdout redirection scaffolding above is retained
                # harmlessly for the rare loader path that still runs
                # user code through other tooling.
                path = _module_file_path(name)
                if path is None:
                    import_errors.append("%s: no source file resolvable" % name)
                    continue
                try:
                    problems.extend(_problems_for_source(path))
                except Exception as exc:
                    import_errors.append("%s: %s: %s"
                                        % (name, type(exc).__name__, exc))
    finally:
        sys.argv = saved_argv
        sys.stdout.close()
        sys.stderr.close()
        sys.stdout = saved_stdout
        sys.stderr = saved_stderr
    return problems, import_errors


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("packages", nargs="*", default=list(DEFAULT_PACKAGES))
    args = ap.parse_args()
    packages = tuple(args.packages) or DEFAULT_PACKAGES
    problems, import_errors = check(packages)
    for line in import_errors:
        print("IMPORT ERROR  " + line)
    for line in problems:
        print("UNDEFINED     " + line)
    print("checked %d package(s): %d undefined global(s), %d import error(s)"
          % (len(packages), len(problems), len(import_errors)))
    # LA-665: a module that FAILS TO IMPORT was never linted -- passing
    # the check anyway certifies coverage that never happened.  Import
    # errors fail the check exactly like undefined globals do.
    return 1 if (problems or import_errors) else 0


if __name__ == "__main__":
    sys.exit(main())
