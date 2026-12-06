#!/usr/bin/env python3
"""Verify Advanced Protection components are genuinely available.

LA-1029: the previous check imported ten hard-coded modules and reported
all advanced protection as "available" -- conflating importability with
protection availability.  It did not inspect interfaces, instantiate
anything, validate configuration, check pipeline wiring, or cover most
protection modules, and any non-ImportError runtime exception aborted the
whole check.

This verifier performs LAYERED verification per component and reports the
layers honestly instead of collapsing them into one boolean:

  importable   the module imports; ANY exception is captured and reported
               (one broken component never aborts the rest)
  interface    the public symbols the pipeline depends on exist with the
               expected kind (class or callable)
  probe        a component class instantiates with deterministic trivial
               arguments, or the module is honestly reported as
               function-based (no instantiation surface)
  config       the feature flag resolution of the shipped configuration,
               computed through the canonical shadow_config layer
  wiring       textual evidence that the build pipeline references the
               module (scripts/build.py or scripts/stages/*)

The verdict logic is meaning-bearing: a component whose feature is ENABLED
in the shipped configuration but whose module fails the import/interface
layers is a genuine protection-availability failure.  Components whose
features are disabled report consistently.  Coverage is stated honestly:
the output enumerates which protection-bearing modules in the tree this
check does NOT cover rather than implying total coverage.
"""

import importlib
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Declarative verification surface: the advanced-protection feature table
# mapped to the modules that implement each feature, the public symbols
# the pipeline depends on, and -- where a component exposes an
# instantiable class -- a deterministic trivial-argument probe.
# feature=None means the module is part of a compound feature (the vm trio).
COMPONENT_SPEC = [
    {"feature": "classification", "module": "obfuscator.classification",
     "symbols": {"extract_decorations": "callable"}},
    {"feature": "provenance_removal", "module": "obfuscator.provenance",
     "symbols": {"scan_error_messages": "callable"}},
    {"feature": "dataflow_obfuscation", "module": "obfuscator.dataflow",
     "symbols": {"AffineStateEncoder": "class"},
     "probe": {"class": "AffineStateEncoder", "args": [b"\x00" * 16]}},
    {"feature": "adversarial", "module": "obfuscator.adversarial",
     "symbols": {"inject_adversarial_code": "callable"}},
    {"feature": "replay_poison", "module": "obfuscator.replay_poison",
     "symbols": {"inject_entropy_branches": "callable"}},
    {"feature": "timing_traps", "module": "obfuscator.timing_traps",
     "symbols": {"inject_timing_checks": "callable"}},
    {"feature": "speculative_traps", "module": "obfuscator.speculation_obfuscation",
     "symbols": {"SpeculationObfuscator": "class"},
     "probe": {"class": "SpeculationObfuscator", "args": []}},
    {"feature": "watermark", "module": "irgen.watermark",
     "symbols": {"BCHCode": "class"},
     "probe": {"class": "BCHCode", "args": []}},
    {"feature": "variant_pool", "module": "irgen.variant_pool",
     "symbols": {"VariantPool": "class"},
     "probe": {"class": "VariantPool", "args": [0]}},
    {"feature": "semantic_fragmentation", "module": "irgen.fragmentation",
     "symbols": {"AlgorithmAnalyzer": "class"},
     "probe": {"class": "AlgorithmAnalyzer", "args": []}},
    {"feature": "jit_templates", "module": "irgen.jit_template",
     "symbols": {"_advanced_protection_enabled": "callable"}},
    {"feature": "mutation", "module": "irgen.mutation",
     "symbols": {"generate_opcode_map": "callable", "remap_bytecode": "callable"}},
    {"feature": "bitslice", "module": "irgen.bitslice",
     "symbols": {"BitSliceCompiler": "class"},
     "probe": {"class": "BitSliceCompiler", "args": []}},
    {"feature": "chaff_circuits", "module": "irgen.chaff_circuits",
     "symbols": {"ChaffCircuitGenerator": "class"},
     "probe": {"class": "ChaffCircuitGenerator", "args": [0]}},
    {"feature": "microjit", "module": "irgen.microjit",
     "symbols": {"MicroJITEngine": "class"},
     "probe": {"class": "MicroJITEngine", "args": [0]}},
    {"feature": "oram", "module": "irgen.oram",
     "symbols": {"generate_oram_config": "callable"}},
    {"feature": "port_entangle", "module": "irgen.port_entangle",
     "symbols": {"PortEntanglementPass": "class"},
     "probe": {"class": "PortEntanglementPass", "args": []}},
    {"feature": "tee", "module": "irgen.tee_partition",
     "symbols": {"generate_tee_config": "callable"}},
    {"feature": "vm_isa", "module": "vm.vm_isa",
     "symbols": {"VMOpcode": "class", "VMInstruction": "class"}},
    {"feature": "vm_isa", "module": "vm.bytecode_compiler",
     "symbols": {"_validate_encryption_inputs": "callable"}},
    {"feature": "vm_isa", "module": "vm.interpreter",
     "symbols": {"VMInterpreter": "class"},
     "probe": {"class": "VMInterpreter", "args": [b"\x00"]}},
    {"feature": "ephemeral_isa", "module": "vm.ephemeral_isa",
     "symbols": {"encode_instruction": "callable", "decode_instruction_length": "callable"}},
]

def _resolve_config_features() -> dict:
    """Resolve the shipped configuration through the canonical layer.

    Returns {feature_key: bool|None} -- True/False as resolved, None when
    absent from every table.  Resolution failure (missing/broken config)
    yields an empty dict and is reported by the caller.
    """
    try:
        import shadow_config
    except Exception:
        return {}
    try:
        cfg_path = os.path.join(ROOT, "config", "default.json")
        with open(cfg_path, encoding="utf-8") as fh:
            cfg = json.load(fh)
    except Exception:
        return {}
    resolved = {}
    features = set()
    for spec in COMPONENT_SPEC:
        if spec["feature"]:
            features.add(spec["feature"])
    for feature in sorted(features):
        try:
            resolved[feature] = shadow_config.feature_enabled(cfg, feature, default=None)
        except Exception:
            resolved[feature] = None
    try:
        resolved["__master__"] = shadow_config.advanced_protection_enabled(cfg)
    except Exception:
        resolved["__master__"] = None
    return resolved


def _pipeline_wiring_evidence(module: str) -> bool:
    """Textual evidence the build pipeline references the module."""
    needles = (module, module.replace("/", "."), module.split(".")[-1])
    search_roots = [
        os.path.join(ROOT, "scripts", "build.py"),
    ]
    stages = os.path.join(ROOT, "scripts", "stages")
    if os.path.isdir(stages):
        for fname in os.listdir(stages):
            if fname.endswith(".py"):
                search_roots.append(os.path.join(stages, fname))
    for path in search_roots:
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            continue
        if any(n in text for n in needles):
            return True
    return False


def verify_component(spec: dict) -> dict:
    """Run the layered verification for one component.  Never raises."""
    row = {
        "module": spec["module"],
        "feature": spec["feature"],
        "importable": False,
        "interface": "unchecked",
        "probe": "unchecked",
        "wiring": False,
        "detail": "",
    }
    # Layer 1: importability with TOTAL exception capture -- a component
    # raising anything at import time is unavailable, and one broken
    # component must never abort verification of the rest (LA-1029).
    try:
        mod = importlib.import_module(spec["module"])
        row["importable"] = True
    except Exception as exc:
        row["detail"] = "import raised %s: %s" % (type(exc).__name__, exc)
        row["interface"] = "not-checkable"
        row["probe"] = "not-checkable"
        row["wiring"] = _pipeline_wiring_evidence(spec["module"])
        return row

    # Layer 2: interface completeness.
    missing = []
    for symbol, kind in spec.get("symbols", {}).items():
        obj = getattr(mod, symbol, None)
        if obj is None:
            missing.append(symbol)
        elif kind == "class" and not isinstance(obj, type):
            missing.append("%s(not-a-class)" % symbol)
        elif kind == "callable" and not callable(obj):
            missing.append("%s(not-callable)" % symbol)
    row["interface"] = "complete" if not missing else "missing: %s" % ",".join(missing)

    # Layer 3: instantiation probe or honest function-based scoping.
    probe = spec.get("probe")
    if probe is None:
        row["probe"] = "function-based module"
    else:
        cls = getattr(mod, probe["class"], None)
        if cls is None:
            row["probe"] = "probe class absent"
        else:
            try:
                cls(*probe.get("args", []))
                row["probe"] = "instantiated"
            except Exception as exc:
                row["probe"] = "instantiation raised %s" % type(exc).__name__

    # Layer 4: pipeline wiring evidence.
    row["wiring"] = _pipeline_wiring_evidence(spec["module"])
    return row


def verify() -> bool:
    """Layered verification of the advanced-protection component surface."""
    config_resolution = _resolve_config_features()
    master = config_resolution.get("__master__")
    print("advanced_protection master gate: %s" % (
        "enabled" if master is True else "disabled" if master is False else "unresolvable"))

    rows = []
    for spec in COMPONENT_SPEC:
        rows.append(verify_component(spec))

    failures = []
    for row in rows:
        feature = row["feature"]
        enabled = config_resolution.get(feature)
        import_ok = row["importable"]
        iface_ok = row["interface"] == "complete"
        probe_ok = row["probe"] in ("instantiated",
                                    "function-based module")
        state = "AVAILABLE" if (import_ok and iface_ok and probe_ok) else "UNAVAILABLE"
        # Meaning-bearing verdict: a failure only counts when the shipped
        # configuration says the protection should be present.  Unknown
        # resolution (None) treats the feature as expected-present --
        # fail-safe direction for a protection system.
        expected = enabled is not False
        if state == "UNAVAILABLE" and expected:
            failures.append(row)
        print("  %-42s %-11s import=%s interface=%s probe=%s wired=%s config=%s" % (
            row["module"], state, row["importable"], row["interface"],
            row["probe"] if len(str(row["probe"])) <= 40 else str(row["probe"])[:37] + "...",
            row["wiring"], enabled))
        if row["detail"]:
            print("      detail: %s" % row["detail"])

    available = sum(1 for r in rows
                    if r["importable"] and r["interface"] == "complete")
    print("component surface: %d/%d modules import-clean and interface-complete"
          % (available, len(rows)))

    # Coverage honesty: which protection-bearing modules in the tree are
    # NOT part of this verification surface.  The check no longer implies
    # total coverage from a handful of imports.
    covered = {spec["module"] for spec in COMPONENT_SPEC}
    tree_modules = set()
    for pkg in ("obfuscator", "irgen", "vm"):
        pkg_dir = os.path.join(ROOT, pkg)
        if not os.path.isdir(pkg_dir):
            continue
        for fname in os.listdir(pkg_dir):
            if fname.endswith(".py") and not fname.startswith("__"):
                tree_modules.add("%s.%s" % (pkg, fname[:-3]))
    uncovered = sorted(tree_modules - covered)
    print("coverage: %d/%d protection-tree modules verified; %d outside this surface" % (
        len(covered & tree_modules), len(tree_modules), len(uncovered)))
    if uncovered:
        print("  outside surface: %s" % ", ".join(uncovered[:12])
              + (" ..." if len(uncovered) > 12 else ""))

    if failures:
        print("PROTECTION-AVAILABILITY FAILURES in enabled features:")
        for row in failures:
            print("  %s: %s" % (row["module"], row["detail"] or row["interface"]))
        return False
    print("all config-enabled component features are import-clean and interface-complete")
    return True


if __name__ == "__main__":
    success = verify()
    sys.exit(0 if success else 1)
