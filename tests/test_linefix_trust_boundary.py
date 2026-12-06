"""LA-997/998: trust-boundary mapper correctness.

LA-997: the static trust-domain map pointed at mostly-nonexistent
directories (scripts/ir/, scripts/vm/, scripts/fhe/, scripts/zk/,
scripts/tee/, scripts/sgx/, scripts/proof/, scripts/compiler/).
LA-998: the trust graph was an arbitrary linear chain in declaration
order regardless of actual data flow.
"""
import os
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_every_mapped_directory_exists():
    from scripts.trust_boundary.mapper import TRUST_DOMAINS
    missing = [(d, p) for d, s in TRUST_DOMAINS.items()
               for p in s["directories"] if not os.path.isdir(os.path.join(ROOT, p))]
    assert not missing, f"phantom directories were LA-997: {missing}"


def test_no_invented_chain_topology():
    src = open(ROOT + "/scripts/trust_boundary/mapper.py", encoding="utf-8").read()
    assert "deps.append(domains[i - 1])" not in src, \
        "declaration-order chaining invented topology (LA-998)"


def test_positive_control_domains_have_real_coverage():
    from scripts.trust_boundary.mapper import TRUST_DOMAINS
    total = sum(len(s["directories"]) for s in TRUST_DOMAINS.values())
    assert total >= 6, "corrected map must cover the real implementation"
    assert TRUST_DOMAINS["zk"]["directories"] == ["scripts/zk_state/"]
