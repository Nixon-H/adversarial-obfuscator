"""Workflow inline-Python blocks must import every module they use.

AI-SC-001: `.github/workflows/release.yml` and `ci.yml` each contained a
`python3 - <<'PY'` acceptance block that imported
`base64, hashlib, json, os, secrets, subprocess, sys` and then called
`re.search(...)` / `re.sub(...)`. `re` was never imported, so the step raised
`NameError` AFTER the build had already run, and the release-acceptance gate
could never reach a verdict. A gate that always crashes is worse than no gate:
it is a green-looking step in the logs until someone reads the failure.

Nothing caught it because the block is a heredoc inside YAML -- no linter in
this repository parses it, and the surrounding workflow is valid YAML. This test
closes that gap by extracting every `<<'PY'` block from every workflow and
checking, with a static analysis of the AST, that each module attribute used
resolves to an import or an assignment in the same block.

Scope note: this is a STATIC check of name resolution for module-style usage
(`mod.attr`). It does not execute the blocks -- they build real artefacts and
need a release key. It therefore catches the class of defect that actually
occurred (missing import of a stdlib module used as `mod.attr`) and does not
pretend to prove the blocks are otherwise correct.
"""
import ast
import glob
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOWS = os.path.join(ROOT, ".github", "workflows")

BLOCK_START = re.compile(r"^(\s*)python3 - <<'PY'\s*$")


def _blocks(path):
    """Yield (first_line_no, source) for each `python3 - <<'PY'` heredoc."""
    with open(path, encoding="utf-8") as fh:
        lines = fh.readlines()
    i = 0
    while i < len(lines):
        m = BLOCK_START.match(lines[i])
        if not m:
            i += 1
            continue
        indent = len(m.group(1))
        start = i + 1
        body = []
        i += 1
        while i < len(lines):
            line = lines[i]
            stripped = line.strip()
            if stripped == "PY":
                break
            # the heredoc body is indented at least as deep as the `run:` key
            body.append(line[indent:] if line[:indent].strip() == "" else line)
            i += 1
        yield start, "".join(body)
        i += 1


def _module_attrs_used(tree):
    """Return the set of names used as `name.attr` (i.e. module-style access)."""
    used = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            base = node
            while isinstance(base, ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name):
                used.add(base.id)
    return used


def _binding_names(target):
    """Names actually bound by an assignment target.

    ``obj.attr = value`` does not bind ``obj``; tuple/list destructuring does
    bind its leaf names.  This distinction matters in a checker whose whole
    purpose is name resolution.
    """
    if isinstance(target, ast.Name):
        return {target.id}
    if isinstance(target, (ast.Tuple, ast.List)):
        out = set()
        for elt in target.elts:
            out.update(_binding_names(elt))
        return out
    if isinstance(target, ast.Starred):
        return _binding_names(target.value)
    return set()


def _control_flow_suites(stmt):
    """Statement suites that remain in the same lexical scope."""
    suites = []
    for field in ("body", "orelse", "finalbody"):
        value = getattr(stmt, field, None)
        if isinstance(value, list):
            suites.append(value)
    if isinstance(stmt, ast.Try):
        for handler in stmt.handlers:
            suites.append(handler.body)
    return suites


def _scope_declarations(stmts):
    """Collect global/nonlocal declarations visible anywhere in this scope."""
    globals_ = set()
    nonlocals_ = set()
    for stmt in stmts:
        if isinstance(stmt, ast.Global):
            globals_.update(stmt.names)
        elif isinstance(stmt, ast.Nonlocal):
            nonlocals_.update(stmt.names)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef,
                               ast.Lambda)):
            continue
        else:
            for suite in _control_flow_suites(stmt):
                g, n = _scope_declarations(suite)
                globals_.update(g)
                nonlocals_.update(n)
    return globals_, nonlocals_


def _collect_scope_bindings(stmts):
    """Lexically bound names in one scope, including conditional bindings.

    This is deliberately collected before flow analysis because Python uses it
    as a compile-time property: one assignment to ``os`` anywhere in a function
    makes every ``os`` in that function a local unless declared global.  The
    flow pass then decides whether that local is definitely bound at the use.
    """
    bound = set()
    for stmt in stmts:
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bound.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(stmt, ast.ImportFrom):
            for alias in stmt.names:
                if alias.name != "*":
                    bound.add(alias.asname or alias.name)
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(stmt.name)
        elif isinstance(stmt, ast.Assign):
            for target in stmt.targets:
                bound.update(_binding_names(target))
        elif isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
            bound.update(_binding_names(stmt.target))
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            bound.update(_binding_names(stmt.target))
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                if item.optional_vars is not None:
                    bound.update(_binding_names(item.optional_vars))
        elif isinstance(stmt, ast.Delete):
            # del is evidence that the name is local even though it removes a
            # binding dynamically.
            for target in stmt.targets:
                bound.update(_binding_names(target))
        if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            for suite in _control_flow_suites(stmt):
                bound.update(_collect_scope_bindings(suite))
        if isinstance(stmt, ast.Try):
            for handler in stmt.handlers:
                if handler.name:
                    bound.add(handler.name)
    return bound


class _Scope:
    def __init__(self, kind, parent, statements, parameters=()):
        self.kind = kind
        self.parent = parent
        self.statements = statements
        self.globals, self.nonlocals = _scope_declarations(statements)
        self.local_names = _collect_scope_bindings(statements)
        self.local_names.difference_update(self.globals)
        self.local_names.difference_update(self.nonlocals)
        self.bound = set(parameters)

    def module(self):
        scope = self
        while scope.parent is not None:
            scope = scope.parent
        return scope


class _InlinePythonFlowChecker:
    """Conservative scope- and order-aware module-attribute checker.

    It is not a Python evaluator and does not claim to solve arbitrary dynamic
    control flow.  What it does prove are the properties the old union scan
    erased: later bindings do not retroactively bind earlier uses, conditional
    or statically dead imports are not definite bindings, and a same-named
    local in a function shadows an outer import for the whole function body.
    """

    def __init__(self, tree):
        self.problems = []
        self._deferred_functions = []
        self._tree = tree

    def check(self):
        module = _Scope("module", None, self._tree.body)
        self._visit_statements(self._tree.body, module)
        # Function bodies execute later than their definition.  Analyse them
        # after the enclosing scope's definite bindings are complete so an
        # unconditional later import can satisfy a never-called function,
        # while a conditional import still cannot.
        while self._deferred_functions:
            node, parent = self._deferred_functions.pop(0)
            params = []
            args = node.args
            params.extend(a.arg for a in getattr(args, "posonlyargs", []))
            params.extend(a.arg for a in args.args)
            params.extend(a.arg for a in args.kwonlyargs)
            if args.vararg is not None:
                params.append(args.vararg.arg)
            if args.kwarg is not None:
                params.append(args.kwarg.arg)
            scope = _Scope("function", parent, node.body, params)
            self._visit_statements(node.body, scope)
        return self.problems

    @staticmethod
    def _truth(node):
        if isinstance(node, ast.Constant):
            return bool(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            inner = _InlinePythonFlowChecker._truth(node.operand)
            return None if inner is None else not inner
        return None

    @staticmethod
    def _attribute_root(node):
        base = node
        while isinstance(base, ast.Attribute):
            base = base.value
        return base.id if isinstance(base, ast.Name) else None

    def _report(self, node, name, reason):
        self.problems.append((getattr(node, "lineno", 0), name, reason))

    def _resolve_attribute_base(self, node, scope):
        name = self._attribute_root(node)
        if name is None:
            return
        if not name.isidentifier() or name[:1].isupper() or name in ("self", "cls"):
            return
        if name in scope.local_names:
            if name not in scope.bound:
                self._report(
                    node, name,
                    "used before a definite binding in its lexical scope")
            return

        if name in scope.globals:
            search = [scope.module()]
        elif name in scope.nonlocals:
            search = []
            parent = scope.parent
            while parent is not None and parent.kind != "module":
                search.append(parent)
                parent = parent.parent
        else:
            search = []
            parent = scope.parent
            while parent is not None:
                search.append(parent)
                parent = parent.parent

        for enclosing in search:
            if name in enclosing.local_names:
                if name in enclosing.bound:
                    return
                self._report(
                    node, name,
                    "depends on a binding that is conditional, later-deleted, "
                    "or otherwise not definite")
                return
        self._report(node, name, "never imported or bound in an enclosing scope")

    def _visit_expr(self, node, scope, inside_attribute=False):
        if node is None or isinstance(node, (ast.Constant, ast.Name)):
            return
        if isinstance(node, ast.Attribute):
            if not inside_attribute:
                self._resolve_attribute_base(node, scope)
            self._visit_expr(node.value, scope, inside_attribute=True)
            return
        if isinstance(node, ast.NamedExpr):
            self._visit_expr(node.value, scope)
            scope.bound.update(_binding_names(node.target))
            scope.local_names.update(_binding_names(node.target))
            return
        if isinstance(node, ast.Lambda):
            args = node.args
            for default in list(args.defaults) + [d for d in args.kw_defaults if d]:
                self._visit_expr(default, scope)
            params = [a.arg for a in getattr(args, "posonlyargs", [])]
            params.extend(a.arg for a in args.args)
            params.extend(a.arg for a in args.kwonlyargs)
            if args.vararg is not None:
                params.append(args.vararg.arg)
            if args.kwarg is not None:
                params.append(args.kwarg.arg)
            lambda_scope = _Scope("function", scope, [], params)
            self._visit_expr(node.body, lambda_scope)
            return
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.expr):
                self._visit_expr(child, scope)
            elif isinstance(child, ast.keyword):
                self._visit_expr(child.value, scope)
            elif isinstance(child, ast.comprehension):
                self._visit_expr(child.iter, scope)
                for if_expr in child.ifs:
                    self._visit_expr(if_expr, scope)
                # Comprehension targets are local to the comprehension.  The
                # workflows do not use module-shaped comprehension targets;
                # treating element expressions in the enclosing scope is the
                # conservative approximation for this narrow checker.
            elif isinstance(child, ast.AST):
                self._visit_expr(child, scope)

    def _bind_import(self, stmt, scope):
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                scope.bound.add(alias.asname or alias.name.split(".")[0])
        else:
            for alias in stmt.names:
                if alias.name != "*":
                    scope.bound.add(alias.asname or alias.name)

    def _visit_joined_branches(self, scope, branches):
        base = set(scope.bound)
        outcomes = []
        for branch in branches:
            scope.bound = set(base)
            self._visit_statements(branch, scope)
            outcomes.append(set(scope.bound))
        merged = outcomes[0] if outcomes else set(base)
        for outcome in outcomes[1:]:
            merged.intersection_update(outcome)
        scope.bound = merged

    def _visit_statements(self, statements, scope):
        for stmt in statements:
            self._visit_statement(stmt, scope)

    def _visit_statement(self, stmt, scope):
        if isinstance(stmt, (ast.Import, ast.ImportFrom)):
            self._bind_import(stmt, scope)
        elif isinstance(stmt, ast.Expr):
            self._visit_expr(stmt.value, scope)
        elif isinstance(stmt, ast.Assign):
            self._visit_expr(stmt.value, scope)
            for target in stmt.targets:
                # Attribute/subscript assignment evaluates the target object;
                # plain Name targets do not read the name being bound.
                if not isinstance(target, ast.Name):
                    self._visit_expr(target, scope)
                scope.bound.update(_binding_names(target))
        elif isinstance(stmt, ast.AnnAssign):
            if stmt.value is not None:
                self._visit_expr(stmt.value, scope)
            scope.bound.update(_binding_names(stmt.target))
        elif isinstance(stmt, ast.AugAssign):
            self._visit_expr(stmt.target, scope)
            self._visit_expr(stmt.value, scope)
            scope.bound.update(_binding_names(stmt.target))
        elif isinstance(stmt, ast.Delete):
            for target in stmt.targets:
                self._visit_expr(target, scope)
                scope.bound.difference_update(_binding_names(target))
        elif isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for decorator in stmt.decorator_list:
                self._visit_expr(decorator, scope)
            args = stmt.args
            for default in list(args.defaults) + [d for d in args.kw_defaults if d]:
                self._visit_expr(default, scope)
            scope.bound.add(stmt.name)
            self._deferred_functions.append((stmt, scope))
        elif isinstance(stmt, ast.ClassDef):
            for decorator in stmt.decorator_list:
                self._visit_expr(decorator, scope)
            for base in stmt.bases:
                self._visit_expr(base, scope)
            for keyword in stmt.keywords:
                self._visit_expr(keyword.value, scope)
            class_scope = _Scope("class", scope, stmt.body)
            self._visit_statements(stmt.body, class_scope)
            scope.bound.add(stmt.name)
        elif isinstance(stmt, ast.If):
            self._visit_expr(stmt.test, scope)
            truth = self._truth(stmt.test)
            if truth is True:
                self._visit_statements(stmt.body, scope)
            elif truth is False:
                self._visit_statements(stmt.orelse, scope)
            else:
                self._visit_joined_branches(scope, [stmt.body, stmt.orelse])
        elif isinstance(stmt, (ast.For, ast.AsyncFor)):
            self._visit_expr(stmt.iter, scope)
            before = set(scope.bound)
            body_bound = set(before)
            body_bound.update(_binding_names(stmt.target))
            scope.bound = body_bound
            self._visit_statements(stmt.body, scope)
            # Zero iterations are possible, so nothing first bound inside the
            # body is definite after the loop.  The else suite is reached in
            # the no-break case but still cannot rely on body-only bindings.
            scope.bound = set(before)
            self._visit_statements(stmt.orelse, scope)
            scope.bound = before
        elif isinstance(stmt, ast.While):
            truth = self._truth(stmt.test)
            if truth is False:
                self._visit_statements(stmt.orelse, scope)
                return
            self._visit_expr(stmt.test, scope)
            before = set(scope.bound)
            scope.bound = set(before)
            self._visit_statements(stmt.body, scope)
            scope.bound = set(before)
            self._visit_statements(stmt.orelse, scope)
            scope.bound = before
        elif isinstance(stmt, (ast.With, ast.AsyncWith)):
            for item in stmt.items:
                self._visit_expr(item.context_expr, scope)
                if item.optional_vars is not None:
                    scope.bound.update(_binding_names(item.optional_vars))
            self._visit_statements(stmt.body, scope)
        elif isinstance(stmt, ast.Try):
            base = set(scope.bound)
            scope.bound = set(base)
            self._visit_statements(stmt.body, scope)
            self._visit_statements(stmt.orelse, scope)
            normal_out = set(scope.bound)
            handler_outcomes = []
            for handler in stmt.handlers:
                if handler.type is not None:
                    self._visit_expr(handler.type, scope)
                scope.bound = set(base)
                if handler.name:
                    scope.bound.add(handler.name)
                self._visit_statements(handler.body, scope)
                handler_outcomes.append(set(scope.bound))
            outcomes = [normal_out] + handler_outcomes
            merged = outcomes[0]
            for outcome in outcomes[1:]:
                merged.intersection_update(outcome)
            scope.bound = set(merged)
            self._visit_statements(stmt.finalbody, scope)
        elif isinstance(stmt, ast.Return):
            self._visit_expr(stmt.value, scope)
        elif isinstance(stmt, ast.Assert):
            self._visit_expr(stmt.test, scope)
            self._visit_expr(stmt.msg, scope)
        elif isinstance(stmt, ast.Raise):
            self._visit_expr(stmt.exc, scope)
            self._visit_expr(stmt.cause, scope)
        elif isinstance(stmt, (ast.Pass, ast.Break, ast.Continue,
                               ast.Global, ast.Nonlocal)):
            return
        else:
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, ast.expr):
                    self._visit_expr(child, scope)


def _unbound_module_attribute_uses(tree):
    """Return ``(line, name, reason)`` for module-style uses that can fail."""
    return _InlinePythonFlowChecker(tree).check()


def _imported_or_bound(tree):
    """Names bound by import, assignment, function/class def, or import-from."""
    bound = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                bound.add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                bound.add(a.asname or a.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
            targets = (node.targets if isinstance(node, ast.Assign)
                       else [node.target])
            for t in targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        bound.add(n.id)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef,
                              ast.ClassDef)):
            bound.add(node.name)
        elif isinstance(node, (ast.For, ast.AsyncFor)):
            for n in ast.walk(node.target):
                if isinstance(n, ast.Name):
                    bound.add(n.id)
        elif isinstance(node, ast.withitem):
            if node.optional_vars is not None:
                for n in ast.walk(node.optional_vars):
                    if isinstance(n, ast.Name):
                        bound.add(n.id)
        elif isinstance(node, ast.ExceptHandler):
            if node.name:
                bound.add(node.name)
        elif isinstance(node, (ast.Global, ast.Nonlocal)):
            bound.update(node.names)
    return bound


def _workflow_files():
    return sorted(glob.glob(os.path.join(WORKFLOWS, "*.yml"))
                  + glob.glob(os.path.join(WORKFLOWS, "*.yaml")))


@pytest.mark.parametrize("workflow", _workflow_files(),
                         ids=lambda p: os.path.basename(p))
def test_inline_python_imports_what_it_uses(workflow):
    """Every module used as `mod.attr` in a heredoc must be imported there."""
    problems = []
    for line_no, source in _blocks(workflow):
        try:
            tree = ast.parse(source)
        except SyntaxError as exc:
            # A block that does not parse is its own defect, reported plainly
            # rather than skipped.
            problems.append("%s:%d inline block does not parse: %s"
                            % (os.path.basename(workflow), line_no, exc))
            continue
        for rel_line, name, reason in _unbound_module_attribute_uses(tree):
            problems.append(
                "%s:%d+%d uses `%s.…`: %s"
                % (os.path.basename(workflow), line_no, rel_line, name, reason))
    assert not problems, (
        "workflow inline-Python blocks reference modules they never import "
        "(this is AI-SC-001, which made the release-acceptance gate raise "
        "NameError after the build):\n  " + "\n  ".join(problems))


def test_flow_checker_discriminates_scope_order_and_reachability():
    """Adversarial controls for the static checker itself.

    Each bad case passed the old union-everything scan because the name was
    bound *somewhere* in the block.  The replacement must reject them while
    accepting genuinely ordered or bilaterally-bound control flow.
    """
    bad = {
        "use-before-import": "os.getcwd()\nimport os\n",
        "dead-branch-import": "if False:\n    import os\nos.getcwd()\n",
        "one-sided-conditional": "if cond:\n    import os\nos.getcwd()\n",
        "function-local-shadow": "def f():\n    os.getcwd()\n    os = 1\n",
    }
    for label, source in bad.items():
        findings = _unbound_module_attribute_uses(ast.parse(source))
        assert any(name == "os" for _line, name, _reason in findings), (
            "%s was not reported: %r" % (label, findings))

    good = {
        "ordered": "import os\nos.getcwd()\n",
        "both-branches": "if cond:\n    import os\nelse:\n    import os\nos.getcwd()\n",
        "bound-local": "def f():\n    os = fake_os\n    os.getcwd()\n",
        "late-import-for-late-function": "def f():\n    os.getcwd()\nimport os\n",
    }
    for label, source in good.items():
        assert _unbound_module_attribute_uses(ast.parse(source)) == [], label


def test_the_known_broken_import_list_is_gone():
    """Pin the specific defect: no heredoc imports that list without `re`."""
    offenders = []
    for path in _workflow_files():
        for line_no, source in _blocks(path):
            uses_re = re.search(r"\bre\.(search|sub|match|findall)\b", source)
            if not uses_re:
                continue
            tree = ast.parse(source)
            imported = _imported_or_bound(tree)
            if "re" not in imported:
                offenders.append("%s:%d" % (os.path.basename(path), line_no))
    assert not offenders, (
        "these inline blocks call re.* without importing re: %s"
        % ", ".join(offenders))


if __name__ == "__main__":
    sys.exit(pytest.main([__file__, "-v"]))
