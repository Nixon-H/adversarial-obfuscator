"""
bench_threat_coverage.py

Benchmarks for Threat Coverage Mapping (Feature 199).

Measures script scanning, metric scanning, and coverage matrix generation.
"""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


class TestThreatCoverageBenchmarks:
    @pytest.fixture
    def code_dir(self):
        tmpdir = tempfile.mkdtemp()
        sdir = os.path.join(tmpdir, "scripts")
        tdir = os.path.join(tmpdir, "tests")
        os.makedirs(sdir)
        os.makedirs(tdir)
        for i in range(30):
            with open(os.path.join(sdir, f"mod_{i}.py"), "w") as f:
                f.write(f"# obfuscation entropy proof module {i}\n")
        for i in range(20):
            with open(os.path.join(tdir, f"test_{i}.py"), "w") as f:
                f.write(f"# test for angr redteam proof coverage {i}\n")
        yield tmpdir
        import shutil
        shutil.rmtree(tmpdir, ignore_errors=True)

    def test_bench_build_coverage(self, code_dir, benchmark):
        from scripts.threat_coverage.mapper import ThreatCoverageMapper, THREAT_TAXONOMY

        def run():
            mapper = ThreatCoverageMapper(code_dir)
            return mapper.build_coverage()

        cov = benchmark(run)
        # LA-901 expanded the versioned project-local baseline from ten to
        # sixteen threat classes. Pin the live taxonomy contract rather than
        # the stale cardinal number so deliberate taxonomy changes are reviewed.
        assert len(cov) == len(THREAT_TAXONOMY)
        assert [entry.threat for entry in cov] == [t.name for t in THREAT_TAXONOMY]

    def test_bench_coverage_matrix(self, code_dir, benchmark):
        from scripts.threat_coverage.mapper import ThreatCoverageMapper, THREAT_TAXONOMY

        mapper = ThreatCoverageMapper(code_dir)
        mapper.build_coverage()

        def run():
            return mapper.coverage_matrix()

        matrix = benchmark(run)
        assert len(matrix) == len(THREAT_TAXONOMY)
        assert set(matrix) == {t.name for t in THREAT_TAXONOMY}
        assert all(set(v) == {"has_features", "has_metrics", "has_verifications"}
                   for v in matrix.values())

    def test_bench_scan_scripts_for_features(self, code_dir, benchmark):
        from scripts.threat_coverage.mapper import ThreatCoverageMapper, THREAT_TAXONOMY

        mapper = ThreatCoverageMapper(code_dir)

        def run():
            mapper.scan_scripts_for_features()
            return len(mapper._features_cache)

        n = benchmark(run)
        assert n == len(THREAT_TAXONOMY)
        assert set(mapper._features_cache) == {t.name for t in THREAT_TAXONOMY}

    def test_bench_empty_dir(self, benchmark):
        from scripts.threat_coverage.mapper import ThreatCoverageMapper, THREAT_TAXONOMY

        def run():
            mapper = ThreatCoverageMapper("/tmp/nonexistent_threat")
            return mapper.build_coverage()

        cov = benchmark(run)
        assert len(cov) == len(THREAT_TAXONOMY)
        assert all(not entry.features and not entry.metrics and not entry.verifications
                   for entry in cov)
