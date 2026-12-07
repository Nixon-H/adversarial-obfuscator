"""LA-783 regression pins: hidden-import scan is broadened and fail-closed."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from scripts.pyinstaller_spec import (  # noqa: E402
    HiddenImportScanError,
    collect_hidden_imports,
)


def test_malformed_source_raises_instead_of_empty_complete_answer():
    with pytest.raises(HiddenImportScanError, match="malformed Python source"):
        collect_hidden_imports("def broken(:\n")


def test_literal_dunder_import_is_discovered():
    assert collect_hidden_imports("__import__('requests')\n") == ["requests"]


def test_literal_importlib_import_module_is_discovered():
    source = "import importlib\nimportlib.import_module('numpy.linalg')\n"
    assert collect_hidden_imports(source) == ["numpy"]


def test_runtime_selected_dynamic_import_raises_with_partial_evidence():
    source = (
        "import requests\n"
        "import importlib\n"
        "name = 'numpy'\n"
        "importlib.import_module(name)\n"
    )
    with pytest.raises(HiddenImportScanError) as excinfo:
        collect_hidden_imports(source)
    err = excinfo.value
    assert "runtime-selected" in str(err)
    assert err.partial_imports == ["requests"]
    assert err.unresolved_dynamic


def test_static_stdlib_and_third_party_behavior_unchanged():
    source = "import os\nimport requests\nfrom Crypto.Cipher import AES\n"
    assert collect_hidden_imports(source) == ["Crypto", "requests"]
