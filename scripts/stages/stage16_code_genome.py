"""
stage16_code_genome.py

Purpose:
Runs a genetic algorithm to evolve both source-level and IR-level code
genomes.  Evolves toward higher obfuscation fitness, producing evolved
genome files for runtime use.

Architectural Role:
Experimental phase — applies evolutionary techniques to find
harder-to-analyze code variants.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
ast, json, os, ..common, scripts.evolution.code_genome,
scripts.evolution.ir_genome

Security Relevance:
Evolutionary code generation discovers obfuscation patterns that
are resistant to current analysis tools.
"""

import ast  # noqa: F401 (this line binds a name used by an embedded template)
import json
import os

from ..common import log, BUILD_DIR


def stage_code_genome(base_genome_path=None, generations=50, population_size=30):
    """
    Evolve source and IR genomes toward optimal obfuscation fitness.

    Args:
        base_genome_path: optional path to seed the genome
        generations: number of evolution generations
        population_size: population per generation
    """
    log("CODE_GENOME", f"Running code genome evolution ({generations} gen, {population_size} pop)")

    source_text = None
    if base_genome_path and os.path.exists(base_genome_path):
        with open(base_genome_path, "r", encoding='utf-8') as f:
            source_text = f.read()

    if not source_text:
        # Line audit LA-281: the fallback used to be the fixed toy source
        # "x = 1; y = 2; z = x + y" -- evidence unrelated to the program
        # being protected.  A genome stage with no real input cannot
        # produce build evidence; fail closed.
        raise RuntimeError(
            "code genome stage received no readable seed source -- "
            "refusing to evolve toy inputs as if they were build evidence")

    try:
        from scripts.evolution.code_genome import evolve, evolve_ir_genome
        from scripts.evolution.ir_genome import IrInstruction, IR_INSTRUCTIONS

        best_genome, fitness, history = evolve(
            source_text,
            generations=generations,
            population_size=population_size,
        )

        out_source_path = os.path.join(BUILD_DIR, "evolved_genome.py")
        with open(out_source_path, "w", encoding='utf-8') as f:
            f.write(best_genome.to_source())

        out_bin_path = os.path.join(BUILD_DIR, "evolved_genome.bin")
        with open(out_bin_path, "wb") as f:
            f.write(best_genome.to_bytes())

        out_history_path = os.path.join(BUILD_DIR, "evolution_history.json")
        with open(out_history_path, "w", encoding='utf-8') as f:
            f.write(json.dumps([{"gen": g, "fitness": f_} for g, f_ in history], indent=2))

        log("CODE_GENOME", f"Best fitness: {fitness:.6f}")
        log("CODE_GENOME", f"Genome source → {out_source_path}")
        log("CODE_GENOME", f"Genome binary → {out_bin_path}")

        # LA-281: derive the seed instruction stream from arithmetic the
        # payload ACTUALLY performs instead of a fixed three-instruction
        # toy stream.  BinOp shapes in the seed source map onto the
        # evolution harness opcodes; a payload with no mappable arithmetic
        # cannot seed a meaningful IR genome and fails closed.
        import ast as _cg_ast
        _op_map = {
            _cg_ast.Add: "add", _cg_ast.Sub: "sub", _cg_ast.Mult: "mul",
            _cg_ast.BitXor: "xor", _cg_ast.BitAnd: "and", _cg_ast.BitOr: "or",
        }
        _seed_ops = []
        for _node in _cg_ast.walk(_cg_ast.parse(source_text)):
            if isinstance(_node, _cg_ast.BinOp) and type(_node.op) in _op_map:
                _seed_ops.append(_op_map[type(_node.op)])
        if not _seed_ops:
            raise RuntimeError(
                "code genome stage: payload source contains no mappable "
                "arithmetic operations -- refusing to fall back to a fixed "
                "toy instruction stream")
        base_instrs = [
            IrInstruction(opcode=IR_INSTRUCTIONS.get(op, 0x01),
                          rd=i % 4, rs1=(i + 1) % 4, rs2=(i + 2) % 4, imm=0)
            for i, op in enumerate(_seed_ops[:16])
        ]
        ir_best, ir_fitness, ir_history = evolve_ir_genome(
            base_instrs,
            generations=generations,
            population_size=population_size,
        )

        out_ir_path = os.path.join(BUILD_DIR, "evolved_ir_genome.ir")
        with open(out_ir_path, "w", encoding='utf-8') as f:
            f.write(ir_best.to_ir_text())

        out_ir_bin_path = os.path.join(BUILD_DIR, "evolved_ir_genome.bin")
        with open(out_ir_bin_path, "wb") as f:
            f.write(ir_best.encode())

        out_ir_history_path = os.path.join(BUILD_DIR, "evolution_ir_history.json")
        with open(out_ir_history_path, "w", encoding='utf-8') as f:
            f.write(json.dumps([{"gen": g, "fitness": f_} for g, f_ in ir_history], indent=2))

        log("CODE_GENOME", f"IR genome best fitness: {ir_fitness:.6f}")
        log("CODE_GENOME", f"IR genome → {out_ir_path}")
        log("CODE_GENOME", f"IR genome binary → {out_ir_bin_path}")
    except Exception as e:
        log("ERROR", f"Code genome evolution failed: {e}")
