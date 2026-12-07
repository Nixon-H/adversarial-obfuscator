"""Canonical serialization for preservation stage evidence hashing.

LA-719: the pre-fix hashed str(obj) of arbitrary objects -- object
representations embed memory addresses, insertion-ordered dict reprs
shift with construction order, and implementation details leak into the
hash, so identical semantics hashed differently and stage evidence was
non-reproducible.  canonical_bytes() produces a deterministic byte
serialization for the structures these stages actually hash.
"""

import ast as _ast
import dataclasses as _dc
import hashlib


def canonical_bytes(obj) -> bytes:
    """Deterministic serialization of preservation-stage artifacts."""
    if obj is None:
        return b"null"
    if isinstance(obj, bytes):
        return b"bytes:" + obj
    if isinstance(obj, str):
        return b"str:" + obj.encode("utf-8")
    if isinstance(obj, (int, float, bool)):
        return ("num:%r" % obj).encode("utf-8")
    if isinstance(obj, _ast.AST):
        return b"ast:" + _ast.dump(obj).encode("utf-8")
    if _dc.is_dataclass(obj) and not isinstance(obj, type):
        parts = []
        for f in sorted(_dc.fields(obj), key=lambda f: f.name):
            parts.append(f.name.encode() + b"=" + canonical_bytes(getattr(obj, f.name)))
        return b"dc:" + type(obj).__name__.encode() + b"(" + b",".join(parts) + b")"
    if isinstance(obj, dict):
        items = sorted(
            (canonical_bytes(k), canonical_bytes(v)) for k, v in obj.items())
        return b"dict:{" + b",".join(k + b":" + v for k, v in items) + b"}"
    if isinstance(obj, (list, tuple)):
        return b"seq:[" + b",".join(canonical_bytes(x) for x in obj) + b"]"
    if isinstance(obj, (set, frozenset)):
        return b"set:{" + b",".join(sorted(canonical_bytes(x) for x in obj)) + b"}"
    # fallback: repr is honest evidence only of itself -- tagged so
    # consumers know the serialization class
    return b"repr:" + repr(obj).encode("utf-8", errors="replace")


def canonical_hash(obj) -> str:
    return hashlib.sha256(canonical_bytes(obj)).hexdigest()
