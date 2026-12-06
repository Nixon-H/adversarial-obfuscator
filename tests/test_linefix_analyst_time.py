"""LA-485/486/487 regression pins: cost-model wiring, honest calibration, degenerate coefficients."""
import sys

sys.path.insert(0, ".")
from scripts.evaluation.analyst_time import AnalystTimeEstimator

ORIG = "x = 1\nprint(x)\n"
PROT = "x = 1\n" + "".join(
    f"_p{i} = (({i} ^ 0xdead) + {i}) % 2 == 0\nif _p{i}:\n    pass\n" for i in range(20)
) + "print(x)\n"


def test_la485_cost_model_inputs_reach_consumer():
    est = AnalystTimeEstimator()
    r = est.estimate_with_skill(ORIG, PROT, "mid")
    assert r["cost_model_hours"] > 0, "nested-key translation must deliver inputs to the cost model"
    assert r["coffman_factor"] != 1.0


def test_la486_uncalibrated_provenance():
    est = AnalystTimeEstimator()
    r = est.estimate_with_skill(ORIG, PROT, "mid")
    assert r["evidence_type"] == "uncalibrated_analytic_projection"
    assert r["calibrated"] is False
    assert "not predictive estimates" in r["calibration_boundary"]


def test_la487_cost_varies_by_skill():
    est = AnalystTimeEstimator()
    rj = est.estimate_with_skill(ORIG, PROT, "junior")
    rs = est.estimate_with_skill(ORIG, PROT, "senior")
    assert rj["estimated_cost"] != rs["estimated_cost"], \
        "exact cancellation made cost skill-independent"
    # seniors still finish faster
    assert rs["adjusted_hours"] < rj["adjusted_hours"]


def test_la485_flat_keys_not_passed_raw():
    src = open("scripts/evaluation/analyst_time.py").read()
    assert "metrics_dict = self._metrics.copy()" not in src, \
        "flat keys must be translated into the consumer contract"
