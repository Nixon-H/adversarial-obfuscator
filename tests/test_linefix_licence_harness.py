"""LA-1582 pins: the licence harness witness must use a real bound loader."""

import ast
import json
from pathlib import Path

from tests.test_licence_binding import _real_licence_bound_loader

_TEST_FILE = Path(__file__).with_name("test_licence_binding.py")


def _module_level_function(tree, name):
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return node
    raise AssertionError("module-level function %s missing" % (name,))


def test_harness_test_is_wired_to_the_production_loader_emitter():
    """A regression to a hand-written environment probe must fail structurally.

    The scan is AST-based rather than a whole-file substring check: explanatory
    prose may mention the old mock, but live test code must construct the
    emitted loader and must bind it with the production seal/licence keywords.
    """
    tree = ast.parse(_TEST_FILE.read_text(encoding="utf-8"))
    harness_test = _module_level_function(
        tree, "test_verification_harness_presents_the_token")
    helper = _module_level_function(tree, "_real_licence_bound_loader")

    assert any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "_real_licence_bound_loader"
        for node in ast.walk(harness_test)
    ), "the harness witness no longer uses the real-loader helper"

    generator_calls = [
        node for node in ast.walk(helper)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "generate_hybrid_loader_script"
    ]
    assert generator_calls, "helper does not emit the production loader"
    keywords = {kw.arg: kw.value for kw in generator_calls[0].keywords}
    assert isinstance(keywords.get("licence_bound"), ast.Constant)
    assert keywords["licence_bound"].value is True
    assert isinstance(keywords.get("customer_salt"), ast.Constant)
    assert keywords["customer_salt"].value == "", (
        "embedding the licence material in customer_salt would make the token decorative")
    assert "seal_salt" in keywords, (
        "the build must seal with the licence material without embedding it")
    assert "licence_token_hash" in keywords, (
        "the emitted loader must pin the exact token payload like a pipeline build")

    mock_probe = "if not os.environ.get('NIXON_LICENCE')"
    string_constants = [
        node.value for node in ast.walk(harness_test)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]
    assert not any(mock_probe in value for value in string_constants), (
        "the witness regressed to a hand-written environment-variable mock")


def test_real_loader_positive_and_negative_controls_through_harness(tmp_path):
    """Behavioural control in both directions, through the production harness."""
    from obfuscator.core.pipeline import test_protected_file

    bound, token_path, token = _real_licence_bound_loader(tmp_path)
    loader_text = bound.read_text(encoding="utf-8")
    material = json.loads(token)["payload"]["key_material"]
    assert '_NX_LICENCE_BOUND = "1" == "1"' in loader_text
    assert material not in loader_text, (
        "the licence key material is embedded, so the negative control proves nothing")

    original = tmp_path / "orig.py"
    original.write_text('print("OK")\n', encoding="utf-8")
    without = test_protected_file(str(bound), str(original))
    assert without["obfuscated"]["status"] == "FAIL"
    assert "licence token required" in (
        without["obfuscated"].get("stderr", "")
        + without["obfuscated"].get("stdout", ""))

    with_token = test_protected_file(
        str(bound), str(original), licence_path=str(token_path))
    assert with_token["obfuscated"]["status"] == "PASS"
    assert with_token["comparison"]["outputs_match"] is True
