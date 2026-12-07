from __future__ import annotations

import struct
from dataclasses import dataclass
from typing import ClassVar, Dict, List, Optional, Tuple


IR_INSTRUCTIONS: Dict[str, int] = {
    "nop": 0x00,
    "add": 0x01,
    "sub": 0x02,
    "mul": 0x03,
    "div": 0x04,
    "mod": 0x05,
    "xor": 0x06,
    "and": 0x07,
    "or": 0x08,
    "shl": 0x09,
    "shr": 0x0A,
    "not": 0x0B,
    "neg": 0x0C,
    "load": 0x0D,
    "store": 0x0E,
    "mov": 0x0F,
    "cmp": 0x10,
    "jmp": 0x11,
    "je": 0x12,
    "jne": 0x13,
    "call": 0x14,
    "ret": 0x15,
    "push": 0x16,
    "pop": 0x17,
}

OPCODE_TO_NAME: Dict[int, str] = {v: k for k, v in IR_INSTRUCTIONS.items()}


@dataclass
class IrInstruction:
    opcode: int
    rd: int = 0
    rs1: int = 0
    rs2: int = 0
    imm: int = 0

    REG_BITS: ClassVar[int] = 8
    IMM_BITS: ClassVar[int] = 16

    @staticmethod
    def _validate_width(value: int, bits: int, field: str) -> int:
        """LA-581: reject out-of-range fields instead of wrapping them.

        The pre-fix encoding bitwise-masked every field into width, so
        opcode 0x101 silently became 0x01 ('add'), register 300 became
        44, and immediate 0x1FFFF became 0xFFFF -- each producing a
        DIFFERENT instruction than the caller wrote, with no signal.
        Silent numeric wrap in an instruction encoding is a correctness
        and security hazard (the emitted bytes are not the program the
        author specified).  Invalid fields now raise instead.
        """
        if not isinstance(value, int):
            raise TypeError(
                f"{field} must be an int, got {type(value).__name__}")
        if value < 0 or value >= (1 << bits):
            raise ValueError(
                f"{field}={value} does not fit in {bits} bits "
                f"[0, {(1 << bits) - 1}]; refusing to silently wrap it "
                f"into a different instruction (LA-581)")
        return value

    def encode(self) -> bytes:
        opcode = self._validate_width(self.opcode, 8, "opcode")
        rd = self._validate_width(self.rd, self.REG_BITS, "rd")
        rs1 = self._validate_width(self.rs1, self.REG_BITS, "rs1")
        rs2 = self._validate_width(self.rs2, self.REG_BITS, "rs2")
        imm = self._validate_width(self.imm, self.IMM_BITS, "imm")
        packed = (opcode << 24) | (rd << 16) | (rs1 << 8) | rs2
        return struct.pack(">I", packed) + struct.pack(">H", imm)

    @classmethod
    def decode(cls, data: bytes, offset: int = 0) -> Tuple[IrInstruction, int]:
        if offset + 6 > len(data):
            raise ValueError("Not enough data to decode IrInstruction")
        packed = struct.unpack_from(">I", data, offset)[0]
        imm = struct.unpack_from(">H", data, offset + 4)[0]
        opcode = (packed >> 24) & 0xFF
        rd = (packed >> 16) & 0xFF
        rs1 = (packed >> 8) & 0xFF
        rs2 = packed & 0xFF
        return cls(opcode=opcode, rd=rd, rs1=rs1, rs2=rs2, imm=imm), offset + 6

    def mnemonic(self) -> str:
        name = OPCODE_TO_NAME.get(self.opcode, f"op_{self.opcode:#04x}")
        return f"{name} r{self.rd}, r{self.rs1}, r{self.rs2}, #{self.imm}"

    def __repr__(self) -> str:
        return self.mnemonic()


class IrGenome:
    INSTRUCTION_SIZE = 6

    def __init__(self, instructions: Optional[List[IrInstruction]] = None):
        self.instructions: List[IrInstruction] = instructions or []

    def __len__(self) -> int:
        return len(self.instructions)

    def encode(self) -> bytes:
        buf = bytearray()
        for instr in self.instructions:
            buf.extend(instr.encode())
        return bytes(buf)

    @classmethod
    def decode(cls, data: bytes) -> IrGenome:
        """Decode a byte stream into an instruction genome.

        LA-579: the pre-fix looped only while six bytes remained and
        silently DISCARDED trailing 1-5 bytes -- corrupt or truncated
        bytecode was accepted as a valid shorter program.  Trailing
        residue now fails closed: the input must be an exact multiple
        of the instruction size.
        """
        if len(data) % cls.INSTRUCTION_SIZE != 0:
            raise ValueError(
                "IR bytecode length %d is not a multiple of the %d-byte "
                "instruction size -- trailing partial instruction would "
                "be silently dropped" % (len(data), cls.INSTRUCTION_SIZE))
        instructions: List[IrInstruction] = []
        offset = 0
        while offset + cls.INSTRUCTION_SIZE <= len(data):
            instr, offset = IrInstruction.decode(data, offset)
            instructions.append(instr)
        return cls(instructions=instructions)

    def to_ir_text(self) -> str:
        lines: List[str] = []
        for i, instr in enumerate(self.instructions):
            lines.append(f"  {i:4d}:  {instr.mnemonic()}")
        return "\n".join(lines)

    def mutate(self, rng_state: int) -> Tuple[IrGenome, int]:
        if not self.instructions:
            return self, rng_state
        idx = rng_state % len(self.instructions)
        rng_state = (rng_state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        instr = self.instructions[idx]
        mutated = IrInstruction(
            opcode=instr.opcode,
            rd=(instr.rd + (rng_state & 0xFF)) & 0xFF,
            rs1=(instr.rs1 + ((rng_state >> 8) & 0xFF)) & 0xFF,
            rs2=(instr.rs2 + ((rng_state >> 16) & 0xFF)) & 0xFF,
            imm=(instr.imm + (rng_state & 0xFFFF)) & 0xFFFF,
        )
        new_instrs = list(self.instructions)
        new_instrs[idx] = mutated
        return IrGenome(instructions=new_instrs), rng_state

    def crossover(self, other: IrGenome, rng_state: int) -> IrGenome:
        if not self.instructions or not other.instructions:
            return IrGenome(instructions=self.instructions[:])
        point_a = rng_state % len(self.instructions)
        rng_state = (rng_state * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        # LA-580: the pre-fix reused the same index as the cut in BOTH
        # parents -- when it exceeded the second parent's length, every
        # instruction after the cut silently vanished.  The cut is now
        # proportional: the same FRACTION is applied in each parent's own
        # coordinate space, so both parents always contribute.
        point_b = (point_a * len(other.instructions)) // len(self.instructions)
        point_b = min(point_b, len(other.instructions) - 1)
        child_instrs = self.instructions[:point_a] + other.instructions[point_b:]
        return IrGenome(instructions=child_instrs)
