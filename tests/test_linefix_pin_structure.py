"""LA-233: --pin-structure must pin emitter structure only, never key material.

Pre-fix, the pin block monkeypatched ``secrets.token_bytes``,
``secrets.token_hex``, ``secrets.randbelow``, ``secrets.choice`` and
``os.urandom`` process-globally and permanently to a fixed
``random.Random(0x5EED + 1)`` stream, and re-drew the string-table keys
from it. That contradicts the documented contract ("key material is not
pinned, so artefacts are not byte-identical") and poisons every later key
draw in the process, including unrelated future builds. Structural draws
now reach the pinned stream through ``set_structure_rng`` and the
``_struct_*`` helpers; the secrets monkeypatching is gone.
"""
from pathlib import Path as _Pth

_REPO_ROOT = _Pth(__file__).resolve().parents[1]

PIPELINE = None


def _pipeline():
    global PIPELINE
    if PIPELINE is None:
        with open(str(_REPO_ROOT) + '/obfuscator/core/pipeline.py') as fh:
            PIPELINE = fh.read()
    return PIPELINE


def _pin_block():
    src = _pipeline()
    i = src.find('if getattr(args, "pin_structure", False):')
    assert i != -1
    # the block ends where the licence-binding section begins
    j = src.find('_core_so = getattr(args, "_core_so", None)', i)
    assert j != -1
    return src[i:j]


def test_no_secrets_monkeypatching_in_pin_block():
    block = _pin_block()
    assert '_sec.token_bytes = lambda' not in block
    assert '_sec.token_hex = lambda' not in block
    assert '_sec.randbelow = lambda' not in block
    assert '_sec.choice = lambda' not in block
    assert 'os.urandom = lambda n: bytes(_kr' not in block


def test_no_key_material_redraw_in_pin_block():
    block = _pin_block()
    assert 'STRING_SESSION_KEY' not in block, \
        'string session key is key material — must not be pinned'
    assert 'STRING_TABLE_KEYS' not in block, \
        'string table keys are key material — must not be pinned'


def test_structure_pinning_infrastructure_retained():
    block = _pin_block()
    assert 'set_structure_rng' in block or '_ssr' in block, \
        'structure pinning itself must survive — the feature is contractually documented'
    assert '_V["PART_PREFIX"]' in block, 'structural name pinning must survive'


def test_structural_draws_route_through_structure_rng():
    src = _pipeline()
    assert 'vm_seed1 = _struct_randbelow(256)' in src, \
        'VM op-map seeds are structural (contract) and must route through the pinned stream'
    assert 'secrets.randbelow(256)' not in src.replace('_orig_randbelow = secrets.randbelow', '').replace('secrets.randbelow = lambda', '').replace('secrets.randbelow, secrets.token_bytes', '')
    assert "_struct_choice(['A', 'B'])" in src, 'table picks must route through the pinned stream'


def test_behavioral_no_process_poisoning():
    """The pin sequence must leave the real secrets machinery in place."""
    import secrets
    import random as _r
    from obfuscator.core.sources import (
        set_structure_rng, _struct_randbelow, generate_recipe)
    real = secrets.token_bytes
    _r.seed(0x5EED)
    set_structure_rng(_r.Random(0x5EED))
    try:
        assert secrets.token_bytes is real
        d1 = (_struct_randbelow(256), generate_recipe(6))
        set_structure_rng(_r.Random(0x5EED))
        d2 = (_struct_randbelow(256), generate_recipe(6))
        assert d1 == d2, 'structure draws must reproduce under the same pin seed'
        # two independent draws differing is near-certain proof the real
        # CSPRNG is in place; a pinned stream would reproduce exactly
        k1, k2 = secrets.token_bytes(32), secrets.token_bytes(32)
        assert k1 != k2 and len(k1) == 32
    finally:
        set_structure_rng(None)
