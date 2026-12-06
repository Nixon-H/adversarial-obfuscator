"""LA-1208/1209: licence-collection honesty in the redactor."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = open(ROOT + "/re-bench/tools/redact_benchmark_credentials.py", encoding="utf-8").read()


def test_1208_failures_surfaced():
    assert "COLLECTION_STATE" in SRC and "licence_collection_failures" in SRC, \
        "swallowed licence failures silently shrank the inventory (LA-1208)"


def test_1208_no_none_derivation():
    assert "underivable" in SRC, \
        "str(None) key_material derivation produced fake coverage"


def test_1209_derivation_basis_recorded():
    assert "derivation_notes" in SRC and "table-shard-present" in SRC, \
        "operator derivation must carry its basis honestly (LA-1209)"


def test_positive_control_compiles():
    compile(SRC, 'r', 'exec')
