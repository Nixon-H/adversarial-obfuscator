"""LA-583/584/585 regression pins: fuzz-harness oracle and resource honesty."""
import json
import sys

sys.path.insert(0, ".")
sys.argv = ["x"]
import scripts.fuzz.nx_fuzz as nx

nx._load_parsers()


def test_la583_known_good_baseline_exists_and_populates():
    assert hasattr(nx, "_KNOWN_GOOD_DIGESTS")
    src = open("scripts/fuzz/nx_fuzz.py").read()
    assert "_KNOWN_GOOD_DIGESTS.add" in src, \
        "baseline must populate from legitimate builder seeds"


def test_la583_legitimate_acceptance_not_reported_as_bug():
    src = open("scripts/fuzz/nx_fuzz.py").read()
    assert "not in _KNOWN_GOOD_DIGESTS" in src, \
        "only digests outside the builder baseline may be refused"


def test_la584_oracle_checks_determinism_and_sensitivity():
    src = open("scripts/fuzz/nx_fuzz.py").read()
    body = src[src.index("def fuzz_state"):]
    assert "non-deterministic" in body
    assert "insensitive to the count field" in body
    assert "insensitive to section salt" in body
    assert "canonicalization" in body


def test_la584_valid_input_no_false_positive():
    crashes = []
    orig = nx._refuse_if_accepted
    nx._refuse_if_accepted = lambda c, m: crashes.append(m) if c else None
    try:
        good = json.dumps({"sections": [{"i": 0, "salt": "aa"}, {"i": 1, "salt": "bb"}],
                           "count": 2, "total": 100}).encode()
        nx.fuzz_state(good)
        assert crashes == [], "well-formed input must not fire the oracle"
        perm = json.dumps({"sections": [{"i": 1, "salt": "bb"}, {"i": 0, "salt": "aa"}],
                           "count": 2, "total": 100}).encode()
        nx.fuzz_state(perm)
        assert crashes == [], "permuted distinct sections must digest canonically"
    finally:
        nx._refuse_if_accepted = orig


def test_la585_resource_limits_and_crash_retention():
    src = open("scripts/fuzz/nx_fuzz.py").read()
    assert "RLIMIT_AS" in src and "setrlimit" in src
    assert "-artifact_prefix=" in src
    assert "crash_fixtures" in src
    assert "shutil.rmtree(corpus" in src
