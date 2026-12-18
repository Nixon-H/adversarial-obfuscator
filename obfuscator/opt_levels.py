"""Fixed-maximum transform posture.

This module previously implemented an O0..O5 ladder.  Levels below O5 were a
weakening surface: they disabled protection passes and made the least-protected
artefact a supported product tier.  The ladder is therefore gone.  The small
API remains as a compatibility seam for internal callers, but it exposes only
one valid posture: every canonical protection flag enabled.
"""

from __future__ import annotations

BASE_FLAGS = [
    "cfg_flatten",
    "opaque_predicates",
    "bogus_exceptions",
    "mba_subs",
    "fragment_strings",
    "unicode_ids",
]

EXTRA_FLAGS = [
    "junk",
    "decoys",
    "minify",
    "const_unfold",
    "call_indirection",
    "reflection",
    "dataflow",
    "watermark",
    "variant_pool",
    "fragmentation",
    "provenance",
]

ALL_FLAGS = BASE_FLAGS + EXTRA_FLAGS

if not (len(ALL_FLAGS) == 17):
    raise RuntimeError(f"expected 17 canonical flags, got {len(ALL_FLAGS)}")

MAXIMUM_LEVEL = 5
_MAXIMUM = {flag: True for flag in ALL_FLAGS}

# Keep the public mapping name for callers that inspect it, but do not expose
# submaximal entries: a level that can weaken protection must not exist even
# as data.
LEVELS: dict[int, dict] = {MAXIMUM_LEVEL: dict(_MAXIMUM)}


def resolve(level: int = MAXIMUM_LEVEL) -> dict:
    """Return the fixed maximum flag dict.

    Only level 5 is valid.  Lower values are rejected rather than coerced or
    honoured: coercion would hide caller error, while honouring them would
    weaken the artefact.
    """
    if not isinstance(level, int) or isinstance(level, bool) or level != MAXIMUM_LEVEL:
        raise ValueError(f"unknown opt level: {level!r} (valid: 5 only)")
    return dict(_MAXIMUM)


def describe(level: int = MAXIMUM_LEVEL) -> str:
    """Return a one-line human-readable description of the fixed posture."""
    resolve(level)  # validates
    return (
        "protection level 5 (fixed maximum): "
        f"{len(ALL_FLAGS)}/{len(ALL_FLAGS)} enabled "
        f"[on: {', '.join(sorted(ALL_FLAGS))}; off: none]"
    )


def apply_to_args(args, level: int = MAXIMUM_LEVEL):
    """Set the fixed maximum flag attributes on an argparse Namespace."""
    cfg = resolve(level)  # validates
    for flag, value in cfg.items():
        setattr(args, flag, value)
    setattr(args, "opt_level", MAXIMUM_LEVEL)
    return args
