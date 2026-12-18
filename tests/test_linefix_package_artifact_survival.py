"""LA-347: documented output path caused packaging to delete the final artifact.

When -o already equaled build/<name>_obfuscated.py the copy was skipped
(same file) but os.remove ran unconditionally -- deleting the build's
only output.  The remove is now conditional on a genuinely distinct
staging file.
"""
import argparse
import importlib
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_same_path_artifact_survives(tmp_path):
    mod = importlib.import_module("scripts.stages.stage06_package")
    mod.BUILD_DIR = str(tmp_path)
    artifact = tmp_path / "p_obfuscated.py"
    artifact.write_text('print("alive")\n')
    opts = argparse.Namespace(include_original=False, sign_key_env="")
    mod.stage_package("/nonexistent-payload.py", str(artifact),
                      "p_obfuscated.py", opts)
    assert artifact.exists(), \
        "the final artifact must survive same-path packaging"
    assert artifact.read_text() == 'print("alive")\n'


def test_distinct_staging_still_cleaned(tmp_path):
    mod = importlib.import_module("scripts.stages.stage06_package")
    mod.BUILD_DIR = str(tmp_path)
    staging = tmp_path / "staging.py"
    staging.write_text('print("x")\n')
    opts = argparse.Namespace(include_original=False, sign_key_env="")
    mod.stage_package("/nonexistent-payload.py", str(staging),
                      "other_obfuscated.py", opts)
    assert not staging.exists(), "staging cleanup regressed"
    assert (tmp_path / "other_obfuscated.py").exists()


def test_packaging_accepts_namespace_without_retired_include_original(tmp_path):
    """The production build parser no longer creates ``include_original``.

    The plaintext-copy spelling is retired, so its absence must mean False;
    otherwise packaging crashes only after the expensive compile stages have
    already succeeded.
    """
    mod = importlib.import_module("scripts.stages.stage06_package")
    mod.BUILD_DIR = str(tmp_path)
    artifact = tmp_path / "p_obfuscated.py"
    artifact.write_text('print("alive")\n')
    opts = argparse.Namespace(sign_key_env="")
    mod.stage_package("/nonexistent-payload.py", str(artifact),
                      "p_obfuscated.py", opts)
    assert artifact.exists()
    assert not list(tmp_path.glob("original_*"))


def test_remove_is_conditional():
    src = open(os.path.join(ROOT, "scripts", "stages",
                            "stage06_package.py"), encoding="utf-8").read()
    assert "if not _same:" in src
    # the remove must be guarded: find it and confirm a guard precedes it
    # within the same conditional block.
    j = src.index("os.remove(obfuscated_output)")
    window = src[max(0, j - 260):j]
    assert "if not _same:" in window, \
        "the remove must be inside the conditional"
