"""
verification_bundle/bundler.py — Verification bundle creation and verification (F177)

Purpose:
    Creates a tar.gz bundle containing all verification artefacts (source,
    benchmarks, traces, proofs, attack results) along with a SHA-256 manifest.
    Supports bundle verification by re-extracting and re-hashing.

Architectural Role:
    Orchestration layer. Coordinates the ArtifactCollector and ManifestBuilder
    to produce a self-verifying bundle archive.

Security Relevance:
    The bundle provides a tamper-evident snapshot that can be independently
    verified, enabling supply-chain integrity and external audit.
"""

from __future__ import annotations

import io
import json
import os
import tarfile
import tempfile
import time
from typing import Any

from .collector import ArtifactCollector
from .hasher import file_sha256

# The bundle is extracted through the shared confinement check: a
# member must not be able to write outside the extraction directory.
from obfuscator.core.archive_safety import extract_tar_confined
from .manifest import ManifestBuilder


class VerificationBundler:
    """Creates and verifies tamper-evident verification bundles.

    Collects build artefacts, builds a SHA-256 manifest, packages everything
    into a tar.gz archive, and provides verification against the manifest.
    """
    def __init__(self, build_dir: str, output_dir: str, payload_path: str | None = None):
        self.build_dir = build_dir
        self.output_dir = output_dir
        self.payload_path = payload_path
        self.collector = ArtifactCollector(build_dir, payload_path)
        self.manifest_builder = ManifestBuilder()
        self._bundle_path: str | None = None
        self._manifest_data: dict[str, Any] | None = None

    def build_bundle(self) -> dict[str, Any]:
        """Collect artefacts, build manifest, create tar.gz bundle, and write summary JSON.

        Returns the manifest data dict including the bundle SHA-256.
        """
        collection = self.collector.collect_all()
        # Each bundle manifest is scoped to one collection run.
        self.manifest_builder = ManifestBuilder()
        os.makedirs(self.output_dir, exist_ok=True)
        bundle_name = f"verification_bundle_{int(time.time())}.tar.gz"
        bundle_path = os.path.join(self.output_dir, bundle_name)
        self._bundle_path = bundle_path

        # LA-1012/1013 root fix, phase 1: read every file's bytes ONCE, up
        # front.  The manifest below certifies THE ARCHIVED BYTES (hashed
        # from this single read), so the bundle is internally consistent by
        # construction -- verification of an intact bundle cannot fail
        # because the file changed under tar.add.  Drift versus the
        # collection-time hash is measured and surfaced as a build-integrity
        # warning; vanished files are counted, never silently skipped.
        import hashlib as _hl
        file_bytes: dict = {}
        missing_files = []
        drifted_files = []
        for entry in collection["entries"]:
            local_path = entry.get("local_path", "")
            archive_path = entry.get("archive_rel", os.path.basename(local_path))
            if not archive_path:
                continue
            try:
                with open(local_path, "rb") as fh:
                    data = fh.read()
            except OSError:
                missing_files.append(local_path)
                continue
            file_bytes[archive_path] = data
            archived_digest = _hl.sha256(data).hexdigest()
            if archived_digest != entry.get("sha256"):
                drifted_files.append({
                    "path": local_path,
                    "collection_sha256": entry.get("sha256"),
                    "archived_sha256": archived_digest,
                })
            self.manifest_builder.add_entry(
                archive_path=archive_path,
                sha256_digest=archived_digest,
                size_bytes=len(data),
                category=entry.get("category", "generic"),
            )

        self._manifest_data = self.manifest_builder.build()
        self._manifest_data["missing_at_archive_time"] = missing_files
        self._manifest_data["drifted_at_archive_time"] = drifted_files
        self._manifest_data["archived_file_count"] = len(file_bytes)
        self._manifest_data["archive_byte_consistency"] = (
            "manifest hashes certify the exact archived bytes (single "
            "in-memory read per file); drift versus collection-time hashes "
            "and missing files are measured above, never silent")
        manifest_bytes = json.dumps(self._manifest_data, indent=2).encode()

        # LA-1012/1013 root fix: byte-consistent archiving.  The pre-fix
        # hashed files at collection time and then re-read them with
        # tar.add(path) -- a concurrent modification in between produced an
        # archive whose bytes did not match its manifest, and files that
        # disappeared were silently skipped.  Now each file's bytes are
        # read ONCE at archive time, those exact bytes are what the tar
        # receives (addfile, not add), and the archived bytes are re-hashed
        # and compared against the collection-time hash: any drift or
        # disappearance is counted and surfaced in the manifest rather
        # than silently producing corrupt or incomplete evidence.
        archived_count = 0
        with tarfile.open(bundle_path, "w:gz") as tar:
            for archive_path, data in file_bytes.items():
                info = tarfile.TarInfo(name=archive_path)
                info.size = len(data)
                tar.addfile(info, fileobj=io.BytesIO(data))
                archived_count += 1
            info = tarfile.TarInfo(name="manifest.json")
            info.size = len(manifest_bytes)
            tar.addfile(info, fileobj=io.BytesIO(manifest_bytes))
        if not (archived_count == len(file_bytes)):
            raise RuntimeError("assertion failed")
        manifest_path = os.path.join(self.output_dir, "manifest.json")
        with open(manifest_path, "wb") as f:
            f.write(manifest_bytes)
        self._manifest_data["bundle_path"] = bundle_path
        self._manifest_data["bundle_sha256"] = file_sha256(bundle_path)
        self._manifest_data["total_files"] = collection["total_entries"]
        # LA-1588: evidence sufficiency is a separate question from
        # structural integrity. Source inventory is context, not evidence
        # that a build was verified -- surface the evidence-bearing count
        # so consumers never read total_files as build evidence.
        self._manifest_data["build_evidence_entries"] = collection.get(
            "build_evidence_entries", 0)
        # LA-1009: genuine authentication, not just hashing.  SHA-256
        # alone is tamper-evident only against accidental corruption --
        # an adversary re-hashes after modification.  Sign with the
        # project's established machinery; when no key is configured the
        # bundle is HONESTLY labeled unsigned rather than inheriting the
        # 'signed bundle' documentation claim.
        try:
            from scripts.artifact_sign import sign_artifact_auto
            sig = sign_artifact_auto(bundle_path)
        except Exception:
            sig = None
        if sig:
            self._manifest_data["bundle_signature"] = sig
            self._manifest_data["authentication"] = sig.get("algo", "unknown")
        else:
            self._manifest_data["authentication"] = (
                "UNSIGNED: no signing key configured -- hash-only, "
                "not tamper-evident against adversarial modification")
        summary_path = os.path.join(self.output_dir, "bundle_summary.json")
        with open(summary_path, "w") as f:
            json.dump(self._manifest_data, f, indent=2)
        return self._manifest_data

    def verify_bundle(self, bundle_path: str | None = None) -> tuple[bool, list[str]]:
        """Verify a bundle's integrity by extracting and checking all hashes against the manifest.

        Returns (True, []) on success or (False, [error messages]) on failure.
        """
        path = bundle_path or self._bundle_path
        if not path or not os.path.isfile(path):
            return False, ["Bundle file not found"]
        try:
            with tempfile.TemporaryDirectory() as tmpdir:
                extract_tar_confined(path, tmpdir, mode="r:gz")
                manifest_path = os.path.join(tmpdir, "manifest.json")
                if not os.path.isfile(manifest_path):
                    return False, ["manifest.json not found in bundle"]
                with open(manifest_path) as f:
                    manifest_data = json.load(f)
                return ManifestBuilder.verify(tmpdir, manifest_data)
        except Exception as e:
            return False, [f"Bundle verification failed: {e}"]

    @property
    def bundle_path(self) -> str | None:
        return self._bundle_path

    @property
    def manifest_data(self) -> dict[str, Any] | None:
        return self._manifest_data
