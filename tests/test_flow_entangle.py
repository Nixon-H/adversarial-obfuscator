import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from scripts.whitebox.flow_entangle import FlowEntangler, EntangledState
from obfuscator.flow_entangle import WhiteboxFlowEntangler


def test_make_decision_returns_bool():
    entangler = FlowEntangler(seed=b"0123456789abcdef")
    result = entangler.make_decision("path_a", 1)
    # Deterministic pin for this seed/path pair, not merely a type check.
    assert result is False


def test_decisions_affect_state():
    e1 = FlowEntangler(seed=b"0123456789abcdef")
    e2 = FlowEntangler(seed=b"0123456789abcdef")
    for i in range(5):
        e1.make_decision(f"path_{i}", i)
        e2.make_decision(f"path_{i}", i)
    assert e1.get_state_bytes() == e2.get_state_bytes()
    # Golden pin recomputed after the LA-1045/LA-1046 whitening hardening
    # (distinct-byte key schedule) legitimately changed state evolution;
    # the pre-hardening value pinned the weak-schedule output.  The pin
    # remains a change detector against accidental algorithm drift.
    assert e1.get_state_bytes().hex() == "6a2273b29235732455539953f949b18e"


def test_different_seeds_different_state():
    e1 = FlowEntangler(seed=b"aaaaaaaaaaaaaaaa")
    e2 = FlowEntangler(seed=b"bbbbbbbbbbbbbbbb")
    for i in range(3):
        e1.make_decision(f"path_{i}", i)
        e2.make_decision(f"path_{i}", i)
    assert e1.get_state_bytes() != e2.get_state_bytes()
    # Recomputed post-hardening goldens (see test_decisions_affect_state).
    # NOTE: at round counts below the first shift_rows (round 8) the
    # 8-byte whitening key makes the 16-byte state 8-periodic; the pins
    # below document current behavior, and full diffusion is exercised
    # only at higher round counts.
    assert e1.get_state_bytes().hex() == "e12265f65d79ff7de12265f65d79ff7d"
    assert e2.get_state_bytes().hex() == "95b579682b4e2a7e95b579682b4e2a7e"


def test_entangled_paths_tracked():
    entangler = FlowEntangler()
    entangler.make_decision("test_path", 42)
    summary = entangler.get_entanglement_summary()
    assert summary["decisions"] == 1
    assert 42 in summary["paths"]
    assert summary["paths"][42] == "test_path"


def test_entangled_state_round_increments():
    state = EntangledState(seed=b"0123456789abcdef")
    v1 = state.process_path_decision(1)
    v2 = state.process_path_decision(2)
    assert state.round == 2
    assert state.path_history == [1, 2]
    # The decision value is a hash-derived function of (path_id, state),
    # not an echo of path_id -- echo semantics would give branches zero
    # entropy and make entanglement cryptographically meaningless.  Pin
    # determinism and path-sensitivity instead; the golden below was
    # recomputed after the LA-1045/LA-1046 whitening hardening.
    state2 = EntangledState(seed=b"0123456789abcdef")
    assert state2.process_path_decision(1) == v1
    assert state2.process_path_decision(2) == v2
    assert state.get_state_bytes().hex() == "53fe2893a6fe883e5bf67bc2f1afdb6f"


# WhiteboxFlowEntangler tests

def test_whitebox_sbox_lookup_returns_byte():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    result = entangler.entangled_sbox_lookup(0x42, 0)
    # AES S-box output at the deterministically modified index 0xba.
    assert result == 0xF4
    assert entangler.get_sbox_history() == [{
        "input": 0x42,
        "branch": 120,
        "prev_output": 0,
        "modified_index": 0xBA,
        "output": 0xF4,
    }]


def test_whitebox_different_inputs_different_outputs():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    r1 = entangler.entangled_sbox_lookup(0x00, 0)
    r2 = entangler.entangled_sbox_lookup(0xFF, 1)
    assert (r1, r2) == (188, 161)


def test_whitebox_round_processes_state():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    state = list(range(16))
    round_key = [0x2b] * 16
    new_state = entangler.process_round(state, round_key)
    assert new_state == [
        10, 180, 90, 92, 228, 11, 159, 152,
        79, 193, 217, 77, 243, 188, 155, 28,
    ]


def test_whitebox_entanglement_graph():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    for i in range(8):
        entangler.entangled_sbox_lookup(i, i)
    graph = entangler.get_entanglement_graph()
    assert graph == {
        "nodes": 8,
        "edges": 7,
        "graph": {str(i): ([i + 1] if i < 7 else []) for i in range(8)},
    }


def test_whitebox_feedback_state():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    for i in range(4):
        entangler.entangled_sbox_lookup(i, i)
    state = entangler.get_feedback_state()
    assert state.hex() == "8c3d8890343536373839616263646566"


def test_whitebox_sbox_history():
    entangler = WhiteboxFlowEntangler(seed=b"0123456789abcdef")
    entangler.entangled_sbox_lookup(0x42, 0)
    history = entangler.get_sbox_history()
    assert len(history) == 1
    assert "input" in history[0]
    assert "branch" in history[0]
    assert "output" in history[0]
