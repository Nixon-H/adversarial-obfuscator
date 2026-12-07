"""LA-711/712/713 regression pins: poly-engine environment binding honesty."""
import sys

sys.path.insert(0, ".")
from scripts.poly.poly_engine import PolyEngine


def test_la713_fingerprint_seed_independent():
    e1 = PolyEngine(seed=42)
    e2 = PolyEngine(seed=999)
    assert e1._compute_fingerprint() == e2._compute_fingerprint(), \
        "environment identity must not depend on instance seed"


def test_la713_instance_binding_seed_dependent():
    e1 = PolyEngine(seed=42)
    e2 = PolyEngine(seed=999)
    assert e1._compute_instance_binding() != e2._compute_instance_binding()


def test_la711_roundtrip_correct_environment():
    e = PolyEngine(seed=42)
    result = e.encrypt_for_environment(b"hello world")
    ns = {}
    exec(result["decrypt_code"], ns)
    assert ns.get("__result") == b"hello world"


def test_la712_library_probe_no_import_execution():
    # probing must not execute module import side effects
    e = PolyEngine(seed=1)
    libs = e.probe_available_libraries()
    assert isinstance(libs, dict)
    # values are version strings or empty/present markers, never modules
    for v in libs.values():
        assert isinstance(v, str)


def test_la712_env_vars_never_leak_values():
    import os
    e = PolyEngine(seed=1)
    probe = e.probe_environment_variables()
    for key, val in probe.items():
        assert val == "set", "values must never be retained"
        actual = os.environ.get(key)
        if actual:
            assert actual not in str(val)


def test_la711_template_enforces_environment():
    src = open("scripts/poly/poly_engine.py").read()
    # the runtime template must recompute the fingerprint from live probes
    assert "__probe_cpu_features()" in src
    assert "POLYENVOK" in src, "fail-closed authentication must be present"
