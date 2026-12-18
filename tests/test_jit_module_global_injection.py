"""Regression pins: JIT templates must resolve module globals whose spellings
a downstream whole-tree renamer rewrites.

The --vm-dispatch matrix lane failure (2026-12-11): the vm module-globals
capture ``_nx_vm_module_globals`` was renamed to a ``v_<hex>`` shape in
plaintext — consistently, including the plaintext references — but the
JIT-encrypted template of the virtualised shim froze the original spelling.
``dict(globals())`` keys the snapshot by the FINAL spelling, so the decrypted
template died with ``NameError: name '_nx_vm_module_globals' is not defined``.
The fix injects every non-local, non-builtin load into the exec namespace
under its original key with a plaintext (rename-consistent) value reference.
"""
import ast
import random

import pytest

from obfuscator.core.transforms import DynamicCodeGenerator


def _wrap_with_jit(src: str) -> str:
    """Apply the dynamic-code generator until the 20% draw fires."""
    for seed in range(200):
        random.seed(seed)
        out = ast.unparse(DynamicCodeGenerator().visit(ast.parse(src)))
        if '_nx_tmpl_' in out:
            return out, seed
    pytest.fail('no JIT draw in 200 seeds — the 0.2 probability makes this '
                'essentially impossible; the transform inputs changed')


class _RenameCapture(ast.NodeTransformer):
    """Models a whole-tree renamer: rewrites identifier uses/bindings only,
    never string literals — exactly the semantics real renamers have."""

    def __init__(self, old, new):
        self.old = old
        self.new = new

    def visit_Name(self, node):
        if node.id == self.old:
            node.id = self.new
        return node


def test_module_global_resolves_after_downstream_rename():
    src = (
        "_nx_vm_module_globals = globals()\n"
        "helper_value = 41\n"
        "\n"
        "def target_fn(x):\n"
        "    table = {'k': 2}\n"
        "    if x > 0:\n"
        "        return _nx_vm_module_globals['helper_value'] + x + table['k']\n"
        "    return 0\n"
    )
    wrapped, seed = _wrap_with_jit(src)
    tree = _RenameCapture('_nx_vm_module_globals', 'v_deadbeef').visit(
        ast.parse(wrapped))
    ast.fix_missing_locations(tree)
    renamed = ast.unparse(tree)
    # the injection key keeps the frozen spelling the template was sealed with
    assert "_ns['_nx_vm_module_globals']" in renamed, (
        'injection key must survive renaming: string literals are data')
    # the value side is plaintext and renames consistently with the binding
    assert '= v_deadbeef' in renamed
    ns = {}
    exec(renamed, ns)
    assert ns['target_fn'](1) == 44


def test_injection_is_tolerant_of_names_absent_at_runtime():
    # a reference inside a dead branch does not exist at run time; the
    # injection must skip it rather than raise and break the live path.
    src = (
        "def target_fn(x):\n"
        "    if x < -100:\n"
        "        return never_defined_anywhere + x\n"
        "    if x > 0:\n"
        "        return x * 3 + 1\n"
        "    return 0\n"
    )
    wrapped, seed = _wrap_with_jit(src)
    ns = {}
    exec(wrapped, ns)
    # live path must compute correctly even though the dead-branch name is
    # absent from every namespace
    assert ns['target_fn'](2) == 7
    assert ns['target_fn'](0) == 0


def test_closure_injection_still_works_after_broadening():
    # the pre-existing closure coverage must survive the widened scan:
    # enclosing-function free variables remain injected.
    src = (
        "def outer():\n"
        "    factor = 10\n"
        "    def inner(x):\n"
        "        if x > 0:\n"
        "            return x * factor + 1\n"
        "        return 0\n"
        "    return inner\n"
    )
    hit = False
    for seed in range(200):
        random.seed(seed)
        out = ast.unparse(DynamicCodeGenerator().visit(ast.parse(src)))
        if '_nx_tmpl_' in out:
            hit = True
            ns = {}
            exec(out, ns)
            assert ns['outer']()(3) == 31
            break
    if not hit:
        pytest.fail('no JIT draw in 200 seeds')
