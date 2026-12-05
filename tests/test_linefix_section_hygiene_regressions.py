"""LA-200 regression pins: decrypted plaintext buffers must be wiped."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def test_decrypt_paths_wipe_tagged_buffer():
    """Both the moving and streaming decryption paths must zero the mutable
    `tagged` bytearray that holds the full plaintext after use."""
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "section_split.py")).read()
    # structural pin: a wipe loop immediately follows the tagged split
    # in BOTH decryption paths
    count = src.count(
        'tag, part = bytes(tagged[:32]), bytes(tagged[32:])\n'
        '            # Line audit LA-200')
    assert count == 2, (
        f"expected the LA-200 wipe at both decryption sites, found {count}")
    wipe_loop = "for _i in range(len(tagged)):\n                tagged[_i] = 0"
    assert src.count(wipe_loop) == 2


def test_keystream_wipe_preserved():
    """Pre-existing keystream wipe must still be present (no regression)."""
    src = open(os.path.join(os.path.dirname(__file__), "..",
                            "obfuscator", "section_split.py")).read()
    assert src.count("for i in range(len(ks)):\n                ks[i] = 0") >= 2
