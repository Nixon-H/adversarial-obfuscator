"""LA-943 regression pins: exception-table control flow in CFG."""
import sys

sys.path.insert(0, ".")
from scripts.transfer.cfg_attack import _blocks


def _with_exc():
    try:
        x = 1 / 0
    except ZeroDivisionError:
        x = 2
    return x


def _no_exc():
    x = 1
    y = 2
    return x + y


def test_la943_exception_edges_modeled():
    blocks, edges = _blocks(_with_exc.__code__)
    # the handler block must be reachable: at least one edge exists
    # beyond plain fallthrough of a straight-line function
    assert len(blocks) >= 2
    assert len(edges) >= 2


def test_la943_no_spurious_edges_plain():
    blocks, edges = _blocks(_no_exc.__code__)
    assert len(blocks) == 1
    assert len(edges) == 0


def test_la943_exception_table_consumed():
    src = open("scripts/transfer/cfg_attack.py").read()
    assert "exception_entries" in src


def test_la945_coverage_weighted(tmp_path):
    import sys
    sys.path.insert(0, ".")
    from scripts.transfer import cfg_attack as C
    toy = ("def f(x):\n    a = x + 1\n    if a > 2:\n        b = a * 10\n"
           "    else:\n        b = a - 10\n    return b\n")
    ext = C.profile(toy)
    two = toy + "def g(y):\n    return y\n"
    s = C.decode_score(two, ext)
    assert s[0] == 0.5  # missing g contributes 0.0
    assert (s[3], s[4]) == (1, 2)


def test_la944_edge_primary_position():
    import sys
    sys.path.insert(0, ".")
    src = open("scripts/transfer/cfg_attack.py").read()
    assert "coverage-weighted mean edge-Jaccard" in src
    assert "supplementary" in src


def test_la946_profile_records_interpreter_and_canonicalization_contract():
    from scripts.transfer import cfg_attack as C
    ext = C.profile("def f(x):\n    return x + 1\n")
    env = ext["environment"]
    assert env["profile_format"] == C.BYTECODE_PROFILE_FORMAT
    assert env["python_version_major_minor"]
    assert env["bytecode_magic_hex"]
    assert env["compile_optimize"] == 0
    assert "same Python implementation" in env["valid_comparison_scope"]
    assert "invalid evidence" in env["residual_uncertainty"]


def test_la946_cross_environment_profiles_fail_closed():
    from scripts.transfer import cfg_attack as C
    src = "def f(x):\n    return x + 1\n"
    good = C.profile(src)
    foreign = C.profile(src)
    foreign["environment"] = dict(foreign["environment"], bytecode_magic_hex="00")
    assert C.profiles_compatible(good, foreign) is False
    assert C.decode_score(src, foreign) == (None, None, None, 0, 0)


def test_la946_known_representation_opcodes_canonicalized():
    from scripts.transfer.cfg_attack import canonical_opname
    assert canonical_opname("LOAD_SMALL_INT") == "LOAD_CONST"
    assert canonical_opname("RETURN_CONST") == "RETURN_VALUE"
    assert canonical_opname("UNRELATED_OPCODE") == "UNRELATED_OPCODE"
