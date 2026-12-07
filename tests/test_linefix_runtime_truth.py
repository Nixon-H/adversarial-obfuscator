"""LA-852/853 regression pins: validation-evidence honesty.

LA-1444 note: the evidence model moved from static source shape to executed
runtime traces.  The LA-853 AST-verified validation detection survives inside
scan_validation_sites -- the site map that interprets runtime line execution.
The LA-852 either-channel validation ratio survives in strictly stronger
form: the score now counts either EXECUTED channel (assertions_executed or
validations_executed), both of which are runtime measurements rather than
static presence flags.
"""
import sys

sys.path.insert(0, ".")


def test_la853_ast_validation_detection():
    src = open("scripts/runtime_truth/monitor.py").read()
    assert "ast.Raise" in src
    assert "LA-853" in src
    # the AST-verified constructs live in the site-map scanner
    assert "scan_validation_sites" in src
    idx = src.find("def scan_validation_sites")
    region = src[idx:idx + 3000]
    assert "ast.Raise" in region
    assert "sys.exit" in region


def test_la853_no_regex_over_source():
    src = open("scripts/runtime_truth/monitor.py").read()
    # regex validation patterns no longer matched against raw source
    assert "re.findall(pattern, source" not in src


def test_la852_validation_ratio_counts_either_channel():
    src = open("scripts/runtime_truth/monitor.py").read()
    # the validated count requires BOTH a completed traced execution AND at
    # least one exercised validation channel -- either executed assertions
    # or executed validations, both runtime-measured.
    idx = src.find("validated = sum")
    assert idx != -1
    region = src[idx:idx + 600]
    assert "assertions_executed" in region
    assert "validations_executed" in region
    assert "completed" in region
