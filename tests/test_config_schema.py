"""Config schema validation proofs (fail-closed semantics).

Covers scripts/config_schema.py wired into
scripts/stages/stage02_config.py::load_advanced_protection_config.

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

from scripts.config_schema import (  # noqa: E402
    ConfigError,
    check_conflicts,
    config_leaf_keys,
    load_config_file,
    schema_keys,
    validate_config,
)
import scripts.stages.stage02_config as p2  # noqa: E402

DEFAULT_JSON = os.path.join(ROOT, "config", "default.json")
SC = "shadow_compiler"


def _base():
    with open(DEFAULT_JSON, encoding="utf-8") as fh:
        return json.load(fh)


def _mut(path, value):
    d = _base()
    node = d
    for part in path[:-1]:
        node = node[part]
    node[path[-1]] = value
    return d


def _del(path):
    d = _base()
    node = d
    for part in path[:-1]:
        node = node[part]
    del node[path[-1]]
    return d


def _opts(**kw):
    base = dict(
        advanced_protection=False,
        advanced_protection_only=None,
        advanced_protection_extras=False, adversarial_injection=False,
        ephemeral_isa=False, microjit=False, oram=False, rop=False,
    )
    base.update(kw)
    return argparse.Namespace(**base)


# --- schema completeness ----------------------------------------------------

def test_schema_covers_every_default_json_key():
    """Every leaf in config/default.json has a schema rule.

    New keys cannot slip in unvalidated: add the key to SCHEMA first or
    this test fails.
    """
    with open(DEFAULT_JSON, encoding="utf-8") as fh:
        data = json.load(fh)
    leaves = config_leaf_keys(data)
    assert leaves, "default.json has no leaves?"
    missing = sorted(leaves - schema_keys())
    assert missing == [], "schema gaps: %r" % (missing,)


def test_valid_shipped_config_passes_clean():
    """The shipped default.json validates with zero warnings and round-trips."""
    clean, warnings = load_config_file(DEFAULT_JSON)
    assert warnings == []
    with open(DEFAULT_JSON, encoding="utf-8") as fh:
        assert clean == json.load(fh)


# --- malformed / missing file ------------------------------------------------

def test_malformed_json_raises_config_error(tmp_path):
    """Torn JSON -> ConfigError (clean error, not a raw traceback type)."""
    bad = tmp_path / "default.json"
    bad.write_text("{not valid json,,,", encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        load_config_file(str(bad))
    assert "malformed JSON" in str(excinfo.value)
    assert type(excinfo.value) is ConfigError


def test_missing_file_is_not_a_violation(tmp_path):
    """Absence raises FileNotFoundError (caller degrades); only poison fails."""
    with pytest.raises(FileNotFoundError):
        load_config_file(str(tmp_path / "nonexistent.json"))


def test_top_level_non_dict_rejected():
    with pytest.raises(ConfigError):
        validate_config([1, 2, 3])


def test_missing_shadow_compiler_section_rejected():
    with pytest.raises(ConfigError):
        validate_config({})


# --- unknown keys --------------------------------------------------------------

def test_unknown_keys_warn_and_are_dropped():
    clean, warnings = validate_config(_mut([SC, "evil_feature"], True))
    assert any("evil_feature" in w for w in warnings)
    assert "evil_feature" not in clean[SC]


def test_unknown_nested_keys_warn():
    d = _mut([SC, "runtime", "backdoor"], 1)
    clean, warnings = validate_config(d)
    assert any("backdoor" in w for w in warnings)
    assert "backdoor" not in clean[SC]["runtime"]


def test_unknown_keys_strict_error():
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "evil_feature"], True), strict=True)


def test_unknown_protection_key_fails_closed_even_nonstrict():
    """LA-1548: inside the protection namespace a misspelled feature name
    is a protection silently absent -- `opaque_predicats` reads exactly
    like the real feature while doing nothing. Feature names are
    version-fixed, so there is no same-version forward-compat case."""
    d = _mut([SC, "advanced_protection", "features", "opaque_predicats"], True)
    with pytest.raises(ConfigError, match="protection"):
        validate_config(d)
    # extras subtree is also protection-critical
    d2 = _mut([SC, "advanced_protection", "extras", "features", "microjitt"], True)
    with pytest.raises(ConfigError, match="protection"):
        validate_config(d2)
    # positive control: outside the protection namespace, forward-compat
    # warn-and-drop is preserved
    clean, warnings = validate_config(_mut([SC, "future_cosmetic_key"], 1))
    assert any("future_cosmetic_key" in w for w in warnings)


# --- wrong types ----------------------------------------------------------------

@pytest.mark.parametrize("path,value", [
    ([SC, "encrypt", "cipher"], ["aes-256-ctr"]),       # crypto choice: list
    ([SC, "runtime", "exec_guard"], "yes"),             # gate: str
    ([SC, "runtime", "exec_guard"], ["true"]),          # gate: list
    ([SC, "adversarial_loop", "deobfuscation_threshold"], "all"),  # thr: str
    ([SC, "encrypt", "block_size"], "64"),              # int: str
    ([SC, "encrypt", "block_size"], True),              # int: bool
    ([SC, "adversarial_loop", "evolution_iterations"], 2.5),  # int: float
    ([SC, "stages", "encrypt"], 1),                     # gate: int
    ([SC, "vm", "ephemeral_isa"], "true"),              # gate: str
    ([SC, "adversarial_loop", "history_file"], ["x"]),  # path: list
    ([SC, "seed"], "random"),                           # seed: str
])
def test_wrong_type_security_field_raises(path, value):
    """Security-critical wrong type -> ConfigError, never a silent default."""
    with pytest.raises(ConfigError):
        validate_config(_mut(path, value))


def test_wrong_type_cosmetic_field_defaults_with_warning():
    """Cosmetic wrong type -> repo default + warning (build continues)."""
    clean, warnings = validate_config(_mut([SC, "version"], 123))
    assert clean[SC]["version"] == "2.0.0"
    assert any("version" in w for w in warnings)

    # LA-1547: optimization_level selects generated-code posture -- wrong
    # type now fails closed (security-critical), never silently reverts.
    import pytest as _pytest
    from scripts.config_schema import ConfigError as _CE
    with _pytest.raises(_CE):
        validate_config(_mut([SC, "irgen", "optimization_level"], "high"))


def test_cosmetic_bool_for_int_rejected_as_type_error():
    """True is not 1: bool for an int knob warns + defaults (no silent arm)."""
    clean, warnings = validate_config(
        _mut([SC, "vm", "mutation_level"], True))
    assert clean[SC]["vm"]["mutation_level"] == 3
    assert any("mutation_level" in w for w in warnings)


# --- ranges / enums ---------------------------------------------------------------

@pytest.mark.parametrize("path,value", [
    ([SC, "encrypt", "entropy_flatten", "tolerance"], 5.0),
    ([SC, "encrypt", "entropy_flatten", "tolerance"], -0.5),
    ([SC, "adversarial_loop", "deobfuscation_threshold"], 1.5),
    ([SC, "adversarial_loop", "deobfuscation_threshold"], -0.1),
    ([SC, "encrypt", "block_size"], 0),
    ([SC, "encrypt", "block_size"], -64),
    ([SC, "encrypt", "cipher"], "xor"),          # weaker-than-shipped cipher
    ([SC, "encrypt", "cipher"], "aes-128-cbc"),
    ([SC, "encrypt", "cipher"], "aes-256-ctr"),  # pre-AEAD-migration cipher
    ([SC, "runtime", "tee", "tee_type"], "rot13"),
    ([SC, "irgen", "bitslicing", "word_size"], 12),
    ([SC, "llvmgen", "ollvm_passes"], ["bcf", "evil"]),
    ([SC, "irgen", "chaff_circuits", "num_chaff"], 10 ** 9),
    ([SC, "adversarial_loop", "evolution_iterations"], -3),  # silent skip
    ([SC, "adversarial_loop", "history_file"], ""),          # empty sink
])
def test_out_of_range_security_field_raises(path, value):
    with pytest.raises(ConfigError):
        validate_config(_mut(path, value))


def test_out_of_range_posture_fields_fail_closed():
    """LA-1547: malformed knobs that alter generated code or runtime memory
    are rejected rather than silently clamped into a different posture."""
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "irgen", "optimization_level"], 99))
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "runtime", "scratch_buffer_size"], -1))


def test_non_finite_threshold_rejected():
    """NaN threshold would make (score < NaN) always False -> silent no-evolve."""
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "adversarial_loop",
                              "deobfuscation_threshold"], float("nan")))
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "adversarial_loop",
                              "deobfuscation_threshold"], float("inf")))


# --- missing fields ---------------------------------------------------------------

@pytest.mark.parametrize("path", [
    [SC, "encrypt", "cipher"],
    [SC, "runtime", "exec_guard"],
    [SC, "adversarial_loop", "deobfuscation_threshold"],
])
def test_missing_required_security_field_raises(path):
    with pytest.raises(ConfigError):
        validate_config(_del(path))


def test_missing_optional_applies_default_silently():
    """Missing optional -> repo default, NO warning (debug-level at most)."""
    clean, warnings = validate_config(
        _del([SC, "irgen", "optimization_level"]))
    assert clean[SC]["irgen"]["optimization_level"] == 2
    assert warnings == []

    clean, warnings = validate_config(
        _del([SC, "runtime", "scratch_buffer_size"]))
    assert clean[SC]["runtime"]["scratch_buffer_size"] == 4096
    assert warnings == []


# --- poisoned configs (adversarial conditions) --------------------------------------

def test_poisoned_config_combination():
    """Threshold-as-string + gate-as-list in one file -> ConfigError."""
    d = _base()
    d[SC]["adversarial_loop"]["deobfuscation_threshold"] = "all"
    d[SC]["runtime"]["exec_guard"] = ["true"]
    with pytest.raises(ConfigError):
        validate_config(d)


def test_nested_bomb_under_unknown_key_neutralized():
    """100-deep nesting under an UNKNOWN key is dropped without recursing.

    The walker never descends into unknown subtrees (O(1) depth), so a
    nested bomb there costs one warning, not a RecursionError.
    """
    node = cur = {}
    for _ in range(100):
        cur["zz"] = {}
        cur = cur["zz"]
    d = _base()
    d["shadow_compiler"]["zz_bomb"] = node
    clean, warnings = validate_config(d)
    assert any("unknown config key" in w for w in warnings)
    assert "zz_bomb" not in clean["shadow_compiler"]


def test_parser_depth_bomb_rejected(tmp_path):
    """20k-deep JSON defeats the C parser -> clean ConfigError, no crash."""
    depth = 20000
    bomb = tmp_path / "bomb.json"
    bomb.write_text('{"a":' * depth + "1" + "}" * depth, encoding="utf-8")
    with pytest.raises(ConfigError) as excinfo:
        load_config_file(str(bomb))
    assert "malformed JSON" in str(excinfo.value)
    assert type(excinfo.value) is ConfigError


def test_giant_list_rejected():
    """5000-entry target list -> ConfigError (bomb guard), not a hang."""
    d = _mut([SC, "irgen", "chaff_circuits", "target_functions"],
             ["f%d" % i for i in range(5000)])
    with pytest.raises(ConfigError) as excinfo:
        validate_config(d)
    assert "too long" in str(excinfo.value)


def test_section_as_scalar_rejected():
    """Whole protection section replaced by a scalar -> ConfigError."""
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "stages"], [1, 2, 3]))
    with pytest.raises(ConfigError):
        validate_config(_mut([SC, "runtime"], None))


def test_non_str_list_entries_rejected_for_security_lists():
    d = _mut([SC, "llvmgen", "rop", "target_functions"], ["ok", 123])
    with pytest.raises(ConfigError):
        validate_config(d)


def test_oversized_string_rejected():
    d = _mut([SC, "version"], "v" * 5000)
    # version is cosmetic, but oversized strings are a bomb vector:
    # refused fail-closed regardless of security flag.
    with pytest.raises(ConfigError):
        validate_config(d)


# --- conflicts / dangerous defaults -------------------------------------------------

def test_master_gate_off_fails_closed():
    # A config that turns the master gate off is not a warning case
    # anymore: protection posture is fixed at maximum, so the input is
    # invalid outright rather than accepted-with-a-warning.
    import pytest
    from scripts.config_schema import ConfigError
    d = _base()
    d[SC]["advanced_protection"]["enabled"] = False
    with pytest.raises(ConfigError):
        validate_config(d)


def test_vm_disabled_fails_closed():
    import pytest
    from scripts.config_schema import ConfigError
    d = _base()
    d[SC]["vm"]["enabled"] = False
    assert d[SC]["advanced_protection"]["features"]["vm_isa"] is True
    with pytest.raises(ConfigError):
        validate_config(d)


def test_encrypt_stage_off_fails_closed():
    import pytest
    from scripts.config_schema import ConfigError
    d = _base()
    d[SC]["stages"]["encrypt"] = False
    assert d[SC]["encrypt"]["entropy_flatten"]["enabled"] is True
    with pytest.raises(ConfigError):
        validate_config(d)


def test_zero_threshold_with_loop_enabled_warns():
    d = _base()
    d[SC]["adversarial_loop"]["deobfuscation_threshold"] = 0.0
    clean, warnings = validate_config(d)
    assert any("never" in w and "evolution" in w for w in warnings)


def test_zero_tolerance_with_flatten_enabled_warns():
    d = _base()
    d[SC]["encrypt"]["entropy_flatten"]["tolerance"] = 0.0
    clean, warnings = validate_config(d)
    assert any("chaff" in w for w in warnings)


def test_absolute_history_file_warns():
    d = _base()
    d[SC]["adversarial_loop"]["history_file"] = "/tmp/evil_history.json"
    clean, warnings = validate_config(d)
    assert any("absolute" in w for w in warnings)


def test_dangling_adversarial_tuning_fails_closed():
    import pytest
    from scripts.config_schema import ConfigError
    d = _base()
    d[SC]["adversarial_loop"]["enabled"] = False
    d[SC]["adversarial_loop"]["evolution_iterations"] = 10
    with pytest.raises(ConfigError):
        validate_config(d)


def test_check_conflicts_pure_function():
    clean, warnings = validate_config(_base())
    assert check_conflicts(clean) == []
    assert warnings == []


# --- loader wiring ---------------------------------------------------------------------

def test_loader_rejects_poisoned_config_fail_closed(tmp_path, monkeypatch):
    """Poisoned default.json -> ConfigError from the loader (aborts build)."""
    poison = _base()
    poison[SC]["adversarial_loop"]["deobfuscation_threshold"] = "all"
    bad = tmp_path / "default.json"
    bad.write_text(json.dumps(poison), encoding="utf-8")
    monkeypatch.setattr(p2, "DEFAULT_CONFIG", str(bad))
    with pytest.raises(ConfigError):
        p2.load_advanced_protection_config(_opts())


def test_loader_rejects_malformed_json_fail_closed(tmp_path, monkeypatch):
    bad = tmp_path / "default.json"
    bad.write_text("{not valid json,,,", encoding="utf-8")
    monkeypatch.setattr(p2, "DEFAULT_CONFIG", str(bad))
    with pytest.raises(ConfigError):
        p2.load_advanced_protection_config(_opts())


def test_loader_missing_file_fails_closed(tmp_path, monkeypatch):
    """LA-1517: absence of the shipped protection config IS tampering
    evidence -- the empty degrade resolved every protection OFF while
    looking like a normal build. Fail closed exactly as corrupt JSON."""
    monkeypatch.setattr(p2, "DEFAULT_CONFIG",
                        str(tmp_path / "nonexistent.json"))
    import pytest as _pytest
    with _pytest.raises(ConfigError, match="missing"):
        p2.load_advanced_protection_config(_opts())


def test_loader_valid_config_unchanged():
    """Shipped config through the loader: enabled + full feature matrix.

    15 shipped flags plus ephemeral_isa/microjit auto-enabled from the
    vm/runtime sections (stage02_config merge logic).
    """
    cfg = p2.load_advanced_protection_config(_opts())
    assert cfg.get("enabled") is True
    feats = cfg.get("features", {})
    with open(DEFAULT_JSON, encoding="utf-8") as fh:
        shipped = json.load(fh)[SC]["advanced_protection"]["features"]
    # LA-1514 update (2026-12): the shipped config no longer carries any
    # deliberate-disable entries at all -- the phantom features
    # semantic_fragmentation/oram that used to be honestly disabled were
    # dropped from the config with the excision, and under the hard rule
    # no protection feature may be config-disabled.  The assertion below
    # pins both halves: nothing in the shipped table is false, and every
    # shipped feature resolves enabled through the loader.
    deliberate_disables = {name for name, value in shipped.items()
                           if value is False}
    assert deliberate_disables == set()
    for name in shipped:
        assert feats.get(name) is True, name
    assert feats.get("ephemeral_isa") is True
    assert feats.get("microjit") is True


class TestRequiredParentSectionBypass:
    """Regression: required security leaves must not be bypassable by
    omitting their parent section.  _validate_node fills and checks leaves
    only inside sections present in the input, so {"shadow_compiler": {}}
    used to pass validation with an unknown protection posture."""

    def test_empty_shadow_compiler_refused(self):
        with pytest.raises(ConfigError, match="missing required security field"):
            validate_config({"shadow_compiler": {}})

    def test_each_required_parent_omission_refused(self):
        for section in ("encrypt", "runtime", "adversarial_loop"):
            d = _base()
            del d["shadow_compiler"][section]
            with pytest.raises(ConfigError, match="missing required security field"):
                validate_config(d)

    def test_complete_config_still_validates(self):
        clean, _warnings = validate_config(_base())
        sc = clean["shadow_compiler"]
        assert "cipher" in sc["encrypt"]
        assert "exec_guard" in sc["runtime"]
        assert "deobfuscation_threshold" in sc["adversarial_loop"]
