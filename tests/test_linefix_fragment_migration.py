"""LA-416/417/418 regression pins: faithful state round-trip, validated
fragment creation, distinguishable migration failure."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from scripts.distributed.fragment_migration import (  # noqa: E402
    FragmentMigrator, MigratingFragment, Platform)


def _frag(fm):
    return fm.create_fragment(0, {Platform.X86: b"\xc3", Platform.ARM: b"\x00\x00"})


# ---- LA-416 ----

def test_empty_state_roundtrips_as_empty():
    fm = FragmentMigrator()
    f = _frag(fm)
    f.state = b""
    blob = f.serialize_state()
    restored = MigratingFragment.deserialize_state(blob, 0)
    assert restored.state == b""
    assert restored.state is not None


def test_none_state_roundtrips_as_none():
    fm = FragmentMigrator()
    f = _frag(fm)
    f.state = None
    blob = f.serialize_state()
    restored = MigratingFragment.deserialize_state(blob, 0)
    assert restored.state is None


def test_short_header_rejected_cleanly():
    with pytest.raises(ValueError, match="truncated"):
        MigratingFragment.deserialize_state(b"\x00" * 10, 0)


def test_oversized_length_word_rejected():
    fm = FragmentMigrator()
    f = _frag(fm)
    f.state = b"ab"
    blob = bytearray(f.serialize_state())
    # corrupt the length word to claim far more state than present
    blob[-2:] = b""
    blob[12:16] = (1000).to_bytes(4, "big")
    with pytest.raises(ValueError):
        MigratingFragment.deserialize_state(bytes(blob), 0)


def test_normal_state_still_roundtrips():
    fm = FragmentMigrator()
    f = _frag(fm)
    f.state = b"\x01\x02\x03"
    restored = MigratingFragment.deserialize_state(f.serialize_state(), 0)
    assert restored.state == b"\x01\x02\x03"


# ---- LA-417 ----

def test_empty_variants_clear_error():
    fm = FragmentMigrator()
    with pytest.raises(ValueError, match="at least one platform variant"):
        fm.create_fragment(0, {})


def test_nonempty_variants_unaffected():
    fm = FragmentMigrator()
    f = fm.create_fragment(0, {Platform.X86: b"\xc3"})
    assert f.current_platform == Platform.X86


# ---- LA-418 ----

def test_failed_atomic_migration_is_none():
    fm = FragmentMigrator()
    f = _frag(fm)
    # WASM variant does not exist on this fragment -> migration must fail
    result = fm.atomic_migrate(f, Platform.WASM)
    assert result is None


def test_successful_atomic_migration_still_works():
    fm = FragmentMigrator()
    f = _frag(fm)
    result = fm.atomic_migrate(f, Platform.ARM)
    assert result is not None
    assert result.current_platform == Platform.ARM
    assert result.migration_count == 1


def test_failed_multiprocess_migration_is_none():
    fm = FragmentMigrator(mode="multiprocess")
    f = _frag(fm)
    assert fm.migrate_multiprocess(f, Platform.WASM) is None


def test_rollback_remains_available_explicitly():
    fm = FragmentMigrator()
    f = _frag(fm)
    rolled = fm.rollback(f)
    assert rolled.current_platform == Platform.X86
    assert rolled.migration_count == 0
