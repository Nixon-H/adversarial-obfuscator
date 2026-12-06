import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.multi_tool import MultiToolResistance, MultiToolEvaluator


class TestMultiToolResistance:
    """
    TestMultiToolResistance
    
    Positive test cases for multitoolresistance.
    """
    def test_composite_score(self):
        # LA-1276: a nonexistent binary has NO measured composite -- the
        # previous pin required fabricated numbers as if measured.
        mt = MultiToolResistance()
        result = mt.evaluate("/nonexistent/file.bin")
        assert isinstance(result, dict)
        assert 'composite_score' in result
        if result['composite_measured']:
            assert 0 <= result['composite_score'] <= 100
        else:
            assert result['composite_score'] is None
            assert result['composite_note']

    def test_partial_tools(self):
        # LA-1276: tools_tested reports only tools that genuinely ran --
        # a nonexistent binary yields at most what the host can measure,
        # never fabricated entries.
        mt = MultiToolResistance()
        result = mt.evaluate("/nonexistent/file.bin")
        assert len(result['tools_tested']) == len([t for t in result['tools_available']])
        assert not (set(result['tools_tested']) & set(result['tools_simulated']))

    def test_no_tools_fallback(self):
        # honestly-labeled simulation remains available as heuristic
        # pre-screening (the feature) -- it is simply never measurement.
        mt = MultiToolResistance()
        result = mt.evaluate("/nonexistent/file.bin")
        assert len(result['tools_simulated']) > 0

    def test_scores_range(self):
        mt = MultiToolResistance()
        result = mt.evaluate("/nonexistent/file.bin")
        # evidence-typed result shape: string provenance tags and raw count
        # metrics are not bounded percentage scores.  Range-check only
        # entries that present as percentage-shaped resistance scores.
        percentage_shaped = {'bb_accuracy', 'function_recovery', 'decompilation',
                             'il_translation', 'analysis_completeness', 'hlil_quality',
                             'decompilation_quality', 'type_recovery'}
        for tool, tool_scores in result['scores'].items():
            for metric, score in tool_scores.items():
                if metric in percentage_shaped and isinstance(score, (int, float)) \
                        and not isinstance(score, bool):
                    assert 0 <= score <= 100, f"{tool}.{metric} = {score}"

    def test_weighted_avg_100(self):
        mt = MultiToolResistance()
        scores = {
            'angr': {'bb_accuracy': 100, 'function_recovery': 100, 'decompilation': 100},
            'ghidra': {'bb_accuracy': 100, 'function_recovery': 100, 'decompilation': 100},
            'bninja': {'bb_accuracy': 100, 'function_recovery': 100, 'decompilation': 100},
            'readelf': {'bb_accuracy': 100, 'function_recovery': 100, 'decompilation': 100},
        }
        composite = mt._compute_composite(scores)
        assert composite == 100.0

    def test_weights_distribution(self):
        mt = MultiToolResistance()
        assert abs(mt.WEIGHTS['angr'] - 0.30) < 0.01
        assert abs(mt.WEIGHTS['ghidra'] - 0.25) < 0.01
        assert abs(mt.WEIGHTS['bninja'] - 0.20) < 0.01
        total = sum(mt.WEIGHTS.values())
        assert abs(total - 1.0) < 0.01

    def test_empty_returns_0(self):
        mt = MultiToolResistance()
        composite = mt._compute_composite({})
        assert composite == 0.0


class TestMultiToolEvaluatorWrapper:
    """
    TestMultiToolEvaluatorWrapper
    
    Positive test cases for multitoolevaluatorwrapper.
    """
    def test_evaluator_still_works(self):
        evaluator = MultiToolEvaluator()
        result = evaluator.evaluate("/nonexistent/artifact.bin")
        assert 'composite_score' in result
        assert 'tools_tested' in result
