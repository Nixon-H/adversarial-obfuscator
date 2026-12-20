"""Regression pins for the native-with-secrets extraction lane."""

import base64
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "re-bench" / "tools" / "extract_native_with_secrets.py"


def _split_bootstrap_fixture(tmp_path):
    """Build a minimal artifact with the same key chain as the emitted loader.

    This is deliberately not a full artifact build: the pipeline helpers below
    are the same build-time primitives the real emitter uses, so the fixture
    exercises the exact cryptographic ordering without the native compile cost.
    """
    sys.path.insert(0, str(ROOT))
    from obfuscator.core.utils import stream_xor_envelope
    from obfuscator.hwid_lock import lock_payload
    from obfuscator.key_emit import (
        apply_operator_key_mask,
        derive_effective_key,
        split_key,
        split_seed_for_build,
    )
    from obfuscator.split_bootstrap import split_bootstrap_key

    build_id = "fixture-build-001"
    raw_key = bytes(range(1, 33))
    mask_r = bytes(range(33, 65))
    fragments = split_bootstrap_key(mask_r)["fragments"]
    split_input = bytes(a ^ b for a, b in zip(raw_key, mask_r))
    share0, share1 = split_key(split_input, split_seed_for_build(build_id))

    key_material = "fixture-license-key-material"
    seal_shard = hashlib.sha256(b"fixture-seal-shard").hexdigest()
    table_shard = hashlib.sha256(b"fixture-table-shard").hexdigest()
    payload = (b"\x7fELF\x02\x01\x01\x00fixture-native-body"
               + bytes(range(256)) * 4)
    hwid = "HWID:" + "ab" * 32
    effective_key = apply_operator_key_mask(
        derive_effective_key(raw_key, build_id, key_material),
        seal_shard,
        table_shard,
    )
    hwid_pack = json.dumps(lock_payload(payload, hwid), sort_keys=True).encode("utf-8")
    packed = stream_xor_envelope(hwid_pack, effective_key, context=b"native:linux")

    artifact = tmp_path / "artifact.py"
    artifact.write_text(
        "_NX_SB_HEAD = %r\n"
        "_NX_SB_TRAIL = %r\n"
        "_NX_SB_THIRD = %r\n"
        "_NX_SPLIT_BOOTSTRAP = True\n"
        "_NX_SPLIT_BOOTSTRAP_ARMED = True\n"
        "_NX_BUILD_ID = %r\n"
        "_BLOB_S0 = %r\n"
        "_BLOB_S1 = %r\n"
        "_NX_HWID_LOCK = 'ENABLED'\n"
        "_NX_HWID_STATIC = %r\n"
        "NATIVE_BLOBS = {'linux': %r}\n"
        % (
            fragments[0],
            fragments[1],
            fragments[2],
            build_id,
            share0,
            share1,
            hwid,
            base64.b64encode(packed).decode("ascii"),
        ),
        encoding="utf-8",
    )
    licence = tmp_path / "runtime.licence"
    licence.write_text(
        json.dumps({"payload": {"key_material": key_material, "hwid": hwid}}),
        encoding="utf-8",
    )
    return artifact, licence, payload, seal_shard, table_shard


def test_extractor_reconstructs_split_bootstrap_key_chain(tmp_path):
    artifact, licence, expected, seal_shard, table_shard = _split_bootstrap_fixture(tmp_path)
    outdir = tmp_path / "out"
    proc = subprocess.run(
        [
            sys.executable,
            str(TOOL),
            str(artifact),
            str(licence),
            str(outdir),
            "--seal-shard",
            seal_shard,
            "--table-shard",
            table_shard,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    summary = json.loads(proc.stdout)
    assert summary["split_bootstrap_modeled"] is True
    assert summary["hwid_unlock_sources"] == ["artifact-static"]
    assert summary["secret_values_logged"] is False
    result = summary["results"][0]
    assert result["valid_elf"] is True
    assert result["magic_hex"].startswith("7f454c46")
    assert (outdir / "linux.so").read_bytes() == expected


def test_extractor_order_pins_runtime_combine_hook_order():
    pipeline_src = (ROOT / "obfuscator" / "core" / "pipeline.py").read_text(
        encoding="utf-8"
    )
    # In the runtime template the hook placeholder itself is pre-salt.  Its
    # replacement text is defined later in the generator source, so pin the
    # template order and the replacement body separately rather than comparing
    # unrelated source offsets.
    runtime_hook_slot = pipeline_src.index("__NX_SB_COMBINE_HOOK__")
    runtime_build_mask = pipeline_src.index(
        "_mask = _nx_hk.sha256(_NX_BUILD_ID.encode()).digest()"
    )
    runtime_customer_mask = pipeline_src.index("_key = _nx_customer_mask(_key)")
    assert runtime_hook_slot < runtime_build_mask < runtime_customer_mask
    replacement_start = pipeline_src.index(
        "if _split_bootstrap_on:", pipeline_src.index("# LA-1577 combine hook")
    )
    replacement_end = pipeline_src.index("_loader_replacements = {", replacement_start)
    replacement = pipeline_src[replacement_start:replacement_end]
    assert "_nx_sb_raw_combine()" in replacement
    assert "_raw[_nx_sb_i] ^= _nx_sb_raw[_nx_sb_i]" in replacement

    extractor_src = TOOL.read_text(encoding="utf-8")
    extractor_hook = extractor_src.index("key=_xor_bytes(key,sb_mask)")
    extractor_build_mask = extractor_src.index(
        "hashlib.sha256(str(lit['_NX_BUILD_ID']).encode())"
    )
    extractor_customer_mask = extractor_src.index("b'nx-customer:'")
    extractor_operator_mask = extractor_src.index(
        "apply_operator_key_mask(key, args.seal_shard"
    )
    assert "recover_bootstrap_key" in extractor_src
    assert (
        extractor_hook
        < extractor_build_mask
        < extractor_customer_mask
        < extractor_operator_mask
    )
