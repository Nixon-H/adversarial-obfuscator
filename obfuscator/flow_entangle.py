"""Item 63: Whitebox-flow entanglement.

Takes whitebox AES S-box lookups and entangles them with program control
flow. Each S-box lookup is preceded by a data-dependent branch that modifies
the lookup index. The branch condition depends on previous S-box outputs
(feedback path). Creates an entangled data-flow graph between AES rounds
and program state.

Line audit LA-133, honest contract: this module is an OBFUSCATION-ANALYSIS
transform, not a cryptographic primitive. The entanglement is stateful and
irreversible BY DESIGN — that is what makes the data-flow graph entangled.
It implements neither ShiftRows nor MixColumns, the index folding in the
S-box helper is part of the entanglement rather than AES, and nothing here
can decrypt. Nothing in the repository consumes it as an encryption round;
it must never be used as one. If AES-correct encryption is needed, use the
authenticated containers in runtime/src/decrypt.rs.
"""

import hashlib
import os
import struct
from typing import Any, Dict, List, Optional


_AES_SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5,
    0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0,
    0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc,
    0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a,
    0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0,
    0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b,
    0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85,
    0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5,
    0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17,
    0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88,
    0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c,
    0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9,
    0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6,
    0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e,
    0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94,
    0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68,
    0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]


def _aes_sbox_lookup(index: int) -> int:
    # NOT a plain AES S-box lookup: the high-bit folding is part of the
    # entanglement transform. A real AES implementation indexes
    # _AES_SBOX[index & 0xFF] directly. See the module docstring.
    return _AES_SBOX[(index & 0xFF) ^ ((index >> 8) & 0xFF)]


class EntangledSBoxNode:
    __slots__ = ("sbox_index", "branch_condition", "previous_output",
                 "modified_index", "actual_output")

    def __init__(self, sbox_index: int, branch_condition: int,
                 previous_output: int, modified_index: int,
                 actual_output: int):
        self.sbox_index = sbox_index
        self.branch_condition = branch_condition
        self.previous_output = previous_output
        self.modified_index = modified_index
        self.actual_output = actual_output


class WhiteboxFlowEntangler:
    """Entangles whitebox AES S-box lookups with program control flow.

    Each S-box lookup is preceded by a data-dependent branch that modifies
    the lookup index. The branch condition depends on previous S-box outputs
    creating a feedback path between AES rounds and program state.
    """

    def __init__(self, seed: Optional[bytes] = None):
        # Line audit LA-134: feedback updates index modulo 16, so a seed
        # shorter than 16 bytes does not fail at construction — it fails
        # with IndexError rounds later, mid-transform. Validate the
        # contract where the violation happens: at the boundary.
        if seed is not None and len(seed) != 16:
            raise ValueError("seed must be exactly 16 bytes")
        self._feedback_state = list(seed if seed is not None else os.urandom(16))
        self._sbox_history: List[EntangledSBoxNode] = []
        self._entanglement_graph: Dict[int, List[int]] = {}
        self._round = 0

    def _feedback_hash(self) -> int:
        h = hashlib.sha256(bytes(self._feedback_state)).digest()
        return struct.unpack(">Q", h[:8])[0]

    def entangled_sbox_lookup(self, input_byte: int, round_num: int) -> int:
        feedback = self._feedback_hash()
        branch_condition = (feedback >> (self._round % 8 * 8)) & 0xFF

        if branch_condition < 128:
            modified_index = (input_byte + branch_condition) & 0xFF
        else:
            modified_index = (input_byte ^ branch_condition ^ round_num) & 0xFF

        if self._sbox_history:
            prev = self._sbox_history[-1].actual_output
            if prev > modified_index:
                modified_index = (modified_index + prev) & 0xFF
            else:
                modified_index = (modified_index ^ (prev >> 2)) & 0xFF

        actual_output = _aes_sbox_lookup(modified_index)

        self._feedback_state[self._round % 16] = (
            self._feedback_state[self._round % 16] ^ actual_output ^ input_byte
        )

        node = EntangledSBoxNode(
            sbox_index=input_byte,
            branch_condition=branch_condition,
            previous_output=self._sbox_history[-1].actual_output
            if self._sbox_history else 0,
            modified_index=modified_index,
            actual_output=actual_output,
        )
        self._sbox_history.append(node)
        self._entanglement_graph.setdefault(self._round, [])
        if self._sbox_history:
            prev_round = self._round - 1
            if prev_round >= 0:
                self._entanglement_graph.setdefault(prev_round, []).append(
                    self._round
                )
        self._round += 1

        return actual_output

    def process_round(self, state: List[int], round_key: List[int]) -> List[int]:
        """Run one entanglement round over a 16-byte state.

        Despite the historical naming this is NOT an AES round: there is
        no ShiftRows, no MixColumns, the lookups are stateful and
        irreversible, and no inverse exists or can exist. The name is
        retained for API compatibility only.
        """
        new_state = [0] * 16
        for i in range(16):
            sbox_in = state[i] ^ round_key[i]
            sbox_out = self.entangled_sbox_lookup(sbox_in, self._round)
            new_state[i] = sbox_out
        return new_state

    def get_entanglement_graph(self) -> Dict[str, Any]:
        return {
            "nodes": len(self._sbox_history),
            "edges": sum(len(v) for v in self._entanglement_graph.values()),
            "graph": {str(k): v for k, v in self._entanglement_graph.items()},
        }

    def get_sbox_history(self) -> List[Dict[str, int]]:
        return [
            {
                "input": n.sbox_index,
                "branch": n.branch_condition,
                "prev_output": n.previous_output,
                "modified_index": n.modified_index,
                "output": n.actual_output,
            }
            for n in self._sbox_history
        ]

    def get_feedback_state(self) -> bytes:
        return bytes(self._feedback_state)
