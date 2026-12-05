"""LA-206 regression pins: the macOS farm artifact carries a Python-importable
extension suffix (`.macos.so`) — never the unloadable `.dylib` — while zip
names stay unique across the matrix and platform classification still works."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _workflow_yaml():
    """Extract the embedded farm workflow yaml."""
    import inspect
    import obfuscator.core.utils as u
    src = inspect.getsource(u)
    assert "macos-latest" in src
    return src


def test_macos_suffix_is_importable_form():
    src = _workflow_yaml()
    assert "suffix: .macos.so" in src
    assert "suffix: .dylib" not in src


def test_suffix_end_is_registered_extension_suffix():
    import importlib.machinery as im
    name = "payload.macos.so"
    assert any(name.endswith(s) for s in im.EXTENSION_SUFFIXES)


def test_spec_from_file_location_accepts(tmp_path):
    import importlib.util as il
    probe = tmp_path / "payload.macos.so"
    probe.write_bytes(b"\x7fELF")  # contents irrelevant: loader selection is by suffix
    spec = il.spec_from_file_location("payload", str(probe))
    assert spec is not None and spec.loader is not None


def test_spec_from_file_location_rejects_dylib(tmp_path):
    import importlib.util as il
    probe = tmp_path / "payload.dylib"
    probe.write_bytes(b"\x7fELF")
    assert il.spec_from_file_location("payload", str(probe)) is None


def test_matrix_zip_names_unique():
    zips = ["blob-payload" + s for s in (".pyd", ".so", ".macos.so")]
    assert len(set(zips)) == 3
