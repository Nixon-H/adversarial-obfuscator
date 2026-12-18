"""Regression pin: the VM module-globals capture name must be rename-protected.

The capture assignment ``_nx_vm_module_globals = globals()`` is plaintext
module-level code, but the name is referenced by the VM scaffolding/runtime
machinery inside encrypted instruction tables -- invisible to downstream
renamers.  Because the ``_record_refs`` scan only covers payload operands,
the capture name never entered ``referenced_globals``, the renamer rewrote
the binding to a mangled spelling (``v_ca9aa7ba = globals()`` in the
captured lane artefact), and artefact startup died with
``NameError: name '_nx_vm_module_globals' is not defined`` — the
--vm-dispatch matrix lane failure.  The fix adds the capture name to the
protection set when it is established.
"""

import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.vm_dispatch import VMDispatchTransformer

SOURCE = '''
def target(n):
    total = 0
    for i in range(n):
        total += i * 2
    return total

def entry(x):
    return target(x) + 1
'''


def _make_transformer(seed=7, family="a"):
    try:
        return VMDispatchTransformer(seed=seed, family=family)
    except TypeError:
        return VMDispatchTransformer(seed, family)


def test_capture_name_in_referenced_globals():
    transformer = _make_transformer()
    tree = ast.parse(SOURCE)
    transformer.visit(tree)
    capture = getattr(transformer, "_module_globals_capture", None)
    virtualized = transformer.stats.get("virtualized", 0)
    if virtualized == 0:
        # nothing virtualized -> no capture emitted -> nothing to protect
        return
    assert capture is not None
    assert capture in transformer.referenced_globals, (
        "capture name %r missing from referenced_globals — downstream "
        "renamer will rewrite the plaintext binding while the encrypted "
        "scaffolding references the original" % capture)


def test_capture_assignment_present_when_virtualized():
    transformer = _make_transformer()
    tree = ast.parse(SOURCE)
    transformer.visit(tree)
    capture = getattr(transformer, "_module_globals_capture", None)
    if transformer.stats.get("virtualized", 0) == 0 or not capture:
        return
    text = ast.unparse(tree)
    assert ("%s = globals()" % capture) in text or (
        "%s=globals()" % capture.replace(" ", "")) in text, (
        "capture assignment missing from transformed module")
