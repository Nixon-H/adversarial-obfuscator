"""LA-608 regression pins: compile_fragment() binds fragment content.

Pre-fix the fragment bytes were ignored except their length, so two
fragments of equal length produced byte-identical kernels.  Now the
fragment is digested into kernel keying material, the binding is
verifiable, and the honest not-executed-as-code boundary is documented.
"""

import hashlib

from scripts.gpu.gpu_execution import GPUExecutor


def _run_kernel(kernel, data: bytes, threads: int = 4):
    ex = GPUExecutor(use_gpu=False)
    kernel["num_threads"] = threads
    ex.transfer_to_gpu(data)
    return ex.execute_kernel(kernel)


def test_equal_length_different_content_fragments_produce_different_kernels():
    ex = GPUExecutor(use_gpu=False)
    frag_a = b"A" * 32
    frag_b = b"B" * 32  # same length, different content -- the pre-fix trap
    ka = ex.compile_fragment(frag_a, "mix")
    kb = ex.compile_fragment(frag_b, "mix")
    assert ka["args"] != kb["args"], (
        "fragment content must drive kernel parameters, not just fragment length"
    )
    data = bytes(range(64))
    assert _run_kernel(ka, data) != _run_kernel(kb, data), (
        "differing fragments must produce observably different transforms"
    )


def test_same_fragment_reproducible_positive_control():
    ex = GPUExecutor(use_gpu=False)
    frag = b"deterministic fragment bytes"
    k1 = ex.compile_fragment(frag, "mix")
    k2 = ex.compile_fragment(frag, "mix")
    assert k1["args"] == k2["args"]
    data = bytes(range(64))
    assert _run_kernel(k1, data) == _run_kernel(k2, data)


def test_fragment_binding_is_verifiable():
    ex = GPUExecutor(use_gpu=False)
    frag = b"verifiable binding"
    kernel = ex.compile_fragment(frag, "mix")
    assert kernel["fragment_sha256"] == hashlib.sha256(frag).hexdigest()
    assert kernel["fragment_len"] == len(frag)
    assert kernel["compiled"] is True
    expected_word = int.from_bytes(hashlib.sha256(frag).digest()[:8], "little")
    assert kernel["args"][0] == expected_word


def test_fragment_keyed_encrypt_decrypt_roundtrip():
    """Strong positive control: fragment-derived keys must actually work
    cryptographically — encryption followed by decryption with the same
    fragment recovers the original memory words."""
    ex = GPUExecutor(use_gpu=False)
    frag = b"roundtrip key material"
    enc = ex.compile_fragment(frag, "encrypt")
    dec = ex.compile_fragment(frag, "decrypt")
    data = bytes(range(64))
    n = 8
    ciphertext = _run_kernel(enc, data, threads=n)
    original_words = [
        int.from_bytes(data[i * 8:(i + 1) * 8].ljust(8, b"\x00"), "little")
        for i in range(n)
    ]
    assert ciphertext != original_words, "encryption must change the data"
    # decrypt the ciphertext: write ciphertext back into memory as words
    ex2 = GPUExecutor(use_gpu=False)
    dec["num_threads"] = n
    gm = memoryview(ex2.global_mem).cast("Q")
    for i, v in enumerate(ciphertext):
        gm[i] = v
    recovered = ex2.execute_kernel(dec)
    assert recovered == original_words, (
        "fragment-keyed decrypt must invert fragment-keyed encrypt"
    )


def test_different_fragment_keys_fail_roundtrip():
    ex = GPUExecutor(use_gpu=False)
    enc = ex.compile_fragment(b"key one", "encrypt")
    dec_wrong = ex.compile_fragment(b"key two", "decrypt")
    data = bytes(range(64))
    n = 8
    ciphertext = _run_kernel(enc, data, threads=n)
    original_words = [
        int.from_bytes(data[i * 8:(i + 1) * 8].ljust(8, b"\x00"), "little")
        for i in range(n)
    ]
    ex2 = GPUExecutor(use_gpu=False)
    dec_wrong["num_threads"] = n
    gm = memoryview(ex2.global_mem).cast("Q")
    for i, v in enumerate(ciphertext):
        gm[i] = v
    assert ex2.execute_kernel(dec_wrong) != original_words, (
        "a wrong fragment key must NOT decrypt -- keys are genuinely fragment-bound"
    )


def test_unbound_kernel_default_path_positive_control():
    ex = GPUExecutor(use_gpu=False)
    kernel = ex.generate_kernel("mix", num_threads=4)
    kernel["args"] = [1234]
    ex.transfer_to_gpu(bytes(range(64)))
    results = ex.execute_kernel(kernel)
    assert len(results) == 4 and any(v != 0 for v in results), (
        "the unbound generic-kernel path still works"
    )
    assert "key" not in kernel, "unbound kernels carry no fragment key"


def test_honest_boundary_documented():
    doc = " ".join((GPUExecutor.compile_fragment.__doc__ or "").split())
    assert "does NOT execute the fragment as code" in doc
    assert "KEY MATERIAL" in doc
