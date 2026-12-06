import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.bninja_bench import BinaryNinjaBenchmark, BinaryNinjaSimulator


class TestBinaryNinjaSimulator:
    """
    TestBinaryNinjaSimulator
    
    Positive test cases for binaryninjasimulator.
    """
    def test_bninja_simulator(self):
        # LA-489 reconciliation: maximum resistance for empty input was the
        # exact fabrication.  Resistance estimates now scale with real
        # signal: empty input means no protection, hence low resistance.
        sim = BinaryNinjaSimulator()
        result = sim.simulate({})
        assert all(v <= 10 for v in result.values() if isinstance(v, (int, float))), \
            "empty input must not produce resistance evidence"

    def test_scores_range(self):
        sim = BinaryNinjaSimulator()
        result = sim.simulate({})
        assert all(0 <= v <= 100 for v in result.values() if isinstance(v, (int, float)))

    def test_higher_complexity_lower(self):
        sim = BinaryNinjaSimulator()
        easy = sim.simulate({'protected_blocks': 0, 'protected_opaque_predicates': 0, 'protected_mba_depth': 0})
        hard = sim.simulate({'protected_blocks': 500, 'protected_opaque_predicates': 100, 'protected_mba_depth': 50})
        # resistance direction: MORE protection means HARDER for the tool,
        # hence higher resistance scores -- the pre-LA-503 ladder was inverted
        assert hard['il_translation'] > easy['il_translation']
        assert hard['analysis_completeness'] > easy['analysis_completeness']
        assert hard['hlil_quality'] > easy['hlil_quality']

    def test_benchmark_returns_dict(self):
        bench = BinaryNinjaBenchmark()
        result = bench.run("/nonexistent/file.bin")
        # LA-491/492 honest contract: results carry evidence typing;
        # simulation is honestly labeled, never maximum-resistance fabrication
        assert isinstance(result, dict)
        assert "evidence_type" in result
        if result.get("tool") == "simulator":
            assert result["evidence_type"] == "simulated_projection"
