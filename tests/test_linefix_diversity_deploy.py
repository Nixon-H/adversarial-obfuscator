"""LA-432 regression pins: failed multiprocess deployment must not
report success-shaped entries."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.diversity_pool import DistributedDiversityPool


def test_positive_control_deploys():
    pool = DistributedDiversityPool(pool_secret=b"p" * 32, mode="multiprocess")
    pool.generate_variants("x = 1\nprint(x)\n", 3)
    pool.setup_nodes(2)
    dep = pool.distribute_variants()
    assert len(dep) == 2


def test_no_fallback_fabrication_in_live_code():
    src = open("scripts/distributed/diversity_pool.py").read()
    # the exception path must not insert the intended variant
    assert "except Exception:\n                deployment[nid]" not in src
    fn = src[src.index("def _distribute_multiprocess"):src.index("def rotate_variants")]
    exc_region = fn[fn.index("except Exception:"):]
    assert "deployment[nid] =" not in exc_region.split("for p in processes")[0], \
        "failed deployment must not enter the deployment map"


def test_deployment_entries_corroborated():
    # every entry in a multiprocess deployment must have corroborating
    # node metadata -- the fabrication had none
    pool = DistributedDiversityPool(pool_secret=b"p" * 32, mode="multiprocess")
    pool.generate_variants("x = 1\nprint(x)\n", 3)
    pool.setup_nodes(2)
    dep = pool.distribute_variants()
    for nid, vid in dep.items():
        node = pool._nodes[nid]
        assert node.current_variant_id == vid, "deployment entries must be corroborated by node state"
        assert node.deployed_at is not None
