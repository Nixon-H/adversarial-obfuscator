"""
stage02_config.py

Purpose:
Generates the minimal build config file and loads the full advanced
protection configuration from default.json, merging
in CLI overrides for features such as adversarial injection, ephemeral
ISA, micro-JIT, ORAM, and ROP compilation.

Architectural Role:
Early pipeline phase — writes orbital-relay.json and provides a merged
config dict consumed by downstream phases that check feature flags.

Execution Context:
Called from build.py during pipeline execution.

Dependencies:
json, os, ..common (log, atomic_write, CONFIG_FILE, DEFAULT_CONFIG)

Security Relevance:
Central configuration hub — controls which protection features are
enabled for the entire build pipeline.
"""

import json
import os

from ..common import log, atomic_write, BUILD_DIR, CONFIG_FILE, DEFAULT_CONFIG  # noqa: F401 (this line binds a name used by an embedded template)
from ..config_schema import ConfigError, load_config_file  # noqa: F401 (this line binds a name used by an embedded template)


def stage_generate_config(opts):
    """
    Write a minimal config file to disk and return the empty dict.

    Writes into BUILD_DIR (never overwrites the repo-tree config/relay.json).

    Args:
        opts: argparse.Namespace (unused here, kept for interface compat)

    Returns:
        dict (empty, the real config comes from load_advanced_protection_config)
    """
    log("CONFIG", "Generating minimal config")
    cfg = {}
    dest = os.path.join(BUILD_DIR, "orbital-relay.json")
    os.makedirs(BUILD_DIR, exist_ok=True)
    atomic_write(dest, json.dumps(cfg, indent=2))
    log("CONFIG", f"Written to {dest}")
    return cfg


def load_advanced_protection_config(opts) -> dict:
    """
    Load and merge advanced protection configuration from default.json and CLI flags.

    Reads shadow_compiler.advanced_protection from the
    default config, then applies CLI overrides for individual features.

    Args:
        opts: argparse.Namespace with feature-enable flags

    Returns:
        dict with merged "features" sub-dict and optional "extras"

    Raises:
        ConfigError: the default config is malformed or violates the
            security-critical schema (fail-closed: a poisoned config
            aborts the build instead of silently weakening protections).
            A missing file fails closed too (LA-1517): the shipped config
            IS the protection posture, and its absence is indistinguishable
            from a stripped build.
    """
    cfg = {}
    default = {}
    if os.path.exists(DEFAULT_CONFIG):
        # Fail-closed gate: malformed or poisoned config raises ConfigError
        # (never degrades to an empty feature set — that direction silently
        # drops every protection). Warnings (unknown keys, cosmetic
        # repairs, conflicts) are logged, never fatal.
        default, schema_warnings = load_config_file(DEFAULT_CONFIG)
        for w in schema_warnings:
            log("CONFIG", "WARN: %s" % w)
        cfg = default.get("shadow_compiler", {}).get("advanced_protection", {})
        if cfg:
            # Master-gate coherence with the canonical layer
            # (shadow_config, rule R1): the pipeline-wide enabled flag is
            # resolved through the same canonical implementation the
            # per-module _advanced_protection_enabled() gates delegate to,
            # so this pipeline config cannot disagree with them.
            try:
                from shadow_config import master_enabled as _canonical_master
                cfg["enabled"] = bool(_canonical_master(default))
            except ImportError:
                pass
    else:
        # LA-1517: the shipped protection config is absent. The old degrade
        # continued with {"features": {}} -- every protection silently OFF,
        # indistinguishable from a deliberately stripped build. Absence of
        # the security configuration IS tampering evidence for a product
        # whose value is the protections: fail closed exactly as malformed
        # JSON does.
        raise ConfigError(
            "protection config missing at %s -- the shipped configuration "
            "defines the protection posture; without it every feature "
            "resolves OFF and the build would be silently unprotected. "
            "Restore the file or reinstall." % DEFAULT_CONFIG)

    if getattr(opts, "advanced_protection", False):
        cfg["enabled"] = True

    # CLI exclusion is the final word on the master gate: --exclude
    # advanced-protection must disable the pipeline stages even when the
    # config file enables them (config sets the default; the command line
    # overrides it). Without this veto the shipped config's enabled:true
    # kept every advanced-protection stage running despite the exclusion.
    if getattr(opts, "_advanced_protection_excluded", False):
        cfg["enabled"] = False

    if getattr(opts, "advanced_protection_only", None):
        enabled_features = {f.strip() for f in opts.advanced_protection_only.split(",") if f.strip()}
        if "features" not in cfg:
            cfg["features"] = {}
        for feature in cfg.get("features", {}):
            cfg["features"][feature] = feature in enabled_features

    extras = default.get("shadow_compiler", {}).get("advanced_protection", {}).get("extras", {})
    if extras:
        cfg["extras"] = extras

    if getattr(opts, "advanced_protection_extras", False):
        cfg["extras"] = cfg.get("extras", {})
        cfg["extras"]["enabled"] = True

    if "features" not in cfg:
        cfg["features"] = {}

    # full_cfg reuses the already-validated clean dict (no second parse).
    full_cfg = default.get("shadow_compiler", {}) if default else {}

    if opts.adversarial_injection:
        cfg["features"]["adversarial"] = True

    # LA-1514: config-sourced section merges must not override an
    # explicit feature-table disable.  The features table is the
    # canonical resolution layer; a False written there is deliberate
    # operator intent (LA-257 disabled phantom protections fail-closed),
    # while the runtime/vm/llvmgen sections configure geometry for when
    # the feature IS enabled.  CLI flags remain explicit operator
    # instructions and always win.
    def _merge_section_flag(feature, section_enabled, cli_flag):
        if cli_flag:
            cfg["features"][feature] = True
        elif section_enabled and cfg["features"].get(feature) is not False:
            cfg["features"][feature] = True

    vm_cfg = full_cfg.get("vm", {})
    _merge_section_flag("ephemeral_isa",
                        bool(vm_cfg.get("ephemeral_isa", False)),
                        bool(getattr(opts, "ephemeral_isa", False)))

    runtime_cfg = full_cfg.get("runtime", {})
    _merge_section_flag("microjit",
                        bool(runtime_cfg.get("microjit", False)),
                        bool(getattr(opts, "microjit", False)))

    oram_cfg = runtime_cfg.get("oram", {})
    _merge_section_flag("oram",
                        bool(oram_cfg.get("enabled", False)),
                        bool(getattr(opts, "oram", False)))

    llvmgen_cfg = full_cfg.get("llvmgen", {})
    rop_cfg = llvmgen_cfg.get("rop", {})
    _merge_section_flag("rop",
                        bool(rop_cfg.get("enabled", False)),
                        bool(getattr(opts, "rop", False)))

    return cfg

