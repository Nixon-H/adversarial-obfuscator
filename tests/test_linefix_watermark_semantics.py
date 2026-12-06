"""LA-1614 regression pins: watermark tests must exercise real round-trips.

The defect was test vacuity, not a watermark embedding failure: the
"semantic" test only stringified IR, and the "round-trip" test read back
the same unparsed display text.  These pins combine live-structure checks
of those tests with behavioral evidence that the native-execution harness
really detects a semantic corruption.
"""

import ast
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

TEST_FILE = os.path.join(ROOT, "tests", "test_watermark.py")


def _method_node(class_name: str, method_name: str) -> ast.FunctionDef:
    tree = ast.parse(open(TEST_FILE, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    return item
    raise AssertionError(f"{class_name}.{method_name} not found")


def _call_names(fn: ast.FunctionDef) -> list[str]:
    names = []
    for node in ast.walk(fn):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            names.append(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            base = node.func.value
            if isinstance(base, ast.Name):
                names.append(f"{base.id}.{node.func.attr}")
            else:
                names.append(node.func.attr)
    return names


def test_semantic_test_lowers_executes_and_compares_observables():
    fn = _method_node(
        "TestEmbedExtractRoundtrip", "test_roundtrip_preserves_semantics")
    calls = _call_names(fn)
    attrs = {
        node.attr for node in ast.walk(fn)
        if isinstance(node, ast.Attribute)
    }
    assert calls.count("_compile_ir_executable") == 2, (
        "both original and watermarked IR must be lowered and linked")
    assert calls.count("subprocess.run") == 2, (
        "both native executables must actually run")
    assert {"returncode", "stdout", "stderr"} <= attrs, (
        "observable behavior comparison must include process results")


def test_roundtrip_test_parses_serialized_ir_and_extracts():
    fn = _method_node("TestIntegration", "test_ir_text_roundtrip")
    calls = _call_names(fn)
    assert "ir_module_to_json" in calls
    assert "ir_module_from_json" in calls
    assert "extract_watermark" in calls
    assert "verify_watermark" in calls


def test_execution_harness_detects_deliberate_semantic_corruption(tmp_path):
    """Negative control: changing x=1 to x=4 must change observable output."""
    from irgen.compile import (
        IrValue,
        compile_py_to_ir,
        ir_module_from_json,
        ir_module_to_json,
    )
    from scripts.watermark.semantic_watermark import embed_watermark
    from tests.test_watermark import _compile_ir_executable

    source = '''
def add(a, b):
    return a + b

def main():
    x = 1
    y = 2
    z = add(x, y)
    if z > 0:
        print(z)
    else:
        print(0)
    return z
'''
    IrValue.reset_counter()
    watermarked = compile_py_to_ir(source)
    original = ir_module_from_json(ir_module_to_json(watermarked))
    embed_watermark(watermarked, "negative-control")

    corrupted = False
    for func in watermarked.functions:
        if func.name != "main":
            continue
        for block in func.blocks:
            for inst in block.instructions:
                if (inst.opcode == "store" and inst.operands
                        and str(inst.operands[0]) == "1"):
                    inst.operands[0].name = "4"
                    corrupted = True
                    break
    assert corrupted, "test fixture drifted: the x=1 initializer is missing"

    original_exe = _compile_ir_executable(original, tmp_path, "pin_original")
    corrupt_exe = _compile_ir_executable(watermarked, tmp_path, "pin_corrupt")
    original_run = subprocess.run(
        [str(original_exe)], capture_output=True, text=True, timeout=10)
    corrupt_run = subprocess.run(
        [str(corrupt_exe)], capture_output=True, text=True, timeout=10)

    assert original_run.returncode == 3
    assert original_run.stdout == "3\n"
    assert (
        corrupt_run.returncode, corrupt_run.stdout, corrupt_run.stderr
    ) != (
        original_run.returncode, original_run.stdout, original_run.stderr
    ), "the harness must not call semantically different executions equal"


def test_json_roundtrip_reconstructs_module_and_recovers_watermark(tmp_path):
    """Positive control for the parse/extract contract pinned by LA-1614."""
    from irgen.compile import (
        compile_py_to_ir,
        ir_module_from_json,
        ir_module_to_json,
    )
    from scripts.watermark.semantic_watermark import (
        embed_watermark,
        extract_watermark,
        verify_watermark,
    )

    module = compile_py_to_ir("def add(a, b):\n    return a + b\n")
    embed_watermark(module, "RoundTrip")
    path = tmp_path / "watermarked.ir.json"
    path.write_text(ir_module_to_json(module))
    parsed = ir_module_from_json(path.read_text())
    assert str(parsed) == str(module)
    assert extract_watermark(parsed) == "RoundTrip"
    assert verify_watermark(parsed, "RoundTrip")
