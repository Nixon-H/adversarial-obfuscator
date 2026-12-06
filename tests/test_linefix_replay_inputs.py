"""LA-318 regression pin: replay must require exactly the inputs each
attack type consumes — binary-only attacks (angr/ghidra/bninja/symbolic)
must not be blocked by a missing source, the source-only LLM attack must
not be blocked by a missing binary, and neither fabricates a failed
replay for an input the runner never reads."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPLAY = os.path.join(os.path.dirname(__file__), "..", "scripts",
                      "attack_replay", "replay.py")


def _setup(tmp, attack_type, give_binary=True, give_source=True):
    from scripts.attack_replay.capture import AttackCaptureStore
    from scripts.attack_replay.replay import AttackReplay
    store = AttackCaptureStore(os.path.join(tmp, "store"))
    srcf = os.path.join(tmp, "s.py")
    binf = os.path.join(tmp, "b")
    open(srcf, "w").write("x = 1")
    open(binf, "w").write("bin")
    cap = store.capture(attack_type, {"ok": True},
                        binary_path=binf, source_path=srcf)

    class Cfg:
        pass
    cfg = Cfg()
    cfg.binary_path = binf if give_binary else None
    cfg.source_path = srcf if give_source else None
    rep = AttackReplay(os.path.join(tmp, "store"), cfg)
    return rep, cap


def _spy_run(rep):
    calls = []

    def spy(attack_type, binary_path, source_path):
        calls.append((attack_type, binary_path, source_path))
        return {"status": "ok", "spy": True}
    rep._run_attack = spy
    return calls


def test_binary_only_attack_runs_without_source():
    with tempfile.TemporaryDirectory() as td:
        for attack_type in ("angr", "ghidra", "bninja", "symbolic"):
            rep, cap = _setup(td, attack_type,
                              give_binary=True, give_source=False)
            calls = _spy_run(rep)
            result = rep.replay(cap.attack_id)
            assert calls, (attack_type, "runner never invoked — the missing "
                           "source fabricated a failure again")
            assert result.replayed_results.get("spy") is True
            assert result.replayed_results.get("error") != \
                "source_path not available"


def test_llm_attack_runs_without_binary():
    with tempfile.TemporaryDirectory() as td:
        rep, cap = _setup(td, "llm", give_binary=False, give_source=True)
        calls = _spy_run(rep)
        result = rep.replay(cap.attack_id)
        assert calls, "llm runner never invoked despite source present"
        assert result.replayed_results.get("spy") is True
        assert result.replayed_results.get("error") != \
            "binary_path not available"


def test_binary_only_attack_still_refused_without_binary():
    with tempfile.TemporaryDirectory() as td:
        rep, cap = _setup(td, "angr", give_binary=False, give_source=True)
        calls = _spy_run(rep)
        result = rep.replay(cap.attack_id)
        assert not calls, "runner invoked without its required input"
        assert result.replayed_results.get("error") == "binary_path not available"
        assert result.match is False


def test_llm_attack_still_refused_without_source():
    with tempfile.TemporaryDirectory() as td:
        rep, cap = _setup(td, "llm", give_binary=True, give_source=False)
        calls = _spy_run(rep)
        result = rep.replay(cap.attack_id)
        assert not calls
        assert result.replayed_results.get("error") == "source_path not available"


def test_hash_recomputation_tolerates_absent_irrelevant_input():
    """The LA-317 hash enforcement must not crash when the irrelevant
    input is absent — binary-only replay with no source configured."""
    with tempfile.TemporaryDirectory() as td:
        rep, cap = _setup(td, "angr", give_binary=True, give_source=False)
        calls = _spy_run(rep)
        result = rep.replay(cap.attack_id)  # must not raise
        assert result is not None
        assert calls
