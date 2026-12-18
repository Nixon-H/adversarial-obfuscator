# Nixon Shadow Compiler — Obfuscator Package

# NX_BUILD_SEED is an explicit reproducible-build contract.  Seed Python's
# global generator before obfuscator.core's facade imports the emitter modules:
# several emitter identifier tables are constructed at import time, and seeding
# only inside pipeline main() is then already too late.  This does nothing for
# ordinary unseeded builds.
import os as _nx_seed_os
import random as _nx_seed_random
try:
    if _nx_seed_os.environ.get("NX_BUILD_SEED"):
        _nx_seed_random.seed(int(_nx_seed_os.environ["NX_BUILD_SEED"]))
except (TypeError, ValueError):
    pass
