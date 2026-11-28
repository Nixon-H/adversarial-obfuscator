"""Semantic Watermarking for Nixon IR.

Embeds ownership information into the intermediate representation's structural
decisions rather than into data constants, making removal require semantic
recompilation that changes program behavior.

The primary channel is the topological CFG chain in cfg_chain.py: bits are
encoded in the branching skeleton of chained cell gadgets and extracted by a
keyed graph traversal that is invariant under renaming, block permutation,
instruction reordering, constant folding, dead-code elimination, and block
merging.
"""

from .semantic_watermark import (
    embed_watermark,
    extract_watermark,
    verify_watermark,
    message_to_bits,
    bits_to_message,
)
from .cfg_chain import (
    DEFAULT_KEY,
    embed_chain,
    extract_chain_message,
    verify_chain,
    encode_bitstream,
    decode_bitstream,
)

__all__ = [
    "embed_watermark",
    "extract_watermark",
    "verify_watermark",
    "message_to_bits",
    "bits_to_message",
    "DEFAULT_KEY",
    "embed_chain",
    "extract_chain_message",
    "verify_chain",
    "encode_bitstream",
    "decode_bitstream",
]
