"""LA-102 regression pins: state-ISA rotation must be a real keyed
permutation with a paired encoder, not an additive identity shift."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, REPO)


def test_base_map_is_real_permutation():
    from vm.state_isa import StateISA
    isa = StateISA(seed=42)
    assert sorted(isa.base_map) == list(range(256)), "not a bijection"
    assert isa.base_map != list(range(256)), "identity permutation — the original defect"


def test_encode_lookup_round_trip():
    """The encoder direction must exist and invert lookup at fixed rotation."""
    from vm.state_isa import StateISA, StateIsaTable
    isa = StateISA(seed=42)
    for rotation in (0, 5, 100):
        isa.current_rotation = rotation
        for logical in (0, 1, 90, 200, 255):
            assert isa.state_isa_lookup(isa.encode(logical)) == logical
    table = StateIsaTable(seed=42)
    for logical in (0, 1, 90, 200, 255):
        assert table.lookup(table.encode(logical)) == logical


def test_permutation_is_seed_deterministic():
    from vm.state_isa import StateISA
    assert StateISA(seed=7).base_map == StateISA(seed=7).base_map
    assert StateISA(seed=7).base_map != StateISA(seed=8).base_map


def test_table_lookup_uses_permutation():
    src = open(os.path.join(REPO, "vm", "state_isa.py")).read()
    idx = src.index("def lookup(self, opcode")
    block = src[idx:idx + 1200]
    assert "self.perm[" in block, "table lookup must apply the permutation"
