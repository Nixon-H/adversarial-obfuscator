"""LA-133/134 regression pins: flow entanglement is honestly labeled as a
non-cryptographic transform, and seeds are validated at construction."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_non_primitive_disclosure():
    import obfuscator.flow_entangle as fe
    assert "irreversible" in fe.__doc__
    assert "must never be used as one" in fe.__doc__ or "never be used" in fe.__doc__


def test_process_round_not_mislabeled():
    import inspect
    import obfuscator.flow_entangle as fe
    doc = inspect.getdoc(fe.WhiteboxFlowEntangler.process_round)
    assert "NOT an AES round" in doc


def test_short_seed_rejected_at_construction():
    from obfuscator.flow_entangle import WhiteboxFlowEntangler
    for bad in [b"", b"x", b"x" * 15, b"x" * 17]:
        try:
            WhiteboxFlowEntangler(seed=bad)
            raise AssertionError(f"seed len {len(bad)} accepted")
        except ValueError:
            pass


def test_valid_paths_function():
    from obfuscator.flow_entangle import WhiteboxFlowEntangler
    w = WhiteboxFlowEntangler(seed=b"s" * 16)
    assert len(w.process_round(list(range(16)), list(range(16)))) == 16
    w2 = WhiteboxFlowEntangler()
    assert len(w2.process_round(list(range(16)), list(range(16)))) == 16
