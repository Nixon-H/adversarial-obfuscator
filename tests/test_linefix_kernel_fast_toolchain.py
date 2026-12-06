"""LA-1597 pins: unavailable native toolchain is explicit test failure."""

import pytest
from _pytest.outcomes import Failed

from tests.test_kernel_fast import _require_native_kernel


def test_toolchain_absence_fails_instead_of_skipping_native_parity():
    with pytest.raises(Failed, match="native fast-kernel toolchain unavailable: no compiler"):
        _require_native_kernel(None, "no compiler")


def test_compiled_kernel_path_is_accepted_when_present(tmp_path):
    artifact = tmp_path / "kernel.so"
    artifact.write_bytes(b"placeholder")
    _require_native_kernel(str(artifact), "unused")


def test_fastmod_fixture_body_fails_when_compiler_unavailable(
        monkeypatch, tmp_path_factory):
    import tests.test_kernel_fast as kernel_fast

    monkeypatch.setattr(
        kernel_fast, "cythonize_kernel",
        lambda pyx, outdir: (None, "forced unavailable"))
    with pytest.raises(Failed, match="native fast-kernel toolchain unavailable"):
        kernel_fast.fastmod.__wrapped__(tmp_path_factory)
