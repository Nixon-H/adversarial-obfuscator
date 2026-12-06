"""
stage13_ssa_mutation.py

Purpose:
Generates SSA-form instruction variants per function by mutating opcode
sequences, producing a configuration the runtime uses to permute
instruction encodings on each execution.

Architectural Role:
Post-IR-generation phase.  Produces ssa_mutation_variants.json for the
runtime's SSA scrambling subsystem.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, ..common, irgen.ssa_mutation

Security Relevance:
SSA mutation varies instruction encoding across executions, defeating
signature-based detection.
"""

import json
import os

from ..common import log, BUILD_DIR


def stage_ssa_mutation(ir_path=None, num_variants=4):
    """
    Generate SSA instruction variants per function.

    Args:
        ir_path: optional path to the .ir file (falls back to example data)
        num_variants: number of variants to generate per function
    """
    log("SSA_MUTATION", f"Generating {num_variants} SSA variants per function")
    try:
        from irgen.ssa_mutation import generate_ssa_mutation_config
    except ImportError:
        log("SKIP", "irgen.ssa_mutation not importable")
        return

    functions_ir = {}
    if ir_path and os.path.exists(ir_path):
        try:
            # ir_path is a lowered .ir file: feeding its text to
            # compile_py_to_ir (a *Python* parser) raised SyntaxError on
            # every real input, so this phase never produced variants.
            # NixonIRParser is the IR-text parser; it yields a dict model
            # whose per-block instructions already carry opcode/operands.
            from llvmgen.lower import NixonIRParser
            with open(ir_path, encoding='utf-8') as f:
                ir_text = f.read()
            ir_mod = NixonIRParser(ir_text).parse()
            for func in ir_mod.get("functions", []):
                instrs = []
                for block in func.get("blocks", []):
                    for instr in block.get("instructions", []):
                        instrs.append({
                            "opcode": instr.get("opcode", "nop"),
                            "operands": list(instr.get("operands") or []),
                        })
                if instrs:
                    functions_ir[func.get("name", "")] = instrs
        except Exception as e:
            log("SKIP", f"Could not parse IR for SSA mutation: {e}")
            return

    if not functions_ir:
        # Line audit LA-282: the fallback used to substitute a hard-coded
        # example_func and write it as if it were mutation coverage of the
        # payload -- downstream readers could not tell whether any real
        # function was represented.  Mutation evidence that covers nothing
        # real is not evidence; fail closed.
        log("ERROR", "SSA mutation: no real IR instructions available -- "
                     "refusing to substitute example data as coverage")
        return

    config = generate_ssa_mutation_config(functions_ir, num_variants)
    out_path = os.path.join(BUILD_DIR, "ssa_mutation_variants.json")
    with open(out_path, "w", encoding='utf-8') as f:
        json.dump(config, f, indent=2)
    log("SSA_MUTATION", f"Written to {out_path} ({len(config)} functions, {num_variants} variants each)")
