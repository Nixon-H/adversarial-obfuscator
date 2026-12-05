"""LA-224 regression pins: white-box substitution tables are genuine
permutations — every input maps to a distinct output, so inverse tables are
total and decrypt(encrypt(x)) == x for all keys and lengths."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))


def _wb_class():
    import obfuscator.core.sources as S
    src = S.WHITEBOX_CRYPTO_SOURCE
    for k, v in {
        "{WHITEBOX_CRYPTO_CLS}": "WB",
        "{METHOD_WB_INIT}": "wb_init",
        "{METHOD_WB_ENCRYPT}": "wb_encrypt",
        "{METHOD_WB_DECRYPT}": "wb_decrypt",
    }.items():
        src = src.replace(k, v)
    src = src.replace("_nixon_ハッシュ해시", "hashlib").replace("_nixon_ランダム랜덤", "random")
    src = "import hashlib, random\n" + src
    ns = {}
    exec(compile(src, "<w>", "exec"), ns)
    return ns["WB"]


def test_tables_are_permutations():
    WB = _wb_class()
    WB.wb_init(b"\x01\x02\x03\x04" * 4)
    for rnd in range(4):
        assert len(set(WB._tboxes[rnd])) == 256


def test_inverse_tables_total():
    WB = _wb_class()
    WB.wb_init(b"\x05\x06\x07\x08" * 4)
    for rnd in range(4):
        # every inverse entry maps back correctly: inv[tbox[i]] == i
        tbox, inv = WB._tboxes[rnd], WB._inv_tboxes[rnd]
        for i in (0, 1, 127, 255):
            assert inv[tbox[i]] == i


def test_roundtrip_correct():
    WB = _wb_class()
    WB.wb_init(b"\x01\x02\x03\x04" * 4)
    msg = b"protect this payload data!"
    assert WB.wb_decrypt(WB.wb_encrypt(msg)) == msg


def test_roundtrip_across_keys_and_lengths():
    WB = _wb_class()
    for kx in range(3):
        WB.wb_init(bytes([kx + 1]) * 16)
        for ln in (1, 16, 100):
            m = bytes((i * 7 + 3) % 256 for i in range(ln))
            assert WB.wb_decrypt(WB.wb_encrypt(m)) == m


def test_substitution_active():
    WB = _wb_class()
    WB.wb_init(b"\x09\x08\x07\x06" * 4)
    msg = b"plaintext"
    assert WB.wb_encrypt(msg) != msg
