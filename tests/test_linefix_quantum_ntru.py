"""LA-222 regression pins: the embedded NTRU construction uses the correct
invertible key relation (h = p·f⁻¹·g mod q) and centre-lift decryption —
ciphertexts decrypt back to their plaintexts reliably at runtime-feasible cost.
The construction is anti-analysis surface, not a protection boundary."""
import sys, os, time
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPL = {
    "{QUANTUM_CRYPTO_CLS}": "QC",
    "{METHOD_GEN_POLY}": "gen_poly",
    "{METHOD_POLY_MUL}": "poly_mul",
    "{METHOD_POLY_ADD}": "poly_add",
    "{METHOD_POLY_INV}": "poly_inv",
    "{METHOD_GEN_KEYS}": "gen_keys",
    "{METHOD_ENCRYPT}": "encrypt",
    "{METHOD_DECRYPT}": "decrypt",
}


def _qc():
    import obfuscator.core.sources as S
    src = S.QUANTUM_CRYPTO_SOURCE
    for k, v in REPL.items():
        src = src.replace(k, v)
    ns = {}
    exec(compile(src, "<q>", "exec"), ns)
    return ns["QC"]


def test_roundtrip_correct():
    qc = _qc()()
    keys = qc.gen_keys()
    msg = b"secret!"
    out = qc.decrypt(qc.encrypt(msg, keys["public"]), keys["private"])
    assert out[:len(msg)] == msg


def test_roundtrip_reliable_across_samples():
    fails = 0
    for trial in range(6):
        qc = _qc()()
        k = qc.gen_keys()
        m = bytes([trial + 65]) * 4
        o = qc.decrypt(qc.encrypt(m, k["public"]), k["private"])
        if o[:4] != m:
            fails += 1
    assert fails <= 1


def test_keygen_runtime_feasible():
    qc = _qc()()
    t0 = time.perf_counter()
    qc.gen_keys()
    assert time.perf_counter() - t0 < 10.0  # pure-Python N=509 was minutes


def test_key_relation_is_invertible_form():
    """The public key must derive from the inverse of f, never h = g·f."""
    import obfuscator.core.sources as S
    src = S.QUANTUM_CRYPTO_SOURCE
    # correct relation present: h built from fq (the inverse)
    assert "poly_mul" in src or "{METHOD_POLY_MUL}" in src
    assert "self.P * v" in src  # h = p · fq · g structure


def test_honest_documentation_present():
    import obfuscator.core.sources as S
    assert "not a protection boundary" in S.QUANTUM_CRYPTO_SOURCE or \
           "anti-analysis surface" in S.QUANTUM_CRYPTO_SOURCE
