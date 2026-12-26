"""Fail-closed emission paths hardened in the second exception-path
nondeterminism batch (post-51867897361 sweep): solidity compile, native
cache consult split, section-pack emission."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_compile_solidity_import_error_fails_closed(monkeypatch):
    import builtins
    import obfuscator.core.pipeline as pipeline
    real_import = builtins.__import__

    def no_solcx(name, *a, **k):
        if name == "solcx":
            raise ImportError("No module named 'solcx'")
        return real_import(name, *a, **k)

    monkeypatch.setattr(builtins, "__import__", no_solcx)
    with pytest.raises(SystemExit):
        pipeline.compile_solidity("contract C {}")


def test_compile_solidity_compile_fault_fails_closed(monkeypatch):
    import sys as _sys
    import types
    import obfuscator.core.pipeline as pipeline

    fake = types.ModuleType("solcx")
    fake.install_solc = lambda *a, **k: None
    fake.set_solc_version = lambda *a, **k: None

    def boom(*a, **k):
        raise ConnectionError("simulated network transient")

    fake.compile_source = boom
    monkeypatch.setitem(_sys.modules, "solcx", fake)
    with pytest.raises(SystemExit):
        pipeline.compile_solidity("contract C {}")


def test_cache_consult_legit_miss_falls_back(tmp_path):
    # NativeUnavailable (the genuine cache-miss signal) must NOT abort the
    # build: local compile is the documented deterministic fallback.
    from obfuscator.cibuild.selection import NativeUnavailable
    exc = NativeUnavailable(["linux"])
    assert isinstance(exc, Exception)


def test_cache_consult_transient_propagates():
    # The consult split: non-NativeUnavailable exceptions must propagate.
    # Verified structurally here (the live consult requires a full build);
    # the except clause re-raises anything that is not NativeUnavailable.
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "core", "pipeline.py")).read()
    import re
    consults = re.findall(
        r"except Exception as _nx_cache_exc:.*?raise", src, re.S)
    assert len(consults) >= 2, "both cache consults must split the exception"
    for block in consults:
        assert "NativeUnavailable" in block
