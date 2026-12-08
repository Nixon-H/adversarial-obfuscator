"""LA-494/495/496 regression pins: clamped scores, measured latency,
race-free proxy identity."""
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import scripts.evaluation.deobf_models as dm  # noqa: E402


# ---- LA-494 ----

def test_score_clamped_to_advertised_scale():
    # LA-493 replaced the additive substring rubric with behavioral semantic
    # scoring.  The advertised scale remains 0..10, but there is no longer a
    # meaningful unclamped additive `raw_score`: quality is the verdict
    # lattice mapped to 0/2/5/10.  A behaviorally equivalent, simplified
    # deobfuscation must reach the top of that advertised scale.
    original = ("_x = [104 ^ 3, 105 ^ 3]\n"
                "print(''.join(chr(v ^ 3) for v in _x))\n")
    deobf = "print('hi')\n"
    out = dm.score_deobfuscation(original, deobf)
    assert out["score"] == 10
    assert 0 <= out["score"] <= 10
    assert out["verdict"] == "deobfuscated"
    assert out["behaviorally_equivalent"] is True
    assert out["evidence_type"] == "behavioral_comparison"
    assert "raw_score" not in out

    partial = dm.score_deobfuscation(original, original)
    assert partial["score"] == 5
    assert partial["verdict"] == "partial"
    assert partial["behaviorally_equivalent"] is True


def test_score_never_negative():
    out = dm.score_deobfuscation("x = 1\n", "def broken(:\n")
    assert out["score"] >= 0


# ---- LA-495 ----

def test_latency_log_not_hardcoded_timeout():
    src = open(dm.__file__).read()
    assert "tokens in %.1fs\", model, total, timeout_s" not in src
    assert "_elapsed" in src


# ---- LA-496 ----

def test_proxy_access_serialized_no_tearing():
    # concurrent readers and rotators must never observe a torn or empty
    # value after initialization, and every returned value is well-formed
    errors = []

    def reader():
        for _ in range(200):
            v = dm._get_proxy()
            if not (v.startswith("socks5://") and "@127.0.0.1:9050" in v):
                errors.append(v)

    def rotator():
        for _ in range(50):
            dm._rotate_identity()

    threads = ([threading.Thread(target=reader) for _ in range(4)]
               + [threading.Thread(target=rotator) for _ in range(2)])
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors, errors[:3]


def test_lock_exists():
    assert hasattr(dm, "_proxy_lock")
