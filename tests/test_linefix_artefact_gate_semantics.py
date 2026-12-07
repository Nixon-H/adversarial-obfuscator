"""Regression pins: artefact-gate exercise semantics root fix (2026-12-07).

The pre-fix exercise loop required EVERY artefact-defined callable to
satisfy ALL target properties — incoherent for multi-function modules:
sibling functions violate the target properties by design, decoder
infrastructure rejects plaintext inputs exactly as it should, and
non-target corpus functions crash on target-shaped inputs identically
in the original module.  Measured: 63 of 69 failure records were
harness artefacts; correct pipeline output could not pass at all.

The root-fixed semantics: multiset inclusion of per-function verdict
vectors — every original-module function's verdict vector must appear
in the artefact with at least the same multiplicity.  These tests pin:
  * correct artefacts PASS (including the exact modules that failed
    pre-fix),
  * corrupted targets FAIL,
  * removed/inerted targets FAIL,
  * import failure detection is unchanged,
  * stdout noise from exercised code cannot corrupt the verdict
    protocol (the 'priority_pick JSONDecodeError' misdiagnosis).
"""
import json
import os
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.transfer.artefact_gate import _modules, check_one  # noqa: E402

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_WORKER = (
    "import sys, json; sys.path.insert(0, %r);"
    "from scripts.transfer.artefact_gate import exercise_artefact_worker;"
    "exercise_artefact_worker(sys.argv[1], sys.argv[2])"
) % _REPO


def _verdicts(label, code, timeout=40):
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(code)
        path = f.name
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _WORKER, label, path],
            capture_output=True, text=True, timeout=timeout)
        if proc.returncode != 0:
            return None, proc.stderr.strip().splitlines()[-1][:120]
        return [json.loads(line) for line in proc.stdout.strip().splitlines() if line.strip()], None
    finally:
        os.unlink(path)


def _src(label):
    return {lbl: s for lbl, s, _ in _modules()}[label]


def _fails(verdicts):
    return [v["fail"] for v in verdicts if v.get("fail")]


# ---------------------------------------------------------------- positives

def test_correct_unobfuscated_module_passes():
    """The original module must reproduce its own verdict vectors."""
    verdicts, err = _verdicts("synthetic/sumselected", _src("synthetic/sumselected"))
    assert err is None
    assert not _fails(verdicts)


def test_sibling_violating_props_do_not_fail_correct_artefact():
    """synthetic modules deliberately carry wrong-bounds/off-by-one
    siblings.  Pre-fix these always failed the artefact; the fixed
    semantics accept them because the original module behaves the same."""
    src = _src("synthetic/sumselected")
    # light renaming obfuscation stand-in: rename the module level names
    # mechanically, behaviour unchanged — the gate must accept.
    code = src.replace("def sumselected(", "def zsumsel(")
    verdicts, err = _verdicts("synthetic/sumselected", code)
    assert err is None
    assert not _fails(verdicts)


def test_decoder_infrastructure_shape_mismatch_is_not_failure():
    """corpus/rle_encode was a permanent failure class pre-fix: the
    injected decoder stub rejects plaintext-shaped input with
    'bad string seal' — correct validation behaviour, not corruption.
    The original module's own verdict multiset is what counts."""
    verdicts, err = _verdicts("corpus/rle_encode", _src("corpus/rle_encode"))
    assert err is None
    assert not _fails(verdicts)


def test_printing_functions_do_not_corrupt_verdict_protocol():
    """A module whose non-target functions print during exercise (the
    priority_pick `_demo` 'unknown op' class) must produce parseable
    verdicts — stdout noise is swallowed inside the child."""
    src = (
        "def target(xs):\n"
        "    return sorted(xs)\n"
        "def noisy(xs):\n"
        "    print('unknown op')\n"
        "    return None\n"
    )
    # exercise against priority_pick-shaped props is irrelevant; use a
    # module whose props reach generic callables — simplest direct check:
    # the worker output must parse as JSON lines.
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False) as f:
        f.write(src)
        path = f.name
    try:
        proc = subprocess.run(
            [sys.executable, "-c", _WORKER, "stress/nope", path],
            capture_output=True, text=True, timeout=30)
    finally:
        os.unlink(path)
    assert proc.returncode == 0
    lines = [line for line in proc.stdout.strip().splitlines() if line.strip()]
    # every line must be valid JSON — pre-fix 'unknown op' broke the parse
    for line in lines:
        json.loads(line)


# ---------------------------------------------------------------- negatives

def test_corrupted_target_is_detected():
    src = _src("synthetic/sumselected")
    corrupted = src.replace("total += v", "total += v + 1", 1)
    assert corrupted != src
    verdicts, err = _verdicts("synthetic/sumselected", corrupted)
    assert err is None
    fails = _fails(verdicts)
    assert fails, "corrupted target must not pass"
    assert any("verdict vector" in f or "target-corruption" in f for f in fails)


def test_inerted_target_is_detected():
    src = _src("synthetic/sumselected")
    inert = src.replace("def sumselected(values, lo, hi):\n",
                        "def sumselected(values, lo, hi):\n    return None\n", 1)
    assert inert != src
    verdicts, err = _verdicts("synthetic/sumselected", inert)
    assert err is None
    assert _fails(verdicts), "target returning None must not pass"


def test_missing_target_function_is_detected():
    """Removing the target outright removes its all-pass vector."""
    src = _src("synthetic/sumselected")
    # keep only the siblings: drop the first def block
    idx = src.index("\ndef ")
    rest = src[idx + 1:]
    verdicts, err = _verdicts("synthetic/sumselected", rest)
    assert err is None
    assert _fails(verdicts), "module missing the target must not pass"


def test_check_one_import_failure_still_detected():
    """compile/import failure detection is unchanged by the exercise
    semantics fix: a module raising at import must fail."""
    code = "raise RuntimeError('boom at import')\n"
    with tempfile.TemporaryDirectory() as workdir:
        fails = check_one("synthetic/sumselected", code, None, 0, workdir)
    assert fails, fails
    assert any("fails at import" in f or "exercise" in f for f in fails), fails


def test_check_one_syntax_failure_still_detected():
    with tempfile.TemporaryDirectory() as workdir:
        fails = check_one("synthetic/sumselected", "def broken(:\n", None, 0, workdir)
    assert fails and "does not compile" in fails[0]


def test_correct_artefact_passes_check_one_end_to_end():
    """End-to-end through the parent's subprocess protocol: the exact
    unobfuscated module passes with zero failures."""
    with tempfile.TemporaryDirectory() as workdir:
        fails = check_one("synthetic/sumselected", _src("synthetic/sumselected"),
                          None, 0, workdir)
    assert fails == [], fails


def test_documented_sampling_limit():
    """Honesty pin: verdict vectors are behavioural fingerprints THROUGH
    THE PROP LENS.  A corruption invisible to every prop (wrong answer
    the props never sample) is undetectable by ANY property-based gate —
    the props are the specification.  This test documents the boundary
    rather than pretending it does not exist: sibling corruption that
    keeps every prop verdict at False is accepted, because the original
    sibling also fails those props."""
    src = _src("synthetic/sumselected")
    if "total = 1" in src:
        worse = src.replace("total = 1", "total = 2", 1)
        verdicts, err = _verdicts("synthetic/sumselected", worse)
        assert err is None
        # both versions fail the props identically — indistinguishable
        # through the prop lens; documented, not hidden.
        assert not _fails(verdicts)
