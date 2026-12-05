"""LA-183 regression pins: the build manifest's commit attestation binds
the compiler checkout, never the caller's cwd repository."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_attestation_matches_compiler_checkout():
    import subprocess
    import obfuscator.build_manifest as bm
    commit = bm._git_commit()
    if commit is None:
        import pytest
        pytest.skip("not a git checkout")
    actual = subprocess.run(
        ["git", "-C", os.path.dirname(bm.__file__), "rev-parse", "HEAD"],
        capture_output=True, text=True).stdout.strip()
    assert commit == actual


def test_foreign_cwd_does_not_capture_attestation(tmp_path):
    import subprocess
    import obfuscator.build_manifest as bm
    if bm._git_commit() is None:
        import pytest
        pytest.skip("not a git checkout")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    subprocess.run(["git", "-C", str(tmp_path), "-c", "user.email=t@t",
                    "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "x"],
                   check=True)
    foreign = subprocess.run(["git", "-C", str(tmp_path), "rev-parse", "HEAD"],
                             capture_output=True, text=True).stdout.strip()
    cwd = os.getcwd()
    os.chdir(tmp_path)
    try:
        attested = bm._git_commit()
    finally:
        os.chdir(cwd)
    assert attested != foreign
