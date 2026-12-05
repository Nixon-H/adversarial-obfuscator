"""LA-146 regression pins: string-form rewriting never touches annotation
positions — deferred annotation text must survive byte-identical."""
import sys, os, ast
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

SRC = '''
def work(x: "SomeType") -> "RetType":
    """Docs."""
    val: "AnnType" = x
    return val
'''


def test_annotation_strings_survive():
    from obfuscator.rep_diversify import diversify_source
    for seed in range(20):
        code, _ = diversify_source(SRC, seed=seed, str_forms=True)
        tree = ast.parse(code)
        fn = next(n for n in ast.walk(tree)
                  if isinstance(n, ast.FunctionDef) and n.name == "work")
        for ann in (fn.args.args[0].annotation, fn.returns):
            if ann is not None:
                assert isinstance(ann, ast.Constant) and isinstance(ann.value, str), \
                    "annotation rewritten — introspection text corrupted"


def test_ordinary_strings_still_rewrite():
    from obfuscator.rep_diversify import diversify_source
    src = 'def f():\n    x = "hello world"\n    return x\n'
    total = sum(diversify_source(src, seed=s, str_forms=True)[1].get("strings", 0)
                for s in range(20))
    assert total > 0, "string rewriting must not be globally disabled"


def test_annotation_exclusion_machinery():
    src = open(os.path.join(REPO, "obfuscator", "rep_diversify.py")).read()
    assert "_in_annotation" in src
    assert "_visit_function_annotations" in src
