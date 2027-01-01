import hashlib, sys
sys.path.insert(0, "/home/nixon/absmax-tmp/remediate-wt")
from obfuscator.core.utils import (
    stream_xor_envelope, stream_xor_open, stream_xor_bytes,
    STREAM_XOR_MAGIC, STREAM_XOR_NONCE_BYTES)

key = bytes(range(32))
pt = b"\x7fELF" + b"A" * 200
env = stream_xor_envelope(pt, key, context=b"native:linux")

# 1. Round-trip via library open
assert stream_xor_open(env, key) == pt, "library round-trip failed"
print("1. library round-trip OK")

# 2. Emulate the LOADER-SIDE _xor_decrypt (pipeline.py:4050) exactly
def loader_xor_decrypt(data, key):
    if data[:4] == b"NXS1":
        if len(key) != 32:
            raise ValueError("NXS1 key must be exactly 32 bytes")
        if len(data) < 20:
            raise ValueError("truncated NXS1 stream envelope")
        _mv = memoryview(data)
        _out = bytearray(len(data) - 20)
        _pos = 0
        _ctr = 0
        while _pos < len(_out):
            _h = hashlib.sha256()
            _h.update(key)
            _h.update(_mv[4:20])
            _h.update(_ctr.to_bytes(8, "big"))
            _block = _h.digest()
            _take = min(len(_block), len(_out) - _pos)
            for _bi in range(_take):
                _out[_pos + _bi] = _mv[20 + _pos + _bi] ^ _block[_bi]
            _pos += _take
            _ctr += 1
        return _out
    k_len = len(key)
    return bytearray(data[_li] ^ key[_li % k_len] for _li in range(len(data)))

assert bytes(loader_xor_decrypt(bytes(env), key)) == pt, "loader parity failed"
print("2. loader-template parity with build-side envelope: OK")

# 3. Determinism / equality leakage
env2 = stream_xor_envelope(pt, key, context=b"native:linux")
print("3. same input -> identical envelope:", env == env2)

# 4. Nonce distinctness: different plaintext, same key/context
env_other_pt = stream_xor_envelope(pt + b"x", key, context=b"native:linux")
print("4. nonce differs for slightly different plaintext:",
      env[4:20] != env_other_pt[4:20], "| same context, different key:",
      stream_xor_envelope(pt, bytes(range(1,33)), context=b"native:linux")[4:20] != env[4:20],
      "| different context:", stream_xor_envelope(pt, key, context=b"fallback")[4:20] != env[4:20])

# 5. Bit-flip precision: flip one bit in ciphertext byte 30, observe plaintext
mod = bytearray(env); mod[30] ^= 0x01
out = loader_xor_decrypt(bytes(mod), key)
diffs = [i for i in range(len(pt)) if out[i] != pt[i]]
print("5. bit flip at ct byte 30 -> plaintext diffs at:", diffs,
      "xor delta:", hex(out[diffs[0]] ^ pt[diffs[0]]) if diffs else None)

# 6. Context not bound on open: envelope made with one context opens without any context
print("6. stream_xor_open signature takes no context; envelope opens regardless of encryption context:",
      stream_xor_open(stream_xor_envelope(b"hello", key, context=b"fallback"), key) == b"hello")

# 7. Nonce substitution freedom: attacker-controlled nonce is used verbatim, no re-derivation check
#    take valid envelope, keep ciphertext but the nonce as-is; then test transplant of ciphertext
#    onto a DIFFERENT nonce -> plaintext garbled but no error is raised
mod2 = bytearray(env); mod2[4] ^= 0xFF  # flip bits in nonce field
try:
    out2 = loader_xor_decrypt(bytes(mod2), key)
    print("7. tampered nonce: decrypted without error; plaintext intact?",
          bytes(out2) == pt, "(garbled as expected but NO error raised)")
except ValueError as e:
    print("7. tampered nonce raised:", e)

# 8. Truncation: cut envelope mid-ciphertext -> silently shortened plaintext, no error
trunc = bytes(env[:-10])
out3 = loader_xor_decrypt(trunc, key)
print("8. truncated by 10 bytes -> plaintext len", len(out3), "vs orig", len(pt),
      "| prefix intact:", bytes(out3) == pt[:-10], "| no error raised")

# 9. Legacy downgrade: non-NXS1 input treated as repeating-key XOR
legacy_in = bytes(len(pt))  # zeros -> plaintext = repeating key itself!
out4 = loader_xor_decrypt(legacy_in, key)
print("9. legacy path on zero input reveals repeating key bytes directly:",
      bytes(out4[:8]).hex(), "== key prefix?", bytes(out4[:4]) == key[:4])

# 10. Zero-length plaintext edge
env0 = stream_xor_envelope(b"", key, context=b"native:linux")
print("10. empty plaintext envelope len:", len(env0), "opens to:", stream_xor_open(env0, key))

# 11. Known-plaintext keystream recovery + full plaintext substitution (no key needed!)
#     attacker knows pt (e.g. predictable ELF header region); demonstrate the general substitution:
ks = bytes(c ^ p for c, p in zip(env[20:], pt))  # full keystream IF plaintext fully known
evil = b"\x7fELF" + b"Z" * 200
ct_evil = bytes(k ^ e for k, e in zip(ks, evil))
evil_env = bytes(env[:20]) + ct_evil
out5 = loader_xor_decrypt(evil_env, key)
print("11. known-plaintext keystream reuse in SAME envelope: substitution successful:",
      bytes(out5) == evil, "- no integrity error raised")

# 12. Substitution with arbitrary nonce field preserved - confirms nonce-digest binding is unverified
print("12. forged envelope still carries original nonce bytes:",
      evil_env[4:20] == env[4:20], "- loader never re-derives or checks nonce vs plaintext digest")

# 13. length leakage: ciphertext length equals plaintext length exactly
print("13. length leakage: envelope len = plaintext len + 20 exactly:",
      len(env) == len(pt) + 20)
