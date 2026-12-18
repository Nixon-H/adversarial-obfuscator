"""
__init__.py

Purpose:
Package initializer for the IR generation and transformation module.
Compiles Python source into a custom intermediate representation (IR),
applies optimization passes, and provides obfuscation transforms such as
bit-slicing, chaff circuits, mutation, watermarking, and TEE partitioning.

Architectural Role:
Central IR pipeline. All higher-level transformations (VM compilation,
LLVM codegen, binary encryption) consume IR produced by this module.
The compile() and optimize() functions form the base of the pipeline.

Security Relevance:
Provides the foundational IR-level obfuscation primitives. Each
transform (bitslice, chaff, mutation, watermark, TEE partition)
operates at the IR level, making them composable and architecture-
independent.

Exports:
  - compile_py_to_ir, ir_module_to_text, optimize
  - IrModule, IrFunction, IrBlock, IrInstruction, IrValue, IrType
"""

from .compile import (compile_py_to_ir, ir_module_to_text, IrModule, IrFunction,
                      IrBlock, IrInstruction, IrValue, IrType, UnresolvedNameError)
from .optimize import optimize

__all__ = [
    "compile_py_to_ir", "ir_module_to_text", "optimize",
    "IrModule", "IrFunction", "IrBlock", "IrInstruction", "IrValue", "IrType",
    "UnresolvedNameError",
]


def main():
    import argparse

    parser = argparse.ArgumentParser(
        description="Nixon IR Compiler - compile obfuscated Python to Custom IR"
    )
    parser.add_argument("input", help="Input Python source file")
    parser.add_argument("-o", "--output", default=None, help="Output IR file")
    parser.add_argument("-O", "--optimize", type=int, default=2, choices=[0, 1, 2],
                        help="Optimization level (default: 2)")
    parser.add_argument("--lenient", action="store_true",
                        help="Do not fail on names the IR cannot represent "
                             "(they become the integer 0)")

    args = parser.parse_args()

    # utf-8 explicitly: the obfuscated pipeline writes unicode-mimic
    # identifiers with explicit utf-8, and an unqualified open reads
    # with the locale default — cp1252 on Windows, where utf-8
    # continuation bytes (0x8d et al.) are undefined and irgen dies
    # with UnicodeDecodeError before compilation even begins.
    with open(args.input, "r", encoding="utf-8") as f:
        source = f.read()

    # Strict by default: a name the IR cannot represent is an error,
    # not a silent zero.
    module = compile_py_to_ir(source, strict=not args.lenient)
    if args.optimize > 0:
        module = optimize(module, level=args.optimize)

    ir_text = ir_module_to_text(module)

    if args.output:
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(ir_text)
        print(f"IR written to {args.output}")
    else:
        print(ir_text)


if __name__ == "__main__":
    main()
