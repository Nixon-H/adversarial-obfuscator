"""Item 63: Whitebox-flow entanglement.

Entangles control flow with cryptographic-state evolution so that the
execution path determines cryptographic state, and the cryptographic state
influences subsequent control flow decisions.

LA-1045 naming honesty: despite the module name this is NOT whitebox
cryptography.  The seed, state, and history are ordinary Python objects
visible in memory; there is no key hiding, no encoded tables, no attack
model, and no integration transform.  It is stateful pseudo-random
branching with AES-like round operations.  Its protection value is
control-flow obfuscation through execution-dependent state, full stop --
it provides NO resistance against a whitebox attacker (one who observes
the executing program's memory), and must not be cited as whitebox
cryptographic evidence.

WHITEBOX_HONESTY = None  # see module constant below
"""

WHITEBOX_HONESTY = {
    "is_whitebox_cryptography": False,
    "key_hiding_present": False,
    "resistance_against_memory_observing_attacker": False,
    "actual_mechanism": "stateful pseudo-random branching with AES-like rounds",
    "protection_value": "control-flow obfuscation only",
}

import hashlib
import struct
from typing import Any, Callable, Dict, List, Optional, Tuple


def _aes_sbox_byte(b: int) -> int:
    sbox = [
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
    return sbox[b & 0xFF]


class EntangledState:
    """Cryptographic state that evolves with execution path decisions.

    LA-1044 semantic contract: state must be DETERMINISTIC.  The old
    os.urandom default made guarded control flow nondeterministic across
    runs of the same program on the same inputs -- not obfuscation but
    semantic breakage.  Additionally, guarded_path callers must pass
    branch pairs that are semantically equivalent in observable outcome
    (the entanglement chooses HOW to compute, never WHAT); see the
    guarded_path contract.
    """

    _DEFAULT_SEED = bytes(range(16))  # deterministic; overridable per build

    # LA-1047: path_history is a DIAGNOSTIC window, not the record of truth.
    # The old implementation appended every decision to unbounded lists, so
    # a long-running protected program accumulated memory linearly in
    # uptime even though nothing consumes more than counts, uniques, and
    # recent entries.  Retention is now bounded at a documented window
    # while exact summary semantics are preserved by dedicated counters:
    #   path_history  -- the most recent HISTORY_RETENTION entries (bounded)
    #   _path_count   -- exact total decisions processed (integer)
    #   _unique_paths -- exact set of distinct path ids; memory proportional
    #                    to the number of DISTINCT paths in the program
    #                    (inherent to the feature), never to uptime
    HISTORY_RETENTION = 4096

    def __init__(self, seed: Optional[bytes] = None):
        self.state = list(seed if seed is not None else self._DEFAULT_SEED)
        self.path_history: List[int] = []
        self._path_count = 0
        self._unique_paths: set = set()
        self.round = 0

    def _sub_bytes(self) -> None:
        self.state = [_aes_sbox_byte(b) for b in self.state]

    def _shift_rows(self) -> None:
        s = bytearray(16)
        for i in range(16):
            row = i % 4
            shift = row
            src = (i // 4) * 4 + (i + shift * 4) % 16
            if src < 16:
                s[i] = self.state[src]
            else:
                s[i] = self.state[i]
        self.state[0:4] = s[0:4]
        self.state[4:8] = s[4:8]
        self.state[8:12] = s[8:12]
        self.state[12:16] = s[12:16]
        self.state = list(s)

    def _mix_column(self, col: List[int]) -> List[int]:
        a = col[:]
        b = [((x << 1) ^ (0x11B if (x & 0x80) else 0)) & 0xFF for x in a]
        r = [
            b[0] ^ a[3] ^ a[2] ^ b[1] ^ a[1],
            b[1] ^ a[0] ^ a[3] ^ b[2] ^ a[2],
            b[2] ^ a[1] ^ a[0] ^ b[3] ^ a[3],
            b[3] ^ a[2] ^ a[1] ^ b[0] ^ a[0],
        ]
        return [x & 0xFF for x in r]

    def _mix_columns(self) -> None:
        for c in range(4):
            col = [self.state[c + 4 * r] for r in range(4)]
            mixed = self._mix_column(col)
            for r in range(4):
                self.state[c + 4 * r] = mixed[r]

    def _add_round_key(self, path_hash: int) -> None:
        # LA-1046 root fix: the pre-fix shifted by ``(i % 8) * 4`` -- state
        # byte i reused overlapping 4-bit windows of only the low 36 hash
        # bits, so diffusion was weak and most of the 64-bit path_hash was
        # unused.  Each state byte now XORs a DISTINCT byte of the full
        # hash digest: the integer is expanded to its 8 bytes and cycled
        # with a round-dependent rotation so all 64 bits participate and
        # no window overlaps.
        key_bytes = path_hash.to_bytes(8, "big")
        for i in range(16):
            self.state[i] ^= key_bytes[(i + self.round) % 8]

    def process_path_decision(self, path_id: int) -> int:
        """Update cryptographic state based on a path decision, return decision value."""
        self._path_count += 1
        self._unique_paths.add(path_id)
        self.path_history.append(path_id)
        # LA-1047: amortized bounded retention -- memory stays under
        # 2x HISTORY_RETENTION entries regardless of uptime, while the
        # most-recent diagnostic window and exact counters are preserved.
        if len(self.path_history) >= 2 * self.HISTORY_RETENTION:
            del self.path_history[:self.HISTORY_RETENTION]
        self.round += 1
        if self.round % 4 == 0:
            self._sub_bytes()
        if self.round % 8 == 0:
            self._shift_rows()
        if self.round % 16 == 0:
            self._mix_columns()
        path_hash = int.from_bytes(
            hashlib.sha256(
                struct.pack(">I", path_id) + bytes(self.state)
            ).digest()[:8], "big"
        )
        self._add_round_key(path_hash)
        decision_val = (path_hash & 0x7FFFFFFF) % 3
        return decision_val

    def get_state_bytes(self) -> bytes:
        return bytes(self.state)

    def get_path_summary(self) -> dict:
        return {
            "round": self.round,
            "state_hex": self.get_state_bytes().hex()[:16],
            # LA-1047: exact totals from the counters -- len(path_history)
            # would silently undercount once the retention window filled.
            "path_count": self._path_count,
            "unique_paths": len(self._unique_paths),
            "path_history_window": len(self.path_history),
        }


class FlowEntangler:
    """Entangles control-flow decisions with execution-dependent state.

    This is not whitebox cryptography: it embeds AES-like operations into a
    stateful branching diagnostic, provides no key hiding, and (as wired by
    the build pipeline) performs no integrated payload transform.  Its only
    honest protection value is control-flow obfuscation research telemetry.
    """

    def __init__(self, seed: Optional[bytes] = None):
        self.state = EntangledState(seed)
        self._entangled_paths: Dict[int, str] = {}
        # LA-1047: bounded diagnostic window plus exact counter -- the
        # unbounded per-decision tuple list was the second half of the
        # linear-memory defect.
        self._decisions: List[Tuple[int, int, str]] = []
        self._decision_count = 0

    def make_decision(self, path_name: str, path_id: int) -> bool:
        """Make a control-flow decision that updates crypto state."""
        val = self.state.process_path_decision(path_id)
        self._decision_count += 1
        self._decisions.append((path_id, val, path_name))
        retention = EntangledState.HISTORY_RETENTION
        if len(self._decisions) >= 2 * retention:
            del self._decisions[:retention]
        self._entangled_paths[path_id] = path_name
        return val % 2 == 0

    def guarded_path(self, path_name: str, path_id: int,
                     true_fn: Callable, false_fn: Callable) -> Any:
        """Execute true_fn or false_fn based on entangled state.

        CONTRACT (LA-1044): the two branches must be semantically
        equivalent in observable outcome -- this primitive diversifies
        HOW a result is computed, never WHAT is computed.  Passing
        outcome-distinct branches makes program behavior depend on
        entangled state, which is semantic-changing transformation,
        not obfuscation.
        """
        if self.make_decision(path_name, path_id):
            return true_fn()
        return false_fn()

    def get_entanglement_summary(self) -> dict:
        return {
            "state": self.state.get_path_summary(),
            # LA-1047: exact total from the counter, not the bounded window.
            "decisions": self._decision_count,
            "decisions_window": len(self._decisions),
            "entangled_paths": len(self._entangled_paths),
            "paths": self._entangled_paths,
        }

    def get_state_bytes(self) -> bytes:
        return self.state.get_state_bytes()
