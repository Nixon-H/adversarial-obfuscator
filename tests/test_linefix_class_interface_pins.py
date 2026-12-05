"""LA-180 regression pins: class-scope bindings are the object's dynamic
attribute interface and must never enter the rename map — while non-class
renaming continues to function."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _renamed_exec_result(source):
    import io, contextlib
    import obfuscator.adaptive_rewriter as ar
    tree = ast.parse(source)
    mapping = ar.build_binding_rename_map(tree, lambda n: "nx_" + n, set(dir(__builtins__)))
    renamed = ar._BindingRenamer(mapping).rename_module(tree, mapping)
    ast.fix_missing_locations(renamed)
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(compile(renamed, "<rw>", "exec"), {})
    return buf.getvalue().strip(), renamed


SRC = '''
class Worker:
    def close(self):
        return "closed"

def use(ext):
    w = Worker()
    a = w.close()
    b = ext.close()
    return a + "|" + b

class Ext:
    def close(self):
        return "ext-closed"

print(use(Ext()))
'''


def test_class_interface_survives_renaming():
    out, _ = _renamed_exec_result(SRC)
    assert out == "closed|ext-closed"


def test_method_definitions_keep_spelling():
    _, renamed = _renamed_exec_result(SRC)
    methods = {n.name for n in ast.walk(renamed)
               if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert "close" in methods


def test_nonclass_renaming_still_functions():
    _, renamed = _renamed_exec_result(SRC)
    fns = {n.name for n in ast.walk(renamed)
           if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))}
    assert "nx_use" in fns, f"feature regressed entirely: {fns}"


def test_map_excludes_class_scopes():
    import obfuscator.adaptive_rewriter as ar
    tree = ast.parse(SRC)
    mapping = ar.build_binding_rename_map(tree, lambda n: "nx_" + n, set(dir(__builtins__)))
    renamed_values = [v for v in mapping.values() if v.startswith("nx_")]
    assert "nx_close" not in renamed_values
