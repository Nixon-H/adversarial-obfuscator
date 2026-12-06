"""
verifier/binary_reader.py

Purpose:
Extracts/injects proof certificate sections from binary files. Proof data
is stored as base64-encoded blobs delimited by markers
(__NIXON_PROOF_BEGIN__ / __NIXON_PROOF_END__) appended to the binary.

Security Relevance:
The binary reader is the extraction interface. If it fails to find a proof
section (or finds the wrong one), verification will incorrectly fail or
pass. The three search strategies (marker, begin/end markers, regex)
provide defense-in-depth against minor format variations.

LA-1023 trust boundary: the VERIFICATION path (extract_proof_section and
everything the standalone verifier consumes) is self-contained stdlib code
with no producer dependencies.  inject_proof_section is producer-side
WRITE functionality housed here historically -- it imports producer ELF
embedding machinery -- and no part of verification ever calls it.

Dependencies:
- base64 (encoding)
"""
from __future__ import annotations

import base64
import hashlib
import json
import re


class BinaryReader:
    """
    BinaryReader

    What it validates:
    That a proof section exists in the binary and can be decoded.

    Security impact:
    If extraction silently returns garbage (e.g., wrong marker, truncated
    base64), the verifier will either reject a valid binary or accept an
    invalid proof.

    Failure mode:
    ValueError("No proof section found") — safe rejection.
    base64.b64decode error — caught as ValueError, safe rejection.
    """
    PROOF_MARKER = b"__NIXON_PROOF__"
    PROOF_START = b"__NIXON_PROOF_BEGIN__"
    PROOF_END = b"__NIXON_PROOF_END__"

    TRAILER_START = b"__NIXON_PROOF_TRAILER__"
    TRAILER_END = b"__NIXON_PROOF_TRAILER_END__"

    @staticmethod
    def _extract_elf_proof(data: bytes) -> bytes:
        """Read a real ``.proof`` ELF section (LA-760)."""
        import struct
        if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
            raise ValueError("not 64-bit LE ELF")
        endian = "<"
        (e_shoff,) = struct.unpack_from(endian + "Q", data, 40)
        (e_shentsize,) = struct.unpack_from(endian + "H", data, 58)
        (e_shnum,) = struct.unpack_from(endian + "H", data, 60)
        (e_shstrndx,) = struct.unpack_from(endian + "H", data, 62)
        if not e_shoff or not e_shnum or e_shstrndx >= e_shnum:
            raise ValueError("no usable section table")
        shdrs = []
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            shdrs.append(struct.unpack_from(endian + "IIQQQQIIQQ", data, off))
        strh = shdrs[e_shstrndx]
        strtab = data[strh[4]:strh[4] + strh[5]]
        for sh in shdrs:
            name_end = strtab.find(b"\x00", sh[0])
            name = strtab[sh[0]:name_end] if 0 <= sh[0] < len(strtab) else b""
            if name == b".proof":
                return data[sh[4]:sh[4] + sh[5]]
        raise ValueError("no .proof section")

    @staticmethod
    def _locate_elf_proof(data: bytes) -> tuple:
        """Return (offset, size) of the ``.proof`` section content."""
        import struct
        if data[:4] != b"\x7fELF" or data[4] != 2 or data[5] != 1:
            raise ValueError("not 64-bit LE ELF")
        endian = "<"
        e_shoff = struct.unpack_from(endian + "Q", data, 40)[0]
        e_shentsize = struct.unpack_from(endian + "H", data, 58)[0]
        e_shnum = struct.unpack_from(endian + "H", data, 60)[0]
        e_shstrndx = struct.unpack_from(endian + "H", data, 62)[0]
        if not e_shoff or not e_shnum or e_shstrndx >= e_shnum:
            raise ValueError("no usable section table")
        shdrs = []
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            shdrs.append(struct.unpack_from(endian + "IIQQQQIIQQ", data, off))
        strh = shdrs[e_shstrndx]
        strtab = data[strh[4]:strh[4] + strh[5]]
        for sh in shdrs:
            name_end = strtab.find(b"\x00", sh[0])
            name = strtab[sh[0]:name_end] if 0 <= sh[0] < len(strtab) else b""
            if name == b".proof":
                return sh[4], sh[5]
        raise ValueError("no .proof section")

    def extract_proof_section(self, binary_path: str) -> bytes:
        with open(binary_path, "rb") as f:
            data = f.read()
        # LA-760: real ELF section takes precedence over any trailer
        if data[:4] == b"\x7fELF":
            try:
                return self._extract_elf_proof(data)
            except ValueError:
                pass  # fall through to trailer scan for hybrid cases
        start = data.find(self.TRAILER_START)
        end = data.find(self.TRAILER_END)
        if start >= 0 and end > start:
            proof_b64 = data[start + len(self.TRAILER_START):end].strip(b" :\n")

            return base64.b64decode(proof_b64)
        start = data.find(self.PROOF_MARKER)
        if start >= 0:
            after = data[start + len(self.PROOF_MARKER):]
            proof_b64 = after.split(b"\n")[0].strip()
            return base64.b64decode(proof_b64)
        start = data.find(self.PROOF_START)
        end = data.find(self.PROOF_END)
        if start >= 0 and end > start:
            proof_b64 = data[start + len(self.PROOF_START):end].strip()
            return base64.b64decode(proof_b64)
        try:
            text = data.decode("utf-8", errors="ignore")
            m = re.search(r"#\s*__NIXON_PROOF__\s*:\s*([A-Za-z0-9+/=]+)", text)
            if m:
                return base64.b64decode(m.group(1))
        except Exception:
            pass
        raise ValueError(f"No proof section found in {binary_path}")

    def inject_proof_section(self, binary_path: str, proof_data: bytes):
        # When the payload is a certificate-chain JSON document, bind it to
        # the exact pre-embedding binary bytes.  StandaloneVerifier rejects
        # chain payloads without this binding; non-JSON opaque payloads are
        # left byte-for-byte unchanged for the generic reader/writer API.
        with open(binary_path, "rb") as f:
            binary_content = f.read()
        binary_hash = hashlib.sha256(binary_content).hexdigest()
        try:
            chain_data = json.loads(proof_data.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            chain_data = None
        if isinstance(chain_data, dict) and isinstance(chain_data.get("certificates"), list):
            chain_data["binary_hash"] = binary_hash
            try:
                from scripts.artifact_sign import sign_proof_payload
                sig = sign_proof_payload(chain_data)
            except Exception:
                sig = None
            if sig:
                chain_data["proof_signature"] = sig
            proof_data = json.dumps(chain_data).encode("utf-8")
        elif isinstance(chain_data, list) and all(isinstance(c, dict) for c in chain_data):
            for cert in chain_data:
                cert["binary_hash"] = binary_hash
            try:
                from scripts.artifact_sign import sign_proof_payload
                sig = sign_proof_payload({"certificates": chain_data})
            except Exception:
                sig = None
            if sig:
                chain_data = {"certificates": chain_data,
                              "proof_signature": sig}
            proof_data = json.dumps(chain_data).encode("utf-8")

        is_elf = binary_content[:4] == b"\x7fELF"
        is_structured = is_elf or binary_content[:2] == b"MZ" or binary_content[:4] in (
            b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
            b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe")
        if is_elf:
            # LA-760: genuine .proof section via objcopy-style relocation.
            # The hash binding is authenticode-style: the digest covers the
            # FINAL binary excluding the proof section content -- no
            # pre-embedding reconstruction is possible after section-table
            # relocation.  Fixed-width placeholder keeps the chain length
            # (and therefore every offset) stable when the real digest
            # is patched in afterwards.
            from scripts.proofs.proof_carrying import ProofCarryingObfuscator
            placeholder = "0" * 64
            if isinstance(chain_data, dict):
                chain_data["binary_hash"] = placeholder
            elif isinstance(chain_data, list):
                for cert in chain_data:
                    if isinstance(cert, dict):
                        cert["binary_hash"] = placeholder
            proof_data = json.dumps(chain_data).encode("utf-8")
            ProofCarryingObfuscator._embed_proof_elf(binary_path, binary_content, proof_data)
            with open(binary_path, "rb") as f:
                final_data = f.read()
            try:
                proof_off, proof_size = self._locate_elf_proof(final_data)
            except ValueError:
                return  # embedding produced no section; leave as-is
            digest = hashlib.sha256(
                final_data[:proof_off] + final_data[proof_off + proof_size:]
            ).hexdigest()
            section = final_data[proof_off:proof_off + proof_size]
            patched = section.replace(placeholder.encode(), digest.encode(), 1)
            if patched != section:
                with open(binary_path, "r+b") as f:
                    f.seek(proof_off)
                    f.write(patched)
            return
        if is_structured:
            raise ValueError(
                "LA-760: proof injection into PE/Mach-O binaries unsupported: "
                "raw appending corrupts structured/signed formats")
        proof_b64 = base64.b64encode(proof_data).decode("ascii")
        marker = self.TRAILER_START.decode("ascii")
        end = self.TRAILER_END.decode("ascii")
        payload = f"\n# {marker}:{proof_b64}:{end}\n"
        with open(binary_path, "ab") as f:
            f.write(payload.encode("ascii"))
