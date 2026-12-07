"""
verification_bundle/collector.py — Artefact collection for verification bundles (F177)

Purpose:
    Walks the repository and build directory to discover and hash all artefacts
    eligible for inclusion in a verification bundle: source files, benchmarks,
    trace files, proof certificates, and attack results.

Architectural Role:
    Discovery layer. Consumed by VerificationBundler to populate the bundle
    with a complete, hashed snapshot of all relevant build outputs.

Security Relevance:
    Systematic artefact collection ensures no relevant build output is missed.
    Every collected file is SHA-256 hashed for integrity verification.
"""

from __future__ import annotations

import glob
import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
from typing import Any

from .hasher import build_manifest_entry

# File extensions and glob patterns for artefact discovery.
SOURCE_EXTS = {".py", ".c", ".h", ".rs", ".toml", ".json", ".yaml", ".yml", ".cfg", ".ir", ".ll", ".s", ".S"}

# LA-1011: collection policy for an external-auditor artifact.  The pre-fix
# bundled every matching file under broad source trees with no size limit,
# no exclusion policy, and no sensitivity classification -- bundles became
# enormous and over-inclusive (corpus fixtures, generated artifacts, large
# data JSON).  These bounds are deliberately generous for evidence while
# excluding bulk data; everything excluded is counted and surfaced.
MAX_FILE_BYTES = 2 * 1024 * 1024          # single-file ceiling
MAX_TOTAL_BYTES = 200 * 1024 * 1024       # whole-bundle ceiling
EXCLUDED_DIR_COMPONENTS = frozenset({
    "corpus", "__pycache__", ".git", "node_modules", "generated",
    "fixtures", "venv", ".venv", "dist", "build_cache",
})
BENCHMARK_GLOBS = {"benchmark_report.json", "benchmark_results.json", "benchmark/*.json", "benchmarks/*.json"}
TRACE_GLOBS = {"trace*.json", "traces/*.json", "*.prof", "pipeline*.prof"}
PROOF_GLOBS = {"proofs/**/*.json", "certificates/**/*.json", "ledger*.json", "evidence_ledger.json"}
ATTACK_GLOBS = {"redteam/**/*.json", "attacks/**/*.json", "adversarial_bench_report.json"}


def sensitivity_classification(fpath: str, category: str) -> str:
    """Coarse sensitivity label for external-auditor bundle entries.

    LA-1011: size and directory exclusions bound bulk collection, but an
    external-auditor artifact also needs machine-readable sensitivity
    classification.  The label is deliberately conservative and does not
    claim content secrecy proof: credential-shaped filenames are restricted,
    repository source is public implementation context, and other build
    products are operational evidence requiring recipient-appropriate handling.
    """
    name = os.path.basename(fpath).lower()
    credential_names = {
        "runtime.licence", "nx_seal_shard.hex", "nx_table_shard.hex",
        "honey.secret.hex", "provenance.private.hex",
    }
    credential_exts = {".key", ".pem", ".licence", ".license", ".secret"}
    if (name in credential_names or os.path.splitext(name)[1] in credential_exts
            or "credential" in name or "private_key" in name):
        return "restricted-credential-shaped"
    if category == "source":
        return "public-source"
    return "operational-evidence"


class ArtifactCollector:
    """Discovers and hashes build artefacts for verification bundle inclusion.

    Collects source references, benchmark reports, execution traces, proof
    certificates, and attack results from the build directory and repository.
    """

    def __init__(self, build_dir: str, payload_path: str | None = None):
        self._used_arcnames: dict = {}
        self._arcname_owner: dict = {}
        self._collision_count = 0
        self._excluded_files: list = []
        self._excluded_bytes = 0
        self.build_dir = build_dir
        self.payload_path = payload_path
        self._entries: list[dict] = []
        self._source_refs: list[dict] = []
        self._benchmarks: list[dict] = []
        self._traces: list[dict] = []
        self._proof_artifacts: list[dict] = []
        self._attack_artifacts: list[dict] = []

    def collect_all(self) -> dict[str, Any]:
        """Run all collectors and return a snapshot summary dict with categorized entries."""
        self._entries = []
        self._source_refs = []
        self._benchmarks = []
        self._traces = []
        self._proof_artifacts = []
        self._attack_artifacts = []
        self._collect_source_references()
        self._collect_benchmarks()
        self._collect_traces()
        self._collect_proofs()
        self._collect_attacks()
        return self.summary()

    def _walk_and_match(self, patterns: set[str]) -> list[str]:
        """Return files below build_dir matching any relative glob pattern."""
        matched = set()
        for pat in patterns:
            for rel in glob.glob(pat, root_dir=self.build_dir, recursive=True):
                fpath = os.path.normpath(os.path.join(self.build_dir, rel))
                if os.path.isfile(fpath) and self._admit_file(fpath):
                    matched.add(fpath)
        return sorted(matched)

    def _unique_arcname(self, category: str, fpath: str) -> str:
        """LA-1010: collision-proof archive naming.

        The pre-fix scheme `category/<basename>` collided for same-named
        files in different directories -- entries overwrote each other in
        the tar stream and collapsed in the manifest while file_count still
        counted the duplicates.  Names are now tracked per category; on a
        collision the entry gains a deterministic suffix derived from its
        full source path (stable across runs for the same input tree), and
        the collision count is surfaced honestly in the summary.
        """
        import hashlib
        base = "%s/%s" % (category, os.path.basename(fpath))
        used = self._used_arcnames.setdefault(category, set())
        if base not in used and base not in self._arcname_owner:
            used.add(base)
            self._arcname_owner[base] = fpath
            return base
        # collision: deterministic path-derived suffix
        digest = hashlib.sha256(os.path.normpath(fpath).encode("utf-8")).hexdigest()[:10]
        stem, ext = os.path.splitext(os.path.basename(fpath))
        out = "%s/%s__%s%s" % (category, stem, digest, ext)
        while out in self._arcname_owner and self._arcname_owner[out] != fpath:
            digest = hashlib.sha256((fpath + digest).encode("utf-8")).hexdigest()[:10]
            out = "%s/%s__%s%s" % (category, stem, digest, ext)
        self._arcname_owner[out] = fpath
        used.add(out)
        self._collision_count += 1
        return out

    def _admit_file(self, fpath: str) -> bool:
        """LA-1011: size/exclusion policy gate.  Exclusions are counted and
        surfaced in the summary rather than silently dropped."""
        norm = os.path.normpath(fpath)
        components = set(norm.split(os.sep))
        if components & EXCLUDED_DIR_COMPONENTS:
            self._excluded_files.append({"path": fpath, "reason": "excluded_directory"})
            return False
        try:
            size = os.path.getsize(fpath)
        except OSError:
            self._excluded_files.append({"path": fpath, "reason": "unreadable"})
            return False
        if size > MAX_FILE_BYTES:
            self._excluded_files.append({"path": fpath, "reason": "file_too_large",
                                         "size": size, "ceiling": MAX_FILE_BYTES})
            self._excluded_bytes += size
            return False
        current_total = sum(e.get("size_bytes", 0) for e in self._entries)
        if current_total + size > MAX_TOTAL_BYTES:
            self._excluded_files.append({"path": fpath, "reason": "bundle_ceiling",
                                         "size": size, "ceiling": MAX_TOTAL_BYTES})
            self._excluded_bytes += size
            return False
        return True

    def _collect_source_references(self) -> None:
        """Walk known source directories (scripts, obfuscator, irgen, etc.) and collect matching source files."""
        root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        src_dirs = []
        for candidate in ["scripts", "obfuscator", "irgen", "llvmgen", "vm", "relay", "native", "runtime", "config"]:
            p = os.path.join(root, candidate)
            if os.path.isdir(p):
                src_dirs.append(p)
        seen = set()
        for sd in src_dirs:
            for root_dir, _dirs, files in os.walk(sd):
                for fn in files:
                    ext = os.path.splitext(fn)[1]
                    if ext in SOURCE_EXTS:
                        fpath = os.path.join(root_dir, fn)
                        if fpath not in seen and self._admit_file(fpath):
                            seen.add(fpath)
                            rel = os.path.relpath(fpath, root)
                            entry = build_manifest_entry(fpath, f"sources/{rel}")
                            entry["archive_rel"] = f"sources/{rel}"
                            entry["category"] = "source"
                            entry["sensitivity"] = sensitivity_classification(fpath, "source")
                            self._source_refs.append(entry)
                            self._entries.append(entry)
        if self.payload_path and os.path.isfile(self.payload_path):
            entry = build_manifest_entry(self.payload_path, f"sources/{os.path.basename(self.payload_path)}")
            entry["archive_rel"] = f"sources/{os.path.basename(self.payload_path)}"
            entry["category"] = "source"
            entry["sensitivity"] = sensitivity_classification(self.payload_path, "source")
            self._source_refs.append(entry)
            self._entries.append(entry)

    def _collect_benchmarks(self) -> None:
        """Collect benchmark report files matching BENCHMARK_GLOBS patterns."""
        for fpath in self._walk_and_match(BENCHMARK_GLOBS):
            arcname = self._unique_arcname("benchmarks", fpath)
            entry = build_manifest_entry(fpath, arcname)
            entry["archive_rel"] = arcname
            entry["category"] = "benchmark"
            entry["sensitivity"] = sensitivity_classification(fpath, "benchmark")
            self._benchmarks.append(entry)
            self._entries.append(entry)

    def _collect_traces(self) -> None:
        """Collect trace/profile files matching TRACE_GLOBS patterns."""
        for fpath in self._walk_and_match(TRACE_GLOBS):
            arcname = self._unique_arcname("traces", fpath)
            entry = build_manifest_entry(fpath, arcname)
            entry["archive_rel"] = arcname
            entry["category"] = "trace"
            entry["sensitivity"] = sensitivity_classification(fpath, "trace")
            self._traces.append(entry)
            self._entries.append(entry)

    def _collect_proofs(self) -> None:
        """Collect proof and certificate files matching PROOF_GLOBS patterns."""
        for fpath in self._walk_and_match(PROOF_GLOBS):
            arcname = self._unique_arcname("proofs", fpath)
            entry = build_manifest_entry(fpath, arcname)
            entry["archive_rel"] = arcname
            entry["category"] = "proof"
            entry["sensitivity"] = sensitivity_classification(fpath, "proof")
            self._proof_artifacts.append(entry)
            self._entries.append(entry)

    def _collect_attacks(self) -> None:
        """Collect attack/red-team result files matching ATTACK_GLOBS patterns."""
        for fpath in self._walk_and_match(ATTACK_GLOBS):
            arcname = self._unique_arcname("attacks", fpath)
            entry = build_manifest_entry(fpath, arcname)
            entry["archive_rel"] = arcname
            entry["category"] = "attack"
            entry["sensitivity"] = sensitivity_classification(fpath, "attack")
            self._attack_artifacts.append(entry)
            self._entries.append(entry)

    def summary(self) -> dict[str, Any]:
        """Return a complete summary dict with all collected entries and per-category counts."""
        return {
            "total_entries": len(self._entries),
            "archive_name_collisions": self._collision_count,
            "excluded_files_count": len(self._excluded_files),
            "excluded_bytes": self._excluded_bytes,
            "exclusion_policy": {
                "max_file_bytes": MAX_FILE_BYTES,
                "max_total_bytes": MAX_TOTAL_BYTES,
                "excluded_dir_components": sorted(EXCLUDED_DIR_COMPONENTS),
            },
            "excluded_files": list(self._excluded_files),
            "sensitivity_counts": {
                label: sum(1 for entry in self._entries if entry.get("sensitivity") == label)
                for label in sorted({entry.get("sensitivity", "unclassified") for entry in self._entries})
            },
            "source_references": len(self._source_refs),
            "benchmarks": len(self._benchmarks),
            "traces": len(self._traces),
            "proof_artifacts": len(self._proof_artifacts),
            "attack_artifacts": len(self._attack_artifacts),
            # LA-1588: evidence-bearing entries are the build-produced
            # artifacts ONLY. The repository source inventory is context
            # (what code produced the artifact), never evidence that a
            # build happened or was verified -- an empty build directory
            # otherwise yields an apparently complete bundle. Consumers
            # deciding whether build verification occurred must read this
            # count, never total_entries.
            "build_evidence_entries": (
                len(self._benchmarks) + len(self._traces)
                + len(self._proof_artifacts) + len(self._attack_artifacts)),
            "entries": self._entries,
            "source_refs": self._source_refs,
            "benchmarks_list": self._benchmarks,
            "traces_list": self._traces,
            "proofs_list": self._proof_artifacts,
            "attacks_list": self._attack_artifacts,
        }

    def entries_for_bundle(self) -> list[tuple[str, str]]:
        """Return list of (local_path, sha256) tuples for all collected entries."""
        return [(e["local_path"], e["sha256"]) for e in self._entries]
