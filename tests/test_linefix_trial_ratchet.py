"""LA-124 regression pins: the trial rollback high-water mark is a monotonic
ratchet — it must never regress inside the tolerance window."""
import sys, os, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def test_build_time_ratchet_monotonic():
    import obfuscator.trial_bind as tb
    key = b"k" * 32
    fp = "fp-pin"
    deadline = 9999999999
    token = tb.mint_token(key, fp, deadline)
    tol = tb.ROLLBACK_TOLERANCE_S
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, "st")
        assert tb.check_and_update(key, fp, deadline, token, state, now=1000.0, tolerance_s=tol) == "ok"
        # attack: repeated sub-tolerance backward steps must not erode the stamp
        t = 1000.0
        saw_rollback = False
        for _ in range(20):
            t -= tol / 2
            r = tb.check_and_update(key, fp, deadline, token, state, now=t, tolerance_s=tol)
            stored = float(tb.unseal_last_seen(key, open(state).read().strip()))
            assert stored >= 1000.0, "ratchet regressed — original defect"
            if r == "rollback":
                saw_rollback = True
                break
        assert saw_rollback, "rollback protection must eventually fire"


def test_emitted_snippet_uses_monotonic_stamp():
    import obfuscator.trial_bind as tb
    key = b"k" * 32
    tok = tb.mint_token(key, "fp", 9999999999)
    tok_hex = tok.hex() if isinstance(tok, bytes) else str(tok)
    src = tb.emit_trial_snippet(9999999999, tok_hex, key.hex())
    assert "max(float(_tb_now), float(_tb_last))" in src
    assert "repr(float(_tb_stamp))" in src
    assert "repr(float(_tb_now))" not in src


def test_forward_progression_still_advances():
    import obfuscator.trial_bind as tb
    key = b"k" * 32
    fp = "fp-fwd"
    token = tb.mint_token(key, fp, 9999999999)
    tol = tb.ROLLBACK_TOLERANCE_S
    with tempfile.TemporaryDirectory() as td:
        state = os.path.join(td, "st")
        assert tb.check_and_update(key, fp, 9999999999, token, state, now=1000.0, tolerance_s=tol) == "ok"
        assert tb.check_and_update(key, fp, 9999999999, token, state, now=2000.0, tolerance_s=tol) == "ok"
        stored = float(tb.unseal_last_seen(key, open(state).read().strip()))
        assert stored == 2000.0, "forward progression must advance the ratchet"
