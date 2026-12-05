"""LA-130 regression pins: batch class-id assignment guarantees distinctness
within the batch via deterministic rehashing, preserving the u32 wire format."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

REPO = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

SRC = "def f():\n    pass\ndef g():\n    pass\nclass C:\n    def m(self):\n        pass\n"


def test_batch_ids_distinct():
    from obfuscator.wrapper_jit import assign_class_ids
    ids = assign_class_ids(SRC)
    assert len(set(ids.values())) == len(ids)


def test_deterministic():
    from obfuscator.wrapper_jit import assign_class_ids
    assert assign_class_ids(SRC) == assign_class_ids(SRC)


def test_forced_collisions_resolved():
    import obfuscator.wrapper_jit as wj
    orig = wj.class_id_for_name
    def colliding(name):
        return 42 if "#" not in name else orig(name)
    wj.class_id_for_name = colliding
    try:
        ids = wj.assign_class_ids(SRC)
        assert len(set(ids.values())) == len(ids)
    finally:
        wj.class_id_for_name = orig


def test_ids_stay_u32():
    from obfuscator.wrapper_jit import assign_class_ids
    for cid in assign_class_ids(SRC).values():
        assert 0 <= cid <= 0xFFFFFFFF
