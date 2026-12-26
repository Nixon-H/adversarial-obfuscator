#!/usr/bin/env python3
"""Synthetic CPython allocator residue probe controlled by ALLOCATOR_PROBE_PHASE."""
import ctypes
import gc
import json
import os
import time
from pathlib import Path

KEY_LEN = 32

def key_byte(i):
    return (i * 31 + 17) % 256

def make_bytes():
    return bytes([key_byte(i) for i in range(KEY_LEN)])

def make_bytearray():
    ba = bytearray(KEY_LEN)
    for i in range(KEY_LEN):
        ba[i] = key_byte(i)
    return ba

def marker():
    m = os.environ.get("V2_CAPTURE_MARKER", "")
    if m:
        Path(m).write_text("ready", encoding="utf-8")

def marker_lowlevel(path_bytes):
    if not path_bytes:
        return
    fd = os.open(path_bytes, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, b"ready")
    finally:
        os.close(fd)

def base_state(phase):
    return {
        "schema": "cpython-allocator-residue-probe-state/v1",
        "phase": phase,
        "python_version": os.sys.version.split()[0],
        "bytes_type_id_hex": hex(id(bytes)),
        "bytearray_type_id_hex": hex(id(bytearray)),
    }

def sleep_forever():
    while True:
        time.sleep(1)

def write_state(state):
    Path("probe_state.json").write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")

def finish(state):
    state["python_version"] = os.sys.version.split()[0]
    state["bytes_type_id_hex"] = hex(id(bytes))
    state["bytearray_type_id_hex"] = hex(id(bytearray))
    write_state(state)
    marker()
    while True:
        time.sleep(1)

def main():
    phase = os.environ.get("ALLOCATOR_PROBE_PHASE", "never_allocated")
    state = {"schema": "cpython-allocator-residue-probe-state/v1", "phase": phase}
    keep = None
    if phase == "never_allocated":
        pass
    elif phase == "live_bytes":
        keep = make_bytes()
        state["object_base_hex"] = hex(id(keep))
        state["payload_addr_hex"] = hex(id(keep) + 32)
        state["object_kind"] = "bytes"
    elif phase in {"freed_bytes", "freed_bytes_minimal", "freed_bytes_gc", "freed_bytes_reused"}:
        obj = make_bytes()
        state["object_base_hex"] = hex(id(obj))
        state["payload_addr_hex"] = hex(id(obj) + 32)
        state["object_kind"] = "bytes"
        state["freed_before_marker"] = True
        state["state_written_before_free"] = True
        if phase == "freed_bytes_reused":
            state["reuse_allocation_count"] = 4096
            state["reuse_allocation_kind"] = "zero_bytes_len32_kept_live"
        state["python_version"] = os.sys.version.split()[0]
        state["bytes_type_id_hex"] = hex(id(bytes))
        state["bytearray_type_id_hex"] = hex(id(bytearray))
        state["gc_after_free"] = phase in {"freed_bytes", "freed_bytes_gc", "freed_bytes_reused"}
        marker_path = os.fsencode(os.environ.get("V2_CAPTURE_MARKER", ""))
        write_state(state)
        del obj
        if phase in {"freed_bytes", "freed_bytes_gc", "freed_bytes_reused"}:
            gc.collect()
        if phase == "freed_bytes_reused":
            keep = [bytes(KEY_LEN) for _ in range(4096)]
        marker_lowlevel(marker_path)
        sleep_forever()
    elif phase == "live_bytearray":
        keep = make_bytearray()
        state["object_base_hex"] = hex(id(keep))
        state["payload_addr_hex"] = hex(ctypes.addressof(ctypes.c_char.from_buffer(keep)))
        state["object_kind"] = "bytearray"
    elif phase in {"wiped_live_bytearray", "wiped_freed_bytearray"}:
        ba = make_bytearray()
        zeros = bytes(KEY_LEN)
        state["object_base_hex"] = hex(id(ba))
        state["payload_addr_hex"] = hex(ctypes.addressof(ctypes.c_char.from_buffer(ba)))
        state["object_kind"] = "bytearray"
        state["wiped_before_marker"] = True
        state["state_written_before_wipe"] = True
        state["freed_before_marker"] = phase == "wiped_freed_bytearray"
        state["python_version"] = os.sys.version.split()[0]
        state["bytes_type_id_hex"] = hex(id(bytes))
        state["bytearray_type_id_hex"] = hex(id(bytearray))
        marker_path = os.fsencode(os.environ.get("V2_CAPTURE_MARKER", ""))
        write_state(state)
        mv = memoryview(ba)
        mv[:] = zeros
        mv.release()
        if phase == "wiped_live_bytearray":
            keep = ba
        else:
            del ba
            gc.collect()
        marker_lowlevel(marker_path)
        sleep_forever()
    else:
        raise SystemExit("unknown phase: " + phase)
    if keep is not None:
        state["kept_live_type"] = type(keep).__name__
    finish(state)

if __name__ == "__main__":
    main()
