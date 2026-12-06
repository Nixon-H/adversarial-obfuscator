"""LA-262 regression pins: formal-proof report modes must never emit
certificates for hard-coded toy examples as if they were build evidence."""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

SRC = os.path.join(os.path.dirname(__file__), "..", "scripts", "build.py")


def _src():
    return open(SRC).read()


def test_no_toy_identity_certificates():
    src = _src()
    # the exact toy proofs must be gone from the build evidence path
    assert 'prove_equivalence("identity", x, x' not in src
    assert 'prove_equivalence("add_commute"' not in src


def test_no_toy_fragment_proofs():
    src = _src()
    assert "expression=x + y" not in src
    assert "expression=x * y" not in src


def test_no_toy_mutation_or_jit_ir():
    src = _src()
    assert '"%x = %y + 1\\n%z = %x * 2\\nret %z"' not in src
    assert '"%x = %a + %b\\n%r = %x + 1\\nret %r"' not in src


def test_absence_of_certificates_is_documented_per_build():
    src = _src()
    # each stage must write an explicit NO_CERTIFICATES marker instead of
    # fabricated assurance, so consumers cannot mistake silence for proof.
    assert src.count("NO_CERTIFICATES.txt") == 4
    assert src.count("emitting no certificates") == 4


def test_prover_machinery_itself_still_works():
    # the provers are not theater — only their build.py usage was.  The
    # machinery must remain functional for genuinely-bound future use.
    from scripts.proofs.proof_carrying import ProofCarryingObfuscator
    import z3
    pco = ProofCarryingObfuscator(timeout_ms=10000)
    x = z3.BitVec("x", 64)
    y = z3.BitVec("y", 64)
    cert = pco.prove_equivalence("commute_check", x + y, y + x, [x, y])
    assert cert.equivalent
    bad = pco.prove_equivalence("false_check", x + y, x - y, [x, y])
    assert not bad.equivalent
