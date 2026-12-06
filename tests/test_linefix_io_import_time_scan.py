"""LA-1598 pins: import-time numpy AST guard covers executable nesting."""

import ast

from tests.test_io_research import _iter_import_time_numpy_calls


def detected(source: str):
    return [ast.unparse(node) for node in
            _iter_import_time_numpy_calls(ast.parse(source))]


def test_guard_detects_executable_top_level_nesting_forms():
    cases = [
        "if True:\n    np.zeros(1)\n",
        "try:\n    np.zeros(1)\nexcept Exception:\n    pass\n",
        "for x in np.arange(2):\n    pass\n",
        "while np.any([True]):\n    break\n",
        "class X:\n    value = np.zeros(1)\n",
        "@np.vectorize\ndef f(x):\n    return x\n",
        "@np.vectorize()\ndef f(x):\n    return x\n",
        "with np.errstate(all='ignore'):\n    pass\n",
        "x = np.zeros(1)\n",
        "assert np.any([True])\n",
    ]
    for source in cases:
        assert detected(source), "missed import-time numpy execution: " + source


def test_guard_does_not_confuse_deferred_bodies_with_import_time_execution():
    negative_cases = [
        "def f():\n    return np.zeros(1)\n",
        "def outer():\n    def inner():\n        np.zeros(1)\n",
        "f = lambda: np.zeros(1)\n",
        "values = (np.zeros(i) for i in range(2))\n",
        "value = np.zeros\n",
    ]
    for source in negative_cases:
        assert detected(source) == [], "deferred/non-call numpy use was overreported: " + source


def test_guard_preserves_import_time_expression_boundaries():
    assert detected("f = lambda x=np.zeros(1): x\n") == ["np.zeros(1)"]
    assert detected("values = (i for i in np.arange(2))\n") == ["np.arange(2)"]
    assert detected("values = [np.zeros(i) for i in range(2)]\n") == ["np.zeros(i)"]


def test_real_io_research_tree_has_no_import_time_numpy_calls():
    import os

    import tests.test_io_research as test_module

    pkg_dir = os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(test_module.__file__))), "scripts", "io_research")
    offenders = []
    for fname in sorted(os.listdir(pkg_dir)):
        if fname.endswith(".py"):
            with open(os.path.join(pkg_dir, fname)) as handle:
                offenders.extend(_iter_import_time_numpy_calls(ast.parse(handle.read())))
    assert offenders == []
