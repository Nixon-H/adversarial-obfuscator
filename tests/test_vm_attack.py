"""Tests for the VM-dispatcher recovery attack (v2.0, T_VM_table).

Gate-keeping tests assert extractor soundness (self-decode == 1.0);
the cross-seed transfer NUMBERS belong to the experiment run, not to
tests (anti-tuning: tests must pass regardless of measured T).
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from obfuscator.vm_dispatch import virtualize_source
from scripts.transfer import vm_attack as V

TOY = (
    "def f(n):\n"
    "    a = 0\n"
    "    for i in range(n):\n"
    "        a = a + i\n"
    "    return a\n"
)


def _virt(seed, family):
    code, stats = virtualize_source(TOY, seed=seed, family=family)
    assert stats.get("virtualized", 0) >= 1
    return code


def test_self_decode_is_one_both_families():
    """Positional self-decode must be perfect; extraction completeness is
    honestly surfaced (LA-951).  Current emissions produce branch shapes
    the role matcher does not yet cover (LA-950 scope), so the status is
    "partial-map" until matcher coverage closes the gap -- the pre-fix
    "ok" assertion pinned vacuous success over an incomplete map."""
    for fam in ("a", "b"):
        for seed in (11, 22):
            src = _virt(seed, fam)
            s, npos, ntot, reason = V.self_score(src)
            assert reason in ("ok", "partial-map"), (fam, seed, reason)
            assert s == 1.0, (fam, seed, s)
            assert npos > 0 and ntot >= 1
            # partial-map honesty: extraction must surface the gap
            ext = V.extract(src)
            if reason == "partial-map":
                assert ext["unmatched_total"] > 0
                assert ext["partial_map"] is True


def test_cross_seed_below_self():
    a = _virt(11, "a")
    b = _virt(22, "a")
    ea = V.extract(a)
    assert ea["ok"]
    s, na, nt, npos = V.decode_score(b, ea)
    assert s is not None and npos > 0
    assert s < 1.0  # distinct permutations must disagree somewhere


def test_cross_family_decodes_at_chance():
    a = _virt(11, "a")
    b = _virt(11, "b")
    ea = V.extract(a)
    assert ea["ok"]
    s, na, nt, npos = V.decode_score(b, ea)
    assert s is not None
    assert s < 0.5


def test_align_matches_same_function_only():
    a = _virt(11, "a")
    b = _virt(22, "a")
    ea, eb = V.extract(a), V.extract(b)
    assert ea["ok"] and eb["ok"]
    pairs, missed = V.align(ea, eb)
    assert len(pairs) == len(eb["functions"])  # toy: single function
    # A different function (extra MUL op) must not align.
    toy2 = TOY.replace("a = a + i", "a = a * i + 1")
    other, st = virtualize_source(toy2, seed=99, family="a")
    assert st.get("virtualized", 0) >= 1
    eo = V.extract(other)
    assert eo["ok"]
    # LA-948: alignment is artifact-observable (name) now; returns tuple.
    # A same-named function aligns -- the attacker genuinely possesses
    # the name -- and protection must show in the DECODE, not alignment.
    pairs_o, missed_o = V.align(ea, eo)
    assert isinstance(pairs_o, dict) and isinstance(missed_o, list)
    s_other, _, _, _ = V.decode_score(other, ea)
    assert s_other is not None and s_other < 1.0, \
        "a different-bodied function must decode imperfectly"


def test_no_vm_source_excluded():
    ext = V.extract("def g(x):\n    return x + 1\n")
    assert ext["ok"] is False and ext["reason"] == "no-vm-functions"
    s, na, nt, npos = V.decode_score(
        "def g(x):\n    return x + 1\n", {"ok": True, "functions": {}})
    assert s is None and npos == 0


def test_committed_calc_builds_pass_gate():
    """LA-1326: validate the evidence inventory through its experiment
    manifest rather than a magical hard-coded count of 18 files."""
    import glob
    import json
    base = os.path.join(os.path.dirname(__file__), "..", "docs",
                        "research", "h0h5-results", "calc")
    manifest = json.load(open(os.path.join(base, "experiment.json"), encoding="utf-8"))
    per_arm = manifest["n_per_arm"]
    expected = {
        "h%d_%d.py" % (arm, replicate)
        for arm in (3, 4, 5) for replicate in range(per_arm)
    }
    files = sorted(glob.glob(os.path.join(base, "h[345]_*.py")))
    assert {os.path.basename(f) for f in files} == expected
    assert files, "no hardened calc evidence artifacts are present"
    for f in files:
        src = open(f, encoding="utf-8").read()
        s, npos, ntot, reason = V.self_score(src)
        assert s is not None and s >= 0.80, (f, s, reason)

def test_masked_const_args_hide_literals():
    # Hardening A4: original integers must not appear as bare table args.
    import ast as _ast
    from obfuscator.vm_dispatch import virtualize_source
    src = "def f(n):\n    a = n + 12345\n    if a > 99999:\n        a = a - 7\n    return a\n"
    code, stats = virtualize_source(src, seed=31, family="a")
    assert stats.get("virtualized", 0) >= 1
    tree = _ast.parse(code)
    bare_ints = []
    for node in _ast.walk(tree):
        if isinstance(node, _ast.Assign) and any(
                isinstance(t, _ast.Name) and t.id == "_code"
                for t in node.targets):
            for elt in node.value.elts:
                if (isinstance(elt, _ast.Tuple) and len(elt.elts) == 2
                        and isinstance(elt.elts[1], _ast.Constant)):
                    bare_ints.append(elt.elts[1].value)
    assert 12345 not in bare_ints and 99999 not in bare_ints and 7 not in bare_ints
    ns = {}
    exec(compile(code, "<t>", "exec"), ns)
    assert ns["f"](10) == 10 + 12345
    assert ns["f"](100000) == 100000 + 12345 - 7


def test_masked_passthrough_types_execute():
    # None/bool/float/str-tuple shapes survive masking exactly.
    from obfuscator.vm_dispatch import virtualize_source
    src = ("def f(n):\n"
           "    a = n\n"
           "    if a:\n"
           "        a = 1.5\n"
           "    else:\n"
           "        a = 0\n"
           "    return a\n")
    for fam in ("a", "b"):
        code, stats = virtualize_source(src, seed=32, family=fam)
        assert stats.get("virtualized", 0) >= 1, fam
        ns = {}
        exec(compile(code, "<t>", "exec"), ns)
        assert ns["f"](0) == 0, fam
        assert ns["f"](5) == 1.5, fam
