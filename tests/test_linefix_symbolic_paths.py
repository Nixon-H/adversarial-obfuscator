"""LA-1017: symbolic path analysis accounts for loops, exceptions, recursion,
and boolean short-circuit state instead of 2**count(If/IfExp).

The previous heuristic labeled ``2 ** count(If/IfExp)`` (capped arbitrarily
at ten branches) as "estimated symbolic paths" while ignoring every other
control-flow category.  The root fix is a structural control-flow decision
analysis: all decision categories counted, recursion detected over the
module call graph, loops/recursion honestly flagging the concrete path
space as input-dependent, and a type-consistent saturated abstract bound
under the explicitly labeled zero-or-one-iteration model.
"""
import ast
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.verification_diversity.diversity import VerificationDiversityAnalyzer


def _analyze(src):
    units = VerificationDiversityAnalyzer._analyze_module_units(ast.parse(src))
    rec = VerificationDiversityAnalyzer._recursive_units(units)
    return units, rec


def _verify_src(tmp_path, name, src):
    stages = tmp_path / "stages"
    stages.mkdir(exist_ok=True)
    (stages / name).write_text(src)
    an = VerificationDiversityAnalyzer()
    an.stages_dir = str(stages)
    return an.symbolic_verify()


def test_loops_flag_input_dependent_paths(tmp_path):
    res = _verify_src(tmp_path, "stage_loop.py",
                      "def stage_loop(args):\n"
                      "    total = 0\n"
                      "    for item in args:\n"
                      "        if item:\n"
                      "            total += 1\n"
                      "    while total > 10:\n"
                      "        total -= 1\n"
                      "    return total\n")
    entry = res[0]
    assert entry["paths_input_dependent"] is True, \
        "loops make the concrete path space input-dependent; hiding that was LA-1017"
    assert entry["decision_breakdown"]["for_while_loops"] == 2
    # loops contribute one decision each under the zero-or-one-iteration model
    assert entry["decision_points"] == 3  # if + for + while
    assert entry["abstract_path_bound"] == 8


def test_exceptions_boolops_match_comprehensions_counted(tmp_path):
    src = (
        "def stage_y(args):\n"
        "    x = args and args[0] or None\n"
        "    try:\n"
        "        y = int(x)\n"
        "    except ValueError:\n"
        "        y = 0\n"
        "    except TypeError:\n"
        "        y = -1\n"
        "    items = [i for i in range(y) if i % 2 if i % 3]\n"
        "    return items if x else None\n"
    )
    res = _verify_src(tmp_path, "stage_full.py", src)
    bd = res[0]["decision_breakdown"]
    assert bd["bool_shortcircuits"] == 2, "a and b or c -> 2 short-circuit decisions"
    assert bd["exception_handlers"] == 2, "each except handler is a decision point"
    assert bd["comprehension_ifs"] == 2, "comprehension filters are decisions"
    assert bd["comprehension_loops"] == 1
    assert res[0]["paths_input_dependent"] is True, \
        "comprehension iteration is input-length dependent"


def test_recursion_detected_direct_and_indirect():
    units, rec = _analyze(
        "def a(n):\n    return b(n - 1) if n else 0\n"
        "def b(n):\n    return a(n)\n"
        "def selfrec(n):\n    return selfrec(n - 1) if n else 0\n"
        "def plain(x):\n    return x\n"
    )
    assert "a" in rec and "b" in rec, "indirect mutual recursion must be detected"
    assert "selfrec" in rec, "direct recursion must be detected"
    assert "plain" not in rec


def test_flat_module_exact_bound_and_types(tmp_path):
    res = _verify_src(tmp_path, "stage_flat.py",
                      "def stage_flat(args):\n"
                      "    if args:\n"
                      "        return 1\n"
                      "    return 0\n")
    entry = res[0]
    assert entry["paths_input_dependent"] is False
    assert entry["abstract_path_bound"] == 2
    assert isinstance(entry["abstract_path_bound"], int), \
        "mixed-type string sentinel was the LA-1017 cap hack"
    assert entry["path_bound_saturated"] is False
    assert "estimated_paths" not in entry, \
        "the dishonest key is replaced by the labeled abstract bound"


def test_saturation_is_flagged_not_string_capped(tmp_path):
    body = "\n".join("    if args[%d]:\n        pass" % i for i in range(25))
    res = _verify_src(tmp_path, "stage_wide.py",
                      "def stage_wide(args):\n%s\n    return 0\n" % body)
    entry = res[0]
    assert entry["decision_points"] == 25
    assert entry["path_bound_saturated"] is True
    assert entry["abstract_path_bound"] == VerificationDiversityAnalyzer._PATH_BOUND_SATURATION
    assert isinstance(entry["abstract_path_bound"], int)


def test_parse_failure_is_honest_not_crash(tmp_path):
    res = _verify_src(tmp_path, "stage_broken.py", "def broken(:\n")
    assert res[0]["status"] == "parse_failed"
    assert "parse_error" in res[0]


def test_real_tree_analyzes_with_methodology_label():
    an = VerificationDiversityAnalyzer()
    an.stages_dir = os.path.join(ROOT, "scripts", "stages")
    res = an.symbolic_verify()
    assert res, "real stage tree must analyze"
    assert all("measurement_basis" in r for r in res)
    assert all(r["status"] in ("analyzed", "parse_failed") for r in res)
    analyzed = [r for r in res if r["status"] == "analyzed"]
    assert any(r["paths_input_dependent"] for r in analyzed), \
        "real stage modules contain loops; input dependence must surface"
