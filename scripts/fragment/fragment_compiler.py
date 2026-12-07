"""Fragment Compiler — encrypted fragmentation of uninterpreted byte ranges.

This module is a cryptographic fragmentation primitive only.  It splits an
opaque byte string into ranges and encrypts/decrypts those ranges with
chain-bound keys.  It does NOT implement an execute-then-wipe lifecycle:
there is no executor, no register-state transfer, no plaintext lifetime
management, no wiping of caller-held plaintext/keys, and no validation that
decrypted ranges are executable.  Those properties are architecturally
unavailable here because the input is uninterpreted bytes with no ISA or
runtime contract.

The separate ``micro_fragment.MicroFragmentExecutor`` implements a narrower
source-level decrypt/exec/wipe lifecycle for complete Python top-level
statements, with its own documented immutable-object erasure boundary.

Each fragment key is derived from the *previous fragment's content digest*, creating
cryptographic fragment binding: recovering one fragment is insufficient
because you cannot decrypt the next without the previous fragment's content digest.

TWIN: scripts/fragment/micro_fragment.py (per-line fragments, index-derived
keys, no chaining) and scripts/binding/crypto_binding.py (context-bound
Fragment→BoundFragment transform) — different granularity/binding; do not merge.
"""

from __future__ import annotations
import hashlib
import hmac
import os
import struct
from dataclasses import dataclass, field
from typing import List, Optional, Tuple


@dataclass
class Fragment:
    """A single fragment of bytecode."""
    id: int
    instructions: bytes
    input_regs: List[str] = field(default_factory=list)
    output_regs: List[str] = field(default_factory=list)
    next_fragment_id: Optional[int] = None
    encrypted_blob: bytes = b''
    key_slot: int = 0


@dataclass
class CompiledFragment:
    """Encrypted fragment ready for payload embedding."""
    id: int
    encrypted_data: bytes
    plaintext_size: int
    key_slot: int
    next_fragment_id: Optional[int]
    output_regs: List[str] = field(default_factory=list)
    input_regs: List[str] = field(default_factory=list)


def derive_fragment_key(
    previous_output: bytes,
    chain_key: bytes,
    fragment_id: int,
) -> bytes:
    """Derive a fragment key using cryptographic chain binding.

    key = HMAC-SHA256(chain_key, previous_output || fragment_id)
    
    Fragment A key: HMAC(chain_key, 0x00 * 8 || 0)
    Fragment B key: HMAC(chain_key, A_output || 1)
    Fragment C key: HMAC(chain_key, B_output || 2)
    """
    if previous_output is None:
        previous_output = b'\x00' * 8
    h = hmac.new(chain_key, digestmod=hashlib.sha256)
    h.update(previous_output)
    h.update(struct.pack('<I', fragment_id))
    return h.digest()


def _fragment_crypto_auth_key(chain_key: bytes) -> bytes:
    """Separated authentication key for fragment ciphertext tags."""
    return hashlib.sha256(b"fragment-compiler-auth-v1" + chain_key).digest()


def _fragment_crypto_tag(
    auth_key: bytes, fragment_id: int, plaintext_len: int, ciphertext: bytes,
    chain_context: bytes = b"",
) -> bytes:
    """Authentication tag over position, length, ciphertext, AND chain state.

    LA-1600: the pre-fix tag bound only fragment_id/len/ciphertext -- a
    correct ciphertext supplied with the WRONG chain state authenticated
    successfully and then decrypted to garbage, because the decryption
    key depends on chain state the tag never covered.  Binding the chain
    context into the tag makes wrong-chain decryption fail closed at the
    authentication step instead of releasing corrupted plaintext.
    """
    h = hmac.new(auth_key, digestmod=hashlib.sha256)
    h.update(struct.pack("<I", fragment_id))
    h.update(struct.pack("<I", plaintext_len))
    h.update(hashlib.sha256(chain_context).digest())
    h.update(ciphertext)
    return h.digest()



def aes_ctr_encrypt_fragment(
    plaintext: bytes,
    key: bytes,
) -> bytes:
    """Encrypt fragment data using AES-256-CTR (pure Python).

    Requires the encrypt.aes module that ships with this repository. There
    is deliberately no fallback cipher: a silent downgrade changes the
    security contract without any signal (audit F11).
    """
    try:
        from encrypt.aes import aes256_ctr_encrypt
        nonce = hashlib.sha256(key).digest()[:8]
        return aes256_ctr_encrypt(plaintext, key, nonce)
    except ImportError as e:
        # encrypt.aes ships with this repository, so ImportError means a
        # broken installation and must fail closed.
        raise RuntimeError(
            'encrypt.aes unavailable; refusing silent cipher downgrade'
        ) from e


class FragmentAnalyzer:
    """Analyzes bytecode to identify natural fragment boundaries.

    Supports:
    - Basic block boundaries (jump/call targets)
    - Fixed-size instruction grouping
    - Data-dependency isolation points
    """

    def __init__(self, min_fragment_instructions: int = 3, max_fragment_instructions: int = 8):
        self.min_size = min_fragment_instructions
        self.max_size = max_fragment_instructions

    def analyze(self, bytecode: bytes) -> List[Tuple[int, int]]:
        """Return list of (start, end) byte ranges for fragments.

        LA-551: the instruction-length table encodes this repository's
        custom VM opcode encoding with no external ISA version/magic to
        validate against.  Silent misparsing used to desynchronize every
        downstream boundary: a wrong length shifted all subsequent
        instruction starts, splitting fragments inside instructions.
        The parse is now validated strictly before any boundary is
        trusted: instruction decoding must consume the input EXACTLY
        (final instruction ends at the buffer end, no zero-length or
        un-decodable instruction), otherwise analysis refuses the input
        rather than emitting corrupted fragment boundaries.
        """
        total_len = len(bytecode)
        if total_len == 0:
            return []
        if total_len <= self.min_size:
            return [(0, total_len)]
        self._validate_strict_parse(bytecode)
        boundaries = self._find_boundaries(bytecode)
        return self._build_fragments(boundaries, total_len)

    def _validate_strict_parse(self, bytecode: bytes) -> None:
        """Fail closed if the encoding parse does not consume input exactly."""
        pos = 0
        n = len(bytecode)
        while pos < n:
            inst_len = self._instruction_length(bytecode, pos)
            if inst_len <= 0:
                raise ValueError(
                    "bytecode does not parse under the VM opcode encoding "
                    "at offset %d -- refusing to fragment desynchronized "
                    "input" % pos)
            pos += inst_len
        if pos != n:
            raise ValueError(
                "bytecode parse overran the buffer end -- input is not a "
                "valid instruction stream under this encoding")

    def _find_boundaries(self, bytecode: bytes) -> List[int]:
        """Find natural boundary points in bytecode."""
        boundaries = set()
        boundaries.add(0)
        boundaries.add(len(bytecode))
        pos = 0
        while pos < len(bytecode):
            inst_len = self._instruction_length(bytecode, pos)
            if inst_len == 0:
                pos += 1
                continue
            opcode = bytecode[pos]
            if opcode in (0x10, 0x11, 0x12, 0x16, 0x17, 0x18, 0x23, 0x34):
                boundaries.add(pos)
                next_inst = pos + inst_len
                if next_inst < len(bytecode):
                    boundaries.add(next_inst)
            pos += inst_len
        return sorted(boundaries)

    def _build_fragments(
        self, boundaries: List[int], total_len: int
    ) -> List[Tuple[int, int]]:
        """Build fragment ranges from boundary points."""
        fragments = []
        i = 0
        while i < len(boundaries) - 1:
            start = boundaries[i]
            end = boundaries[i + 1]
            span = end - start
            if span < self.min_size:
                merged = False
                for j in range(i + 1, len(boundaries) - 1):
                    candidate_end = boundaries[j + 1]
                    if candidate_end - start <= self.max_size:
                        end = candidate_end
                        merged = True
                    else:
                        break
                if not merged:
                    end = boundaries[i + 1]
                    while end - start < self.min_size and i + 1 < len(boundaries) - 1:
                        i += 1
                        end = boundaries[i + 1]
            if end - start > self.max_size:
                sub_start = start
                while sub_start < end:
                    sub_end = min(sub_start + self.max_size, end)
                    fragments.append((sub_start, sub_end))
                    sub_start = sub_end
            else:
                fragments.append((start, end))
            # LA-549: the pre-fix advanced via a linear index() search
            # over the boundary list for control flow.
            # If end ever escaped the boundary set (merge-scan overshoot,
            # mutated iteration state) that lookup raised ValueError and
            # fragment analysis crashed on ordinary bytecode.  Advance by
            # position instead: end is always boundaries[k] for some k
            # ahead of i -- find it by scanning forward, which cannot
            # raise and cannot loop.
            k = i + 1
            while k < len(boundaries) and boundaries[k] < end:
                k += 1
            i = k
        return fragments

    def _instruction_length(self, code: bytes, offset: int) -> int:
        if offset >= len(code):
            return 0
        opcode = code[offset]
        opcode_map = {
            0: 1, 1: 3, 2: 3, 3: 3, 4: 3, 5: 3, 6: 3, 7: 3, 8: 3, 9: 2,
            10: 3, 11: 3, 12: 3, 13: 3, 14: 4, 15: 1,
            16: 5, 17: 5, 18: 5, 19: 1, 20: 1, 21: 1, 22: 1,
            23: 5, 24: 1, 25: 2, 26: 2,
            34: 10,
        }
        # LA-551: undefined opcodes previously fell through to an invented
        # default length of 3 -- arbitrary garbage input "parsed" with
        # fabricated instruction boundaries, and every downstream fragment
        # boundary was silently desynchronized.  Undefined opcodes now
        # return 0 (un-decodable) and the strict-parse validation in
        # analyze() refuses the input.
        if opcode == 34:
            return 10
        if opcode in opcode_map:
            return opcode_map[opcode]
        return 0


class FragmentCompiler:
    """Splits function bytecode into encrypted fragments with chain binding.

    Usage:
        compiler = FragmentCompiler(chain_key=os.urandom(32))
        compiled = compiler.compile_all(function_bytecode)
    """

    def __init__(
        self,
        chain_key: Optional[bytes] = None,
        min_instructions: int = 3,
        max_instructions: int = 8,
    ):
        self.chain_key = chain_key or os.urandom(32)
        self.analyzer = FragmentAnalyzer(min_instructions, max_instructions)
        self.next_key_slot = 0

    @staticmethod
    def execution_capability_report() -> dict:
        """Machine-readable honest boundary for execution-related claims."""
        return {
            "byte_range_encryption": True,
            "chain_bound_decryption": True,
            "fragment_execution": False,
            "register_state_transfer": False,
            "plaintext_lifetime_control": False,
            "plaintext_or_key_wiping": False,
            "executable_validation": False,
            "boundary": (
                "inputs are uninterpreted byte ranges with no ISA/register/runtime "
                "contract, so execution semantics are architecturally unavailable"),
            "executable_alternative": (
                "micro_fragment.MicroFragmentExecutor for complete top-level "
                "Python statements, subject to its documented Python memory boundary"),
        }

    def compile_all(
        self,
        bytecode: bytes,
        input_regs_map: Optional[dict] = None,
        output_regs_map: Optional[dict] = None,
    ) -> List[CompiledFragment]:
        """Split bytecode into encrypted, chain-bound fragments."""
        if not bytecode:
            return []
        ranges = self.analyzer.analyze(bytecode)
        fragments: List[Fragment] = []
        for i, (start, end) in enumerate(ranges):
            chunk = bytecode[start:end]
            frag = Fragment(
                id=i,
                instructions=chunk,
                next_fragment_id=i + 1 if i < len(ranges) - 1 else None,
                key_slot=self.next_key_slot,
            )
            if input_regs_map:
                frag.input_regs = input_regs_map.get(i, [])
            if output_regs_map:
                frag.output_regs = output_regs_map.get(i, [])
            fragments.append(frag)
            self.next_key_slot += 1
        return self._encrypt_chain(fragments)

    def _encrypt_chain(
        self, fragments: List[Fragment]
    ) -> List[CompiledFragment]:
        """Encrypt fragments with chain-bound keys."""
        compiled = []
        prev_output: Optional[bytes] = None
        for frag in fragments:
            key = derive_fragment_key(prev_output, self.chain_key, frag.id)
            encrypted = aes_ctr_encrypt_fragment(frag.instructions, key)
            # LA-550: chain fragments carry the same authentication
            # framing as encrypt_single -- ciphertext || HMAC tag
            auth_key = _fragment_crypto_auth_key(self.chain_key)
            tag = _fragment_crypto_tag(
                auth_key, frag.id, len(frag.instructions), encrypted,
                chain_context=prev_output or b"")
            encrypted = encrypted + tag
            cf = CompiledFragment(
                id=frag.id,
                encrypted_data=encrypted,
                plaintext_size=len(frag.instructions),
                key_slot=frag.key_slot,
                next_fragment_id=frag.next_fragment_id,
                output_regs=frag.output_regs,
                input_regs=frag.input_regs,
            )
            compiled.append(cf)
            # LA-548: the pre-fix derived the chain input from
            # the builtin bytes hash -- process-randomized
            # (PYTHONHASHSEED), so persisted encrypted
            # fragments were undecryptable in any other process: the key
            # chain differed every run.  The chain input is now a
            # deterministic SHA-256 truncation.  Honest semantics note:
            # this binds keys to fragment CONTENT in sequence (real
            # cryptographic chaining -- reorder or tamper breaks the
            # chain), not to runtime execution outputs, which cannot
            # exist at compile time by construction.
            chain_input = hashlib.sha256(frag.instructions).digest()[:8]
            prev_output = chain_input
        return compiled

    def encrypt_single(
        self,
        fragment_id: int,
        plaintext: bytes,
        prev_output: Optional[bytes] = None,
    ) -> Tuple[bytes, int, bytes]:
        """Encrypt a single fragment with derived key.

        Returns (encrypted_data, plaintext_size, key)
        """
        key = derive_fragment_key(prev_output, self.chain_key, fragment_id)
        encrypted = aes_ctr_encrypt_fragment(plaintext, key)
        # LA-550: bare CTR ciphertext is malleable -- bit flips alter
        # decrypted instructions undetected.  The blob now self-frames as
        # ciphertext || HMAC-SHA256(fragment_id, plaintext_len, ciphertext)
        # and decryption verifies before returning any plaintext.
        auth_key = _fragment_crypto_auth_key(self.chain_key)
        tag = _fragment_crypto_tag(
            auth_key, fragment_id, len(plaintext), encrypted,
            chain_context=prev_output or b"")
        return encrypted + tag, len(plaintext), key


    def decrypt_fragment(
        self,
        encrypted_data: bytes,
        fragment_id: int,
        prev_output: Optional[bytes] = None,
        plaintext_len: Optional[int] = None,
    ) -> bytes:
        """Decrypt a single fragment using chain-derived key.

        LA-550: the blob must carry its authentication tag (last 32
        bytes); tampered or truncated ciphertexts raise rather than
        decrypting corrupted instructions.
        """
        if len(encrypted_data) < 32:
            raise ValueError("fragment too short to carry authentication tag")
        ciphertext, tag = encrypted_data[:-32], encrypted_data[-32:]
        auth_key = _fragment_crypto_auth_key(self.chain_key)
        plen = plaintext_len if plaintext_len is not None else len(ciphertext)
        # LA-1600: the tag binds the chain state used for key derivation --
        # a caller presenting correct ciphertext under the wrong chain
        # state fails authentication rather than decrypting to garbage
        expected = _fragment_crypto_tag(
            auth_key, fragment_id, plen, ciphertext,
            chain_context=prev_output or b"")
        if not hmac.compare_digest(tag, expected):
            raise ValueError(
                "fragment authentication failed -- ciphertext tampered or wrong key")
        key = derive_fragment_key(prev_output, self.chain_key, fragment_id)
        return aes_ctr_encrypt_fragment(ciphertext, key)
