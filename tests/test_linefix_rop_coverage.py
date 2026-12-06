"""LA-278 regression pins: ROP runtime generation must use the protected
(obfuscated) source, cover all target functions rather than only the
first, and fail closed rather than compile pre-obfuscation plaintext."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")


def test_no_unobfuscated_input():
    src = open(SRC).read()
    region = src.split("ROP runtime source generation", 1)[0][-3000:]
    assert "with open(opts.payload" not in region


def test_no_first_function_break():
    src = open(SRC).read()
    # the compile loop must not end in an unconditional break
    region = src.split("_rop_fns = [", 1)[1][:2500] if "_rop_fns = [" in src else ""
    assert region, "coverage selection missing"
    body = region.split("for fn in _rop_fns:", 1)[-1]
    assert "\n                    break" not in body


def test_target_functions_config_honoured():
    src = open(SRC).read()
    assert 'rop_cfg.get("target_functions")' in src


def test_missing_protected_source_fails_closed():
    src = open(SRC).read()
    assert "refusing to compile" in src and "pre-obfuscation plaintext" in src


def test_unicode_names_sanitised_for_filenames():
    src = open(SRC).read()
    assert "ch.isascii() and ch.isalnum()" in src
