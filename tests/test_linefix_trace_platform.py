"""LA-642 regression pins: Linux procfs introspection is capability-explicit.

Pre-fix non-Linux platforms, missing /proc files, malformed status data, and a
genuine negative debugger verdict all collapsed into the same False/empty
values.  The monitor now exposes granular capability metadata and raises a
distinct IntrospectionUnavailableError whenever the platform cannot answer.
"""

import sys

import pytest

from scripts.kernel_assist.detector import KernelCapabilities
from scripts.kernel_assist.trace_monitor import (
    IntrospectionUnavailableError,
    TraceMonitor,
)


def _monitor(tmp_path, platform_system="linux", status=None, maps=None):
    proc_self = tmp_path / "self"
    proc_self.mkdir(parents=True, exist_ok=True)
    if status is not None:
        (proc_self / "status").write_text(status, encoding="utf-8")
    if maps is not None:
        (proc_self / "maps").write_text(maps, encoding="utf-8")
    return TraceMonitor(
        KernelCapabilities(),
        proc_root=str(tmp_path),
        platform_system=platform_system,
    )


_STATUS_TRACED = "Name: probe\nPid: 42\nTracerPid:\t123\n"
_STATUS_CLEAN = "Name: probe\nPid: 42\nTracerPid:\t0\n"
_MAPS = "00400000-00452000 r-xp 00000000 08:01 123456 /bin/probe\n"


def test_custom_linux_procfs_positive_controls_traced_and_clean(tmp_path):
    traced = _monitor(tmp_path / "traced", status=_STATUS_TRACED, maps=_MAPS)
    capability = traced.introspection_capability()
    assert capability["supported"] is True
    assert capability["platform_supported"] is True
    assert capability["operations"] == {
        "detect_debugger": True,
        "get_process_status": True,
        "read_memory_maps": True,
    }
    assert traced.detect_debugger() is True
    assert traced.get_process_status()["TracerPid"] == "123"
    row = traced.read_memory_maps()[0]
    assert row["addr_start"] == "00400000"
    assert row["addr_end"] == "00452000"
    assert row["pathname"] == "/bin/probe"

    clean = _monitor(tmp_path / "clean", status=_STATUS_CLEAN, maps=_MAPS)
    assert clean.detect_debugger() is False, (
        "a measured TracerPid zero remains a legitimate negative, distinct from unsupported"
    )


def test_non_linux_is_unsupported_even_when_lookalike_proc_files_exist(tmp_path):
    monitor = _monitor(
        tmp_path,
        platform_system="darwin",
        status=_STATUS_CLEAN,
        maps=_MAPS,
    )
    capability = monitor.introspection_capability()
    assert capability["platform_supported"] is False
    assert capability["supported"] is False
    assert capability["operations"]["detect_debugger"] is False
    assert "unsupported on platform" in capability["detail"]

    for call in (monitor.detect_debugger, monitor.read_memory_maps, monitor.get_process_status):
        with pytest.raises(IntrospectionUnavailableError, match="unsupported on platform"):
            call()


def test_linux_missing_procfs_is_distinct_from_negative_measurement(tmp_path):
    monitor = _monitor(tmp_path, platform_system="linux")
    capability = monitor.introspection_capability()
    assert capability["platform_supported"] is True
    assert capability["supported"] is False
    assert capability["status_present"] is False
    assert capability["maps_present"] is False
    assert "missing" in capability["detail"]

    with pytest.raises(IntrospectionUnavailableError, match="cannot read"):
        monitor.detect_debugger()
    with pytest.raises(IntrospectionUnavailableError, match="cannot read"):
        monitor.get_process_status()
    with pytest.raises(IntrospectionUnavailableError, match="cannot read"):
        monitor.read_memory_maps()


def test_missing_or_malformed_tracerpid_never_means_no_debugger(tmp_path):
    missing = _monitor(
        tmp_path / "missing",
        status="Name: probe\nPid: 42\n",
        maps=_MAPS,
    )
    with pytest.raises(IntrospectionUnavailableError, match="TracerPid missing"):
        missing.detect_debugger()

    malformed = _monitor(
        tmp_path / "malformed",
        status="Name: probe\nPid: 42\nTracerPid: not-a-pid\n",
        maps=_MAPS,
    )
    with pytest.raises(IntrospectionUnavailableError, match="malformed TracerPid"):
        malformed.detect_debugger()


def test_empty_procfs_payloads_are_capability_failures_not_empty_measurements(tmp_path):
    monitor = _monitor(tmp_path, status="", maps="")
    with pytest.raises(IntrospectionUnavailableError, match="no key/value rows"):
        monitor.get_process_status()
    with pytest.raises(IntrospectionUnavailableError, match="no parseable mappings"):
        monitor.read_memory_maps()


def test_real_host_capability_and_legacy_queries_agree():
    monitor = TraceMonitor(KernelCapabilities())
    capability = monitor.introspection_capability()
    if sys.platform.startswith("linux") and capability["supported"]:
        assert isinstance(monitor.detect_debugger(), bool)
        assert monitor.get_process_status()
        assert monitor.read_memory_maps()
    else:
        assert capability["platform_supported"] is False or not capability["supported"]
        with pytest.raises(IntrospectionUnavailableError):
            monitor.detect_debugger()


def test_query_methods_have_no_diagnostic_swallowing_catch_all():
    import inspect

    for method in (
        TraceMonitor.detect_debugger,
        TraceMonitor.read_memory_maps,
        TraceMonitor.get_process_status,
    ):
        src = inspect.getsource(method)
        assert "except Exception" not in src
        assert "return False" not in src or method is TraceMonitor.detect_debugger
