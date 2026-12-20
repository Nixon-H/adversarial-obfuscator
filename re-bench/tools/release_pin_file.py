"""Operator release-pin filename compatibility helpers.

Canonical name: ``release.pin.hex`` (an operator secret, mode 0600).
Legacy alias: ``provenance.public.hex`` retained only for historical evidence
and old workspaces. New builders write both with restrictive permissions; the
legacy name must never be treated as a public key or copied into public output.
"""
from pathlib import Path

CANONICAL_NAME = "release.pin.hex"
LEGACY_ALIAS = "provenance.public.hex"
RELEASE_PIN_NAMES = (CANONICAL_NAME, LEGACY_ALIAS)


def resolve_release_pin_path(base):
    base = Path(base)
    for name in RELEASE_PIN_NAMES:
        p = base / name
        if p.exists():
            return p
    return None


def read_release_pin(base):
    p = resolve_release_pin_path(base)
    return p.read_text().strip() if p else ""
