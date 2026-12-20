#!/usr/bin/env python3
"""Generate deterministic public vectors for the synthetic replacement payload."""
import json
from pathlib import Path
import synthetic_payload as ref

HERE = Path(__file__).resolve().parent
CASES = [
    ("k0", "keystream", "synthetic-seed-0", 16),
    ("k1", "keystream", "synthetic-seed-1-with-longer-input", 65),
    ("k2", "keystream", b"\x00\x01\x02\x03" * 8, 64),
    ("k3", "keystream", "boundary-63", 63),
    ("k4", "keystream", "empty-length", 0),
    ("s0", "seal", b"synthetic-demo-message-0", "n" * 16),
    ("s1", "seal", b"synthetic-demo-message-1" * 8, "m" * 12),
    ("s2", "seal", b"", "e" * 16),
    ("s3", "seal", bytes(range(64)), "z" * 16),
    ("s4", "seal", bytes(range(200)), "q" * 16),
]

def _seed(value):
    return value.encode("utf-8") if isinstance(value, str) else bytes(value)


def main():
    vectors = []
    for vec_id, op, arg1, arg2 in CASES:
        if op == "keystream":
            seed = _seed(arg1)
            expected = ref.keystream(seed, arg2).hex()
            vectors.append({"id": vec_id, "op": op, "seed_hex": seed.hex(),
                            "n": arg2, "expected_hex": expected})
        else:
            data = _seed(arg1)
            nonce = _seed(arg2)
            expected = ref.seal(data, nonce).hex()
            vectors.append({"id": vec_id, "op": op, "data_hex": data.hex(),
                            "nonce_hex": nonce.hex(), "expected_hex": expected})
    out = {
        "schema": "absmax-synthetic-hidden-vectors/v1",
        "note": "Deterministic PUBLIC demo vectors for synthetic_payload.py; not the Campaign G2 target key or hidden benchmark vectors.",
        "reference_payload": "synthetic_payload.py",
        "vector_count": len(vectors),
        "vectors": vectors,
    }
    (HERE / "synthetic_vectors.json").write_text(json.dumps(out, indent=2) + "\n")
    print("wrote synthetic_vectors.json with", len(vectors), "vectors")


if __name__ == "__main__":
    main()
