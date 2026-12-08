"""Regression tests for shard-B2 build-phase security/logic fixes.

Covers:
- phase03 cross-compile: Windows .exe binary no longer reported missing
- phase11 cfg_mutation / phase07 watermark+vm_compile / phase13 ssa_mutation:
  NixonIRParser API misuse that silently killed the features
- synthesis optimizer knapsack size-budget scaling mismatch
- synthesis prerequisite inverse-flag (skip_*) semantics
- artifacts knowledge_graph_data shape contract with the diagram generator
- stage_confidence fabricated fallback samples
"""

import json
import os

import pytest


# ── stage03_compile: Windows cross-compile binary name ──────────────────

def test_cross_compile_windows_uses_exe_extension(tmp_path, monkeypatch):
    """A successful Windows cross-build must not be reported 'binary not found'."""
    import scripts.stages.stage03_compile as p3

    relay = tmp_path / "relay"
    build = tmp_path / "build"
    triple = "x86_64-pc-windows-gnu"
    bin_dir = relay / "target" / triple / "release"
    bin_dir.mkdir(parents=True)
    (bin_dir / "orbital-relay.exe").write_bytes(b"MZ-fake")
    build.mkdir()

    monkeypatch.setattr(p3, "RELAY_DIR", str(relay))
    monkeypatch.setattr(p3, "BUILD_DIR", str(build))
    monkeypatch.setattr(p3, "run", lambda *a, **k: None)
    monkeypatch.setattr(p3, "log", lambda *a, **k: None)

    results = p3.stage_cross_compile("win")
    assert results[0][1] is True, results
    assert (build / "orbital-relay-win.exe").exists()


def test_cross_compile_linux_extensionless(tmp_path, monkeypatch):
    import scripts.stages.stage03_compile as p3

    relay = tmp_path / "relay"
    build = tmp_path / "build"
    triple = "x86_64-unknown-linux-gnu"
    bin_dir = relay / "target" / triple / "release"
    bin_dir.mkdir(parents=True)
    (bin_dir / "orbital-relay").write_bytes(b"\x7fELF")
    build.mkdir()

    monkeypatch.setattr(p3, "RELAY_DIR", str(relay))
    monkeypatch.setattr(p3, "BUILD_DIR", str(build))
    monkeypatch.setattr(p3, "run", lambda *a, **k: None)
    monkeypatch.setattr(p3, "log", lambda *a, **k: None)

    results = p3.stage_cross_compile("linux")
    assert results[0][1] is True, results
    assert (build / "orbital-relay-linux").exists()


# ── IR fixtures ─────────────────────────────────────────────────────────

def _write_ir(path, extra_block=True):
    blocks = """      %0 = alloca i32
      store i32 %a, ptr %0
      %2 = load i32, ptr %0
      br i1 %2, label %then, label %done
    then:
      %4 = add i32 %2, %2
      ret i32 %4
    done:
      ret i32 %2
""" if extra_block else """      ret i32 0
"""
    path.write_text(
        "module @nixon_module\n"
        "  func @add(%a: i32, %b: i32) -> i32 {\n"
        "    entry:\n" + blocks + "  }\n"
    )
    return str(path)


# ── stage11_cfg_mutation ────────────────────────────────────────────────

def test_cfg_mutation_parses_real_ir_file(tmp_path, monkeypatch):
    """Regression: NixonIRParser() no-arg crashed; no variants were ever written."""
    import scripts.stages.stage11_cfg_mutation as p11

    ir_path = _write_ir(tmp_path / "program.ir")
    monkeypatch.setattr(p11, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p11, "log", lambda *a, **k: None)

    p11.stage_cfg_mutation(ir_path, num_variants=3)
    out = tmp_path / "cfg_mutation_variants.json"
    assert out.exists()
    data = json.loads(out.read_text())
    assert "@add" in data
    assert data["@add"]["num_blocks"] >= 2
    assert len(data["@add"]["orderings"]) == 3
    for ordering in data["@add"]["orderings"]:
        assert sorted(ordering) == list(range(data["@add"]["num_blocks"]))


# ── stage13_ssa_mutation ────────────────────────────────────────────────

def test_ssa_mutation_uses_real_functions_not_example(tmp_path, monkeypatch):
    """Regression: compile_py_to_ir was fed IR text; output was always empty/example."""
    import scripts.stages.stage13_ssa_mutation as p13

    ir_path = _write_ir(tmp_path / "program.ir")
    monkeypatch.setattr(p13, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p13, "log", lambda *a, **k: None)

    pytest.importorskip("irgen.ssa_mutation")
    p13.stage_ssa_mutation(ir_path, num_variants=2)
    out = tmp_path / "ssa_mutation_variants.json"
    assert out.exists()
    data = json.loads(out.read_text())
    assert "example_func" not in data
    assert "@add" in data
    assert data["@add"]["num_instructions"] > 0


# ── phase07 watermark / vm_compile ──────────────────────────────────────

def test_watermark_embedding_produces_metadata(tmp_path, monkeypatch):
    """Regression: dead NixonIRParser parse crashed before watermark generation."""
    import scripts.stages.stage07_advanced_protection as p7
    import irgen.watermark as wm_mod

    ir_path = _write_ir(tmp_path / "program.ir")
    monkeypatch.setattr(p7, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p7, "log", lambda *a, **k: None)
    # the watermark module itself is gated on the advanced-protection
    # config; enable it so the test exercises the phase's own logic
    monkeypatch.setattr(wm_mod, "_ADVANCED_PROTECTION_ENABLED", True)

    p7.stage_watermark_embedding(ir_path, {})
    wm = tmp_path / "watermark_meta.json"
    assert wm.exists(), "watermark metadata was never written"
    data = json.loads(wm.read_text())
    assert data["watermark_hex"]


def test_vm_compile_skips_ir_text_honestly(tmp_path, monkeypatch):
    """IR text input: skip without crash, without writing garbage .vm files."""
    import scripts.stages.stage07_advanced_protection as p7

    ir_path = _write_ir(tmp_path / "program.ir")
    monkeypatch.setattr(p7, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p7, "log", lambda *a, **k: None)

    p7.stage_vm_compile(ir_path, {})
    assert not list(tmp_path.glob("*.vm"))


# LA-274: the stage contract changed from "compile every function to orphan
# sidecars" to "compile classified crown jewels as honestly-labelled
# compilation evidence".  A trivially standard function correctly produces
# NO bytecode now; a crypto-heavy crown jewel must still compile.
_CROWN_JEWEL_SRC = (
    "def decrypt_payload(key, nonce, data):\n"
    "    for round in range(14):\n"
    "        data = bytes(b ^ key[i % 32] for i, b in enumerate(data))\n"
    "        data = data[4:] + data[:4]\n"
    "        key = bytes((b * 7 + 0x6d2b79f5 + i) % 256 for i, b in enumerate(key))\n"
    "    x = 0x9e3779b9\n"
    "    for i in range(len(data)):\n"
    "        x = (x * 33) ^ data[i] ^ nonce[i % 12]\n"
    "    if x == 0xdeadbeef or x == 0xcafebabe or x == 0x1337:\n"
    "        data = data[::-1]\n"
    "    return data, x\n"
)


def test_vm_compile_compiles_python_source(tmp_path, monkeypatch):
    import scripts.stages.stage07_advanced_protection as p7
    import obfuscator.classification as oc

    # a simple compilable function, CLASSIFIED as crown jewel -- the test
    # pins the stage contract (crown jewels compile to bytecode) without
    # depending on classifier scoring internals.
    py_path = tmp_path / "payload.py"
    py_path.write_text("def add(a, b):\n    c = a + b\n    return c\n")
    monkeypatch.setattr(p7, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p7, "log", lambda *a, **k: None)
    monkeypatch.setattr(oc, "classify_functions",
                        lambda src, cfg: {"add": "crown_jewel"})

    pytest.importorskip("vm.bytecode_compiler")
    p7.stage_vm_compile(str(py_path), {})
    vms = list(tmp_path.glob("*.vm"))
    assert vms, "expected VM bytecode output for crown-jewel-classified source"
    assert all(v.stat().st_size > 0 for v in vms)
    manifest = tmp_path / "vm_compile_manifest.json"
    assert manifest.exists(), "honest evidence manifest must be written"


def test_vm_compile_standard_source_produces_no_orphans(tmp_path, monkeypatch):
    import scripts.stages.stage07_advanced_protection as p7

    py_path = tmp_path / "payload.py"
    py_path.write_text("def add(a, b):\n    c = a + b\n    return c\n")
    monkeypatch.setattr(p7, "BUILD_DIR", str(tmp_path))
    monkeypatch.setattr(p7, "log", lambda *a, **k: None)

    pytest.importorskip("vm.bytecode_compiler")
    p7.stage_vm_compile(str(py_path), {})
    vms = list(tmp_path.glob("*.vm"))
    assert not vms, "standard-only source must not produce orphan bytecode"


# ── synthesis: prerequisite inverse-flag semantics ──────────────────────

def test_synthesis_ir_protections_are_selectable():
    """Regression: skip_irgen/skip_llvmgen prereqs made vm/fhe/oram unselectable."""
    from scripts.synthesis.costs import PROTECTION_COSTS
    from scripts.synthesis.engine import optimize_protections

    # LA-897 correctly stops once the requested target is met: the mandatory
    # base set already scores 98, so the old target=95 probe never entered the
    # candidate loop at all.  Isolate the regression instead with a cost table
    # in which the only way past the base score is an IR-dependent protection;
    # selection then proves inverse ``skip_irgen`` prerequisites no longer
    # invalidate the candidate merely because the skip flag is absent.
    base = ["cfg_flatten", "opaque_predicates", "mba_subs",
            "bogus_exceptions", "fragment_strings", "unicode_ids"]
    costs = {name: PROTECTION_COSTS[name] for name in base + ["watermark"]}
    plan = optimize_protections(
        target_security=99.0, max_overhead=400.0, max_size=1e6, costs=costs)
    assert "watermark" in plan.protections, (
        f"IR-dependent protection still unselectable: {plan.protections}")
    assert plan.expected_security_score >= 99.0


def test_skip_prereq_violated_only_when_skip_flag_present():
    from scripts.synthesis.engine import SynthesisEngine, ProtectionCost, ProtectionPlan

    eng = SynthesisEngine()
    eng.load_protection_costs({
        "vm_x": ProtectionCost("vm_x", 10, 1, 1.0, prerequisites=["skip_irgen"]),
    })
    assert eng.check_conflicts(ProtectionPlan(protections=["vm_x"])) == []
    bad = eng.check_conflicts(ProtectionPlan(protections=["vm_x", "skip_irgen"]))
    assert ("vm_x", "skip_irgen") in bad


def test_optimizer_validate_inverse_skip_prereq():
    from scripts.synthesis.optimizer import ProtectionOptimizer
    from scripts.synthesis.engine import ProtectionCost, ProtectionPlan

    opt = ProtectionOptimizer({
        "vm_x": ProtectionCost("vm_x", 10, 1, 1.0, prerequisites=["skip_irgen"]),
    })
    assert opt._validate(ProtectionPlan(protections=["vm_x"])) is True
    assert opt._validate(ProtectionPlan(protections=["vm_x", "skip_irgen"])) is False


def test_positive_prereq_still_required():
    from scripts.synthesis.optimizer import ProtectionOptimizer
    from scripts.synthesis.engine import ProtectionCost, ProtectionPlan

    opt = ProtectionOptimizer({
        "vm": ProtectionCost("vm", 10, 1, 1.0, prerequisites=["obf"]),
        "obf": ProtectionCost("obf", 10, 1, 1.0),
    })
    assert opt._validate(ProtectionPlan(protections=["vm", "obf"])) is True
    assert opt._validate(ProtectionPlan(protections=["vm"])) is False


# ── synthesis: knapsack size budget scaling ─────────────────────────────

def test_knapsack_respects_size_budget_units():
    """Regression: budget scaled *200, costs *100 — size limit was doubled."""
    from scripts.synthesis.optimizer import ProtectionOptimizer
    from scripts.synthesis.engine import ProtectionCost

    costs = {
        # base protections must exist to match constructor expectations
        "cfg_flatten": ProtectionCost("cfg_flatten", 30, 0, 1.0),
        "opaque_predicates": ProtectionCost("opaque_predicates", 20, 0, 1.0),
        "mba_subs": ProtectionCost("mba_subs", 25, 0, 1.0),
        "bogus_exceptions": ProtectionCost("bogus_exceptions", 10, 0, 1.0),
        "fragment_strings": ProtectionCost("fragment_strings", 8, 0, 1.0),
        "unicode_ids": ProtectionCost("unicode_ids", 5, 0, 1.0),
        # two cheap-overhead items each costing +1.0x size
        "big_a": ProtectionCost("big_a", 40, 1, 2.0),
        "big_b": ProtectionCost("big_b", 40, 1, 2.0),
    }
    opt = ProtectionOptimizer(costs)
    plan = opt.optimize_with_knapsack({"max_overhead": 50.0, "max_size": 2.0})
    selected_big = [p for p in plan.protections if p in ("big_a", "big_b")]
    # budget is (2.0-1.0) additive size excess: only ONE +1.0x item fits
    assert len(selected_big) <= 1, f"size budget exceeded: {selected_big}"


# ── artifacts: knowledge_graph_data shape contract ──────────────────────

def test_default_knowledge_graph_feeds_attack_surface_diagram(tmp_path):
    """Regression: string-shaped vectors crashed .get() in the diagram generator."""
    from scripts.artifacts.builder import knowledge_graph_data
    from scripts.artifacts.diagram_generator import generate_attack_surface_diagram

    kg = knowledge_graph_data()
    # LA-1403: the registry is static in-repo data -- empty means broken,
    # not unavailable. Skipping removed exactly the integration evidence
    # this test exists to provide.
    assert kg["attack_vectors"], (
        "ATTACK_VECTORS registry is empty -- the integration this test "
        "verifies has no input")
    out = generate_attack_surface_diagram(kg, str(tmp_path / "attack.mmd"))
    assert "attack_0" in out
    assert os.path.exists(tmp_path / "attack.mmd")


# ── artifacts: verification report normalization helpers ────────────────

def test_tests_passed_summary_shape_with_zero_failures():
    """The summary-shaped test_results must report passed when failed == 0."""
    from scripts.artifacts.builder import _tests_passed
    assert _tests_passed({"total": 5, "passed": 5, "failed": 0}) is True
    assert _tests_passed({"total": 5, "passed": 4, "failed": 1}) is False
    assert _tests_passed({}) is False
    assert _tests_passed({"t1": {"status": "PASS"}, "t2": {"status": "PASS"}}) is True
    assert _tests_passed({"t1": {"status": "FAIL"}}) is False
