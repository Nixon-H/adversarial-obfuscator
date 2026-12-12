"""Fixed-maximum enforcement at the transformer boundary."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest

from obfuscator.core.pipeline import ObfuscationTransformer
from obfuscator.opt_levels import ALL_FLAGS, describe, resolve


def _run(source, options, seed=1234):
    t = ObfuscationTransformer(seed=seed)
    return t.transform(source, options=dict(options))


def test_maximum_resolves_every_canonical_flag():
    resolved = resolve(5)
    assert set(resolved) == set(ALL_FLAGS)
    assert all(resolved.values())


def test_default_transform_is_maximum_and_valid_python():
    src = "def f(a):\n    return a + 1\n"
    out = _run(src, {})
    assert isinstance(out, str) and out.strip()
    compile(out, "<t>", "exec")


def test_explicit_false_beats_nothing_and_is_rejected():
    src = "def f():\n    x = 3 + 5\n    return x\n"
    with pytest.raises(ValueError, match="unconditional"):
        _run(src, {"mba_subs": False})


def test_invalid_or_submaximum_level_raises():
    for level in (0, 1, 2, 3, 4, 99, -1):
        with pytest.raises(ValueError):
            _run("x = 1\n", {"opt_level": level})


def test_describe_mentions_fixed_maximum():
    text = describe(5)
    assert "5" in text
    assert "fixed maximum" in text


def test_source_tracking_recorded():
    """Seed determinism at the transformer boundary, and flags accepted."""
    payload = (
        "def work(n):\n"
        "    total = 0\n"
        "    for i in range(n):\n"
        "        if i % 2:\n"
        "            total += i\n"
        "        else:\n"
        "            total -= 1\n"
        "    return total\n"
    )
    a = ObfuscationTransformer(seed=1).transform(payload, {"opt_level": 5})
    b = ObfuscationTransformer(seed=1).transform(payload, {"opt_level": 5})
    c = ObfuscationTransformer(seed=2).transform(payload, {"opt_level": 5})
    assert isinstance(a, str) and a.strip(), "transform produced nothing"
    assert a == b, "same seed must reproduce the same artefact"
    assert a != c, "a different seed must produce a different artefact"
    compile(a, "<transformed>", "exec")
