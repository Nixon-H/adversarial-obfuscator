"""
bench_leakage.py

Benchmarks for Semantic Leakage Metric (Feature 152).

Measures leakage analysis across all four levels (variable through architecture).
"""

import os
import re
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest
from irgen.compile import compile_py_to_ir, IrValue
from scripts.leakage.scorer import compute_sli
from scripts.leakage.analyzers import (
    VariableLeakageAnalyzer,
    FunctionLeakageAnalyzer,
    IntentLeakageAnalyzer,
    ArchitectureLeakageAnalyzer,
)
from scripts.leakage.metrics import (
    compute_cfg_similarity,
    compute_opcode_histogram,
    compute_entropy,
    compute_name_preservation,
    compute_call_graph_similarity,
)


BENCH_SRC = """
def add(a, b):
    return a + b

def sub(a, b):
    return a - b

def mul(a, b):
    return a * b

def div(a, b):
    return a // b

def factorial(n):
    if n <= 1:
        return 1
    return n * factorial(n - 1)

def fibonacci(n):
    if n <= 1:
        return n
    return fibonacci(n - 1) + fibonacci(n - 2)

def process_list(items):
    total = 0
    for item in items:
        total = total + item
    return total

def nested_loops(n):
    result = 0
    for i in range(n):
        for j in range(n):
            result = result + i * j
    return result

def conditional_chain(x):
    if x > 100:
        return "large"
    elif x > 50:
        return "medium"
    elif x > 10:
        return "small"
    else:
        return "tiny"

def compute(a, b, c):
    x = add(a, b)
    y = mul(x, c)
    z = sub(y, a)
    return div(z, b)

def main():
    a = 10
    b = 20
    c = 30
    r1 = compute(a, b, c)
    r2 = factorial(5)
    r3 = fibonacci(10)
    r4 = conditional_chain(r1)
    items = [1, 2, 3, 4, 5]
    r5 = process_list(items)
    r6 = nested_loops(3)
    return r1 + r2 + r3 + r5 + r6
"""


def _make_dissimilar_source():
    """Same-order-of-size workload with renamed and structurally edited functions.

    LA-656: the structural edits must be genuinely structural, because the
    leakage measurement is now genuinely structural: exact call-topology
    isomorphism and renaming-invariant feature multisets correctly measure
    the pre-LA-656 fixture as architecturally very similar (renames do not
    alter call shape).  The edits below remove the recursion self-edge,
    rewire compute()'s callee set, and reshape two functions' control flow,
    so the comparison workload is what this fixture claims to be.
    """
    variant = BENCH_SRC.replace(
        "def add(a, b):\n    return a + b",
        "def add(a, b):\n    return (a + b) * 3 - 7")
    # factorial becomes iterative: recursion self-edge leaves the call graph,
    # straight-line body becomes a loop CFG
    variant = variant.replace(
        "def factorial(n):\n    if n <= 1:\n        return 1\n    return n * factorial(n - 1)",
        "def factorial(n):\n    acc = 1\n    i = 2\n    while i <= n:\n"
        "        acc = acc * i\n        i = i + 1\n    return acc")
    # compute() drops the add/div call edges and reorders operations
    variant = variant.replace(
        "def compute(a, b, c):\n    x = add(a, b)\n    y = mul(x, c)\n    z = sub(y, a)\n    return div(z, b)",
        "def compute(a, b, c):\n    x = mul(a, b)\n    y = sub(x, c)\n    return (x + y) // (b + 1)")
    # process_list gains a branch and a while shape instead of the for shape
    variant = variant.replace(
        "def process_list(items):\n    total = 0\n    for item in items:\n        total = total + item\n    return total",
        "def process_list(items):\n    total = 0\n    idx = 0\n    while idx < len(items):\n"
        "        total = total + items[idx]\n        idx = idx + 1\n"
        "    if total < 0:\n        total = 0 - total\n    return total")
    variant = variant.replace(
        "return fibonacci(n - 1) + fibonacci(n - 2)",
        "return fibonacci(n - 1) + fibonacci(n - 2) + (n % 3)")
    variant = variant.replace(
        "for j in range(n):\n            result = result + i * j",
        "for j in range(n + 2):\n"
        "            if (i + j) % 2:\n"
        "                result = result + i * j\n"
        "            else:\n"
        "                result = result - j")
    for old, new in (
        ("conditional_chain", "classify_size"),
        ("process_list", "sum_entries"),
        ("nested_loops", "matrix_accumulate"),
        ("fibonacci", "fib_imp"),
        ("factorial", "fact_imp"),
        ("compute", "calculate"),
        ("add", "combine_values"),
        ("sub", "subtract_values"),
        ("mul", "multiply_values"),
        ("div", "divide_values"),
        ("main", "entrypoint"),
    ):
        variant = re.sub(r"\b" + old + r"\b", new, variant)
    assert variant != BENCH_SRC
    compile(variant, "<bench-leakage-variant>", "exec")
    return variant


BENCH_SRC_VARIANT = _make_dissimilar_source()


@pytest.fixture(autouse=True)
def reset_counters():
    IrValue.reset_counter()


@pytest.fixture
def bench_ir():
    return compile_py_to_ir(BENCH_SRC)


@pytest.fixture
def bench_ir_dissimilar():
    return compile_py_to_ir(BENCH_SRC_VARIANT)


class TestBenchLeakage:
    def test_comparison_workload_is_genuinely_dissimilar(self, bench_ir, bench_ir_dissimilar):
        report = compute_sli(bench_ir, bench_ir_dissimilar)
        assert report.overall_sli < 90.0
        assert report.function_leakage.evidence["matched_functions"] < 11
        assert report.architecture_leakage.score < 90.0

    def test_full_sli_computation_time(self, bench_ir, bench_ir_dissimilar):
        start = time.perf_counter()
        for _ in range(10):
            compute_sli(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 10 * 1000
        assert avg_ms < 50.0

    def test_variable_analyzer_time(self, bench_ir, bench_ir_dissimilar):
        analyzer = VariableLeakageAnalyzer()
        start = time.perf_counter()
        for _ in range(100):
            analyzer.analyze(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 10.0

    def test_function_analyzer_time(self, bench_ir, bench_ir_dissimilar):
        analyzer = FunctionLeakageAnalyzer()
        start = time.perf_counter()
        for _ in range(100):
            analyzer.analyze(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 10.0

    def test_intent_analyzer_time(self, bench_ir, bench_ir_dissimilar):
        analyzer = IntentLeakageAnalyzer()
        start = time.perf_counter()
        for _ in range(100):
            analyzer.analyze(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 10.0

    def test_architecture_analyzer_time(self, bench_ir, bench_ir_dissimilar):
        analyzer = ArchitectureLeakageAnalyzer()
        start = time.perf_counter()
        for _ in range(100):
            analyzer.analyze(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 10.0

    def test_opcode_histogram_time(self, bench_ir):
        start = time.perf_counter()
        for _ in range(100):
            compute_opcode_histogram(bench_ir)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 2.0

    def test_entropy_time(self, bench_ir):
        start = time.perf_counter()
        for _ in range(100):
            compute_entropy(bench_ir)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 2.0

    def test_name_preservation_time(self, bench_ir, bench_ir_dissimilar):
        start = time.perf_counter()
        for _ in range(100):
            compute_name_preservation(bench_ir, bench_ir_dissimilar)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 10.0

    def test_cfg_similarity_time(self):
        cfg = {f"bb{i}": [f"bb{i+1}"] for i in range(50)}
        cfg["bb49"] = []
        cfg2 = dict(cfg)
        start = time.perf_counter()
        for _ in range(100):
            compute_cfg_similarity(cfg, cfg2)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 2.0

    def test_call_graph_similarity_time(self):
        cg = {f"func{i}": [f"func{i+1}"] for i in range(50)}
        cg["func49"] = []
        cg2 = dict(cg)
        start = time.perf_counter()
        for _ in range(100):
            compute_call_graph_similarity(cg, cg2)
        elapsed = time.perf_counter() - start
        avg_ms = elapsed / 100 * 1000
        assert avg_ms < 2.0
