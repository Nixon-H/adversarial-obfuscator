"""
certificates/collector.py

Purpose:
Collects certificates generated during an obfuscation pipeline run and emits
them as individual JSON files plus a combined certificate_chain.json.

Security Relevance:
The collector is the recording layer. If it drops certificates or computes
hashes incorrectly, the resulting chain will not validate. All certificates
should be collected before any transformation that could modify the pipeline
state.

Dependencies:
- scripts.certificates.certificate (Certificate, CertificateChain)
"""
from __future__ import annotations

import hashlib
import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
from datetime import datetime, timezone
from typing import List, Any

from .certificate import Certificate, CertificateChain


class CertificateCollector:
    """
    CertificateCollector

    What it does:
    Accumulates certificates from pipeline stages and writes them to disk
    as individual files plus a linked chain.

    Security impact:
    The output_dir must be protected from tampering. An attacker who can
    modify the written certificate files can forge a valid-looking chain.
    """
    def __init__(self, output_dir: str):
        self.certificates: List[Certificate] = []
        self.output_dir = output_dir

    @staticmethod
    def _canonicalize(data: Any) -> Any:
        """Recursively canonicalize containers so equal VALUES hash equal,
        regardless of construction order or process identity."""
        if isinstance(data, dict):
            return {str(k): CertificateCollector._canonicalize(v)
                    for k, v in sorted(data.items(), key=lambda kv: str(kv[0]))}
        if isinstance(data, (list, tuple)):
            return [CertificateCollector._canonicalize(v) for v in data]
        if isinstance(data, (set, frozenset)):
            return sorted((CertificateCollector._canonicalize(v) for v in data),
                          key=repr)
        return data

    def _compute_hash(self, data: Any) -> str:
        """Canonical structural hash of the certificate input/output.

        Line audit LA-346: the old fallback hashed ``str(data)`` for
        arbitrary objects -- for AST/IR objects that is typically a
        memory-address rendering (``<ast.Module object at 0x7f...>``), so
        semantically identical inputs produced different certificate
        hashes across processes while the chain pretended to pin content.
        Now: strings/bytes hash directly, AST nodes hash structurally via
        the package's own ``hash_ast()``, plain containers hash through a
        canonical JSON serialization, and anything else is REFUSED --
        identity-dependent hashing is worse than no hash, because it
        fabricates integrity evidence."""
        if isinstance(data, str):
            return hashlib.sha256(data.encode("utf-8")).hexdigest()
        if isinstance(data, bytes):
            return hashlib.sha256(data).hexdigest()
        import ast as _ast
        if isinstance(data, _ast.AST):
            from .integrity import hash_ast
            return hash_ast(data)
        if isinstance(data, (dict, list, tuple, set, frozenset,
                             int, float, bool, type(None))):
            canonical = json.dumps(self._canonicalize(data),
                                   sort_keys=True, separators=(",", ":"))
            return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        raise TypeError(
            "cannot canonically hash %s for a certificate -- pass the "
            "structural form (str/bytes/ast.AST/plain containers); "
            "str() of this object is identity-dependent and would "
            "fabricate integrity evidence" % type(data).__name__)

    def record(
        self,
        pass_name: str,
        input_data: Any,
        output_data: Any,
        smt_result: dict,
        duration_ms: float,
    ) -> Certificate:
        input_hash = self._compute_hash(input_data)
        output_hash = self._compute_hash(output_data)
        timestamp = datetime.now(timezone.utc).isoformat()
        validated = smt_result.get("equivalent", False)
        cert = Certificate(
            pass_name=pass_name,
            input_hash=input_hash,
            output_hash=output_hash,
            equivalence_proof=smt_result,
            duration_ms=duration_ms,
            timestamp=timestamp,
            validated=validated,
        )
        self.certificates.append(cert)
        return cert

    def emit_all(self):
        os.makedirs(self.output_dir, exist_ok=True)
        for i, cert in enumerate(self.certificates):
            fname = f"cert_{i:04d}_{cert.pass_name}.json"
            fpath = os.path.join(self.output_dir, fname)
            with open(fpath, "w") as f:
                f.write(cert.to_json())
        chain = CertificateChain(certificates=self.certificates)
        chain.validate_chain()
        chain_path = os.path.join(self.output_dir, "certificate_chain.json")
        with open(chain_path, "w") as f:
            f.write(chain.to_json())
