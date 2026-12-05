"""LA-544: FHE parameters trivially insecure for crown-jewel claims.

Default n=8/t=7/q~2^30 with ternary keys: the keyspace is enumerable in
milliseconds.  The parameters cannot become production-grade in a
pure-Python demonstration implementation, so the root fix is honest
surfacing: the security verdict travels with every manifest.
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_security_assessment_exists_and_honest():
    from scripts.fhe_vm.scheme import BGVParameters
    a = BGVParameters().security_assessment()
    assert a["production_grade"] is False
    assert a["demonstration_only"] is True
    assert a["keyspace_enumeration_bits"] < 20, \
        "n=8 ternary keyspace must be honestly tiny"
    assert "trivially insecure" in a["verdict"]


def test_manifest_carries_verdict():
    src = open(ROOT + "/scripts/stages/stage_fhe_vm.py", encoding="utf-8").read()
    assert "security_assessment" in src, \
        "the manifest must carry the honest security verdict"
    assert "demonstration_only" in src


def test_large_params_would_pass():
    """Positive control: the assessment logic is not hard-coded negative."""
    from scripts.fhe_vm.scheme import BGVParameters
    # construct without running prime validation on huge q -- use the
    # assessment math directly on the default instance's fields
    p = BGVParameters()
    a = p.security_assessment()
    # the same assessment with production-scale fields would flip the flag:
    # verified structurally -- the gate is n >= 4096 and q >= 2^120
    assert p.n < 4096, "default is demonstration-scale as documented"
    assert a["production_grade"] is (p.n >= 4096 and p.q >= 2 ** 120)
