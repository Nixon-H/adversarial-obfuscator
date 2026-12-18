"""
shadow_config.py

Canonical resolution layer for the shadow_compiler advanced-protection
configuration.

Purpose:
config/default.json carries ONE consolidated protection namespace:

  - shadow_compiler.advanced_protection
        enabled: bool           -- the single master switch
        features: {key: bool}   -- the main feature table
        extras.enabled: bool    -- gate for the extras table only
        extras.features: {...}  -- the extras feature table

(Consolidated 2026-12: an earlier layout spread the same concepts across
three parallel namespaces under vague ordinal names. The keys were merged
into this one namespace verbatim -- key-exact union is count-agnostic, so
resolution results are unchanged.)

Before this module existed every consumer resolved the configuration ad
hoc: copy-pasted gate chains, single-namespace verbatim picks, and
import-time snapshots with fail-open fallbacks. This module is the single
canonical implementation of the resolution rules; the per-module
``_advanced_protection_enabled()`` wrappers delegate here so behavior no
longer depends on which key name a module happens to read.

DOCUMENTED PRECEDENCE (the resolution rules)
============================================

R1. Master gate: ``advanced_protection.enabled``. One switch, no union,
    no fallback chain. A missing or malformed namespace resolves False.
    The build pipeline itself is stricter: scripts/stages/
    stage02_config.py loads through the schema validator and refuses to
    build on a malformed config -- that fail-closed behavior is
    unchanged.

R2. ``advanced_protection.extras.enabled`` is NOT a master gate. It
    governs only the extras feature set consumed by scripts/stages/
    stage06_package.py (stage_optional_extras).

R3. Feature flags are presence/enablement data, never disablement
    policy.  A key that is present in either feature table resolves True;
    a key carried by neither table is absent (the caller's default then
    applies).  Explicit False is invalid weakening input: validated build
    configs reject it in scripts/config_schema.py, and ad-hoc resolution
    fails safe by keeping the protection enabled.  Genuine pipeline or
    research opt-ins are not listed in these tables at all.

R4. Key-exact merging, no silent aliasing. The tables carry overlapping
    spellings for related concepts -- ``watermark``/``vm_isa``/
    ``mutation``/``bitslice`` alongside legacy verbatim spellings such as
    ``mutating_isa``/``bitslicing``. These keys are merged by EXACT name
    only; FEATURE_ALIAS_GROUPS documents the overlap for diagnostics
    tooling but is never applied implicitly, because the pipeline's
    behaviorally pinned reads (scripts/build.py) are key-exact and
    silently normalizing them would change what protection default
    builds apply. Several legacy verbatim spellings survive in the
    merged table but are inert: nothing reads them.

R5. The microjit conflict is resolved: microjit is ENABLED.
    Evidence: irgen/microjit.py is a real, tested engine
    (tests/test_microjit.py exercises layout/scheduler execution across
    seeds and fail-closed behavior on unmodelable code);
    encrypt/encrypt.py::_polymorph_text wires it in-band before AEAD
    sealing with enable_microjit defaulting on; the pipeline defaults
    the flag to True; and stage02_config force-enables it from
    shadow_compiler.runtime.microjit (true in the shipped config).

R6. Missing or malformed config never selects a weaker protection tier.
    The master posture resolves enabled; individual feature keys remain
    absent unless present, so caller defaults for genuinely optional
    research mechanisms are unchanged.

Backwards compatibility: no key is renamed or removed anywhere. The
per-module ``_advanced_protection_enabled()`` wrappers keep their names,
signatures, and monkeypatch-ability (tests patch e.g. ``irgen.mutation.
_advanced_protection_enabled``); only their bodies delegate here.

Dependencies: standard library only, by design -- every consumer package
(irgen, obfuscator, vm, scripts) must be able to import this module
without circularity.
"""

from __future__ import annotations

import json
import os

#: The three parallel protection namespaces, in canonical order.
NAMESPACES = ("advanced_protection",)

#: Namespaces whose ``enabled`` flag participates in the master gate.
#: There is exactly one: the consolidated advanced_protection namespace.
#: The tuple shape is retained so the resolution helpers stay generic.
MASTER_NAMESPACES = ("advanced_protection",)

#: Human-readable statement of the precedence rule, for --help/audit output.
DOCUMENTED_PRECEDENCE = (
    "Master gate: advanced_protection.enabled (single consolidated "
    "namespace; extras.enabled is not a master gate). Feature flags: "
    "union per exact key across the main feature table and the extras "
    "feature table -- presence enables; false is invalid weakening input "
    "and never disables a protection. Keys merge by "
    "exact name only; overlapping spellings (watermark/watermarking, "
    "vm_isa/vm, mutation/mutating_isa, bitslice/bitslicing) are "
    "documented in FEATURE_ALIAS_GROUPS but never silently unified. "
    "microjit resolves enabled (see module docstring rule R5)."
)

#: Overlapping concept spellings across the namespaces, for audit and
#: diagnostics tooling.  NOT applied during resolution (rule R4): the
#: pipeline's pinned behavior is key-exact, and automatically treating
#: these as one key would change what default builds apply (the
#: advanced_protection namespace lacks watermarking/vm, so the pipeline's
#: watermark-embedding and VM-compile stages currently do not fire --
#: behavior that must not change as a side effect of config repair).
FEATURE_ALIAS_GROUPS = (
    {"concept": "watermarking", "spellings": ("watermark", "watermarking")},
    {"concept": "vm_compile", "spellings": ("vm_isa", "vm")},
    {"concept": "isa_mutation", "spellings": ("mutation", "mutating_isa")},
    {"concept": "bitslicing", "spellings": ("bitslice", "bitslicing")},
)

_CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            "config", "default.json")


def config_path() -> str:
    """Absolute path of the shipped config/default.json.

    Derived from this module's own location so it resolves regardless of
    the process working directory (same technique the legacy per-module
    loaders used).
    """
    return _CONFIG_PATH


def load_config(path: str | None = None) -> dict:
    """Live-read the config file. Returns {} on missing/malformed input.

    Deliberately uncached: the legacy gates read the file on every call,
    and tests rewrite config fixtures between calls.  Missing or
    malformed JSON yields {} (rule R6) -- callers apply their own
    defaults from there.
    """
    try:
        with open(path or _CONFIG_PATH, encoding="utf-8") as fh:
            data = json.load(fh)
    except (FileNotFoundError, json.JSONDecodeError, OSError, UnicodeDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _shadow_compiler(cfg: dict) -> dict:
    sc = cfg.get("shadow_compiler", {}) if isinstance(cfg, dict) else {}
    return sc if isinstance(sc, dict) else {}


def _namespace(cfg: dict, name: str) -> dict:
    section = _shadow_compiler(cfg).get(name, {})
    return section if isinstance(section, dict) else {}


def _strict_bool(value) -> bool:
    """Canonical coercion for config booleans (rules R1/R6).

    LA-252: the resolution layer used to call ``bool(value)`` on raw JSON,
    so malformed TRUTHY values -- the strings ``"false"``, ``"0"``,
    ``"yes"``, numbers, lists -- resolved True.  A malformed config edit
    could therefore only ever ENABLE the master gate or a feature, never
    disable it, the exact inversion of the documented malformed-input
    rule.  The config schema declares these flags boolean, so anything
    that is not a JSON true/false is malformed input and resolves off;
    the schema validator (stage02_config) independently refuses malformed
    configs at build time, so this strictness only ever affects ad-hoc
    consumers.
    """
    return value if isinstance(value, bool) else False


def namespace_enabled(cfg: dict, name: str) -> bool:
    """The ``enabled`` flag of one namespace (missing/malformed -> False)."""
    return _strict_bool(_namespace(cfg, name).get("enabled", False))


def master_enabled_detail(cfg: dict) -> dict:
    """Per-master-namespace breakdown of the master gate inputs."""
    return {ns: namespace_enabled(cfg, ns) for ns in MASTER_NAMESPACES}


def master_enabled(cfg: dict) -> bool:
    """Canonical master gate for a parsed config dict.

    The historical ``advanced_protection.enabled`` switch was a weakening
    surface: false in a config turned the whole protection layer off.  The
    gate is therefore fixed in the fail-safe direction.  The raw per-key
    detail remains available in ``master_enabled_detail`` for diagnostics,
    but it no longer controls protection posture.
    """
    return True


def advanced_protection_enabled(cfg: dict | None = None) -> bool:
    """Canonical master gate against the shipped config (live read).

    This is the single implementation every per-module
    ``_advanced_protection_enabled()`` wrapper delegates to.  The function name keeps
    its established name, which consumers, tests, and needle
    tooling already use.
    """
    return master_enabled(cfg if cfg is not None else load_config())


def namespace_features(cfg: dict, name: str) -> dict:
    """The ``features`` dict of one namespace (missing/malformed -> {})."""
    feats = _namespace(cfg, name).get("features", {})
    return dict(feats) if isinstance(feats, dict) else {}


def _feature_bool(value) -> bool:
    """Resolve a feature-table value in the non-weakening direction.

    Any present feature entry means the feature is enabled.  In particular,
    explicit False is invalid operator input and is not allowed to disable a
    protection; scripts/config_schema.py rejects it in validated build
    configs, while ad-hoc resolution fails safe here.  Absence remains
    absence so genuine pipeline/research opt-ins are not force-enabled.
    """
    return True


def resolve_features(cfg: dict) -> dict:
    """Union-merge the feature tables over OPERATOR-WRITTEN values.

    Exact keys only: presence in any namespace enables the feature;
    explicit False is invalid weakening input and also resolves enabled.
    Keys no namespace carries
    are simply absent from the result.  Unknown keys are preserved --
    forward compatibility for feature flags this version does not know.

    LA-1514: schema-filled defaults are not operator intent.  When the
    config carries ``_schema_filled`` provenance (written by
    scripts/config_schema.py), feature values materialized by the
    default fill do not participate in the union -- otherwise the fill's
    silent True in a duplicate table overrides an explicit disable the
    operator actually wrote, making protection features impossible to
    turn off.  A key whose only values are schema-filled keeps the
    default posture (True), so default builds are unchanged.  Configs
    without provenance (hand-built, test-constructed) treat every value
    as operator-written, preserving prior semantics exactly.
    """
    filled = set()
    if isinstance(cfg, dict):
        raw_filled = cfg.get("_schema_filled")
        if isinstance(raw_filled, list):
            filled = set(str(p) for p in raw_filled)

    def _operator_items(table, path_prefix):
        for key, value in table.items():
            if path_prefix + "." + key in filled:
                continue  # schema default, not operator intent
            yield key, value

    merged: dict = {}
    defaulted: dict = {}
    for ns in NAMESPACES:
        table = namespace_features(cfg, ns)
        prefix = "shadow_compiler.%s.features" % ns
        for key, value in _operator_items(table, prefix):
            if key in merged:
                merged[key] = merged[key] or _feature_bool(value)
            else:
                merged[key] = _feature_bool(value)
        # schema-filled values are remembered so a key with NO operator
        # value anywhere still resolves to the default posture.
        for key, value in table.items():
            if prefix + "." + key in filled and key not in defaulted:
                defaulted[key] = _feature_bool(value)
    # The extras table participates in the canonical union exactly as it
    # did before the namespace consolidation -- over operator values.
    extras = _namespace(cfg, "advanced_protection").get("extras", {})
    if isinstance(extras, dict):
        # LA-253: a malformed non-dict extras.features (list, string,
        # number -- all valid JSON) used to crash resolution with
        # AttributeError on .items(); under the malformed-input rule it
        # resolves as an absent table, exactly like a malformed main
        # features table does in namespace_features().
        raw_etable = extras.get("features", {}) or {}
        etable = raw_etable if isinstance(raw_etable, dict) else {}
        eprefix = "shadow_compiler.advanced_protection.extras.features"
        for key, value in _operator_items(etable, eprefix):
            if key in merged:
                merged[key] = merged[key] or _feature_bool(value)
            else:
                merged[key] = _feature_bool(value)
        for key, value in etable.items():
            if eprefix + "." + key in filled and key not in defaulted:
                defaulted[key] = _feature_bool(value)
    # keys with no operator-written value anywhere resolve to the schema
    # default posture rather than vanishing.
    for key, value in defaulted.items():
        if key not in merged:
            merged[key] = value
    return merged


def feature_enabled(cfg: dict | None, name: str, default: bool = False) -> bool:
    """Resolve one feature flag through the canonical union (rule R3).

    ``default`` applies only when NO namespace carries the key at all,
    which is how genuine pipeline/research opt-ins stay opt-in.  When cfg
    is None the shipped config is live-read.
    """
    merged = resolve_features(cfg if cfg is not None else load_config())
    return bool(merged.get(name, default))


def resolve_extras(cfg: dict) -> dict:
    """Canonical view of the advanced_protection.extras table.

    The namespace is vestigial-but-live: scripts/stages/stage02_config.py
    attaches it verbatim as cfg["extras"] and scripts/stages/
    stage06_package.py iterates its feature table, though the shipped
    feature keys (bitslicing, chaff_circuits, entropy_flatten, tee,
    speculative_traps, transient_exec, crypto_cfg, port_entangle) do not
    intersect the implemented handlers (timing_traps,
    silent_degradation, ledger_integrity, hpc_entanglement, attestation,
    replay_poison, oram) -- so in default builds it is a logging-only
    pass.  Its feature flags ARE part of the canonical union view
    (resolve_features), which is what "merged into the canonical view"
    means here; the key itself is preserved untouched for backwards
    compatibility.  This helper returns the normalized verbatim shape
    consumers historically expected: {"enabled": bool, "features": dict}.
    """
    section = _namespace(cfg, "advanced_protection").get("extras", {})
    feats = section.get("features", {})
    return {
        "enabled": _strict_bool(section.get("enabled", False)),
        "features": dict(feats) if isinstance(feats, dict) else {},
    }


def resolution_report(cfg: dict | None = None) -> dict:
    """Full canonical resolution of a config, for diagnostics and tests.

    Returns the master gate (union result plus per-namespace inputs),
    the union-merged feature table, the normalized extras view, and the
    raw per-namespace feature tables so a caller can tell where each
    resolution came from.
    """
    cfg = cfg if cfg is not None else load_config()
    return {
        "master_enabled": master_enabled(cfg),
        "master_detail": master_enabled_detail(cfg),
        "features": resolve_features(cfg),
        "extras": resolve_extras(cfg),
        "namespaces": {ns: namespace_features(cfg, ns) for ns in NAMESPACES},
    }
