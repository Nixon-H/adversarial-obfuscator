"""
artifact_loader.py -- load proof status from build artifacts.

Extracted from scripts/build.py (LA-1362): the certificate/VM/JIT directory
scanning logic previously existed inline in main() and was COPY-REIMPLEMENTED
in the test suite, so production drift (including a fabrication where one
generic certificate credited four independent passes) could not be caught.
This module is the single implementation both production and tests use.
"""

import json
import os


def load_proof_status(build_dir, log_fn=None):
    """Scan build_dir for proof artifacts and return the proofs mapping.

    Returns a dict keyed by pass name (ast_rename, ast_dead_code, ast_mba,
    cfg_flatten, vm_exec, jit_compile, rop_exec) with boolean values.
    """
    def _log(tag, msg):
        if log_fn is not None:
            log_fn(tag, msg)

    # Read actual proof results from build artifacts instead of hardcoding
    # Read actual proof results from build artifacts instead of hardcoding
    proofs = {
        "ast_rename": False,
        "ast_dead_code": False,
        "ast_mba": False,
        "cfg_flatten": False,
        "vm_exec": False,
        "jit_compile": False,
        "rop_exec": False,
    }

    # Read certificates from build/certificates/
    cert_dir = os.path.join(build_dir, "certificates")
    if os.path.isdir(cert_dir):
        for fname in sorted(os.listdir(cert_dir)):
            if fname.endswith(".json") and fname != "certificate_chain.json":
                fpath = os.path.join(cert_dir, fname)
                try:
                    with open(fpath, encoding='utf-8') as _f:
                        cert_data = json.load(_f)
                    pass_name = cert_data.get("pass_name", "")
                    validated = cert_data.get("validated", False)
                    if validated:
                        if pass_name == "obfuscation":
                            # LA-1362: credit exactly the passes the
                            # certificate recorded as covered. Legacy
                            # certificates without the field credit
                            # nothing -- absence of coverage evidence
                            # is not evidence of coverage.
                            covered = cert_data.get(
                                "equivalence_proof", {}).get(
                                "passes_covered", [])
                            for proof_key in (
                                "ast_rename", "ast_dead_code",
                                "ast_mba", "cfg_flatten",
                            ):
                                if proof_key in covered:
                                    proofs[proof_key] = True
                except Exception:
                    pass

    # Read VM correctness proof results (Item 92)
    vm_dir = os.path.join(build_dir, "proofs", "vm")
    if os.path.isdir(vm_dir):
        vm_pass = True
        for fname in sorted(os.listdir(vm_dir)):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(vm_dir, fname)) as _f:
                        data = json.load(_f)
                    if not data.get("validated", False):
                        vm_pass = False
                        break
                except Exception:
                    vm_pass = False
                    break
        proofs["vm_exec"] = vm_pass
        _log("PROOF", f"VM proofs: {vm_pass}")

    # Read JIT reassembly proof results (Item 97)
    jit_dir = os.path.join(build_dir, "proofs", "jit")
    if os.path.isdir(jit_dir):
        jit_pass = True
        for fname in sorted(os.listdir(jit_dir)):
            if fname.endswith(".json"):
                try:
                    with open(os.path.join(jit_dir, fname)) as _f:
                        data = json.load(_f)
                    if not data.get("validated", False):
                        jit_pass = False
                        break
                except Exception:
                    jit_pass = False
                    break
        proofs["jit_compile"] = jit_pass
        _log("PROOF", f"JIT proofs: {jit_pass}")
    return proofs
