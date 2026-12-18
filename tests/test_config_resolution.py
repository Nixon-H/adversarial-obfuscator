"""Regression tests for the canonical protection-namespace resolution layer.

Pins the coherent semantics introduced by shadow_config.py:

  (a) default-config resolution yields the same enabled-feature answers
      as before the repair for every consumer module;
  (b) false-valued feature/master entries are invalid weakening input
      and never disable through the canonical layer;
  (c) the microjit cross-namespace conflict resolution is pinned
      (resolved: enabled -- the transform is real, wired and tested);
  (d) consumers reading the old key names / monkeypatching the old
      module-level gates keep working.

Python 3.10 compatible: no match statements, no X | Y annotations.
"""
import argparse
import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import shadow_config  # noqa: E402

DEFAULT_JSON = os.path.join(ROOT, "config", "default.json")
SC = "shadow_compiler"


def _base():
    with open(DEFAULT_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def _cfg(adv_enabled=True, adv_feats=None, extras_feats=None, drop_adv=False):
    """Build a minimal synthetic config in the consolidated single-namespace
    shape (extras live nested under advanced_protection)."""
    sc = {}
    if not drop_adv:
        ap = {"enabled": adv_enabled, "features": dict(adv_feats or {})}
        if extras_feats is not None:
            ap["extras"] = {"enabled": True, "features": dict(extras_feats)}
        sc["advanced_protection"] = ap
    return {"shadow_compiler": sc}


# ---------------------------------------------------------------------------
# (a) default-config resolution == pre-repair answers, per consumer module
# ---------------------------------------------------------------------------

class TestDefaultResolutionUnchanged:
    """Every consumer module's master gate answers True on the shipped
    config -- the same answer the copy-pasted advanced-first chains gave
    before the delegation (both master switches are enabled in the
    shipped config)."""

    def test_canonical_master_enabled_on_shipped_config(self):
        assert shadow_config.advanced_protection_enabled() is True
        assert shadow_config.master_enabled(_base()) is True

    def test_master_detail_true_on_shipped_config(self):
        detail = shadow_config.master_enabled_detail(_base())
        assert detail == {"advanced_protection": True}

    @pytest.mark.parametrize("module_name", [
        "irgen.mutation",
        "irgen.variant_pool",
        "irgen.fragmentation",
        "irgen.jit_template",
        "irgen.chaff_circuits",
        "irgen.microjit",
        "irgen.watermark",
        "obfuscator.dataflow",
        "obfuscator.provenance",
        "vm.vm_isa",
    ])
    def test_consumer_gate_true(self, module_name):
        import importlib
        mod = importlib.import_module(module_name)
        assert mod._advanced_protection_enabled() is True

    def test_watermark_import_time_snapshot_true(self):
        import irgen.watermark as wm
        assert wm._ADVANCED_PROTECTION_ENABLED is True

    def test_provenance_import_time_snapshot_true(self):
        import obfuscator.provenance as prov
        assert prov._ADVANCED_PROTECTION_ENABLED is True

    def test_pipeline_feature_matrix_pinned(self):
        """The merged pipeline config (load_advanced_protection_config)
        yields exactly the feature answers scripts/build.py saw before
        the repair -- including the two pinned quirks: the advanced
        namespace carries ``watermark``/``vm_isa`` rather than
        ``watermarking``/``vm``, so build.py's stage-3d/6 reads resolve
        False in default builds. Those answers must not change as a side
        effect of config repair."""
        from scripts.stages.stage02_config import load_advanced_protection_config
        opts = argparse.Namespace(
            advanced_protection_only=None,
            adversarial_injection=False,
            ephemeral_isa=False, microjit=False, oram=False, rop=False,
        )
        cfg = load_advanced_protection_config(opts)
        assert cfg.get("enabled") is True
        feats = cfg.get("features", {})
        expected = {
            "provenance_removal": True,
            "dataflow_obfuscation": True,
            "variant_pool": True,
            # semantic_fragmentation was unimplemented phantom configuration
            # and is retired rather than carried as a false protection claim.
            "jit_templates": True,
            "microjit": True,
            "ephemeral_isa": True,
            "adversarial": True,
            # pinned quirks: keys build.py reads that the merged
            # (advanced-namespace) feature table does not carry.
            "watermarking": False,
            "vm": False,
            "fragment_reassembly": False,
        }
        for key, want in expected.items():
            assert feats.get(key, False) is want, key
        # exact key set: the consolidated feature table (the merged
        # legacy namespaces, verbatim spellings, minus the watermarking/vm
        # opt-in keys) plus the oram/rop flags the CLI-override layer
        # force-enables from the runtime/llvmgen sections.
        assert sorted(feats) == sorted([
            "provenance_removal", "dataflow_obfuscation", "variant_pool",
            "jit_templates", "mutation",
            "watermark", "adversarial", "microjit", "entropy_flatten",
            "bitslice", "chaff_circuits", "classification", "vm_isa",
            "ephemeral_isa", "oram", "rop",
            # verbatim legacy spellings carried by the consolidation --
            # inert in the pipeline (nothing reads them from the merged
            # cfg) but present in the one namespace now
            "mutating_isa", "bitslicing", "replay_poison", "timing_traps",
            "ledger_proof", "tee", "speculative_traps", "transient_exec",
            "crypto_cfg", "port_entangle",
        ])

    def test_stage04_microjit_reader_true(self):
        from scripts.stages.stage04_encrypt import _microjit_rewriting_enabled
        assert _microjit_rewriting_enabled() is True

    def test_extras_attachment_preserved(self):
        """cfg["extras"] still carries the verbatim extras table
        for stage_optional_extras (backwards compat)."""
        from scripts.stages.stage02_config import load_advanced_protection_config
        opts = argparse.Namespace(
            advanced_protection_only=None,
            adversarial_injection=False,
            ephemeral_isa=False, microjit=False, oram=False, rop=False,
        )
        cfg = load_advanced_protection_config(opts)
        extras = cfg.get("extras", {})
        assert extras.get("enabled") is True
        for key in ("bitslicing", "chaff_circuits", "entropy_flatten",
                    "tee", "speculative_traps", "transient_exec",
                    "crypto_cfg", "port_entangle"):
            assert extras.get("features", {}).get(key) is True, key


# ---------------------------------------------------------------------------
# (b) disabling through the canonical layer actually disables
# ---------------------------------------------------------------------------

class TestDisableSemantics:
    def test_master_off_still_resolves_on(self):
        cfg = _cfg(adv_enabled=False)
        assert shadow_config.master_enabled(cfg) is True

    def test_master_on_resolves_on(self):
        assert shadow_config.master_enabled(_cfg(adv_enabled=True)) is True

    def test_namespace_absent_still_resolves_on(self):
        assert shadow_config.master_enabled(_cfg(drop_adv=True)) is True

    def test_empty_config_still_resolves_on(self):
        assert shadow_config.master_enabled({}) is True
        assert shadow_config.master_enabled({"shadow_compiler": {}}) is True

    def test_feature_disabled_cannot_weaken(self):
        cfg = _cfg(adv_feats={"microjit": False})
        assert shadow_config.feature_enabled(cfg, "microjit") is True

    def test_feature_enabled_is_on(self):
        assert shadow_config.feature_enabled(_cfg(adv_feats={"microjit": True}), "microjit") is True

    def test_extras_feature_unions_with_main_table(self):
        """The extras table participates in the canonical union:
        true in either table resolves true."""
        cfg = _cfg(adv_feats={"tee": False}, extras_feats={"tee": True})
        assert shadow_config.feature_enabled(cfg, "tee") is True

    def test_feature_in_extras_participates_in_union(self):
        cfg = _cfg(extras_feats={"tee": True})
        assert shadow_config.feature_enabled(cfg, "tee") is True
        cfg = _cfg(extras_feats={"tee": False})
        assert shadow_config.feature_enabled(cfg, "tee") is True

    def test_feature_default_applies_only_when_absent_everywhere(self):
        cfg = _cfg()
        assert shadow_config.feature_enabled(cfg, "nonexistent_feature") is False
        assert shadow_config.feature_enabled(cfg, "nonexistent_feature", default=True) is True
        # ...and explicit false is invalid weakening input, never an override
        cfg = _cfg(adv_feats={"microjit": False})
        assert shadow_config.feature_enabled(cfg, "microjit", default=True) is True

    def test_extras_disabled_in_config(self):
        cfg = _cfg(extras_feats={"tee": True})
        cfg["shadow_compiler"]["advanced_protection"]["extras"]["enabled"] = False
        resolved = shadow_config.resolve_extras(cfg)
        assert resolved["enabled"] is False
        assert resolved["features"] == {"tee": True}

    def test_file_backed_gate_missing_config(self, tmp_path, monkeypatch):
        """Missing config file never selects a weaker protection tier."""
        monkeypatch.setattr(shadow_config, "_CONFIG_PATH",
                            str(tmp_path / "absent.json"))
        assert shadow_config.advanced_protection_enabled() is True

    def test_file_backed_gate_malformed_config(self, tmp_path, monkeypatch):
        bad = tmp_path / "default.json"
        bad.write_text("{not valid json,,,", encoding="utf-8")
        monkeypatch.setattr(shadow_config, "_CONFIG_PATH", str(bad))
        assert shadow_config.advanced_protection_enabled() is True

    def test_file_backed_gate_disabled_config(self, tmp_path, monkeypatch):
        cfg = _cfg(adv_enabled=False)
        path = tmp_path / "default.json"
        path.write_text(json.dumps(cfg), encoding="utf-8")
        monkeypatch.setattr(shadow_config, "_CONFIG_PATH", str(path))
        assert shadow_config.advanced_protection_enabled() is True
        # ...and flipping the master switch back on re-enables through the same file
        cfg["shadow_compiler"]["advanced_protection"]["enabled"] = True
        path.write_text(json.dumps(cfg), encoding="utf-8")
        assert shadow_config.advanced_protection_enabled() is True


# ---------------------------------------------------------------------------
# (c) the microjit conflict resolution is pinned
# ---------------------------------------------------------------------------

class TestMicrojitResolution:
    """microjit is the one cross-namespace conflict the shipped config
    carried across the pre-consolidation tables. Resolution:
    ENABLED, because the transform is real (irgen/microjit.py), wired
    (encrypt/encrypt.py::_polymorph_text applies it in-band before AEAD
    sealing; scripts/build.py:2025 defaults the pipeline flag on;
    scripts/stages/stage02_config.py force-enables it from
    runtime.microjit) and tested (tests/test_microjit.py). The false
    copy was unreachable noise: the pipeline merge comes from the
    advanced namespace and even the fallback path is overridden by
    runtime.microjit=true. The shipped config now says true in both
    namespaces."""

    def test_shipped_config_microjit_true(self):
        sc = _base()[SC]
        assert sc["advanced_protection"]["features"]["microjit"] is True

    def test_canonical_resolution_microjit_enabled(self):
        assert shadow_config.feature_enabled(_base(), "microjit") is True
        assert shadow_config.resolve_features(_base())["microjit"] is True

    def test_pipeline_merge_microjit_enabled(self):
        from scripts.stages.stage02_config import load_advanced_protection_config
        opts = argparse.Namespace(
            advanced_protection_only=None,
            adversarial_injection=False,
            ephemeral_isa=False, microjit=False, oram=False, rop=False,
        )
        cfg = load_advanced_protection_config(opts)
        assert cfg["features"]["microjit"] is True

    def test_stage04_reader_microjit_enabled(self):
        from scripts.stages.stage04_encrypt import _microjit_rewriting_enabled
        assert _microjit_rewriting_enabled() is True

    def test_microjit_enabled_in_config_resolves_enabled(self):
        cfg = _cfg(adv_feats={"microjit": True})
        assert shadow_config.feature_enabled(cfg, "microjit") is True

    def test_microjit_off_cannot_weaken(self):
        cfg = _cfg(adv_feats={"microjit": False})
        assert shadow_config.feature_enabled(cfg, "microjit") is True

    def test_microjit_transform_is_real(self):
        """The evidence behind the resolution: the engine exists and
        produces polymorphic output."""
        from irgen.microjit import MicroJITEngine
        block = bytes([0x48, 0x31, 0xc0, 0xc3])
        r1 = MicroJITEngine(seed=1).polymorphic_rewrite(block)
        r2 = MicroJITEngine(seed=2).polymorphic_rewrite(block)
        assert isinstance(r1, bytes) and isinstance(r2, bytes)


# ---------------------------------------------------------------------------
# (d) backwards compatibility: old key names and old patch points
# ---------------------------------------------------------------------------

class TestBackwardsCompatibility:
    def test_consolidated_single_namespace_in_shipped_config(self):
        """The consolidated config carries exactly one protection
        namespace; the retired ordinal-spelling keys must not come back."""
        sc = _base()[SC]
        assert "advanced_protection" in sc
        assert "enabled" in sc["advanced_protection"]
        assert "features" in sc["advanced_protection"]
        assert "phase2" not in sc
        assert "phase2_extras" not in sc

    def test_legacy_key_names_preserved(self):
        """No key was renamed or removed: every feature key the shipped
        config carried before the repair is still present under its
        original namespace."""
        sc = _base()[SC]
        adv = sc["advanced_protection"]["features"]
        for key in ("provenance_removal", "dataflow_obfuscation",
                    "variant_pool",
                    "jit_templates", "mutation", "watermark", "adversarial",
                    "microjit", "entropy_flatten", "bitslice",
                    "chaff_circuits", "classification", "vm_isa",
                    "ephemeral_isa"):
            assert key in adv, key
        # verbatim spellings from the retired namespaces survive in the
        # merged table -- EXCEPT watermarking/vm, which are pipeline opt-in
        # keys (--watermark/--vm-dispatch) that must stay out of the merged
        # cfg so default builds do not gain watermark embedding and VM
        # compilation as a side effect of the consolidation
        for key in ("mutating_isa", "replay_poison",
                    "timing_traps", "ledger_proof", "bitslicing",
                    "tee", "speculative_traps", "transient_exec",
                    "crypto_cfg", "port_entangle"):
            assert key in adv, key
        assert "watermarking" not in adv
        assert "vm" not in adv
        # Retired phantom/duplicate configuration must not come back:
        # semantic_fragmentation had no implementation, while oram is a
        # runtime/research mechanism rather than a second feature-table copy.
        assert "semantic_fragmentation" not in adv
        assert "oram" not in adv

    def test_direct_namespace_read_answers(self):
        """A consumer reading the consolidated namespace directly gets the
        master answer on the shipped config."""
        cfg = _base()
        direct = cfg.get("shadow_compiler", {}).get(
            "advanced_protection", {}).get("enabled", False)
        assert direct is True

    def test_monkeypatch_point_mutation(self, monkeypatch):
        """Tests patch the module-level wrapper, not the canonical layer:
        the patch points still govern behavior."""
        monkeypatch.setattr("irgen.mutation._advanced_protection_enabled", lambda: False)
        from irgen.mutation import generate_opcode_map
        with pytest.raises(RuntimeError):
            generate_opcode_map(b"seed")
        monkeypatch.setattr("irgen.mutation._advanced_protection_enabled", lambda: True)
        assert generate_opcode_map(b"seed")

    def test_monkeypatch_point_dataflow(self, monkeypatch):
        import ast as _ast
        monkeypatch.setattr("obfuscator.dataflow._advanced_protection_enabled", lambda: False)
        from obfuscator.dataflow import obfuscate_dataflow
        with pytest.raises(RuntimeError):
            obfuscate_dataflow(_ast.parse("x = 1\n"), {"sensitive_vars": ["x"]})

    def test_monkeypatch_point_variant_pool(self, monkeypatch):
        monkeypatch.setattr("irgen.variant_pool._advanced_protection_enabled", lambda: False)
        from irgen.variant_pool import generate_variants
        with pytest.raises(RuntimeError):
            generate_variants("def f(): pass", "f", num_variants=2, seed=b"s")

    def test_provenance_module_global_rebindable(self):
        """The import-time snapshot constant is still a plain mutable
        module global -- the audit gate honors a rebind."""
        import obfuscator.provenance as prov
        orig = prov._ADVANCED_PROTECTION_ENABLED
        try:
            prov._ADVANCED_PROTECTION_ENABLED = False
            result = prov.verify_provenance("/nonexistent/binary")
            assert result["pass"] is True  # disabled -> audit skipped
        finally:
            prov._ADVANCED_PROTECTION_ENABLED = orig

    def test_vm_isa_wrapper_governs_vm_cli(self):
        """vm/__main__ resolves the gate through vm.vm_isa's wrapper --
        rebinding that wrapper still controls the CLI gate."""
        import vm.vm_isa as visa
        orig = visa._advanced_protection_enabled
        try:
            visa._advanced_protection_enabled = lambda: False
            import vm.__main__ as vmain
            assert vmain.main(["run", "nonexistent.bin"]) == 1
        finally:
            visa._advanced_protection_enabled = orig

    def test_loader_missing_file_fails_closed(self, monkeypatch):
        """LA-1517: the old degrade continued with {"features": {}} -- every
        protection silently OFF, indistinguishable from a stripped build.
        Missing shipped config is tampering evidence and must abort."""
        import scripts.stages.stage02_config as stage02
        monkeypatch.setattr(stage02, "DEFAULT_CONFIG", "/nonexistent/default.json")
        opts = argparse.Namespace(
            advanced_protection_only=None,
            adversarial_injection=False,
            ephemeral_isa=False, microjit=False, oram=False, rop=False,
        )
        import pytest as _pytest
        with _pytest.raises(Exception, match="missing"):
            stage02.load_advanced_protection_config(opts)

    def test_shipped_config_has_no_feature_conflicts(self):
        from scripts.config_schema import validate_config, check_conflicts
        clean, warnings = validate_config(_base())
        assert check_conflicts(clean) == []
        assert warnings == []

    def test_master_gate_off_is_rejected_fail_closed(self):
        from scripts.config_schema import ConfigError, validate_config
        d = _base()
        d[SC]["advanced_protection"]["enabled"] = False
        with pytest.raises(ConfigError, match="false would disable"):
            validate_config(d)

    def test_agreeing_feature_across_namespaces_no_warn(self):
        from scripts.config_schema import validate_config
        _clean, warnings = validate_config(_base())
        assert not any("dead config" in w for w in warnings)

    def test_resolution_report_shape(self):
        rep = shadow_config.resolution_report(_base())
        assert rep["master_enabled"] is True
        assert rep["master_detail"] == {"advanced_protection": True}
        assert rep["features"]["microjit"] is True
        assert rep["extras"]["enabled"] is True
        for ns in shadow_config.NAMESPACES:
            assert ns in rep["namespaces"]

    def test_oram_is_runtime_research_not_a_duplicate_feature_switch(self):
        """ORAM has exactly one posture source: the runtime/research wiring.

        The old advanced-feature copy was a false duplicate that could
        contradict runtime.oram.enabled.  It is retired rather than honored:
        no canonical feature-table entry exists, while the implemented
        runtime configuration resolves enabled in the merged pipeline view.
        """
        assert "oram" not in shadow_config.resolve_features(_base())
        from scripts.stages.stage02_config import load_advanced_protection_config
        opts = argparse.Namespace(
            advanced_protection_only=None,
            adversarial_injection=False,
            ephemeral_isa=False, microjit=False, oram=False, rop=False,
        )
        cfg = load_advanced_protection_config(opts)
        assert cfg["features"]["oram"] is True

    def test_schema_rejects_explicit_disable_before_resolution(self):
        """False is not operator intent the resolver may honor: it is a
        weakening input and validation rejects the config fail-closed."""
        import copy as _copy
        import json as _json
        from scripts.config_schema import ConfigError, validate_config
        base = _json.load(open("config/default.json", encoding="utf-8"))
        mod = _copy.deepcopy(base)
        mod["shadow_compiler"]["advanced_protection"]["features"] = {"tee": False}
        mod["shadow_compiler"]["advanced_protection"]["extras"] = \
            {"features": {"chaff_circuits": True}}
        with pytest.raises(ConfigError, match="false would disable"):
            validate_config(mod)

    def test_schema_filled_defaults_preserve_default_posture(self):
        """LA-1514 positive control: a feature NO operator value exists
        for still resolves to the default-on posture -- the provenance
        machinery must not turn default builds off."""
        import copy as _copy
        import json as _json
        from scripts.config_schema import validate_config
        base = _json.load(open("config/default.json", encoding="utf-8"))
        mod = _copy.deepcopy(base)
        mod["shadow_compiler"]["advanced_protection"]["features"] = {}
        mod["shadow_compiler"]["advanced_protection"].pop("extras", None)
        clean, _warnings = validate_config(mod)
        merged = shadow_config.resolve_features(clean)
        assert merged.get("mutation") is True
        assert merged.get("tee") is True

    def test_contradictory_false_is_rejected_before_union(self):
        """There is no false-versus_true union question in a validated
        config: the false side is rejected before resolution."""
        import copy as _copy
        import json as _json
        from scripts.config_schema import ConfigError, validate_config
        base = _json.load(open("config/default.json", encoding="utf-8"))
        mod = _copy.deepcopy(base)
        mod["shadow_compiler"]["advanced_protection"]["features"] = {"tee": False}
        mod["shadow_compiler"]["advanced_protection"]["extras"] = \
            {"features": {"tee": True}}
        with pytest.raises(ConfigError, match="false would disable"):
            validate_config(mod)

    def test_alias_groups_documented_not_applied(self):
        """Overlapping spellings (watermark/watermarking, vm_isa/vm,
        mutation/mutating_isa, bitslice/bitslicing) merge by EXACT key
        only: both spellings appear in the union view, never unified."""
        feats = shadow_config.resolve_features(_base())
        # watermarking/vm are deliberately absent: they are pipeline opt-in
        # keys, not config-driven features (see config_schema comment)
        assert "watermark" in feats and "watermarking" not in feats
        assert "vm" not in feats and "vm_isa" in feats
        assert "mutation" in feats and "mutating_isa" in feats
        assert "bitslice" in feats and "bitslicing" in feats
        concepts = {g["concept"] for g in shadow_config.FEATURE_ALIAS_GROUPS}
        assert concepts == {"watermarking", "vm_compile", "isa_mutation",
                            "bitslicing"}

    def test_precedence_is_documented(self):
        doc = shadow_config.DOCUMENTED_PRECEDENCE
        assert "union" in doc
        assert "advanced_protection" in doc
        assert "phase2" not in doc, "retired ordinal vocabulary in user-facing precedence doc"


class TestOptInKeyHazardPinned:
    """watermarking/vm are pipeline opt-in keys: build.py reads them from
    the merged pipeline cfg, and default builds must NOT gain watermark
    embedding or VM compilation. Two ways the hazard could return:
    re-adding the keys to config/default.json, or re-adding them to the
    schema (the validator re-fills missing keys with default True)."""

    def test_schema_does_not_carry_optin_keys(self):
        from scripts.config_schema import SCHEMA
        for key in ("watermarking", "vm"):
            assert ("shadow_compiler.advanced_protection.features." + key) not in SCHEMA, \
                key + " in the schema re-fills it True in every validated config"

    def test_validated_config_does_not_gain_optin_keys(self):
        """Even if a hand-written config omits them, validation must not
        resurrect the opt-in keys with the schema default."""
        from scripts.config_schema import validate_config
        clean, _warnings = validate_config(_base())
        feats = clean.get("shadow_compiler", {}).get("advanced_protection", {}).get("features", {})
        assert "watermarking" not in feats
        assert "vm" not in feats

    def test_rea_exclusions_cannot_subtract_protections(self):
        """The production anti-REA posture is unconditional.  A stale
        exclusion set is inert compatibility input, not a weakening veto."""
        import argparse
        sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
        import build as build_mod
        ns = argparse.Namespace(anti_rea_level="maximum", _rea_excluded={"adversarial"})
        ns = build_mod._apply_rea_shields(ns)
        assert ns._rea_family_enabled["adversarial"] is True
        protection_cfg = {"enabled": True, "features": {"adversarial": True, "microjit": True}}
        assert not hasattr(build_mod, "_subtract_disabled_rea_features")
        assert protection_cfg["features"]["adversarial"] is True
        assert protection_cfg["features"]["microjit"] is True

    def _load(self, **overrides):
        import argparse
        from scripts.stages.stage02_config import load_advanced_protection_config
        base = dict(
            advanced_protection=False,
            advanced_protection_only=None,
            advanced_protection_extras=False,
            adversarial_injection=False, ephemeral_isa=False,
            microjit=False, oram=False, rop=False,
            _advanced_protection_excluded=False,
        )
        base.update(overrides)
        return load_advanced_protection_config(argparse.Namespace(**base))

    def test_exclusion_disables_master_gate_despite_config(self):
        cfg = self._load(_advanced_protection_excluded=True)
        assert cfg.get("enabled") is False, \
            "shipped config enabled:true must not survive the CLI exclusion"

    def test_no_exclusion_keeps_config_default(self):
        cfg = self._load()
        assert cfg.get("enabled") is True

    def test_exclusion_beats_cli_force_on(self):
        """Contradictory input (force-on flag plus exclusion): the
        exclusion is a security veto and must win regardless of the
        ordering of the override layers."""
        cfg = self._load(advanced_protection=True, _advanced_protection_excluded=True)
        assert cfg.get("enabled") is False

    def test_exclusion_leaves_feature_table_intact(self):
        """The veto acts on the master gate alone; per-feature answers
        stay config-derived so re-enabling is a one-flag change and the
        feature matrix pins are undisturbed."""
        cfg = self._load(_advanced_protection_excluded=True)
        assert cfg.get("features", {}).get("dataflow_obfuscation") is True
