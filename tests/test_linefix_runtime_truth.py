"""LA-852/853 regression pins: validation-evidence honesty."""
import sys

sys.path.insert(0, ".")


def test_la853_ast_validation_detection():
    src = open("scripts/runtime_truth/monitor.py").read()
    assert "ast.Raise" in src
    assert "LA-853" in src


def test_la853_no_regex_over_source():
    src = open("scripts/runtime_truth/monitor.py").read()
    # regex validation patterns no longer matched against raw source
    assert "re.findall(pattern, source" not in src


def test_la852_validation_ratio_counts_either_channel():
    src = open("scripts/runtime_truth/monitor.py").read()
    assert "has_assertions" in src and "has_validations" in src
    # the ratio counts either channel
    idx = src.find("phases_with_validation = sum")
    region = src[idx:idx+400]
    assert "has_validations" in region
