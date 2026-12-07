import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.benchmark.hybrid_bench import HybridBenchmark


class TestHybridBenchmark:
    """
    TestHybridBenchmark
    
    Positive test cases for hybridbenchmark.
    """
    def test_time_estimate_increases_with_protection(self):
        hb = HybridBenchmark()
        low = hb.estimate({'cfg_entropy': {'entropy_ratio': 1.0}, 'cyclomatic_complexity': {'complexity_ratio': 1.0}})
        high = hb.estimate({'cfg_entropy': {'entropy_ratio': 5.0}, 'cyclomatic_complexity': {'complexity_ratio': 5.0},
                            'protected_opaque_predicates': 50, 'protected_mba_depth': 10, 'fragment_count': 20, 'vm_instructions': 500})
        assert high['time_estimate'] > low['time_estimate']

    def test_success_probability_decreases(self):
        hb = HybridBenchmark()
        low = hb.estimate({'cfg_entropy': {'entropy_ratio': 1.0}})
        high = hb.estimate({'cfg_entropy': {'entropy_ratio': 10.0}, 'protected_mba_depth': 20, 'fragment_count': 50})
        assert high['success_probability'] < low['success_probability']

    def test_cost_estimate_uses_controlled_economic_oracle(self, monkeypatch):
        """LA-1265: cost accounting is checked against independent arithmetic,
        not by re-deriving the implementation's incidental default constant."""
        import scripts.benchmark.hybrid_bench as hbmod
        monkeypatch.setattr(hbmod, 'COST_PER_ANALYST_HOUR', 10.0)
        monkeypatch.setattr(hbmod, 'AI_TOOL_COST_PER_RUN', 7.0)
        hb = HybridBenchmark()
        result = hb.estimate({'cfg_entropy': {'entropy_ratio': 1.0},
                              'cyclomatic_complexity': {'complexity_ratio': 1.0}})
        # Baseline complexity is zero.  Analyst time is the sum of the four
        # documented base phase hours (2+8+1+4); exactly two phases are AI
        # tool runs.  With controlled prices this is 15*10 + 2*7 = 164.
        assert result['time_estimate'] == 15.0
        assert result['cost_estimate'] == 164.0

    def test_overall_success_is_product_of_sequential_phase_probabilities(self):
        hb = HybridBenchmark()
        result = hb.estimate({'cfg_entropy': {'entropy_ratio': 2.0},
                              'protected_mba_depth': 2})
        product = 1.0
        for phase in result['phases'].values():
            product *= phase['success_probability']
        assert result['success_probability'] == round(product, 4)
        assert result['success_probability'] < min(
            p['success_probability'] for p in result['phases'].values())

    def test_hybrid_vs_ai_only(self):
        hb = HybridBenchmark()
        result = hb.estimate({'cfg_entropy': {'entropy_ratio': 3.0}, 'protected_mba_depth': 5})
        assert 'ai_only' in result
        assert result['ai_only']['time_estimate'] < result['time_estimate']
        # LA-321 reconciliation: the success ordering used to hold only
        # because the old formula inflated hybrid success to ~0.99
        # regardless of input.  Under the documented sequential model the
        # ordering is input-dependent -- at high complexity both are
        # small and either ordering is honest.  What must hold: both are
        # valid probabilities.
        assert 0.0 <= result['ai_only']['success_probability'] <= 1.0
        assert 0.0 <= result['success_probability'] <= 1.0

    def test_phases_structure(self):
        hb = HybridBenchmark()
        result = hb.estimate({'cfg_entropy': {'entropy_ratio': 1.0}})
        assert 'phases' in result
        assert 'ai_pre_analysis' in result['phases']
        assert 'human_review' in result['phases']
        assert 'ai_refinement' in result['phases']
        assert 'human_conclusion' in result['phases']

    def test_complexity_index_matches_documented_additive_weights(self):
        """Independent oracle for LA-1265: each documented dimension contributes
        additively; the test does not merely re-assert one incidental total."""
        hb = HybridBenchmark()
        base = {'cfg_entropy': {'entropy_ratio': 1.0},
                'cyclomatic_complexity': {'complexity_ratio': 1.0}}
        assert hb._compute_complexity_index(base) == 0.0
        entropy_only = dict(base, cfg_entropy={'entropy_ratio': 3.0})
        cyclo_only = dict(base, cyclomatic_complexity={'complexity_ratio': 3.0})
        mba_only = dict(base, protected_mba_depth=5)
        assert hb._compute_complexity_index(entropy_only) == 4.0  # (3-1)*2.0
        assert hb._compute_complexity_index(cyclo_only) == 3.0    # (3-1)*1.5
        assert hb._compute_complexity_index(mba_only) == 2.5      # 5*0.5
        combined = dict(base, cfg_entropy={'entropy_ratio': 3.0}, protected_mba_depth=5)
        assert hb._compute_complexity_index(combined) == 6.5

    def test_complexity_index_increases_for_each_independent_dimension(self):
        hb = HybridBenchmark()
        base = {'cfg_entropy': {'entropy_ratio': 1.0},
                'cyclomatic_complexity': {'complexity_ratio': 1.0}}
        base_idx = hb._compute_complexity_index(base)
        variants = [
            dict(base, cfg_entropy={'entropy_ratio': 2.0}),
            dict(base, cyclomatic_complexity={'complexity_ratio': 2.0}),
            dict(base, protected_opaque_predicates=1),
            dict(base, protected_mba_depth=1),
            dict(base, fragment_count=1),
            dict(base, vm_instructions=1),
        ]
        assert all(hb._compute_complexity_index(v) > base_idx for v in variants)
