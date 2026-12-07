"""
proofs/proof_carrying.py

Purpose:
Implements Proof-Carrying Obfuscation (PCO). Each transformation pass emits
a Z3-based equivalence proof, serialized as a proof certificate alongside the
obfuscated code. The proof can be independently verified without trusting the
obfuscation pipeline.

Security Relevance:
PCO enables trustless verification. A third party can verify that the obfuscated
code is semantically equivalent to the original WITHOUT running the obfuscator,
and WITHOUT trusting the obfuscator binary — only the proof and the verifier
need to be trusted.

Dependencies:
- scripts.certificates.certificate     (Certificate, CertificateChain)
- scripts.validation.smt_validator     (SMTValidator)
- scripts.validation.equivalence       (EquivalenceChecker)
"""
from __future__ import annotations

import base64
import json
import re
import time
from scripts.z3_optional import z3
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from scripts.certificates.certificate import Certificate, CertificateChain, emit_certificate  # noqa: F401 (this line binds a name used by an embedded template)
from scripts.validation.smt_validator import SMTValidator  # noqa: F401 (this line binds a name used by an embedded template)
from scripts.validation.equivalence import EquivalenceChecker


@dataclass
class ProofCertificate:
    """
    ProofCertificate

    What is proven:
    A single transformation is semantics-preserving (or not). The proof
    contains the Z3 solver result, input names, and optional counterexample.

    Why:
    Bundles the proof in a self-describing format that can be serialized
    alongside the binary for independent verification.

    Assumptions:
    The proof_json faithfully records the solver invocation. Nothing more;
    re-running the verification may produce different results if Z3 is
    not deterministic or the solver version differs.

    Limitations:
    - The proof is only as strong as the Z3 encoding. If the encoding
      abstracts away relevant semantics (e.g., memory, FP), the proof
      may certify incorrect code.
    - prove_bv_identity is a trivial self-equivalence test (identity
      function). It does NOT prove any non-trivial transformation.

    Verification Path:
    1. Call prove_equivalence with expressions + formulas.
    2. Check ProofCertificate.equivalent.
    3. Re-run SMT on the proof_json data for independent confirmation.
    """
    transformation_name: str
    equivalent: bool
    solver_time_ms: float
    proof_json: Dict[str, Any] = field(default_factory=dict)
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "transformation": self.transformation_name,
            "equivalent": self.equivalent,
            "solver_time_ms": self.solver_time_ms,
            "proof": self.proof_json,
            "error": self.error,
        }

    def serialize(self) -> str:
        return json.dumps(self.to_dict(), indent=2)


class ProofCarryingObfuscator:
    """Generates Z3-based equivalence proofs for obfuscation transformations
    and serializes them as proof certificates alongside the obfuscated code."""

    def __init__(self, timeout_ms: int = 30000):
        self.timeout_ms = timeout_ms
        self.checker = EquivalenceChecker(timeout_ms=timeout_ms)
        self.certificates: List[ProofCertificate] = []

    def prove_equivalence(self, transformation_name: str,
                          original_expr: z3.ExprRef,
                          transformed_expr: z3.ExprRef,
                          inputs: List[z3.BitVecRef],
                          original_formula: Optional[z3.BoolRef] = None,
                          transformed_formula: Optional[z3.BoolRef] = None,
                          original_artifact: Optional[bytes] = None,
                          transformed_artifact: Optional[bytes] = None,
                          ) -> ProofCertificate:
        solver = z3.Solver()
        solver.set("timeout", self.timeout_ms)
        if original_formula is not None:
            solver.add(original_formula)
        if transformed_formula is not None:
            solver.add(transformed_formula)
        solver.add(original_expr != transformed_expr)
        smt2_str = solver.to_smt2()
        start = time.time()
        result = solver.check()
        elapsed = (time.time() - start) * 1000
        equivalent = (result == z3.unsat)
        proof_data: Dict[str, Any] = {
            "solver_result": str(result),
            "num_inputs": len(inputs),
            "input_names": [str(v) for v in inputs],
            "transformation": transformation_name,
            "timestamp": time.time(),
            "formulas": [smt2_str],
            # Expr-bound verification data (audit round 2): the verifier
            # rebuilds the equivalence query from THESE expressions instead
            # of trusting whatever assertions the JSON carries, so a
            # tampered `(assert false)` can no longer verify as
            # "equivalent". Legacy certificates without these fields fail
            # verification (fail closed).
            "original_expr": original_expr.sexpr(),
            "transformed_expr": transformed_expr.sexpr(),
            "input_size": int(getattr(inputs[0], "size", lambda: 0)())
            if inputs else 0,
            # LA-759: the formula constraints are part of the proof
            # query.  Persisting them lets verification reconstruct the
            # SAME query instead of the constraint-free inequality.
            "original_formula_sexpr": (
                original_formula.sexpr() if original_formula is not None else None
            ),
            "transformed_formula_sexpr": (
                transformed_formula.sexpr() if transformed_formula is not None else None
            ),
        }
        if result == z3.sat:
            model = solver.model()
            ce = {}
            for inp in inputs:
                val = model.eval(inp, model_completion=True)
                try:
                    ce[str(inp)] = val.as_long()
                except Exception:
                    ce[str(inp)] = str(val)
            proof_data["counterexample"] = ce
        if result == z3.unknown:
            reason = solver.reason_unknown()
            proof_data["reason_unknown"] = reason
        # LA-758: certificates were self-authored and unauthenticated --
        # nothing bound them to the artifacts they certify, so a swapped
        # artifact pair could carry a perfectly valid proof of something
        # else.  When artifact bytes are provided, their digests bind
        # the certificate cryptographically; verification then checks
        # the binding.  (Solver re-verification already covers the
        # expr-tamper vector; this closes the artifact-substitution
        # vector.)
        if original_artifact is not None:
            import hashlib
            proof_data["original_artifact_sha256"] = hashlib.sha256(
                original_artifact).hexdigest()
        if transformed_artifact is not None:
            import hashlib
            proof_data["transformed_artifact_sha256"] = hashlib.sha256(
                transformed_artifact).hexdigest()
        cert = ProofCertificate(
            transformation_name=transformation_name,
            equivalent=equivalent,
            solver_time_ms=elapsed,
            proof_json=proof_data,
        )
        self.certificates.append(cert)
        return cert

    def prove_bv_identity(self, name: str, bv_size: int = 64) -> ProofCertificate:
        """TEST helper: proves x == x (trivial self-identity).

        WARNING: This does NOT prove any transformation or rewrite rule. It
        is only useful for testing the proof infrastructure itself. Do not
        use this as evidence that a real transformation preserves semantics.
        """
        x = z3.BitVec("x", bv_size)
        return self.prove_equivalence(
            transformation_name=name,
            original_expr=x,
            transformed_expr=x,
            inputs=[x],
        )

    def verify_certificate(self, cert: ProofCertificate,
                           original_artifact: Optional[bytes] = None,
                           transformed_artifact: Optional[bytes] = None) -> bool:
        """Independently re-verify a certificate by re-running the solver.

        Audit round 2: the verifier is EXPR-BOUND. The stored
        ``original_expr`` / ``transformed_expr`` S-EXPRESSIONS (written by
        prove_equivalence from the actual input and output expressions) are
        re-combined into a fresh equivalence query — so an attacker editing
        the JSON to `(assert false)` verifies as NOT equivalent (the query
        becomes trivially sat on any differing input... in fact it forces a
        model where they differ, which exists, hence sat -> False).

        Fail-closed: missing expr bindings, parse errors, solver errors,
        and ``unknown`` all return False. Legacy certificates without the
        expr bindings return False.
        """
        if not cert.proof_json:
            return False
        # LA-758: artifact substitution check -- if the caller supplies
        # the artifacts being certified, their digests must match the
        # bound ones.  A certificate carrying a DIFFERENT artifact pair
        # fails closed.
        import hashlib
        if original_artifact is not None:
            bound = cert.proof_json.get("original_artifact_sha256")
            if bound is None or hashlib.sha256(original_artifact).hexdigest() != bound:
                return False
        if transformed_artifact is not None:
            bound = cert.proof_json.get("transformed_artifact_sha256")
            if bound is None or hashlib.sha256(transformed_artifact).hexdigest() != bound:
                return False
        try:
            orig_s = cert.proof_json.get("original_expr")
            trans_s = cert.proof_json.get("transformed_expr")
            names = cert.proof_json.get("input_names") or []
            size = cert.proof_json.get("input_size") or 0
            if not orig_s or not trans_s or not names or size <= 0:
                return False
            # Only real SMT symbols get declarations.  A constant input
            # (z3.BitVecVal) stringifies to a numeral, and
            # `(declare-fun 5 ...)` is a parse error -- valid constant
            # certificates used to verify as False.
            symbols = [n for n in dict.fromkeys(names)
                       if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", n)]

            # LA-759: re-verify the SAME query that generated the
            # certificate.  The pre-fix reconstructed only the bare
            # inequality, dropping the formula constraints that relate
            # inputs/locals/outputs -- valid proofs failed verification
            # and the recheck was a different query entirely.  The
            # stored formula s-expressions (written by prove_equivalence
            # from the actual solver input, not attacker-controlled
            # post-hoc JSON in a trust sense any more than the exprs)
            # are re-asserted before the inequality.
            #
            # Free symbols inside the formulas beyond the declared
            # inputs are local constraint variables; they must be
            # declared or parsing fails closed.  Symbols are extracted
            # conservatively: any identifier-shaped token that is not
            # an SMT-LIB keyword/operator and not already declared.
            orig_f = cert.proof_json.get("original_formula_sexpr")
            trans_f = cert.proof_json.get("transformed_formula_sexpr")
            smt_keywords = {
                "and", "or", "not", "=", "bvadd", "bvsub", "bvmul", "bvudiv",
                "bvsdiv", "bvurem", "bvsrem", "bvand", "bvor", "bvxor",
                "bvshl", "bvlshr", "bvashr", "bvult", "bvule", "bvugt",
                "bvuge", "bvslt", "bvsle", "bvsgt", "bvsge", "ite", "true",
                "false", "assert", "declare-fun", "BitVec", "concat",
                "extract", "zero_extend", "sign_extend", "bvnot", "bvneg",
                "distinct", "xor",
            }
            extra_symbols = set()
            for f in (orig_f, trans_f):
                if f:
                    for tok in re.findall(r"[A-Za-z_][A-Za-z0-9_:.]*", f):
                        if tok not in smt_keywords and not tok.startswith("bv") and tok not in symbols:
                            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", tok):
                                extra_symbols.add(tok)
            all_symbols = symbols + sorted(extra_symbols)
            decls = "".join(
                f"(declare-fun {n} () (_ BitVec {size}))\n" for n in all_symbols)
            query_parts = []
            if orig_f:
                query_parts.append(f"(assert {orig_f})\n")
            if trans_f:
                query_parts.append(f"(assert {trans_f})\n")
            query_parts.append(f"(assert (not (= {orig_s} {trans_s})))\n")
            query = "".join(query_parts)
            solver = z3.Solver()
            solver.set("timeout", self.timeout_ms)
            for assertion in z3.parse_smt2_string(decls + query):
                solver.add(assertion)
            recheck = solver.check()
            if recheck == z3.unsat:
                return True
            return False
        except Exception:
            return False

    def get_all_certificates(self) -> List[ProofCertificate]:
        return list(self.certificates)

    def serialize_all(self) -> str:
        return json.dumps(
            [c.to_dict() for c in self.certificates],
            indent=2,
        )

    def prove_ir_transformations(self, ir_function: str,
                                  transformations: List[str]) -> CertificateChain:
        """For each transformation, bind proof to the IR function content
        by encoding the IR as a Z3 constant and proving self-equivalence
        (input == output for identity)."""
        certs = []
        import hashlib
        ir_hash = hashlib.sha256(ir_function.encode()).hexdigest()
        ir_const = z3.BitVecVal(int(ir_hash[:16], 16), 64)
        for t_name in transformations:
            cert = self.prove_equivalence(t_name, ir_const, ir_const, [ir_const])
            json_str = json.dumps(cert.to_dict())
            proof_json = json.loads(json_str)
            proof_json["ir_hash"] = ir_hash
            proof_json["ir_length"] = len(ir_function)
            # The constant self-identity query above is only an infrastructure
            # smoke test.  It does not model the named transformation and is
            # therefore not evidence that the transformation preserves
            # semantics.  Keep the artifact useful for hash-chain integrity,
            # but fail closed instead of stamping it as a validated proof.
            proof_json["equivalent"] = False
            proof_json["error"] = (
                "identity self-proof does not establish the named transformation"
            )
            c = emit_certificate(
                pass_name=t_name,
                input_text=ir_function,
                output_text=ir_function,
                equivalence_proof=proof_json,
                duration_ms=cert.solver_time_ms,
                validated=False,
            )
            certs.append(c)

        chain = CertificateChain(certificates=certs)
        chain.validate_chain()
        return chain

    @staticmethod
    def _embed_proof_elf(path: str, binary: bytes, proof_bytes: bytes) -> str:
        """Embed proof bytes as a real ``.proof`` ELF section.

        Technique (objcopy-style): append the section content at EOF,
        extend the section-string-table, then write a relocated copy of
        the section header table (with the new entry) after it and point
        the ELF header at the copy.  The original table is left in place
        but unreferenced; loaders read sections exclusively through
        e_shoff, so the binary remains well-formed.
        """
        import struct
        if binary[:4] != b"\x7fELF":
            raise ValueError("not an ELF binary")
        ei_class = binary[4]  # 1=32-bit, 2=64-bit
        ei_data = binary[5]   # 1=LE, 2=BE
        if ei_class != 2 or ei_data != 1:
            raise ValueError("only 64-bit little-endian ELF supported")
        endian = "<"
        (e_type, e_machine, e_version, e_entry, e_phoff, e_shoff, e_flags,
         e_ehsize, e_phentsize, e_phnum, e_shentsize, e_shnum,
         e_shstrndx) = struct.unpack_from(endian + "HHIQQQIHHHHHH", binary, 16)
        if e_shoff == 0 or e_shnum == 0:
            raise ValueError("stripped binary has no section header table")
        if e_shstrndx >= e_shnum:
            raise ValueError("invalid section-string-table index")

        # read existing section headers
        shdrs = []
        for i in range(e_shnum):
            off = e_shoff + i * e_shentsize
            vals = struct.unpack_from(endian + "IIQQQQIIQQ", binary, off)
            shdrs.append(list(vals))
        # shstrtab content
        strh = shdrs[e_shstrndx]
        strtab_off, strtab_size = strh[4], strh[5]
        strtab = binary[strtab_off:strtab_off + strtab_size]

        # new section content at EOF (aligned to 8)
        out = bytearray(binary)
        while len(out) % 8:
            out += b"\x00"
        proof_off = len(out)
        out += proof_bytes

        # extend shstrtab with ".proof\0"
        name_off = len(strtab)
        new_strtab = strtab + b".proof\x00"
        # append the extended shstrtab content as new data and retarget
        while len(out) % 8:
            out += b"\x00"
        new_strtab_off = len(out)
        out += new_strtab
        # update the shstrtab header to the relocated copy
        strh[4] = new_strtab_off
        strh[5] = len(new_strtab)
        # NOTE: the shstrtab section now covers the relocated copy; the
        # original bytes stay as inert slack.

        # build the .proof section header entry
        proof_shdr = [
            name_off,      # sh_name
            1,             # sh_type = SHT_PROGBITS
            0,             # sh_flags = none (not allocated)
            0,             # sh_addr
            proof_off,     # sh_offset
            len(proof_bytes),  # sh_size
            0,             # sh_link
            0,             # sh_info
            8,             # sh_addralign
            0,             # sh_entsize
        ]
        shdrs.append(proof_shdr)

        # write the relocated section header table (aligned)
        while len(out) % 8:
            out += b"\x00"
        new_shoff = len(out)
        for sh in shdrs:
            out += struct.pack(endian + "IIQQQQIIQQ", *sh)

        # update the ELF header: e_shoff, e_shnum
        # ELF64 absolute offsets: e_shoff=40, e_shnum=60 (62 is e_shstrndx!)
        struct.pack_into(endian + "Q", out, 40, new_shoff)
        struct.pack_into(endian + "H", out, 60, len(shdrs))
        with open(path, "wb") as f:
            f.write(bytes(out))
        return ".proof"

    def embed_proof_section(self, binary_path: str,
                             chain: CertificateChain) -> str:
        """Embed the proof chain into a binary.

        LA-760: the pre-fix appended `# __NIXON_PROOF_BEGIN__...` text to
        arbitrary binaries -- not a section at all, invalidating signed
        and structured formats while claiming otherwise.  Now: ELF
        binaries receive a genuine ``.proof`` section (SHT_PROGBITS) via
        objcopy-style section-table relocation; text artifacts receive
        a comment trailer honestly labeled as such; PE/Mach-O and other
        structured formats refuse rather than corrupt.
        """
        import hashlib
        with open(binary_path, "rb") as f:
            binary_content = f.read()
        binary_hash = hashlib.sha256(binary_content).hexdigest()
        # LA-761: this hash covers the binary BEFORE the proof payload is
        # embedded.  It cannot authenticate the final artifact consumers
        # receive -- the embedding itself mutates the binary, and nothing
        # inside an artifact can authenticate the whole of itself.
        # Honest semantics: it is PROVENANCE evidence (which binary the
        # proofs were generated for), detectable pre-embed substitution
        # only.  Post-append/cross-artifact substitution requires
        # external final-artifact hashing; declared machine-readably so
        # consumers cannot misread the guarantee.
        hash_semantics = {
            "binary_hash_semantics": "pre_embed_provenance_only",
            "binary_hash_covers": "binary_before_proof_embedding",
            "final_artifact_authentication": False,
            "post_append_substitution_detection": "requires_external_final_artifact_hash",
        }
        chain_data = json.loads(chain.to_json())
        if isinstance(chain_data, list):
            for c in chain_data:
                c["binary_hash"] = binary_hash
                c.update(hash_semantics)
            sig_payload = {"certificates": chain_data}
        elif isinstance(chain_data, dict):
            chain_data["binary_hash"] = binary_hash
            chain_data.update(hash_semantics)
            sig_payload = chain_data
        else:
            sig_payload = None
        # LA-1018/1019: sign the proof payload when a private key is
        # configured -- without a signature every hash and binding in the
        # section is attacker-rewritable self-attestation.  The verifier's
        # configured public key is the trust anchor.
        if sig_payload is not None:
            try:
                from scripts.artifact_sign import sign_proof_payload
                sig = sign_proof_payload(sig_payload)
            except Exception:
                sig = None
            if sig and isinstance(chain_data, dict):
                chain_data["proof_signature"] = sig
            elif sig and isinstance(chain_data, list):
                chain_data = {"certificates": chain_data,
                              "proof_signature": sig}
        proof_bytes = json.dumps(chain_data).encode("utf-8")

        is_elf = binary_content[:4] == b"\x7fELF"
        is_pe = binary_content[:2] == b"MZ"
        is_macho = binary_content[:4] in (
            b"\xfe\xed\xfa\xce", b"\xce\xfa\xed\xfe",
            b"\xfe\xed\xfa\xcf", b"\xcf\xfa\xed\xfe",
            b"\xca\xfe\xba\xbe")
        if is_elf:
            return self._embed_proof_elf(binary_path, binary_content, proof_bytes)
        if is_pe or is_macho:
            raise ValueError(
                "LA-760: embedding into PE/Mach-O binaries is unsupported: "
                "raw appending corrupts structured/signed formats. "
                "Only ELF (.proof section) and text artifacts (comment "
                "trailer) are supported.")
        # text/script artifact: comment trailer, honestly named
        proof_b64 = base64.b64encode(proof_bytes).decode("ascii")
        payload = (f"\n# __NIXON_PROOF_TRAILER__:{proof_b64}"
                   f":__NIXON_PROOF_TRAILER_END__\n")
        with open(binary_path, "ab") as f:
            f.write(payload.encode("ascii"))
        return payload

    def get_summary(self) -> dict:
        total = len(self.certificates)
        passed = sum(1 for c in self.certificates if c.equivalent)
        failed = total - passed
        return {
            "total": total,
            "passed": passed,
            "failed": failed,
            "avg_solver_time_ms": (
                sum(c.solver_time_ms for c in self.certificates) / max(total, 1)
            ),
        }
