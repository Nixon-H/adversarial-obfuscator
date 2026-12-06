"""LA-1055/LA-1056: ZK config fails closed on malformed input and validates
value types and bounds.

LA-1055: any exception reading/parsing the config JSON was swallowed and
``state_file`` fell back to the CONFIG path itself -- syntax errors,
permission failures, wrong types, and I/O errors were indistinguishable,
leaving the security posture undefined while the operator believed ZK
binding was active.  LA-1056: require_online/proof_cache_size accepted
arbitrary JSON types and values including negative cache sizes.  The root
fix is fail-closed schema validation: malformed/unreadable config raises
ZKStateConfigError, values are type- and bounds-checked, unknown keys are
rejected rather than silently ignored.
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from scripts.zk_state.state_config import (
    ZKStateConfigError,
    load_config,
)


class _Args:
    def __init__(self, config_path):
        self.zk_state = True
        self.zk_state_config = config_path


def _write(tmp_path, obj_text):
    p = tmp_path / "zk-config.json"
    p.write_text(obj_text)
    return str(p)


def test_malformed_json_fails_closed(tmp_path):
    path = _write(tmp_path, "{not valid json")
    try:
        load_config(_Args(path))
        raise AssertionError("malformed JSON must raise, not silently fall back (LA-1055)")
    except ZKStateConfigError as exc:
        assert "malformed" in str(exc) or "unreadable" in str(exc)


def test_missing_config_file_fails_closed(tmp_path):
    missing = str(tmp_path / "does-not-exist.json")
    try:
        load_config(_Args(missing))
        raise AssertionError("nonexistent config must raise, not become a state-file path")
    except ZKStateConfigError:
        pass


def test_config_path_never_becomes_state_file(tmp_path):
    """The exact LA-1055 confusion: the config file's own path must never
    end up as the state file target."""
    path = _write(tmp_path, json.dumps({"proof_cache_size": 50}))
    cfg = load_config(_Args(path))
    assert cfg.state_file != path, \
        "absent state_file must default to offline mode, not the config path"
    assert cfg.state_file == ""
    assert cfg.proof_cache_size == 50


def test_negative_cache_size_rejected(tmp_path):
    path = _write(tmp_path, json.dumps({"proof_cache_size": -5}))
    try:
        load_config(_Args(path))
        raise AssertionError("negative cache size must be rejected (LA-1056)")
    except ZKStateConfigError:
        pass


def test_wrong_types_rejected(tmp_path):
    for bad in (
        {"require_online": "yes"},
        {"require_online": 1},
        {"proof_cache_size": "100"},
        {"proof_cache_size": True},
        {"state_file": 42},
        {"state_file": ""},
    ):
        path = _write(tmp_path, json.dumps(bad))
        try:
            load_config(_Args(path))
            raise AssertionError("wrongly-typed value %r must be rejected" % bad)
        except ZKStateConfigError:
            pass


def test_non_object_document_rejected(tmp_path):
    path = _write(tmp_path, json.dumps(["state_file", "x"]))
    try:
        load_config(_Args(path))
        raise AssertionError("non-object config document must be rejected")
    except ZKStateConfigError:
        pass


def test_unknown_keys_rejected(tmp_path):
    path = _write(tmp_path, json.dumps({"require_onlne": True}))
    try:
        load_config(_Args(path))
        raise AssertionError("misspelled/unknown keys must not be silently ignored")
    except ZKStateConfigError as exc:
        assert "unknown keys" in str(exc)


def test_valid_config_still_loads(tmp_path):
    state_file = str(tmp_path / "zk.state")
    path = _write(tmp_path, json.dumps({
        "state_file": state_file, "require_online": True, "proof_cache_size": 50,
    }))
    cfg = load_config(_Args(path))
    assert cfg.enabled is True
    assert cfg.state_file == state_file
    assert cfg.require_online is True
    assert cfg.proof_cache_size == 50


def test_zero_and_boundary_cache_sizes(tmp_path):
    path = _write(tmp_path, json.dumps({"proof_cache_size": 0}))
    try:
        load_config(_Args(path))
        raise AssertionError("zero cache size must be rejected")
    except ZKStateConfigError:
        pass
    path = _write(tmp_path, json.dumps({"proof_cache_size": 1}))
    assert load_config(_Args(path)).proof_cache_size == 1
