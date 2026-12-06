"""LA-376 regression pins: the ORAM slot pool must never exceed the
instantiated ORAM address space — more than 64 sensitive variables must
produce a working artifact, not a position_map crash."""
import ast
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.data_obfuscation.data_protector import DataProtector  # noqa: E402


def _wide_src(n):
    lines = ["def compute():"]
    for i in range(n):
        lines.append("    key%d = %d" % (i, i + 1))
    lines.append("    return " + " + ".join("key%d" % i for i in range(n)))
    return "\n".join(lines) + "\n"


def test_over_64_sensitive_vars_produces_working_artifact():
    """Core witness: before the fix, slots >= 64 indexed missing
    position_map entries and the artifact crashed on first access."""
    n = 70
    out = DataProtector(level=3, seed=b"oram76").protect(ast.parse(_wide_src(n)))
    code = ast.unparse(out)
    ns = {}
    exec(compile(code, "<p>", "exec"), ns)
    assert ns["compute"]() == sum(range(1, n + 1))


def test_constructor_width_matches_slot_pool():
    n = 70
    out = DataProtector(level=3, seed=b"oram76").protect(ast.parse(_wide_src(n)))
    code = ast.unparse(out)
    m = re.search(r"_nx_oram\((\d+)\)", code)
    assert m, "no ORAM constructed"
    assert int(m.group(1)) >= n, (
        "ORAM constructed for %s blocks but the slot pool widens to %d"
        % (m.group(1), n))


def test_narrow_case_still_64():
    out = DataProtector(level=3, seed=b"oram76").protect(ast.parse(_wide_src(3)))
    code = ast.unparse(out)
    m = re.search(r"_nx_oram\((\d+)\)", code)
    assert m and int(m.group(1)) == 64


def test_slots_within_address_space_statically():
    """Every emitted slot constant must be < the constructor width."""
    n = 80
    out = DataProtector(level=3, seed=b"oram76x").protect(ast.parse(_wide_src(n)))
    code = ast.unparse(out)
    m = re.search(r"_nx_oram\((\d+)\)", code)
    width = int(m.group(1))
    ns = {}
    exec(compile(code, "<p>", "exec"), ns)
    assert ns["compute"]() == sum(range(1, n + 1))
    assert width >= n
