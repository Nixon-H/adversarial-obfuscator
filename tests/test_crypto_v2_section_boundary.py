"""Explicit negative tests for the section-layer security boundary.

The v2 native payload is protected by NXAE2, but sectioned packaging uses a
separate section layer (v3 packs). These tests pin the boundary analysis in
docs/CRYPTO_V2_SECTION_SECURITY.md: omission, duplication, reordering,
substitution and cross-build transplantation must fail closed.
"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from obfuscator.section_split import split_sealed, stream_join  # noqa: E402

KEY_A = b"A" * 32
KEY_B = b"B" * 32
PAYLOAD = b"section-boundary-payload-" * 20


def _pack(key=KEY_A):
    return split_sealed(PAYLOAD, sections=4, key=key)


def test_section_omission_fails_closed():
    pack = _pack()
    pack["sections"].pop()
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)


def test_section_duplication_fails_closed():
    pack = _pack()
    pack["sections"].append(copy.deepcopy(pack["sections"][0]))
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)
    overwritten = _pack()
    overwritten["sections"][1] = copy.deepcopy(overwritten["sections"][0])
    with pytest.raises(ValueError):
        stream_join(overwritten, KEY_A)


def test_section_reordering_relabelling_fails_closed():
    pack = _pack()
    pack["sections"][0]["i"], pack["sections"][1]["i"] = (
        pack["sections"][1]["i"], pack["sections"][0]["i"])
    with pytest.raises(ValueError):
        stream_join(pack, KEY_A)


def test_section_substitution_fails_closed():
    host = _pack(KEY_A)
    donor = _pack(KEY_A)
    host["sections"][0] = copy.deepcopy(donor["sections"][0])
    with pytest.raises(ValueError):
        stream_join(host, KEY_A)


def test_cross_build_section_transplantation_fails_closed():
    host = _pack(KEY_A)
    other_build = _pack(KEY_B)
    host["sections"][0] = copy.deepcopy(other_build["sections"][0])
    with pytest.raises(ValueError):
        stream_join(host, KEY_A)


def test_v3_pack_binds_pack_identity_and_has_no_silent_v2_downgrade():
    pack = _pack()
    assert pack["v"] == 3
    assert "pack_nonce" in pack
    stripped = copy.deepcopy(pack)
    stripped.pop("pack_nonce")
    with pytest.raises(ValueError):
        stream_join(stripped, KEY_A)
    # Explicit legacy v2 compatibility remains opt-in only; default refuses.
    v2 = copy.deepcopy(pack)
    v2["v"] = 2
    v2.pop("pack_nonce")
    with pytest.raises(ValueError):
        stream_join(v2, KEY_A)
