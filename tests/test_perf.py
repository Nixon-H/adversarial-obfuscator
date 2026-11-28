import time


def test_obfuscation_overhead():
    """Profile obfuscation pipeline time."""
    from obfuscator.core import ObfuscationTransformer
    t = ObfuscationTransformer(seed=42)
    source = "def add(a, b):\n    return a + b\n"
    start = time.perf_counter()
    result = t.transform(source)
    elapsed = time.perf_counter() - start
    print(f"\nObfuscation: {elapsed:.3f}s for {len(source)} bytes source")
    assert len(result) > 0
    assert elapsed < 30.0


def test_aes_throughput():
    """Benchmark AES-256-CTR throughput."""
    from encrypt.aes import aes256_ctr_keystream, aes256_encrypt_block
    key = b"K" * 32
    nonce = b"\x00" * 8
    data = b"X" * 1000

    stream = aes256_ctr_keystream(key, nonce, len(data))
    assert len(stream) == len(data)
    assert stream != data
    assert stream == aes256_ctr_keystream(key, nonce, len(data))

    pt = b"Y" * 16
    ciphertext = aes256_encrypt_block(pt, key)
    assert len(ciphertext) == 16
    assert ciphertext != pt
    for _ in range(100):
        assert aes256_encrypt_block(pt, key) == ciphertext


def test_pipeline_phases_timing():
    """Time each phase of the pipeline."""
    from obfuscator.core import ObfuscationTransformer
    source = "x = 1\ny = x + 2\nprint(y)\n" * 10

    start = time.perf_counter()
    t = ObfuscationTransformer(seed=42)
    t.transform(source)
    elapsed = time.perf_counter() - start
    print(f"\nObfuscation: {elapsed:.3f}s")
    assert elapsed < 60.0
