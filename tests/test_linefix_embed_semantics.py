"""LA-761 regression pins: honest pre-embed hash semantics."""
import base64
import json
import os
import re
import sys

sys.path.insert(0, ".")
from scripts.proofs.proof_carrying import ProofCarryingObfuscator


def _embedded_payload(tmp_path):
    pco = ProofCarryingObfuscator()
    chain = pco.prove_ir_transformations("func @f\n%x = %a + 1\nret %x", ["test"])
    path = os.path.join(str(tmp_path), "artifact.py")
    with open(path, "w") as f:
        f.write("print(1)\n")
    pco.embed_proof_section(path, chain)
    content = open(path).read()
    m = re.search(r"__NIXON_PROOF_TRAILER__:([A-Za-z0-9+/=]+):__NIXON_PROOF_TRAILER_END__", content)
    return json.loads(base64.b64decode(m.group(1))), content


def test_la761_semantics_machine_readable(tmp_path):
    payload, _ = _embedded_payload(tmp_path)
    s = json.dumps(payload)
    assert "pre_embed_provenance_only" in s
    assert "\"final_artifact_authentication\": false" in s


def test_la761_backward_compatible_hash_present(tmp_path):
    payload, _ = _embedded_payload(tmp_path)
    assert "binary_hash" in json.dumps(payload)


def test_la761_artifact_content_intact(tmp_path):
    _, content = _embedded_payload(tmp_path)
    assert content.startswith("print(1)")


def test_la761_semantics_in_source():
    src = open("scripts/proofs/proof_carrying.py").read()
    assert "pre_embed_provenance_only" in src
    assert "final_artifact_authentication" in src
