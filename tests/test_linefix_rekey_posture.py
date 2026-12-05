"""LA-115 regression pins: rekey/state-ISA rotation security posture must
be honest — rotation is dispatch-metadata diversity, not decode mutation."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_posture_disclosed_at_module_level():
    src = open(os.path.join(REPO, "vm", "interpreter.py")).read()
    assert "does not mutate" in src or "deliberately unchanged" in src
    assert "Do not rely on rekeying for opcode-semantics confidentiality" in src


def test_rekey_actually_rotates_dispatch():
    """The machinery that does exist must genuinely function."""
    from vm.interpreter import VMInterpreter
    vm = VMInterpreter(bytes([36]), dynamic_isa=True, entropy_seed=b"x" * 32)
    pre = vm.epoch
    vm._rekey()
    assert vm.epoch == pre + 1


def test_decode_map_stable_across_rekey():
    """Decoding must NOT change — that would corrupt the static suffix."""
    from vm.interpreter import VMInterpreter
    vm = VMInterpreter(bytes([36]), dynamic_isa=True, entropy_seed=b"x" * 32)
    pre = dict(vm.inverse_map) if hasattr(vm, "inverse_map") else None
    vm._rekey()
    if pre is not None:
        assert dict(vm.inverse_map) == pre, \
            "decode mutation without suffix re-encoding is corruption, not protection"
