"""Fragmentation primitives with explicit execution boundaries.

Two distinct mechanisms live here:

* ``FragmentCompiler`` encrypts and decrypts uninterpreted byte ranges with
  chain-bound keys.  It is not an execute-then-wipe runtime: it has no
  executor, register-state transfer, plaintext lifetime control, wiping of
  caller-held material, or executable-range validation because no ISA or
  runtime contract exists for those opaque bytes.
* ``MicroFragmentExecutor`` performs the narrower source-level lifecycle for
  complete Python top-level statements: authenticated fragments are decrypted,
  executed, and mutable staging/ciphertext buffers are wiped in place.  Python
  immutable bytes/str copies and allocator residue are explicitly outside that
  wipe boundary.

Exports:
    FragmentCompiler: splits and encrypts opaque byte ranges
    FragmentAnalyzer: identifies natural byte-range boundaries
    MicroFragmentExecutor: source-level authenticated decrypt/exec/wipe lifecycle
    derive_fragment_key: cryptographic chain key derivation
"""

from .fragment_compiler import (
    Fragment,
    CompiledFragment,
    FragmentAnalyzer,
    FragmentCompiler,
    derive_fragment_key,
    aes_ctr_encrypt_fragment,
)
from .micro_fragment import MicroFragment, MicroFragmentExecutor

__all__ = [
    "Fragment",
    "CompiledFragment",
    "FragmentAnalyzer",
    "FragmentCompiler",
    "MicroFragment",
    "MicroFragmentExecutor",
    "derive_fragment_key",
    "aes_ctr_encrypt_fragment",
]
