"""LA-633 regression pins: evidence-honest iO security documentation."""


def test_la633_no_evidence_free_claim():
    src = open("scripts/io_research/obfuscator.py").read()
    assert "achieves computational indistinguishability in practice" not in src


def test_la633_honest_scope_declared():
    src = open("scripts/io_research/obfuscator.py").read()
    assert "not evidence of computational" in src
    assert "LA-633" in src


def test_la633_research_caveat_retained():
    src = open("scripts/io_research/obfuscator.py").read()
    assert "no theoretical security guarantees" in src
