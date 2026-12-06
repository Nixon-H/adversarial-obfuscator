"""LA-320 regression pins: attestation attack-surface scan must cover the
real attestation locations, not hard-coded nonexistent directories."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

ENUM = os.path.join(os.path.dirname(__file__), "..", "scripts",
                    "attack_surface", "enumerator.py")


def test_nonexistent_dirs_gone():
    src = open(ENUM).read()
    assert 'attest_dirs = ["scripts/tee", "scripts/sgx"]' not in src


def test_real_locations_scanned():
    src = open(ENUM).read()
    assert "_find_py_files()" in src


def test_attestation_entries_nonempty_behavioral():
    from scripts.attack_surface.enumerator import AttackSurfaceEnumerator
    root = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    e = AttackSurfaceEnumerator(root)
    entries = e._enumerate_attestation_attack_surface()
    assert len(entries) > 0, "attestation surface empty -- the scan misses real logic"
    files = {en.file_path for en in entries}
    assert any("attestation.py" in f for f in files)
