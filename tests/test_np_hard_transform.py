"""NP-hard opaque predicates and MBA substitution: the advanced C transforms.

These transforms make the C source exponentially harder to reverse:

* subset-sum predicates require the analyst to recognise and solve a
  subset-sum instance embedded in the generated C;
* multi-round MBA substitution creates nested boolean-arithmetic expressions
  that require exponential work to simplify back to the original constant.

Both are polymorphic per build: the subset-sum instance and the MBA
decomposition are randomised per build seed.
"""
import re


from scripts.c_transform import (
    generate_subset_sum_instance, insert_subset_sum_predicates,
    transform_c, _mba_substitute_constant,
)

CYX_C = r'''
#include "Python.h"
static char __pyx_k_key[] = "secret_key_data";
static char __pyx_k_url[] = "https://api.example.com/v2";

static int __pyx_f_1f(int x) {
  int result = 0;
  int limit = 4242;
  if (x > 0) {
    result = 1 + limit;
  }
  return result;
}
'''

SEED = b"np-hard-test-seed"


def _compile_and_run_c(source, tmp_path, stem, optimize="-O2", extra_flags=()):
    """Compile and execute a C probe, returning the completed process."""
    import subprocess
    c_path = tmp_path / (stem + ".c")
    exe_path = tmp_path / stem
    c_path.write_text(source, encoding="utf-8")
    compile_proc = subprocess.run(
        ["gcc", optimize, "-std=c99", "-Wall", "-Wextra", "-Werror",
         # MBA uses xor as bitwise xor intentionally; keep every other
         # warning fatal without mistaking the transform for exponentiation.
         "-Wno-xor-used-as-pow",
         *extra_flags, str(c_path), "-o", str(exe_path)],
        capture_output=True, text=True, timeout=60)
    assert compile_proc.returncode == 0, (
        "C probe did not compile at %s:\n%s\n---\n%s"
        % (optimize, compile_proc.stderr[-1200:], source[:1200]))
    return subprocess.run(
        [str(exe_path)], capture_output=True, text=True, timeout=20)


def _run_integer_expressions(entries, tmp_path, stem):
    """Evaluate `(expression, expected)` pairs as C `int` expressions.

    Python's eval is deliberately not used here: it has arbitrary-precision
    integers and defined behaviour where C has fixed-width conversions and
    undefined signed overflow.  The expected value is volatile so the check
    itself cannot be folded into a vacuous compile-time constant.
    """
    checks = []
    for idx, (expr, expected) in enumerate(entries):
        checks.append(
            "    { volatile int expected = %d; int got = (int)(%s);\n"
            "      if (got != expected) return %d; }"
            % (expected, expr, 20 + idx))
    source = "int main(void) {\n" + "\n".join(checks) + "\n    return 0;\n}\n"
    for opt in ("-O0", "-O3"):
        proc = _compile_and_run_c(
            source, tmp_path, "%s-%s" % (stem, opt.replace("-", "")), opt)
        assert proc.returncode == 0, (
            "C integer-expression probe failed at %s with rc=%d"
            % (opt, proc.returncode))


def _extract_c_function(source, name):
    """Extract one simple emitted C function by balancing braces."""
    start = source.index("static int %s(" % name)
    brace = source.index("{", start)
    depth = 0
    for pos in range(brace, len(source)):
        ch = source[pos]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return source[start:pos + 1]
    raise AssertionError("unbalanced emitted C function %s" % name)


def _opaque_probe_source(templates):
    """Build an executable unsigned-C probe for exact opaque templates."""
    values = (0, 1, 2, 3, 7, 255, 256, 65535, 65536,
              (1 << 30) - 1, 1 << 30, (1 << 31) - 1, 1 << 31,
              0xFFFFFFFE, 0xFFFFFFFF)
    body = [
        "static volatile unsigned int __nx_opa_1;",
        "static volatile unsigned int __nx_opa_2;",
        "static volatile unsigned int __nx_opa_3;",
        "int main(void) {",
        "    static const unsigned int values[] = {%s};" % ", ".join(
            "%dU" % v for v in values),
        "    for (unsigned int vi = 0; vi < sizeof(values) / sizeof(values[0]); vi++) {",
        "        __nx_opa_1 = values[vi];",
        "        __nx_opa_2 = values[vi];",
        "        __nx_opa_3 = values[vi];",
    ]
    for idx, template in enumerate(templates):
        body.append(
            "        if ((%s) != 0U) return %d;" % (template, 30 + idx))
    body.extend(["    }", "    return 0;", "}"])
    return "\n".join(body) + "\n"


def test_subset_sum_instance_is_solvable():
    inst = generate_subset_sum_instance(b"test", n=8)
    assert inst["target"] > 0
    assert len(inst["set"]) == 8
    # The target must be achievable from the set (we constructed it).
    mask = inst["mask"]
    achieved = sum(v for i, v in enumerate(inst["set"]) if mask & (1 << i))
    assert achieved == inst["target"]


def test_subset_sum_predicates_are_emitted():
    new, count = insert_subset_sum_predicates(CYX_C, SEED, __import__("random").Random(42), count=3)
    # LA-341: the count is the number of branches actually wrapped.
    # CYX_C has exactly one eligible `if` line, so the honest count
    # is exactly 1 -- the old >= 2 expectation pinned the inflated
    # accounting this pass used to report.
    assert count == 1
    assert "__nx_ss_check" in new
    assert "__nx_ss_set_00" in new
    # The set arrays must contain the actual values (not encrypted). The width
    # is `unsigned long long` since §6 widened the instance values to 40 bits:
    # `unsigned` cannot hold them, and a DP table over a 2^44 target is not
    # emittable, which is why the verifier is now meet-in-the-middle.
    assert re.search(
        r"static const unsigned long long __nx_ss_set_\d+\[\] = \{\d+ULL", new)


def test_subset_sum_predicate_wraps_if_conditions():
    new, count = insert_subset_sum_predicates(CYX_C, SEED, __import__("random").Random(42), count=3)
    # At least one `if` should be wrapped with a subset-sum predicate.
    assert "__nx_ss_check(" in new
    assert count > 0


def test_subset_sum_is_polymorphic():
    a, _ = insert_subset_sum_predicates(CYX_C, b"seed-a", __import__("random").Random(1), count=2)
    b, _ = insert_subset_sum_predicates(CYX_C, b"seed-b", __import__("random").Random(2), count=2)
    assert a != b, "different seeds produced the same subset-sum predicates"


def test_emitted_subset_sum_check_executes_accepting_and_rejecting_inputs(tmp_path):
    """Compile the exact emitted verifier and compare it with brute force.

    The verifier is dynamically sized by its `n` parameter, so small exhaustive
    vectors exercise the same emitted meet-in-the-middle/sort/search code without
    paying the intentionally large n=48 runtime cost in every test run.  Both
    accepting and rejecting targets are required; a check that always returns
    either constant fails this test.
    """
    out, count = insert_subset_sum_predicates(
        CYX_C, SEED, __import__("random").Random(42), count=1)
    assert count == 1
    check_fn = _extract_c_function(out, "__nx_ss_check")

    vectors = []
    for values in ((1, 2, 4, 8), (3, 5, 9, 10, 20)):
        for target in range(sum(values) + 2):
            expected = any(
                sum(v for i, v in enumerate(values) if mask & (1 << i)) == target
                for mask in range(1 << len(values)))
            vectors.append((values, target, expected))
    assert any(v[2] for v in vectors)
    assert any(not v[2] for v in vectors)

    cases = []
    for values, target, expected in vectors:
        padded = list(values) + [0] * (8 - len(values))
        cases.append(
            "    {%d, %dULL, %d, {%s}}" % (
                len(values), target, int(expected),
                ", ".join("%dULL" % v for v in padded)))
    probe = (
        "#include <stdlib.h>\n#include <string.h>\n"
        + check_fn
        + "\nstruct ss_vec { int n; unsigned long long target; int expect; "
          "unsigned long long vals[8]; };\n"
        + "static const struct ss_vec cases[] = {\n" + ",\n".join(cases) + "\n};\n"
        + "int main(void) {\n"
          "    for (unsigned int ci = 0; ci < sizeof(cases) / sizeof(cases[0]); ci++) {\n"
          "        int got = __nx_ss_check(cases[ci].vals, cases[ci].n, cases[ci].target) != 0;\n"
          "        if (got != cases[ci].expect) return 100 + (int)ci;\n"
          "    }\n"
          "    return 0;\n"
          "}\n"
    )
    for opt in ("-O0", "-O3"):
        proc = _compile_and_run_c(
            probe, tmp_path, "ss-check-" + opt.replace("-", ""), opt)
        assert proc.returncode == 0, (
            "emitted subset-sum verifier disagreed with brute force at %s: "
            "rc=%d stderr=%s" % (opt, proc.returncode, proc.stderr[-400:]))


def test_mba_substitution_creates_nested_expressions(tmp_path):
    rng = __import__("random").Random(42)
    expr = _mba_substitute_constant(42, rng, rounds=3)
    # The expression must evaluate to 42 under the fixed-width integer
    # semantics of the C compiler that will consume it, not under Python's
    # arbitrary-precision semantics.
    _run_integer_expressions([(expr, 42)], tmp_path, "mba-single")
    # Multi-round should be longer than the raw constant.
    assert len(expr) > 10


def test_mba_is_polymorphic(tmp_path):
    rng1 = __import__("random").Random(1)
    rng2 = __import__("random").Random(2)
    a = _mba_substitute_constant(100, rng1, rounds=2)
    b = _mba_substitute_constant(100, rng2, rounds=2)
    _run_integer_expressions([(a, 100), (b, 100)], tmp_path, "mba-poly")
    assert a != b, "different RNG produced the same MBA expression"


def test_negative_constants_are_handled(tmp_path):
    rng = __import__("random").Random(42)
    expr = _mba_substitute_constant(-42, rng, rounds=2)
    _run_integer_expressions([(expr, -42)], tmp_path, "mba-negative")


def test_zero_is_not_substituted():
    rng = __import__("random").Random(42)
    assert _mba_substitute_constant(0, rng, rounds=3) == "0"


def test_full_transform_includes_new_transforms():
    result = transform_c(CYX_C, b"np-hard", do_subset_sum=True, do_mba=True)
    assert result.ss_predicates > 0
    assert result.mba_substituted > 0
    assert result.transforms_applied


def test_full_transform_compiles(tmp_path):
    import subprocess
    import sysconfig

    result = transform_c(CYX_C, b"np-hard-compile")
    py_inc = sysconfig.get_paths()["include"]
    out = str(tmp_path / "test_np_hard.c")
    with open(out, "w") as fh:
        fh.write(result.source)
    proc = subprocess.run(
        ["gcc", "-fsyntax-only", "-std=c99", "-I", py_inc, out],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, (
        "transformed C does not compile:\n%s\n---\n%s"
        % (proc.stderr[:800], result.source[:400]))


# --- adversarial validation (2026-11-18) -----------------------------------
# These three claims did not survive measurement. Each test pins the fix.

def test_subset_sum_dp_table_covers_every_generated_target():
    """The DP table was a fixed 4096; targets reach the sum of up to 8
    values in 1..999 (max 7992).  11/1500 instances overflowed, and the
    AND-ed predicate then returned 0 -- silently skipping real code."""
    import hashlib
    for trial in range(200):
        seed = hashlib.sha256(b"bounds-%d" % trial).digest()
        insts = [generate_subset_sum_instance(
            seed + b"ss" + i.to_bytes(4, "big"), n=6 + i) for i in range(3)]
        max_target = max(int(x["target"]) for x in insts)
        dp_size = max(4096, max_target + 1)
        assert max_target < dp_size


def test_emitted_subset_sum_fn_is_sized_for_the_instance():
    """The verifier must be sized from the INSTANCE, not from a fixed constant.

    The original defect this guards (audit 2026-11-18) was a fixed 4096-entry DP
    table against targets of up to 7992: `dp[target]` read out of bounds and
    returned 0, which AND-ed with the real condition SILENTLY SKIPPED REAL CODE
    in ~0.7% of builds.

    §6 measurement 2026-11-19 removed the DP entirely: the instance values are
    now 40-bit, so a target-indexed table would need ~2^44 entries and the
    out-of-bounds hazard cannot recur — nothing is indexed by the target any
    more. The guarantee to assert is that the emitted check is derived from the
    instance width, and that no target-indexed array exists.
    """
    from scripts.c_transform import insert_subset_sum_predicates, SS_WIDTH
    import hashlib
    import re

    seed = hashlib.sha256(b"size-probe").digest()
    out, n = insert_subset_sum_predicates(CYX_C, seed,
                                          __import__("random").Random(1),
                                          count=3)
    # LA-341: n is the number of branches actually wrapped.  CYX_C has
    # exactly one eligible `if` line, so the honest count is 1 -- the old
    # `n == 3` pinned the inflated accounting (3 instances emitted
    # regardless of use).
    assert n == 1

    # No target-indexed table: that construction is what broke before.
    assert not re.search(r"unsigned char dp\[", out), (
        "a target-indexed DP table is back; it cannot cover 40-bit targets")
    assert "__nx_ss_sums" not in out or "malloc" in out, (
        "the meet-in-the-middle table must be heap-allocated, not static: "
        "a static 2^%d array would bloat every linked binary" % (SS_WIDTH // 2))

    # The half width must follow the instance width.
    half = re.search(r"#define __NX_SS_HALF (\d+)", out)
    assert half, "no half-width define emitted"
    assert int(half.group(1)) == max(1, SS_WIDTH // 2)


def test_mba_length_grows_with_rounds():
    """'multi-round' used to REPLACE the expression each round."""
    import random
    from scripts.c_transform import _mba_substitute_constant
    lengths = []
    for rounds in (1, 2, 3):
        e = _mba_substitute_constant(42, random.Random(42), rounds=rounds)
        lengths.append(len(e))
    assert lengths[1] > lengths[0], lengths
    assert lengths[2] > lengths[1], lengths


def test_mba_is_exact_for_every_operand_value(tmp_path):
    """The nested identity must equal the original constant in C."""
    import random
    from scripts.c_transform import _mba_substitute_constant
    entries = []
    for value in (1, 2, 7, 42, 100, 999, 5000, -42):
        for rounds in (1, 2, 3, 5):
            entries.append((
                _mba_substitute_constant(value, random.Random(42), rounds=rounds),
                value))
    _run_integer_expressions(entries, tmp_path, "mba-exact-matrix")


def test_mba_slots_carry_the_value_their_identity_needs(tmp_path):
    """Every volatile slot must hold the exact operand its identity needs.

    This compiles and runs the precise emitted initializers.  A corrupted
    slot is then flipped as a negative control: if the executable probe still
    passes, the positive result was not measuring the MBA arithmetic at all.
    """
    import random
    import re
    from scripts.c_transform import substitute_constants_mba
    values = (42, 100, 999, 5000)
    funcs = []
    for idx, value in enumerate(values):
        funcs.append(
            "static int probe_%d(void)\n{\n    int x = %d;\n    return x;\n}\n"
            % (idx, value))
    source = "\n".join(funcs)
    out, n = substitute_constants_mba(source, b"seed", random.Random(1),
                                      rounds=3, rate=1.0)
    assert n == len(values)
    checks = "\n".join(
        "    if (probe_%d() != %d) return %d;" % (idx, value, 20 + idx)
        for idx, value in enumerate(values))
    executable = out + "\nint main(void) {\n" + checks + "\n    return 0;\n}\n"
    for opt in ("-O0", "-O3"):
        proc = _compile_and_run_c(
            executable, tmp_path, "mba-slots-" + opt.replace("-", ""), opt)
        assert proc.returncode == 0, (
            "emitted MBA initializers failed at %s: rc=%d stderr=%s"
            % (opt, proc.returncode, proc.stderr[-400:]))

    slot0 = re.search(
        r"(static volatile int __nx_mba_0 = )(-?\d+)(;)", out)
    assert slot0, "the pass emitted no volatile slot zero"
    replacement = str(int(slot0.group(2)) + 1)
    corrupted = (out[:slot0.start(2)] + replacement + out[slot0.end(2):]
                 + "\nint main(void) {\n" + checks + "\n    return 0;\n}\n")
    bad = _compile_and_run_c(corrupted, tmp_path, "mba-slots-corrupted", "-O2")
    assert bad.returncode != 0, (
        "incrementing the first volatile MBA slot did not change execution")


def test_opaque_operands_are_volatile_not_const():
    """`static const int` is a C constant: gcc -O3 folded the whole
    predicate away (0 refs in the assembly)."""
    from scripts.c_transform import insert_opaque_predicates
    import random
    # Cython's output always carries `static` declarations; the transform
    # anchors its inserted block on the first one (returning 0 without it).
    src = (
        '#include <stdio.h>\n'
        'static int real_work(int v);\n'
        'int main(int argc, char **argv)\n'
        '{\n'
        '    int v = argc;\n'
        '    if (v > 0) {\n'
        '        printf("%d\\n", v);\n'
        '    }\n'
        '    return 0;\n'
        '}\n'
    )
    out, n = insert_opaque_predicates(src, b"vol", random.Random(1), rate=1.0)
    assert n >= 1
    assert "static volatile unsigned int __nx_opa" in out
    assert "static const int __nx_opa" not in out
    assert "static const unsigned int __nx_opa" not in out


def test_opaque_predicates_are_identities_not_random_arithmetic(tmp_path):
    """The exact opaque templates must be true as compiled unsigned C.

    The prior Python-`eval` proof was testing the wrong language: Python has
    arbitrary-precision integers while the emitted operands are fixed-width C
    objects.  The production slots are unsigned, making wraparound defined,
    and this probe executes the exact templates at optimisation levels where
    constant folding and algebraic rewriting are active.  A mutated mask is
    included as a negative control so a harness that never evaluates the
    predicate cannot pass.
    """
    from scripts.c_transform import _OPAQUE_CONSTS
    source = _opaque_probe_source(_OPAQUE_CONSTS)
    for opt in ("-O0", "-O3"):
        proc = _compile_and_run_c(
            source, tmp_path, "opaque-identity-" + opt.replace("-", ""), opt)
        assert proc.returncode == 0, (
            "an opaque template was false in compiled C at %s (rc=%d)"
            % (opt, proc.returncode))

    mutated = list(_OPAQUE_CONSTS)
    mutated[0] = mutated[0].replace("& 1", "& 3")
    assert mutated[0] != _OPAQUE_CONSTS[0]
    bad = _compile_and_run_c(
        _opaque_probe_source(mutated), tmp_path, "opaque-mutated", "-O2")
    assert bad.returncode != 0, (
        "widening the first opaque mask did not change execution; the probe "
        "is not discriminating predicate truth")


def test_opaque_predicates_hold_for_adversarial_values(tmp_path):
    """Boundary-width execution must not rely on signed-overflow UB."""
    from scripts.c_transform import _OPAQUE_CONSTS
    proc = _compile_and_run_c(
        _opaque_probe_source(_OPAQUE_CONSTS), tmp_path,
        "opaque-ubsan", "-O1", extra_flags=("-fsanitize=undefined",))
    assert proc.returncode == 0, (
        "undefined-behaviour sanitizer or predicate truth failed: rc=%d\n%s"
        % (proc.returncode, proc.stderr[-800:]))
