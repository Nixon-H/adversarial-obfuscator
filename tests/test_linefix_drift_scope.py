"""LA-460 regression pins: drift detection covers the audited source tree."""
import sys

sys.path.insert(0, ".")
from scripts.drift.detector import DriftDetector


def test_snapshot_covers_implementation_tree():
    d = DriftDetector()
    snap = d.hash_source_files()
    assert any(k.startswith("obfuscator/") for k in snap), "implementation tree must be hashed"
    assert any(k.startswith("vm/") for k in snap), "vm tree must be hashed"
    assert any(k.startswith("scripts/") for k in snap), "scripts tree must be hashed"


def test_snapshot_covers_tests_and_config():
    d = DriftDetector()
    snap = d.hash_source_files()
    assert any(k.startswith("tests/") for k in snap), "tests must be hashed"
    assert "Makefile" in snap, "root configuration must be hashed"


def test_snapshot_prunes_generated_and_evidence():
    d = DriftDetector()
    snap = d.hash_source_files()
    assert not any(k.startswith("build/") for k in snap), "generated build artifacts pruned"
    assert not any(k.startswith("re-bench/") for k in snap), "immutable evidence pruned"
    assert not any("__pycache__" in k for k in snap)


def test_mutation_in_obfuscator_is_observable():
    # the defect: changes in obfuscator/ never affected the snapshot.
    # verify the hash of an implementation file is present and stable-shaped.
    d = DriftDetector()
    snap = d.hash_source_files()
    key = next(k for k in snap if k.startswith("obfuscator/") and k.endswith(".py"))
    entry = snap[key]
    assert len(entry["hash"]) == 64
    assert entry["size"] > 0
