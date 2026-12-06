"""LA-269 regression pins: entropy flattening must run BEFORE encryption
so the flattened bytes are what the encrypted artifact contains, and must
never select the encrypted blob as its input."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_flatten_precedes_encrypt():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    i_flat = src.find("stage_entropy_flatten(obj_output")
    i_enc = src.find("stage_encrypt_binary(")
    assert i_flat != -1 and i_enc != -1
    assert i_flat < i_enc  # flatten strictly before encryption


def test_encrypted_blob_never_selected_as_input():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    # the incoherent fallback shape must be gone
    assert "enc_output if os.path.exists(enc_output)" not in src


def test_missing_object_fails_or_skips_honestly():
    src = open(os.path.join(
        os.path.dirname(__file__), "..", "scripts", "build.py")).read()
    assert "the protection cannot reach the artifact" in src
