"""LA-414/415 regression pins: migration encryption must be non-deterministic
with per-block stream expansion, HMAC authentication, strict parsing."""
import sys

sys.path.insert(0, ".")
from scripts.distributed.fragment_migration import FragmentMigrator, Platform


def _setup():
    mig = FragmentMigrator(migration_secret=b"m" * 32)
    frag = mig.create_fragment(7, {Platform.X86: b"code-x86", Platform.ARM: b"code-arm"})
    return mig, frag


def test_migration_nondeterministic():
    # LA-414: repeated migrations used identical key material
    mig, frag = _setup()
    frag.state = b"A" * 100
    enc1, _ = mig.serialize_state_for_migration(frag, Platform.ARM)
    enc2, _ = mig.serialize_state_for_migration(frag, Platform.ARM)
    assert enc1 != enc2, "nonce-randomized encryption must not repeat"


def test_long_state_roundtrip():
    # LA-414: counter expansion must be correct beyond one 32-byte block
    mig, frag = _setup()
    frag.state = bytes(range(256)) * 2
    enc, mac = mig.serialize_state_for_migration(frag, Platform.ARM)
    out = mig.migrate(frag, Platform.ARM, enc, mac)
    assert out is not None and out.state == frag.state


def test_tampered_mac_rejected():
    mig, frag = _setup()
    frag.state = b"secret-state"
    enc, mac = mig.serialize_state_for_migration(frag, Platform.ARM)
    bad_mac = bytes([mac[0] ^ 1]) + mac[1:]
    assert mig.migrate(frag, Platform.ARM, enc, bad_mac) is None


def test_tampered_ciphertext_rejected():
    mig, frag = _setup()
    frag.state = b"secret-state"
    enc, mac = mig.serialize_state_for_migration(frag, Platform.ARM)
    bad = enc[:20] + bytes([enc[20] ^ 1]) + enc[21:]
    assert mig.migrate(frag, Platform.ARM, bad, mac) is None


def test_hmac_in_live_code():
    src = open("scripts/distributed/fragment_migration.py").read()
    assert "hmac.new" in src
    assert "compare_digest" in src
    # the length-extension-prone prefix MAC must be gone from live code
    import ast
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr == "sha256" and node.args:
                first = node.args[0]
                if isinstance(first, ast.BinOp) and isinstance(first.left, ast.Name) and first.left.id == "key":
                    raise AssertionError("prefix-MAC sha256(key + ...) still in live code")


def test_strict_parsing_no_trailing_bytes():
    from scripts.distributed.fragment_migration import MigratingFragment
    mig, frag = _setup()
    frag.state = b"xyz"
    data = frag.serialize_state()
    # trailing garbage must now raise
    try:
        MigratingFragment.deserialize_state(data + b"TRAILING", 7)
        raise AssertionError("trailing bytes must be rejected")
    except ValueError:
        pass
    # positive control
    ok = MigratingFragment.deserialize_state(data, 7)
    assert ok is not None
