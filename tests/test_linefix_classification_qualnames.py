"""LA-177 regression pins: classification keys are qualified so same-named
methods and nested functions never collapse into one dict slot."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_cross_class_homonyms_distinct():
    import obfuscator.classification as cl
    src = '''
class Alpha:
    def process(self):
        key = hmac_sha256(x)
        return key

class Beta:
    def process(self):
        return 1

def process():
    return 2
'''
    res = cl.classify_functions(src, {})
    assert "Alpha.process" in res and "Beta.process" in res and "process" in res


def test_nested_homonyms_distinct():
    import obfuscator.classification as cl
    src = '''
def outer():
    def helper():
        return 1
    return helper

def other():
    def helper():
        return 2
    return helper
'''
    res = cl.classify_functions(src, {})
    assert "outer.helper" in res and "other.helper" in res


def test_module_level_keys_bare():
    import obfuscator.classification as cl
    res = cl.classify_functions("def simple():\n    return 1\n", {})
    assert "simple" in res


def test_scores_keyed_qualified():
    import ast
    import obfuscator.classification as cl
    src = "class A:\n    def m(self):\n        return 1\n"
    scores = cl._compute_scores(ast.parse(src), src.splitlines())
    assert "A.m" in scores
