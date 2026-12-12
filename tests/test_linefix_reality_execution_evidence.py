"""LA-1604 pins: textual presence is reachability, not feature execution.

Reality scoring may use source/CLI artifacts to establish implementation and
reachability, but those artifacts must not masquerade as runtime execution.
The positive runtime evidence in these tests is derived only after the real
feature is executed and its behavior is checked.
"""

import ast
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.reality.scorer import compute_feature_reality
from scripts.rop import ChainExecutor, GadgetFinder, RopCompiler
from scripts.rop.rop_compiler import TRAP_PLACEHOLDER


def _build_py_source():
    path = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")
    with open(path, encoding="utf-8") as f:
        return f.read()


def _execute_cfg_flattening_witness():
    from obfuscator.core.pipeline import ObfuscationTransformer

    source = (
        "def f(x):\n"
        "    a = x + 1\n"
        "    if a > 2:\n"
        "        b = a * 10\n"
        "    else:\n"
        "        b = a * 100\n"
        "    return b - a\n"
    )
    off = {k: False for k in (
        "cfg_flatten", "opaque_predicates", "bogus_exceptions", "mba_subs",
        "fragment_strings", "unicode_ids", "symbol_rename", "strip_meta",
        "split_vars", "unfold_constants", "enhanced_junk", "break_decompiler",
        "code_checksums", "obf_calls", "exception_flow", "residue_random",
        "decoy_apis", "attention_poison")}
    off["cfg_flatten"] = True
    # VM dispatch is outside this witness's measurement contract: default-on
    # virtualization moves the cfg witness into opcode tables, which is
    # correct protection behaviour but not what is measured here.  None
    # disengages the layer for the isolated composition (it is not the
    # removed weakening opt-out).
    off["vm_dispatch"] = None
    out = ObfuscationTransformer(seed=7).transform(source, options=off, diagnostic=True)  # isolated-pass unit composition seam
    if isinstance(out, tuple):
        out = out[0]
    ns = {}
    exec(compile(out, "<cfg-reality-witness>", "exec"), ns)
    assert ns["f"](5) == 54
    assert ns["f"](0) == 99
    return True


def _execute_rop_witness():
    finder = GadgetFinder()
    finder.find_gadgets()
    compiler = RopCompiler(finder=finder)
    compiler.compile(ast.parse(
        "def f():\n"
        "    x = 7 + 5\n"
        "    y = x ^ 0xFF\n"
        "    return y\n"
    ).body[0])
    assert compiler.warnings == []
    assert compiler.fallback_count == 0
    assert TRAP_PLACEHOLDER not in compiler.chain.entries
    state = ChainExecutor(finder).execute(compiler.chain)
    assert state["registers"]["rax"] == ((7 + 5) ^ 0xFF)
    return True


def test_cfg_source_and_cli_presence_do_not_count_as_execution():
    feat = {
        "name": "CFG Flattening", "module": "obfuscator.core", "class": None,
        "cli_flag": "--no-cfg-flatten", "phase": "stage01_obfuscate",
    }
    fr = compute_feature_reality(feat, {"build_py_source": _build_py_source()})
    assert fr.implemented_score > 0.0
    assert fr.reachability_score > 0.0
    assert fr.runtime_execution_score == 0.0
    assert "manifest_entry" in fr.missing_evidence


def test_cfg_runtime_score_requires_execution_derived_manifest_evidence():
    assert _execute_cfg_flattening_witness() is True
    feat = {
        "name": "CFG Flattening", "module": "obfuscator.core", "class": None,
        "cli_flag": "--no-cfg-flatten", "phase": "stage01_obfuscate",
    }
    state = {
        "build_py_source": _build_py_source(),
        # This entry is constructed only after the behavioral witness above;
        # it represents the pipeline manifest contract, not textual presence.
        "manifest": {"features": [{"name": "CFG Flattening"}]},
    }
    fr = compute_feature_reality(feat, state)
    assert fr.runtime_execution_score == 100.0
    assert "manifest_entry" not in fr.missing_evidence


def test_rop_source_and_cli_presence_do_not_count_as_execution():
    feat = {
        "name": "ROP Compilation", "module": "scripts.rop.rop_compiler",
        "class": "RopCompiler", "cli_flag": "--research rop",
        "phase": "stage08_rop",
    }
    fr = compute_feature_reality(feat, {"build_py_source": _build_py_source()})
    assert fr.implemented_score > 0.0
    assert fr.runtime_execution_score == 0.0
    assert "manifest_entry" in fr.missing_evidence


def test_rop_runtime_score_requires_execution_derived_manifest_evidence():
    assert _execute_rop_witness() is True
    feat = {
        "name": "ROP Compilation", "module": "scripts.rop.rop_compiler",
        "class": "RopCompiler", "cli_flag": "--research rop",
        "phase": "stage08_rop",
    }
    state = {
        "build_py_source": _build_py_source(),
        "manifest": {"features": [{"name": "ROP Compilation"}]},
    }
    fr = compute_feature_reality(feat, state)
    assert fr.runtime_execution_score == 100.0
    assert "manifest_entry" not in fr.missing_evidence
