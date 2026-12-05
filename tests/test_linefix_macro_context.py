"""LA-127 regression pins: IS_OBFUSCATED expansion must only touch bare
Load-context Name reads, never attributes, definitions, or assignments."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_bare_read_expands():
    from obfuscator.macros import apply_macros
    assert "x = True" in apply_macros("x = IS_OBFUSCATED\n")


def test_attribute_access_survives():
    from obfuscator.macros import apply_macros
    assert "obj.IS_OBFUSCATED" in apply_macros("x = obj.IS_OBFUSCATED\n")


def test_definition_survives():
    from obfuscator.macros import apply_macros
    assert "def IS_OBFUSCATED" in apply_macros("def IS_OBFUSCATED():\n    return 1\n")


def test_assignment_target_survives():
    from obfuscator.macros import apply_macros
    assert "IS_OBFUSCATED = 5" in apply_macros("IS_OBFUSCATED = 5\n")


def test_output_compiles():
    from obfuscator.macros import apply_macros
    compile(apply_macros("if IS_OBFUSCATED:\n    x = 1\n"), "<t>", "exec")
