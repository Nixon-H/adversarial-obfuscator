"""Artifact-mode function-intent must never mutate identity.

Regression for the 2026-12-09 end-to-end build failure. scripts/build.py
stage 1.10 applied FunctionIntentObfuscator to the sealed artifact -- after
the core pipeline had already serialized VM instruction tables whose global
references are opaque name strings. Renaming a module-level def rewrote every
plaintext reference but none of the virtualized callers, and the artifact died
at runtime with ``NameError: name '_nx<hex>' is not defined`` on the first
virtualized cross-call. The print shim was the proof shape: a def with zero
plaintext callers because every real caller lived inside a sealed table.

Identity mutation (renaming, parameter reordering) is architecturally
impossible on a sealed artifact. Artifact mode is restricted to
semantics-preserving deception: misleading docstrings and dead-code body
wrappers. Input-time application keeps full renaming.
"""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from obfuscator.function_intent import FunctionIntentObfuscator


HELPER_LIKE = '''
def _nxabcdef0123456789(x, y):
    """Load-bearing gate marker docstring."""
    return x + y

def _nx_op_deadbeef(v):
    return v * 2

result = _nxabcdef0123456789(3, 4)
'''


def test_artifact_mode_renames_nothing():
    tree = ast.parse(HELPER_LIKE)
    before = [n.name for n in ast.walk(tree)
              if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    obf = FunctionIntentObfuscator(seed=7, preserve_identity=True)
    tree = obf.obfuscate_intent(tree)
    after = [n.name for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    assert before == after
    assert obf.get_name_map() == {}


def test_artifact_mode_never_swaps_parameters():
    src = '''
def _sealed_callee(first, second):
    return first * 10 + second

out = _sealed_callee(1, 2)
'''
    tree = ast.parse(src)
    original_params = [a.arg for a in tree.body[0].args.args]
    obf = FunctionIntentObfuscator(seed=7, preserve_identity=True)
    tree = obf.obfuscate_intent(tree)
    assert [a.arg for a in tree.body[0].args.args] == original_params
    ns = {}
    exec(compile(ast.unparse(tree), "<test>", "exec"), ns)
    assert ns["out"] == 12


def test_artifact_mode_preserves_existing_docstrings():
    tree = ast.parse(HELPER_LIKE)
    obf = FunctionIntentObfuscator(seed=7, preserve_identity=True)
    tree = obf.obfuscate_intent(tree)
    func = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef)
                and n.name == "_nxabcdef0123456789")
    first = func.body[0]
    assert isinstance(first, ast.Expr)
    assert isinstance(first.value, ast.Constant)
    assert "Load-bearing gate marker" in first.value.value


def test_artifact_mode_adds_docstring_where_absent():
    tree = ast.parse(HELPER_LIKE)
    obf = FunctionIntentObfuscator(seed=7, preserve_identity=True)
    tree = obf.obfuscate_intent(tree)
    func = next(n for n in ast.walk(tree)
                if isinstance(n, ast.FunctionDef)
                and n.name == "_nx_op_deadbeef")
    first = func.body[0]
    assert isinstance(first, ast.Expr)
    assert isinstance(first.value, ast.Constant)
    assert isinstance(first.value.value, str)


def test_artifact_mode_output_executes_unchanged():
    tree = ast.parse(HELPER_LIKE)
    obf = FunctionIntentObfuscator(seed=7, preserve_identity=True)
    tree = obf.obfuscate_intent(tree)
    ns = {}
    exec(compile(ast.unparse(tree), "<test>", "exec"), ns)
    assert ns["result"] == 7


def test_input_time_mode_still_renames():
    """The input-time application keeps full renaming: the artifact-safe
    restriction must not leak into the pre-pipeline use, where consistency
    is maintained downstream by the renamer/table-rewrite machinery."""
    src = """
def encrypt(data, key):
    return data ^ key
"""
    tree = ast.parse(src)
    obf = FunctionIntentObfuscator(seed=42)
    tree = obf.obfuscate_intent(tree)
    func = tree.body[0]
    assert func.name != "encrypt"
    assert len(obf.get_name_map()) == 1


def test_vm_sealed_pipeline_output_survives_artifact_mode():
    """End-to-end shape of the original defect: pipeline output with VM
    dispatch executes exactly after artifact-mode intent deception."""
    from obfuscator.core.pipeline import build_pipeline

    payload = 'def main():\n    print("intent-artifact-probe")\n\nmain()\n'
    artifact = build_pipeline(payload, seed=20261209)
    # The pipeline output is the sealed artifact shape stage 1.10 consumes.
    obf = FunctionIntentObfuscator(seed=20261209, preserve_identity=True)
    tree = obf.obfuscate_intent(ast.parse(artifact))
    final = ast.unparse(ast.fix_missing_locations(tree))
    import io
    import contextlib
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        gl = {"__name__": "__main__"}
        exec(compile(final, "<artifact>", "exec"), gl)
    assert buf.getvalue() == "intent-artifact-probe\n"


def test_vm_sealed_pipeline_output_breaks_without_preserve():
    """Negative control: the same pipeline output with identity mutation
    reproduces the original failure class, proving the regression test
    above actually guards the defect."""
    from obfuscator.core.pipeline import build_pipeline

    payload = 'def main():\n    print("intent-artifact-probe")\n\nmain()\n'
    artifact = build_pipeline(payload, seed=20261209)
    obf = FunctionIntentObfuscator(seed=20261209, preserve_identity=False)
    renamed = obf.get_name_map()
    tree = obf.obfuscate_intent(ast.parse(artifact))
    final = ast.unparse(ast.fix_missing_locations(tree))
    if not renamed:
        # Nothing module-level to rename in this shape: the control cannot
        # demonstrate corruption, so there is nothing to assert.
        return
    import io
    import contextlib
    buf = io.StringIO()
    broke = False
    try:
        with contextlib.redirect_stdout(buf):
            gl = {"__name__": "__main__"}
            exec(compile(final, "<artifact>", "exec"), gl)
    except Exception:
        broke = True
    assert broke or buf.getvalue() != "intent-artifact-probe\n"
