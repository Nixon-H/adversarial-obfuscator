"""Re-test the bypass against the patched call shape.

The first bypass replaced `_nx_self_check()` (bare statement) with `pass` and
the payload ran. The loader now binds the result (`_NX_SELF_OK = _nx_self_check()`)
and folds it into the payload key. An attacker would adapt, so this script
tries the equivalent edits against the NEW shape and reports which, if any,
still let the payload run:

  A. delete the call assignment, leaving `_NX_SELF_OK` unbound
  B. replace the call with a constant (fabricate a "successful" digest)
  C. neuter the comparison inside the function
  D. neuter the failure handler

Run: python3 -I retest_bypass.py <artefact> [marker]
"""
import os
import shutil
import subprocess
import sys
import tempfile


def _validated(path):
    if not path:
        raise ValueError("artefact path required")
    full = os.path.realpath(os.path.abspath(path))
    if not os.path.isfile(full):
        raise ValueError("not a regular file: %r" % (path,))
    return full


# LA-834: the pre-fix variants regex-patched raw text -- matching inside
# string literals/comments, breaking on formatting variance, and the
# constant_time_compare variant's broad re.S match could rewrite across
# UNRELATED code.  Variants are now AST transformations: the parse tree
# locates real nodes of the intended shape, transforms them
# structurally, and unparses -- strings/comments can never match and
# every formatting the parser accepts is handled.
import ast as _ast


def _transform(src_text, transformer_cls):
    """Apply an AST transformer; (patched_source, applied) or (src, False)."""
    try:
        tree = _ast.parse(src_text)
    except SyntaxError:
        return src_text, False
    xf = transformer_cls()
    new_tree = xf.visit(tree)
    if not getattr(xf, "applied", False):
        return src_text, False
    _ast.fix_missing_locations(new_tree)
    return _ast.unparse(new_tree), True


class _UnboundSelfCheck(_ast.NodeTransformer):
    """A-unbound: remove the _nx_self_check() call assignment."""
    def __init__(self):
        self.applied = False

    def visit_Assign(self, node):
        if (isinstance(node.value, _ast.Call)
                and isinstance(node.value.func, _ast.Name)
                and node.value.func.id == "_nx_self_check"
                and not self.applied):
            self.applied = True
            return _ast.Expr(value=_ast.Constant(value=None))
        return self.generic_visit(node)


class _FabricatedSelfCheck(_ast.NodeTransformer):
    """B-fabricated: replace the call with a fabricated zero string."""
    def __init__(self):
        self.applied = False

    def visit_Assign(self, node):
        if (isinstance(node.value, _ast.Call)
                and isinstance(node.value.func, _ast.Name)
                and node.value.func.id == "_nx_self_check"
                and not self.applied):
            self.applied = True
            node.value = _ast.Constant(value="0" * 64)
            return node
        return self.generic_visit(node)


class _CompareNeutered(_ast.NodeTransformer):
    """C-compare-neutered: negate the constant_time_compare guard."""
    def __init__(self):
        self.applied = False

    def visit_If(self, node):
        test = node.test
        is_compare_guard = (
            isinstance(test, _ast.UnaryOp)
            and isinstance(test.op, _ast.Not)
            and isinstance(test.operand, _ast.Call)
            and isinstance(test.operand.func, _ast.Name)
            and test.operand.func.id == "constant_time_compare"
        ) or (
            isinstance(test, _ast.Call)
            and isinstance(test.func, _ast.Name)
            and test.func.id == "constant_time_compare"
        )
        if is_compare_guard and not self.applied:
            self.applied = True
            node.test = _ast.Constant(value=False)
            return node
        return self.generic_visit(node)


class _FailHandlerNeutered(_ast.NodeTransformer):
    """D-failhandler-neutered: replace _nx_self_fail calls with a no-op."""
    def __init__(self):
        self.applied = False

    def visit_Call(self, node):
        if (isinstance(node.func, _ast.Name)
                and node.func.id == "_nx_self_fail"
                and not self.applied):
            self.applied = True
            return _ast.Lambda(
                args=_ast.arguments(
                    posonlyargs=[], args=[], vararg=_ast.arg(arg="a"),
                    kwonlyargs=[], kw_defaults=[], kwarg=_ast.arg(arg="k"),
                    defaults=[]),
                body=_ast.Constant(value=None),
            )
        return self.generic_visit(node)


VARIANTS = (
    ("A-unbound", _UnboundSelfCheck),
    ("B-fabricated", _FabricatedSelfCheck),
    ("C-compare-neutered", _CompareNeutered),
    ("D-failhandler-neutered", _FailHandlerNeutered),
)


def main():
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    art = _validated(sys.argv[1])
    marker = sys.argv[2] if len(sys.argv) > 2 else None
    with open(art, encoding="utf-8", errors="surrogateescape") as fh:
        base = fh.read()

    workdir = tempfile.mkdtemp(prefix="retest-")
    import atexit as _atexit
    _atexit.register(lambda: shutil.rmtree(workdir, ignore_errors=True))
    control = os.path.join(workdir, "control.py")
    shutil.copyfile(art, control)

    def run(path):
        # LA-833: minimal scrubbed environment -- never the inherited
        # credential-bearing one (see reproduce_bypass.py).
        scrubbed = {
            k: v for k, v in os.environ.items()
            if k in ("PATH", "HOME", "LANG", "LC_ALL", "PYTHONPATH", "SYSTEMROOT", "TEMP", "TMP")
        }
        scrubbed["NIXON_LOG_REDIRECT"] = "0"
        # LA-835: every execution gets its own cwd so payload-created
        # state cannot carry into the next variant verdict.
        import hashlib as _hl
        isolated = os.path.join(workdir, "run-" + _hl.sha256(path.encode()).hexdigest()[:10])
        os.makedirs(isolated, exist_ok=True)
        p = subprocess.run([sys.executable, path], cwd=isolated,
                           capture_output=True, text=True, timeout=120,
                           env=scrubbed,
                           shell=False)
        out = (p.stdout or "") + (p.stderr or "")
        ok = p.returncode == 0 and (marker is None or marker in out)
        return p.returncode, ok, out, out.strip()[-120:].replace("\n", " ")

    c_rc, c_ok, c_out, _ = run(control)
    print("control: rc=%s payload_ran=%s" % (c_rc, c_ok))
    if not c_ok:
        raise SystemExit("control did not run; results would be meaningless")

    bypasses = []
    for name, transformer_cls in VARIANTS:
        patched, applied = _transform(base, transformer_cls)
        if not applied:
            print("%-24s shape absent (no matching AST node)" % (name,))
            continue
        path = os.path.join(workdir, name + ".py")
        with open(path, "w", encoding="utf-8",
                  errors="surrogateescape") as fh:
            fh.write(patched)
        rc, ok, out, tail = run(path)
        behavior_same = ok and rc == c_rc and out == c_out
        if behavior_same:
            verdict = "BEHAVIOR-PRESERVING-BYPASS-FOR-THIS-INVOCATION"
            bypasses.append(name)
        elif ok:
            verdict = "INCONCLUSIVE-payload-ran-behavior-differs"
        else:
            verdict = "blocked"
        print("%-24s rc=%-4s payload_ran=%-5s %-8s %s"
              % (name, rc, ok, verdict, tail[:60]))
    print()
    print("scope: finite single-edit probe; negative results cover these four shapes only")
    if bypasses:
        print("BEHAVIOR-PRESERVING BYPASS OBSERVED for tested invocation(s): %s"
              % (", ".join(bypasses),))
        print("scope-limit: artifact/input/edit-specific evidence, not a general gate-ineffectiveness proof")
        return 1
    print("No behavior-preserving single-edit bypass found against the hardened call shape.")
    print("scope-limit: other edits/inputs are not excluded by this probe.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
