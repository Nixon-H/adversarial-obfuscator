"""LA-997/998/999/1000 regression pins: trust-boundary mapper honesty."""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_la997_ir_domain_yields_inventory():
    from scripts.trust_boundary.mapper import TRUST_DOMAINS
    assert "irgen/" in TRUST_DOMAINS["ir"]["directories"]


def test_la997_attestation_honest_empty():
    from scripts.trust_boundary.mapper import TRUST_DOMAINS
    assert TRUST_DOMAINS["attestation"]["no_dedicated_first_party_module"] is True


def test_la998_no_invented_topology():
    src = open(ROOT + "/scripts/trust_boundary/mapper.py", encoding="utf-8").read()
    assert "no invented topology" in src
    # empty initialization, edges only from observed flow
    assert "graph[domain] = []" in src


def test_la999_comments_not_evidence():
    from scripts.trust_boundary.mapper import TrustBoundaryMapper as M
    body = "def f(data):\n    # validate input carefully\n    return data\n"
    assert not any("validate" in ln for ln in M._code_only_lines(body))


def test_la999_docstrings_not_evidence():
    from scripts.trust_boundary.mapper import TrustBoundaryMapper as M
    body = 'def f(data):\n    """validate the input."""\n    return data\n'
    assert not any("validate" in ln for ln in M._code_only_lines(body))


def test_la999_string_contents_not_evidence():
    from scripts.trust_boundary.mapper import TrustBoundaryMapper as M
    body = 'def f(data):\n    msg = "raise ValueError if invalid"\n    return data\n'
    assert not any("raise" in ln for ln in M._code_only_lines(body))


def test_la999_real_code_survives():
    from scripts.trust_boundary.mapper import TrustBoundaryMapper as M
    body = "def f(data):\n    assert data\n    if not data:\n        raise ValueError\n    return data\n"
    cl = M._code_only_lines(body)
    assert any("assert" in ln for ln in cl)
    assert any("raise" in ln for ln in cl)


def test_la1000_no_enforced_boolean():
    src = open(ROOT + "/scripts/trust_boundary/mapper.py", encoding="utf-8").read()
    assert "indeterminate_lexical_proxy_only" in src
    assert "enforced_count >= len(entries) / 2" not in src
