"""LA-317 regression pins: attack replay must enforce captured input
hashes — comparisons across different inputs are not regression evidence."""
import os
import sys
import tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPLAY = os.path.join(os.path.dirname(__file__), "..", "scripts",
                      "attack_replay", "replay.py")


def test_hashes_recomputed():
    src = open(REPLAY).read()
    assert "_sha256_file(binary_path)" in src
    assert "_sha256_file(source_path)" in src


def test_source_divergence_incomparable():
    src = open(REPLAY).read()
    assert '"incomparable"' in src or "'incomparable'" in src
    assert "source input diverged" in src


def test_binary_divergence_annotated():
    src = open(REPLAY).read()
    assert "input_divergence" in src


def test_source_divergence_behavioral():
    from scripts.attack_replay.capture import AttackCaptureStore
    from scripts.attack_replay.replay import AttackReplay
    with tempfile.TemporaryDirectory() as td:
        store = AttackCaptureStore(os.path.join(td, "store"))
        srcf = os.path.join(td, "s1.py")
        binf = os.path.join(td, "b1")
        open(srcf, "w").write("x = 1")
        open(binf, "w").write("bin")
        cap = store.capture("t", {"ok": True}, binary_path=binf, source_path=srcf)
        src2 = os.path.join(td, "s2.py")
        open(src2, "w").write("x = 2")

        class Cfg:
            pass
        cfg = Cfg()
        cfg.binary_path = binf
        cfg.source_path = src2
        rep = AttackReplay(os.path.join(td, "store"), cfg)
        result = rep.replay(cap.attack_id)
        assert result is not None
        assert result.replayed_results.get("status") == "incomparable"
        assert result.match is False
