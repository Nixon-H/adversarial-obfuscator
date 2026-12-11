"""Regression pin: adaptive rewriting must never rename ``_nx`` machinery.

The adaptive rewriter runs at the END of the source-transform chain — after
the VM transform and after the renamer/encoder reservation machinery. Its
per-binding renaming (strengthen_symbol_renaming) used to rewrite module-level
VM scaffolding bindings — ``_nx_vm_module_globals = globals()`` among them —
while the encrypted VM instruction tables and opaque runtime layers kept
referencing the original spellings. Artefact startup died with
``NameError: name '_nx_vm_module_globals' is not defined`` — the
--vm-dispatch matrix lane failure. Payload names must still rename; machinery
names must not.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.adaptive_rewriter import AdaptiveRewriter
from scripts.benchmark.feedback import WeaknessProfile

SRC = (
    "_nx_vm_module_globals = globals()\n"
    "_nx_dispatcher_unit = lambda: 0\n"
    "x = _nx_vm_module_globals.get('k')\n"
    "def f():\n"
    "    return _nx_vm_module_globals\n"
    "payload_var = 5\n"
    "y = payload_var\n"
)


def _rewrite(src):
    prof = WeaknessProfile(
        failed_metrics=[], weak_scores={},
        recommended_actions=['strengthen_symbol_renaming'])
    rw = AdaptiveRewriter(nonce=b'\x01' * 8, history_path='/tmp/arw-pin-hist.json')
    return rw.rewrite(prof, src)


def test_nx_scaffolding_names_survive_adaptive_rewrite():
    out = _rewrite(SRC)
    assert '_nx_vm_module_globals' in out
    assert '_nx_dispatcher_unit' in out


def test_payload_names_still_rename_nonvacuously():
    out = _rewrite(SRC)
    # the pin is vacuous if the rewriter never fires: payload names must
    # actually be rewritten in the same run that preserves machinery names
    assert 'payload_var' not in out
