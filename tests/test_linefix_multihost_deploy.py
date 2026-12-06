"""LA-410/411/413 regression pins: no key material in deployments, honest
invocation marshalling, seed zero representable."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.multi_host import MultiHostExecutor


def _deployed(seed=12345):
    ex = MultiHostExecutor(num_hosts=3, deployment_seed=seed)
    ex.assign_functions([("fa", "body_a"), ("fb", "body_b"), ("fc", "body_c")])
    ex.build_call_graph([(0, 1), (1, 2)])
    return ex


def test_la410_seed_absent_from_blob():
    ex = _deployed()
    blob = ex.serialize_deployment()
    assert (12345).to_bytes(4, "big") not in blob


def test_la410_no_rpc_keys_in_blob():
    ex = _deployed()
    blob = ex.serialize_deployment()
    for key in ex._rpc_keys.values():
        assert not key or key not in blob, "rpc key material must not serialize"


def test_la410_seedless_deserialize_fails_closed():
    ex = _deployed()
    blob = ex.serialize_deployment()
    try:
        MultiHostExecutor.deserialize_deployment(blob)
        raise AssertionError("deserialize without provisioned seed must fail closed")
    except ValueError:
        pass


def test_la410_provisioned_seed_rederives_keys():
    ex = _deployed()
    blob = ex.serialize_deployment()
    ex2 = MultiHostExecutor.deserialize_deployment(blob, deployment_seed=12345)
    assert ex2._rpc_keys == ex._rpc_keys


def test_la411_no_execution_claim():
    ex = _deployed()
    result = ex.execute_remote_call(0, 1, {"x": 1})
    assert result is not None
    assert "executed_on" not in result
    assert result["executed"] is False
    assert result["invocation_marshalled"] is True


def test_la413_seed_zero_representable():
    ex = MultiHostExecutor(num_hosts=2, deployment_seed=0)
    assert ex.seed == 0, "seed zero must not silently randomize"
