"""
Tests for unified evaluation report (Phase 4).
"""
import json  # noqa: F401 (this line binds a name used by an embedded template)
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.unified_report import generate_evaluation_report
from scripts.evaluation.runtime_overhead import measure_runtime_overhead
from scripts.evaluation.binary_size import measure_binary_size, measure_size_overhead


SAMPLE_OBFUSCATED = """
import sys
def _0xa1b2c3d4(x):
    if __debug__:
        return 0
    _0xe5f6a7b8 = 0
    for _0xc9d0e1f2 in range(x):
        _0xe5f6a7b8 += _0xc9d0e1f2
    return _0xe5f6a7b8

if __name__ == "__main__":
    print(_0xa1b2c3d4(10))
"""


def _source(path):
    path.write_text(SAMPLE_OBFUSCATED, encoding="utf-8")
    return str(path)


class TestRuntimeOverhead:
    def test_measure_execution_time(self, tmp_path):
        source = _source(tmp_path / "sample.py")
        result = measure_runtime_overhead(source, source, iterations=2)
        assert result["overhead_ratio"] > 0
        assert "mean" in result["unprotected"]
        assert "mean" in result["protected"]


class TestBinarySize:
    def test_measure_size(self, tmp_path):
        source = _source(tmp_path / "sample.py")
        result = measure_binary_size(source)
        assert result["bytes"] > 0
        assert result["exists"]

    def test_size_overhead(self, tmp_path):
        small = _source(tmp_path / "small.py")
        large_path = tmp_path / "large.py"
        large_path.write_text(SAMPLE_OBFUSCATED * 2, encoding="utf-8")
        result = measure_size_overhead(small, str(large_path))
        assert result["overhead_ratio"] > 1.0
        assert result["unprotected"]["bytes"] > 0
        assert result["protected"]["bytes"] > result["unprotected"]["bytes"]


class TestUnifiedReport:
    def test_generate_report(self, tmp_path):
        source = _source(tmp_path / "sample.py")
        out_path = str(tmp_path / "test_eval_report.json")
        report = generate_evaluation_report(
            obfuscated_source_path=source,
            original_source_path=source,
            output_path=out_path,
        )
        assert isinstance(report, dict)
        assert "metrics" in report
        assert "summary" in report
        assert report["summary"]["total_metrics"] == 9
        assert os.path.exists(out_path)
