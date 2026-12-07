"""LA-1587 pins: proof oracle covers real signatures, types, and functions."""

from scripts.proof_soundness.oracle import TransformationOracle


def test_oracle_detects_mutation_in_second_module_level_function():
    oracle = TransformationOracle(random_inputs=8)
    original = "def f(x):\n    return x + 1\n\ndef g(x):\n    return x + 1\n"
    modified = "def f(x):\n    return x + 1\n\ndef g(x):\n    return x + 2\n"
    assert oracle.is_truly_different(original, modified) is True
    classified = oracle.classify_difference(original, modified)
    assert classified["sample_size"] == 16


def test_oracle_passes_keyword_only_parameters_by_name():
    oracle = TransformationOracle(random_inputs=8)
    original = "def f(x, *, scale):\n    return x + scale\n"
    modified = "def f(x, *, scale):\n    return x + scale + 1\n"
    assert oracle.is_truly_different(original, modified) is True


def test_oracle_type_matrix_reaches_string_behavior():
    oracle = TransformationOracle(random_inputs=10)
    original = "def f(x):\n    return x if isinstance(x, str) else 0\n"
    modified = "def f(x):\n    return x + '!' if isinstance(x, str) else 0\n"
    assert oracle.is_truly_different(original, modified) is True


def test_oracle_probe_inputs_are_not_contaminated_by_mutation():
    oracle = TransformationOracle(random_inputs=12)
    source = "def f(x):\n    x.append(1) if isinstance(x, list) else None\n    return len(x) if isinstance(x, list) else 0\n"
    assert oracle.check_semantic_equivalence(source, source) is True


def test_oracle_observes_module_global_state_transition():
    oracle = TransformationOracle(random_inputs=8)
    original = "count = 0\ndef f(x):\n    global count\n    count += 1\n    return count\n"
    modified = "count = 100\ndef f(x):\n    global count\n    count += 1\n    return count\n"
    assert oracle.is_truly_different(original, modified) is True


def test_oracle_uses_defaults_and_explicit_values():
    oracle = TransformationOracle(random_inputs=9)
    original = "def f(x, scale=1):\n    return x + scale\n"
    modified = "def f(x, scale=2):\n    return x + scale\n"
    # If defaulted parameters were always supplied explicitly, the changed
    # default would be invisible.  Sometimes omitting it is required evidence.
    assert oracle.is_truly_different(original, modified) is True
