"""LA-232 regression pins: the masked scheme is genuinely additively
homomorphic — dec(add(enc(a), enc(b))) == a+b mod 2^31 exactly, never the
XOR combination the old implementation computed while describing addition."""
import sys, os, re
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _fhe_class():
    src_text = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    j = src_text.find("def _fhe_mask")
    start = src_text.rfind("SOURCE = r'''", 0, j)
    start = src_text.index("'''", start) + 3
    end = src_text.index("'''", start)
    tmpl = src_text[start:end]
    tmpl = re.sub(r"\{[A-Z_0-9]+\}", "FHE", tmpl)
    ns = {"__file__": "/nonexistent/artifact.py"}
    exec(compile(tmpl, "<f>", "exec"), ns)
    return ns["FHE"]


def test_additive_homomorphism_exact():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fhe = _fhe_class()(batch_size=16)
        a = [10, 20, 30, 40] + [0] * 12
        b = [1, 2, 3, 4] + [0] * 12
        dec = fhe.dec_batch(fhe.add_batch(fhe.encrypt_batch(a), fhe.encrypt_batch(b)))
        expect = [(x + y) & 0x7FFFFFFF for x, y in zip(a, b)]
        assert [dec[i] & 0x7FFFFFFF for i in range(16)] == expect


def test_discriminating_case_one_plus_one():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fhe = _fhe_class()(batch_size=16)
        c1 = fhe.encrypt_batch([1] + [0] * 15)
        c2 = fhe.encrypt_batch([1] + [0] * 15)
        d = fhe.dec_batch(fhe.add_batch(c1, c2))
        assert (d[0] & 0x7FFFFFFF) == 2  # xor semantics would give 0


def test_roundtrip_exact():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fhe = _fhe_class()(batch_size=16)
        a = [7, 77, 777] + [0] * 13
        rt = fhe.dec_batch(fhe.encrypt_batch(a))
        assert [rt[i] & 0x7FFFFFFF for i in range(16)] == a


def test_values_masked_at_rest():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fhe = _fhe_class()(batch_size=16)
        ct = fhe.encrypt_batch([42] + [0] * 15)
        assert ct[0] != 42


def test_chained_addition():
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        fhe = _fhe_class()(batch_size=16)
        c1 = fhe.encrypt_batch([1] + [0] * 15)
        s12 = fhe.add_batch(c1, c1)
        s123 = fhe.add_batch(s12, c1)
        d = fhe.dec_batch(s123)
        assert (d[0] & 0x7FFFFFFF) == 3


def test_honest_documentation_present():
    src_text = open(os.path.join(os.path.dirname(__file__), "..", "obfuscator", "core", "sources.py")).read()
    assert "NOT encryption in any" in src_text or "must never be treated as a protection boundary" in src_text
