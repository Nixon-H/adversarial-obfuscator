import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.evaluation.difficulty_curves import DifficultyCurveAnalyzer


def _hours_at(points, intensity):
    return {p['intensity']: p['estimated_hours'] for p in points}[intensity]


class TestDifficultyCurveAnalyzer:
    """Difficulty-projection tests pin the declared analytic model exactly.

    LA-1269: key presence, point counts, and monotonicity accepted arbitrary
    inflated or deflated attacker-cost curves.  These controls use exact
    independently calculated model values and require the output to remain
    honestly labelled as a projection rather than measured attacker cost.
    """

    def test_curve_monotonic_increasing(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'protected_mba_depth': 10, 'protected_blocks': 50, 'fragment_count': 20})
        for curve_name in ('mba_depth', 'cfg_flattening', 'fragment_count'):
            points = result[curve_name]['points']
            for i in range(1, len(points)):
                assert points[i]['estimated_hours'] >= points[i - 1]['estimated_hours']

    def test_mba_depth_curve_matches_declared_cost_model(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'protected_mba_depth': 10})
        curve = result['mba_depth']
        assert len(curve['points']) == 11
        # Exact positive controls for hours = 2.0 * depth**1.5 + 1.0.
        assert _hours_at(curve['points'], 0) == 1.0
        assert _hours_at(curve['points'], 1) == 3.0
        assert _hours_at(curve['points'], 4) == 17.0
        assert _hours_at(curve['points'], 10) == 64.25
        assert curve['curve_parameters'] == {
            'a': 2.0, 'b': 1.5, 'c': 1.0, 'provenance': 'model_definition'}
        assert curve['measured'] is False
        assert curve['model_type'] == 'analytic_projection'
        assert curve['input_status'] == 'measured_input'

    def test_cfg_flat_curve_matches_declared_cost_model(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'cfg_entropy': {'protected_blocks': 50}})
        curve = result['cfg_flattening']
        intensities = [p['intensity'] for p in curve['points']]
        assert intensities == list(range(0, 51, 5))
        # Exact positive controls for hours = 0.5 * blocks**1.3 + 0.5.
        assert _hours_at(curve['points'], 0) == 0.5
        assert _hours_at(curve['points'], 5) == 4.55
        assert _hours_at(curve['points'], 25) == 33.33
        assert _hours_at(curve['points'], 50) == 81.34
        assert curve['curve_parameters'] == {
            'a': 0.5, 'b': 1.3, 'c': 0.5, 'provenance': 'model_definition'}
        assert curve['measured'] is False
        assert curve['input_status'] == 'measured_input'

    def test_fragment_count_curve_matches_declared_cost_model(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'fragment_count': 20})
        curve = result['fragment_count']
        assert len(curve['points']) == 21
        # Exact positive controls for hours = 3.0 * count**1.2 + 2.0.
        assert _hours_at(curve['points'], 0) == 2.0
        assert _hours_at(curve['points'], 5) == 22.7
        assert _hours_at(curve['points'], 10) == 49.55
        assert _hours_at(curve['points'], 20) == 111.23
        assert curve['curve_parameters'] == {
            'a': 3.0, 'b': 1.2, 'c': 2.0, 'provenance': 'model_definition'}
        assert curve['measured'] is False
        assert curve['input_status'] == 'measured_input'

    def test_curve_parameters_are_model_provenance_not_circular_fit(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'protected_mba_depth': 10, 'fragment_count': 20})
        for curve_name in ('mba_depth', 'fragment_count'):
            params = result[curve_name]['curve_parameters']
            assert params['provenance'] == 'model_definition'
            assert params['b'] > 0
            assert 'r_squared' not in params

    def test_convex_power_law_has_no_invented_inflection_point(self):
        """LA-1269 negative control: a mathematically convex curve must not
        manufacture a meaningful inflection point merely because it is steep."""
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'protected_mba_depth': 10})
        inflection = result['mba_depth']['inflection_point']
        assert inflection['present'] is False
        assert 'curvature sign is constant' in inflection['reason']
        assert 'intensity' not in inflection
        assert 'hours' not in inflection

    def test_overall_curve_is_composite_projection_not_measured_cost(self):
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({'protected_mba_depth': 5, 'protected_blocks': 30, 'fragment_count': 10})
        overall = result['overall']
        assert len(overall['points']) > 0
        assert overall['measured'] is False
        assert overall['model_type'] == 'analytic_projection'
        assert overall['curve_parameters']['provenance'] == 'composite_of_models'
        assert 'r_squared' not in overall['curve_parameters']

    def test_empty_input_is_labelled_default_assumption_negative_control(self):
        """LA-1269 negative control: missing measurements must not be
        representable as measured attacker-cost evidence."""
        dca = DifficultyCurveAnalyzer()
        result = dca.analyze({})
        for curve_name in ('mba_depth', 'cfg_flattening', 'fragment_count', 'overall'):
            assert result[curve_name]['input_status'] == 'default_assumption_no_measurement'
            assert result[curve_name]['measured'] is False
        assert 'empty input' in result['input_provenance']['warning']
