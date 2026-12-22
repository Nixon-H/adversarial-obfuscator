"""
import_pipeline.py

Purpose:
    Measurement driver: import the pipeline's top-level packages once
    and exit. Import cost is the fixed tax every build command pays
    before it does any work, and it is the cheapest regression signal
    for module-level work creeping into the package bodies.

Architectural Role:
    Workload body for the ``import_pipeline`` entry of the read-only
    perf sandbox. Executed as its own process inside the snapshot.

Dependencies:
    The pipeline packages under measurement; nothing else.

Security Relevance:
    None directly; it writes nothing and takes no input.
"""

import importlib
import sys

MODULES = ("obfuscator", "obfuscator.core", "irgen", "vm", "encrypt", "shadow_config")


def main():
    for name in MODULES:
        importlib.import_module(name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
