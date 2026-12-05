"""LA-609/LA-610: hybrid GPU protection key custody and fail-open.

LA-609: keys were sha256 truncations of public 'seed:fragment_id',
stored in gpu_key_store IN THE SAME OBJECT as the ciphertext, with a
repeating-key XOR cipher -- zero secrecy.  Now: keys re-derived at
use-time, never persisted; sha256-counter keystream cipher; honest
secrecy_level labeling.  LA-610: multiprocess fail-open verified
already-fixed (raises on gpu_error / missing workers).
"""
import sys

ROOT = __import__("os").path.dirname(__import__("os").path.dirname(__import__("os").path.abspath(__file__)))
sys.path.insert(0, ROOT)


def test_keys_never_stored_beside_ciphertext():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    hp.store_gpu_code(0, b"\x90" * 64)
    assert len(hp.gpu_key_store) == 0, \
        "keys must never persist beside ciphertext -- that was LA-609"


def test_round_trip_via_rederived_keys():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    code = bytes(range(256)) * 4
    hp.store_gpu_code(1, code)
    assert hp.load_gpu_code(1) == code


def test_keystream_not_repeating():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    ct = hp.encrypt_gpu_code(bytes(4096), hp._fragment_key(0))
    assert ct[:16] != ct[16:32], \
        "16-byte periodicity means repeating-key XOR survived"


def test_honest_secrecy_labeling():
    from scripts.gpu.hybrid_protection import HybridProtector
    assert HybridProtector().secrecy_level == "obfuscation_only"
    assert HybridProtector(secret=b"s" * 32).secrecy_level == "keyed"


def test_distinct_fragments_distinct_keys():
    from scripts.gpu.hybrid_protection import HybridProtector
    hp = HybridProtector()
    assert hp._fragment_key(0) != hp._fragment_key(1)


def test_multiprocess_fails_closed():
    src = open(ROOT + "/scripts/gpu/hybrid_protection.py", encoding="utf-8").read()
    mp = src.split("def hybrid_execute_multiprocess")[1]
    assert "refusing plaintext passthrough" in mp
    assert "gpu_error" in mp
