"""LA-686/687 regression pins: flag-effect measurement honesty and isolation."""


def test_la686_no_categorical_no_effect_verdict():
    src = open("scripts/measure_flag_effect.py").read()
    assert '"NO-EFFECT"' not in src, "categorical verdict must be gone"
    assert "NO-OBSERVED-EFFECT-ON-SURFACE" in src


def test_la686_measurement_boundary_in_report():
    src = open("scripts/measure_flag_effect.py").read()
    assert "measurement_boundary" in src
    assert "not evidence of ineffectiveness" in src


def test_la687_pythonpath_extends():
    src = open("scripts/measure_flag_effect.py").read()
    assert 'env["PYTHONPATH"] = ROOT\n' not in src.replace(" ", ""), "bare replacement must be gone"
    assert "existing" in src and "os.pathsep" in src


def test_la687_cleanup_exception_safe():
    src = open("scripts/measure_flag_effect.py").read()
    assert "atexit.register" in src, "cleanup must survive exceptional exits"
