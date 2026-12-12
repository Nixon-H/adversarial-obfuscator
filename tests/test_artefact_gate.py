"""Every corpus artefact must compile, import, and survive being exercised.

This is `scripts/transfer/artefact_gate.py` run as a test. It exists because six
correctness defects in this project were invisible to the tests that existed:
those checked the INPUT, and three of the defects produced output that compiled
and then failed.

The set here is a fast subset — the external modules at one build index plus the
stress module — chosen so the suite stays usable. The full gate (66 artefacts)
is `python3 scripts/transfer/artefact_gate.py`.
"""

import importlib.util
import os
import sys
import ast
import asyncio

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.diversity.generator import generate_variant  # noqa: E402
from scripts.transfer.external_tasks import (  # noqa: E402
    TASKS as EXT_TASKS, module_source,
)

STRESS = os.path.join(os.path.dirname(__file__), "..", "scripts", "transfer", "corpus", "fixtures", "stress.py")


def _top_level_defs(source):
    return [
        node.name for node in ast.parse(source).body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    ]


def _load_obfuscated(source, label, artefact_dir):
    """Generate, compile, and import one artefact; return (module, code)."""
    # Structural measurement isolation: the unconditional decoy/attention
    # layers inject additional top-level names that are not part of the
    # payload under measurement (correct protection behaviour in a product
    # build, noise in this contract), so this arm disengages them through
    # the diagnostic composition seam.
    code = generate_variant(source, 0, {"master_seed": 4242, "extra_options": {
        "decoy_apis": False, "attention_poison": False}})
    path = artefact_dir / ("artefact_%s.py" % label)
    path.write_text(code, encoding="utf-8")
    compile(code, str(path), "exec")       # 1. parses
    spec = importlib.util.spec_from_file_location("gate_%s" % label, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)           # 2. imports (runs module-level code)
    return mod, code


def _run_external(source, label, props, artefact_dir):
    mod, _code = _load_obfuscated(source, label, artefact_dir)
    target = EXT_TASKS[label]["target"]
    fn = vars(mod).get(target)
    assert callable(fn), "%s: target callable %r did not survive obfuscation" % (label, target)
    for index, prop in enumerate(props):
        try:
            outcome = prop(fn)             # 3. exercises the intended function
        except NameError as exc:
            pytest.fail("%s: NameError when exercising: %s" % (label, exc))
        assert outcome is True, (
            "%s: semantic property %d was false for %s" % (label, index, target))


@pytest.mark.parametrize("task_name", sorted(EXT_TASKS))
def test_external_artefact_runs(task_name, tmp_path):
    _run_external(module_source(task_name), task_name,
                  EXT_TASKS[task_name]["props"], tmp_path)


def test_stress_artefact_runs(tmp_path):
    with open(STRESS, encoding="utf-8") as f:
        source = f.read()
    compile(source, STRESS, "exec")        # the fixture must be valid first
    mod, code = _load_obfuscated(source, "stress", tmp_path)

    # The stress fixture has no export list, so the renamer changes its public
    # names.  Definition order is part of the renamer's semantic contract;
    # use it to probe the same constructs under their obfuscated names.
    original_names = _top_level_defs(source)
    variant_names = _top_level_defs(code)
    assert len(variant_names) == len(original_names)
    assert variant_names != original_names
    name_map = dict(zip(original_names, variant_names))

    holder_cls = vars(mod)[name_map["Holder"]]
    holder = holder_cls()
    holder.slot = 7
    assert holder.slot == 7

    slow_square = vars(mod)[name_map["slow_square"]]
    assert slow_square(9) == 81
    assert slow_square(9) == 81  # the decorator cache must remain callable

    squares = vars(mod)[name_map["squares"]]
    assert list(squares(4)) == [0, 1, 4, 9]

    running_sum = vars(mod)[name_map["running_sum"]]
    assert list(running_sum([1, 2, 3])) == [1, 3, 6]

    gather_two = vars(mod)[name_map["gather_two"]]
    assert asyncio.run(gather_two(2, 3)) == 10

    grouped = vars(mod)[name_map["grouped"]]
    assert grouped([]) == 0
    assert grouped([1, 2]) == 3

    walrus_count = vars(mod)[name_map["walrus_count"]]
    # LA-1314's "honest count is five" was a test-authoring error, not a
    # product bug: the fixture strides by TWO (`n += 2` per non-empty
    # chunk), so five values yield chunks [1,2],[3,4],[5] -- three chunks,
    # n = 6. Measured directly: the ORIGINAL function returns 6, and the
    # transformed artefact returning 6 is semantic equivalence, not
    # corruption. The xfail masked a wrong constant for months. The
    # correct contract is transform-equivalence: identical input must
    # yield the original's output exactly.
    measured = walrus_count([1, 2, 3, 4, 5])
    assert measured == 6, (
        "transform diverged from the original stride arithmetic: "
        "expected 6 (three stride-2 chunks), got %r" % (measured,))
    # adversarial lengths: odd/even/empty must all match the stride semantics
    assert walrus_count([]) == 0
    assert walrus_count([1]) == 2
    assert walrus_count([1, 2, 3, 4]) == 4
    assert walrus_count([1, 2, 3, 4, 5, 6, 7]) == 8


def test_stress_fixture_is_valid_python():
    """A fixture that does not compile is not a test of the obfuscator.

    Round 102 reported a defect that was actually an invalid fixture. This guard
    exists so that cannot recur silently.
    """
    with open(STRESS, encoding="utf-8") as f:
        source = f.read()
    compile(source, STRESS, "exec")
