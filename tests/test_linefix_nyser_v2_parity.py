"""Embedded runtime _nyser_loads must match the producer wire format.

The producer (obfuscator/nyser.py) bumped to FORMAT_VERSION 2 when LA-171
added co_qualname serialization, but the minimal loader embedded in the
hybrid-loader template still gated on version 1 -- every NYSER1 payload
produced by the build died at runtime with "unsupported NYSER1 format".
The embedded reader must gate on the same version, consume the qualname
node, and decode strings with the producer's surrogatepass error handler.
"""
import re
from pathlib import Path as _Pth
_REPO_ROOT = _Pth(__file__).resolve().parents[1]

# Behavioral roundtrip coverage lives in
# tests/test_hybrid_loader.py::test_nyser_embedded_path -- the reference
# harness whose failure exposed this defect. These pins guard the parity
# contract against re-drift when the producer format next bumps.

PIPELINE = None
NYSER = None


def _pipeline():
    global PIPELINE
    if PIPELINE is None:
        with open(str(_REPO_ROOT) + '/obfuscator/core/pipeline.py') as fh:
            PIPELINE = fh.read()
    return PIPELINE


def _nyser():
    global NYSER
    if NYSER is None:
        with open(str(_REPO_ROOT) + '/obfuscator/nyser.py') as fh:
            NYSER = fh.read()
    return NYSER


def test_embedded_loader_gates_on_producer_version():
    m = re.search(r'FORMAT_VERSION\s*=\s*(\d+)', _nyser())
    assert m, 'producer FORMAT_VERSION not found'
    version = m.group(1)
    embedded = re.search(r'blob\[4\]\s*!=\s*(\d+)', _pipeline())
    assert embedded, 'embedded version gate not found'
    assert embedded.group(1) == version, \
        'embedded gate %s != producer version %s' % (embedded.group(1), version)


def test_embedded_loader_consumes_qualname():
    i = _pipeline().find('def _nyser_loads(blob):')
    assert i != -1
    j = _pipeline().find('def _exec_fallback', i)
    body = _pipeline()[i:j]
    assert 'co_qualname' in body, 'embedded reader never threads co_qualname'


def test_embedded_loader_surrogatepass_parity():
    i = _pipeline().find('def _nyser_loads(blob):')
    j = _pipeline().find('def _exec_fallback', i)
    body = _pipeline()[i:j]
    assert 'surrogatepass' in body, \
        'embedded reader would crash on lone-surrogate strings the producer emits'
