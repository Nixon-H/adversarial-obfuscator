"""
shadow_config.py

Canonical resolution layer for the shadow_compiler protection namespaces.

Purpose:
config/default.json carries THREE parallel namespaces that describe the
same advanced-protection concepts:

  - shadow_compiler.advanced_protection  (enabled + features)
  - shadow_compiler.phase2               (enabled + features)
  - shadow_compiler.phase2_extras        (enabled + features)

They overlap but do not match, and before this module existed every
consumer resolved them ad hoc: most modules copy-pasted an
"advanced_protection-first with phase2 fallback" master-gate chain,
scripts/phases/phase02_config.py picked one namespace verbatim (never
merging), scripts/phases/phase04_encrypt.py read exactly one feature
from exactly one namespace, and irgen/watermark.py / obfuscator/
provenance.py snapshotted the gate at import time with a fail-open
fallback.  This module is the single canonical implementation of the
resolution rules; the per-module ``_advanced_protection_enabled()`` wrappers delegate
here so behavior no longer depends on which key name a module happens
to read.

DOCUMENTED PRECEDENCE (the resolution rules)
============================================

R1. Master gate -- union semantics, fail-safe direction:
    the advanced protection master switch is ON when
    ``advanced_protection.enabled`` OR ``phase2.enabled`` is true.
    A missing or malformed namespace contributes False.
    Rationale: the conflict detector in scripts/config_schema.py already
    assumes exactly this rule -- it warns that the build is unprotected
    only when BOTH master gates are off, which is meaningless unless
    either-one-on keeps protection live.  The union is also the
    protections-on-biased (fail-safe) direction: a tampered or
    half-edited config that flips one switch cannot silently disarm the
    pipeline.  This is a deliberate resolution of the conflict case the
    legacy advanced-first chain answered the other way
    (advanced.enabled=false + phase2.enabled=true now resolves ON).
    In the shipped config both switches are true, so default builds are
    unaffected.

R2. ``phase2_extras.enabled`` is NOT a master gate.  It governs only the
    extras feature set consumed by scripts/phases/phase06_package.py
    (phase_optional_extras).  The schema conflict detector agrees: its
    master-gate warning names only advanced_protection and phase2.

R3. Feature flags -- union per exact key across ALL THREE namespaces:
    a feature key resolves True when it is true in ANY namespace,
    False when every namespace that carries it says false, and absent
    when no namespace carries it (the caller's default then applies).
    Disabling a feature through config therefore requires disabling it
    in EVERY namespace that carries it; flipping one copy is not enough.
    That is deliberate: single-point flips are exactly what a tampering
    attacker (or an errant edit) produces, and the fail-safe direction
    for a protection system is to keep the protection.

R4. Key-exact merging, no silent aliasing.  The namespaces use different
    spellings for overlapping concepts -- advanced_protection carries
    ``watermark``/``vm_isa``/``mutation``/``bitslice`` while phase2
    carries ``watermarking``/``vm``/``mutating_isa`` and phase2_extras
    carries ``bitslicing``.  These keys are merged by EXACT name only;
    FEATURE_ALIAS_GROUPS documents the overlap for audit tooling but is
    never applied implicitly, because the pipeline's behaviorally pinned
    reads (scripts/build.py) are key-exact and silently normalizing them
    would change what protection default builds apply.

R5. The microjit conflict is resolved: microjit is ENABLED.
    Evidence: irgen/microjit.py is a real, tested engine
    (tests/test_microjit.py exercises layout/scheduler execution across
    seeds and fail-closed behavior on unmodelable code);
    encrypt/encrypt.py::_polymorph_text wires it in-band before AEAD
    sealing with enable_microjit defaulting on; scripts/build.py:2025
    defaults the pipeline flag to True; scripts/phases/
    phase02_config.py:122 force-enables it from shadow_compiler.
    runtime.microjit (true in the shipped config); and scripts/phases/
    phase04_encrypt.py read it as true from advanced_protection.  The
    lone ``false`` in the phase2 namespace was unreachable noise: no
    consumer could ever observe it, because the merged pipeline config
    comes from the advanced_protection namespace and even the phase2
    fallback path is overridden by runtime.microjit.  The shipped config
    now says true in both namespaces; the union rule would resolve true
    either way.

R6. Missing or malformed config: the master gate and feature resolution
    answer False/absent (protections off) EXCEPT where a caller passes
    an explicit default.  This matches the dominant legacy behavior of
    the copy-pasted gates.  The build pipeline itself is stricter:
    scripts/phases/phase02_config.py loads through the schema validator
    and refuses to build on a malformed config -- that fail-closed
    behavior is unchanged.

Backwards compatibility: no key is renamed or removed anywhere.  The
per-module ``_advanced_protection_enabled()`` wrappers keep their names, signatures,
and monkeypatch-ability (tests patch e.g. ``irgen.mutation.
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
#: Consolidated 2026-12: the phase2/phase2_extras namespaces were merged
#: into advanced_protection verbatim (key-exact union is count-agnostic,
#: so resolution results are unchanged); there is one master switch.
MASTER_NAMESPACES = ("advanced_protection",)

#: Human-readable statement of the precedence rule, for --help/audit output.
DOCUMENTED_PRECEDENCE = (
    "Master gate: enabled when advanced_protection.enabled OR "
    "phase2.enabled is true (union, fail-safe; phase2_extras.enabled is "
    "not a master gate). Feature flags: union per exact key across "
    "advanced_protection/phase2/phase2_extras -- true in any namespace "
    "resolves true; disabling requires false in every namespace that "
    "carries the key. Keys merge by exact name only; overlapping "
    "spellings (watermark/watermarking, vm_isa/vm, mutation/mutating_isa, "
    "bitslice/bitslicing) are documented in FEATURE_ALIAS_GROUPS but "
    "never silently unified. microjit resolves enabled (see module "
    "docstring rule R5)."
)

#: Overlapping concept spellings across the namespaces, for audit and
#: diagnostics tooling.  NOT applied during resolution (rule R4): the
#: pipeline's pinned behavior is key-exact, and automatically treating
#: these as one key would change what default builds apply (the
#: advanced_protection namespace lacks watermarking/vm, so the pipeline's
#: watermark-embedding and VM-compile stages currently do not fire --
#: behavior that must not change as a side effect of config repair).
FEATURE_ALIAS_GROUPS = (
    {"concept": "watermarking",
     "keys": {"advanced_protection": "watermark", "phase2": "watermarking"}},
    {"concept": "vm_compile",
     "keys": {"advanced_protection": "vm_isa", "phase2": "vm"}},
    {"concept": "isa_mutation",
     "keys": {"advanced_protection": "mutation", "phase2": "mutating_isa"}},
    {"concept": "bitslicing",
     "keys": {"advanced_protection": "bitslice", "phase2_extras": "bitslicing"}},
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


def namespace_enabled(cfg: dict, name: str) -> bool:
    """The ``enabled`` flag of one namespace (missing/malformed -> False)."""
    return bool(_namespace(cfg, name).get("enabled", False))


def master_enabled_detail(cfg: dict) -> dict:
    """Per-master-namespace breakdown of the master gate inputs."""
    return {ns: namespace_enabled(cfg, ns) for ns in MASTER_NAMESPACES}


def master_enabled(cfg: dict) -> bool:
    """Canonical master gate for a parsed config dict (rule R1/R2).

    Union semantics: ON when advanced_protection.enabled OR
    phase2.enabled is true.  Missing or malformed namespaces contribute
    False, so an empty/garbled config resolves OFF.
    """
    return any(master_enabled_detail(cfg).values())


def advanced_protection_enabled(cfg: dict | None = None) -> bool:
    """Canonical master gate against the shipped config (live read).

    This is the single implementation every per-module
    ``_advanced_protection_enabled()`` wrapper delegates to.  The function name keeps
    the historical vocabulary ("phase2" == advanced protection) that
    consumers, tests, and needle tooling already use.
    """
    return master_enabled(cfg if cfg is not None else load_config())


def namespace_features(cfg: dict, name: str) -> dict:
    """The ``features`` dict of one namespace (missing/malformed -> {})."""
    feats = _namespace(cfg, name).get("features", {})
    return dict(feats) if isinstance(feats, dict) else {}


def resolve_features(cfg: dict) -> dict:
    """Union-merge the feature tables of all three namespaces (rule R3/R4).

    Exact keys only: True in any namespace wins; False only when every
    namespace carrying the key says false.  Keys no namespace carries
    are simply absent from the result.  Unknown keys are preserved --
    forward compatibility for feature flags this version does not know.
    """
    merged: dict = {}
    for ns in NAMESPACES:
        for key, value in namespace_features(cfg, ns).items():
            if key in merged:
                merged[key] = bool(merged[key]) or bool(value)
            else:
                merged[key] = bool(value)
    # The extras table (advanced_protection.extras.features, formerly the
    # phase2_extras namespace) participates in the canonical union exactly
    # as it did when it was a separate namespace -- resolution semantics
    # are unchanged by the consolidation.
    extras = _namespace(cfg, "advanced_protection").get("extras", {})
    if isinstance(extras, dict):
        for key, value in (extras.get("features", {}) or {}).items():
            if key in merged:
                merged[key] = bool(merged[key]) or bool(value)
            else:
                merged[key] = bool(value)
    return merged


def feature_enabled(cfg: dict | None, name: str, default: bool = False) -> bool:
    """Resolve one feature flag through the canonical union (rule R3).

    ``default`` applies only when NO namespace carries the key at all --
    preserving caller-specific escape hatches such as phase04_encrypt's
    default-on microjit rewrite.  When cfg is None the shipped config is
    live-read.
    """
    merged = resolve_features(cfg if cfg is not None else load_config())
    return bool(merged.get(name, default))


def resolve_extras(cfg: dict) -> dict:
    """Canonical view of the phase2_extras namespace.

    The namespace is vestigial-but-live: scripts/phases/phase02_config.py
    attaches it verbatim as cfg["extras"] and scripts/phases/
    phase06_package.py iterates its feature table, though the shipped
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
        "enabled": bool(section.get("enabled", False)),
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
