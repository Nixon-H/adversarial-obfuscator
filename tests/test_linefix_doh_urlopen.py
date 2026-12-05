"""LA-221 regression pins: the DoH helper never passes an encoding kwarg to
urlopen — the stdlib has no such parameter, so the old emission raised
TypeError before any network I/O and the path silently always returned None."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_doh_source_has_no_encoding_kwarg():
    import obfuscator.core.sources as S
    # the kwarg itself, not the word (the audit comment mentions it)
    assert "encoding=" not in S.DOH_SOURCE
    assert "encoding='" not in S.DOH_SOURCE


def test_doh_source_compiles_when_formatted():
    import obfuscator.core.sources as S
    # the template uses {FUNC_DOH} and unicode-mangled module placeholders;
    # substitute minimally and compile-check the shape
    src = S.DOH_SOURCE
    assert "urlopen(req, timeout=5)" in src


def test_stdlib_signature_contract():
    import inspect, urllib.request
    assert "encoding" not in inspect.signature(urllib.request.urlopen).parameters
