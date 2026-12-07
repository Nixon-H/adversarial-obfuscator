"""
verification_bundle — Independent Verification Bundle (F177)

Purpose:
    Collects all build artefacts (source, benchmarks, traces, proofs, attack
    results), hashes them, and packages them into a tar.gz bundle with a
    manifest, enabling independent third-party verification.

    LA-1009 documentation correction: this package previously promised a
    "signed" bundle while implementing only in-archive hashing -- anyone
    modifying contents could recompute manifest.json.  The bundler now signs
    with scripts.artifact_sign when a key is configured and otherwise marks
    the bundle HONESTLY as unsigned (hash-only, not tamper-evident against
    adversarial modification).  "Signed" is conditional on key
    configuration, never a default property.

Architectural Role:
    Supply-chain integrity layer. The bundle serves as a tamper-evident
    snapshot that can be independently verified without access to the
    original build environment.

Security Relevance:
    Enables external auditors to verify that the built artefacts match the
    claimed protection properties, preventing build-system compromise from
    going undetected.
"""

from .collector import ArtifactCollector
from .bundler import VerificationBundler
from .manifest import ManifestBuilder
from .hasher import file_sha256, data_sha256, sha256_manifest

# Re-exported names: listed explicitly so the intent is
# unambiguous and the unused-import check does not flag them.
__all__ = [
    "ArtifactCollector",
    "ManifestBuilder",
    "VerificationBundler",
    "data_sha256",
    "file_sha256",
    "sha256_manifest",
]
