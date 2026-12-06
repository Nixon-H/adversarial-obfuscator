"""
test_io_research.py

Tests for the approximate indistinguishability obfuscation (iO) research path.

Test Categories:
- Positive tests verify matrix branching program (BP) construction, evaluation,
  Kilian randomization, obfuscator equivalence, and metrics computation.
- Negative tests verify rejection of non-linear operations, control flow,
  variable×variable multiplication, and excessive op counts.

Coverage:
- BP construction: basic, single-matrix, empty
- BP evaluation: identity, linear transformations
- Kilian randomization: product preservation, single/two-matrix cases
- Obfuscator equivalence: add/sub/mul/combined, metrics presence
- IR adapter: conversion, rejection of incompatible functions
- Metrics: program distance, entropy, indistinguishability score
"""

from __future__ import annotations

import ast

import numpy as np

from scripts.io_research import (
    MatrixBranchingProgram,
    randomize_bp,
    evaluate_bp,
    IndistinguishabilityObfuscator,
    verify_equivalence,
    compute_equivalence_score,
    compute_program_distance,
    compute_entropy,
    indistinguishability_score,
    is_io_compatible,
    ir_to_branching_program,
)
from irgen.compile import compile_py_to_ir


def _is_numpy_call(node: ast.AST) -> bool:
    """Return true for calls rooted at the numpy/np import-time binding."""
    if not isinstance(node, ast.Call):
        return False
    func = node.func
    while isinstance(func, ast.Attribute):
        func = func.value
    return isinstance(func, ast.Name) and func.id in {"np", "numpy"}


def _scan_import_time_expr(node: ast.AST | None):
    """Yield numpy calls executed while evaluating an import-time expression.

    Lambda bodies are not evaluated when the lambda object is created, so only
    their default values are import-time code.  Eager comprehensions execute
    their expressions immediately; generator expressions evaluate only their
    outermost iterable eagerly and defer the element expression.
    """
    if node is None:
        return
    if _is_numpy_call(node):
        yield node
    if isinstance(node, ast.Lambda):
        for default in list(node.args.defaults) + [
                d for d in node.args.kw_defaults if d is not None]:
            yield from _scan_import_time_expr(default)
        return
    if isinstance(node, ast.GeneratorExp):
        # Only the outermost iterable is evaluated when the generator object
        # is created.  Element/filter expressions execute later, if ever.
        if node.generators:
            yield from _scan_import_time_expr(node.generators[0].iter)
        return
    if isinstance(node, (ast.ListComp, ast.SetComp)):
        for comprehension in node.generators:
            yield from _scan_import_time_expr(comprehension.iter)
            for condition in comprehension.ifs:
                yield from _scan_import_time_expr(condition)
        yield from _scan_import_time_expr(node.elt)
        return
    if isinstance(node, ast.DictComp):
        for comprehension in node.generators:
            yield from _scan_import_time_expr(comprehension.iter)
            for condition in comprehension.ifs:
                yield from _scan_import_time_expr(condition)
        yield from _scan_import_time_expr(node.key)
        yield from _scan_import_time_expr(node.value)
        return
    for child in ast.iter_child_nodes(node):
        if isinstance(child, ast.expr):
            yield from _scan_import_time_expr(child)


def _numpy_rooted_expression(node: ast.AST) -> bool:
    """True when an expression itself is rooted at np/numpy."""
    while isinstance(node, ast.Attribute):
        node = node.value
    return isinstance(node, ast.Name) and node.id in {"np", "numpy"}


def _scan_import_time_decorator(node: ast.expr):
    """Scan a decorator, including bare ``@np.callable`` application."""
    yield from _scan_import_time_expr(node)
    if _numpy_rooted_expression(node):
        yield node


def _scan_import_time_stmt(stmt: ast.stmt):
    """Yield numpy calls in statements that execute during module import."""
    if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
        # Function bodies do not execute at import.  Decorators and default
        # argument values do execute while the function object is created.
        for decorator in stmt.decorator_list:
            yield from _scan_import_time_decorator(decorator)
        for default in list(stmt.args.defaults) + [
                d for d in stmt.args.kw_defaults if d is not None]:
            yield from _scan_import_time_expr(default)
        return

    if isinstance(stmt, ast.ClassDef):
        for decorator in stmt.decorator_list:
            yield from _scan_import_time_decorator(decorator)
        for base in stmt.bases:
            yield from _scan_import_time_expr(base)
        for keyword in stmt.keywords:
            yield from _scan_import_time_expr(keyword.value)
        for child in stmt.body:
            yield from _scan_import_time_stmt(child)
        return

    if isinstance(stmt, ast.If):
        yield from _scan_import_time_expr(stmt.test)
        for child in stmt.body + stmt.orelse:
            yield from _scan_import_time_stmt(child)
        return

    if isinstance(stmt, (ast.For, ast.AsyncFor)):
        yield from _scan_import_time_expr(stmt.iter)
        for child in stmt.body + stmt.orelse:
            yield from _scan_import_time_stmt(child)
        return

    if isinstance(stmt, ast.While):
        yield from _scan_import_time_expr(stmt.test)
        for child in stmt.body + stmt.orelse:
            yield from _scan_import_time_stmt(child)
        return

    try_nodes = (ast.Try,)
    if hasattr(ast, "TryStar"):
        try_nodes = (ast.Try, ast.TryStar)
    if isinstance(stmt, try_nodes):
        for child in stmt.body + stmt.orelse + stmt.finalbody:
            yield from _scan_import_time_stmt(child)
        for handler in stmt.handlers:
            yield from _scan_import_time_expr(handler.type)
            for child in handler.body:
                yield from _scan_import_time_stmt(child)
        return

    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        for item in stmt.items:
            yield from _scan_import_time_expr(item.context_expr)
        for child in stmt.body:
            yield from _scan_import_time_stmt(child)
        return

    if hasattr(ast, "Match") and isinstance(stmt, ast.Match):
        yield from _scan_import_time_expr(stmt.subject)
        for case in stmt.cases:
            yield from _scan_import_time_expr(case.guard)
            for child in case.body:
                yield from _scan_import_time_stmt(child)
        return

    # Simple statements execute their expression fields at import time.  This
    # includes assignment values, subscript targets, expressions, asserts, and
    # deletion targets.  Import/pass/global/nonlocal statements have no numpy
    # call-bearing expression fields of interest.
    for child in ast.iter_child_nodes(stmt):
        if isinstance(child, ast.expr):
            yield from _scan_import_time_expr(child)


def _iter_import_time_numpy_calls(tree: ast.Module):
    """Yield syntactic numpy calls reachable during module import."""
    for stmt in tree.body:
        yield from _scan_import_time_stmt(stmt)


def _make_simple_bp() -> MatrixBranchingProgram:
    m0 = np.array([[2.0, 0.0], [1.0, 1.0]])
    m1 = np.array([[2.0, 0.0], [1.0, 1.0]])
    pairs = [(m0, m1), (m0, m1)]
    return MatrixBranchingProgram(
        pairs,
        start_vector=np.array([3.0, 1.0]),
        output_index=0,
    )


class TestBPConstruction:
    """
    TestBPConstruction

    Positive test cases for constructing MatrixBranchingProgram instances
    with various numbers of matrix pairs and dimensions.
    """
    def test_bp_construction_basic(self):
        bp = _make_simple_bp()
        assert bp.dim == 2
        assert bp.num_matrices() == 2
        assert bp.output_index == 0

    def test_bp_construction_single_matrix(self):
        m = np.array([[1.0, 0.0], [0.0, 1.0]])
        bp = MatrixBranchingProgram(
            [(m, m)],
            start_vector=np.array([5.0, 1.0]),
            output_index=0,
        )
        assert bp.num_matrices() == 1
        result = bp.evaluate([0])
        assert abs(result - 5.0) < 1e-6

    def test_bp_construction_empty(self):
        bp = MatrixBranchingProgram([], start_vector=np.array([1.0]), output_index=0)
        assert bp.num_matrices() == 0
        result = bp.evaluate([0])
        assert abs(result - 1.0) < 1e-6


class TestBPEvaluation:
    """
    TestBPEvaluation

    Positive test cases for evaluating matrix branching programs
    over various input bit selections.
    """
    def test_bp_evaluation_identity(self):
        m = np.eye(3)
        bp = MatrixBranchingProgram(
            [(m, m)],
            start_vector=np.array([7.0, 3.0, 1.0]),
            output_index=0,
        )
        result = bp.evaluate([0])
        assert abs(result - 7.0) < 1e-6

    def test_bp_evaluation_linear(self):
        m = np.array([[2.0, 0.0, 0.0], [0.0, 1.0, 0.0], [3.0, 0.0, 1.0]])
        bp = MatrixBranchingProgram(
            [(m, m)],
            start_vector=np.array([0.0, 0.0, 1.0]),
            output_index=0,
        )
        result = bp.evaluate([0])
        assert abs(result - 3.0) < 1e-6

    def test_evaluate_bp_function(self):
        matrices = [np.eye(2)]
        vec = np.array([4.0, 1.0])
        result = evaluate_bp(matrices, vec)
        assert np.allclose(result, [4.0, 1.0])


class TestKilianRandomization:
    """
    TestKilianRandomization

    Positive test cases for Kilian-style randomization, verifying that
    the matrix product is preserved after randomization for various
    matrix counts.
    """
    def test_randomization_preserves_product(self):
        rng = np.random.default_rng(42)
        d = 4
        original = []
        for _ in range(5):
            m = rng.standard_normal((d, d))
            original.append(m)

        product_orig = np.eye(d)
        for m in original:
            product_orig = product_orig @ m

        randomized = randomize_bp(original)
        product_rand = np.eye(d)
        for m in randomized:
            product_rand = product_rand @ m

        assert np.allclose(product_orig, product_rand, atol=1e-8)

    def test_randomization_single_matrix(self):
        m = np.array([[3.0, 1.0], [2.0, 4.0]])
        randomized = randomize_bp([m])
        assert len(randomized) == 1
        assert np.allclose(randomized[0], m)

    def test_randomization_two_matrices(self):
        rng = np.random.default_rng(99)
        m1 = rng.standard_normal((3, 3))
        m2 = rng.standard_normal((3, 3))
        orig_product = m1 @ m2

        randomized = randomize_bp([m1, m2])
        rand_product = randomized[0] @ randomized[1]

        assert np.allclose(orig_product, rand_product, atol=1e-8)


class TestObfuscatorEquivalence:
    """
    TestObfuscatorEquivalence

    Positive test cases verifying that obfuscated branching programs
    are semantically equivalent to the original IR functions.
    """
    def test_obfuscator_equivalence_add(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)

        assert 'error' not in result
        eq = result.get('equivalence', {})
        assert eq.get('equivalent', False), f"Equivalence failed: {eq.get('mismatches', [])}"
        assert eq.get('score', 0) >= 0.9

    def test_obfuscator_equivalence_sub(self):
        source = """
def sub(a, b):
    return a - b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)

        assert 'error' not in result
        eq = result.get('equivalence', {})
        assert eq.get('equivalent', False)

    def test_obfuscator_equivalence_mul(self):
        source = """
def mul(a):
    return a * 2
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)

        assert 'error' not in result
        eq = result.get('equivalence', {})
        assert eq.get('equivalent', False)

    def test_obfuscator_equivalence_combined(self):
        source = """
def compute(a, b):
    x = a + b
    y = x * 2
    return y
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)

        assert 'error' not in result
        eq = result.get('equivalence', {})
        assert eq.get('equivalent', False)

    def test_metrics_present(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)

        metrics = result.get('metrics', {})
        assert 'program_distance' in metrics
        assert 'entropy' in metrics
        assert 'indistinguishability_score' in metrics
        assert 'note' in metrics
        assert 'MEASURED' in metrics['note']


class TestIRAdapter:
    """
    TestIRAdapter

    Positive and negative test cases for converting IR functions into
    branching programs, including compatibility checks and rejection
    of non-iO-compatible functions.
    """
    def test_ir_adapter_conversion(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        bp = ir_to_branching_program(func)
        assert bp is not None
        assert bp.num_matrices() >= 1

    def test_ir_rejection_more_than_5_ops(self):
        source = """
def many_ops(a, b, c, d):
    x = a + b
    y = x - c
    z = y * 2
    w = z + a
    v = w - b
    u = v + c
    return u
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'too many' in reason

    def test_ir_rejection_var_var_mul(self):
        source = """
def var_mul(a, b):
    return a * b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'variable×variable multiplication' in reason

    def test_ir_rejection_non_linear_div(self):
        source = """
def div_op(a, b):
    return a // b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'non-linear' in reason

    def test_ir_rejection_non_linear_mod(self):
        source = """
def mod_op(a, b):
    return a % b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'non-linear' in reason

    def test_ir_rejection_non_linear_bitops(self):
        source = """
def bitop(a, b):
    return a & b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'non-linear' in reason

    def test_ir_rejection_control_flow(self):
        source = """
def with_if(a):
    if a > 0:
        return a + 1
    else:
        return a - 1
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible
        assert 'control flow' in reason or 'multiple blocks' in reason

    def test_ir_rejection_zero_ops(self):
        source = """
def empty():
    return 0
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert not compatible


class TestEquivalence:
    """
    TestEquivalence

    Positive test cases for computing equivalence scores and running
    verification between original IR functions and obfuscated BPs.
    """
    def test_equivalence_score_computation(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)
        bp = result.get('bp')

        score = compute_equivalence_score(func, bp)
        assert 0.0 <= score <= 1.0
        assert score >= 0.9

    def test_verify_equivalence_function(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        obfuscator = IndistinguishabilityObfuscator()
        result = obfuscator.obfuscate_fragment(func)
        bp = result.get('bp')

        eq = verify_equivalence(func, bp, num_samples=50)
        assert eq['equivalent']
        assert eq['samples'] == 50


class TestMetrics:
    """
    TestMetrics

    Positive test cases for iO metrics: program distance, entropy,
    indistinguishability score, and their numerical bounds.
    """
    def test_program_distance(self):
        m = np.eye(2)
        bp1 = MatrixBranchingProgram([(m, m)], start_vector=np.array([1.0, 1.0]), output_index=0)
        bp2 = MatrixBranchingProgram([(m * 2, m * 2)], start_vector=np.array([1.0, 1.0]), output_index=0)

        dist = compute_program_distance(bp1, bp2)
        assert dist > 0.0

    def test_program_distance_identical(self):
        m = np.eye(2)
        bp1 = MatrixBranchingProgram([(m, m)], start_vector=np.array([1.0, 1.0]), output_index=0)

        dist = compute_program_distance(bp1, bp1)
        assert abs(dist) < 1e-10

    def test_entropy_computation(self):
        rng = np.random.default_rng(42)
        m = rng.standard_normal((3, 3))
        bp = MatrixBranchingProgram([(m, m)], start_vector=np.array([1.0, 0.0, 0.0]), output_index=0)

        entropy = compute_entropy(bp)
        assert entropy > 0.0

    def test_indistinguishability_metric(self):
        m = np.eye(2)
        bp1 = MatrixBranchingProgram([(m, m)], start_vector=np.array([1.0, 1.0]), output_index=0)

        m2 = np.array([[5.0, 0.0], [3.0, 1.0]])
        bp2 = MatrixBranchingProgram([(m2, m2)], start_vector=np.array([1.0, 1.0]), output_index=0)

        score = indistinguishability_score(bp1, bp2)
        assert 0.0 <= score <= 1.0

    def test_indistinguishability_metric_note(self):
        bp = _make_simple_bp()
        score = indistinguishability_score(bp, bp)
        assert 0.0 <= score <= 1.0


class TestCompatibility:
    """
    TestCompatibility

    Negative test cases for iO compatibility checks, verifying that
    incompatible function types are correctly rejected.
    """
    def test_compatible_function(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]

        compatible, reason = is_io_compatible(func)
        assert compatible, reason

    def test_incompatible_float_params(self):
        source = """
def add(a, b):
    return a + b
"""
        ir_module = compile_py_to_ir(source)
        func = ir_module.functions[0]
        func.params[0] = ('a', type('IrType', (), {'kind': 'float'})())

        compatible, reason = is_io_compatible(func)
        assert not compatible


class TestNumpyAbsentDegradation:
    """
    TestNumpyAbsentDegradation

    Regression pins for the build-linux CI lane failure (2026-11-30): the lane
    installs no Python dependencies, io_research is enabled by the build, and
    ``equivalence.py`` instantiated a numpy RNG at module scope -- so merely
    importing the package crashed the whole build, exactly the failure the
    np_safe shim exists to prevent. The contract: importing io_research must
    succeed without numpy, and the stage must skip rather than crash.
    """

    def test_import_is_safe_without_numpy(self):
        """Importing scripts.io_research in a numpy-less interpreter must work."""
        import subprocess
        import sys

        probe = (
            "import sys; sys.modules['numpy'] = None; "
            "import scripts.io_research; "
            "import scripts.io_research.equivalence; "
            "print('import-ok')"
        )
        result = subprocess.run(
            [sys.executable, "-c", probe],
            capture_output=True, text=True, timeout=120,
        )
        assert result.returncode == 0, (
            "io_research import crashed without numpy: " + result.stderr[-2000:]
        )
        assert "import-ok" in result.stdout

    def test_stage_skips_gracefully_without_numpy(self, monkeypatch):
        """stage_io_research must return None, not raise, when numpy is absent."""
        import types

        import obfuscator.core.np_safe as np_safe
        from scripts.stages.stage_io_research import stage_io_research

        monkeypatch.setattr(np_safe, "HAS_NUMPY", False)
        args = types.SimpleNamespace(io_research=True, io_research_functions=None,
                                     payload=None)
        # An ir_module is passed directly so the payload-loading path cannot
        # mask the numpy guard with its own early return.
        assert stage_io_research(args, ir_module=object()) is None

    def test_no_module_scope_numpy_use_in_io_research(self):
        """No io_research module may run numpy code at import time again."""
        import ast
        import os

        pkg_dir = os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "scripts", "io_research")
        offenders = []
        for fname in sorted(os.listdir(pkg_dir)):
            if not fname.endswith(".py"):
                continue
            path = os.path.join(pkg_dir, fname)
            tree = ast.parse(open(path).read())
            for node in _iter_import_time_numpy_calls(tree):
                offenders.append("%s line %d: %s" % (
                    fname, node.lineno, ast.unparse(node)[:80]))
        assert not offenders, "import-time numpy calls reintroduced:\n" + "\n".join(offenders)
